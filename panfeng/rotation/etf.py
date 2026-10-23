"""Rotation family Task 2: ETF metadata, curated industry-ETF map, ETF bars.

Data reality (probed 2026-10-23, see the family plan §5b):

* ``fund profile`` exposes name / manager / scale / nav / establishment date —
  but **no tracking index**, so ``etf_meta.fund_type`` cannot be derived from
  the API.  Callers inject a resolver; without one the row is *rejected and
  recorded*, never guessed.
* ``fund industry-allocation`` reports 申万-style industry **names**
  (e.g. 非银金融), not THS 881xxx codes.  Auto-matching names across two
  taxonomies would be fabrication, so ``industry_etf_map`` is populated
  **only** from a human-curated mapping file whose rows carry confidence and
  an explicit ``manually_verified`` flag.
* ``fund history`` provides forward-adjusted ETF daily bars for the existing
  ``fund_daily_bars`` table.

All parsers are strict (non-object pages / missing keys block the run) and the
ingest is idempotent via the store's delete-then-insert semantics.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any

import pandas as pd

from panfeng.data.normalize import TZ as TZ_SHANGHAI
from panfeng.data.normalize import normalize_history

ETF_META_COLUMNS = (
    "thscode",
    "name",
    "fund_type",
    "tracking_index",
    "fund_company",
    "list_date",
    "is_t0",
    "source",
    "ingested_at",
)

INDUSTRY_ETF_MAP_COLUMNS = (
    "industry_thscode",
    "etf_thscode",
    "confidence",
    "manually_verified",
    "note",
    "source",
    "ingested_at",
)

#: A-share spot industry/theme/broad-based ETFs settle T+1; only cross-border,
#: bond and commodity products may be T+0 and those are out of scope this
#: phase (Task 0 calibre 3), so every ingested row is T+1 by construction.
_DEFAULT_IS_T0 = False


class EtfIngestBlockedError(RuntimeError):
    """The upstream payload is incomplete or malformed; do not guess."""


@dataclass(frozen=True)
class EtfProfile:
    thscode: str
    name: str
    fund_company: str | None
    list_date: date | None
    fund_scale: float | None
    unit_nav: float | None


@dataclass(frozen=True)
class EtfIngestReport:
    total: int
    persisted: int
    rejected: tuple[tuple[str, str], ...]  # (thscode, reason)
    rows_written: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "persisted": self.persisted,
            "rejected": [list(item) for item in self.rejected],
            "rows_written": self.rows_written,
        }


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if result != result or result in (float("inf"), float("-inf")):
        return None
    return result


def _ms_to_date(value: object) -> date | None:
    number = _finite(value)
    if number is None or number <= 0:
        return None
    # hithink date_ms values represent Asia/Shanghai trading-day midnight
    # (same convention as panfeng.data.normalize) — UTC here would shift
    # every list_date one day early.
    return datetime.fromtimestamp(number / 1000.0, tz=TZ_SHANGHAI).date()


def parse_fund_profiles(payload: Mapping[str, Any]) -> tuple[EtfProfile, ...]:
    """Parse one ``fund profile`` envelope into ETF profile rows."""

    data = payload.get("data") if isinstance(payload, Mapping) else None
    if not isinstance(data, Mapping):
        raise EtfIngestBlockedError("fund profile payload must contain data object")
    items = data.get("item")
    if not isinstance(items, list):
        raise EtfIngestBlockedError("fund profile data.item must be a list")
    if not items:
        # An empty page from an upstream fault must not silently persist 0
        # rows — same blocked semantics as parse_industry_catalog.
        raise EtfIngestBlockedError("fund profile data.item is empty")
    profiles: list[EtfProfile] = []
    for item in items:
        if not isinstance(item, Mapping):
            raise EtfIngestBlockedError("fund profile row must be an object")
        thscode = str(item.get("thscode", "")).strip()
        name = str(item.get("fund_name", "")).strip()
        if not thscode or not name:
            raise EtfIngestBlockedError(
                f"fund profile row missing thscode/fund_name: {item!r}"
            )
        profiles.append(
            EtfProfile(
                thscode=thscode,
                name=name,
                fund_company=(
                    str(item["mgmt_name"]).strip() or None
                    if item.get("mgmt_name")
                    else None
                ),
                list_date=_ms_to_date(item.get("estab_date")),
                fund_scale=_finite(item.get("fund_scale")),
                unit_nav=_finite(item.get("unit_nav")),
            )
        )
    return tuple(profiles)


def etf_meta_frame(
    profiles: Sequence[EtfProfile],
    *,
    fund_types: Mapping[str, str],
    source: str = "hithink",
    ingested_at: datetime | None = None,
) -> tuple[pd.DataFrame, tuple[tuple[str, str], ...]]:
    """Build the ``etf_meta`` frame; rows without a resolved type are rejected.

    ``fund_types`` maps thscode -> 'industry' | 'theme' | 'broad_based' and is
    supplied by the caller (curated or explicitly resolved).  A missing entry
    is a rejection reason, never a default value.
    """

    stamp = ingested_at or datetime.now(timezone.utc)
    rows: list[dict[str, Any]] = []
    rejected: list[tuple[str, str]] = []
    for profile in profiles:
        fund_type = fund_types.get(profile.thscode)
        if fund_type not in {"industry", "theme", "broad_based"}:
            rejected.append((profile.thscode, "fund_type_unresolved"))
            continue
        rows.append(
            {
                "thscode": profile.thscode,
                "name": profile.name,
                "fund_type": fund_type,
                "tracking_index": None,
                "fund_company": profile.fund_company,
                "list_date": profile.list_date,
                "is_t0": _DEFAULT_IS_T0,
                "source": source,
                "ingested_at": stamp,
            }
        )
    return pd.DataFrame(rows, columns=list(ETF_META_COLUMNS)), tuple(rejected)


def persist_etf_meta(
    store: Any,
    frame: pd.DataFrame,
    *,
    source: str = "hithink",
) -> int:
    if frame.empty:
        return 0
    return store.write_dataframe("etf_meta", frame, ["thscode", "source"])


def parse_curated_industry_etf_map(
    payload: Mapping[str, Any],
) -> tuple[tuple[dict[str, Any], ...], tuple[str, ...]]:
    """Parse a human-curated industry->ETF mapping file.

    Expected shape: ``{"mappings": [{"industry_thscode": ..., "etf_thscode":
    ..., "confidence": "high|medium|low", "manually_verified": true, "note":
    ...}, ...]}``.  Rows missing required keys are returned as rejections.
    """

    if not isinstance(payload, Mapping):
        raise EtfIngestBlockedError("curated map must be an object")
    items = payload.get("mappings")
    if not isinstance(items, list):
        raise EtfIngestBlockedError("curated map must contain a mappings list")
    rows: list[dict[str, Any]] = []
    rejected: list[str] = []
    for index, item in enumerate(items):
        if not isinstance(item, Mapping):
            rejected.append(f"row:{index}:not_an_object")
            continue
        industry = str(item.get("industry_thscode", "")).strip()
        etf = str(item.get("etf_thscode", "")).strip()
        confidence = str(item.get("confidence", "")).strip()
        if not industry or not etf:
            rejected.append(f"row:{index}:missing_codes")
            continue
        if confidence not in {"high", "medium", "low"}:
            rejected.append(f"row:{index}:bad_confidence:{confidence}")
            continue
        rows.append(
            {
                "industry_thscode": industry,
                "etf_thscode": etf,
                "confidence": confidence,
                "manually_verified": bool(item.get("manually_verified", False)),
                "note": (str(item["note"]).strip() if item.get("note") else None),
            }
        )
    return tuple(rows), tuple(rejected)


def industry_etf_map_frame(
    rows: Sequence[Mapping[str, Any]],
    *,
    known_industries: Mapping[str, str] | None = None,
    known_etfs: Mapping[str, str] | None = None,
    source: str = "curated",
    ingested_at: datetime | None = None,
) -> tuple[pd.DataFrame, tuple[str, ...]]:
    """Build the ``industry_etf_map`` frame; unknown codes are rejected.

    ``known_industries`` / ``known_etfs`` (when given) gate every row against
    the persisted metadata tables — a mapping to a code we never ingested is
    a rejection, not a silent insert.
    """

    stamp = ingested_at or datetime.now(timezone.utc)
    accepted: list[dict[str, Any]] = []
    rejected: list[str] = []
    for row in rows:
        industry = str(row["industry_thscode"])
        etf = str(row["etf_thscode"])
        if known_industries is not None and industry not in known_industries:
            rejected.append(f"unknown_industry:{industry}")
            continue
        if known_etfs is not None and etf not in known_etfs:
            rejected.append(f"unknown_etf:{etf}")
            continue
        accepted.append(
            {
                "industry_thscode": industry,
                "etf_thscode": etf,
                "confidence": row["confidence"],
                "manually_verified": bool(row.get("manually_verified", False)),
                "note": row.get("note"),
                "source": source,
                "ingested_at": stamp,
            }
        )
    return (
        pd.DataFrame(accepted, columns=list(INDUSTRY_ETF_MAP_COLUMNS)),
        tuple(rejected),
    )


def persist_industry_etf_map(store: Any, frame: pd.DataFrame) -> int:
    if frame.empty:
        return 0
    return store.write_dataframe(
        "industry_etf_map",
        frame,
        ["industry_thscode", "etf_thscode", "source"],
    )


def ingest_etf_daily_bars(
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
) -> EtfIngestReport:
    """Fetch ``fund history`` bars per ETF into ``fund_daily_bars``.

    Same fail-closed contract as the industry-index ingest: a failed fetch is
    recorded and skipped, never replaced with synthetic data.
    """

    started_total = len(thscodes)
    persisted = 0
    rejected: list[tuple[str, str]] = []
    rows_written = 0
    start_ms = str(date_ms(trade_start))
    end_ms = str(date_ms(trade_end))
    for index, thscode in enumerate(thscodes, start=1):
        try:
            response = client.run(
                [
                    "fund",
                    "history",
                    "--thscode",
                    thscode,
                    "--start-ms",
                    start_ms,
                    "--end-ms",
                    end_ms,
                ],
                f"fund-history:{thscode}:{trade_start.isoformat()}:{trade_end.isoformat()}",
            )
            frame = normalize_history(
                response.payload, thscode, default_adjust="forward"
            )
        except Exception as exc:  # recorded, never synthesized
            rejected.append((thscode, f"{type(exc).__name__}: {exc}"))
        else:
            if frame.empty:
                rejected.append((thscode, "empty_history"))
            else:
                rows_written += store.write_dataframe(
                    "fund_daily_bars",
                    frame,
                    ["thscode", "trade_date", "source", "adjust"],
                )
                persisted += 1
        if progress is not None and progress_every > 0 and index % progress_every == 0:
            progress(index, started_total)
    return EtfIngestReport(
        total=started_total,
        persisted=persisted,
        rejected=tuple(rejected),
        rows_written=rows_written,
    )
