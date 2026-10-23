#!/usr/bin/env python3
"""Replay a top-N factor portfolio from persisted ranking artifacts (Task 7)."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import date
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.portfolio import (
    Bar,
    ReplayConfig,
    TieredPortfolioReplayer,
)


def _load_bars(database: Path, start: date, end: date):
    connection = duckdb.connect(str(database), read_only=True)
    try:
        rows = connection.execute(
            """
            SELECT thscode, trade_date, open, close
            FROM daily_bars
            WHERE adjust = 'forward' AND source = 'hithink'
              AND trade_date BETWEEN ? AND ?
            ORDER BY thscode, trade_date
            """,
            [start, end],
        ).fetchall()
    finally:
        connection.close()
    bars: dict[str, dict[date, Bar]] = {}
    for thscode, trade_date, open_price, close_price in rows:
        if open_price is None or close_price is None:
            continue
        bars.setdefault(thscode, {})[trade_date] = Bar(
            trade_date, float(open_price), float(close_price)
        )
    return bars


def _load_schedule(root: Path, start: date, end: date):
    schedule: dict[date, list[str]] = {}
    for directory in sorted(root.glob("*/ranking.json")):
        try:
            day = date.fromisoformat(directory.parent.name)
        except ValueError:
            continue
        if not (start <= day <= end):
            continue
        payload = json.loads(directory.read_text(encoding="utf-8"))
        if payload.get("status") != "complete":
            continue
        ranked = sorted(
            (
                row
                for row in payload.get("rows", [])
                if isinstance(row, dict) and row.get("thscode")
            ),
            # mean of available percentiles — a sum would systematically
            # favour rows with *more* factors present (coverage bias)
            key=lambda row: (
                -statistics.fmean(
                    [
                        value
                        for value in (row.get("factor_percentiles") or {}).values()
                        if isinstance(value, (int, float))
                    ]
                )
            ),
        )
        if ranked:
            schedule[day] = [str(row["thscode"]) for row in ranked]
    return schedule


def _trading_days(
    bars: dict[str, dict[date, Bar]], start: date, end: date
) -> list[date]:
    days = {day for series in bars.values() for day in series if start <= day <= end}
    return sorted(days)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--db", default=None, help="DuckDB path override")
    parser.add_argument(
        "--reports-root", default=None, help="ranking artifact root override"
    )
    parser.add_argument("--date", required=True, help="replay end date")
    parser.add_argument("--start", default=None)
    parser.add_argument("--top-n", type=int, default=10)
    parser.add_argument("--rebalance-every", type=int, default=20)
    parser.add_argument("--initial-cash", type=float, default=1_000_000.0)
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
    bars = _load_bars(database, start, end)
    trade_days = _trading_days(bars, start, end)
    reports_root = (
        Path(args.reports_root)
        if args.reports_root
        else config.storage.reports_directory / "factors"
    )
    schedule = _load_schedule(reports_root, start, end)
    if not trade_days or not schedule:
        print(
            json.dumps({"error": "no bars or no complete ranking artifacts in window"})
        )
        return 1

    # Look-ahead guard: a ranking artifact dated D is computed from D's close,
    # so it may only be executed at the NEXT trading day's open.  Executing
    # same-day would trade on information that does not exist at the open.
    day_position = {day: index for index, day in enumerate(trade_days)}
    executable: dict[date, list[str]] = {}
    for day, symbols in schedule.items():
        index = day_position.get(day)
        if index is None or index + 1 >= len(trade_days):
            continue  # no next trading day in window — cannot execute honestly
        executable[trade_days[index + 1]] = symbols
    schedule = executable

    result = TieredPortfolioReplayer(
        ReplayConfig(
            initial_cash=args.initial_cash,
            top_n=args.top_n,
            rebalance_every=args.rebalance_every,
        )
    ).replay(trade_days=trade_days, bars=bars, ranking_schedule=schedule)
    payload = result.to_dict()
    payload.update(
        {
            "window": {"start": start.isoformat(), "end": end.isoformat()},
            "trading_days": len(trade_days),
            "ranking_days": len(schedule),
            "limitations": [
                "ranking artifacts dated D are executed at the next trading "
                "day's open (D+1); same-day execution would be look-ahead",
                "rows are ordered by the mean of available factor percentiles "
                "(backtest-only composite; production artifacts keep "
                "per-factor percentiles and no composite)",
            ],
        }
    )
    out = (
        Path(args.out)
        if args.out
        else config.storage.reports_directory
        / "factors"
        / f"portfolio-replay-{end.isoformat()}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {k: payload[k] for k in ("total_return", "max_drawdown", "turnover")}
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
