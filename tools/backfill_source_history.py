#!/usr/bin/env python3
"""Backfill immutable successful source history from validated fact provenance."""

from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from panfeng.data.fact_provenance import validate_daily_bar_fact_raw
from panfeng.data.source_status import SourceObservation
from panfeng.data.time_context import MARKET_TZ
from panfeng.storage.duckdb_store import DuckDBStore


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--date", required=True, type=date.fromisoformat)
    parser.add_argument("--checked-at", required=True, type=datetime.fromisoformat)
    args = parser.parse_args(argv)
    if args.checked_at.tzinfo is None or args.checked_at.utcoffset() is None:
        raise ValueError("checked-at must be timezone-aware")
    if args.checked_at.astimezone(MARKET_TZ).date() != args.date:
        raise ValueError("checked-at must fall on the requested trade date")

    with DuckDBStore(args.db) as store:
        rows = store.connection.execute(
            "SELECT DISTINCT thscode FROM fact_provenance WHERE data_date = ? ORDER BY thscode",
            [args.date],
        ).fetchall()
        symbols = tuple(str(row[0]) for row in rows)
        facts = store.read_fact_provenance_as_of(
            thscodes=symbols,
            data_date=args.date,
            checked_at=args.checked_at,
        )
        for fact in facts:
            cutoff = args.checked_at
            if any(
                value is not None and value > cutoff
                for value in (fact.requested_at, fact.checked_at, fact.as_of)
            ):
                raise ValueError("fact exceeds backfill point-in-time cutoff")
            metadata = validate_daily_bar_fact_raw(fact)
            provider = (
                "hithink-finance"
                if fact.source == "hithink"
                else str(metadata["endpoint"])
            )
            store.write_source_status_history(
                fact.thscode,
                fact.data_kind,
                SourceObservation(
                    source=fact.source,
                    status="available",
                    checked_at=fact.checked_at or args.checked_at,
                    last_success_at=fact.checked_at or args.checked_at,
                    provider=provider,
                    requested_adjust=fact.requested_adjust,
                    effective_adjust=fact.effective_adjust,
                    data_date=fact.data_date,
                    content_hash=fact.raw_content_hash,
                ),
            )
    print(
        json.dumps(
            {
                "trade_date": args.date.isoformat(),
                "checked_at": args.checked_at.isoformat(),
                "fact_count": len(facts),
                "source_history_processed": len(facts),
            },
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
