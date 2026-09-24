"""P1-4: realised, unrealised, fees, slippage, sell-off and missed, separately.

The point of these tests is that the components stay separate.  A blended
"profit" figure hides the fact that fees and slippage ate the edge, so every
assertion here names a single component.

The second half is about honesty: the ledger carries neither a current price
nor any future path, so unrealised P&L, sell-off cost and missed gain must
come back ``None`` (with a note) rather than a confident zero.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal

from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.pnl import (
    MissedSignal,
    PricePoint,
    compute_pnl,
    compute_pnl_by_strategy,
)
import pytest


TZ = timezone.utc
SYMBOL = "600000.SH"


def ts(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=TZ)


def calendar() -> TradingCalendar:
    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
            "2026-09-24": ("preopen", "intraday", "close"),
        }
    )


def tx(
    tx_id: str,
    *,
    side: str,
    day: int,
    quantity: int = 300,
    price: str = "10",
    fee: str = "0",
    role: str = "trading",
    strategy_id: str = "swing_trade",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=tx_id,
        symbol=SYMBOL,
        side=side,
        quantity=quantity,
        price=Decimal(price),
        executed_at=ts(day, 10 if side == "buy" else 14),
        role=role,
        strategy_id=strategy_id,
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon="swing_position",
        source_action_id=None,
        fee=Decimal(fee),
    )


def ledger(*transactions: PortfolioTransaction) -> LotLedger:
    result = LotLedger(starting_cash=Decimal("100000"), calendar=calendar())
    for item in transactions:
        result.record(item)
    return result


def snapshot(*transactions: PortfolioTransaction):
    return ledger(*transactions).snapshot_at(ts(24, 15))


# --------------------------------------------------------------------------- #
# Realised P&L and fees stay separate
# --------------------------------------------------------------------------- #


def test_realized_pnl_is_proceeds_minus_the_cost_of_what_was_sold() -> None:
    """Buy 300 @10, sell 300 @13: realised is 900, before any fee."""
    snap = snapshot(
        tx("b", side="buy", day=21), tx("s", side="sell", day=22, price="13")
    )
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.realized_pnl == Decimal("900")


def test_fees_are_reported_separately_and_not_netted_into_realized() -> None:
    """A 20 fee on each side leaves realised at 900 and fees at 40.

    If fees were folded into the P&L this test could not tell them apart, and
    a strategy that trades its edge away would look identical to a good one.
    """
    snap = snapshot(
        tx("b", side="buy", day=21, fee="20"),
        tx("s", side="sell", day=22, price="13", fee="20"),
    )
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.realized_pnl == Decimal("900")
    assert result.fees_paid == Decimal("40")
    assert result.rolling_return == Decimal("860")
    assert result.gross_before_costs == Decimal("900")


def test_a_partial_sell_only_realises_the_sold_portion() -> None:
    """Buy 500, sell 200: only the sold 200 counts as realised."""
    snap = snapshot(
        tx("b", side="buy", day=21, quantity=500),
        tx("s", side="sell", day=22, quantity=200, price="13"),
    )
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.realized_pnl == Decimal("600")  # 200 * (13 - 10)


def test_a_flat_symbol_has_zero_realized_and_measurable_unrealized() -> None:
    snap = snapshot(
        tx("b", side="buy", day=21), tx("s", side="sell", day=22, price="10")
    )
    result = compute_pnl(snap, symbol=SYMBOL, current_price=Decimal("10"))

    assert result.realized_pnl == Decimal("0")
    # Flat means zero unrealised, and that is a fact rather than a guess.
    assert result.unrealized_pnl == Decimal("0")


# --------------------------------------------------------------------------- #
# Unrealised P&L
# --------------------------------------------------------------------------- #


def test_unrealized_pnl_marks_the_remaining_lots() -> None:
    """Buy 500 @10, sell 200 @13, mark the rest at 12."""
    snap = snapshot(
        tx("b", side="buy", day=21, quantity=500),
        tx("s", side="sell", day=22, quantity=200, price="13"),
    )
    result = compute_pnl(snap, symbol=SYMBOL, current_price=Decimal("12"))

    # 300 remaining, cost 10 each, marked at 12.
    assert result.unrealized_pnl == Decimal("600")


def test_unrealized_pnl_is_unknown_without_a_current_price() -> None:
    """No price means unknown -- not zero, which would claim "exactly flat"."""
    snap = snapshot(tx("b", side="buy", day=21))
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.unrealized_pnl is None
    assert "unrealized_pnl_unknown:no_current_price" in result.unknowns


def test_rolling_return_includes_unrealized_when_it_is_known() -> None:
    snap = snapshot(
        tx("b", side="buy", day=21, quantity=500, fee="10"),
        tx("s", side="sell", day=22, quantity=200, price="13", fee="10"),
    )
    result = compute_pnl(snap, symbol=SYMBOL, current_price=Decimal("12"))

    # 600 realised + 600 unrealised - 20 fees
    assert result.rolling_return == Decimal("1180")


# --------------------------------------------------------------------------- #
# Slippage
# --------------------------------------------------------------------------- #


def test_slippage_uses_the_reference_price_the_decision_was_made_at() -> None:
    """Bought at 10.2 against a 10.0 reference: 0.2 * 300 of slippage."""
    snap = snapshot(tx("b", side="buy", day=21, price="10.2"))
    result = compute_pnl(snap, symbol=SYMBOL, reference_prices={"b": Decimal("10")})

    assert result.slippage_cost == Decimal("60")


def test_slippage_counts_against_a_sell_that_filled_below_reference() -> None:
    snap = snapshot(
        tx("b", side="buy", day=21),
        tx("s", side="sell", day=22, price="12.8"),
    )
    result = compute_pnl(
        snap, symbol=SYMBOL, reference_prices={"b": Decimal("10"), "s": Decimal("13")}
    )

    assert result.slippage_cost == Decimal("60")  # (13 - 12.8) * 300


def test_slippage_is_unknown_without_a_reference_price() -> None:
    """The ledger stores fills only; without a reference there is nothing
    to compare, and claiming zero slippage would be a measurement we did not
    make."""
    snap = snapshot(tx("b", side="buy", day=21))
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.slippage_cost is None
    assert "slippage_unknown:no_reference_price" in result.unknowns


def test_filling_better_than_reference_is_not_negative_slippage() -> None:
    """A better fill is luck, not a cost credit to net against real slippage."""
    snap = snapshot(tx("b", side="buy", day=21, price="9.5"))
    result = compute_pnl(snap, symbol=SYMBOL, reference_prices={"b": Decimal("10")})

    assert result.slippage_cost == Decimal("0")


# --------------------------------------------------------------------------- #
# Sell-off cost (selling too early)
# --------------------------------------------------------------------------- #


def test_sell_off_cost_measures_what_holding_would_have_earned() -> None:
    """Sold at 13; it then went to 15. The 2 per share given up is the cost."""
    snap = snapshot(
        tx("b", side="buy", day=21), tx("s", side="sell", day=22, price="13")
    )
    result = compute_pnl(
        snap,
        symbol=SYMBOL,
        post_sell_path=[
            PricePoint(date(2026, 9, 23), Decimal("14")),
            PricePoint(date(2026, 9, 24), Decimal("15")),
        ],
    )

    assert result.sell_off_cost == Decimal("600")  # 300 * (15 - 13)


def test_sell_off_cost_is_unknown_without_a_path_after_the_sale() -> None:
    snap = snapshot(
        tx("b", side="buy", day=21), tx("s", side="sell", day=22, price="13")
    )
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.sell_off_cost is None
    assert "sell_off_cost_unknown:no_post_sell_path" in result.unknowns


def test_no_sale_means_no_sell_off_cost() -> None:
    """Nothing was sold, so there is nothing to have sold too early."""
    snap = snapshot(tx("b", side="buy", day=21))
    result = compute_pnl(snap, symbol=SYMBOL)

    assert result.sell_off_cost == Decimal("0")


def test_sell_off_cost_is_unmeasured_after_a_round_trip() -> None:
    """Sold out, bought back, sold again: "what if we had held" has no answer.

    The position that would have been held was never the sum of the sells, so
    multiplying that sum by the later high would credit the strategy with
    shares it never held at once.  Unmeasured beats invented.
    """
    snap = snapshot(
        tx("b1", side="buy", day=21),
        tx("s1", side="sell", day=22, price="13"),
        tx("b2", side="buy", day=23),
    )
    result = compute_pnl(
        snap,
        symbol=SYMBOL,
        post_sell_path=[PricePoint(date(2026, 9, 24), Decimal("20"))],
    )

    assert result.sell_off_cost is None
    assert "sell_off_cost_unknown:repeated_round_trips" in result.unknowns


def test_a_price_that_never_exceeds_the_sale_has_no_sell_off_cost() -> None:
    snap = snapshot(
        tx("b", side="buy", day=21), tx("s", side="sell", day=22, price="13")
    )
    result = compute_pnl(
        snap,
        symbol=SYMBOL,
        post_sell_path=[PricePoint(date(2026, 9, 23), Decimal("12"))],
    )

    assert result.sell_off_cost == Decimal("0")


# --------------------------------------------------------------------------- #
# Missed opportunity
# --------------------------------------------------------------------------- #


def test_missed_gain_measures_an_entry_that_was_never_filled() -> None:
    snap = snapshot()  # no transactions at all
    result = compute_pnl(
        snap,
        symbol=SYMBOL,
        missed_signals=[
            MissedSignal(
                entry_price=Decimal("10"),
                quantity=300,
                path=[
                    PricePoint(date(2026, 9, 22), Decimal("11")),
                    PricePoint(date(2026, 9, 23), Decimal("13")),
                ],
            )
        ],
    )

    assert result.missed_gain == Decimal("900")  # 300 * (13 - 10)


def test_missed_gain_is_unknown_when_the_signal_has_no_path() -> None:
    snap = snapshot()
    result = compute_pnl(
        snap,
        symbol=SYMBOL,
        missed_signals=[MissedSignal(entry_price=Decimal("10"), quantity=300)],
    )

    assert result.missed_gain is None
    assert "missed_gain_unknown:no_signal_path" in result.unknowns


def test_missed_gain_ignores_signals_that_would_have_lost() -> None:
    """Missed gains are about forgone upside, not avoided losses."""
    snap = snapshot()
    result = compute_pnl(
        snap,
        symbol=SYMBOL,
        missed_signals=[
            MissedSignal(
                entry_price=Decimal("10"),
                quantity=300,
                path=[PricePoint(date(2026, 9, 22), Decimal("9"))],
            )
        ],
    )

    assert result.missed_gain == Decimal("0")


# --------------------------------------------------------------------------- #
# Per-strategy and determinism
# --------------------------------------------------------------------------- #


def test_pnl_is_reported_per_strategy() -> None:
    snap = snapshot(
        tx("b1", side="buy", day=21, strategy_id="alpha"),
        tx("b2", side="buy", day=21, strategy_id="beta"),
    )
    result = compute_pnl_by_strategy(snap, current_price=Decimal("11"))

    assert set(result) == {f"alpha:{SYMBOL}", f"beta:{SYMBOL}"}


def test_two_strategies_in_one_symbol_do_not_double_count() -> None:
    """The regression this file needed.

    Both strategies hold 300 shares of the same symbol at 10, marked at 11.
    Each is up 300 -- not 600.  An earlier version divided the work by symbol
    only, so every strategy reported the whole position and two strategies
    holding one symbol counted its shares twice.

    The original test only asserted that the keys existed, which is why the
    doubling survived a green suite: asserting the *numbers* is what catches
    it, and asserting that they add up to the whole is what proves the split
    is exhaustive rather than merely small.
    """
    snap = snapshot(
        tx("b1", side="buy", day=21, strategy_id="alpha"),
        tx("b2", side="buy", day=21, strategy_id="beta"),
    )
    result = compute_pnl_by_strategy(snap, current_price=Decimal("11"))

    alpha = result[f"alpha:{SYMBOL}"]
    beta = result[f"beta:{SYMBOL}"]
    assert alpha.unrealized_pnl == Decimal("300")
    assert beta.unrealized_pnl == Decimal("300")
    # Together they must reproduce the whole position, not exceed it.
    assert alpha.unrealized_pnl + beta.unrealized_pnl == Decimal("600")
    assert compute_pnl(
        snap, symbol=SYMBOL, current_price=Decimal("11")
    ).unrealized_pnl == Decimal("600")


def test_a_strategy_only_pays_for_its_own_fills() -> None:
    """Fees follow the lots: one strategy's trade does not charge another."""
    snap = snapshot(
        tx("b1", side="buy", day=21, strategy_id="alpha", fee="30"),
        tx("b2", side="buy", day=21, strategy_id="beta", fee="5"),
    )
    result = compute_pnl_by_strategy(snap, current_price=Decimal("10"))

    assert result[f"alpha:{SYMBOL}"].fees_paid == Decimal("30")
    assert result[f"beta:{SYMBOL}"].fees_paid == Decimal("5")


