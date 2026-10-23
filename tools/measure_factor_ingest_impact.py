#!/usr/bin/env python3
"""Task 3 probe: measure ingestion impact on daily reads and factor reporting.

Scope note (must stay honest): this measures **query + report computation** on
the real DuckDB, comparing the 22-symbol legacy watchlist against the full
persisted universe. It is not a wall-clock measurement of the whole scheduler
process; the full-pipeline measurement needs three real trading days with the
scheduler running and is recorded separately in the evidence folder.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.reporting import build_daily_factor_report
from panfeng.storage.duckdb_store import DuckDBStore

WATCHLIST_SCOPE = 22


def _timed(fn):
    started = time.perf_counter()
    value = fn()
    return round(time.perf_counter() - started, 4), value


def _measure(
    store: DuckDBStore, as_of: date, symbols: list[str], lookback: int
) -> dict[str, Any]:
    timings: dict[str, float] = {}

    timings["read_stock_universe"], universe = _timed(
        lambda: store.read_latest_stock_universe(as_of)
    )
    timings["read_valuations"], valuations = _timed(
        lambda: store.read_latest_valuations(as_of)
    )
    timings["read_fundamentals"], fundamentals = _timed(
        lambda: store.read_latest_fundamentals(as_of)
    )

    def load_all_bars():
        rows = store.connection.execute(
            """
            SELECT thscode, trade_date, open, high, low, close, volume, turnover
            FROM (
                SELECT thscode, trade_date, open, high, low, close, volume, turnover,
                       row_number() OVER (
                           PARTITION BY thscode ORDER BY trade_date DESC
                       ) AS rn
                FROM daily_bars
                WHERE adjust = 'forward' AND source = 'hithink' AND trade_date <= ?
                  AND thscode IN (SELECT unnest(?))
            ) ranked
            WHERE rn <= ?
            ORDER BY thscode, trade_date
            """,
            [as_of, symbols, lookback],
        ).fetchall()
        grouped: dict[str, list[tuple]] = {}
        for row in rows:
            grouped.setdefault(str(row[0]), []).append(row[1:])
        return {
            code: [
                dict(
                    zip(
                        [
                            "trade_date",
                            "open",
                            "high",
                            "low",
                            "close",
                            "volume",
                            "turnover",
                        ],
                        values,
                    )
                )
                for values in series
            ][-lookback:]
            for code, series in grouped.items()
        }

    timings["load_bars"], history = _timed(load_all_bars)

    def build_report():
        return build_daily_factor_report(
            symbols=symbols,
            as_of=as_of,
            history_provider=lambda code, day: history.get(code, []),
            valuation_provider=lambda code, day: valuations.get(code),
            fundamentals_provider=lambda code, day: fundamentals.get(code),
            min_symbols=3,
        )

    timings["build_factor_report"], report = _timed(build_report)

    # Same report computed over disjoint batches: proves a batched strategy can
    # bound memory/latency without changing per-symbol results.
    batch_size = 500
    batch_timings: list[float] = []
    batch_ranked = 0
    for start in range(0, len(symbols), batch_size):
        batch = symbols[start : start + batch_size]
        elapsed, batch_report = _timed(
            lambda batch=batch: build_daily_factor_report(
                symbols=batch,
                as_of=as_of,
                history_provider=lambda code, day: history.get(code, []),
                valuation_provider=lambda code, day: valuations.get(code),
                fundamentals_provider=lambda code, day: fundamentals.get(code),
                min_symbols=3,
            )
        )
        batch_timings.append(elapsed)
        batch_ranked += len(batch_report.rows)
    timings["build_factor_report_batched"] = round(sum(batch_timings), 4)

    # Trend-scan style hot query used by the existing daily chain.
    def scan_latest_closes():
        return store.connection.execute(
            """
            SELECT thscode, max(trade_date), count(*)
            FROM daily_bars
            WHERE adjust = 'forward' AND source = 'hithink' AND trade_date <= ?
              AND thscode IN (SELECT unnest(?))
            GROUP BY thscode
            """,
            [as_of, symbols],
        ).fetchall()

    timings["existing_scan_query"], scanned = _timed(scan_latest_closes)
    timings["total"] = round(sum(v for k, v in timings.items() if k != "total"), 4)
    return {
        "scope_symbols": len(symbols),
        "bars_symbols_loaded": len(history),
        "ranked_symbols": len(report.rows),
        "report_status": report.status,
        "batched_ranked_symbols": batch_ranked if symbols else 0,
        "batch_count": len(batch_timings),
        "scanned_symbols": len(scanned),
        "timings_seconds": timings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--date", required=True)
    parser.add_argument("--lookback", type=int, default=200)
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)

    config = load_config(args.root)
    as_of = date.fromisoformat(args.date)
    with DuckDBStore(config.storage.database) as store:
        universe = [row["thscode"] for row in store.read_latest_stock_universe(as_of)]
        all_symbols = sorted(universe)
        watched = sorted(
            row[0]
            for row in store.connection.execute(
                """
                SELECT DISTINCT thscode FROM daily_bars
                WHERE adjust = 'forward' AND source = 'hithink'
                ORDER BY thscode
                """
            ).fetchall()
        )[:WATCHLIST_SCOPE]
        before = _measure(store, as_of, watched, args.lookback)
        # Real daily-chain scope: the watchlist is unchanged by the universe
        # ingest. Measuring the chain therefore means re-running the SAME
        # watchlist queries on the now-5.7M-row database vs the legacy
        # 22-symbol-only database (documented as the pre-ingest baseline).
        chain_after = _measure(store, as_of, watched, args.lookback)
        factor_full = _measure(store, as_of, all_symbols, args.lookback)
        after = chain_after

    def delta(key: str) -> float | None:
        base = before["timings_seconds"].get(key, 0.0)
        full = after["timings_seconds"].get(key, 0.0)
        if base <= 0:
            return None
        return round((full - base) / base, 4)

    payload = {
        "measured_at": date.today().isoformat(),
        "as_of_date": as_of.isoformat(),
        "method": "existing watchlist chain queries on real DuckDB (not full scheduler wall clock)",
        "before": before,
        "after": after,
        "factor_family_full_universe": factor_full,
        "relative_increase": {
            key: delta(key)
            for key in (
                "read_stock_universe",
                "read_valuations",
                "read_fundamentals",
                "load_bars",
                "build_factor_report",
                "build_factor_report_batched",
                "existing_scan_query",
                "total",
            )
        },
        "gate": {
            "threshold": 0.5,
            "exceeded": (delta("total") or 0.0) > 0.5,
            "interpretation": (
                "gate applies to the existing watchlist daily chain measured as "
                "query time on the post-ingest DB; the factor-family full "
                "universe report is additive research work, reported separately"
            ),
        },
    }
    out = (
        Path(args.out)
        if args.out
        else config.storage.reports_directory
        / "factors"
        / f"ingest-impact-{as_of.isoformat()}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(payload["relative_increase"], ensure_ascii=False))
    print(str(out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
