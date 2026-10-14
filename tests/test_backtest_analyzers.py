from __future__ import annotations

from datetime import date
import json

import backtrader as bt
import pandas as pd
import pytest

from panfeng.backtesting.analyzers import (
    BacktestAnalyzer,
    build_backtest_report,
    summarize_equity,
    summarize_trades,
)
from panfeng.backtesting.brokers import AShareBroker
from panfeng.backtesting.reports import render_backtest_markdown


TRADES = [
    {
        "symbol": "600000.SH",
        "entry_date": "2025-12-29",
        "exit_date": "2026-01-05",
        "net_pnl": 100.0,
        "entry_regime": "trend",
        "group": "metals",
    },
    {
        "symbol": "600001.SH",
        "entry_date": date(2026, 1, 3),
        "exit_date": date(2026, 1, 6),
        "net_pnl": -40.0,
        "entry_regime": "range",
        "group": "growth",
    },
    {
        "symbol": "600000.SH",
        "entry_date": "2026-01-07",
        "exit_date": "2026-01-09",
        "net_pnl": -20.0,
        "entry_regime": "trend",
        "group": "metals",
    },
]

EQUITY = [
    {"date": "2025-12-31", "equity": 100_000.0},
    {"date": "2026-01-05", "equity": 101_000.0},
    {"date": "2026-01-06", "equity": 98_000.0},
    {"date": "2026-01-09", "equity": 99_000.0},
    {"date": "2026-01-12", "equity": 101_000.0},
]


def test_trade_metrics_and_breakdowns_are_deterministic():
    result = summarize_trades(TRADES)

    assert result["trade_count"] == 3
    assert result["win_rate_pct"] == pytest.approx(100 / 3)
    assert result["average_net_pnl"] == pytest.approx(40 / 3)
    assert result["max_consecutive_losses"] == 2
    assert result["average_holding_days"] == pytest.approx(4.0)
    assert result["annual"]["2026"]["net_pnl"] == pytest.approx(40.0)
    assert result["by_symbol"]["600000.SH"]["trade_count"] == 2
    assert result["by_group"]["metals"]["net_pnl"] == pytest.approx(80.0)
    assert result["by_regime"]["range"]["win_rate_pct"] == 0.0


def test_profit_factor_and_mfe_mae_aggregates():
    # 100/-40/-20：毛利 100、毛损 60 -> 盈亏比 5/3
    result = summarize_trades(TRADES)
    assert result["profit_factor"] == pytest.approx(100.0 / 60.0)
    # 旧证据没有 MFE/MAE 字段：None（没测过），不是 0
    assert result["average_mfe_pct"] is None
    assert result["average_mae_pct"] is None

    with_excursions = [
        {**TRADES[0], "mfe_pct": 6.0, "mae_pct": -1.0},
        {**TRADES[1], "mfe_pct": 1.0, "mae_pct": -3.0},
    ]
    result = summarize_trades(with_excursions)
    assert result["average_mfe_pct"] == pytest.approx(3.5)
    assert result["average_mae_pct"] == pytest.approx(-2.0)


def test_profit_factor_none_when_no_losing_trades():
    result = summarize_trades([TRADES[0]])
    # 没有亏损交易时盈亏比无法定义：None，而不是伪造上界
    assert result["profit_factor"] is None


def test_report_includes_turnover_ratio_when_traded_value_supplied():
    report = build_backtest_report(
        metadata={
            "strategy": "ma5_pullback_right_side",
            "strategy_params": {},
            "data_start": "2025-12-31",
            "data_end": "2026-01-12",
            "source": "hithink",
            "adjust": "forward",
            "start_cash": 100_000.0,
            "end_cash": 101_000.0,
            "end_value": 101_000.0,
            "open_position_count": 0,
            "traded_value": 50_000.0,
        },
        closed_trades=TRADES,
        equity_curve=EQUITY,
    )
    # 平均权益 = (100000+101000+98000+99000+101000)/5 = 99800
    assert report["performance"]["turnover_ratio"] == pytest.approx(50_000.0 / 99_800.0)
    assert report["performance"]["profit_factor"] == pytest.approx(100.0 / 60.0)


