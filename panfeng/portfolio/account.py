"""Persistent, reconciled account snapshots for the v2 portfolio pipeline."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import hashlib
import json
from typing import Any

from panfeng.data.time_context import TradingCalendar
from panfeng.storage.duckdb_store import DuckDBStore

from .ledger import (
    LotLedger,
    PortfolioSnapshot,
    PortfolioTransaction,
    canonical_position_role,
)
from .suspension import SuspensionCalendar


_POSITION_ROLES = frozenset({"core", "trading", "core_position", "trading_position"})
_HOLDING_HORIZONS = frozenset({"cycle_position", "swing_position", "tactical_position"})
_RECONCILIATION_STATUSES = frozenset({"pending", "reconciled", "mismatch", "unknown"})


@dataclass(frozen=True)
class HoldingAccount:
    account_id: str
    starting_cash: Decimal
    cash_available: Decimal
    cash_reserved: Decimal
    total_equity: Decimal
    risk_budget: Decimal
    used_risk_budget: Decimal
    snapshot_at: datetime
    version: int
    reconciliation_status: str

    def __post_init__(self) -> None:
        if not self.account_id.strip():
            raise ValueError("account_id must not be empty")
        for field_name in (
            "starting_cash",
            "cash_available",
            "cash_reserved",
            "total_equity",
            "risk_budget",
            "used_risk_budget",
        ):
            if getattr(self, field_name) < 0:
                raise ValueError(f"{field_name} must be non-negative")
        if self.cash_reserved > self.cash_available:
            raise ValueError("cash_reserved cannot exceed cash_available")
        if self.used_risk_budget > self.risk_budget:
            raise ValueError("used_risk_budget cannot exceed risk_budget")
        if self.snapshot_at.tzinfo is None or self.snapshot_at.utcoffset() is None:
            raise ValueError("snapshot_at must be timezone-aware")
        if isinstance(self.version, bool) or self.version < 1:
            raise ValueError("version must be a positive integer")
        if self.reconciliation_status not in _RECONCILIATION_STATUSES:
            raise ValueError("unsupported reconciliation_status")

    def to_dict(self) -> dict[str, object]:
        return {
            "account_id": self.account_id,
            "starting_cash": _decimal_text(self.starting_cash),
            "cash_available": _decimal_text(self.cash_available),
            "cash_reserved": _decimal_text(self.cash_reserved),
            "total_equity": _decimal_text(self.total_equity),
            "risk_budget": _decimal_text(self.risk_budget),
            "used_risk_budget": _decimal_text(self.used_risk_budget),
            "snapshot_at": self.snapshot_at.astimezone(timezone.utc).isoformat(),
            "version": self.version,
            "reconciliation_status": self.reconciliation_status,
        }


@dataclass(frozen=True)
class ImportedAccountSnapshot:
    account: HoldingAccount
    portfolio: PortfolioSnapshot


def import_account_snapshot(
    payload: Mapping[str, object],
    *,
    calendar: TradingCalendar,
    suspensions: SuspensionCalendar | None = None,
) -> ImportedAccountSnapshot:
    if not isinstance(payload, Mapping):
        raise ValueError("account snapshot must be an object")
    raw_account = payload.get("account")
    raw_transactions = payload.get("transactions")
    if not isinstance(raw_account, Mapping):
        raise ValueError("account snapshot account is missing")
    if not isinstance(raw_transactions, Sequence) or isinstance(
        raw_transactions, (str, bytes)
    ):
        raise ValueError("account snapshot transactions are missing")
    account = _holding_account_from_dict(raw_account)
    ledger = LotLedger(
        starting_cash=account.starting_cash,
        calendar=calendar,
        suspensions=suspensions,
    )
    transactions: list[PortfolioTransaction] = []
    for raw_transaction in raw_transactions:
        if not isinstance(raw_transaction, Mapping):
            raise ValueError("portfolio transaction must be an object")
        transaction = _portfolio_transaction_from_dict(
            raw_transaction,
            account_id=account.account_id,
        )
        if transaction.executed_at > account.snapshot_at:
            raise ValueError("transaction cannot be later than account snapshot")
        transactions.append(transaction)
    for transaction in sorted(
        transactions,
        key=lambda item: (item.executed_at, item.transaction_id),
    ):
        ledger.record(transaction)
    portfolio = ledger.snapshot_at(account.snapshot_at)
    if portfolio.cash_balance != account.cash_available:
        raise ValueError("cash reconciliation mismatch")
    return ImportedAccountSnapshot(account=account, portfolio=portfolio)


def load_account_payload(connection: Any, account_id: str) -> dict[str, object]:
    """Read a persisted account into the JSON payload shape the importer accepts.

    Kept module level so read-only callers (the heartbeat account bridge) can
    rebuild an account without constructing a writable repository.
    """
    row = connection.execute(
        """SELECT account_id, starting_cash, cash_available, cash_reserved,
                  total_equity, risk_budget, used_risk_budget,
                  CAST(snapshot_at AS VARCHAR),
                  version, reconciliation_status
           FROM holding_accounts WHERE account_id = ?""",
        [account_id],
    ).fetchone()
    if row is None:
        raise ValueError("holding account not found")
    transaction_rows = connection.execute(
        """SELECT transaction_id, symbol, side, quantity, price,
                  CAST(executed_at AS VARCHAR),
                  role, strategy_id, reconciliation_source, account_id,
                  holding_horizon, source_action_id, fee
           FROM portfolio_transactions
           WHERE account_id = ?
           ORDER BY executed_at, transaction_id""",
        [account_id],
    ).fetchall()
    return {
        "account": {
            "account_id": row[0],
            "starting_cash": str(row[1]),
            "cash_available": str(row[2]),
            "cash_reserved": str(row[3]),
            "total_equity": str(row[4]),
            "risk_budget": str(row[5]),
            "used_risk_budget": str(row[6]),
            "snapshot_at": _timestamp_text(row[7]),
            "version": row[8],
            "reconciliation_status": row[9],
        },
        "transactions": [
            {
                "transaction_id": item[0],
                "symbol": item[1],
                "side": item[2],
                "quantity": item[3],
                "price": str(item[4]),
                "executed_at": _timestamp_text(item[5]),
                "role": item[6],
                "strategy_id": item[7],
                "reconciliation_source": item[8],
                "account_id": item[9],
                "holding_horizon": item[10],
                "source_action_id": item[11],
                "fee": str(item[12] if item[12] is not None else 0),
            }
            for item in transaction_rows
        ],
    }


class PortfolioRepository:
    """Append-only transaction persistence with deterministic ledger replay."""

    def __init__(self, store: DuckDBStore):
        if not isinstance(store, DuckDBStore):
            raise ValueError("store must be a DuckDBStore")
        if store.read_only:
            raise ValueError("portfolio repository requires a writable store")
        self.store = store

    def save(self, imported: ImportedAccountSnapshot) -> None:
        if not isinstance(imported, ImportedAccountSnapshot):
            raise ValueError("imported snapshot is invalid")
        account = imported.account
        transactions = imported.portfolio.transactions
        for transaction in transactions:
            self._ensure_transaction_compatible(transaction)
        self._ensure_complete_transaction_history(
            account.account_id,
            transactions,
        )
        self._ensure_account_compatible(account)

        connection = self.store.connection
        connection.execute("BEGIN TRANSACTION")
        try:
            connection.execute(
                """INSERT OR REPLACE INTO holding_accounts
                (account_id, starting_cash, cash_available, cash_reserved,
                 total_equity, risk_budget, used_risk_budget, snapshot_at,
                 version, reconciliation_status, content_hash)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    account.account_id,
                    account.starting_cash,
                    account.cash_available,
                    account.cash_reserved,
                    account.total_equity,
                    account.risk_budget,
                    account.used_risk_budget,
                    account.snapshot_at,
                    account.version,
                    account.reconciliation_status,
                    _digest(account.to_dict()),
                ],
            )
            for transaction in transactions:
                self._insert_transaction(transaction)
            connection.execute(
                "DELETE FROM position_lots WHERE account_id = ?",
                [account.account_id],
            )
            connection.execute(
                "DELETE FROM lot_consumptions WHERE account_id = ?",
                [account.account_id],
            )
            for position in imported.portfolio.positions:
                for lot in position.lots:
                    connection.execute(
                        """INSERT INTO position_lots
                        (lot_id, account_id, symbol, transaction_id, opened_at,
                         opened_quantity, remaining_quantity, cost_basis,
                         available_on, sellability, role, holding_horizon,
                         strategy_id, source_action_id, reconciliation_source,
                         status, snapshot_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        [
                            lot.lot_id,
                            lot.account_id,
                            position.symbol,
                            lot.lot_id.removesuffix(":lot"),
                            lot.executed_at,
                            lot.opened_quantity,
                            lot.quantity,
                            lot.price,
                            lot.available_on,
                            lot.sellability_at(position.snapshot_at),
                            lot.role,
                            lot.holding_horizon,
                            lot.strategy_id,
                            lot.source_action_id,
                            lot.reconciliation_source,
                            lot.status,
                            position.snapshot_at,
                        ],
                    )
            for consumption in imported.portfolio.consumptions:
                connection.execute(
                    """INSERT INTO lot_consumptions
                    (consumption_id, account_id, sell_transaction_id, lot_id,
                     quantity, cost_basis, consumed_at, role, strategy_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    [
                        consumption.consumption_id,
                        consumption.account_id,
                        consumption.sell_transaction_id,
                        consumption.lot_id,
                        consumption.quantity,
                        consumption.cost_basis,
                        consumption.consumed_at,
                        consumption.role,
                        consumption.strategy_id,
                    ],
                )
            connection.execute("COMMIT")
        except Exception:
            connection.execute("ROLLBACK")
            raise

    def append_transaction(self, transaction: PortfolioTransaction) -> None:
        if not isinstance(transaction, PortfolioTransaction):
            raise ValueError("transaction must be a PortfolioTransaction")
        self._ensure_transaction_compatible(transaction)
        self._insert_transaction(transaction)

    def load(
        self,
        account_id: str,
        *,
        calendar: TradingCalendar,
    ) -> ImportedAccountSnapshot:
        return import_account_snapshot(
            load_account_payload(self.store.connection, account_id),
            calendar=calendar,
        )

    def digest(self, account_id: str) -> str:
        payload = {
            "account": self._query_rows(
                """SELECT account_id, starting_cash, cash_available, cash_reserved,
                          total_equity, risk_budget, used_risk_budget,
                          CAST(snapshot_at AS VARCHAR),
                          version, reconciliation_status, content_hash
                   FROM holding_accounts WHERE account_id = ?""",
                [account_id],
            ),
            "transactions": self._query_rows(
                """SELECT transaction_id, symbol, side, quantity, price,
                          CAST(executed_at AS VARCHAR),
                          role, strategy_id, reconciliation_source, account_id,
                          holding_horizon, source_action_id, fee, content_hash
                   FROM portfolio_transactions WHERE account_id = ?
                   ORDER BY executed_at, transaction_id""",
                [account_id],
            ),
            "lots": self._query_rows(
                """SELECT lot_id, symbol, transaction_id,
                          CAST(opened_at AS VARCHAR),
                          opened_quantity, remaining_quantity, cost_basis,
                          available_on, sellability, role, holding_horizon,
                          strategy_id, source_action_id, reconciliation_source, status,
                          CAST(snapshot_at AS VARCHAR)
                   FROM position_lots WHERE account_id = ?
                   ORDER BY lot_id""",
                [account_id],
            ),
            "consumptions": self._query_rows(
                """SELECT consumption_id, sell_transaction_id, lot_id, quantity,
                          cost_basis, CAST(consumed_at AS VARCHAR), role, strategy_id
                   FROM lot_consumptions WHERE account_id = ?
                   ORDER BY consumption_id""",
                [account_id],
            ),
        }
        return _digest(payload)

    def row_counts(self, account_id: str) -> dict[str, int]:
        result: dict[str, int] = {}
        for table in (
            "holding_accounts",
            "portfolio_transactions",
            "position_lots",
            "lot_consumptions",
        ):
            row = self.store.connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE account_id = ?",
                [account_id],
            ).fetchone()
            assert row is not None
            result[table] = int(row[0])
        return result

    def transaction_conflicts(
        self, transaction_id: str
    ) -> tuple[dict[str, object], ...]:
        rows = self.store.connection.execute(
            """SELECT conflict_id, transaction_id, account_id, existing_digest,
                      incoming_digest, CAST(detected_at AS VARCHAR)
               FROM portfolio_transaction_conflicts
               WHERE transaction_id = ?
               ORDER BY detected_at, conflict_id""",
            [transaction_id],
        ).fetchall()
        return tuple(
            {
                "conflict_id": row[0],
                "transaction_id": row[1],
                "account_id": row[2],
                "existing_digest": row[3],
                "incoming_digest": row[4],
                "detected_at": row[5],
            }
            for row in rows
        )

    def _ensure_transaction_compatible(self, transaction: PortfolioTransaction) -> None:
        existing = self.store.connection.execute(
            """SELECT transaction_id, symbol, side, quantity, price,
                      CAST(executed_at AS VARCHAR), role, strategy_id,
                      reconciliation_source, account_id, holding_horizon,
                      source_action_id, fee, content_hash
               FROM portfolio_transactions WHERE transaction_id = ?""",
            [transaction.transaction_id],
        ).fetchone()
        if existing is None:
            return
        incoming_payload = _transaction_payload(transaction)
        incoming_digest = _digest(incoming_payload)
        existing_digest = existing[13]
        if existing_digest == incoming_digest:
            return
        existing_transaction = PortfolioTransaction(
            transaction_id=existing[0],
            symbol=existing[1],
            side=existing[2],
            quantity=existing[3],
            price=existing[4],
            executed_at=_timestamp(existing[5], "executed_at"),
            role=existing[6],
            strategy_id=existing[7],
            reconciliation_source=existing[8],
            account_id=existing[9] or "default",
            holding_horizon=existing[10] or "swing_position",
            source_action_id=existing[11],
            fee=existing[12] if existing[12] is not None else Decimal("0"),
        )
        derived_existing_digest = _digest(_transaction_payload(existing_transaction))
        if derived_existing_digest == incoming_digest:
            self.store.connection.execute(
                """UPDATE portfolio_transactions
                   SET content_hash = ?
                   WHERE transaction_id = ?""",
                [incoming_digest, transaction.transaction_id],
            )
            return
        audited_existing_digest = existing_digest or derived_existing_digest
        conflict_id = _digest(
            {
                "transaction_id": transaction.transaction_id,
                "existing_digest": audited_existing_digest,
                "incoming_digest": incoming_digest,
            }
        )
        self.store.connection.execute(
            """INSERT OR IGNORE INTO portfolio_transaction_conflicts
            (conflict_id, transaction_id, account_id, existing_digest,
             incoming_digest, incoming_payload_json, detected_at)
            VALUES (?, ?, ?, ?, ?, ?, current_timestamp)""",
            [
                conflict_id,
                transaction.transaction_id,
                transaction.account_id,
                audited_existing_digest,
                incoming_digest,
                json.dumps(
                    incoming_payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ),
            ],
        )
        raise ValueError("transaction_id conflict")

    def _ensure_account_compatible(self, account: HoldingAccount) -> None:
        existing = self.store.connection.execute(
            """SELECT account_id, starting_cash, cash_available, cash_reserved,
                      total_equity, risk_budget, used_risk_budget,
                      CAST(snapshot_at AS VARCHAR), version,
                      reconciliation_status, content_hash
               FROM holding_accounts WHERE account_id = ?""",
            [account.account_id],
        ).fetchone()
        if existing is None:
            return
        existing_version = int(existing[8])
        incoming_digest = _digest(account.to_dict())
        if account.version < existing_version:
            raise ValueError("account snapshot version is stale")
        if existing[10] == incoming_digest:
            return
        existing_account = HoldingAccount(
            account_id=existing[0],
            starting_cash=existing[1],
            cash_available=existing[2],
            cash_reserved=existing[3],
            total_equity=existing[4],
            risk_budget=existing[5],
            used_risk_budget=existing[6],
            snapshot_at=_timestamp(existing[7], "snapshot_at"),
            version=existing_version,
            reconciliation_status=existing[9],
        )
        derived_existing_digest = _digest(existing_account.to_dict())
        if (
            account.version == existing_version
            and derived_existing_digest == incoming_digest
        ):
            self.store.connection.execute(
                """UPDATE holding_accounts
                   SET content_hash = ?
                   WHERE account_id = ?""",
                [incoming_digest, account.account_id],
            )
            return
        if account.version == existing_version:
            raise ValueError("account snapshot version conflict")

    def _ensure_complete_transaction_history(
        self,
        account_id: str,
        transactions: tuple[PortfolioTransaction, ...],
    ) -> None:
        persisted_ids = {
            row[0]
            for row in self.store.connection.execute(
                """SELECT transaction_id
                   FROM portfolio_transactions
                   WHERE account_id = ?""",
                [account_id],
            ).fetchall()
        }
        incoming_ids = {transaction.transaction_id for transaction in transactions}
        if not persisted_ids.issubset(incoming_ids):
            raise ValueError("account transaction history is incomplete")

    def _insert_transaction(self, transaction: PortfolioTransaction) -> None:
        payload = _transaction_payload(transaction)
        self.store.connection.execute(
            """INSERT OR IGNORE INTO portfolio_transactions
            (transaction_id, symbol, side, quantity, price, executed_at,
             role, strategy_id, reconciliation_source, account_id,
             holding_horizon, source_action_id, fee, content_hash, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
            [
                transaction.transaction_id,
                transaction.symbol,
                transaction.side,
                transaction.quantity,
                transaction.price,
                transaction.executed_at,
                transaction.role,
                transaction.strategy_id,
                transaction.reconciliation_source,
                transaction.account_id,
                transaction.holding_horizon,
                transaction.source_action_id,
                transaction.fee,
                _digest(payload),
            ],
        )

    def _query_rows(self, query: str, parameters: list[object]) -> list[list[object]]:
        return [
            [_json_scalar(value) for value in row]
            for row in self.store.connection.execute(query, parameters).fetchall()
        ]


def _holding_account_from_dict(value: Mapping[str, object]) -> HoldingAccount:
    return HoldingAccount(
        account_id=_text(value.get("account_id"), "account_id"),
        starting_cash=_decimal(value.get("starting_cash"), "starting_cash"),
        cash_available=_decimal(value.get("cash_available"), "cash_available"),
        cash_reserved=_decimal(value.get("cash_reserved", "0"), "cash_reserved"),
        total_equity=_decimal(value.get("total_equity"), "total_equity"),
        risk_budget=_decimal(value.get("risk_budget"), "risk_budget"),
        used_risk_budget=_decimal(
            value.get("used_risk_budget", "0"), "used_risk_budget"
        ),
        snapshot_at=_timestamp(value.get("snapshot_at"), "snapshot_at"),
        version=_positive_int(value.get("version"), "version"),
        reconciliation_status=_text(
            value.get("reconciliation_status"), "reconciliation_status"
        ),
    )


def _portfolio_transaction_from_dict(
    value: Mapping[str, object],
    *,
    account_id: str,
) -> PortfolioTransaction:
    role = _text(value.get("role"), "role")
    if role == "cash_position":
        raise ValueError("cash_position cannot be used as a stock lot role")
    if role not in _POSITION_ROLES:
        raise ValueError("unsupported stock lot role")
    role = canonical_position_role(role)
    holding_horizon = _text(
        value.get("holding_horizon", "swing_position"),
        "holding_horizon",
    )
    if holding_horizon not in _HOLDING_HORIZONS:
        raise ValueError("unsupported holding_horizon")
    declared_account_id = value.get("account_id", account_id)
    if declared_account_id != account_id:
        raise ValueError("transaction account_id mismatch")
    fee = _decimal(value.get("fee", "0"), "fee")
    if fee < 0:
        raise ValueError("fee must be non-negative")
    return PortfolioTransaction(
        transaction_id=_text(value.get("transaction_id"), "transaction_id"),
        symbol=_text(value.get("symbol"), "symbol").upper(),
        side=_text(value.get("side"), "side").lower(),
        quantity=_positive_int(value.get("quantity"), "quantity"),
        price=_decimal(value.get("price"), "price"),
        executed_at=_timestamp(value.get("executed_at"), "executed_at"),
        role=role,
        strategy_id=_text(value.get("strategy_id"), "strategy_id"),
        reconciliation_source=_text(
            value.get("reconciliation_source"), "reconciliation_source"
        ),
        account_id=account_id,
        holding_horizon=holding_horizon,
        source_action_id=_optional_text(value.get("source_action_id")),
        fee=fee,
    )


def _transaction_payload(transaction: PortfolioTransaction) -> dict[str, object]:
    return {
        "transaction_id": transaction.transaction_id,
        "symbol": transaction.symbol,
        "side": transaction.side,
        "quantity": transaction.quantity,
        "price": _decimal_text(transaction.price),
        "executed_at": transaction.executed_at.astimezone(timezone.utc).isoformat(),
        "role": transaction.role,
        "strategy_id": transaction.strategy_id,
        "reconciliation_source": transaction.reconciliation_source,
        "account_id": transaction.account_id,
        "holding_horizon": transaction.holding_horizon,
        "source_action_id": transaction.source_action_id,
        "fee": _decimal_text(transaction.fee),
    }


def _digest(value: object) -> str:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def _json_scalar(value: object) -> object:
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if hasattr(value, "isoformat"):
        return value.isoformat()  # type: ignore[union-attr]
    return value


def _timestamp_text(value: object) -> str:
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("persisted timestamp is invalid") from exc
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError("persisted timestamp must be timezone-aware")
        return parsed.isoformat()
    if not isinstance(value, datetime):
        raise ValueError("persisted timestamp is invalid")
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("persisted timestamp must be timezone-aware")
    return value.isoformat()


def _timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"{field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field} must be an ISO timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed


def _decimal(value: object, field: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (str, int, Decimal)):
        raise ValueError(f"{field} must be a decimal")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"{field} must be a decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


def _positive_int(value: object, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"{field} must be a positive integer")
    return value


def _text(value: object, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    return _text(value, "source_action_id")


__all__ = [
    "HoldingAccount",
    "ImportedAccountSnapshot",
    "PortfolioRepository",
    "PortfolioSnapshot",
    "import_account_snapshot",
]
