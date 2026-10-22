"""Separate P&L accounting for one symbol (P1-4 acceptance).

The TODO asks for realised rolling return, unrealised P&L, fees, slippage,
sell-off cost and missed opportunity to be **computed separately**.  That
separation is the whole point: a single blended "profit" number is how a
strategy that pays most of its edge to fees and slippage still looks fine.

So nothing here is merged silently.  Each component is its own field, and the
ones that genuinely cannot be derived from the ledger alone are ``None``
rather than ``0``:

- **Unrealised P&L** needs a current price.  Without one it is unknown, not
  zero - reporting zero would say "this position is exactly flat".
- **Slippage** needs the reference price the decision was made at.  The ledger
  only stores the fill, so without a reference there is nothing to compare.
- **Sell-off cost** and **missed gain** need a price path *after* the event.
  The ledger has no future data, and inventing one would be worse than
  omitting it.

Every ``None`` is explained in :attr:`PnlBreakdown.unknowns` so a consumer can
tell "no cost" apart from "not measured".
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from .ledger import PortfolioSnapshot, PortfolioTransaction


_ZERO = Decimal("0")


@dataclass(frozen=True)
class PricePoint:
    """A dated price, used for post-event paths."""

    session: date
    price: Decimal


@dataclass(frozen=True)
class MissedSignal:
    """An entry that was signalled but never filled.

    ``entry_price`` is where it would have been taken; ``path`` is what
    happened afterwards.  Without both, the missed gain stays unknown.
    """

    entry_price: Decimal
    quantity: int
    # A sequence so callers can hand over a list of observations; the breakdown
    # never mutates it.
    path: Sequence[PricePoint] = ()


@dataclass(frozen=True)
class PnlBreakdown:
    """One symbol's P&L, kept in separate components.

    Nothing is folded into anything else.  ``fees_paid`` and
    ``slippage_cost`` are costs a position paid, not adjustments applied
    silently to ``realized_pnl``.
    """

    symbol: str
    realized_pnl: Decimal
    fees_paid: Decimal
    unrealized_pnl: Decimal | None = None
    slippage_cost: Decimal | None = None
    sell_off_cost: Decimal | None = None
    missed_gain: Decimal | None = None
    notes: tuple[str, ...] = ()

    @property
    def unknowns(self) -> tuple[str, ...]:
        """Which components could not be measured, and why."""
        return self.notes

    @property
    def rolling_return(self) -> Decimal:
        """Realised return plus mark-to-market, net of the costs actually paid.

        Components that are unknown contribute nothing rather than an estimate.
        ``unknowns`` says which ones were left out.
        """
        total = self.realized_pnl - self.fees_paid
        if self.unrealized_pnl is not None:
            total += self.unrealized_pnl
        if self.slippage_cost is not None:
            total -= self.slippage_cost
        return total

    @property
    def gross_before_costs(self) -> Decimal:
        """Realised plus unrealised, before any cost is deducted.

        Kept next to ``rolling_return`` on purpose: the gap between the two is
        what fees and slippage actually cost.
        """
        total = self.realized_pnl
        if self.unrealized_pnl is not None:
            total += self.unrealized_pnl
        return total

    def to_dict(self) -> dict[str, Any]:
        return {
            "symbol": self.symbol,
            "realized_pnl": _text(self.realized_pnl),
            "unrealized_pnl": _optional_text(self.unrealized_pnl),
            "fees_paid": _text(self.fees_paid),
            "slippage_cost": _optional_text(self.slippage_cost),
            "sell_off_cost": _optional_text(self.sell_off_cost),
            "missed_gain": _optional_text(self.missed_gain),
            "gross_before_costs": _text(self.gross_before_costs),
            "rolling_return": _text(self.rolling_return),
            "unknowns": list(self.notes),
        }


def _text(value: Decimal) -> str:
    return str(value)


def _optional_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _max_price(points: Sequence[PricePoint]) -> Decimal | None:
    if not points:
        return None
    return max(point.price for point in points)


def _was_rebought(
    snapshot: PortfolioSnapshot,
    *,
    symbol: str,
    strategy_id: str | None,
) -> bool:
    """Whether something was bought again after the last sale.

    Round trips break the "what if we had held" counterfactual: the quantity
    that would have been held is not the sum of the sells, because the position
    was rebuilt in between.
    """
    relevant = sorted(
        (
            tx
            for tx in snapshot.transactions
            if tx.symbol == symbol
            and (strategy_id is None or tx.strategy_id == strategy_id)
        ),
        key=lambda tx: (tx.executed_at, tx.transaction_id),
    )
    last_sell = -1
    for index, tx in enumerate(relevant):
        if tx.side == "sell":
            last_sell = index
    if last_sell < 0:
        return False
    return any(tx.side == "buy" for tx in relevant[last_sell + 1 :])


def compute_pnl(
    snapshot: PortfolioSnapshot,
    *,
    symbol: str,
    strategy_id: str | None = None,
    current_price: Decimal | None = None,
    reference_prices: Mapping[str, Decimal] | None = None,
    post_sell_path: Sequence[PricePoint] | None = None,
    missed_signals: Sequence[MissedSignal] | None = None,
) -> PnlBreakdown:
    """Build the separated P&L for one symbol.

    ``realized_pnl`` and ``fees_paid`` come straight from the ledger and are
    always available.  The rest depend on inputs the ledger does not carry and
    stay ``None`` when those are missing, with a note explaining which.

    ``strategy_id`` narrows the accounting to one strategy's lots and fills.
    It has to be applied to the lots as well as the transactions: two
    strategies can hold the same symbol, and reporting the whole position
    under each of them would count the same shares twice.
    """
    if not symbol:
        raise ValueError("symbol must not be empty")

    notes: list[str] = []

    def owned(tx: PortfolioTransaction) -> bool:
        return tx.symbol == symbol and (
            strategy_id is None or tx.strategy_id == strategy_id
        )

    sells = [tx for tx in snapshot.transactions if owned(tx) and tx.side == "sell"]
    buys = [tx for tx in snapshot.transactions if owned(tx) and tx.side == "buy"]

    proceeds = sum((tx.price * tx.quantity for tx in sells), _ZERO)
    # The cost of what was sold has to come from the consumptions, not from
    # ``Position.realized_cost_basis``: the snapshot drops a position once its
    # lots are empty, so a fully closed symbol has no Position at all and would
    # otherwise report its entire proceeds as profit.
    sell_ids = {tx.transaction_id for tx in sells}
    realized_cost = sum(
        (
            item.cost_basis * item.quantity
            for item in snapshot.consumptions
            if item.sell_transaction_id in sell_ids
        ),
        _ZERO,
    )
    realized_pnl = proceeds - realized_cost

    # Fees are listed on their own rather than netted into the P&L, so the cost
    # of trading is visible next to the result of trading.
    fees_paid = sum((tx.fee for tx in (*buys, *sells)), _ZERO)

    unrealized_pnl: Decimal | None = None
    position = snapshot.position(symbol)
    # Only this strategy's lots may be marked.  ``Position`` covers every lot
    # in the symbol, so using it wholesale would charge one strategy with
    # another's position.
    held_lots = tuple(
        lot
        for lot in (position.lots if position is not None else ())
        if strategy_id is None or lot.strategy_id == strategy_id
    )
    held_quantity = sum(lot.quantity for lot in held_lots)
    if current_price is None:
        notes.append("unrealized_pnl_unknown:no_current_price")
    elif not held_lots or held_quantity == 0:
        # Flat: there is nothing to mark, and zero is the truth, not a guess.
        unrealized_pnl = _ZERO
    else:
        market_value = current_price * held_quantity
        # ``Position.cost_basis`` is the average cost *per share* (and already
        # quantised to a cent), not the cost of the position.  Summing the lots
        # keeps the full precision and avoids that naming trap.
        total_cost = sum((lot.cost for lot in held_lots), _ZERO)
        unrealized_pnl = market_value - total_cost

    # Slippage is measured per fill against the price that fill was decided
    # at, so references are keyed by transaction.  A buy and a sell in the same
    # symbol were decided at different times and cannot share one reference.
    slippage_cost: Decimal | None = None
    references = reference_prices or {}
    priced = [*buys, *sells]
    if not priced:
        slippage_cost = _ZERO
    elif any(tx.transaction_id not in references for tx in priced):
        notes.append("slippage_unknown:no_reference_price")
    else:
        slippage_cost = sum(
            (
                (tx.price - references[tx.transaction_id]) * tx.quantity
                if tx.side == "buy"
                else (references[tx.transaction_id] - tx.price) * tx.quantity
                for tx in priced
            ),
            _ZERO,
        )
        if slippage_cost < _ZERO:
            # Filling better than the reference is luck, not a cost credit to
            # net against real slippage later.
            slippage_cost = _ZERO

    sell_off_cost: Decimal | None = None
    if not sells:
        sell_off_cost = _ZERO
    elif post_sell_path is None or not post_sell_path:
        notes.append("sell_off_cost_unknown:no_post_sell_path")
    else:
        highest = _max_price(post_sell_path)
        if highest is None:
            notes.append("sell_off_cost_unknown:no_post_sell_path")
        elif _was_rebought(snapshot, symbol=symbol, strategy_id=strategy_id):
            # Sold out and bought back in.  "What if we had held" has no single
            # answer here - the position that would have been held was never
            # the sum of the sells - so this stays unmeasured rather than
            # reporting a number built on an impossible position.
            notes.append("sell_off_cost_unknown:repeated_round_trips")
        else:
            # What the sold quantity would have earned if held to the best
            # price seen afterwards.
            sold_quantity = sum(tx.quantity for tx in sells)
            best_value = highest * sold_quantity
            sell_off_cost = best_value - proceeds - sum((tx.fee for tx in sells), _ZERO)
            if sell_off_cost < _ZERO:
                sell_off_cost = _ZERO

    missed_gain: Decimal | None = None
    if not missed_signals:
        missed_gain = _ZERO
    else:
        total = _ZERO
        measurable = False
        for signal in missed_signals:
            highest = _max_price(signal.path)
            if highest is None:
                continue
            measurable = True
            gain = (highest - signal.entry_price) * signal.quantity
            if gain > _ZERO:
                total += gain
        if not measurable:
            notes.append("missed_gain_unknown:no_signal_path")
        else:
            missed_gain = total

    return PnlBreakdown(
        symbol=symbol,
        realized_pnl=realized_pnl,
        fees_paid=fees_paid,
        unrealized_pnl=unrealized_pnl,
        slippage_cost=slippage_cost,
        sell_off_cost=sell_off_cost,
        missed_gain=missed_gain,
        notes=tuple(notes),
    )


def compute_pnl_by_strategy(
    snapshot: PortfolioSnapshot,
    *,
    current_price: Decimal | None = None,
    reference_prices: Mapping[str, Decimal] | None = None,
    post_sell_path: Sequence[PricePoint] | None = None,
    missed_signals: Sequence[MissedSignal] | None = None,
) -> dict[str, PnlBreakdown]:
    """Per-symbol breakdowns keyed by strategy.

    A symbol funded by two strategies is reported under each of them, because
    "which strategy paid the fees" is only answerable per lot -- but each entry
    accounts for **that strategy's own** lots and fills.  Summing the entries
    therefore reproduces the whole position instead of multiplying it.
    """
    result: dict[str, PnlBreakdown] = {}
    strategies = sorted(
        {
            tx.strategy_id
            for tx in snapshot.transactions
            if isinstance(tx.strategy_id, str) and tx.strategy_id
        }
    )
    for strategy in strategies:
        symbols = sorted(
            {tx.symbol for tx in snapshot.transactions if tx.strategy_id == strategy}
        )
        for symbol in symbols:
            breakdown = compute_pnl(
                snapshot,
                symbol=symbol,
                strategy_id=strategy,
                current_price=current_price,
                reference_prices=reference_prices,
                post_sell_path=post_sell_path,
                missed_signals=missed_signals,
            )
            result[f"{strategy}:{symbol}"] = breakdown
    return result


__all__ = [
    "MissedSignal",
    "PnlBreakdown",
    "PricePoint",
    "compute_pnl",
    "compute_pnl_by_strategy",
]
