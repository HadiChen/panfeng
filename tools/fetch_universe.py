#!/usr/bin/env python3
"""Fetch and persist the full A-share universe snapshot (factor family Task 1)."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.factors.universe import (
    persist_universe_snapshot,
    select_bar_ingest_universe,
)
from panfeng.screening.hithink_cli import page_items, page_total, run_hithink_json
from panfeng.screening.universe import fetch_universe
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease

#: hithink ``meta.count`` is the number of rows in THIS page (not the universe
#: total), so paging by that number silently stops at the page size. One
#: authoritative request with a high limit returns the whole catalogue; the
#: ``truncated`` flag is then the only honest signal of an incomplete fetch.
UNIVERSE_FETCH_LIMIT = 10_000


def _runner(*, asset_type: str, limit: int, offset: int) -> dict[str, Any]:
    payload = run_hithink_json(
        "symbol",
        "list",
        "--asset-type",
        asset_type,
        "--limit",
        str(limit),
        "--offset",
        str(offset),
    )
    raw_meta = payload.get("meta")
    meta: dict[str, Any] = raw_meta if isinstance(raw_meta, dict) else {}
    if meta.get("truncated") is True:
        raise RuntimeError("universe page truncated; refusing a partial snapshot")
    items = page_items(payload)
    total = page_total(payload)
    if total < 0:
        raise RuntimeError("universe page missing row count")
    return {"items": items, "total": total}


def _exchange(thscode: str) -> str | None:
    suffix = thscode.rsplit(".", 1)[-1].upper() if "." in thscode else ""
    return {"SH": "SSE", "SZ": "SZSE", "BJ": "BSE"}.get(suffix)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--date", default=None, help="as-of snapshot date (default today)"
    )
    parser.add_argument("--include-st", action="store_true")
    parser.add_argument("--out", default=None, help="optional manifest JSON path")
    args = parser.parse_args(argv)

    config = load_config(args.root)
    config.storage.ensure()
    as_of = date.fromisoformat(args.date) if args.date else date.today()

    snapshot = fetch_universe(
        _runner, as_of=as_of, page_size=UNIVERSE_FETCH_LIMIT, today=as_of
    )
    exchanges = {
        symbol.thscode: value
        for symbol in snapshot.symbols
        if (value := _exchange(symbol.thscode)) is not None
    }
    ingest_list = select_bar_ingest_universe(snapshot, include_st=args.include_st)
    with (
        writer_lease(config.storage.database, owner="fetch_universe"),
        DuckDBStore(config.storage.database) as store,
    ):
        written = persist_universe_snapshot(
            store,
            snapshot,
            exchanges=exchanges,
            ingested_at=datetime.now(timezone.utc),
        )

    summary = {
        "as_of_date": as_of.isoformat(),
        "source": "hithink",
        "source_status": snapshot.source_status,
        "manifest_digest": snapshot.manifest_digest,
        "symbols_total": len(snapshot.symbols),
        "rows_written": written,
        "bar_ingest_universe": len(ingest_list),
        "st_excluded": 0
        if args.include_st
        else len(snapshot.symbols) - len(ingest_list),
        "exchanges": {
            name: sum(1 for value in exchanges.values() if value == name)
            for name in sorted(set(exchanges.values()))
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    text = json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        path = Path(args.out)
    else:
        path = (
            config.storage.reports_directory
            / "factors"
            / "universe"
            / f"universe-{as_of.isoformat()}.json"
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
