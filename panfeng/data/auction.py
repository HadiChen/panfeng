"""Call-auction snapshot forward ingestion (data-debt "竞价快照源").

Pre-registered contract (``docs/v2/implementation-plan/strategy-families/
event-intraday-family-plan.md`` §Task 2, judged 2026-10-22):

- hithink ``market auction-snapshot`` is ``window=today-only``: nothing before
  the first ingest day exists upstream, so this module only ever writes the
  CURRENT session's ``data_status=final`` snapshot.  It refuses anything that
  could fabricate history or mislabel a date: the upstream ``timestamp`` is
  mandatory, the derived session must equal the requested trading day, and
  non-trading-day payloads are refused (holiday fallbacks copy stale data).
- Upstream accepts at most 100 comma-separated codes per call (measured),
  so the universe is fetched in batches; a failure in ANY batch aborts the
  whole run before a single row reaches the database (fail-closed).
- ``auction_snapshot`` carries ``ingested_at`` = first visibility.  Re-ingest
  of the SAME day replaces rows via the write-through key
  ``(thscode, trade_date, source)``; no other day is ever touched.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any, Protocol

import pandas as pd

from .hithink import HithinkResponse

TZ_SHANGHAI = timezone(timedelta(hours=8), name="Asia/Shanghai")

TABLE = "auction_snapshot"
KEY_COLUMNS = ["thscode", "trade_date", "source"]
#: Per-call cap enforced upstream ("thscodes accepts at most 100 raw tokens").
MAX_CODES_PER_CALL = 100

#: Item fields persisted verbatim; missing keys stay NULL (tolerated), the
#: audit columns (auction_phase / data_status / timestamp) come from the
#: envelope rather than the item.
ITEM_COLUMNS = (
    "name",
    "auction_price",
    "auction_pct",
    "auction_volume",
    "auction_amount",
    "auction_unmatched",
    "auction_turnover_pct",
    "auction_yesterday_ratio_pct",
    "auction_volume_ratio",
    "pre_close_price",
    "open_price",
    "last_price",
    "float_market_cap",
)


class AuctionSnapshotError(RuntimeError):
    """Auction snapshot input violates the today-only final-data contract."""


class AuctionNotFinalError(AuctionSnapshotError):
    """``data_status`` is missing or not ``final`` — auction not settled."""


class AuctionClient(Protocol):
    def run(self, command: Sequence[str], request_key: str) -> HithinkResponse: ...


def _derived_trade_date(timestamp_ms: Any) -> date:
    if timestamp_ms is None:
        raise AuctionSnapshotError(
            "auction snapshot payload has no timestamp; refusing to guess "
            "the trade date (today-only source)"
        )
    return datetime.fromtimestamp(float(timestamp_ms) / 1000, TZ_SHANGHAI).date()


def _naive_utc(value: datetime) -> datetime:
    """Storage convention: aware input, naive-UTC column value."""

    if value.tzinfo is None:
        raise ValueError("ingest_at must be timezone-aware")
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def parse_auction_payload(
    payload: Mapping[str, Any],
    *,
    expected_trade_date: date,
    trading_days: Collection[date],
    ingest_at: datetime,
    source: str = "hithink",
) -> pd.DataFrame:
    """Map one ``market auction-snapshot`` payload to ingest-ready rows.

    Raises :class:`AuctionNotFinalError` when the auction is not settled,
    :class:`AuctionSnapshotError` when the payload is misdated, falls on a
    non-trading day, or contains no usable row (an empty universe is an
    upstream failure, never a success).
    """

    data = payload.get("data") or {}
    if not isinstance(data, Mapping):
        raise AuctionSnapshotError("auction snapshot payload has no data object")
    ingest_at = _naive_utc(ingest_at)
    status = data.get("data_status")
    if status != "final":
        raise AuctionNotFinalError(
            f"auction snapshot data_status={status!r} (need 'final'; a running "
            "auction is a process sample and must not be stored as a value)"
        )
    trade_date = _derived_trade_date(data.get("timestamp"))
    if trade_date != expected_trade_date:
        raise AuctionSnapshotError(
            f"auction snapshot derived trade_date {trade_date.isoformat()} != "
            f"requested {expected_trade_date.isoformat()} (today-only source; "
            "this smells like an upstream fallback or a misdated call)"
        )
    if trade_date not in trading_days:
        raise AuctionSnapshotError(
            f"auction snapshot trade_date {trade_date.isoformat()} is not a "
            "trading day; refusing to write placeholder rows"
        )
    items = data.get("item") or []
    usable = [
        item
        for item in items
        if isinstance(item, Mapping)
        and item.get("thscode")
        and str(item["thscode"]).strip()
    ]
    dropped = len(items) - len(usable)
    if not usable:
        raise AuctionSnapshotError(
            f"auction snapshot returned no usable rows "
            f"(items={len(items)}, without thscode={dropped})"
        )
    rows = []
    timestamp = data.get("timestamp")
    for item in usable:
        row: dict[str, Any] = {
            "thscode": str(item["thscode"]).strip(),
            "trade_date": trade_date,
            "auction_phase": data.get("auction_phase"),
            "data_status": status,
            "timestamp": timestamp,
            "source": source,
            "ingested_at": ingest_at,
        }
        for column in ITEM_COLUMNS:
            row[column] = item.get(column)
        rows.append(row)
    return pd.DataFrame(rows)


def ingest_auction_snapshot(
    store: Any,
    client: AuctionClient,
    *,
    thscodes: Sequence[str],
    trade_date: date,
    trading_days: Collection[date],
    ingest_at: datetime | None = None,
    source: str = "hithink",
    chunk_size: int = MAX_CODES_PER_CALL,
) -> tuple[int, list[HithinkResponse]]:
    """Fetch the whole universe in batches and write one atomic day of rows.

    Every batch must parse cleanly before anything is written; the first
    failure aborts the run and leaves the table untouched.  Returns
    ``(rows_written, responses)`` so the caller can record raw provenance.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not thscodes:
        raise ValueError("thscodes must not be empty")
    if ingest_at is None:
        ingest_at = datetime.now(timezone.utc)

    ordered = list(dict.fromkeys(thscodes))
    frames: list[pd.DataFrame] = []
    responses: list[HithinkResponse] = []
    for start in range(0, len(ordered), chunk_size):
        chunk = ordered[start : start + chunk_size]
        request_key = f"auction-snapshot:{trade_date.isoformat()}:{start // chunk_size}"
        response = client.run(
            ["market", "auction-snapshot", "--thscodes", ",".join(chunk)],
            request_key,
        )
        frames.append(
            parse_auction_payload(
                response.payload,
                expected_trade_date=trade_date,
                trading_days=trading_days,
                ingest_at=ingest_at,
                source=source,
            )
        )
        responses.append(response)
    frame = pd.concat(frames, ignore_index=True)
    store.write_dataframe(TABLE, frame, KEY_COLUMNS)
    return len(frame), responses
