"""Fetch the A-share suspension calendar from akshare and normalize it to DuckDB.

A suspension is a **window**, not a flag on a day.  That distinction is what
makes the upstream data usable at all: the report cannot be selected by date
reliably (asking for one trading day brings back rows for suspensions that
start weeks later; asking for an old date brings back hundreds of unrelated
rows).  So this script only trusts the explicit fields it is handed:

* ``停牌时间`` is the first suspended day,
* ``停牌截止时间`` is the last one, absent when the symbol had not resumed,
* ``预计复牌时间`` is an expectation - recorded, never used to decide anything.

Raw responses are written first and immutably; parsing happens from the same
bytes that get recorded, so the row and its provenance cannot drift apart.

Symbols outside the Shanghai/Shenzhen exchanges are skipped and counted: this
system does not trade them, and quietly mapping a Beijing code onto a Shenzhen
one would invent a ticker that does not exist.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import json
import sys
from typing import Any

import pandas as pd

from panfeng.config import load_config
from panfeng.data.raw_cache import RawCache
from panfeng.storage.duckdb_store import DuckDBStore, _sha256_file
from panfeng.storage.write_coordinator import writer_lease
from panfeng.symbols import normalize_thscode


COMMAND = "suspension_calendar"
SOURCE = "akshare"
MARKET_SUFFIX = {"上": "SH", "深": "SZ"}


def parse_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid date: {value}") from exc


def _as_date(value: Any) -> str | None:
    """A calendar date as an ISO string, or None for missing/NaT."""
    if value is None or value is pd.NaT:
        return None
    if isinstance(value, float) and pd.isna(value):
        return None
    if isinstance(value, str):
        text = value.strip()
        return text[:10] if text else None
    if pd.isna(value):
        return None
    return pd.Timestamp(value).date().isoformat()


def resolve_thscode(code: Any, market: Any) -> str | None:
    """Map akshare's bare code plus exchange name onto a project thscode.

    Returns None for anything the project does not trade (Beijing, or an
    unrecognized exchange) rather than guessing a suffix from the digits -
    ``normalize_thscode`` would read a Beijing ``8xxxxx`` code as Shenzhen.
    """
    ticker = "" if code is None else str(code).strip()
    if not (ticker.isdigit() and len(ticker) == 6):
        return None
    suffix = MARKET_SUFFIX.get(str(market or "").strip()[:1])
    if suffix is None:
        return None
    return normalize_thscode(f"{ticker}.{suffix}").thscode


def suspension_events(
    frame: pd.DataFrame, *, observed_at: datetime
) -> tuple[list[dict[str, Any]], int]:
    """Parse rows into suspend-event payloads; also count skipped symbols."""
    events: list[dict[str, Any]] = []
    skipped = 0
    for record in frame.to_dict("records"):
        symbol = resolve_thscode(record.get("代码"), record.get("所属市场"))
        start_date = _as_date(record.get("停牌时间"))
        if symbol is None or start_date is None:
            skipped += 1
            continue
        events.append(
            {
                "symbol": symbol,
                "start_date": start_date,
                "end_date": _as_date(record.get("停牌截止时间")),
                "expected_resume_date": _as_date(record.get("预计复牌时间")),
                "duration_kind": str(record.get("停牌期限") or ""),
                "reason": str(record.get("停牌原因") or ""),
                "source": f"{SOURCE}:stock_tfp_em",
                "observed_at": observed_at,
            }
        )
    return events, skipped


def fetch_frame(query_date: date) -> pd.DataFrame:
    import akshare as ak

    return ak.stock_tfp_em(date=query_date.strftime("%Y%m%d"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=None)
    parser.add_argument(
        "--date",
        type=parse_date,
        default=None,
        help="report date to query; defaults to today",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = load_config(args.root)
    query_date = args.date or date.today()
    observed_at = datetime.now(timezone.utc)
    request_key = f"{SOURCE}:stock_tfp_em:{query_date.isoformat()}"

    raw_cache = RawCache(config.storage.raw_directory)
    with (
        writer_lease(config.storage.database, owner="fetch_suspension"),
        DuckDBStore(config.storage.database) as store,
    ):
        try:
            frame = fetch_frame(query_date)
        except Exception as exc:  # network, upstream schema change, ...
            raw_path = raw_cache.write(
                SOURCE,
                COMMAND,
                request_key,
                {"error": str(exc)},
                ok=False,
                error_message=str(exc),
            )
            store.record_raw_ingestion(str(raw_path), SOURCE, COMMAND, False, str(exc))
            print(f"suspension fetch failed: {exc}", file=sys.stderr)
            return 1

        records = frame.to_dict("records")
        raw_path = raw_cache.write(
            SOURCE,
            COMMAND,
            request_key,
            {"query_date": query_date.isoformat(), "rows": records},
            ok=True,
        )
        store.record_raw_ingestion(
            str(raw_path),
            SOURCE,
            COMMAND,
            True,
            content_hash=_sha256_file(str(raw_path)),
        )

        events, skipped = suspension_events(frame, observed_at=observed_at)
        written = store.upsert_suspension_events(events)

    # JSON, like the other refresh scripts: the heartbeat reads this to fill the
    # step summary, and anything not on its allowlist never leaves the machine.
    print(
        json.dumps(
            {
                "artifact_type": "suspension_calendar",
                "trade_date": query_date.isoformat(),
                "rows": len(records),
                "rows_written": written,
                "skipped": skipped,
                "status": "ok",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
