"""PT-5: the P&L replay recomputes the account from its fills alone.

Every expected amount below is derived here by hand from the published fee
caliber, never by calling the module under test.  The replay must match FIFO
lot matching, split fees pro rata by quantity, keep the fee residual exact,
and refuse a history that sells what it never bought.
"""

from __future__ import annotations

from decimal import Decimal
import json

import pytest

from panfeng.execution.pnl import PnlError, replay_pnl


def _buy(
    symbol: str = "000426.SZ",
    quantity: int = 100,
    price: str = "10",
    fee: str = "5",
    at: str = "2026-10-19T09:31:00+08:00",
    role: str = "trading",
    strategy: str = "ma5_pullback_right_side",
) -> dict:
    return {
        "symbol": symbol,
        "side": "buy",
        "role": role,
        "strategy_id": strategy,
        "executed_at": at,
        "quantity": quantity,
        "price": Decimal(price),
        "fee": Decimal(fee),
    }


def _sell(
    symbol: str = "000426.SZ",
    quantity: int = 100,
    price: str = "11",
    fee: str = "5.51",
    at: str = "2026-10-20T09:31:00+08:00",
    role: str = "trading",
    strategy: str = "ma5_pullback_right_side",
) -> dict:
    return {
        "symbol": symbol,
        "side": "sell",
        "role": role,
        "strategy_id": strategy,
        "executed_at": at,
        "quantity": quantity,
        "price": Decimal(price),
        "fee": Decimal(fee),
    }


def test_one_buy_one_sell_realizes_the_exact_pnl():
    report = replay_pnl(
        [_buy(price="10", fee="5"), _sell(price="11", fee="5.51")],
        initial_cash=Decimal("100000"),
    )
    # cost = 100*10 + 5 = 1005; proceeds = 100*11 - 5.51 = 1094.49
    assert len(report.closed_trades) == 1
    trade = report.closed_trades[0]
    assert trade.cost == Decimal("1005.00")
    assert trade.proceeds == Decimal("1094.49")
    assert trade.pnl == Decimal("89.49")
    assert report.realized_pnl == Decimal("89.49")
    assert report.wins == 1 and report.losses == 0
    assert report.win_rate == Decimal("1.0000")


def test_a_partial_close_splits_fees_and_keeps_the_residual_exact():
    report = replay_pnl(
        [
            _buy(quantity=300, price="10", fee="10"),
            _sell(quantity=100, price="11", fee="3", at="2026-10-20T09:31:00+08:00"),
            _sell(quantity=100, price="11", fee="3", at="2026-10-21T09:31:00+08:00"),
            _sell(quantity=100, price="11", fee="3", at="2026-10-22T09:31:00+08:00"),
        ],
        initial_cash=Decimal("100000"),
    )
    # Buy fee 10 over 300 shares: each partial close pays its fixed share
    # cents(10 * 100/300) = 3.33, and the final match takes the remainder
    # 3.34 -- so the three shares add back to 10.00 exactly, and the split
    # would come out the same no matter what order the sells arrived in.
    costs = [trade.cost for trade in report.closed_trades]
    assert costs == [Decimal("1003.33"), Decimal("1003.33"), Decimal("1003.34")]
    assert sum(costs) == Decimal("3010.00")
    proceeds = [trade.proceeds for trade in report.closed_trades]
    assert proceeds == [Decimal("1097.00"), Decimal("1097.00"), Decimal("1097.00")]
    assert report.realized_pnl == sum(
        (trade.pnl for trade in report.closed_trades), Decimal("0")
    )
    assert report.open_positions == ()


def test_fifo_consumes_the_oldest_lot_first():
    report = replay_pnl(
        [
            _buy(price="10", fee="0", at="2026-10-19T09:31:00+08:00"),
            _buy(price="12", fee="0", at="2026-10-19T14:00:00+08:00"),
            _sell(price="15", fee="0", at="2026-10-20T09:31:00+08:00"),
        ],
        initial_cash=Decimal("100000"),
    )
    assert len(report.closed_trades) == 1
    assert report.closed_trades[0].cost == Decimal("1000.00")  # the 10 lot
    assert len(report.open_positions) == 1
    assert report.open_positions[0].cost == Decimal("1200.00")


def test_buckets_do_not_leak_across_strategies():
    with pytest.raises(PnlError, match="exceeds the open lots"):
        replay_pnl(
            [
                _buy(strategy="ma5_pullback_right_side"),
                _sell(strategy="trend_breakout_pullback"),
            ],
            initial_cash=Decimal("100000"),
        )


