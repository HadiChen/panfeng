from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

ROUND_LOT_SIZE = 100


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


@dataclass
class Lot:
    quantity: int
    price: Decimal
    executed_at: datetime
    role: str
    strategy_id: str
    reconciliation_source: str

    @property
    def cost(self) -> Decimal:
        return self.price * self.quantity

    @property
    def cost_basis(self) -> Decimal:
        return self.price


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
            lot.quantity
            for lot in self.lots
            if lot.executed_at.date() < self.snapshot_at.date()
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
        return sum(lot.quantity for lot in self.lots if lot.role == "core")

    @property
    def trading_quantity(self) -> int:
        return sum(lot.quantity for lot in self.lots if lot.role == "trading")

    def quantity_for_strategy(self, strategy_id: str) -> int:
        return sum(lot.quantity for lot in self.lots if lot.strategy_id == strategy_id)


@dataclass(frozen=True)
class PortfolioSnapshot:
    cash_balance: Decimal
    transactions: tuple[PortfolioTransaction, ...]
    positions: tuple[Position, ...]

    def position(self, symbol: str) -> Position | None:
        return next((item for item in self.positions if item.symbol == symbol), None)


class LotLedger:
    def __init__(self, *, starting_cash: Decimal) -> None:
        self.starting_cash = starting_cash
        self._transactions: list[PortfolioTransaction] = []
        self._ids: set[str] = set()

    def record(self, transaction: PortfolioTransaction) -> None:
        if transaction.transaction_id in self._ids:
            return
        if (
            transaction.quantity <= 0
            or transaction.quantity % ROUND_LOT_SIZE != 0
            or transaction.price <= 0
            or transaction.side not in {"buy", "sell"}
        ):
            raise ValueError("invalid portfolio transaction")
        if transaction.executed_at.tzinfo is None:
            raise ValueError("executed_at must be timezone-aware")
        if transaction.side == "sell":
            position = self.snapshot_at(transaction.executed_at).position(
                transaction.symbol
            )
            if position is None or transaction.quantity > position.sellable_quantity:
                raise ValueError("sell quantity exceeds sellable lots")
        self._transactions.append(transaction)
        self._ids.add(transaction.transaction_id)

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
        for tx in txs:
            amount = tx.price * tx.quantity
            cash += -amount if tx.side == "buy" else amount
            if tx.side == "buy":
                lots.setdefault(tx.symbol, []).append(
                    Lot(
                        tx.quantity,
                        tx.price,
                        tx.executed_at,
                        tx.role,
                        tx.strategy_id,
                        tx.reconciliation_source,
                    )
                )
            else:
                remaining = tx.quantity
                symbol_lots = lots.get(tx.symbol, [])
                if remaining > sum(
                    lot.quantity
                    for lot in symbol_lots
                    if lot.executed_at.date() < at.date()
                ):
                    raise ValueError("sell quantity exceeds sellable lots")
                for lot in symbol_lots:
                    if remaining == 0:
                        break
                    if lot.executed_at.date() >= at.date():
                        continue
                    consumed = min(lot.quantity, remaining)
                    realized[tx.symbol] = (
                        realized.get(tx.symbol, Decimal("0")) + lot.price * consumed
                    )
                    lot.quantity -= consumed
                    remaining -= consumed
                lots[tx.symbol] = [lot for lot in symbol_lots if lot.quantity]
        positions = tuple(
            Position(symbol, tuple(items), at, realized.get(symbol, Decimal("0")))
            for symbol, items in lots.items()
            if items
        )
        return PortfolioSnapshot(cash, txs, positions)
