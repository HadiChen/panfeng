#!/usr/bin/env python3
"""Forward-ingest the current session's call-auction snapshot (event-family Task 2).

hithink ``market auction-snapshot`` is ``window=today-only``: run this on the
target session (the scheduler lands it shortly after the 09:25 open auction
settles, Beijing).  Nothing before the first ingest day exists upstream and
nothing may be fabricated — ``panfeng/data/auction.py`` refuses non-final,
misdated, or non-trading-day payloads, and one failed batch aborts the whole
run before any row reaches the database.

Universe: every distinct A-share code in ``daily_bars`` (≈5.4k symbols in
≈54 upstream calls) plus ``--extra-symbol`` additions.  Data debt tracked in
``docs/v2/implementation-plan/end-to-end/07-hard-work-progress-tracker.md``.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.data.auction import AuctionSnapshotError, ingest_auction_snapshot
from panfeng.data.hithink import DataSourceError, HithinkClient
from panfeng.data.raw_cache import RawCache
from panfeng.data.source_status import observe
from panfeng.data.trading_calendar import TradingCalendarUnavailable, trading_days
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease
from tools.fetch_hithink import _record_raw_ingestion, parse_date  # noqa: E402


def universe_from_store(store: DuckDBStore, extras: Sequence[str]) -> list[str]:
    """All distinct A-share codes with daily bars, plus explicit extras."""

    codes = [
        str(row[0])
        for row in store.connection.execute(
            "SELECT DISTINCT thscode FROM daily_bars ORDER BY thscode"
        ).fetchall()
    ]
    return list(dict.fromkeys([*codes, *extras]))


def _guard_trade_date(target: date) -> str | None:
    """Reject non-trading days before any source call or write happens."""

    try:
        days = trading_days()
    except TradingCalendarUnavailable as exc:
        return f"trading calendar unavailable: {exc}"
    if target in days:
        return None
    before = max((day for day in days if day < target), default=None)
    after = min((day for day in days if day > target), default=None)
    return (
        f"--date {target.isoformat()} is not a trading day "
        f"(previous={before.isoformat() if before else 'none'}, "
        f"next={after.isoformat() if after else 'none'}); the auction "
        "snapshot source is today-only, so a holiday run would fetch "
        "nothing or a stale fallback"
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--date",
        required=True,
        type=parse_date,
        help="target trading date (the session whose 09:25 auction to capture)",
    )
    parser.add_argument(
        "--extra-symbol",
        action="append",
        default=[],
        help="additional A-share code to include (repeatable)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="debug: cap the universe to the first N codes",
    )
    parser.add_argument("--root", default=None)
    args = parser.parse_args()

    guard_error = _guard_trade_date(args.date)
    if guard_error is not None:
        print(
            json.dumps(
                {
                    "rows": 0,
                    "batches": 0,
                    "universe": 0,
                    "errors": [guard_error],
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1

    config = load_config(args.root)
    config.storage.ensure()
    client = HithinkClient(
        config.hithink_executable,
        RawCache(config.storage.raw_directory),
        config.hithink_timeout_seconds,
        min_interval_seconds=config.hithink_min_interval_seconds,
        max_retries=config.hithink_max_retries,
        backoff_seconds=config.hithink_backoff_seconds,
        index_history_cache_ttl_seconds=config.hithink_index_history_cache_ttl_seconds,
    )
    errors: list[str] = []
    rows = 0
    responses: list = []
    universe: list[str] = []

    with (
        writer_lease(config.storage.database, owner="fetch_auction"),
        DuckDBStore(config.storage.database) as store,
    ):
        universe = universe_from_store(store, args.extra_symbol)
        if args.limit > 0:
            universe = universe[: args.limit]
        try:
            rows, responses = ingest_auction_snapshot(
                store,
                client,
                thscodes=universe,
                trade_date=args.date,
                trading_days=trading_days(),
                ingest_at=datetime.now(timezone.utc),
            )
            for response in responses:
                _record_raw_ingestion(store, response.raw_path, response.command, True)
        except (DataSourceError, AuctionSnapshotError) as exc:
            errors.append(f"auction_snapshot: {exc}")
            raw_path = str(exc).rsplit("raw=", 1)[-1] if "raw=" in str(exc) else None
            if raw_path:
                _record_raw_ingestion(
                    store,
                    raw_path,
                    "market.auction-snapshot",
                    False,
                    str(exc),
                )
        store.write_source_status(
            "__market__",
            "auction_snapshot",
            observe(
                "hithink",
                ok=not errors,
                provider="hithink-finance",
                error_message="; ".join(errors) if errors else None,
                data_date=args.date.isoformat() if not errors else None,
            ),
        )

    result = {
        "rows": rows,
        "batches": len(responses),
        "universe": len(universe),
        "trade_date": args.date.isoformat(),
        "errors": errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
