#!/usr/bin/env python3
"""Build the daily cross-sectional factor ranking artifact (Task 5)."""

from __future__ import annotations

import argparse
import duckdb
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.fundamentals import build_factor_inputs
from panfeng.factors.pit_calendar import PIT_SOURCE
from panfeng.factors.reporting import build_daily_factor_report, write_daily_report
from panfeng.storage.duckdb_store import DuckDBStore


def _load_history(store: DuckDBStore, thscode: str, as_of: date, lookback: int):
    rows = store.connection.execute(
        """
        SELECT trade_date, open, high, low, close, volume, turnover
        FROM daily_bars
        WHERE thscode = ? AND adjust = 'forward' AND source = 'hithink'
          AND trade_date <= ?
        ORDER BY trade_date DESC
        LIMIT ?
        """,
        [thscode, as_of, lookback],
    ).fetchall()
    columns = ["trade_date", "open", "high", "low", "close", "volume", "turnover"]
    return [dict(zip(columns, row)) for row in reversed(rows)]


def _load_benchmark(store: DuckDBStore, benchmark: str, as_of: date):
    try:
        rows = store.connection.execute(
            """
            SELECT trade_date, close FROM index_daily_bars
            WHERE thscode = ? AND trade_date <= ? ORDER BY trade_date
            """,
            [benchmark, as_of],
        ).fetchall()
    except duckdb.CatalogException:
        # benchmark table/index absent is the expected degradation; anything
        # else (permissions, corruption, bad SQL) must surface
        return {}
    return {row[0]: float(row[1]) for row in rows if row[1] is not None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--db", default=None, help="DuckDB path override")
    parser.add_argument("--date", required=True)
    parser.add_argument("--benchmark", default="000300.SH")
    parser.add_argument("--lookback", type=int, default=200)
    parser.add_argument("--min-symbols", type=int, default=3)
    parser.add_argument("--symbol", action="append", default=[])
    parser.add_argument("--out-root", default=None)
    args = parser.parse_args(argv)

    config = load_config(args.root)
    database = Path(args.db) if args.db else config.storage.database
    as_of = date.fromisoformat(args.date)
    with DuckDBStore(database) as store:
        universe_as_of = as_of
        if args.symbol:
            symbols = sorted(set(args.symbol))
            universe_rows = []
        else:
            universe_rows = store.read_latest_stock_universe(as_of)
            if not universe_rows:
                # Historical replay days predate the first persisted universe
                # snapshot. Reuse the newest snapshot, but surface the
                # survivorship-bias window instead of silently returning an
                # empty (and misleadingly "clean") cross-section.
                raw_rows = store.connection.execute(
                    """
                    SELECT * FROM stock_universe
                    WHERE as_of_date = (SELECT max(as_of_date) FROM stock_universe)
                    """
                ).fetchall()
                columns = [d[0] for d in store.connection.description]
                universe_rows = [dict(zip(columns, row)) for row in raw_rows]
                if universe_rows:
                    universe_as_of = max(row["as_of_date"] for row in universe_rows)
            symbols = sorted(row["thscode"] for row in universe_rows)
        # 2026-12-31 拍板（§2.5 选项 B）：财报因子显式读法定披露日 as-of 的
        # 重述快照源（hithink 首见源仅 2 行样本、无日更，历史截面不可用）。
        # 估值截面仍走 hithink 首见源，两者语义分离、绝不混源。
        inputs = build_factor_inputs(store, as_of=as_of, fundamentals_source=PIT_SOURCE)
        benchmark = _load_benchmark(store, args.benchmark, as_of)
        history_cache: dict[str, Any] = {}

        def history(thscode: str, day: date):
            if thscode not in history_cache:
                history_cache[thscode] = _load_history(
                    store, thscode, day, args.lookback
                )
            return history_cache[thscode]

        report = build_daily_factor_report(
            symbols=symbols,
            as_of=as_of,
            history_provider=history,
            valuation_provider=lambda code, day: inputs.valuations.get(code),
            fundamentals_provider=lambda code, day: inputs.fundamentals.get(code),
            benchmark_by_date=benchmark,
            min_symbols=args.min_symbols,
            fundamentals_source=PIT_SOURCE,
        )

    root = (
        Path(args.out_root)
        if args.out_root
        else config.storage.reports_directory / "factors"
    )
    path = write_daily_report(root, report)
    summary = {
        "path": str(path),
        "status": report.status,
        "universe_as_of": universe_as_of.isoformat(),
        "universe_forward_days": max(0, (universe_as_of - as_of).days),
        "blocked_reason": report.blocked_reason,
        "fundamentals_source": report.fundamentals_source,
        "ranked_symbols": len(report.rows),
        "rejected": dict(report.rejected_counts),
        "benchmark_points": len(benchmark),
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if report.status == "complete" else 3


if __name__ == "__main__":
    raise SystemExit(main())