def test_report_turnover_ratio_none_without_traded_value():
    report = build_backtest_report(
        metadata={
            "strategy": "ma5_pullback_right_side",
            "strategy_params": {},
            "data_start": "2025-12-31",
            "data_end": "2026-01-12",
            "source": "hithink",
            "adjust": "forward",
            "start_cash": 100_000.0,
            "end_cash": 101_000.0,
            "end_value": 101_000.0,
            "open_position_count": 0,
        },
        closed_trades=TRADES,
        equity_curve=EQUITY,
    )
    assert report["performance"]["turnover_ratio"] is None
    json.dumps(report, allow_nan=False)


def test_equity_metrics_include_worst_period_and_annual_returns():
    result = summarize_equity(EQUITY)

    assert result["max_drawdown_pct"] == pytest.approx(100 * 3_000 / 101_000)
    assert result["worst_period"] == {
        "peak_date": "2026-01-05",
        "trough_date": "2026-01-06",
        "recovery_date": "2026-01-12",
    }
    assert result["annual"]["2026"]["return_pct"] == pytest.approx(1.0)


def test_drawdown_recovery_is_recorded_when_recovery_makes_a_new_high():
    result = summarize_equity(
        [
            {"date": "2026-01-01", "equity": 100.0},
            {"date": "2026-01-02", "equity": 80.0},
            {"date": "2026-01-03", "equity": 105.0},
        ]
    )

    assert result["worst_period"]["recovery_date"] == "2026-01-03"


@pytest.mark.parametrize(
    "equity",
    [
        [
            {"date": "2026-01-02", "equity": 100.0},
            {"date": "2026-01-01", "equity": 100.0},
        ],
        [
            {"date": "2026-01-01", "equity": 100.0},
            {"date": "2026-01-01", "equity": 101.0},
        ],
        [{"date": "2026-01-01", "equity": float("nan")}],
        [{"date": "2026-01-01", "equity": 0.0}],
    ],
)
def test_equity_metrics_fail_closed_on_invalid_curves(equity):
    with pytest.raises(ValueError):
        summarize_equity(equity)


def test_complete_report_contract_and_rejected_reasons():
    report = build_backtest_report(
        metadata={
            "strategy": "ma5_pullback_right_side",
            "strategy_params": {"threshold": 8},
            "data_start": "2025-12-31",
            "data_end": "2026-01-12",
            "source": "hithink",
            "adjust": "forward",
            "start_cash": 100_000.0,
            "end_cash": 101_000.0,
            "end_value": 101_000.0,
            "open_position_count": 1,
        },
        closed_trades=TRADES,
        equity_curve=EQUITY,
        rejected_orders=[
            {"reject_reason": "volume<=0"},
            {"reject_reason": "volume<=0"},
            {"reject_reason": "limit-up | blocked"},
        ],
    )

    assert report["schema_version"] == 2
    assert report["research_only"] is True
    assert report["summary"]["end_cash"] == pytest.approx(101_000.0)
    assert report["summary"]["end_value"] == pytest.approx(101_000.0)
    assert report["summary"]["total_return_pct"] == pytest.approx(1.0)
    assert report["summary"]["open_position_count"] == 1
    assert report["orders"]["rejected_count"] == 3
    assert report["orders"]["rejected_reasons"] == {
        "limit-up | blocked": 1,
        "volume<=0": 2,
    }
    assert report["assumptions"]["t_plus_one"] is True
    assert report["assumptions"]["next_bar_open_execution"] is True
    limitations = " ".join(report["data_limitations"])
    assert "ST" in limitations
    assert "10%" in limitations
    assert "daily" in limitations.lower()
    assert "research" in limitations.lower()
    json.dumps(report, allow_nan=False)


