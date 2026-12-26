#!/usr/bin/env python3
"""Fetch current A-share valuation snapshots into DuckDB (factor family Task 2).

Forward ingestion (data-debt "基本面/估值" 收口 2026-12-26): upstream serves
only the CURRENT cross-section, so valuation history cannot be backfilled —
each session's section must be captured on/after that session.  The tool:

- refuses non-trading days before any source call or write happens;
- walks the live universe (``daily_bars`` distinct) in 100-code batches
  through :class:`HithinkClient` (raw-cache provenance, rate limit, retries);
- is fail-closed: ANY failed or empty batch aborts the whole day's write;
- is idempotent per ``as_of`` (delete-then-insert on the store key).

Schedule: daily shortly after the close (16:50 Beijing), when the day's
PE/PB cross-section is final.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.config import load_config
from panfeng.data.hithink import DataSourceError, HithinkClient
from panfeng.data.raw_cache import RawCache
from panfeng.data.source_status import observe
from panfeng.data.trading_calendar import TradingCalendarUnavailable, trading_days
from panfeng.factors.fundamentals import ingest_valuation_snapshots
from panfeng.storage.duckdb_store import DuckDBStore
from panfeng.storage.write_coordinator import writer_lease
from tools.fetch_hithink import _record_raw_ingestion, parse_date


def universe_from_store(store: DuckDBStore, extras: list[str]) -> list[str]:
    """All distinct A-share codes with daily bars (the live universe), plus extras."""

    codes = [
        str(row[0])
        for row in store.connection.execute(
            "SELECT DISTINCT thscode FROM daily_bars ORDER BY thscode"
        ).fetchall()
    ]
    return list(dict.fromkeys([*codes, *extras]))


def _guard_trade_date(target: date) -> str | None:
    """Reject non-trading days: a weekend section would mislabel stale data."""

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
        f"next={after.isoformat() if after else 'none'}); valuation sections "
        "are forward-ingested per trading day only"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--date",
        default=None,
        type=parse_date,
        help="as-of visibility date (a trading day; default today)",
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
    parser.add_argument("--source", default="hithink")
    args = parser.parse_args(argv)

    as_of = args.date if args.date is not None else date.today()
    guard_error = _guard_trade_date(as_of)
    errors: list[str] = []
    if guard_error is not None:
        errors.append(guard_error)

    rows_written = 0
    universe: list[str] = []
    missing_symbols = 0
    config = None
    if not errors:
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
        with (
            writer_lease(config.storage.database, owner="fetch_valuations"),
            DuckDBStore(config.storage.database) as store,
        ):
            universe = universe_from_store(store, args.extra_symbol)
            if args.limit > 0:
                universe = universe[: args.limit]
            try:
                rows_written, responses = ingest_valuation_snapshots(
                    store,
                    client,
                    thscodes=universe,
                    as_of=as_of,
                    ingest_at=datetime.now(timezone.utc),
                    source=args.source,
                )
                for response in responses:
                    _record_raw_ingestion(
                        store, response.raw_path, response.command, True
                    )
                missing_symbols = len(universe) - rows_written
            except (DataSourceError, ValueError) as exc:
                errors.append(f"valuation_snapshot: {exc}")
                rows_written = 0
                raw_path = (
                    str(exc).rsplit("raw=", 1)[-1] if "raw=" in str(exc) else None
                )
                if raw_path:
                    _record_raw_ingestion(
                        store,
                        raw_path,
                        "valuation.snapshot",
                        False,
                        str(exc),
                    )
            store.write_source_status(
                "__market__",
                "valuation_snapshot",
                observe(
                    "hithink",
                    ok=not errors,
                    provider="hithink-finance",
                    error_message="; ".join(errors) if errors else None,
                    data_date=as_of.isoformat() if not errors else None,
                ),
            )
        summary = {
            "as_of_date": as_of.isoformat(),
            "universe_symbols": len(universe),
            "rows_written": rows_written,
            "missing_symbols": missing_symbols,
            "errors": errors,
        }
    else:
        summary = {
            "as_of_date": as_of.isoformat(),
            "universe_symbols": 0,
            "rows_written": 0,
            "missing_symbols": 0,
            "errors": errors,
        }

    if config is not None:
        out = (
            config.storage.reports_directory
            / "factors"
            / "valuations"
            / f"valuations-{as_of.isoformat()}.json"
        )
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