def test_a_sell_beyond_what_was_bought_is_a_broken_history():
    with pytest.raises(PnlError, match="exceeds the open lots"):
        replay_pnl([_sell(quantity=200)], initial_cash=Decimal("100000"))


def test_win_rate_and_drawdown_come_from_the_curve():
    report = replay_pnl(
        [
            _buy(symbol="000426.SZ"),
            _sell(symbol="000426.SZ", price="11", fee="0"),  # +95.00
            _buy(symbol="000603.SZ"),
            _sell(
                symbol="000603.SZ",
                price="9.5",
                fee="0",
                at="2026-10-21T09:31:00+08:00",
            ),  # -55.00
        ],
        initial_cash=Decimal("100000"),
    )
    assert report.wins == 1 and report.losses == 1
    assert report.win_rate == Decimal("0.5000")
    # Peak +95, trough +40 -> drawdown 55.
    assert report.max_drawdown == Decimal("55.00")
    assert report.realized_pnl == Decimal("40.00")


def test_drawdown_counts_losses_that_come_before_any_gain():
    # First trade loses 50; there was never a peak above zero.  The drawdown
    # must still be 50 -- a curve that starts underwater is underwater.
    report = replay_pnl(
        [
            _buy(symbol="000426.SZ"),
            _sell(symbol="000426.SZ", price="9.5", fee="0"),  # -55.00
            _buy(symbol="000603.SZ"),
            _sell(
                symbol="000603.SZ",
                price="10.3",
                fee="0",
                at="2026-10-21T09:31:00+08:00",
            ),  # +25.00
        ],
        initial_cash=Decimal("100000"),
    )
    assert report.realized_pnl == Decimal("-30.00")
    assert report.max_drawdown == Decimal("55.00")


def test_an_empty_history_is_a_zero_report_not_an_error():
    report = replay_pnl([], initial_cash=Decimal("100000"))
    assert report.realized_pnl == Decimal("0")
    assert report.closed_trades == ()
    assert report.open_positions == ()
    assert report.win_rate is None
    assert report.max_drawdown == Decimal("0")


def test_malformed_rows_are_refused():
    with pytest.raises(PnlError, match="side"):
        replay_pnl([_buy() | {"side": "hold"}], initial_cash=Decimal("100000"))
    with pytest.raises(PnlError, match="quantity"):
        replay_pnl([_buy() | {"quantity": 0}], initial_cash=Decimal("100000"))
    with pytest.raises(PnlError, match="fee"):
        replay_pnl([_buy() | {"fee": "-1"}], initial_cash=Decimal("100000"))
    with pytest.raises(PnlError, match="price"):
        replay_pnl(
            [_buy() | {"price": "10"} | {"price": None}], initial_cash=Decimal("100000")
        )


def test_the_report_survives_json():
    report = replay_pnl(
        [_buy(), _sell(price="11", fee="5.51")], initial_cash=Decimal("100000")
    )
    payload = json.dumps(report.to_dict(), allow_nan=False)
    restored = json.loads(payload)
    assert restored["realized_pnl"] == "89.49"
    assert restored["closed_trades"][0]["pnl"] == "89.49"


def test_a_sell_split_across_lots_takes_the_exact_fee_remainder():
    """One sell of 300 across three 100-share lots, fee 1.  Shares of
    1/3 rounded are 0.33 each; the block that closes the sell must take the
    exact remainder 0.34 so the three proceeds add back to the whole fee."""

    report = replay_pnl(
        [
            _buy(price="10", fee="1", at="2026-10-19T09:31:00+08:00"),
            _buy(price="10", fee="0", at="2026-10-19T10:31:00+08:00"),
            _buy(price="10", fee="0", at="2026-10-19T11:31:00+08:00"),
            _sell(
                price="11",
                fee="1",
                at="2026-10-21T09:31:00+08:00",
                quantity=300,
            ),
        ],
        initial_cash=Decimal("100000"),
    )
    assert len(report.closed_trades) == 3
    # 0.33 + 0.33 + 0.34 == 1.00: exact, whatever the split order was.
    assert sum((trade.proceeds for trade in report.closed_trades), Decimal("0")) == (
        Decimal("3300.00") - Decimal("1.00")
    )
    assert report.closed_trades[-1].proceeds == Decimal("1099.66")
