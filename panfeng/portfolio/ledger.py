from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.suspension import SuspensionCalendar
from panfeng.contracts import (
    POSITION_LOT_ROLES,
    PositionLot,
    Side,
    canonical_position_role as _contract_canonical_role,
)

ROUND_LOT_SIZE = 100


def canonical_position_role(value: str) -> str:
    """Strict wrapper over the contracts normaliser (the ledger refuses what
    the vocabulary does not know, instead of passing it through)."""
    if not isinstance(value, str):
        raise ValueError("position role must be a string")
    normalized = _contract_canonical_role(value)
    if normalized not in POSITION_LOT_ROLES:
        raise ValueError("unsupported position role")
    return normalized


@dataclass(frozen=True)
class PortfolioTransaction:
    transaction_id: str
    symbol: str
    side: str
    quantity: int
    price: Decimal
    executed_at: datetime
    role: str
    strategy_id: str
    reconciliation_source: str
    account_id: str = "default"
    holding_horizon: str = "swing_position"
    source_action_id: str | None = None
    fee: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        object.__setattr__(self, "role", canonical_position_role(self.role))
        fee = self.fee if isinstance(self.fee, Decimal) else Decimal(str(self.fee))
        if not fee.is_finite():
            raise ValueError("fee must be finite")
        if fee < 0:
            raise ValueError("fee must be non-negative")
        object.__setattr__(self, "fee", fee)


@dataclass
class Lot:
    quantity: int
    price: Decimal
    executed_at: datetime
    role: str
    strategy_id: str
    reconciliation_source: str
    lot_id: str = ""
    available_on: date | None = None
    opened_quantity: int = 0
    account_id: str = "default"
    holding_horizon: str = "swing_position"
    source_action_id: str | None = None
    status: str = "open"

    @property
    def cost(self) -> Decimal:
        return self.price * self.quantity

    @property
    def cost_basis(self) -> Decimal:
        return self.price

    def is_sellable_at(self, at: datetime) -> bool:
        return self.available_on is not None and at.date() >= self.available_on

    def sellability_at(self, at: datetime) -> str:
        return "sellable_position" if self.is_sellable_at(at) else "locked_today_buy"


def lot_to_position_lot(
    lot: Lot,
    *,
    symbol: str,
    reconciliation_status: str = "reconciled",
) -> PositionLot:
    """Project the operational ledger lot onto the canonical contract entry.

    One-way (ledger -> contracts), the direction contracts.py documents:
    the ledger keeps ``Decimal`` money and its own persistence, the contract
    DTO is the float-shaped canonical record.  ``symbol`` comes from the
    position, not the lot (the ledger keys lots per symbol); the ledger's
    replay is self-consistent by construction, so ``reconciliation_status``
    defaults to ``reconciled`` and stays an explicit parameter for callers
    that know better.
    """
    return PositionLot(
        lot_id=lot.lot_id,
        account_id=lot.account_id,
        symbol=symbol,
        quantity=lot.quantity,
        price=float(lot.price),
        executed_at=lot.executed_at,
        strategy_id=lot.strategy_id,
        role=lot.role,
        reconciliation_source=lot.reconciliation_source,
        reconciliation_status=reconciliation_status,
        available_on=lot.available_on.isoformat() if lot.available_on else None,
        opened_quantity=lot.opened_quantity or None,
        holding_horizon=lot.holding_horizon,
        status=lot.status,
        transaction_id=lot.lot_id.removesuffix(":lot"),
        source_action_id=lot.source_action_id,
        cost_basis=float(lot.cost_basis),
    )


