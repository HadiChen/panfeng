"""Factor family P2-1 Task 1: persistable full-universe snapshots.

Wraps ``panfeng.screening.universe.fetch_universe`` (memory-only L0 snapshot,
fail-closed pagination) and persists one immutable as-of snapshot per fetch
day into the ``stock_universe`` DuckDB table. Rows are never mutated in place:
re-fetching on the same day replaces that day's snapshot atomically via the
store's delete-then-insert ``write_dataframe`` semantics.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable

import pandas as pd

from panfeng.screening.universe import UniverseSnapshot

#: Runner signature: ``runner(asset_type=..., limit=..., offset=...)`` -> page
#: mapping with ``total``/``items`` (same contract as screening.universe).
Runner = Callable[..., Any]

UNIVERSE_COLUMNS = (
    "thscode",
    "as_of_date",
    "name",
    "asset_type",
    "exchange",
    "list_date",
    "is_st",
    "is_recent_listing",
    "source",
    "ingested_at",
)


def universe_snapshot_frame(
    snapshot: UniverseSnapshot,
    *,
    exchanges: dict[str, str] | None = None,
    source: str = "hithink",
    ingested_at: datetime | None = None,
) -> pd.DataFrame:
    """Convert a screening UniverseSnapshot to a stock_universe dataframe."""

    stamp = ingested_at or datetime.now(timezone.utc)
    rows = []
    for symbol in snapshot.symbols:
        rows.append(
            {
                "thscode": symbol.thscode,
                "as_of_date": snapshot.as_of,
                "name": symbol.name,
                "asset_type": symbol.asset_type,
                "exchange": (exchanges or {}).get(symbol.thscode),
                "list_date": symbol.list_date,
                "is_st": symbol.is_st,
                "is_recent_listing": symbol.is_recent_listing,
                "source": source,
                "ingested_at": stamp,
            }
        )
    return pd.DataFrame(rows, columns=list(UNIVERSE_COLUMNS))


def persist_universe_snapshot(
    store: Any,
    snapshot: UniverseSnapshot,
    *,
    exchanges: dict[str, str] | None = None,
    source: str = "hithink",
    ingested_at: datetime | None = None,
) -> int:
    """Write one as-of universe snapshot; returns rows written."""

    frame = universe_snapshot_frame(
        snapshot, exchanges=exchanges, source=source, ingested_at=ingested_at
    )
    return store.write_dataframe(
        "stock_universe", frame, ["thscode", "as_of_date", "source"]
    )


def select_bar_ingest_universe(
    snapshot: UniverseSnapshot,
    *,
    include_st: bool = False,
) -> list[str]:
    """Universe for daily-bar ingestion: all listed a-shares.

    ST symbols are excluded by default (limit rules differ and the factor
    family does not research them); delisting-risk names ("退") are already
    folded into ``is_st`` by the screening layer.
    """

    selected = []
    for symbol in snapshot.symbols:
        if symbol.asset_type != "a-share":
            continue
        if symbol.is_st and not include_st:
            continue
        selected.append(symbol.thscode)
    return sorted(selected)