@pytest.mark.parametrize(
    "metadata_update",
    [
        {"strategy_params": {"bad": object()}},
        {"assumptions": {"bad": object()}},
        {"strategy_params": {"bad": float("inf")}},
    ],
)
def test_report_fails_closed_on_non_json_metadata(metadata_update):
    metadata = {
        "strategy": "ma5_pullback_right_side",
        "strategy_params": {},
        "data_start": "2026-01-01",
        "data_end": "2026-01-02",
        "source": "hithink",
        "adjust": "forward",
        "start_cash": 100.0,
        "end_cash": 100.0,
        "end_value": 100.0,
        "open_position_count": 0,
        **metadata_update,
    }

    with pytest.raises(ValueError, match="JSON"):
        build_backtest_report(metadata=metadata, closed_trades=[], equity_curve=[])


def test_zero_trade_report_is_safe_and_markdown_escapes_untrusted_cells():
    report = build_backtest_report(
        metadata={
            "strategy": "x|y<script>",
            "strategy_params": {"payload": "```\nINJECT|<b>"},
            "data_start": "2026-01-01",
            "data_end": "2026-01-02",
            "source": "hi\nthink",
            "adjust": "`forward`",
            "start_cash": 100.0,
            "end_cash": 100.0,
            "end_value": 100.0,
            "open_position_count": 0,
        },
        closed_trades=[],
        equity_curve=[],
        rejected_orders=[{"reject_reason": "bad|bar\n<script>"}],
    )

    assert report["performance"]["trade_count"] == 0
    assert report["performance"]["win_rate_pct"] == 0.0
    markdown = render_backtest_markdown(report)
    assert "x\\|y&lt;script&gt;" in markdown
    assert "hi think" in markdown
    assert "bad\\|bar &lt;script&gt;" in markdown
    assert "&#96;forward&#96;" in markdown
    assert "&#96;&#96;&#96; INJECT\\|&lt;b&gt;" in markdown
    assert "```json" not in markdown
    assert "End value" in markdown
    assert "Execution Assumptions" in markdown
    assert "Data Limitations" in markdown


def test_markdown_renderer_neutralizes_links_images_and_emphasis():
    report = build_backtest_report(
        metadata={
            "strategy": "[click](javascript:alert(1))",
            "strategy_params": {"payload": "![img](http://x) **bold**"},
            "data_start": "2026-01-01",
            "data_end": "2026-01-02",
            "source": "hithink",
            "adjust": "forward",
            "start_cash": 100.0,
            "end_cash": 100.0,
            "end_value": 100.0,
            "open_position_count": 0,
            "data_limitations": ["[external](javascript:1)"],
        },
        closed_trades=[],
        equity_curve=[],
    )

    markdown = render_backtest_markdown(report)
    assert r"\[click\]\(javascript:alert\(1\)\)" in markdown
    assert r"\!\[img\]\(http://x\) \*\*bold\*\*" in markdown
    assert r"\[external\]\(javascript:1\)" in markdown
    assert "](javascript:" not in markdown


def test_report_uses_end_value_for_returns_when_open_positions_remain():
    report = build_backtest_report(
        metadata={
            "strategy": "ma5_pullback_right_side",
            "strategy_params": {},
            "data_start": "2026-01-01",
            "data_end": "2026-01-03",
            "source": "hithink",
            "adjust": "forward",
            "start_cash": 100_000.0,
            "end_cash": 89_000.0,
            "end_value": 110_000.0,
            "open_position_count": 1,
        },
        closed_trades=[],
        equity_curve=[
            {"date": "2026-01-01", "equity": 100_000.0},
            {"date": "2026-01-02", "equity": 106_000.0},
            {"date": "2026-01-03", "equity": 110_000.0},
        ],
    )
    markdown = render_backtest_markdown(report)

    assert report["summary"]["end_cash"] == pytest.approx(89_000.0)
    assert report["summary"]["end_value"] == pytest.approx(110_000.0)
    assert report["summary"]["total_return_pct"] == pytest.approx(10.0)
    assert "110000" in markdown