@dataclass(frozen=True)
class Position:
    symbol: str
    lots: tuple[Lot, ...]
    snapshot_at: datetime
    realized_cost_basis: Decimal = Decimal("0")

    @property
    def total_quantity(self) -> int:
        return sum(lot.quantity for lot in self.lots)

    @property
    def sellable_quantity(self) -> int:
        return sum(
            lot.quantity for lot in self.lots if lot.is_sellable_at(self.snapshot_at)
        )

    @property
    def locked_quantity(self) -> int:
        return self.total_quantity - self.sellable_quantity

    @property
    def cost_basis(self) -> Decimal:
        total = sum((lot.cost for lot in self.lots), Decimal("0"))
        return (
            (total / self.total_quantity).quantize(Decimal("0.01"))
            if self.total_quantity
            else Decimal("0")
        )

    @property
    def core_quantity(self) -> int:
        return sum(lot.quantity for lot in self.lots if lot.role == "core_position")

    @property
    def trading_quantity(self) -> int:
        return sum(lot.quantity for lot in self.lots if lot.role == "trading_position")

    def quantity_for_strategy(self, strategy_id: str) -> int:
        return sum(lot.quantity for lot in self.lots if lot.strategy_id == strategy_id)

    def quantity_for(
        self,
        *,
        role: str | None = None,
        strategy_id: str | None = None,
        source_action_id: str | None = None,
    ) -> int:
        normalized_role = None if role is None else canonical_position_role(role)
        return sum(
            lot.quantity
            for lot in self.lots
            if (normalized_role is None or lot.role == normalized_role)
            and (strategy_id is None or lot.strategy_id == strategy_id)
            and (source_action_id is None or lot.source_action_id == source_action_id)
        )

    def sellable_quantity_for(
        self,
        *,
        role: str | None = None,
        strategy_id: str | None = None,
        source_action_id: str | None = None,
    ) -> int:
        normalized_role = None if role is None else canonical_position_role(role)
        return sum(
            lot.quantity
            for lot in self.lots
            if lot.is_sellable_at(self.snapshot_at)
            and (normalized_role is None or lot.role == normalized_role)
            and (strategy_id is None or lot.strategy_id == strategy_id)
            and (source_action_id is None or lot.source_action_id == source_action_id)
        )

    def locked_quantity_for(
        self,
        *,
        role: str | None = None,
        strategy_id: str | None = None,
        source_action_id: str | None = None,
    ) -> int:
        return self.quantity_for(
            role=role,
            strategy_id=strategy_id,
            source_action_id=source_action_id,
        ) - self.sellable_quantity_for(
            role=role,
            strategy_id=strategy_id,
            source_action_id=source_action_id,
        )


@dataclass(frozen=True)
class TransactionConflict:
    transaction_id: str
    existing: PortfolioTransaction
    incoming: PortfolioTransaction
    reason: str = "transaction_id_content_mismatch"


@dataclass(frozen=True)
class LotConsumption:
    consumption_id: str
    account_id: str
    sell_transaction_id: str
    lot_id: str
    quantity: int
    cost_basis: Decimal
    consumed_at: datetime
    role: str
    strategy_id: str


@dataclass(frozen=True)
class PortfolioSnapshot:
    cash_balance: Decimal
    transactions: tuple[PortfolioTransaction, ...]
    positions: tuple[Position, ...]
    consumptions: tuple[LotConsumption, ...] = ()

    def position(self, symbol: str) -> Position | None:
        return next((item for item in self.positions if item.symbol == symbol), None)


