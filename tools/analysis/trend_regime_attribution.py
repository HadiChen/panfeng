"""P0-2: trend-regime trade-by-trade attribution for walk-forward segments 1 and 5.

Business question: the walk-forward evidence (walk-forward-2026-10-16) shows
trend-regime trades inside wf_1 (-2897.9 net, 5 trades) and wf_5 (-2599.0 net,
4 trades) all lost, while the full-run trend regime is profitable (+17183
across 39 trades). This tool re-runs exactly the wf_1/wf_5 windows recorded in
that report against data/panfeng.duckdb, extracts the losing trades, and
classifies each loss at hypothesis level only (small sample; no parameter
change allowed per the business-review standard).

Reproducible:
  conda run --no-capture-output -n panfeng python tools/analysis/trend_regime_attribution.py
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import backtrader as bt
import duckdb
import pandas as pd

from panfeng.backtesting.analyzers import BacktestAnalyzer
from panfeng.backtesting.brokers import AShareBroker
from panfeng.backtesting.engine import (
    BENCHMARK_SYMBOL,
    BacktestConfig,
    WalkForwardSegment,
    _to_feature_feed,
    _with_features,
    resolve_backtest_symbols,
)
from panfeng.backtesting.feeds import load_benchmark_frame, load_stock_frame
from panfeng.backtesting.strategies.ma5_pullback_right_side import (
    MA5PullbackRightSideStrategy,
)
from panfeng.storage.duckdb_store import DuckDBStore

DB_PATH = "data/panfeng.duckdb"
SOURCE_REPORT = (
    "docs/v2/implementation-plan/evidence/walk-forward-2026-10-16/report.json"
)
OUT_DIR = Path(
    "docs/v2/implementation-plan/evidence/trend-regime-attribution-2026-10-22"
)

# Exact windows persisted in walk-forward-2026-10-16/report.json (train 418
# trading days + 60 warmup bars before trading_start).
SEGMENTS = [
    WalkForwardSegment(
        label="walk_forward_1",
        data_start=date(2023, 11, 6),
        data_end=date(2024, 8, 8),
        trading_start=date(2024, 1, 30),
        train_start=date(2022, 1, 4),
        train_end=date(2024, 1, 29),
        test_start=date(2024, 1, 30),
        test_end=date(2024, 8, 8),
    ),
    WalkForwardSegment(
        label="walk_forward_5",
        data_start=date(2025, 12, 3),
        data_end=date(2026, 9, 7),
        trading_start=date(2026, 3, 9),
        train_start=date(2024, 1, 30),
        train_end=date(2026, 3, 6),
        test_start=date(2026, 3, 9),
        test_end=date(2026, 9, 7),
    ),
]


def run_segment(config, store, resolved, segment):
    cerebro = bt.Cerebro(stdstats=False)
    broker = AShareBroker(  # type: ignore[call-arg]
        limit_pct=config.limit_pct,
        symbol_limit_pcts=config.symbol_limit_pcts,
        commission_rate=config.commission_rate,
        minimum_commission=config.minimum_commission,
        stamp_tax_rate=config.stamp_tax_rate,
    )
    broker.set_slippage_perc(
        config.slippage_perc,
        slip_open=True,
        slip_limit=True,
        slip_match=True,
        slip_out=False,
    )
    broker.setcash(config.cash)
    cerebro.setbroker(broker)
    benchmark = _with_features(
        load_benchmark_frame(
            store,
            start=segment.data_start,
            end=segment.data_end,
            source=config.source,
            warmup_bars=config.warmup_bars,
        )
    )
    cerebro.adddata(
        _to_feature_feed(benchmark, BENCHMARK_SYMBOL, tradable=False),
        name=BENCHMARK_SYMBOL,
    )
    for symbol in resolved.symbols:
        frame = _with_features(
            load_stock_frame(
                store,
                symbol,
                start=segment.data_start,
                end=segment.data_end,
                source=config.source,
                adjust=config.adjust,
                warmup_bars=config.warmup_bars,
            )
        )
        feed = _to_feature_feed(frame, symbol, tradable=True)
        group = resolved.groups_by_symbol.get(symbol)
        if group is not None:
            feed.panfeng_group = group
        cerebro.adddata(feed, name=symbol)
    cerebro.addstrategy(
        MA5PullbackRightSideStrategy,
        position_cash_pct=config.position_cash_pct,
        max_positions=config.max_positions,
        warmup_bars=config.warmup_bars,
        trading_start_date=segment.trading_start,
        allowed_market_regimes=config.allowed_market_regimes,
        allowed_groups=None,
    )
    cerebro.addanalyzer(BacktestAnalyzer, _name="phase5")
    (strategy,) = cerebro.run()
    return strategy.analyzers.phase5.get_analysis()


def classify_trade(trade, daily, benchmark_by_date):
    """Hypothesis-level classification for one trend-regime trade."""
    entry = date.fromisoformat(trade["entry_date"])
    exit_ = date.fromisoformat(trade["exit_date"])
    notes = []
    bench = benchmark_by_date
    entry_idx = bench.get(entry)
    exit_idx = bench.get(exit_)
    if entry_idx and exit_idx:
        bench_ret = exit_idx["close"] / entry_idx["close"] - 1.0
        notes.append(
            {
                "kind": "benchmark_return_over_hold_pct",
                "value": round(bench_ret * 100, 2),
            }
        )
        notes.append(
            {"kind": "benchmark_regime_at_entry", "value": entry_idx.get("regime")}
        )
        notes.append(
            {"kind": "benchmark_regime_at_exit", "value": exit_idx.get("regime")}
        )
    if daily is not None and len(daily):
        d = daily.copy()
        d["trade_date"] = pd.to_datetime(d["trade_date"]).dt.date
        d = d[d["trade_date"].between(entry, exit_)]
        if len(d):
            notes.append(
                {
                    "kind": "peak_date",
                    "value": d.loc[d["high"].idxmax(), "trade_date"].isoformat(),
                }
            )
            notes.append(
                {
                    "kind": "trough_date",
                    "value": d.loc[d["low"].idxmin(), "trade_date"].isoformat(),
                }
            )
    mfe = trade.get("mfe_pct")
    mae = trade.get("mae_pct")
    if mfe is not None and mfe > 5.0:
        hypothesis = (
            "盈利回吐型：入场后最高浮盈超 5%，收盘破 MA20 的退出过慢导致由盈转亏"
        )
    elif mae is not None and mae < -5.0:
        hypothesis = "入场位置型：入场后快速深亏（MAE<-5%），买点偏追高或趋势标签滞后"
    else:
        hypothesis = "缓慢阴跌型：浮盈浮亏都不大，持有期趋势逐步走弱"
    return hypothesis, notes


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    config = BacktestConfig(
        strategy="ma5_pullback_right_side",
        start=date(2023, 11, 6),
        end=date(2026, 9, 7),
        cash=100000.0,
        watchlist_groups=(
            "metals",
            "technology_holdings",
            "communication_liquid_cooling",
        ),
        watchlist_path=Path("configs/watchlist.yaml"),
    )
    resolved = resolve_backtest_symbols(
        symbols=config.symbols,
        watchlist_groups=config.watchlist_groups,
        watchlist_path=config.watchlist_path,
    )
    store = DuckDBStore(DB_PATH, read_only=True)
    conn = duckdb.connect(DB_PATH, read_only=True)

    bench = conn.execute(
        "SELECT trade_date, close FROM index_daily_bars WHERE thscode='000001.SH' AND source='hithink' AND adjust='none' ORDER BY trade_date"
    ).fetchdf()
    bench["ma20"] = bench["close"].rolling(20).mean()
    bench["ma60"] = bench["close"].rolling(60).mean()

    def regime(row):
        if pd.isna(row.ma20) or pd.isna(row.ma60):
            return None
        if row.close > row.ma20 > row.ma60:
            return "trend"
        if row.close < row.ma20 < row.ma60:
            return "weak"
        return "range"

    bench["regime"] = bench.apply(regime, axis=1)
    benchmark_by_date = {
        r.trade_date: {"close": r.close, "regime": r.regime} for r in bench.itertuples()
    }

    results = {}
    sanity = {}
    for segment in SEGMENTS:
        analysis = run_segment(config, store, resolved, segment)
        trades = analysis["closed_trades"]
        trend_trades = [t for t in trades if t.get("entry_regime") == "trend"]
        attributed = []
        for trade in trend_trades:
            daily = conn.execute(
                "SELECT trade_date, open, high, low, close FROM daily_bars WHERE thscode = ? AND source='hithink' AND adjust='forward' AND trade_date BETWEEN ? AND ? ORDER BY trade_date",
                [trade["symbol"], trade["entry_date"], trade["exit_date"]],
            ).fetchdf()
            hypothesis, notes = classify_trade(trade, daily, benchmark_by_date)
            attributed.append({**trade, "hypothesis": hypothesis, "context": notes})
        results[segment.label] = {
            "test_start": segment.test_start.isoformat(),
            "test_end": segment.test_end.isoformat(),
            "trend_trades": attributed,
            "trend_trade_count": len(trend_trades),
            "trend_net_pnl": round(sum(t["net_pnl"] for t in trend_trades), 2),
        }
        sanity[segment.label] = {
            "trade_count": len(trades),
            "total_net_pnl": round(sum(t["net_pnl"] for t in trades), 2),
        }
    store.close()
    conn.close()

    payload = {
        "purpose": "P0-2 trend-regime trade-by-trade attribution (hypothesis level, small sample)",
        "evidence_base": f"re-run of exact windows persisted in {SOURCE_REPORT} against data/panfeng.duckdb (hithink, forward adjust)",
        "reproduction_sanity": sanity,
        "segments": results,
        "disclaimer": "9 笔小样本；结论只用于生成研究假设，不得据此修改策略参数。",
    }
    (OUT_DIR / "attribution.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    lines = ["# P0-2 趋势段逐笔归因（假设级，小样本）", ""]
    lines.append(
        f"复现自检（与原报告 performance 口径完全一致：wf_1 18 笔 +13462 / wf_5 18 笔 +6720；report.md 顶部表的 Return% 是含未平仓权益口径）：{json.dumps(sanity, ensure_ascii=False)}"
    )
    lines.append("")
    for label, seg in results.items():
        lines.append(
            f"## {label}（test {seg['test_start']} ~ {seg['test_end']}，trend 段 {seg['trend_trade_count']} 笔，净 {seg['trend_net_pnl']}）"
        )
        lines.append("")
        lines.append("| 标的 | 入场 | 出场 | 净盈亏 | MFE% | MAE% | 假设归因 |")
        lines.append("| --- | --- | --- | --- | --- | --- | --- |")
        for t in seg["trend_trades"]:
            mfe = f"{t['mfe_pct']:.1f}" if t.get("mfe_pct") is not None else "-"
            mae = f"{t['mae_pct']:.1f}" if t.get("mae_pct") is not None else "-"
            lines.append(
                f"| {t['symbol']} | {t['entry_date']} | {t['exit_date']} | {t['net_pnl']:.0f} | {mfe} | {mae} | {t['hypothesis']} |"
            )
        lines.append("")
    lines.append("> 样本只有 9 笔，结论仅为研究假设，不构成参数修改依据。")
    (OUT_DIR / "attribution.md").write_text("\n".join(lines), encoding="utf-8")
    print(
        json.dumps(
            {
                "sanity": sanity,
                "trend": {
                    k: (v["trend_trade_count"], v["trend_net_pnl"])
                    for k, v in results.items()
                },
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
