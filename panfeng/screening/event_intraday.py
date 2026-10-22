"""Event / auction / intraday plan artifact (batch 40, P3-1d).

Builds the T+1 execution plan for limit-up events observed on ``trade_date``:
event evidence (seal time / seal money / ladder count), execution windows,
intraday conditions expressed as minute-level predicates, and a fill plan.
Discipline (TODO:736): only decision-time-available information enters the
artifact — event rows ingested after ``generated_at`` are rejected fail-closed.
The auction dimension is data-gated (no auction snapshot source in the DB):
declared as a gap, never fabricated.  The artifact is research-only and never
carries account actions.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, timezone
import hashlib
import json
import re
from typing import Any

EVENT_PLAN_SCHEMA_VERSION = 1
EVENT_PLAN_ARTIFACT_PREFIX = "event-intraday-plan-"

#: Execution windows (T+1), Beijing session.  The auction window is declared
#: but its outcome is only knowable at 09:25 on T+1 — never predicted here.
WINDOW_AUCTION = "09:15-09:25"
WINDOW_OBSERVATION = "09:30-10:00"
WINDOW_RECLAIM = "10:00-14:55"

AUCTION_DATA_GAP = (
    "no auction snapshot source in DB: auction outcomes are data-gated and "
    "must be confirmed on T+1 09:25, never predicted by this artifact"
)

_INTRADAY_CONDITIONS: tuple[dict[str, str], ...] = (
    {
        "name": "hold_above_open_vwap",
        "predicate": "minute close >= vwap(session open .. t)",
    },
    {
        "name": "volume_not_dry",
        "predicate": "minute volume >= 0.5 * rolling mean(20)",
    },
    {
        "name": "reclaim_after_break",
        "predicate": "close re-seals limit price after any intraday break",
    },
)


class EventPlanBlockedError(RuntimeError):
    """Raised when the event plan cannot be produced honestly."""


def _as_utc_naive(value: object) -> datetime | None:
    """Parse a timestamp into naive UTC for fail-closed comparisons."""

    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str) and value.strip():
        try:
            moment = datetime.fromisoformat(value.strip())
        except ValueError:
            return None
    else:
        return None
    if moment.tzinfo is not None:
        moment = moment.astimezone(timezone.utc).replace(tzinfo=None)
    return moment


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        if result != result or result in (float("inf"), float("-inf")):
            return None
        return result
    return None


def _rehearse_predicates(frame: Any, thscode: str, trade_date: date) -> str:
    """Syntax/exectuability rehearsal of intraday predicates on T-day bars.

    This is *not* a prediction: it only proves the predicates are computable
    on real minute bars (no missing series, finite VWAP).  Returns
    ``"rehearsed"`` / ``"unavailable"`` / ``"failed:<reason>"``.
    """

    if frame is None:
        return "unavailable"
    try:
        day = frame[
            (frame["thscode"] == thscode) & (frame["timestamp"].dt.date == trade_date)
        ]
    except Exception:  # noqa: BLE001 - malformed frame stays honest, not fatal
        return "unavailable"
    if day.empty:
        return "unavailable"
    volume = day["volume"].astype(float)
    turnover = day["turnover"].astype(float)
    if float(volume.sum()) <= 0:
        return "failed:volume_all_zero"
    open_vwap = turnover.cumsum() / volume.cumsum()
    # inf（零成交量分钟）与 NaN 都不算有限 VWAP：预备演出必须诚实失败。
    finite_vwap = open_vwap.replace([float("inf"), float("-inf")], float("nan"))
    if not finite_vwap.iloc[-1] > 0 or finite_vwap.isna().any():
        return "failed:vwap_not_finite"
    rolling = volume.rolling(20, min_periods=1).mean()
    if rolling.isna().any():
        return "failed:volume_rolling_nan"
    return "rehearsed"


def build_event_intraday_plan(
    *,
    trade_date: date,
    events: Sequence[Mapping[str, Any]],
    generated_at: datetime,
    run_id: str,
    close_by_symbol: Mapping[str, float] | None = None,
    minute_bars: Any = None,
) -> dict[str, Any]:
    """Build the frozen T+1 event plan payload (observation-only).

    ``events`` are ``limit_up_pool`` rows for ``trade_date``.  Rows ingested
    after ``generated_at`` are rejected (decision-time discipline); rows
    missing the evidence fields are rejected too.  ``minute_bars`` (optional
    DataFrame) drives per-event predicate rehearsal; events without minute
    data get ``minute_validation: "unavailable"`` — never guessed.
    """

    close_map = dict(close_by_symbol or {})
    generated = generated_at
    rows: list[dict[str, Any]] = []
    rejected: dict[str, int] = {}

    def reject(reason: str) -> None:
        rejected[reason] = rejected.get(reason, 0) + 1

    for event in events:
        thscode = str(event.get("thscode") or "").strip()
        limit_price = _finite(event.get("last_price"))
        if not thscode or limit_price is None or limit_price <= 0:
            reject("missing_evidence")
            continue
        ingested = _as_utc_naive(event.get("ingested_at"))
        if ingested is None:
            reject("ingested_at_unparseable")
            continue
        gate = _as_utc_naive(generated)
        if gate is not None and ingested > gate:
            # 决策时点纪律：事件行比生成时刻还新 = 未来信息，fail-closed。
            reject("future_event_row")
            continue

        rehearsal = _rehearse_predicates(minute_bars, thscode, trade_date)
        reference_price = _finite(close_map.get(thscode))
        fill_plan: dict[str, Any] = {
            "fill_basis": "next_open",
            "price_ceiling": limit_price,
            "price_ceiling_note": "limit-up price; chasing above it is forbidden",
            "untradable_policy": "refuse_untradable",
        }
        if reference_price is not None and reference_price > 0:
            fill_plan["reference_price"] = reference_price
        else:
            fill_plan["reference_price"] = None
            fill_plan["status"] = "reference_missing"

        rows.append(
            {
                "thscode": thscode,
                "name": str(event.get("name") or ""),
                "event_evidence": {
                    "limit_up_time": str(event.get("limit_up_time") or ""),
                    "seal_money": _finite(event.get("seal_money")),
                    "continue_day_cnt": _finite(event.get("continue_day_cnt")),
                    "limit_up_price": limit_price,
                },
                "execution_window": {
                    "auction": {
                        "window": WINDOW_AUCTION,
                        "note": "outcome confirmed on T+1 09:25; not predicted",
                    },
                    "observation": {"window": WINDOW_OBSERVATION},
                    "reclaim": {"window": WINDOW_RECLAIM},
                },
                "intraday_conditions": [
                    dict(condition) for condition in _INTRADAY_CONDITIONS
                ],
                "fill_plan": fill_plan,
                "minute_validation": rehearsal,
            }
        )

    rows.sort(key=lambda row: row["thscode"])
    digest_payload = json.dumps(
        sorted(f"{event.get('thscode')}" for event in events if event.get("thscode")),
        separators=(",", ":"),
    ).encode("utf-8")

    return {
        "schema_version": EVENT_PLAN_SCHEMA_VERSION,
        "run_id": run_id,
        "as_of_date": trade_date.isoformat(),
        "generated_at": generated.isoformat(),
        "events_digest": "sha256:" + hashlib.sha256(digest_payload).hexdigest(),
        "auction_data_gap": AUCTION_DATA_GAP,
        "rows": rows,
        "rejected_counts": dict(sorted(rejected.items())),
        "status": "complete",
        "research_only": True,
        "offline": True,
    }


def event_plan_artifact_name(as_of: date) -> str:
    return f"{EVENT_PLAN_ARTIFACT_PREFIX}{as_of.isoformat().replace('-', '')}.json"


def render_event_plan_artifact(payload: Mapping[str, Any]) -> bytes:
    text = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
        allow_nan=False,
    )
    return f"{text}\n".encode("utf-8")


_PLAN_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_PLAN_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "run_id",
        "as_of_date",
        "generated_at",
        "events_digest",
        "auction_data_gap",
        "rows",
        "rejected_counts",
        "status",
        "research_only",
        "offline",
    }
)


def load_event_plan_artifact(path: str) -> dict[str, Any]:
    """Fail-closed load of one frozen event-plan artifact."""

    from pathlib import Path

    from panfeng.screening.guards import (
        ObservationOnlyViolation,
        validate_observation_only,
    )

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) < _PLAN_REQUIRED_FIELDS:
        raise EventPlanBlockedError("event plan artifact is missing required fields")
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise EventPlanBlockedError("event plan artifact must be research-only offline")
    if not _PLAN_DATE_RE.fullmatch(str(payload.get("as_of_date", ""))):
        raise EventPlanBlockedError("event plan as_of_date is invalid")
    try:
        validate_observation_only(payload)
    except ObservationOnlyViolation as exc:
        raise EventPlanBlockedError(str(exc)) from exc
    return payload
