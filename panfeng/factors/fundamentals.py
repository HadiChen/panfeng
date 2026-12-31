"""Factor family P2-1 Task 2: valuation & fundamentals as-of snapshots.

Data source: hithink ``valuation snapshot`` (batch up to 100 codes) and
``financials indicators`` (per symbol per report period).  The akshare dual
source is documented as unavailable on this machine (proxy blocks eastmoney),
so snapshots carry ``source='hithink'`` and the factor layer must treat the
missing second source via its evidence semantics — never by fabricating.

As-of visibility (fail-closed against look-ahead):

* ``as_of_date`` is the first-fetch date supplied by the caller (typically
  "today").  Historical backfill is prohibited: we cannot reconstruct
  historical disclosure calendars, so pretending a 2024 report was visible on
  its period end would fabricate point-in-time evidence.
* ``build_factor_inputs(..., as_of=D)`` therefore returns fundamentals rows
  only when ``as_of_date <= D`` — enforced by the store query and re-checked
  here.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timezone
from typing import Any, Protocol

import pandas as pd

VALUATION_COLUMNS = (
    "thscode",
    "as_of_date",
    "pe_ttm",
    "pe_mrq",
    "pb_mrq",
    "ps_ttm",
    "pcf_ttm",
    "source",
    "ingested_at",
)

FUNDAMENTALS_COLUMNS = (
    "thscode",
    "report_period",
    "as_of_date",
    "roe_weighted",
    "net_profit_yoy",
    "revenue_yoy",
    "source",
    "ingested_at",
)

#: financials.indicators index ids -> our column names.
_INDICATOR_IDS = {
    "index_weighted_avg_roe": "roe_weighted",
    "calculate_parent_holder_net_profit_yoy_growth_ratio": "net_profit_yoy",
    "calculate_operating_income_yoy_growth_ratio": "revenue_yoy",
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


def parse_valuation_items(
    payload: Mapping[str, Any],
) -> dict[str, dict[str, float | None]]:
    """Parse one valuation.snapshot payload into {thscode: fields}."""

    data = payload.get("data") if isinstance(payload, Mapping) else None
    if not isinstance(data, Mapping):
        raise ValueError("valuation payload must contain data object")
    items = data.get("item") or []
    parsed: dict[str, dict[str, float | None]] = {}
    for item in items:
        if not isinstance(item, Mapping):
            continue
        thscode = str(item.get("thscode", "")).strip()
        if not thscode:
            continue
        parsed[thscode] = {
            "pe_ttm": _finite(item.get("pe_ttm")),
            "pe_mrq": _finite(item.get("pe_mrq")),
            "pb_mrq": _finite(item.get("pb_mrq")),
            "ps_ttm": _finite(item.get("ps_ttm")),
            "pcf_ttm": _finite(item.get("pcf_ttm")),
        }
    return parsed


def valuation_frame(
    parsed: Mapping[str, Mapping[str, float | None]],
    *,
    as_of: date,
    source: str = "hithink",
    ingested_at: datetime | None = None,
) -> pd.DataFrame:
    stamp = ingested_at or datetime.now(timezone.utc)
    rows = [
        {
            "thscode": thscode,
            "as_of_date": as_of,
            **{
                key: fields.get(key)
                for key in ("pe_ttm", "pe_mrq", "pb_mrq", "ps_ttm", "pcf_ttm")
            },
            "source": source,
            "ingested_at": stamp,
        }
        for thscode, fields in sorted(parsed.items())
    ]
    return pd.DataFrame(rows, columns=list(VALUATION_COLUMNS))


class ValuationClient(Protocol):
    def run(self, command: Sequence[str], request_key: str) -> Any: ...


#: Upstream cap measured on 2026-12-26: "thscodes accepts at most 100 raw tokens".
MAX_CODES_PER_CALL = 100


def ingest_valuation_snapshots(
    store: Any,
    client: ValuationClient,
    *,
    thscodes: Sequence[str],
    as_of: date,
    chunk_size: int = MAX_CODES_PER_CALL,
    ingest_at: datetime | None = None,
    source: str = "hithink",
) -> tuple[int, list[Any]]:
    """Fetch the whole universe in batches and write ONE atomic as-of section.

    Valuation history cannot be backfilled upstream (``valuation snapshot``
    serves the current cross-section only), so this is forward ingestion:
    one row set per trading day.  Fail-closed: every batch must parse before
    anything is written — a partial cross-section would silently bias factor
    research — and the first failure aborts leaving the table untouched.
    Re-running the same ``as_of`` replaces rows via the write-through key
    ``(thscode, as_of_date, source)``; no other day is ever touched.
    """

    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if not thscodes:
        raise ValueError("thscodes must not be empty")
    stamp = ingest_at or datetime.now(timezone.utc)
    ordered = list(dict.fromkeys(thscodes))
    parsed: dict[str, dict[str, float | None]] = {}
    responses: list[Any] = []
    for start in range(0, len(ordered), chunk_size):
        chunk = ordered[start : start + chunk_size]
        request_key = f"valuation-snapshot:{as_of.isoformat()}:{start // chunk_size}"
        response = client.run(
            ["valuation", "snapshot", "--thscodes", ",".join(chunk)],
            request_key,
        )
        batch = parse_valuation_items(response.payload)
        if not batch:
            raise ValueError(
                f"valuation snapshot batch {start // chunk_size} returned no "
                "usable rows (items lost their thscode or upstream failed "
                "silently); refusing to write a partial cross-section"
            )
        parsed.update(batch)
        responses.append(response)
    frame = valuation_frame(parsed, as_of=as_of, source=source, ingested_at=stamp)
    store.write_dataframe(
        "valuation_snapshots", frame, ["thscode", "as_of_date", "source"]
    )
    return len(frame), responses


def parse_financial_indicator_payload(
    payload: Mapping[str, Any],
) -> dict[str, float | None]:
    """Parse financials.indicators abilities into our three factor fields."""

    data = payload.get("data") if isinstance(payload, Mapping) else None
    if not isinstance(data, Mapping):
        raise ValueError("financials payload must contain data object")
    abilities = data.get("abilities") or []
    values: dict[str, float | None] = {
        "roe_weighted": None,
        "net_profit_yoy": None,
        "revenue_yoy": None,
    }
    for ability in abilities:
        if not isinstance(ability, Mapping):
            continue
        for indicator in ability.get("indicators") or []:
            if not isinstance(indicator, Mapping):
                continue
            column = _INDICATOR_IDS.get(str(indicator.get("index_id", "")))
            if column is not None:
                values[column] = _finite(indicator.get("value"))
    return values


def fundamentals_frame(
    rows: Sequence[Mapping[str, Any]],
    *,
    as_of: date,
    source: str = "hithink",
    ingested_at: datetime | None = None,
) -> pd.DataFrame:
    """rows: mappings with thscode, report_period and parsed indicator fields."""

    stamp = ingested_at or datetime.now(timezone.utc)
    out = []
    for row in rows:
        thscode = str(row.get("thscode", "")).strip()
        period = str(row.get("report_period", "")).strip()
        if not thscode or not period:
            continue
        out.append(
            {
                "thscode": thscode,
                "report_period": period,
                "as_of_date": as_of,
                "roe_weighted": _finite(row.get("roe_weighted")),
                "net_profit_yoy": _finite(row.get("net_profit_yoy")),
                "revenue_yoy": _finite(row.get("revenue_yoy")),
                "source": source,
                "ingested_at": stamp,
            }
        )
    return pd.DataFrame(out, columns=list(FUNDAMENTALS_COLUMNS))


@dataclass(frozen=True)
class FactorFundamentalInputs:
    """Point-in-time fundamentals for factor computation on one trade date."""

    valuations: Mapping[str, Mapping[str, Any]]
    fundamentals: Mapping[str, Mapping[str, Any]]


def build_factor_inputs(
    store: Any,
    *,
    as_of: date,
    source: str = "hithink",
    fundamentals_source: str | None = None,
) -> FactorFundamentalInputs:
    """Latest visible snapshots per symbol; never returns future-dated rows.

    ``fundamentals_source`` lets the caller opt in to a different snapshot
    source (e.g. ``PIT_SOURCE`` = statutorily back-dated restated values)
    without touching valuation semantics; ``None`` follows ``source``.
    Consumers must opt in explicitly — mixed sources are never blended.
    """

    fundamentals_effective = (
        source if fundamentals_source is None else fundamentals_source
    )
    valuations = store.read_latest_valuations(as_of, source=source)
    fundamentals = store.read_latest_fundamentals(as_of, source=fundamentals_effective)
    # Defense in depth: re-check the as-of invariant in this layer too.
    for row in valuations.values():
        visible = row.get("as_of_date")
        if visible is not None and visible > as_of:
            raise ValueError("valuation row violates as-of visibility")
    for row in fundamentals.values():
        visible = row.get("as_of_date")
        if visible is not None and visible > as_of:
            raise ValueError("fundamentals row violates as-of visibility")
    return FactorFundamentalInputs(valuations=valuations, fundamentals=fundamentals)
