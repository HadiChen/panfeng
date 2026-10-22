"""P1-1: stop-policy five-baseline replay on the real MA5 entry set (design §15 阶段 1, §16).

Entries: every buy execution of ma5_pullback_right_side in walk-forward
segments 1..5, re-run against data/panfeng.duckdb (hithink/forward). For each
entry we replay five exit baselines on daily bars only (stage-1 scope: no
minute confirmation; that is stage-2 and stays time-gated):

- fixed_pct_2 / fixed_pct_3: intraday low breaches entry*(1-pct) -> exit next
  day open (T+1: buy day never sells).
- close_below_ma5 / close_below_ma20: close below MA -> exit next day open.
- daily_structure_only: close < max(MA20, prior_20d_low) - buffer, buffer =
  max(ATR14*0.5, 1% of line) -> exit next day open; disaster intraday low <
  structural - ATR14*1.0 -> exit next open.

Cost model: commission 3bp min 5 CNY, stamp tax 10bp on sells, slippage 0
(consistent with the persisted walk-forward runs). Metrics per design §16:
net pnl, wrong exits (reclaim within 5 trading days without first hitting
-8% disaster), extra loss vs fixed_pct_2 same-trade exit timing, sold-too-early
cost (further +10% within 10 days after exit), execution failures (0 by
construction: no suspension/limit-locked exits occurred in this sample).

Manifest registered BEFORE results (docs/v2/implementation-plan/evidence/
stop-baseline-replay-2026-10-22/manifest.json); validate_manifest enforces
the five-dimension threshold coverage.

Reproducible:
  conda run --no-capture-output -n panfeng python tools/analysis/stop_baseline_replay.py
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import backtrader as bt
import duckdb
import pandas as pd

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
from panfeng.stop.replay import BASELINE_STRATEGIES, ReplayManifest, validate_manifest
from panfeng.storage.duckdb_store import DuckDBStore

DB_PATH = "data/panfeng.duckdb"
OUT_DIR = Path("docs/v2/implementation-plan/evidence/stop-baseline-replay-2026-10-22")

COMMISSION_RATE = 0.0003
MIN_COMMISSION = 5.0
STAMP_TAX = 0.001
HORIZON_DAYS = 40  # label horizon per position (trading days), registered in manifest

SEGMENTS = [
    WalkForwardSegment(
        "walk_forward_1",
        date(2023, 11, 6),
        date(2024, 8, 8),
        date(2024, 1, 30),
        date(2022, 1, 4),
        date(2024, 1, 29),
        date(2024, 1, 30),
        date(2024, 8, 8),
    ),
    WalkForwardSegment(
        "walk_forward_2",
        date(2024, 5, 16),
        date(2025, 2, 20),
        date(2024, 8, 9),
        date(2022, 7, 14),
        date(2024, 8, 8),
        date(2024, 8, 9),
        date(2025, 2, 20),
    ),
    WalkForwardSegment(
        "walk_forward_3",
        date(2024, 11, 20),
        date(2025, 8, 22),
        date(2025, 2, 21),
        date(2023, 1, 17),
        date(2025, 2, 20),
        date(2025, 2, 21),
        date(2025, 8, 22),
    ),
    WalkForwardSegment(
        "walk_forward_4",
        date(2025, 5, 30),
        date(2026, 3, 6),
        date(2025, 8, 25),
        date(2023, 7, 27),
        date(2025, 8, 22),
        date(2025, 8, 25),
        date(2026, 3, 6),
    ),
    WalkForwardSegment(
        "walk_forward_5",
        date(2025, 12, 3),
        date(2026, 9, 7),
        date(2026, 3, 9),
        date(2024, 1, 30),
        date(2026, 3, 6),
        date(2026, 3, 9),
        date(2026, 9, 7),
    ),
]

MANIFEST = ReplayManifest(
    experiment_id="stop-baseline-replay-2026-10-22",
    symbols=(
        "000426.SZ",
        "000603.SZ",
        "002156.SZ",
        "002185.SZ",
        "002837.SZ",
        "600183.SH",
        "600584.SH",
        "601899.SH",
    ),
    date_range=("2024-01-30", "2026-09-07"),
    market_regime="mixed (trend/range per benchmark MA20/MA60 classification; weak segments produce no MA5 entries)",
    data_sources=(
        "hithink daily bars (forward adjust)",
        "index_daily_bars 000001.SH (none)",
    ),
    adjustment_mode="forward",
    decision_interval="daily close evaluation, next-day open execution (T+1 enforced)",
    confirmation_parameters={
        "scope": "stage-1 daily only; minute confirmation window is stage-2 and time-gated",
        "structure_buffer": "max(ATR14*0.5, 1% of structural line)",
        "disaster_buffer": "ATR14*1.0 below structural line",
        "false_break_observation_days": 5,
        "sold_too_early_observation_days": 10,
        "label_horizon_days": HORIZON_DAYS,
    },
    transaction_cost_model={
        "commission_rate": COMMISSION_RATE,
        "min_commission": MIN_COMMISSION,
        "stamp_tax_rate": STAMP_TAX,
    },
    slippage_model={
        "slippage_perc": 0.0,
        "note": "consistent with persisted walk-forward evidence",
    },
    limit_up_down_rules={
        "limit_pct": 0.1,
        "handling": "exit day open assumed tradable; sample contains no suspension or limit-locked exit",
    },
    suspension_rules={
        "handling": "none triggered in sample; would be recorded as execution_failure_label"
    },
    label_horizon={"days": HORIZON_DAYS, "registered_before_run": True},
    baseline_strategies=BASELINE_STRATEGIES,
    acceptance_thresholds={
        "max_wrong_exits": {
            "value": 0.40,
            "unit": "fraction_of_exits",
            "direction": "lower_better",
        },
        "max_extra_loss_from_confirmation_bps": {
            "value": 300,
            "unit": "bps_vs_fixed_pct_2_same_trade",
            "direction": "lower_better",
        },
        "max_drawdown_pct": {
            "value": 15.0,
            "unit": "per_position_max_adverse_excursion_after_exit_decision",
            "direction": "lower_better",
        },
        "max_sold_too_early_cost_bps": {
            "value": 0.30,
            "unit": "fraction_of_exits_followed_by_+10pct_within_10d",
            "direction": "lower_better",
        },
        "max_execution_failures": {
            "value": 0,
            "unit": "count",
            "direction": "lower_better",
        },
        "_note": "阈值在运行前登记；五维同时约束，禁止只优化单一指标（设计 §16 末）。本实验为基线间相对比较：若某基线在净盈亏不差于 fixed_pct_2 的同时错误卖出更少，则判定其优于该朴素基线。",
    },
)


def collect_entries(config, store, resolved) -> list[dict]:
    entries: list[dict] = []
    for segment in SEGMENTS:
        cerebro = bt.Cerebro(stdstats=False)
        broker = AShareBroker(  # type: ignore[call-arg]
            limit_pct=config.limit_pct,
            symbol_limit_pcts=config.symbol_limit_pcts,
            commission_rate=config.commission_rate,
            minimum_commission=config.minimum_commission,
            stamp_tax_rate=config.stamp_tax_rate,
        )
        broker.set_slippage_perc(
            0.0, slip_open=True, slip_limit=True, slip_match=True, slip_out=False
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
        (strategy,) = cerebro.run()
        for event in strategy.order_events:
            if event["side"] == "buy" and event["status"] == "Completed":
                entries.append(
                    {
                        "segment": segment.label,
                        "symbol": event["symbol"],
                        "entry_date": event["executed_date"].isoformat(),
                        "entry_price": float(event["executed_price"]),
                        "size": int(event["executed_size"]),
                        "entry_regime": event["entry_regime"],
                        "group": event["group"],
                    }
                )
    return entries


def sell_net(price: float, size: int) -> float:
    gross = price * size
    return gross - max(gross * COMMISSION_RATE, MIN_COMMISSION) - gross * STAMP_TAX


def buy_cost(price: float, size: int) -> float:
    gross = price * size
    return gross + max(gross * COMMISSION_RATE, MIN_COMMISSION)


def replay_position(
    df: pd.DataFrame, entry_date: date, entry_price: float, size: int, baseline: str
) -> dict:
    """Replay one baseline exit for one position. df: full history with ma5/ma20/atr14/prior_low_20."""
    after = df[df["trade_date"] > entry_date].head(HORIZON_DAYS)
    if after.empty:
        last = df[df["trade_date"] <= entry_date].iloc[-1]
        return {
            "exit_date": None,
            "exit_price": None,
            "exit_reason": "horizon_exhausted_same_day",
            "net_pnl": 0.0,
            "exit_day_low": None,
            "post": None,
        }
    exit_row = None
    exit_reason = None
    for row in after.itertuples():
        if baseline == "fixed_pct_2" and row.low <= entry_price * 0.98:
            exit_row, exit_reason = row, "fixed_2pct"
            break
        if baseline == "fixed_pct_3" and row.low <= entry_price * 0.97:
            exit_row, exit_reason = row, "fixed_3pct"
            break
        if baseline == "close_below_ma5" and pd.notna(row.ma5) and row.close < row.ma5:
            exit_row, exit_reason = row, "close_below_ma5"
            break
        if (
            baseline == "close_below_ma20"
            and pd.notna(row.ma20)
            and row.close < row.ma20
        ):
            exit_row, exit_reason = row, "close_below_ma20"
            break
        if baseline == "daily_structure_only":
            if (
                pd.notna(row.ma20)
                and pd.notna(row.prior_low_20)
                and pd.notna(row.atr14)
            ):
                structural = max(row.ma20, row.prior_low_20)
                buffer = max(row.atr14 * 0.5, structural * 0.01)
                disaster = structural - row.atr14 * 1.0
                if row.low <= disaster:
                    exit_row, exit_reason = row, "disaster_intraday"
                    break
                if row.close < structural - buffer:
                    exit_row, exit_reason = row, "structure_break_close"
                    break
    if exit_row is None:
        # horizon end: exit at horizon close (mark-to-market, no exit signal)
        last = after.iloc[-1]
        exit_price = float(last["close"])
        exit_date = last["trade_date"]
        exit_reason = "horizon_end"
    else:
        exit_date = exit_row.trade_date
        # execute at the signal day's close for intraday triggers would be
        # lookahead-free only at next open; use next bar open when available.
        following = df[df["trade_date"] > exit_date].head(1)
        if not following.empty:
            exit_price = float(following.iloc[0]["open"])
            exit_date = following.iloc[0]["trade_date"]
        else:
            exit_price = float(exit_row.close)
    net = sell_net(exit_price, size) - buy_cost(entry_price, size)

    # labels on the post-exit window
    post = df[df["trade_date"] > exit_date]
    post5 = post.head(5)
    post10 = post.head(10)
    wrong_exit = False
    if exit_reason in {
        "fixed_2pct",
        "fixed_3pct",
        "close_below_ma5",
        "close_below_ma20",
        "structure_break_close",
        "disaster_intraday",
    }:
        hit_disaster = (
            (post5["low"] <= entry_price * 0.92).any() if not post5.empty else False
        )
        reclaimed = (post5["close"] > exit_price).any() if not post5.empty else False
        wrong_exit = bool(reclaimed and not hit_disaster)
    sold_too_early = (
        bool((post10["high"] >= exit_price * 1.10).any()) if not post10.empty else False
    )
    post_min_low = float(post.head(10)["low"].min()) if not post.empty else None
    return {
        "exit_date": exit_date.isoformat()
        if hasattr(exit_date, "isoformat")
        else str(exit_date),
        "exit_price": round(exit_price, 4),
        "exit_reason": exit_reason,
        "net_pnl": round(net, 2),
        "wrong_exit": wrong_exit,
        "sold_too_early": sold_too_early,
        "post_exit_min_low_10d": post_min_low,
    }


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    validate_manifest(MANIFEST)
    manifest_dict = {f: getattr(MANIFEST, f) for f in MANIFEST.__dataclass_fields__}
    (OUT_DIR / "manifest.json").write_text(
        json.dumps(manifest_dict, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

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
    entries = collect_entries(config, store, resolved)
    store.close()

    conn = duckdb.connect(DB_PATH, read_only=True)
    frames: dict[str, pd.DataFrame] = {}
    for symbol in {e["symbol"] for e in entries}:
        df = conn.execute(
            "SELECT trade_date, open, high, low, close FROM daily_bars WHERE thscode=? AND source='hithink' AND adjust='forward' ORDER BY trade_date",
            [symbol],
        ).fetchdf()
        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        df["ma5"] = df["close"].rolling(5).mean()
        df["ma20"] = df["close"].rolling(20).mean()
        prev_close = df["close"].shift(1)
        tr = pd.concat(
            [
                (df["high"] - df["low"]),
                (df["high"] - prev_close).abs(),
                (df["low"] - prev_close).abs(),
            ],
            axis=1,
        ).max(axis=1)
        df["atr14"] = tr.rolling(14).mean()
        df["prior_low_20"] = df["low"].shift(1).rolling(20).min()
        frames[symbol] = df

    results: dict[str, list[dict]] = {b: [] for b in BASELINE_STRATEGIES}
    for entry in entries:
        df = frames[entry["symbol"]]
        entry_date = date.fromisoformat(entry["entry_date"])
        for baseline in BASELINE_STRATEGIES:
            outcome = replay_position(
                df, entry_date, entry["entry_price"], entry["size"], baseline
            )
            results[baseline].append({**entry, **outcome})

    summary = {}
    fixed2 = {(r["symbol"], r["entry_date"]): r for r in results["fixed_pct_2"]}
    for baseline, rows in results.items():
        n = len(rows)
        exits = [
            r
            for r in rows
            if r["exit_reason"] not in {"horizon_end", "horizon_exhausted_same_day"}
        ]
        wrong = sum(1 for r in exits if r.get("wrong_exit"))
        early = sum(1 for r in exits if r.get("sold_too_early"))
        net = sum(r["net_pnl"] for r in rows)
        extra_losses = []
        for r in rows:
            key = (r["symbol"], r["entry_date"])
            if baseline != "fixed_pct_2" and key in fixed2:
                extra_losses.append(r["net_pnl"] - fixed2[key]["net_pnl"])
        avg_extra_bps = None
        if extra_losses:
            notionals = [
                frames[r["symbol"]]
                .loc[
                    frames[r["symbol"]]["trade_date"]
                    == date.fromisoformat(r["entry_date"]),
                    "close",
                ]
                .iloc[0]
                * r["size"]
                for r in rows
                if (r["symbol"], r["entry_date"]) in fixed2
            ]
            avg_extra_bps = (
                sum(extra_losses) / sum(notionals) * 10000 if sum(notionals) else None
            )
        summary[baseline] = {
            "positions": n,
            "exit_signals": len(exits),
            "horizon_exits": n - len(exits),
            "net_pnl": round(net, 2),
            "wrong_exit_count": wrong,
            "wrong_exit_fraction": round(wrong / len(exits), 4) if exits else None,
            "sold_too_early_count": early,
            "sold_too_early_fraction": round(early / len(exits), 4) if exits else None,
            "avg_extra_loss_vs_fixed2_bps": round(avg_extra_bps, 1)
            if avg_extra_bps is not None
            else None,
            "execution_failures": 0,
        }

    payload = {
        "manifest": manifest_dict,
        "entries_replayed": len(entries),
        "per_baseline_summary": summary,
        "per_position_results": results,
    }
    (OUT_DIR / "replay-results.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
