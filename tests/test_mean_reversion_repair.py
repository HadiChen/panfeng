"""Batch 39 mean_reversion_repair backtest strategy guards (TODO:734-735)."""

from __future__ import annotations

from datetime import date

import pandas as pd


from panfeng.backtesting.engine import BACKTEST_STRATEGIES
from panfeng.backtesting.feeds import BENCHMARK_SYMBOL
from panfeng.backtesting.strategies import MeanReversionRepairStrategy

from tests.test_backtest_strategies import (  # noqa: F401  (harness reuse)
    make_feature_frame,
    run_strategy,
    replace_row,
)

BENCH = dict(close=120.0, ma20=110.0, ma60=100.0)


def _rows():
    """65 行合成日线：下跌末端减速 + 信号日从下站回 MA5 + RSI 触底回升。

    信号在第 63 行（0 基），第 64 行提供下一开盘成交；MA60 前段陡跌、末端
    降幅逐日收窄（-0.05 → -0.005）构成"斜率减速"。
    """

    ma60_tail = {
        57: 100.15,
        58: 100.10,
        59: 100.06,
        60: 100.03,
        61: 100.01,
        62: 100.00,
        63: 99.995,
        64: 99.995,
    }
    rows = []
    for i in range(65):
        day = (pd.Timestamp("2026-01-01") + pd.Timedelta(days=i)).date().isoformat()
        ma60 = ma60_tail.get(i, 100.15 + (57 - i) * 0.06)
        rows.append(
            {
                "trade_date": day,
                "open": 100.0,
                "high": 100.2,
                "low": 99.8,
                "close": 100.0,
                "volume": 1000.0,
                "ma5": 100.4,
                "ma20": 99.0,
                "ma60": ma60,
                "rsi14": 50.0,
            }
        )
    # 信号日（63）：昨收在昨 MA5 下、今收站回；RSI 34 → 36；收盘未创 20 日新低。
    rows[62].update(close=100.0, ma5=100.4, rsi14=34.0)
    rows[63].update(
        open=100.3,
        high=100.5,
        low=100.1,
        close=100.3,
        ma5=100.1,
        rsi14=36.0,
    )
    # 第 64 行：下一开盘，等价于信号次日成交。
    rows[64].update(open=100.3, high=100.4, low=100.0, close=100.2, ma5=100.15)
    return rows


def _bench_feed():
    rows = [
        {
            "trade_date": row["trade_date"],
            "open": BENCH["close"],
            "high": BENCH["close"],
            "low": BENCH["close"],
            "close": BENCH["close"],
            "volume": 10000.0,
            "ma5": BENCH["close"],
            "ma20": BENCH["ma20"],
            "ma60": BENCH["ma60"],
            "rsi14": 55.0,
        }
        for row in _rows()
    ]
    return make_feature_frame(BENCHMARK_SYMBOL, rows, tradable=False)


def test_registered_in_backtest_strategies():
    assert BACKTEST_STRATEGIES["mean_reversion_repair"] is MeanReversionRepairStrategy


def test_enters_on_deceleration_reclaim_and_rsi_turn():
    strategy = run_strategy(
        MeanReversionRepairStrategy,
        [_bench_feed(), make_feature_frame("600000.SH", _rows())],
        position_cash_pct=0.1,
        max_positions=1,
    )
    buys = [event for event in strategy.order_events if event["side"] == "buy"]
    assert len(buys) == 1
    assert buys[0]["status"] == "Completed"
    assert buys[0]["signal_date"] == date(2026, 3, 5)  # 信号在倒数第二行


def test_no_entry_without_rsi_bottom_turn():
    rows = _rows()
    rows[62].update(rsi14=60.0)
    rows[63].update(rsi14=61.0)
    strategy = run_strategy(
        MeanReversionRepairStrategy,
        [_bench_feed(), make_feature_frame("600000.SH", rows)],
        position_cash_pct=0.1,
        max_positions=1,
    )
    assert strategy.order_events == []


def test_exit_on_invalidation_break_even_above_ma20():
    rows = _rows()
    rows.extend(
        [
            {
                "trade_date": "2026-03-07",
                "open": 99.7,
                "high": 99.8,
                "low": 99.5,
                "close": 99.7,  # 高于 MA20=99.0 但跌破入场时 20 日收盘低点 100.0
                "volume": 1000.0,
                "ma5": 100.15,
                "ma20": 99.0,
                "ma60": 99.995,
                "rsi14": 36.0,
            },
            {
                "trade_date": "2026-03-08",
                "open": 99.6,
                "high": 99.7,
                "low": 99.4,
                "close": 99.5,
                "volume": 1000.0,
                "ma5": 100.1,
                "ma20": 99.0,
                "ma60": 99.995,
                "rsi14": 36.0,
            },
        ]
    )
    strategy = run_strategy(
        MeanReversionRepairStrategy,
        [_bench_feed(), make_feature_frame("600000.SH", rows)],
        position_cash_pct=0.1,
        max_positions=1,
    )
    sides = [event["side"] for event in strategy.order_events]
    assert sides == ["buy", "sell"], strategy.order_events
