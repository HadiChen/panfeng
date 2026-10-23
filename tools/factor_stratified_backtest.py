#!/usr/bin/env python3
"""Two-year decile/tier stratified backtest for the factor family (Task 7).

Builds the ranking schedule directly from DuckDB bars + as-of fundamentals,
then replays the **same** top-N portfolio engine used in production so the
reported return is what the shipped code path produces. Tier forward returns
are reported separately with monotonicity disclosure (never tuned to look
monotone).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date, timedelta
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.compute import FACTOR_NAMES, compute_extended_factors
from panfeng.factors.portfolio import Bar, ReplayConfig, TieredPortfolioReplayer
from panfeng.storage.duckdb_store import DuckDBStore


def _load_all_bars(store: DuckDBStore, start: date, end: date):
    rows = store.connection.execute(
        """
        SELECT thscode, trade_date, open, high, low, close, volume, turnover
        FROM daily_bars
        WHERE adjust = 'forward' AND source = 'hithink'
          AND trade_date BETWEEN ? AND ?
        ORDER BY thscode, trade_date
        """,
        [start, end],
    ).fetchall()
    columns = [
        "thscode",
        "trade_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "turnover",
    ]
    by_symbol: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        item = dict(zip(columns, row))
        by_symbol.setdefault(str(item["thscode"]), []).append(item)
    return by_symbol


def _benchmark(store: DuckDBStore, code: str, start: date, end: date):
    rows = store.connection.execute(
        """
        SELECT trade_date, close FROM index_daily_bars
        WHERE thscode = ? AND trade_date BETWEEN ? AND ? ORDER BY trade_date
        """,
        [code, start, end],
    ).fetchall()
    return {row[0]: float(row[1]) for row in rows if row[1] is not None}


def visible_as_of(
    inputs: list[dict[str, Any]], day: date, key: str
) -> dict[str, dict[str, Any]]:
    """Latest snapshot per symbol among rows whose ``as_of_date <= day``.

    This is the look-ahead guard for backtests: rows first fetched after the
    rebalance date must be invisible, even if their report period is older.
    """

    visible_rows = [row for row in inputs if row["as_of_date"] <= day]
    if not visible_rows:
        return {}
    best: dict[str, dict[str, Any]] = {}
    for row in visible_rows:
        symbol = str(row["thscode"])
        current = best.get(symbol)
        if current is None or str(row.get(key, "")) >= str(current.get(key, "")):
            best[symbol] = row
    return best


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--db", default=None)
    parser.add_argument("--date", required=True)
    parser.add_argument("--start", default=None)
    parser.add_argument("--top-n", type=int, default=20)
    parser.add_argument("--rebalance-every", type=int, default=20)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    config = load_config(args.root)
    end = date.fromisoformat(args.date)
    start = (
        date.fromisoformat(args.start)
        if args.start
        else date(end.year - 2, end.month, end.day)
    )
    database = Path(args.db) if args.db else config.storage.database

    # Warm-up: factor windows need 121+ trailing bars on the first rebalance
    # day. Loading only from ``start`` silently made the first ~6 months
    # unrankable and shrank the evaluated window without disclosure.
    warmup_start = start - timedelta(days=260)
    with DuckDBStore(database) as store:
        bars = _load_all_bars(store, warmup_start, end)
        benchmark = _benchmark(store, "000300.SH", start, end)
        # Load every snapshot, never just the latest: the per-day as-of filter
        # below is what keeps 2026 snapshots out of 2024 rebalances.
        valuation_rows = store.connection.execute(
            "SELECT * FROM valuation_snapshots"
        ).fetchall()
        valuation_columns = [d[0] for d in store.connection.description]
        fundamental_rows = store.connection.execute(
            "SELECT * FROM fundamentals_snapshots"
        ).fetchall()
        fundamental_columns = [d[0] for d in store.connection.description]

    valuations_by_date = [dict(zip(valuation_columns, row)) for row in valuation_rows]
    fundamentals_by_date = [
        dict(zip(fundamental_columns, row)) for row in fundamental_rows
    ]

    def visible(inputs: list[dict[str, Any]], day: date, key: str):
        return visible_as_of(inputs, day, key)

    trade_days = sorted(
        {
            row["trade_date"]
            for series in bars.values()
            for row in series
            if start <= row["trade_date"] <= end
        }
    )
    if not trade_days:
        print(json.dumps({"error": "no bars in window"}))
        return 1

    rebalance_days = trade_days[:: args.rebalance_every]
    schedule: dict[date, list[str]] = {}
    tier_returns: dict[int, list[float]] = {0: [], 1: [], 2: []}

    for position, day in enumerate(rebalance_days):
        day_valuations = visible(valuations_by_date, day, "as_of_date")
        day_fundamentals = visible(fundamentals_by_date, day, "report_period")
        scored = []
        for symbol, history in bars.items():
            window = [row for row in history if row["trade_date"] <= day][-200:]
            if len(window) < 121:
                continue
            values = compute_extended_factors(
                window,
                benchmark_by_date=benchmark,
                valuation=day_valuations.get(symbol),
                fundamentals=day_fundamentals.get(symbol),
            )
            scored.append((symbol, values))
        if len(scored) < 30:
            continue
        percentiles: dict[str, dict[str, float]] = {}
        for name in FACTOR_NAMES:
            present: list[tuple[str, float]] = []
            for symbol, values in scored:
                value = values.get(name)
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    present.append((symbol, float(value)))
            if len(present) < 3:
                continue
            present.sort(key=lambda item: item[1])
            n = len(present)
            for rank, (symbol, _) in enumerate(present):
                pct = rank / (n - 1) if n > 1 else 1.0
                if name in ("pe_ttm", "pb_mrq", "ps_ttm", "volatility_20d"):
                    pct = 1.0 - pct  # lower is better
                percentiles.setdefault(symbol, {})[name] = pct
        composite = [
            (symbol, statistics.fmean(values.values()))
            for symbol, values in percentiles.items()
            if values
        ]
        composite.sort(key=lambda item: -item[1])
        schedule[day] = [symbol for symbol, _ in composite]

        next_day = (
            rebalance_days[position + 1]
            if position + 1 < len(rebalance_days)
            else min(end, day + timedelta(days=21))
        )
        third = max(1, len(composite) // 3)
        for tier_index, group in enumerate(
            (composite[:third], composite[third : 2 * third], composite[2 * third :])
        ):
            returns = []
            for symbol, _ in group:
                series = bars.get(symbol, [])
                base = next(
                    (row["close"] for row in series if row["trade_date"] >= day), None
                )
                later = next(
                    (row["close"] for row in series if row["trade_date"] >= next_day),
                    None,
                )
                # explicit None checks: 0.0 is never a valid close and must
                # not be silently dropped by a truthiness test
                if base is not None and later is not None and base > 0:
                    returns.append(later / base - 1.0)
            if returns:
                tier_returns[tier_index].append(statistics.fmean(returns))
        if position % 10 == 0:
            print(
                f"rebalance {position + 1}/{len(rebalance_days)} ranked={len(composite)}",
                flush=True,
            )

    if not schedule:
        print(json.dumps({"error": "no cross-section met the 30-symbol minimum"}))
        return 1

    replayer = TieredPortfolioReplayer(
        ReplayConfig(initial_cash=1_000_000.0, top_n=args.top_n, rebalance_every=1)
    )
    # Bars for the engine: a 0 open is dirty data (no real A-share bar opens
    # at 0) and must not be silently replaced with the close.
    engine_bars = {
        symbol: {
            row["trade_date"]: Bar(
                row["trade_date"], float(row["open"]), float(row["close"])
            )
            for row in series
            if row["open"] is not None and row["close"] is not None and row["open"] > 0
        }
        for symbol, series in bars.items()
    }
    # Look-ahead guard: the signal window ends at day D's close, so the
    # basket may only be executed at the NEXT trading day's open.
    day_position = {day: index for index, day in enumerate(trade_days)}
    executable: dict[date, list[str]] = {}
    for day, symbols in schedule.items():
        index = day_position.get(day)
        if index is None or index + 1 >= len(trade_days):
            continue
        executable[trade_days[index + 1]] = symbols
    # Rebalance exactly on (shifted) ranking days: sparse calendar.
    result = replayer.replay(
        trade_days=trade_days,
        bars=engine_bars,
        ranking_schedule=executable,
    )

    tier_summary = {}
    for tier_index, label in enumerate(("top", "middle", "bottom")):
        returns = tier_returns[tier_index]
        tier_summary[label] = {
            "periods": len(returns),
            "mean_period_return": round(statistics.fmean(returns), 6)
            if returns
            else None,
        }
    monotone = None
    top_mean = tier_summary["top"]["mean_period_return"]
    bottom_mean = tier_summary["bottom"]["mean_period_return"]
    if top_mean is not None and bottom_mean is not None:
        monotone = top_mean > bottom_mean

    payload = {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "warmup_start": warmup_start.isoformat(),
        "rebalance_count": len(executable),
        "planned_rebalance_count": len(rebalance_days),
        "rebalance_every_trading_days": args.rebalance_every,
        "tier_forward_returns": tier_summary,
        "tiers_monotone_top_gt_bottom": monotone,
        "monotonicity_note": (
            "three-tier mean forward return reported as-is; "
            "no parameter tuning to force monotonicity"
        ),
        "portfolio": result.to_dict(),
        "limitations": [
            "factor composites are equal-weighted percentile means for the backtest only; "
            "the production ranking artifact keeps per-factor percentiles and no composite",
            "as-of fundamentals are first-fetch only, so long-history factor coverage is absent",
            "signals computed at day D's close are executed at day D+1's open "
            "(look-ahead guard); the portfolio return therefore spans "
            "open-to-open, while tier_forward_returns are measured "
            "close-to-close — the two metrics are related but not identical",
            "the final tier horizon is truncated at the window end and measured "
            "in calendar days, so its mean is not strictly comparable to full "
            "20-trading-day periods",
        ],
    }
    out = (
        Path(args.out)
        if args.out
        else config.storage.reports_directory
        / "factors"
        / f"stratified-backtest-{end.isoformat()}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "out": str(out),
                "rebalances": len(schedule),
                "tiers": tier_summary,
                "monotone": monotone,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
