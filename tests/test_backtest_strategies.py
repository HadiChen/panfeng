from __future__ import annotations

from datetime import date

import backtrader as bt
import pandas as pd
import pytest

from panfeng.backtesting.brokers import AShareBroker
from panfeng.backtesting.feeds import BENCHMARK_SYMBOL
from panfeng.backtesting.strategies import (
    MA5PullbackRightSideStrategy,
    SectorPrelaunchStarterStrategy,
    TrendBreakoutPullbackStrategy,
)
from panfeng.backtesting.strategies.base import AShareStrategyBase


class FeatureData(bt.feeds.PandasData):
    lines = ("ma5", "ma20", "ma60", "rsi14")
    params = (("ma5", -1), ("ma20", -1), ("ma60", -1), ("rsi14", -1))


def make_feature_frame(
    symbol: str,
    rows: list[dict[str, object]],
    *,
    tradable: bool = True,
    group: str | None = None,
) -> FeatureData:
    frame = pd.DataFrame(rows)
    frame["trade_date"] = pd.to_datetime(frame["trade_date"])
    frame = frame.set_index("trade_date")
    feed = FeatureData(dataname=frame)
    feed._name = symbol
    feed.panfeng_symbol = symbol
    feed.panfeng_tradable = tradable
    feed.panfeng_group = group
    return feed


def make_rows(
    *,
    symbol: str,
    start: str = "2026-01-01",
    count: int = 65,
    close: float = 100.0,
    open_price: float | None = None,
    high: float | None = None,
    low: float | None = None,
    volume: float = 1_000.0,
    ma5: float = 100.0,
    ma20: float = 100.0,
    ma60: float = 100.0,
    rsi14: float = 60.0,
) -> list[dict[str, object]]:
    del symbol
    base_open = close if open_price is None else open_price
    base_high = close if high is None else high
    base_low = close if low is None else low
    start_ts = pd.Timestamp(start)
    rows: list[dict[str, object]] = []
    for offset in range(count):
        day = (start_ts + pd.Timedelta(days=offset)).date().isoformat()
        rows.append(
            {
                "trade_date": day,
                "open": base_open,
                "high": base_high,
                "low": base_low,
                "close": close,
                "volume": volume,
                "ma5": ma5,
                "ma20": ma20,
                "ma60": ma60,
                "rsi14": rsi14,
            }
        )
    return rows


def replace_row(rows: list[dict[str, object]], index: int, **updates: object) -> None:
    rows[index] = {**rows[index], **updates}


def run_strategy(
    strategy_cls: type[bt.Strategy],
    data_feeds: list[FeatureData],
    *,
    cash: float = 200_000.0,
    max_positions: int = 3,
    position_cash_pct: float = 0.2,
    trading_start_date: date | None = None,
    allowed_groups: object = None,
    allowed_market_regimes: object = None,
):
    cerebro = bt.Cerebro(stdstats=False)
    broker = AShareBroker()
    broker.setcash(cash)
    cerebro.setbroker(broker)
    for feed in data_feeds:
        cerebro.adddata(feed, name=feed._name)
    kwargs: dict[str, object] = {
        "position_cash_pct": position_cash_pct,
        "max_positions": max_positions,
    }
    if trading_start_date is not None:
        kwargs["trading_start_date"] = trading_start_date
    if allowed_groups is not None:
        kwargs["allowed_groups"] = allowed_groups
    if allowed_market_regimes is not None:
        kwargs["allowed_market_regimes"] = allowed_market_regimes
    cerebro.addstrategy(strategy_cls, **kwargs)
    return cerebro.run()[0]


def benchmark_rows(
    *, close: float, ma20: float, ma60: float, count: int = 65
) -> list[dict[str, object]]:
    return make_rows(
        symbol=BENCHMARK_SYMBOL,
        count=count,
        close=close,
        open_price=close,
        high=close,
        low=close,
        volume=10_000.0,
        ma5=close,
        ma20=ma20,
        ma60=ma60,
        rsi14=55.0,
    )


def stock_rows(*, symbol: str, count: int = 65) -> list[dict[str, object]]:
    return make_rows(symbol=symbol, count=count)


