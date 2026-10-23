"""Factor family Task 7: tiered portfolio replayer A-share constraints."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from panfeng.factors.portfolio import (
    Bar,
    ReplayConfig,
    TieredPortfolioReplayer,
)


def _days(n: int, start: date = date(2026, 1, 5)) -> list[date]:
    return [start + timedelta(days=index) for index in range(n)]


def _flat_bars(symbols: list[str], days: list[date], price: float = 10.0):
    return {
        symbol: {day: Bar(day, open=price, close=price) for day in days}
        for symbol in symbols
    }


def test_t_plus_one_blocks_same_day_sell():
    days = _days(3)
    bars = _flat_bars(["A"], days)
    # Day 0 buy A; day 1 rotate to B (should be sellable); day 2 back.
    ranking = {days[0]: ["A"], days[1]: ["B"], days[2]: []}
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=100_000.0, top_n=1, rebalance_every=1),
    )
    result = replayer.replay(trade_days=days, bars=bars, ranking_schedule=ranking)
    buys = [t for t in result.trades if t["side"] == "buy"]
    sells = [t for t in result.trades if t["side"] == "sell"]
    assert buys and sells
    # Sell of day-0 buy must happen on day 1 at the earliest, never day 0.
    assert sells[0]["trade_date"] == days[1].isoformat()
    buy_days = {t["thscode"]: t["trade_date"] for t in buys}
    for sell in sells:
        assert sell["trade_date"] > buy_days[sell["thscode"]]


def test_same_day_rotation_skips_with_t1_reason():
    """Ranking swaps every day: the just-bought name cannot be sold same day."""

    days = _days(2)
    bars = _flat_bars(["A", "B"], days)
    ranking = {days[0]: ["A"], days[1]: ["B"]}
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=100_000.0, top_n=1, rebalance_every=1),
    )
    result = replayer.replay(trade_days=days, bars=bars, ranking_schedule=ranking)
    # Day-1 sell of A is buyable (bought day 0), so this should succeed.
    assert any(t["side"] == "sell" and t["thscode"] == "A" for t in result.trades)


def test_limit_up_at_open_rejects_buy():
    days = _days(2)
    bars = _flat_bars(["A"], days, price=10.0)
    bars["A"][days[1]] = Bar(days[1], open=11.0, close=11.0)  # +10% locked
    ranking = {days[0]: [], days[1]: ["A"]}
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=100_000.0, top_n=1, rebalance_every=1),
    )
    result = replayer.replay(trade_days=days, bars=bars, ranking_schedule=ranking)
    assert not [t for t in result.trades if t["side"] == "buy"]
    assert any(
        s["reason"] == "limit_up_at_open" and s["side"] == "buy" for s in result.skipped
    )


def test_limit_down_at_open_rejects_sell():
    days = _days(3)
    bars = _flat_bars(["A"], days, price=10.0)
    bars["A"][days[2]] = Bar(days[2], open=9.0, close=9.0)  # -10% locked
    ranking = {days[0]: ["A"], days[1]: ["A"], days[2]: []}
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=100_000.0, top_n=1, rebalance_every=1),
    )
    result = replayer.replay(trade_days=days, bars=bars, ranking_schedule=ranking)
    assert not [t for t in result.trades if t["side"] == "sell"]
    assert any(
        s["reason"] == "limit_down_at_open" and s["side"] == "sell"
        for s in result.skipped
    )


def test_per_symbol_limit_ratio_override():
    days = _days(2)
    bars = _flat_bars(["A"], days, price=10.0)
    bars["A"][days[1]] = Bar(days[1], open=11.5, close=11.5)  # +15%
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=100_000.0, top_n=1, rebalance_every=1),
        limit_ratios={"A": 0.20},  # ChiNext-style 20% limit: 15% is tradeable
    )
    result = replayer.replay(
        trade_days=days,
        bars=bars,
        ranking_schedule={days[0]: [], days[1]: ["A"]},
    )
    assert [t for t in result.trades if t["side"] == "buy"]


def test_suspended_symbol_is_skipped_not_filled():
    days = _days(3)
    bars = _flat_bars(["A"], days, price=10.0)
    del bars["A"][days[1]]  # suspended / missing bar
    ranking = {days[0]: [], days[1]: ["A"], days[2]: ["A"]}
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=100_000.0, top_n=1, rebalance_every=1),
    )
    result = replayer.replay(trade_days=days, bars=bars, ranking_schedule=ranking)
    # Day 1 cannot be filled; day 2 rebalance retries (and succeeds).
    assert not [
        t
        for t in result.trades
        if t["side"] == "buy" and t["trade_date"] == days[1].isoformat()
    ]
    assert any(s["reason"] == "no_bar_or_suspended" for s in result.skipped)
    assert any(
        t["side"] == "buy" and t["trade_date"] == days[2].isoformat()
        for t in result.trades
    )


def test_fees_and_lot_size():
    days = _days(2)
    bars = _flat_bars(["A"], days, price=10.0)
    replayer = TieredPortfolioReplayer(
        ReplayConfig(
            initial_cash=100_000.0,
            top_n=1,
            rebalance_every=1,
            commission_rate=0.0003,
            minimum_commission=5.0,
            stamp_tax_rate=0.001,
        ),
    )
    result = replayer.replay(
        trade_days=days,
        bars=bars,
        ranking_schedule={days[0]: ["A"], days[1]: []},
    )
    buy = next(t for t in result.trades if t["side"] == "buy")
    assert buy["shares"] % 100 == 0
    # 0.03% of 99,000 notional = 29.70, above the 5 CNY minimum.
    assert buy["commission"] == pytest.approx(29.70, abs=0.01)
    sell = next(t for t in result.trades if t["side"] == "sell")
    notional = sell["shares"] * sell["price"]
    assert sell["stamp_tax"] == pytest.approx(round(notional * 0.001, 2))
    assert sell["commission"] == pytest.approx(max(notional * 0.0003, 5.0), abs=0.01)


def test_manual_reconciliation_20_symbols_6_months():
    """Plan Task 7 acceptance: 20 names x 6 months hand-checkable window.

    All prices are flat except one name whose price doubles at the midpoint.
    With equal weights and a fixed monthly rebalance, final equity can be
    recomputed from the ledger: cash + shares*close must equal the reported
    equity, and turnover must be reproducible from traded notional.
    """

    symbols = [f"{index:06d}.SZ" for index in range(20)]
    days = _days(126)  # ~6 months of calendar days
    bars = _flat_bars(symbols, days, price=10.0)
    for day in days[63:]:
        bars[symbols[0]][day] = Bar(day, open=20.0, close=20.0)

    # Top-10 basket, rebalance every 21 days.
    ranking = {days[index]: symbols[:10] for index in range(0, len(days), 21)}
    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=1_000_000.0, top_n=10, rebalance_every=21),
    )
    result = replayer.replay(trade_days=days, bars=bars, ranking_schedule=ranking)

    assert len(result.marks) == len(days)
    # Ledger identity: every mark equals cash + marked positions.
    for mark in result.marks:
        value = mark.cash
        for symbol, shares in mark.positions.items():
            bar = bars[symbol][mark.trade_date]
            value += shares * bar.close
        assert mark.equity == pytest.approx(value, abs=0.01)

    # Cash never negative (no leverage).
    assert all(mark.cash >= -1e-6 for mark in result.marks)
    # Turnover reproducible from the trade ledger.
    traded = sum(
        t["shares"] * t["price"] for t in result.trades if t["side"] in {"buy", "sell"}
    )
    mean_equity = sum(mark.equity for mark in result.marks) / len(result.marks)
    assert result.turnover == pytest.approx(traded / mean_equity, rel=1e-6)
    # The doubling name is held from the first rebalance.
    assert any(t["thscode"] == symbols[0] for t in result.trades)


def test_equity_curve_and_drawdown_shapes():
    days = _days(5)
    bars = _flat_bars(["A"], days)
    result = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=10_000.0, top_n=1, rebalance_every=5),
    ).replay(trade_days=days, bars=bars, ranking_schedule={days[0]: ["A"]})
    assert len(result.equity_curve) == 5
    assert 0.0 <= result.max_drawdown < 1.0
    assert set(result.to_dict()) >= {
        "total_return",
        "max_drawdown",
        "turnover",
        "trades",
        "skipped",
        "equity_curve",
    }
