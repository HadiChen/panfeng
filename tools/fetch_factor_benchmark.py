#!/usr/bin/env python3
"""Ingest the benchmark index history used by relative-strength factors."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.screening.hithink_cli import run_hithink_json
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease
from tools.fetch_hithink import date_ms

BENCHMARK = "000300.SH"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument("--code", default=BENCHMARK)
    parser.add_argument("--start", default="2022-01-04")
    parser.add_argument("--date", default=None)
    args = parser.parse_args(argv)

    config = load_config(args.root)
    config.storage.ensure()
    end = date.fromisoformat(args.date) if args.date else date.today()
    start = date.fromisoformat(args.start)
    payload = run_hithink_json(
        "index",
        "history",
        "--thscode",
        args.code,
        "--start-ms",
        str(date_ms(start)),
        "--end-ms",
        str(date_ms(end)),
    )
    data = payload.get("data") or {}
    items = data.get("item") or []
    if not items:
        print(json.dumps({"error": "benchmark history empty"}))
        return 1
    rows = []
    for item in items:
        stamp = int(item["date_ms"])
        rows.append(
            {
                "thscode": args.code,
                "trade_date": date.fromtimestamp(stamp / 1000),
                "open": item.get("open_price"),
                "high": item.get("high_price"),
                "low": item.get("low_price"),
                "close": item.get("close_price"),
                "volume": item.get("volume"),
                "turnover": item.get("turnover"),
                "source": "hithink",
                "adjust": "none",
                "timestamp": stamp,
                "ingested_at": datetime.now(timezone.utc),
            }
        )
    import pandas as pd

    frame = pd.DataFrame(rows)
    with (
        writer_lease(config.storage.database, owner="fetch_factor_benchmark"),
        DuckDBStore(config.storage.database) as store,
    ):
        written = store.write_dataframe(
            "index_daily_bars",
            frame,
            ["thscode", "trade_date", "source", "adjust"],
        )
    summary = {
        "code": args.code,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "rows_written": written,
    }
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