def test_ma5_strategy_orders_after_close_and_fills_next_open():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600000.SH")
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=79.9,
    )
    replace_row(
        stock,
        64,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=79.9,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600000.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        position_cash_pct=0.5,
        max_positions=1,
    )

    assert strategy.order_events == [
        {
            "symbol": "600000.SH",
            "side": "buy",
            "status": "Completed",
            "signal_date": date(2026, 3, 5),
            "submitted_date": date(2026, 3, 5),
            "executed_date": date(2026, 3, 6),
            "executed_price": pytest.approx(105.0),
            "executed_size": 900,
            "reject_reason": None,
            "entry_regime": "trend",
            "entry_benchmark_date": date(2026, 3, 5),
            "group": "metals",
        }
    ]


def test_benchmark_regime_uses_same_or_latest_aligned_trading_day_without_future_lookahead():
    benchmark = benchmark_rows(close=120.0, ma20=110.0, ma60=100.0)
    benchmark.pop(63)
    stock = stock_rows(symbol="600000.SH")
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [
            make_feature_frame(BENCHMARK_SYMBOL, benchmark, tradable=False),
            make_feature_frame("600000.SH", stock, group="metals"),
        ],
        trading_start_date=date(2026, 3, 5),
    )

    assert strategy.order_events[0]["entry_regime"] == "trend"
    assert strategy.order_events[0]["entry_benchmark_date"] == date(2026, 3, 4)


@pytest.mark.parametrize(
    ("benchmark_close", "benchmark_ma20", "benchmark_ma60", "expected"),
    [
        (120.0, 110.0, 100.0, "trend"),
        (90.0, 100.0, 110.0, "weak"),
        (105.0, 100.0, 110.0, "range"),
    ],
)
def test_benchmark_regime_tags_entry_context(
    benchmark_close, benchmark_ma20, benchmark_ma60, expected
):
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=benchmark_close, ma20=benchmark_ma20, ma60=benchmark_ma60),
        tradable=False,
    )
    stock = stock_rows(symbol="600000.SH")
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600000.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
    )

    if expected == "weak":
        assert strategy.order_events == []
        assert strategy.latest_regime_by_symbol["600000.SH"] == "weak"
    else:
        assert strategy.order_events[0]["entry_regime"] == expected


@pytest.mark.parametrize(
    ("benchmark_close", "benchmark_ma20", "benchmark_ma60", "expected_regime"),
    [
        (120.0, 110.0, 100.0, "trend"),
        (105.0, 100.0, 110.0, "range"),
        (90.0, 100.0, 110.0, "weak"),
    ],
)
def test_allowed_market_regimes_gate_real_entry_orders(
    benchmark_close, benchmark_ma20, benchmark_ma60, expected_regime
):
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=benchmark_close, ma20=benchmark_ma20, ma60=benchmark_ma60),
        tradable=False,
    )
    stock = stock_rows(symbol="600000.SH")
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600000.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        allowed_market_regimes=("trend",),
    )

    if expected_regime == "trend":
        assert len(strategy.order_events) == 1
        assert strategy.order_events[0]["entry_regime"] == "trend"
    else:
        assert strategy.order_events == []


def test_allowed_market_regimes_gate_observation_state():
    class ObservationProbeStrategy(AShareStrategyBase):
        def __init__(self) -> None:
            self.observed_regimes: list[str] = []
            super().__init__()

        def _observe_bar(self, data) -> None:
            self.observed_regimes.append(self._benchmark_context_for(data).regime)

        def _should_enter(self, data) -> bool:
            return False

    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=105.0, ma20=100.0, ma60=110.0),
        tradable=False,
    )
    stock = make_feature_frame(
        "600000.SH", stock_rows(symbol="600000.SH"), group="metals"
    )

    strategy = run_strategy(
        ObservationProbeStrategy,
        [benchmark, stock],
        allowed_market_regimes=("trend",),
    )

    assert strategy.latest_regime_by_symbol["600000.SH"] == "range"
    assert strategy.observed_regimes == []


