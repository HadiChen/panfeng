"""Independent minute-level validation (batch 40, TODO:737).

Re-validates execution assumptions **at minute granularity** instead of
reusing any daily-bar validation conclusion: minute-data completeness,
cross-source consistency, next-bar-open fill slippage, intraday slippage
band, and a standalone T+1 checker.  Statistics run on training days only —
the last ``holdout_days`` trading days are held out (coverage check only).
Sample sizes are reported honestly; five days of minute data supports no
significance claims.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime, time
import json
import re
from typing import Any

import pandas as pd

from panfeng.screening.minute_alignment import (
    band_classification,
    offset_diagnosis,
    session_bucket_density,
)

INTRADAY_VALIDATION_SCHEMA_VERSION = 1
INTRADAY_VALIDATION_ARTIFACT_PREFIX = "intraday-validation-"

#: Expected minute bars per symbol per source per full A-share session:
#: 09:31–11:30 (120) + 13:01–15:00 (120).
EXPECTED_BARS_PER_DAY = 240
#: Lunch break: no bars may exist inside this window.
LUNCH_WINDOW = (time(11, 31), time(12, 59))
#: Cross-source relative price tolerance (0.1%).
SOURCE_TOLERANCE = 0.001
#: Maximum inconsistency rows kept in the artifact (counts stay complete).
MAX_INCONSISTENCY_ROWS = 20

_MORNING_END = time(11, 30)
_AFTERNOON_START = time(13, 1)


class IntradayValidationError(RuntimeError):
    """Raised when minute-level validation cannot be produced honestly."""


def _session_gap_minutes(previous: pd.Timestamp, current: pd.Timestamp) -> int:
    """Minutes between two consecutive bars, collapsing the lunch break."""

    delta = int((current - previous).total_seconds() // 60)
    if previous.time() <= _MORNING_END < current.time():
        delta -= 90  # 11:30->13:01 is a planned break, not a gap
    return delta


def _completeness(frame: pd.DataFrame) -> dict[str, Any]:
    gaps: list[dict[str, Any]] = []
    lunch_violations = 0
    per_day: dict[str, dict[str, Any]] = {}
    grouped = frame.groupby(["thscode", "source", frame["timestamp"].dt.date])
    for (thscode, source, day), group in grouped:
        stamps = group.sort_values("timestamp")["timestamp"].tolist()
        inside_lunch = sum(
            1 for stamp in stamps if LUNCH_WINDOW[0] <= stamp.time() <= LUNCH_WINDOW[1]
        )
        lunch_violations += inside_lunch
        stats = per_day.setdefault(
            source,
            {"symbols": 0, "bars_per_symbol": {}},
        )
        stats["symbols"] += 1
        stats["bars_per_symbol"][thscode] = len(stamps)
        for previous, current in zip(stamps, stamps[1:]):
            gap = _session_gap_minutes(previous, current)
            if gap > 1:
                gaps.append(
                    {
                        "thscode": thscode,
                        "source": source,
                        "date": day.isoformat(),
                        "from": previous.isoformat(),
                        "to": current.isoformat(),
                        "missing_minutes": gap - 1,
                    }
                )
    return {
        "expected_bars_per_day": EXPECTED_BARS_PER_DAY,
        "lunch_break_violations": lunch_violations,
        "gaps": sorted(
            gaps,
            key=lambda item: (item["date"], item["thscode"], item["source"]),
        )[:MAX_INCONSISTENCY_ROWS],
        "gap_total": len(gaps),
        "bars_per_day": per_day,
    }


def _cross_source(frame: pd.DataFrame) -> dict[str, Any]:
    sources = sorted(frame["source"].unique())
    if len(sources) < 2:
        return {"status": "unavailable", "reason": f"sources={sources}"}
    primary, secondary = sources[0], sources[1]
    left = frame[frame["source"] == primary]
    right = frame[frame["source"] == secondary]
    merged = left.merge(
        right,
        on=["thscode", "timestamp"],
        suffixes=("_a", "_b"),
    )
    inconsistencies: list[dict[str, Any]] = []
    for field in ("open", "high", "low", "close"):
        base = merged[f"{field}_a"].astype(float)
        other = merged[f"{field}_b"].astype(float)
        diff = (other - base).abs() / base.replace(0, pd.NA)
        bad = merged[diff > SOURCE_TOLERANCE]
        for _, row in bad.iterrows():
            inconsistencies.append(
                {
                    "thscode": row["thscode"],
                    "timestamp": row["timestamp"].isoformat(),
                    "field": field,
                    "value_a": float(row[f"{field}_a"]),
                    "value_b": float(row[f"{field}_b"]),
                }
            )
    inconsistencies.sort(
        key=lambda item: (item["timestamp"], item["thscode"], item["field"])
    )
    field_coverage: dict[str, int] = {}
    for field in ("open", "high", "low", "close"):
        base = merged[f"{field}_a"].astype(float)
        other = merged[f"{field}_b"].astype(float)
        diff = (other - base).abs() / base.replace(0, pd.NA)
        field_coverage[field] = int(diff.notna().sum())
    return {
        "status": "available",
        "sources": [primary, secondary],
        "tolerance": SOURCE_TOLERANCE,
        "compared_bars": int(len(merged)),
        # tencent 源 open/high/low 为 NULL（真实数据现实）：字段级可比 bar 数
        # 显式披露，避免"全字段都在比"的假象。
        "field_comparable_bars": field_coverage,
        "inconsistency_total": len(inconsistencies),
        "inconsistencies": inconsistencies[:MAX_INCONSISTENCY_ROWS],
        # 批次 44：对齐/错位是可测判定，不是猜测——offset 诊断 +
        # 时段密度 + 噪声带宽分层（minute_alignment 单一实现，此处透传）。
        "alignment": {
            "offset_diagnosis": offset_diagnosis(frame),
            "session_density": session_bucket_density(frame),
            "band_classification": band_classification(frame),
        },
    }


def _percentiles(values: Sequence[float]) -> dict[str, float | int]:
    if not values:
        return {"n": 0}
    ordered = sorted(values)
    n = len(ordered)

    def percentile(p: float) -> float:
        return ordered[min(n - 1, int(p * (n - 1)))]

    return {
        "n": n,
        "p50_bps": round(percentile(0.50), 2),
        "p90_bps": round(percentile(0.90), 2),
        "max_bps": round(ordered[-1], 2),
    }


def _fill_assumption(frame: pd.DataFrame) -> dict[str, Any]:
    """Next-bar-open vs signal-bar-close diffs, in bps — minute-level redo."""

    diffs: list[float] = []
    grouped = frame.sort_values("timestamp").groupby(
        ["thscode", "source", frame["timestamp"].dt.date]
    )
    for _, group in grouped:
        closes = group["close"].astype(float).tolist()
        opens = group["open"].astype(float).tolist()
        for close, next_open in zip(closes, opens[1:]):
            # tencent 源 open/high/low 为 NULL（真实数据现实）：非有限值跳过，
            # 不让 NaN 混进分位数。
            if close is not None and close > 0 and next_open is not None:
                if next_open == next_open and close == close:
                    diffs.append(abs(next_open - close) / close * 10_000.0)
    return {
        "basis": "next_bar_open vs signal_bar_close (bps of signal close)",
        "independent_of_daily_validation": True,
        **_percentiles(diffs),
    }


def _slippage_band(frame: pd.DataFrame) -> dict[str, Any]:
    ranges: list[float] = []
    grouped = frame.groupby(["thscode", "source"])
    for _, group in grouped:
        highs = group["high"].astype(float)
        lows = group["low"].astype(float)
        closes = group["close"].astype(float)
        for high, low, close in zip(highs, lows, closes):
            if close is None or close <= 0 or close != close:
                continue
            if high != high or low != low or high is None or low is None:
                continue
            ranges.append((high - low) / close * 10_000.0)
    return {
        "basis": "bar (high-low)/close, bps",
        "independent_of_daily_validation": True,
        **_percentiles(ranges),
    }


def check_t1_violations(fills: Sequence[Mapping[str, Any]]) -> list[str]:
    """Standalone T+1 checker: same-symbol same-day buy->sell is a violation.

    Independent of the daily backtest engine's T+1 logic by design.
    """

    buy_days: dict[tuple[str, str], int] = {}
    violations: list[str] = []
    for index, fill in enumerate(fills):
        symbol = str(fill.get("thscode") or "")
        side = str(fill.get("side") or "")
        day = str(fill.get("trade_date") or "")
        if side == "buy":
            key = (symbol, day)
            buy_days[key] = buy_days.get(key, 0) + 1
        elif side == "sell":
            prior_buys = sum(
                count
                for (sym, _day), count in buy_days.items()
                if sym == symbol and _day == day
            )
            if prior_buys:
                violations.append(f"fill[{index}]:sell_same_day_as_buy:{symbol}:{day}")
    return violations


def validate_intraday_assumptions(
    minute_bars: pd.DataFrame,
    *,
    as_of: date,
    run_id: str,
    generated_at: datetime,
    holdout_days: int = 1,
) -> dict[str, Any]:
    """Full minute-level validation payload (research-only artifact dict)."""

    if minute_bars is None or minute_bars.empty:
        raise IntradayValidationError("minute_bars is empty: nothing to validate")
    required = {"thscode", "timestamp", "open", "high", "low", "close", "source"}
    missing = required - set(minute_bars.columns)
    if missing:
        raise IntradayValidationError(f"minute_bars missing columns: {sorted(missing)}")

    frame = minute_bars.copy()
    frame["timestamp"] = pd.to_datetime(frame["timestamp"])
    days = sorted({stamp.date() for stamp in frame["timestamp"]})
    if len(days) <= holdout_days:
        raise IntradayValidationError(
            f"only {len(days)} distinct days: cannot hold out {holdout_days}"
        )
    train_days = set(days[: len(days) - holdout_days])
    holdout_days_set = set(days[len(days) - holdout_days :])
    train = frame[frame["timestamp"].dt.date.isin(train_days)]

    return {
        "schema_version": INTRADAY_VALIDATION_SCHEMA_VERSION,
        "run_id": run_id,
        "as_of_date": as_of.isoformat(),
        "generated_at": generated_at.isoformat(),
        "sources": sorted(frame["source"].unique()),
        "symbols": int(frame["thscode"].nunique()),
        "days_total": len(days),
        "train_days": sorted(day.isoformat() for day in train_days),
        "holdout_days": sorted(day.isoformat() for day in holdout_days_set),
        "holdout_note": (
            "statistics use training days only; holdout is coverage-checked; "
            f"{len(days)} days of minute data supports no significance claims"
        ),
        "holdout_coverage": {
            str(day): int((frame["timestamp"].dt.date == day).sum())
            for day in sorted(holdout_days_set)
        },
        "completeness": _completeness(train),
        "cross_source": _cross_source(train),
        "fill_assumption": _fill_assumption(train),
        "slippage_band": _slippage_band(train),
        "research_only": True,
        "offline": True,
    }


def intraday_validation_artifact_name(as_of: date) -> str:
    return (
        f"{INTRADAY_VALIDATION_ARTIFACT_PREFIX}"
        f"{as_of.isoformat().replace('-', '')}.json"
    )


def render_intraday_validation_artifact(payload: Mapping[str, Any]) -> bytes:
    text = json.dumps(
        payload,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
        allow_nan=False,
    )
    return f"{text}\n".encode("utf-8")


_VALIDATION_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_VALIDATION_REQUIRED_FIELDS = frozenset(
    {
        "schema_version",
        "run_id",
        "as_of_date",
        "generated_at",
        "sources",
        "symbols",
        "train_days",
        "holdout_days",
        "completeness",
        "cross_source",
        "fill_assumption",
        "slippage_band",
        "research_only",
        "offline",
    }
)


def load_intraday_validation_artifact(path: str) -> dict[str, Any]:
    """Fail-closed load of one frozen intraday-validation artifact."""

    from pathlib import Path

    from panfeng.screening.guards import (
        ObservationOnlyViolation,
        validate_observation_only,
    )

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict) or set(payload) < _VALIDATION_REQUIRED_FIELDS:
        raise IntradayValidationError(
            "intraday validation artifact is missing required fields"
        )
    if payload.get("research_only") is not True or payload.get("offline") is not True:
        raise IntradayValidationError(
            "intraday validation artifact must be research-only offline"
        )
    if not _VALIDATION_DATE_RE.fullmatch(str(payload.get("as_of_date", ""))):
        raise IntradayValidationError("intraday validation as_of_date is invalid")
    try:
        validate_observation_only(payload)
    except ObservationOnlyViolation as exc:
        raise IntradayValidationError(str(exc)) from exc
    return payload