class LotLedger:
    def __init__(
        self,
        *,
        starting_cash: Decimal,
        calendar: TradingCalendar | None = None,
        suspensions: SuspensionCalendar | None = None,
    ) -> None:
        self.starting_cash = starting_cash
        self.calendar = calendar
        self.suspensions = suspensions
        self._transactions: list[PortfolioTransaction] = []
        self._transactions_by_id: dict[str, PortfolioTransaction] = {}
        self._conflicts: list[TransactionConflict] = []

    @property
    def conflicts(self) -> tuple[TransactionConflict, ...]:
        return tuple(self._conflicts)

    def record(self, transaction: PortfolioTransaction) -> None:
        existing = self._transactions_by_id.get(transaction.transaction_id)
        if existing is not None:
            if existing == transaction:
                return
            self._conflicts.append(
                TransactionConflict(transaction.transaction_id, existing, transaction)
            )
            raise ValueError("transaction_id conflict")
        if (
            transaction.quantity <= 0
            or transaction.quantity % ROUND_LOT_SIZE != 0
            or transaction.price <= 0
            or transaction.side not in frozenset(Side)
        ):
            raise ValueError("invalid portfolio transaction")
        if transaction.executed_at.tzinfo is None:
            raise ValueError("executed_at must be timezone-aware")
        if transaction.side == "buy":
            available_cash = self.snapshot_at(transaction.executed_at).cash_balance
            if (
                transaction.price * transaction.quantity + transaction.fee
                > available_cash
            ):
                raise ValueError("insufficient cash for buy transaction")
        else:
            position = self.snapshot_at(transaction.executed_at).position(
                transaction.symbol
            )
            matching_sellable = (
                0
                if position is None
                else position.sellable_quantity_for(
                    role=transaction.role,
                    strategy_id=transaction.strategy_id,
                    source_action_id=transaction.source_action_id,
                )
            )
            if transaction.quantity > matching_sellable:
                raise ValueError("sell quantity exceeds matching sellable lots")
        self._transactions.append(transaction)
        self._transactions_by_id[transaction.transaction_id] = transaction

    def snapshot_at(self, at: datetime) -> PortfolioSnapshot:
        if at.tzinfo is None:
            raise ValueError("snapshot timestamp must be timezone-aware")
        txs = tuple(
            sorted(
                (item for item in self._transactions if item.executed_at <= at),
                key=lambda item: (item.executed_at, item.transaction_id),
            )
        )
        cash = self.starting_cash
        lots: dict[str, list[Lot]] = {}
        realized: dict[str, Decimal] = {}
        consumptions: list[LotConsumption] = []
        for tx in txs:
            amount = tx.price * tx.quantity
            cash += -(amount + tx.fee) if tx.side == "buy" else (amount - tx.fee)
            if tx.side == "buy":
                lots.setdefault(tx.symbol, []).append(
                    Lot(
                        tx.quantity,
                        tx.price,
                        tx.executed_at,
                        tx.role,
                        tx.strategy_id,
                        tx.reconciliation_source,
                        lot_id=f"{tx.transaction_id}:lot",
                        available_on=self._available_on(
                            tx.executed_at.date(), tx.symbol
                        ),
                        opened_quantity=tx.quantity,
                        account_id=tx.account_id,
                        holding_horizon=tx.holding_horizon,
                        source_action_id=tx.source_action_id,
                    )
                )
            else:
                remaining = tx.quantity
                symbol_lots = lots.get(tx.symbol, [])
                matching_lots = [
                    lot
                    for lot in symbol_lots
                    if lot.is_sellable_at(tx.executed_at)
                    and lot.role == tx.role
                    and lot.strategy_id == tx.strategy_id
                    and (
                        tx.source_action_id is None
                        or lot.source_action_id == tx.source_action_id
                    )
                ]
                if remaining > sum(lot.quantity for lot in matching_lots):
                    raise ValueError("sell quantity exceeds matching sellable lots")
                for consumption_index, lot in enumerate(matching_lots, start=1):
                    if remaining == 0:
                        break
                    consumed = min(lot.quantity, remaining)
                    realized[tx.symbol] = (
                        realized.get(tx.symbol, Decimal("0")) + lot.price * consumed
                    )
                    consumptions.append(
                        LotConsumption(
                            consumption_id=(
                                f"{tx.transaction_id}:{lot.lot_id}:{consumption_index}"
                            ),
                            account_id=lot.account_id,
                            sell_transaction_id=tx.transaction_id,
                            lot_id=lot.lot_id,
                            quantity=consumed,
                            cost_basis=lot.price,
                            consumed_at=tx.executed_at,
                            role=lot.role,
                            strategy_id=lot.strategy_id,
                        )
                    )
                    lot.quantity -= consumed
                    remaining -= consumed
                lots[tx.symbol] = [lot for lot in symbol_lots if lot.quantity]
        positions = tuple(
            Position(symbol, tuple(items), at, realized.get(symbol, Decimal("0")))
            for symbol, items in lots.items()
            if items
        )
        return PortfolioSnapshot(cash, txs, positions, tuple(consumptions))

    def _available_on(self, opened_on: date, symbol: str) -> date:
        """The first market trading day on which ``symbol`` can actually trade.

        A market trading day is not the same thing as a day this symbol can be
        sold on: a suspended symbol stays locked no matter how many sessions
        the exchange has held.  Walking forward past its suspension is the
        difference between "T+1" and "T+1, once it trades again".

        With no suspension calendar the market calendar decides, which is the
        previous behaviour — the caller opts in by supplying one.
        """
        if self.calendar is None:
            return opened_on + timedelta(days=1)
        future_trade_dates = sorted(
            date.fromisoformat(raw_date)
            for raw_date, sessions in self.calendar.sessions_by_date.items()
            if sessions and date.fromisoformat(raw_date) > opened_on
        )
        for candidate in future_trade_dates:
            if self.suspensions is not None and self.suspensions.is_suspended(
                symbol, candidate
            ):
                continue
            return candidate
        # Either the calendar runs out, or the symbol is suspended for every
        # remaining session.  Both mean "no knowable unlock date"; date.max
        # keeps the lot locked rather than inventing one.
        return date.max