def test_benchmark_unavailable_or_insufficient_history_blocks_entries():
    short_benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=59),
        tradable=False,
    )
    stock = stock_rows(symbol="600000.SH")
    replace_row(
        stock,
        57,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        58,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [short_benchmark, make_feature_frame("600000.SH", stock, group="metals")],
        trading_start_date=date(2026, 2, 27),
    )

    assert strategy.order_events == []
    assert strategy.latest_regime_by_symbol["600000.SH"] == "unavailable"


def test_benchmark_tail_gap_becomes_unavailable_after_last_benchmark_bar():
    benchmark = benchmark_rows(close=120.0, ma20=110.0, ma60=100.0)
    del benchmark[64:]
    stock = stock_rows(symbol="600098.SH", count=66)
    replace_row(
        stock,
        63,
        open=104.0,
        high=104.5,
        low=103.6,
        close=104.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=104.0,
        high=104.5,
        low=101.5,
        close=104.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        65,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [
            make_feature_frame(BENCHMARK_SYMBOL, benchmark, tradable=False),
            make_feature_frame("600098.SH", stock, group="metals"),
        ],
        trading_start_date=date(2026, 3, 5),
    )

    assert strategy.order_events == []
    assert strategy.latest_regime_by_symbol["600098.SH"] == "unavailable"


def test_trade_start_date_ignores_earlier_signals():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600099.SH", count=66)
    replace_row(
        stock,
        62,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        65,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600099.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
    )

    assert strategy.order_events == [
        {
            "symbol": "600099.SH",
            "side": "buy",
            "status": "Completed",
            "signal_date": date(2026, 3, 5),
            "submitted_date": date(2026, 3, 5),
            "executed_date": date(2026, 3, 6),
            "executed_price": pytest.approx(105.0),
            "executed_size": 300,
            "reject_reason": None,
            "entry_regime": "trend",
            "entry_benchmark_date": date(2026, 3, 5),
            "group": "metals",
        }
    ]


@pytest.mark.parametrize(
    ("updates", "should_buy"),
    [
        (
            {"low": 101.5, "close": 100.0, "ma5": 100.0, "ma20": 100.0, "rsi14": 79.9},
            True,
        ),
        (
            {"low": 101.5, "close": 103.0, "ma5": 100.0, "ma20": 100.0, "rsi14": 79.9},
            True,
        ),
        (
            {"low": 101.5, "close": 107.99, "ma5": 105.0, "ma20": 100.0, "rsi14": 79.9},
            True,
        ),
        (
            {"low": 101.5, "close": 108.0, "ma5": 105.0, "ma20": 100.0, "rsi14": 79.9},
            False,
        ),
        (
            {"low": 101.6, "close": 103.0, "ma5": 100.0, "ma20": 100.0, "rsi14": 79.9},
            False,
        ),
        (
            {"low": 101.5, "close": 99.9, "ma5": 100.0, "ma20": 100.0, "rsi14": 79.9},
            False,
        ),
        (
            {"low": 101.5, "close": 103.0, "ma5": 99.0, "ma20": 100.0, "rsi14": 79.9},
            False,
        ),
        (
            {"low": 101.5, "close": 103.0, "ma5": 100.0, "ma20": 95.0, "rsi14": 79.9},
            False,
        ),
        (
            {"low": 101.5, "close": 103.0, "ma5": 100.0, "ma20": 100.0, "rsi14": 80.0},
            False,
        ),
    ],
)
def test_ma5_strategy_respects_exact_threshold_boundaries(updates, should_buy):
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600000.SH")
    replace_row(
        stock,
        63,
        open=updates["close"],
        high=updates["close"] + 0.5,
        volume=1_000.0,
        **updates,
    )
    replace_row(
        stock,
        64,
        open=104.0,
        high=104.5,
        low=103.5,
        close=104.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600000.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
    )

    assert bool(strategy.order_events) is should_buy


def test_trend_breakout_uses_prior_20_high_without_current_bar_lookahead():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600001.SH")
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=110.5,
        high=112.0,
        low=109.5,
        close=111.0,
        ma20=103.0,
        rsi14=79.9,
    )
    replace_row(
        stock,
        64,
        open=113.0,
        high=113.5,
        low=112.5,
        close=113.0,
        ma20=104.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [benchmark, make_feature_frame("600001.SH", stock, group="growth")],
        trading_start_date=date(2026, 3, 5),
    )

    assert strategy.order_events[0]["signal_date"] == date(2026, 3, 5)
    assert strategy.order_events[0]["executed_date"] == date(2026, 3, 6)
    assert strategy.order_events[0]["executed_price"] == pytest.approx(113.0)


