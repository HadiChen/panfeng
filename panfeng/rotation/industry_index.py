"""Rotation family Task 1: industry-index catalog persistence and daily bars.

Task 0 calibre (registered in the 2026-10-22 business evaluation P2-1): the
THS industry indices (``tag='industry'``) are the ranking anchor — 90 L1
(881xxx) plus 230 L2 (884xxx) from the hithink ``index catalog``.  Daily bars
land in the existing ``index_daily_bars`` table with ``source='hithink'`` /
``adjust='none'`` (indices are never adjusted); catalog metadata lands in
``industry_index_meta``.

Fail-closed: any non-object page or missing field raises
``IndustryCatalogBlockedError`` — we never fabricate an industry taxonomy.
An index whose history fetch fails is recorded in the report and skipped,
never replaced with synthetic data.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Mapping

import pandas as pd

from panfeng.data.normalize import normalize_history


class IndustryCatalogBlockedError(RuntimeError):
    """The upstream catalog is incomplete or malformed; do not guess."""


@dataclass(frozen=True)
class IndustryIndexMeta:
    thscode: str
    name: str
    level: str  # 'l1' | 'l2'
    tag: str = "industry"


def parse_industry_catalog(payload: Mapping[str, Any]) -> tuple[IndustryIndexMeta, ...]:
    """Parse the hithink ``index catalog --tag industry`` envelope.

    The CLI returns ``{"data": {"item": [{"thscode": "881101.TI", "name": ...},
    ...]}}``.  Level is derived from the code family: ``881xxx`` is L1,
    ``884xxx`` is L2; anything else is blocked (unknown family).
    """

    data = payload.get("data")
    if not isinstance(data, Mapping):
        raise IndustryCatalogBlockedError("index catalog payload missing data")
    items = data.get("item")
    if not isinstance(items, list):
        raise IndustryCatalogBlockedError("index catalog data.item must be a list")
    metas: list[IndustryIndexMeta] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise IndustryCatalogBlockedError("index catalog row must be an object")
        thscode = str(item.get("thscode", "")).strip()
        name = str(item.get("name", "")).strip()
        if not thscode or not name:
            raise IndustryCatalogBlockedError(
                f"index catalog row missing thscode/name: {item!r}"
            )
        family = thscode.split(".")[0][:3]
        if family == "881":
            level = "l1"
        elif family == "884":
            level = "l2"
        else:
            raise IndustryCatalogBlockedError(
                f"unknown THS industry index family: {thscode}"
            )
        metas.append(IndustryIndexMeta(thscode=thscode, name=name, level=level))
    if not metas:
        raise IndustryCatalogBlockedError("index catalog produced zero indices")
    return tuple(metas)


def catalog_meta_frame(
    metas: Sequence[IndustryIndexMeta], *, source: str = "hithink"
) -> pd.DataFrame:
    """Metadata frame matching the ``industry_index_meta`` schema."""

    now = datetime.now(timezone.utc)
    return pd.DataFrame(
        [
            {
                "thscode": m.thscode,
                "name": m.name,
                "level": m.level,
                "tag": m.tag,
                "source": source,
                "ingested_at": now,
            }
            for m in metas
        ]
    )


def persist_industry_catalog(
    store: Any,
    metas: Sequence[IndustryIndexMeta],
    *,
    source: str = "hithink",
) -> int:
    """Delete-then-insert the catalog snapshot for ``source`` (idempotent)."""

    frame = catalog_meta_frame(metas, source=source)
    store.delete_where("industry_index_meta", {"source": source})
    return store.write_dataframe("industry_index_meta", frame, ["thscode", "source"])


@dataclass(frozen=True)
class IndexBarIngestReport:
    started_at: datetime
    finished_at: datetime
    trade_start: date
    trade_end: date
    total_indices: int
    ok_indices: int
    empty_indices: tuple[str, ...]
    failed: tuple[tuple[str, str], ...]
    rows_written: int
    elapsed_seconds: float

    @property
    def coverage_ratio(self) -> float:
        if self.total_indices == 0:
            return 0.0
        return self.ok_indices / self.total_indices

    def to_dict(self) -> dict[str, Any]:
        return {
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "trade_start": self.trade_start.isoformat(),
            "trade_end": self.trade_end.isoformat(),
            "total_indices": self.total_indices,
            "ok_indices": self.ok_indices,
            "empty_indices": list(self.empty_indices),
            "failed": [list(item) for item in self.failed],
            "rows_written": self.rows_written,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
            "coverage_ratio": round(self.coverage_ratio, 6),
        }


def ingest_industry_daily_bars(
    client: Any,
    store: Any,
    thscodes: Sequence[str],
    *,
    trade_start: date,
    trade_end: date,
    date_ms: Any,
    source: str = "hithink",
    progress: Any = None,
    progress_every: int = 50,
) -> IndexBarIngestReport:
    """Fetch ``index history`` bars per industry index into ``index_daily_bars``.

    Indices are never price-adjusted: ``adjust='none'`` is pinned here so the
    ranking anchor is the raw published index level.  ``date_ms(day)`` mirrors
    the factor-family bars ingest contract (Asia/Shanghai midnight millis).
    """

    started = datetime.now(timezone.utc)
    start_ms = str(date_ms(trade_start))
    end_ms = str(date_ms(trade_end))
    ok = 0
    empty: list[str] = []
    failed: list[tuple[str, str]] = []
    rows_written = 0
    total = len(thscodes)
    for index, thscode in enumerate(thscodes, start=1):
        try:
            response = client.run(
                [
                    "index",
                    "history",
                    "--thscode",
                    thscode,
                    "--start-ms",
                    start_ms,
                    "--end-ms",
                    end_ms,
                ],
                f"index-history:{thscode}:{trade_start.isoformat()}:{trade_end.isoformat()}",
            )
            frame = normalize_history(response.payload, thscode, default_adjust="none")
        except Exception as exc:  # recorded, never synthesized
            failed.append((thscode, f"{type(exc).__name__}: {exc}"))
        else:
            if frame.empty:
                empty.append(thscode)
            elif "adjust" in frame.columns and not (frame["adjust"] == "none").all():
                # The pin is verified, not assumed: a payload that declares its
                # own adjust tag would silently create a second adjust lineage
                # for the same (thscode, trade_date) in the PK.
                failed.append((thscode, "adjust tag drifted from pinned 'none'"))
            else:
                rows_written += store.write_dataframe(
                    "index_daily_bars",
                    frame,
                    ["thscode", "trade_date", "source", "adjust"],
                )
                ok += 1
        if progress is not None and progress_every > 0 and index % progress_every == 0:
            progress(index, total)
    finished = datetime.now(timezone.utc)
    return IndexBarIngestReport(
        started_at=started,
        finished_at=finished,
        trade_start=trade_start,
        trade_end=trade_end,
        total_indices=total,
        ok_indices=ok,
        empty_indices=tuple(empty),
        failed=tuple(failed),
        rows_written=rows_written,
        elapsed_seconds=(finished - started).total_seconds(),
    )
