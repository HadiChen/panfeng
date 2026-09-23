"""Momentum producers: MACD as an auditable, replayable evidence producer.

The histogram follows the A-share convention ``2 * (DIF - DEA)`` — the number the
desktop clients this project reconciles against display.  Using the textbook
``DIF - DEA`` instead would be off by a factor of two against every screenshot
and export we compare with, which is exactly the kind of silent drift this
protocol exists to prevent.

Warm-up is honest: the first EMA value seeds from the first price, and a result
is only ``ok`` once ``slow + signal - 1`` points exist.  Shorter slices return
``unknown`` rather than a partially warmed number.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Mapping

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

ALGORITHM = "macd_ema"
ALGORITHM_VERSION = "1.0.0"


def _validate_period(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{field_name} must be a positive integer")
    return value


def _ema(values: list[float], period: int) -> list[float]:
    alpha = 2.0 / (period + 1.0)
    out: list[float] = []
    previous: float | None = None
    for value in values:
        previous = value if previous is None else alpha * value + (1 - alpha) * previous
        out.append(previous)
    return out


def macd(
    close: pd.Series,
    *,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    """Produce MACD with full provenance for one chronologically ordered close series."""

    fast = _validate_period(fast, "fast")
    slow = _validate_period(slow, "slow")
    signal = _validate_period(signal, "signal")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")

    parameters: dict[str, Any] = {"fast": fast, "slow": slow, "signal": signal}
    values = pd.to_numeric(close, errors="coerce")
    raw = [float(value) for value in values.tolist()]
    digest = slice_digest(raw) if raw else slice_digest([])
    required_points = slow + signal - 1

    if not raw:
        return unknown_result(
            name="macd",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=slow,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="macd input is empty",
        )

    usable = [value for value in raw if value == value]
    if len(usable) != len(raw):
        return unknown_result(
            name="macd",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=slow,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(usable), required_points),
            error="macd input contains missing closes",
        )

    if len(raw) < required_points:
        return unknown_result(
            name="macd",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=slow,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(raw), required_points),
            error=f"macd warm-up short: {len(raw)} of {required_points} points",
        )

    ema_fast = _ema(raw, fast)
    ema_slow = _ema(raw, slow)
    dif_series = [f - s for f, s in zip(ema_fast, ema_slow)]
    dea_series = _ema(dif_series, signal)
    histogram_series = [2.0 * (d - e) for d, e in zip(dif_series, dea_series)]

    dif = dif_series[-1]
    dea = dea_series[-1]
    histogram = histogram_series[-1]
    previous_dif = dif_series[-2]
    previous_dea = dea_series[-2]
    previous_histogram = histogram_series[-2]

    if previous_dif <= previous_dea and dif > dea:
        cross = "golden"
    elif previous_dif >= previous_dea and dif < dea:
        cross = "dead"
    else:
        cross = "none"

    payload: Mapping[str, Any] = {
        "dif": dif,
        "dea": dea,
        "histogram": histogram,
        "previous_dif": previous_dif,
        "previous_dea": previous_dea,
        "previous_histogram": previous_histogram,
        "above_zero_axis": dif > 0,
        "cross": cross,
        "histogram_state": (
            "expanding" if abs(histogram) > abs(previous_histogram) else "shrinking"
        ),
    }

    return IndicatorResult(
        name="macd",
        status=IndicatorStatus.OK,
        algorithm=ALGORITHM,
        algorithm_version=ALGORITHM_VERSION,
        parameters=parameters,
        window=slow,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(raw), required_points),
        values=payload,
    )