@pytest.mark.parametrize(
    ("breakout_updates", "should_buy"),
    [
        ({"close": 111.0, "ma20": 103.0, "rsi14": 79.9}, True),
        ({"close": 111.24, "ma20": 103.0, "rsi14": 79.9}, False),
        ({"close": 111.0, "ma20": 103.0, "rsi14": 80.0}, False),
    ],
)
def test_trend_breakout_respects_distance_and_rsi_thresholds(
    breakout_updates, should_buy
):
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600002.SH")
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=breakout_updates["close"],
        high=112.0,
        low=109.5,
        **breakout_updates,
    )
    replace_row(
        stock,
        64,
        open=113.0,
        high=113.5,
        low=112.5,
        close=113.0,
        ma20=104.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [benchmark, make_feature_frame("600002.SH", stock, group="growth")],
        trading_start_date=date(2026, 3, 5),
    )

    assert bool(strategy.order_events) is should_buy


def test_trend_pullback_accepts_exact_bounds_within_ten_bar_window():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=75),
        tradable=False,
    )
    stock = stock_rows(symbol="600003.SH", count=75)
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=109.0,
        high=112.0,
        low=108.5,
        close=111.0,
        ma20=103.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=112.5,
        high=113.0,
        low=112.0,
        close=112.5,
        ma20=104.0,
        rsi14=60.0,
        volume=0.0,
    )
    for index in range(65, 73):
        replace_row(
            stock,
            index,
            open=106.0,
            high=107.5,
            low=105.2,
            close=107.13,
            ma20=104.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        73,
        open=105.0,
        high=105.5,
        low=105.04,
        close=107.12,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        74,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma20=104.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [benchmark, make_feature_frame("600003.SH", stock, group="growth")],
        trading_start_date=date(2026, 3, 5),
    )

    assert strategy.order_events[-1]["side"] == "buy"
    assert strategy.order_events[-1]["signal_date"] == date(2026, 3, 15)
    assert strategy.order_events[-1]["executed_date"] == date(2026, 3, 16)


def test_trend_pullback_expires_after_ten_bars():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=76),
        tradable=False,
    )
    stock = stock_rows(symbol="600004.SH", count=76)
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=109.0,
        high=112.0,
        low=108.5,
        close=111.0,
        ma20=103.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=112.5,
        high=113.0,
        low=112.0,
        close=112.5,
        ma20=104.0,
        rsi14=60.0,
        volume=0.0,
    )
    for index in range(65, 74):
        replace_row(
            stock,
            index,
            open=106.0,
            high=107.5,
            low=105.2,
            close=107.13,
            ma20=104.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        74,
        open=105.0,
        high=105.5,
        low=105.04,
        close=107.12,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        75,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma20=104.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [benchmark, make_feature_frame("600004.SH", stock, group="growth")],
        trading_start_date=date(2026, 3, 5),
    )

    assert strategy.order_events == [
        {
            "symbol": "600004.SH",
            "side": "buy",
            "status": "Rejected",
            "signal_date": date(2026, 3, 5),
            "submitted_date": date(2026, 3, 5),
            "executed_date": date(2026, 3, 6),
            "executed_price": 0.0,
            "executed_size": 0,
            "reject_reason": "volume<=0 blocked order execution",
            "entry_regime": "trend",
            "entry_benchmark_date": date(2026, 3, 5),
            "group": "growth",
        }
    ]