def test_selling_one_strategy_leaves_the_other_unaffected() -> None:
    """Realised P&L belongs to the strategy that owned the lots sold."""
    snap = snapshot(
        tx("b1", side="buy", day=21, strategy_id="alpha"),
        tx("b2", side="buy", day=21, strategy_id="beta"),
        tx("s1", side="sell", day=22, price="13", strategy_id="alpha"),
    )
    result = compute_pnl_by_strategy(snap, current_price=Decimal("11"))

    alpha = result[f"alpha:{SYMBOL}"]
    beta = result[f"beta:{SYMBOL}"]
    # alpha sold out: 300 * (13 - 10), and holds nothing more.
    assert alpha.realized_pnl == Decimal("900")
    assert alpha.unrealized_pnl == Decimal("0")
    # beta never sold and still holds its 300 at 10, marked at 11.
    assert beta.realized_pnl == Decimal("0")
    assert beta.unrealized_pnl == Decimal("300")


def test_the_same_snapshot_always_produces_the_same_breakdown() -> None:
    snap = snapshot(
        tx("b", side="buy", day=21, quantity=500, fee="10"),
        tx("s", side="sell", day=22, quantity=200, price="13", fee="10"),
    )
    first = compute_pnl(snap, symbol=SYMBOL, current_price=Decimal("12"))
    second = compute_pnl(snap, symbol=SYMBOL, current_price=Decimal("12"))

    assert first == second
    assert first.to_dict() == second.to_dict()


