#!/usr/bin/env python3
"""Fetch quarterly financial indicators into as-of snapshots (Task 2)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.fundamentals import (
    fundamentals_frame,
    parse_financial_indicator_payload,
)
from panfeng.screening.hithink_cli import run_hithink_json
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--report", required=True, help="report period, e.g. 2026-2")
    parser.add_argument(
        "--date", default=None, help="first-fetch visibility date (default today)"
    )
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--symbol", action="append", default=[])
    parser.add_argument("--source", default="hithink")
    parser.add_argument("--progress-dir", default=None)
    args = parser.parse_args(argv)

    config = load_config(args.root)
    config.storage.ensure()
    as_of = date.fromisoformat(args.date) if args.date else date.today()
    with DuckDBStore(config.storage.database) as store:
        universe = store.read_latest_stock_universe(as_of)
    symbols = (
        sorted(args.symbol)
        if args.symbol
        else sorted(row["thscode"] for row in universe)
    )
    if args.limit > 0:
        symbols = symbols[: args.limit]
    if not symbols:
        print(
            json.dumps({"error": "empty universe; run tools/fetch_universe.py first"})
        )
        return 1

    progress_dir = (
        Path(args.progress_dir)
        if args.progress_dir
        else config.storage.reports_directory / "factors" / "fundamentals"
    )
    progress_dir.mkdir(parents=True, exist_ok=True)
    progress_path = progress_dir / f"progress-{args.report}.jsonl"
    done: set[str] = set()
    if progress_path.is_file():
        for line in progress_path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.get("status") == "ok" and row.get("thscode"):
                done.add(str(row["thscode"]))

    rows: list[dict] = []
    failed: list[str] = []
    with progress_path.open("a", encoding="utf-8") as handle:
        for index, thscode in enumerate(symbols, start=1):
            if thscode in done:
                continue
            try:
                payload = run_hithink_json(
                    "financials",
                    "indicators",
                    "--thscode",
                    thscode,
                    "--report",
                    args.report,
                )
                values = parse_financial_indicator_payload(payload)
            except Exception as exc:  # recorded, never synthesized
                failed.append(f"{thscode}: {type(exc).__name__}: {exc}")
                handle.write(
                    json.dumps(
                        {"thscode": thscode, "status": "failed", "error": str(exc)},
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                handle.flush()
                continue
            rows.append({"thscode": thscode, "report_period": args.report, **values})
            handle.write(
                json.dumps({"thscode": thscode, "status": "ok"}, ensure_ascii=False)
                + "\n"
            )
            handle.flush()
            if index % 100 == 0:
                print(f"fundamentals {index}/{len(symbols)}", flush=True)

    frame = fundamentals_frame(
        rows,
        as_of=as_of,
        source=args.source,
        ingested_at=datetime.now(timezone.utc),
    )
    with (
        writer_lease(config.storage.database, owner="fetch_fundamentals"),
        DuckDBStore(config.storage.database) as store,
    ):
        written = store.write_dataframe(
            "fundamentals_snapshots",
            frame,
            ["thscode", "report_period", "as_of_date", "source"],
        )
    summary = {
        "report_period": args.report,
        "as_of_date": as_of.isoformat(),
        "requested_symbols": len(symbols),
        "rows_written": written,
        "failed_symbols": len(failed),
        "failures": failed[:50],
        "progress_file": str(progress_path),
    }
    out = progress_dir / f"report-{args.report}.json"
    out.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                k: summary[k]
                for k in (
                    "report_period",
                    "requested_symbols",
                    "rows_written",
                    "failed_symbols",
                )
            },
            ensure_ascii=False,
        )
    )
    return 0 if not failed else 2


if __name__ == "__main__":
    raise SystemExit(main())
