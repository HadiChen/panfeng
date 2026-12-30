"""PT-4: write paper fills back into the account the ledger already owns.

The broker says what the market did; nothing has happened to the account until
this runs.  It deliberately adds no new bookkeeping of its own -- ``LotLedger``
is the authority on lots, T+1 availability, lot consumption and cash, and this
module's job is to hand it the truth and then persist what it says.

Three things are non-negotiable here:

**The real account is never touched.**  ``PortfolioRepository.save`` rewrites
lots and consumptions for *one* account id, so scoping is what protects
``real-ths-account-001`` -- and scoping is exactly the kind of thing that rots
when nobody asserts it.  ``apply_settlement`` therefore refuses any id that is
not an allowed paper account, and returns row counts for every *other* account
taken before and after the write, so "nothing moved" is evidenced rather than
assumed.

**The broker's money and the book's money are reconciled, not assumed equal.**
``Fill.cash_impact`` is computed with the ``buy_cost`` / ``sell_proceeds``
caliber the order reserved cash with, and rounds the total once.  The ledger
books ``price * quantity`` plus a separately rounded fee.  Those agree to within
a cent per fill and nowhere else -- so the gap is bounded and checked, and a
larger one stops the settlement instead of being quietly written.

**Risk already taken is not guessed.**  ``used_risk_budget`` is the risk the
open positions still carry, which needs a stop per symbol.  A stop is a
judgement the account made when it took the position; this module has no way to
recover it from a lot, and reading its absence as zero would quietly hand the
next session the whole budget.  So the per-share risk at stake is an argument,
and a held symbol without one is an error.  Since 2026-12-30 the caller states
that distance as **cost minus the effective structural stop** (trailing stop
included), so unrealised profit is not charged to the risk budget.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from panfeng.contracts import HoldingAccount
from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.account import (
    ImportedAccountSnapshot,
    PortfolioRepository,
)
from panfeng.portfolio.budget import risk_caps_for_equity
from panfeng.portfolio.ledger import (
    LotLedger,
    PortfolioSnapshot,
    PortfolioTransaction,
)
from panfeng.portfolio.suspension import SuspensionCalendar
from panfeng.storage.duckdb_store import DuckDBStore

from .broker import Fill

PAPER_RECONCILIATION_SOURCE = "paper_simulation"
PAPER_ACCOUNT_ID = "paper-account-001"

#: ``holding_accounts`` is counted alongside the ledger tables on purpose: an
#: account row that disappeared is as much a perturbation as a moved lot, and a
#: check that only looked at the child tables would not notice it.
_LEDGER_TABLES = (
    "holding_accounts",
    "portfolio_transactions",
    "position_lots",
    "lot_consumptions",
)
_CENT = Decimal("0.01")
_RISK_MONEY_QUANTUM = Decimal("0.000001")


class SettlementError(RuntimeError):
    """A fill the book cannot absorb.

    Raised before anything is written, so a broken batch leaves the account
    exactly as it was rather than half-updated.
    """


def fill_to_transaction(fill: Fill) -> PortfolioTransaction:
    """One fill is one ledger transaction.

    The transaction id *is* the fill id: content-addressed and clock-free, so
    replaying a session records the same transaction twice and the ledger treats
    the second one as the same row instead of a second trade.

    ``source_action_id`` is carried on buys only.  The ledger reads it as *the
    action that opened the lot*, not the action that produced this row -- it is
    the key that lets a sell consume the lot its own decision opened, and a T
    sell consume the lot its buy leg opened.  A sell stamped with the id of the
    order that placed it would therefore match no lot at all and be refused,
    which is the wrong reason for a refusal: an exit is not tied to a specific
    lot, it consumes the oldest matching one.  The sell's own provenance stays
    on the fill, where PT-5 reads it.
    """

    if not isinstance(fill, Fill):
        raise SettlementError("fill must be a Fill")
    return PortfolioTransaction(
        transaction_id=fill.fill_id,
        symbol=fill.symbol,
        side=fill.side,
        quantity=fill.quantity,
        price=fill.price,
        executed_at=_parse_timestamp(fill.executed_at),
        role=fill.role,
        strategy_id=fill.strategy_id,
        reconciliation_source=PAPER_RECONCILIATION_SOURCE,
        account_id=fill.account_id,
        holding_horizon=fill.holding_horizon,
        source_action_id=None if fill.side == "sell" else fill.order_id,
        fee=fill.fee,
    )


def ensure_paper_account(
    account_id: str,
    *,
    paper_account_ids: frozenset[str] = frozenset({PAPER_ACCOUNT_ID}),
) -> str:
    """Refuse to settle anything that is not a paper account.

    The simulation may only ever write to an account we invented.  One argument
    typo in a scheduler prompt is all it takes to overwrite a real imported book,
    so this is checked rather than trusted.
    """

    if not isinstance(account_id, str) or not account_id.strip():
        raise SettlementError("account_id must be a non-empty string")
    account_id = account_id.strip()
    if account_id not in paper_account_ids:
        raise SettlementError(
            f"refusing to settle a non-paper account: {account_id} "
            f"(allowed: {', '.join(sorted(paper_account_ids)) or 'none'})"
        )
    return account_id


@dataclass(frozen=True)
class CashReconciliation:
    """The broker's money against the book's money.

    ``expected`` is what the fills say the account should hold; ``ledger`` is
    what the book arrived at by replaying them.  They are two computations of
    the same quantity through two rounding paths, which is why the difference is
    bounded by a cent per fill rather than required to be zero -- and why a
    difference *past* that bound is a broken caliber, not a rounding artefact.
    """

    expected: Decimal
    ledger: Decimal
    fills: int
    tolerance: Decimal

    @property
    def drift(self) -> Decimal:
        return self.ledger - self.expected

    def raise_if_unreconciled(self) -> None:
        if abs(self.drift) > self.tolerance:
            raise SettlementError(
                f"cash does not reconcile: the fills imply {self.expected} "
                f"but the book holds {self.ledger} "
                f"(drift {self.drift} over {self.fills} fill(s), "
                f"tolerance {self.tolerance})"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "expected": str(self.expected),
            "ledger": str(self.ledger),
            "drift": str(self.drift),
            "fills": self.fills,
            "tolerance": str(self.tolerance),
        }


@dataclass(frozen=True)
class SettledAccount:
    """A replayed paper account, with the proof that its money reconciles."""

    snapshot: ImportedAccountSnapshot
    reconciliation: CashReconciliation
    #: how many fills went into the replay
    fills: int = 0
    #: fill ids the book did not already hold.  Empty means this batch was a
    #: replay of one it had already absorbed -- which is the normal outcome of a
    #: scheduler retry, and the reason the write is safe to repeat.
    new_transaction_ids: tuple[str, ...] = ()


def settle_fills(
    *,
    account: HoldingAccount,
    existing_transactions: Sequence[PortfolioTransaction],
    fills: Sequence[Fill],
    calendar: TradingCalendar,
    prices: Mapping[str, Decimal],
    risk_per_share: Mapping[str, Decimal],
    snapshot_at: datetime,
    suspensions: SuspensionCalendar | None = None,
    paper_account_ids: frozenset[str] = frozenset({PAPER_ACCOUNT_ID}),
) -> SettledAccount:
    """Replay history plus these fills and state the resulting account.

    ``account`` is the account *before* the fills: its ``cash_available`` is the
    starting point the reconciliation measures against.

    ``prices`` marks held symbols to market and ``risk_per_share`` says how much
    each held share still has at stake; both must cover every open position, or
    the settlement stops -- an unpriced holding is an unmeasured account, and an
    unmeasured risk is not zero risk.
    """

    if not isinstance(account, HoldingAccount):
        raise SettlementError("account must be a HoldingAccount")
    ensure_paper_account(account.account_id, paper_account_ids=paper_account_ids)
    if not isinstance(snapshot_at, datetime) or snapshot_at.tzinfo is None:
        raise SettlementError("snapshot_at must be a timezone-aware datetime")

    for item in existing_transactions:
        if not isinstance(item, PortfolioTransaction):
            raise SettlementError(
                "existing_transactions must contain PortfolioTransaction objects"
            )

    incoming: list[PortfolioTransaction] = []
    seen_fill_ids: set[str] = set()
    for fill in fills:
        if not isinstance(fill, Fill):
            raise SettlementError("fills must contain Fill objects")
        if fill.account_id != account.account_id:
            raise SettlementError(
                f"fill {fill.fill_id} belongs to {fill.account_id}, "
                f"not {account.account_id}"
            )
        if fill.fill_id in seen_fill_ids:
            raise SettlementError(
                f"fill {fill.fill_id} appears twice in the same batch"
            )
        seen_fill_ids.add(fill.fill_id)
        executed_at = _parse_timestamp(fill.executed_at)
        if snapshot_at < executed_at:
            raise SettlementError(
                f"fill {fill.fill_id} executes at {fill.executed_at}, "
                f"after the account snapshot at {snapshot_at.isoformat()}"
            )
        incoming.append(fill_to_transaction(fill))

    ledger = LotLedger(
        starting_cash=account.starting_cash,
        calendar=calendar,
        suspensions=suspensions,
    )
    known = {item.transaction_id for item in existing_transactions}
    ordered = sorted(
        (*existing_transactions, *incoming),
        key=lambda item: (item.executed_at, item.transaction_id),
    )
    for transaction in ordered:
        try:
            ledger.record(transaction)
        except ValueError as exc:
            raise SettlementError(
                f"the book rejects transaction {transaction.transaction_id}: {exc}"
            ) from exc

    portfolio = ledger.snapshot_at(snapshot_at)
    # Only a fill the book has not already absorbed moves cash.  Counting a
    # replayed one again would charge the account twice for a trade it booked
    # once -- and, because the ledger dedupes by transaction id, would show up
    # here as money that cannot be reconciled.
    new_fills = tuple(fill for fill in fills if fill.fill_id not in known)
    reconciliation = CashReconciliation(
        expected=account.cash_available
        + sum((fill.cash_impact for fill in new_fills), Decimal("0")),
        ledger=portfolio.cash_balance,
        fills=len(new_fills),
        tolerance=_CENT * len(new_fills),
    )
    reconciliation.raise_if_unreconciled()

    updated = _restated_account(
        account=account,
        portfolio=portfolio,
        prices=prices,
        risk_per_share=risk_per_share,
        snapshot_at=snapshot_at,
    )
    return SettledAccount(
        snapshot=ImportedAccountSnapshot(account=updated, portfolio=portfolio),
        reconciliation=reconciliation,
        fills=len(incoming),
        new_transaction_ids=tuple(fill.fill_id for fill in new_fills),
    )


def _restated_account(
    *,
    account: HoldingAccount,
    portfolio: PortfolioSnapshot,
    prices: Mapping[str, Decimal],
    risk_per_share: Mapping[str, Decimal],
    snapshot_at: datetime,
) -> HoldingAccount:
    market_value = Decimal("0")
    used_risk = Decimal("0")
    for position in portfolio.positions:
        if position.total_quantity <= 0:
            continue
        price = _positive_decimal(
            prices.get(position.symbol),
            f"mark-to-market price for held symbol {position.symbol}",
        )
        distance = risk_per_share.get(position.symbol)
        if distance is None:
            raise SettlementError(
                f"no risk-per-share for held symbol {position.symbol}; "
                "risk already taken must be stated, not assumed zero"
            )
        if not isinstance(distance, Decimal) or distance < 0:
            raise SettlementError(
                f"risk-per-share for {position.symbol} must be a non-negative Decimal"
            )
        market_value += Decimal(position.total_quantity) * price
        used_risk += Decimal(position.total_quantity) * distance

    used_risk = used_risk.quantize(_RISK_MONEY_QUANTUM, rounding=ROUND_HALF_UP)
    total_equity = portfolio.cash_balance + market_value
    # 2026-12-25 风险口径：每次结算按最新权益重定两层预算并滚动峰值权益。
    # 单笔 = 权益×1%、总帽 = 权益×3% 独立于单笔；峰值只升不降（回撤熔断基准）。
    single_budget, total_budget = risk_caps_for_equity(total_equity)
    peak_equity = max(account.peak_equity or total_equity, total_equity)
    return HoldingAccount(
        account_id=account.account_id,
        starting_cash=account.starting_cash,
        # The importer reconciles this against the ledger's own cash, so taking
        # it from anywhere but the ledger is not an option.
        cash_available=portfolio.cash_balance,
        cash_reserved=account.cash_reserved,
        total_equity=total_equity,
        risk_budget=single_budget,
        total_risk_budget=total_budget,
        used_risk_budget=used_risk,
        peak_equity=peak_equity,
        snapshot_at=snapshot_at,
        version=account.version + 1,
        reconciliation_status=account.reconciliation_status,
    )


@dataclass(frozen=True)
class SettlementReceipt:
    """What the write did, and proof of what it did not."""

    account_id: str
    #: fills handed to the settlement
    fills: int
    #: rows the write actually added to the book.  Zero means every fill was
    #: one the book already held, i.e. this run changed no money -- the normal
    #: outcome of a retry, and the number that tells a scheduler it was a no-op.
    new_transactions: int
    transactions: int
    open_positions: int
    cash_available: Decimal
    total_equity: Decimal
    used_risk_budget: Decimal
    version: int
    #: ``ledger - expected`` from the cash reconciliation, bounded by a cent per
    #: fill.  Carried on the receipt rather than checked and discarded so a
    #: reviewer can see the rounding gap instead of trusting it away.
    cash_drift: Decimal
    #: account id -> table -> row count, for every account *other* than the one
    #: settled, captured before and after. Equal is the evidence of no pollution.
    untouched_accounts: Mapping[str, Mapping[str, int]]
    #: the same counts for the settled account, after the write
    settled_account: Mapping[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "account_id": self.account_id,
            "fills": self.fills,
            "new_transactions": self.new_transactions,
            "transactions": self.transactions,
            "open_positions": self.open_positions,
            "cash_available": str(self.cash_available),
            "total_equity": str(self.total_equity),
            "used_risk_budget": str(self.used_risk_budget),
            "version": self.version,
            "cash_drift": str(self.cash_drift),
            "untouched_accounts": {
                account_id: dict(counts)
                for account_id, counts in self.untouched_accounts.items()
            },
            "settled_account": dict(self.settled_account),
        }


def account_row_counts(connection: Any) -> dict[str, dict[str, int]]:
    """Rows per account per ledger table, for every account in the book."""

    accounts = [
        str(row[0])
        for row in connection.execute(
            "SELECT account_id FROM holding_accounts ORDER BY account_id"
        ).fetchall()
    ]
    counts: dict[str, dict[str, int]] = {account_id: {} for account_id in accounts}
    for table in _LEDGER_TABLES:
        try:
            rows = connection.execute(
                f"SELECT account_id, COUNT(*) FROM {table} GROUP BY account_id"
            ).fetchall()
        except Exception as error:
            # The untouched-accounts proof is row counts before vs after.  A
            # table that cannot be counted leaves a hole in that proof, and a
            # hole must not read as evidence.
            raise SettlementError(
                f"could not take a row count of {table}; refusing to claim "
                f"non-paper accounts were untouched"
            ) from error
        for account_id, total in rows:
            counts.setdefault(str(account_id), {})[table] = int(total)
    for account_id in list(counts):
        for table in _LEDGER_TABLES:
            counts[account_id].setdefault(table, 0)
    return counts


def apply_settlement(
    store: DuckDBStore,
    settled: SettledAccount,
    *,
    paper_account_ids: frozenset[str] = frozenset({PAPER_ACCOUNT_ID}),
) -> SettlementReceipt:
    """Persist a settlement and report what moved.

    Row counts for every other account are taken before and after and compared
    here, not left to the caller: "the real account was untouched" is the kind of
    claim that should be checked at the moment it is made.
    """

    if not isinstance(store, DuckDBStore):
        raise SettlementError("store must be a DuckDBStore")
    if store.read_only:
        raise SettlementError("settlement requires a writable store")
    if not isinstance(settled, SettledAccount):
        raise SettlementError("settled must be a SettledAccount")
    snapshot = settled.snapshot
    if not isinstance(snapshot, ImportedAccountSnapshot):
        raise SettlementError("settled snapshot is invalid")

    account_id = ensure_paper_account(
        snapshot.account.account_id, paper_account_ids=paper_account_ids
    )

    connection = store.connection
    before = account_row_counts(connection)
    PortfolioRepository(store).save(snapshot)
    after = account_row_counts(connection)

    # Both directions: an account that vanished is as much a perturbation as one
    # that gained rows, and iterating only the survivor set would miss it.
    others = sorted((set(before) | set(after)) - {account_id})
    untouched = {other: dict(before.get(other, {})) for other in others}
    for other in others:
        if before.get(other, {}) != after.get(other, {}):
            raise SettlementError(f"settlement perturbed a non-paper account: {other}")

    settled_counts = after.get(account_id, {})
    return SettlementReceipt(
        account_id=account_id,
        fills=settled.fills,
        new_transactions=settled_counts.get("portfolio_transactions", 0)
        - before.get(account_id, {}).get("portfolio_transactions", 0),
        transactions=len(snapshot.portfolio.transactions),
        open_positions=len(
            [item for item in snapshot.portfolio.positions if item.total_quantity > 0]
        ),
        cash_available=snapshot.account.cash_available,
        total_equity=snapshot.account.total_equity,
        used_risk_budget=snapshot.account.used_risk_budget,
        version=snapshot.account.version,
        cash_drift=settled.reconciliation.drift,
        untouched_accounts=untouched,
        settled_account=settled_counts,
    )


def settle_into_store(
    store: DuckDBStore,
    *,
    account_id: str,
    fills: Sequence[Fill],
    calendar: TradingCalendar,
    prices: Mapping[str, Decimal],
    risk_per_share: Mapping[str, Decimal],
    snapshot_at: datetime,
    suspensions: SuspensionCalendar | None = None,
    paper_account_ids: frozenset[str] = frozenset({PAPER_ACCOUNT_ID}),
) -> SettlementReceipt:
    """Settle a batch against the persisted account and write the result.

    The history is read from the store rather than passed in, because
    ``PortfolioRepository.save`` rejects an incomplete history and the only
    complete history is the one the book already holds -- leaving the caller to
    re-read it is how a settlement loses trades.

    A snapshot older than the stored one is refused: restating an account
    backwards would move its cash and version to a state the next run would
    happily overwrite.
    """

    settled_id = ensure_paper_account(account_id, paper_account_ids=paper_account_ids)
    repository = PortfolioRepository(store)
    existing = repository.load(settled_id, calendar=calendar)
    if snapshot_at < existing.account.snapshot_at:
        raise SettlementError(
            f"snapshot_at {snapshot_at.isoformat()} is older than the stored "
            f"account snapshot {existing.account.snapshot_at.isoformat()}"
        )
    settled = settle_fills(
        account=existing.account,
        existing_transactions=existing.portfolio.transactions,
        fills=fills,
        calendar=calendar,
        prices=prices,
        risk_per_share=risk_per_share,
        snapshot_at=snapshot_at,
        suspensions=suspensions,
        paper_account_ids=paper_account_ids,
    )
    return apply_settlement(store, settled, paper_account_ids=paper_account_ids)


def _parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(str(value))
    if parsed.tzinfo is None:
        raise SettlementError(f"timestamp {value!r} must be timezone-aware")
    return parsed


def _positive_decimal(value: object, field: str) -> Decimal:
    if not isinstance(value, Decimal) or not value.is_finite():
        raise SettlementError(f"no {field}")
    if value <= 0:
        raise SettlementError(f"{field} must be positive")
    return value
