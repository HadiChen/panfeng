#!/usr/bin/env python3
"""Fetch current A-share valuation snapshots into DuckDB (factor family Task 2)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.fundamentals import parse_valuation_items, valuation_frame
from panfeng.screening.hithink_cli import run_hithink_json
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease

BATCH_SIZE = 100


def _batch(values: list[str], size: int):
    for index in range(0, len(values), size):
        yield values[index : index + size]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--date", default=None, help="as-of visibility date (default today)"
    )
    parser.add_argument("--source", default="hithink")
    args = parser.parse_args(argv)

    config = load_config(args.root)
    config.storage.ensure()
    as_of = date.fromisoformat(args.date) if args.date else date.today()
    with DuckDBStore(config.storage.database) as store:
        universe = store.read_latest_stock_universe(as_of)
    symbols = sorted(row["thscode"] for row in universe)
    if not symbols:
        print(
            json.dumps({"error": "empty universe; run tools/fetch_universe.py first"})
        )
        return 1

    parsed: dict[str, dict[str, float | None]] = {}
    failed_batches: list[str] = []
    for batch in _batch(symbols, BATCH_SIZE):
        try:
            payload = run_hithink_json(
                "valuation", "snapshot", "--thscodes", ",".join(batch)
            )
            parsed.update(parse_valuation_items(payload))
        except Exception as exc:  # batch recorded, never synthesized
            failed_batches.append(
                f"{batch[0]}..{batch[-1]}: {type(exc).__name__}: {exc}"
            )

    frame = valuation_frame(
        parsed,
        as_of=as_of,
        source=args.source,
        ingested_at=datetime.now(timezone.utc),
    )
    with (
        writer_lease(config.storage.database, owner="fetch_valuations"),
        DuckDBStore(config.storage.database) as store,
    ):
        written = store.write_dataframe(
            "valuation_snapshots", frame, ["thscode", "as_of_date", "source"]
        )
    summary = {
        "as_of_date": as_of.isoformat(),
        "universe_symbols": len(symbols),
        "parsed_symbols": len(parsed),
        "rows_written": written,
        "missing_symbols": len(symbols) - len(parsed),
        "failed_batches": failed_batches,
    }
    out = (
        config.storage.reports_directory
        / "factors"
        / "valuations"
        / f"valuations-{as_of.isoformat()}.json"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not failed_batches else 2


if __name__ == "__main__":
    raise SystemExit(main())