def test_trend_pullback_can_use_prestart_breakout_state_but_orders_only_after_trading_start():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=68),
        tradable=False,
    )
    stock = stock_rows(symbol="600006.SH", count=68)
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=109.0,
        high=112.0,
        low=108.5,
        close=111.0,
        ma20=103.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=108.0,
        high=108.5,
        low=107.5,
        close=108.0,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        65,
        open=105.0,
        high=105.5,
        low=105.04,
        close=107.12,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        66,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        67,
        open=106.5,
        high=107.0,
        low=106.0,
        close=106.5,
        ma20=104.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [benchmark, make_feature_frame("600006.SH", stock, group="growth")],
        trading_start_date=date(2026, 3, 7),
    )

    assert strategy.order_events == [
        {
            "symbol": "600006.SH",
            "side": "buy",
            "status": "Completed",
            "signal_date": date(2026, 3, 7),
            "submitted_date": date(2026, 3, 7),
            "executed_date": date(2026, 3, 8),
            "executed_price": pytest.approx(106.0),
            "executed_size": 300,
            "reject_reason": None,
            "entry_regime": "trend",
            "entry_benchmark_date": date(2026, 3, 7),
            "group": "growth",
        }
    ]


def test_prestart_weak_benchmark_breakout_does_not_arm_later_pullback_entry():
    benchmark = benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=68)
    replace_row(
        benchmark,
        63,
        close=90.0,
        open=90.0,
        high=90.0,
        low=90.0,
        ma5=90.0,
        ma20=100.0,
        ma60=110.0,
    )
    replace_row(
        benchmark,
        64,
        close=120.0,
        open=120.0,
        high=120.0,
        low=120.0,
        ma5=120.0,
        ma20=110.0,
        ma60=100.0,
    )
    replace_row(
        benchmark,
        65,
        close=120.0,
        open=120.0,
        high=120.0,
        low=120.0,
        ma5=120.0,
        ma20=110.0,
        ma60=100.0,
    )
    replace_row(
        benchmark,
        66,
        close=120.0,
        open=120.0,
        high=120.0,
        low=120.0,
        ma5=120.0,
        ma20=110.0,
        ma60=100.0,
    )
    replace_row(
        benchmark,
        67,
        close=120.0,
        open=120.0,
        high=120.0,
        low=120.0,
        ma5=120.0,
        ma20=110.0,
        ma60=100.0,
    )

    stock = stock_rows(symbol="600007.SH", count=68)
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=109.0,
        high=112.0,
        low=108.5,
        close=111.0,
        ma20=103.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=108.0,
        high=108.5,
        low=107.5,
        close=108.0,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        65,
        open=105.0,
        high=105.5,
        low=105.04,
        close=107.12,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        66,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        67,
        open=106.5,
        high=107.0,
        low=106.0,
        close=106.5,
        ma20=104.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [
            make_feature_frame(BENCHMARK_SYMBOL, benchmark, tradable=False),
            make_feature_frame("600007.SH", stock, group="growth"),
        ],
        trading_start_date=date(2026, 3, 7),
    )

    assert strategy.order_events == []


def test_successful_breakout_entry_consumes_breakout_window_after_exit():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=70),
        tradable=False,
    )
    stock = stock_rows(symbol="600005.SH", count=70)
    for index in range(43, 63):
        replace_row(
            stock,
            index,
            open=100.0,
            high=110.0,
            low=99.0,
            close=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        63,
        open=109.0,
        high=112.0,
        low=108.5,
        close=111.0,
        ma20=103.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=113.0,
        high=113.5,
        low=112.5,
        close=113.0,
        ma20=104.0,
        rsi14=60.0,
    )
    replace_row(
        stock, 65, open=99.5, high=100.0, low=99.0, close=99.0, ma20=100.0, rsi14=55.0
    )
    replace_row(
        stock, 66, open=98.0, high=98.5, low=97.5, close=98.0, ma20=99.5, rsi14=50.0
    )
    replace_row(
        stock,
        67,
        open=100.5,
        high=101.0,
        low=100.2,
        close=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        68,
        open=101.0,
        high=101.5,
        low=100.5,
        close=101.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        TrendBreakoutPullbackStrategy,
        [benchmark, make_feature_frame("600005.SH", stock, group="growth")],
        trading_start_date=date(2026, 3, 5),
        position_cash_pct=0.5,
        max_positions=1,
    )

    assert strategy.order_events == [
        {
            "symbol": "600005.SH",
            "side": "buy",
            "status": "Completed",
            "signal_date": date(2026, 3, 5),
            "submitted_date": date(2026, 3, 5),
            "executed_date": date(2026, 3, 6),
            "executed_price": pytest.approx(113.0),
            "executed_size": 900,
            "reject_reason": None,
            "entry_regime": "trend",
            "entry_benchmark_date": date(2026, 3, 5),
            "group": "growth",
        },
        {
            "symbol": "600005.SH",
            "side": "sell",
            "status": "Completed",
            "signal_date": date(2026, 3, 7),
            "submitted_date": date(2026, 3, 7),
            "executed_date": date(2026, 3, 8),
            "executed_price": pytest.approx(98.0),
            "executed_size": -900,
            "reject_reason": None,
            "entry_regime": None,
            "entry_benchmark_date": None,
            "group": "growth",
        },
    ]


