"""PT-5: recompute the paper account's P&L from its own transaction history.

The acceptance bar for paper trading is "the account's profit can be
recomputed from the fills alone".  This module is that recomputation: it takes
the ledger's transaction rows and rebuilds, with its own arithmetic -- not by
reading the lot ledger's outputs -- every closed trade, the realized P&L
curve, the win rate and the max drawdown.  If this number ever disagrees with
what the lot ledger says, that disagreement is the finding.

Fees are not skipped: a buy's fee is carried by the lot it opened, allocated
across the sells that consume it pro rata by quantity, and a sell's fee is
split the same way across the lots it closes.  A trade that ignores half its
costs is not a recomputation, it is a flattery.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any, Mapping, Sequence

_CENT = Decimal("0.01")


class PnlError(ValueError):
    """The transaction history cannot be replayed as it stands."""


def _cents(value: Decimal) -> Decimal:
    return value.quantize(_CENT, rounding=ROUND_HALF_UP)


def _money(value: object, name: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, Decimal):
        raise PnlError(f"{name} must be a Decimal")
    if not value.is_finite():
        raise PnlError(f"{name} must be finite")
    return value


def _text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise PnlError(f"{name} must be a non-empty string")
    return value


def _quantity(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PnlError(f"{name} must be an integer")
    if value <= 0:
        raise PnlError(f"{name} must be positive")
    return value


@dataclass(frozen=True)
class ClosedTrade:
    """One sell matched FIFO against the buys it consumed."""

    symbol: str
    role: str
    strategy_id: str
    quantity: int
    opened_at: str
    closed_at: str
    cost: Decimal
    proceeds: Decimal
    pnl: Decimal
    return_rate: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "role": self.role,
            "strategy_id": self.strategy_id,
            "quantity": self.quantity,
            "opened_at": self.opened_at,
            "closed_at": self.closed_at,
            "cost": str(self.cost),
            "proceeds": str(self.proceeds),
            "pnl": str(self.pnl),
            "return_rate": str(self.return_rate),
        }


@dataclass(frozen=True)
class OpenPosition:
    """A lot that has not been closed by the end of the history."""

    symbol: str
    role: str
    strategy_id: str
    quantity: int
    opened_at: str
    cost: Decimal

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "role": self.role,
            "strategy_id": self.strategy_id,
            "quantity": self.quantity,
            "opened_at": self.opened_at,
            "cost": str(self.cost),
        }


@dataclass(frozen=True)
class PnlReport:
    """What the fills alone say the account did."""

    initial_cash: Decimal
    realized_pnl: Decimal
    closed_trades: tuple[ClosedTrade, ...]
    open_positions: tuple[OpenPosition, ...]
    wins: int
    losses: int
    max_drawdown: Decimal
    curve: tuple[tuple[str, Decimal], ...] = field(default=())

    @property
    def win_rate(self) -> Decimal | None:
        total = self.wins + self.losses
        if total == 0:
            return None
        return (Decimal(self.wins) / Decimal(total)).quantize(
            Decimal("0.0001"), rounding=ROUND_HALF_UP
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "initial_cash": str(self.initial_cash),
            "realized_pnl": str(self.realized_pnl),
            "closed_trades": [trade.to_dict() for trade in self.closed_trades],
            "open_positions": [pos.to_dict() for pos in self.open_positions],
            "wins": self.wins,
            "losses": self.losses,
            "win_rate": str(self.win_rate) if self.win_rate is not None else None,
            "max_drawdown": str(self.max_drawdown),
            "curve": [
                {"at": at, "cumulative_realized": str(value)}
                for at, value in self.curve
            ],
        }


@dataclass
class _Lot:
    opened_at: str
    quantity: int
    price: Decimal
    fee: Decimal
    #: Fee sharing is anchored to the lot as it was opened, not to whatever
    #: the remaining balance happens to be: every partial close of the same
    #: lot pays the same per-share fee, and the share sequence is independent
    #: of how the sells happen to split the lot.  The final match takes the
    #: exact remainder, so the shares always add back to the whole fee.
    original_quantity: int = 0
    original_fee: Decimal = field(default_factory=lambda: Decimal("0"))


def _transaction_fields(
    item: Mapping[str, Any],
) -> tuple[str, str, str, str, str, int, Decimal, Decimal]:
    symbol = _text(item.get("symbol"), "symbol")
    side = _text(item.get("side"), "side")
    if side not in ("buy", "sell"):
        raise PnlError(f"side must be buy or sell, got {side!r}")
    role = _text(item.get("role"), "role")
    strategy_id = _text(item.get("strategy_id"), "strategy_id")
    executed_at = _text(item.get("executed_at"), "executed_at")
    quantity = _quantity(item.get("quantity"), "quantity")
    price = _money(item.get("price"), "price")
    fee = item.get("fee", Decimal("0"))
    if fee is None:
        fee = Decimal("0")
    fee = _money(fee, "fee")
    if fee < 0:
        raise PnlError("fee must not be negative")
    return symbol, side, role, strategy_id, executed_at, quantity, price, fee


def replay_pnl(
    transactions: Sequence[Mapping[str, Any]], *, initial_cash: Decimal
) -> PnlReport:
    """Rebuild the account's realized P&L from transaction rows.

    Rows are replayed in ``executed_at`` order (ties keep input order).  Sells
    consume open lots FIFO within the same (symbol, role, strategy_id) bucket
    -- the same matching rule the ledger applies.  A sell that finds fewer lots
    than it needs is a broken history and raises rather than being silently
    truncated.
    """

    if not isinstance(initial_cash, Decimal) or isinstance(initial_cash, bool):
        raise PnlError("initial_cash must be a Decimal")
    rows: list[tuple[str, str, str, str, str, int, Decimal, Decimal]] = []
    for index, item in enumerate(transactions):
        if not isinstance(item, Mapping):
            raise PnlError(f"transaction #{index} must be a mapping")
        rows.append(_transaction_fields(item))
    rows.sort(
        key=lambda row: datetime.fromisoformat(row[4])
    )  # ISO strings of one offset sort the same, but parsing is honest about it.

    buckets: dict[tuple[str, str, str], list[_Lot]] = {}
    trades: list[ClosedTrade] = []
    curve: list[tuple[str, Decimal]] = []
    cumulative = Decimal("0")
    for symbol, side, role, strategy_id, executed_at, quantity, price, fee in rows:
        key = (symbol, role, strategy_id)
        if side == "buy":
            buckets.setdefault(key, []).append(
                _Lot(
                    opened_at=executed_at,
                    quantity=quantity,
                    price=price,
                    fee=fee,
                    original_quantity=quantity,
                    original_fee=fee,
                )
            )
            continue
        # A sell: consume FIFO.  The sell's fee is shared across the lots it
        # closes pro rata by quantity, exactly like the buy fee it inherits.
        queue = buckets.get(key)
        remaining = quantity
        sell_fee_left = fee
        while remaining > 0:
            if not queue:
                raise PnlError(
                    f"sell of {quantity} {symbol} at {executed_at} exceeds the "
                    f"open lots its bucket holds; the history cannot be replayed"
                )
            lot = queue[0]
            matched = min(remaining, lot.quantity)
            if remaining - matched == 0:
                # The block that closes the sell takes the exact remainder of
                # the fee: shares rounded per block could each drift half a
                # cent, and the drift would compound across split sells.
                sell_fee_share = sell_fee_left
            else:
                sell_fee_share = _cents(fee * (Decimal(matched) / Decimal(quantity)))
                sell_fee_left -= sell_fee_share
            remaining_after = lot.quantity - matched
            if remaining_after == 0:
                buy_fee_share = lot.fee
            else:
                buy_fee_share = _cents(
                    lot.original_fee
                    * (Decimal(matched) / Decimal(lot.original_quantity))
                )
            cost = _cents(Decimal(matched) * lot.price) + buy_fee_share
            proceeds = _cents(Decimal(matched) * price) - sell_fee_share
            pnl = proceeds - cost
            trades.append(
                ClosedTrade(
                    symbol=symbol,
                    role=role,
                    strategy_id=strategy_id,
                    quantity=matched,
                    opened_at=lot.opened_at,
                    closed_at=executed_at,
                    cost=cost,
                    proceeds=proceeds,
                    pnl=pnl,
                    return_rate=(pnl / cost).quantize(
                        Decimal("0.000001"), rounding=ROUND_HALF_UP
                    ),
                )
            )
            cumulative += pnl
            curve.append((executed_at, _cents(cumulative)))
            remaining -= matched
            if matched == lot.quantity:
                queue.pop(0)
            else:
                # Exact subtraction, not a second rounding: the shares carved
                # off must add back up to the lot's whole fee.
                lot.quantity = remaining_after
                lot.fee = lot.fee - buy_fee_share

    open_positions = tuple(
        OpenPosition(
            symbol=symbol,
            role=role,
            strategy_id=strategy_id,
            opened_at=lot.opened_at,
            quantity=lot.quantity,
            cost=_cents(Decimal(lot.quantity) * lot.price) + lot.fee,
        )
        for (symbol, role, strategy_id), queue in sorted(buckets.items())
        for lot in queue
        if queue
    )
    # Stated caliber: a fee-exact zero pnl counts as a loss, so win_rate
    # cannot be inflated by round-trips that merely broke even.
    wins = sum(1 for trade in trades if trade.pnl > 0)
    losses = sum(1 for trade in trades if trade.pnl <= 0)
    return PnlReport(
        initial_cash=initial_cash,
        realized_pnl=_cents(cumulative),
        closed_trades=tuple(trades),
        open_positions=open_positions,
        wins=wins,
        losses=losses,
        max_drawdown=_max_drawdown(curve),
        curve=tuple(curve),
    )


def _max_drawdown(curve: Sequence[tuple[str, Decimal]]) -> Decimal:
    """Largest peak-to-trough drop of the cumulative realized curve.

    The curve starts at zero (before any trade) so an early loss counts.
    Drawdown is stated as a positive amount of money.
    """

    peak = Decimal("0")
    drawdown = Decimal("0")
    for _, value in curve:
        if value > peak:
            peak = value
        drop = peak - value
        if drop > drawdown:
            drawdown = drop
    return _cents(drawdown)