def test_serialisation_keeps_unknowns_distinguishable_from_zero() -> None:
    """A consumer has to be able to tell "measured as zero" from "not
    measured", so nulls survive serialisation."""
    snap = snapshot(tx("b", side="buy", day=21))
    payload = compute_pnl(snap, symbol=SYMBOL).to_dict()

    assert payload["unrealized_pnl"] is None
    assert payload["slippage_cost"] is None
    assert payload["fees_paid"] == "0"
    assert payload["unknowns"]


def test_an_unknown_symbol_raises() -> None:
    with pytest.raises(ValueError, match="symbol must not be empty"):
        compute_pnl(snapshot(), symbol="")


# --------------------------------------------------------------------------- #
# Fully closed positions
# --------------------------------------------------------------------------- #


def test_a_fully_closed_position_still_costs_what_it_cost() -> None:
    """Closing everything out must not turn the whole proceeds into profit.

    The snapshot drops a position once it has no lots left, so
    ``Position.realized_cost_basis`` is unreachable for a closed symbol.
    Reading the cost from the lot consumptions is what keeps this honest: the
    answer here is 900, not the 3900 you get by forgetting the entry price.
    """
    snap = snapshot(
        tx("b", side="buy", day=21), tx("s", side="sell", day=22, price="13")
    )

    assert snap.position(SYMBOL) is None  # the trap: no Position survives

    result = compute_pnl(snap, symbol=SYMBOL)
    assert result.realized_pnl == Decimal("900")

    # Marking a closed position is zero, and that is a fact not a guess.
    marked = compute_pnl(snap, symbol=SYMBOL, current_price=Decimal("13"))
    assert marked.unrealized_pnl == Decimal("0")