def test_backtrader_analyzer_collects_closed_trade_and_daily_equity():
    frame = pd.DataFrame(
        [
            ("2026-01-01", 10.0, 10.2, 9.8, 10.0, 1_000),
            ("2026-01-02", 10.0, 10.5, 9.9, 10.4, 1_000),
            ("2026-01-03", 11.0, 11.2, 10.8, 11.0, 1_000),
            ("2026-01-04", 11.1, 11.3, 11.0, 11.2, 1_000),
        ],
        columns=["date", "open", "high", "low", "close", "volume"],
    )
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.set_index("date")

    class RoundTrip(bt.Strategy):
        def next(self):
            if len(self) == 1:
                order = self.buy(size=100)
                order.addinfo(entry_regime="trend")
            elif len(self) == 2 and self.position:
                self.sell(size=100)

    feed = bt.feeds.PandasData(dataname=frame)
    feed.panfeng_symbol = "600000.SH"
    feed.panfeng_group = "metals"
    cerebro = bt.Cerebro(stdstats=False)
    cerebro.setbroker(AShareBroker())
    cerebro.broker.setcash(100_000.0)
    cerebro.adddata(feed, name="600000.SH")
    cerebro.addstrategy(RoundTrip)
    cerebro.addanalyzer(BacktestAnalyzer, _name="phase5")
    strategy = cerebro.run()[0]
    analysis = strategy.analyzers.phase5.get_analysis()

    assert analysis["start_cash"] == 100_000.0
    assert analysis["open_position_count"] == 0
    assert analysis["end_cash"] == pytest.approx(analysis["end_value"])
    assert analysis["end_cash"] > analysis["start_cash"]
    assert len(analysis["closed_trades"]) == 1
    assert analysis["closed_trades"][0]["entry_regime"] == "trend"
    assert analysis["closed_trades"][0]["group"] == "metals"
    # P2-6：逐笔 MFE/MAE 与成交额被收集（入场后最高价 10.5 -> MFE > 0）
    assert analysis["closed_trades"][0]["mfe_pct"] is not None
    assert analysis["closed_trades"][0]["mfe_pct"] > 0
    assert analysis["closed_trades"][0]["mae_pct"] is not None
    assert analysis["traded_value"] > 0
    assert [row["date"] for row in analysis["equity_curve"]] == sorted(
        {row["date"] for row in analysis["equity_curve"]}
    )


def test_backtrader_analyzer_collects_end_cash_and_end_value_for_open_positions():
    frame = pd.DataFrame(
        [
            ("2026-01-01", 10.0, 10.2, 9.8, 10.0, 1_000),
            ("2026-01-02", 10.0, 10.6, 9.9, 10.5, 1_000),
            ("2026-01-03", 10.6, 11.2, 10.5, 11.0, 1_000),
        ],
        columns=["date", "open", "high", "low", "close", "volume"],
    )
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.set_index("date")

    class BuyAndHold(bt.Strategy):
        def next(self):
            if len(self) == 1:
                self.buy(size=100)

    feed = bt.feeds.PandasData(dataname=frame)
    feed.panfeng_symbol = "600000.SH"
    cerebro = bt.Cerebro(stdstats=False)
    cerebro.setbroker(AShareBroker())
    cerebro.broker.setcash(100_000.0)
    cerebro.adddata(feed, name="600000.SH")
    cerebro.addstrategy(BuyAndHold)
    cerebro.addanalyzer(BacktestAnalyzer, _name="phase5")
    strategy = cerebro.run()[0]
    analysis = strategy.analyzers.phase5.get_analysis()

    assert analysis["start_cash"] == 100_000.0
    assert analysis["end_cash"] < analysis["end_value"]
    assert analysis["end_value"] > 100_000.0
    assert analysis["open_position_count"] == 1