def test_sector_strategy_does_not_submit_prestart_cross_signal():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=67),
        tradable=False,
    )
    stock = stock_rows(symbol="600016.SH", count=67)
    replace_row(stock, 57, close=99.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=900.0)
    for index in range(58, 63):
        replace_row(
            stock, index, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=100.0
        )
    replace_row(
        stock,
        63,
        open=105.0,
        high=105.5,
        low=100.0,
        close=105.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )
    replace_row(
        stock,
        64,
        open=106.0,
        high=106.5,
        low=106.1,
        close=106.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )
    replace_row(
        stock,
        65,
        open=106.0,
        high=106.5,
        low=106.1,
        close=106.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )
    replace_row(
        stock,
        66,
        open=106.0,
        high=106.5,
        low=106.1,
        close=106.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )

    strategy = run_strategy(
        SectorPrelaunchStarterStrategy,
        [benchmark, make_feature_frame("600016.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 7),
        allowed_groups=("metals",),
    )

    assert strategy.order_events == []


def test_sector_strategy_requires_explicit_allowed_groups():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = make_feature_frame(
        "600010.SH", stock_rows(symbol="600010.SH"), group="metals"
    )

    with pytest.raises(ValueError, match="allowed_groups"):
        run_strategy(
            SectorPrelaunchStarterStrategy, [benchmark, stock], allowed_groups=()
        )


@pytest.mark.parametrize(
    "bad_allowed_groups", ["metals", ("metals", ""), ("metals", " metals "), (" ",)]
)
def test_allowed_groups_must_be_unique_nonempty_string_iterable(bad_allowed_groups):
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = make_feature_frame(
        "600014.SH", stock_rows(symbol="600014.SH"), group="metals"
    )

    with pytest.raises(ValueError, match="allowed_groups"):
        run_strategy(
            MA5PullbackRightSideStrategy,
            [benchmark, stock],
            allowed_groups=bad_allowed_groups,
        )


def test_allowed_groups_accepts_clean_tuple():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600015.SH")
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=104.0,
        high=104.5,
        low=103.5,
        close=104.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600015.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        allowed_groups=("metals", "growth"),
    )

    assert [event["symbol"] for event in strategy.order_events] == ["600015.SH"]


@pytest.mark.parametrize(
    ("signal_updates", "volumes", "allowed_groups", "should_buy"),
    [
        (
            {"close": 105.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 50.0},
            [100.0] * 5 + [100.0],
            ("metals",),
            True,
        ),
        (
            {"close": 105.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 74.9},
            [100.0] * 5 + [180.0],
            ("metals",),
            True,
        ),
        (
            {"close": 105.01, "ma5": 101.0, "ma20": 100.0, "rsi14": 60.0},
            [100.0] * 5 + [100.0],
            ("metals",),
            False,
        ),
        (
            {"close": 105.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 75.0},
            [100.0] * 5 + [100.0],
            ("metals",),
            False,
        ),
        (
            {"close": 108.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 60.0},
            [100.0] * 5 + [100.0],
            ("metals",),
            False,
        ),
        (
            {"close": 105.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 60.0},
            [100.0] * 5 + [99.0],
            ("metals",),
            False,
        ),
        (
            {"close": 105.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 60.0},
            [100.0] * 5 + [181.0],
            ("metals",),
            False,
        ),
        (
            {"close": 105.0, "ma5": 101.0, "ma20": 100.0, "rsi14": 60.0},
            [100.0] * 5 + [100.0],
            ("growth",),
            False,
        ),
    ],
)
def test_sector_strategy_respects_group_and_threshold_boundaries(
    signal_updates, volumes, allowed_groups, should_buy
):
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600011.SH")
    replace_row(stock, 57, close=99.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=900.0)
    replace_row(
        stock, 58, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=volumes[0]
    )
    replace_row(
        stock, 59, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=volumes[1]
    )
    replace_row(
        stock, 60, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=volumes[2]
    )
    replace_row(
        stock, 61, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=volumes[3]
    )
    replace_row(
        stock, 62, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=volumes[4]
    )
    replace_row(
        stock,
        63,
        open=signal_updates["close"],
        high=signal_updates["close"] + 0.5,
        low=100.0,
        volume=volumes[5],
        **signal_updates,
    )
    replace_row(
        stock,
        64,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )

    strategy = run_strategy(
        SectorPrelaunchStarterStrategy,
        [benchmark, make_feature_frame("600011.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        allowed_groups=allowed_groups,
    )

    assert bool(strategy.order_events) is should_buy


def test_sector_strategy_rejects_previous_ma5_equal_ma20_boundary():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600013.SH")
    replace_row(stock, 57, close=99.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=900.0)
    for index in range(58, 63):
        replace_row(
            stock, index, close=100.0, ma5=99.0, ma20=100.0, rsi14=49.0, volume=100.0
        )
    replace_row(stock, 62, close=100.0, ma5=100.0, ma20=100.0, rsi14=49.0, volume=100.0)
    replace_row(
        stock,
        63,
        open=105.0,
        high=105.5,
        low=100.0,
        close=105.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )
    replace_row(
        stock,
        64,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma5=101.0,
        ma20=100.0,
        rsi14=60.0,
        volume=100.0,
    )

    strategy = run_strategy(
        SectorPrelaunchStarterStrategy,
        [benchmark, make_feature_frame("600013.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        allowed_groups=("metals",),
    )

    assert strategy.order_events == []


def test_base_strategy_enforces_max_positions_and_ignores_benchmark_feed_for_orders():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    first = stock_rows(symbol="600020.SH")
    second = stock_rows(symbol="600021.SH")
    for rows in (first, second):
        replace_row(
            rows,
            63,
            open=103.0,
            high=103.5,
            low=101.5,
            close=103.0,
            ma5=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
        replace_row(
            rows,
            64,
            open=104.0,
            high=104.5,
            low=103.5,
            close=104.0,
            ma5=100.0,
            ma20=100.0,
            rsi14=60.0,
        )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [
            benchmark,
            make_feature_frame("600020.SH", first, group="metals"),
            make_feature_frame("600021.SH", second, group="growth"),
        ],
        trading_start_date=date(2026, 3, 5),
        max_positions=1,
    )

    assert [event["symbol"] for event in strategy.order_events] == ["600020.SH"]
    assert all(event["symbol"] != BENCHMARK_SYMBOL for event in strategy.order_events)


def test_invalid_position_cash_pct_and_max_positions_combination_fails_closed():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = make_feature_frame(
        "600022.SH", stock_rows(symbol="600022.SH"), group="metals"
    )

    with pytest.raises(ValueError, match="position_cash_pct"):
        run_strategy(
            MA5PullbackRightSideStrategy,
            [benchmark, stock],
            position_cash_pct=0.34,
            max_positions=3,
        )


def test_legal_simultaneous_signals_fill_without_margin_rejection():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    first = stock_rows(symbol="600023.SH")
    second = stock_rows(symbol="600024.SH")
    for rows in (first, second):
        replace_row(
            rows,
            63,
            open=103.0,
            high=103.5,
            low=101.5,
            close=103.0,
            ma5=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
        replace_row(
            rows,
            64,
            open=104.0,
            high=104.5,
            low=103.5,
            close=104.0,
            ma5=100.0,
            ma20=100.0,
            rsi14=60.0,
        )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [
            benchmark,
            make_feature_frame("600023.SH", first, group="metals"),
            make_feature_frame("600024.SH", second, group="growth"),
        ],
        trading_start_date=date(2026, 3, 5),
        position_cash_pct=0.5,
        max_positions=2,
    )

    assert [event["symbol"] for event in strategy.order_events] == [
        "600023.SH",
        "600024.SH",
    ]
    assert all(event["status"] == "Completed" for event in strategy.order_events)
    assert all(event["reject_reason"] is None for event in strategy.order_events)


def test_base_strategy_prevents_pyramiding_while_position_is_open():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=67),
        tradable=False,
    )
    stock = stock_rows(symbol="600030.SH", count=67)
    for index in (63, 64, 65):
        replace_row(
            stock,
            index,
            open=103.0 + index - 63,
            high=103.5 + index - 63,
            low=101.5,
            close=103.0,
            ma5=100.0,
            ma20=100.0,
            rsi14=60.0,
        )
    replace_row(
        stock,
        66,
        open=106.0,
        high=106.5,
        low=105.5,
        close=106.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600030.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
    )

    assert len(strategy.order_events) == 1
    assert strategy.order_events[0]["side"] == "buy"


def test_base_strategy_blocks_symbols_without_full_warmup_history():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    short_stock = make_feature_frame(
        "600031.SH", stock_rows(symbol="600031.SH", count=59), group="metals"
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, short_stock],
        trading_start_date=date(2026, 2, 27),
    )

    assert strategy.order_events == []
    assert strategy.latest_regime_by_symbol["600031.SH"] == "unavailable"


def test_shared_ma20_exit_submits_after_close_and_fills_t_plus_1():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0, count=67),
        tradable=False,
    )
    stock = stock_rows(symbol="600040.SH", count=67)
    replace_row(
        stock,
        63,
        open=103.0,
        high=103.5,
        low=101.5,
        close=103.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        64,
        open=105.0,
        high=105.5,
        low=104.5,
        close=105.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=60.0,
    )
    replace_row(
        stock,
        65,
        open=99.5,
        high=100.0,
        low=99.0,
        close=99.0,
        ma5=100.0,
        ma20=100.0,
        rsi14=55.0,
    )
    replace_row(
        stock,
        66,
        open=98.0,
        high=98.5,
        low=97.5,
        close=98.0,
        ma5=99.0,
        ma20=99.5,
        rsi14=50.0,
    )

    strategy = run_strategy(
        MA5PullbackRightSideStrategy,
        [benchmark, make_feature_frame("600040.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        position_cash_pct=0.5,
        max_positions=1,
    )

    assert strategy.order_events == [
        {
            "symbol": "600040.SH",
            "side": "buy",
            "status": "Completed",
            "signal_date": date(2026, 3, 5),
            "submitted_date": date(2026, 3, 5),
            "executed_date": date(2026, 3, 6),
            "executed_price": pytest.approx(105.0),
            "executed_size": 900,
            "reject_reason": None,
            "entry_regime": "trend",
            "entry_benchmark_date": date(2026, 3, 5),
            "group": "metals",
        },
        {
            "symbol": "600040.SH",
            "side": "sell",
            "status": "Completed",
            "signal_date": date(2026, 3, 7),
            "submitted_date": date(2026, 3, 7),
            "executed_date": date(2026, 3, 8),
            "executed_price": pytest.approx(98.0),
            "executed_size": -900,
            "reject_reason": None,
            "entry_regime": None,
            "entry_benchmark_date": None,
            "group": "metals",
        },
    ]


def test_sector_strategy_requires_new_ma5_cross_up_signal():
    benchmark = make_feature_frame(
        BENCHMARK_SYMBOL,
        benchmark_rows(close=120.0, ma20=110.0, ma60=100.0),
        tradable=False,
    )
    stock = stock_rows(symbol="600012.SH")
    for index in range(58, 65):
        replace_row(
            stock, index, close=105.0, ma5=101.0, ma20=100.0, rsi14=60.0, volume=100.0
        )

    strategy = run_strategy(
        SectorPrelaunchStarterStrategy,
        [benchmark, make_feature_frame("600012.SH", stock, group="metals")],
        trading_start_date=date(2026, 3, 5),
        allowed_groups=("metals",),
    )

    assert strategy.order_events == []
