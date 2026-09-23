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

DIVERGENCE_ALGORITHM = "macd_pivot_divergence"
DIVERGENCE_ALGORITHM_VERSION = "1.0.0"

DEFAULT_DIVERGENCE_LOOKBACK = 60
DEFAULT_PIVOT_RADIUS = 2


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


def _pivot_points(
    values: list[float], *, radius: int, start: int, kind: str
) -> list[tuple[int, float]]:
    """在 ``[start, len - radius)`` 内找严格局部极值。

    判据是"窗口内不比任何一根差，且至少比一根好" —— 后半个条件是必需的：A 股里
    连续一字板会让一整段价格完全相同，若只要求"不差于"就会把整段都当成摆动点，
    于是两个相邻的同价点会被读成一次"创新低/创新高"。要求存在严格对比，才能把
    真正的转折和横盘区分开。
    """

    points: list[tuple[int, float]] = []
    for index in range(max(start, radius), len(values) - radius):
        window = values[index - radius : index + radius + 1]
        centre = values[index]
        if kind == "low":
            is_extreme = all(centre <= other for other in window)
            has_contrast = any(centre < other for other in window)
        else:
            is_extreme = all(centre >= other for other in window)
            has_contrast = any(centre > other for other in window)
        if is_extreme and has_contrast:
            points.append((index, centre))
    return points


def macd_divergence(
    close: pd.Series,
    *,
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
    lookback: int = DEFAULT_DIVERGENCE_LOOKBACK,
    pivot_radius: int = DEFAULT_PIVOT_RADIUS,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    """MACD 背离：最近两个同类摆动点上价格与 DIF 的方向是否分道扬镳。

    - **底背离（bullish）**：价格创出更低的摆动低点，但 DIF 没有跟着创新低。
    - **顶背离（bearish）**：价格创出更高的摆动高点，但 DIF 没有跟着创新高。

    没有可比的两个同类摆动点时不报 ``none``，而是 ``unknown``：``none`` 的含义是
    "比较过了，没有背离"，在没有比较对象时说这句话是假话。
    """

    fast = _validate_period(fast, "fast")
    slow = _validate_period(slow, "slow")
    signal = _validate_period(signal, "signal")
    lookback = _validate_period(lookback, "lookback")
    pivot_radius = _validate_period(pivot_radius, "pivot_radius")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")

    parameters: dict[str, Any] = {
        "fast": fast,
        "slow": slow,
        "signal": signal,
        "lookback": lookback,
        "pivot_radius": pivot_radius,
    }
    values = pd.to_numeric(close, errors="coerce")
    raw = [float(value) for value in values.tolist()]
    digest = slice_digest(raw)
    required_points = slow + signal - 1

    def _unknown(error: str, confidence: float) -> IndicatorResult:
        return unknown_result(
            name="macd_divergence",
            algorithm=DIVERGENCE_ALGORITHM,
            algorithm_version=DIVERGENCE_ALGORITHM_VERSION,
            parameters=parameters,
            window=lookback,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if not raw:
        return _unknown("macd divergence input is empty", 0.0)

    if any(value != value for value in raw):
        return _unknown("macd divergence input contains missing closes", 0.0)

    if len(raw) < required_points:
        return _unknown(
            f"macd divergence warm-up short: {len(raw)} of {required_points} points",
            confidence_from_depth(len(raw), required_points),
        )

    ema_fast = _ema(raw, fast)
    ema_slow = _ema(raw, slow)
    dif_series = [
        fast_value - slow_value for fast_value, slow_value in zip(ema_fast, ema_slow)
    ]

    start = max(required_points - 1, len(raw) - lookback)
    low_pivots = _pivot_points(raw, radius=pivot_radius, start=start, kind="low")
    high_pivots = _pivot_points(raw, radius=pivot_radius, start=start, kind="high")

    if len(low_pivots) < 2 and len(high_pivots) < 2:
        return _unknown(
            "macd divergence has no comparable swing pivots",
            confidence_from_depth(len(raw), required_points),
        )

    divergence = "none"
    price_pivot_new: float | None = None
    price_pivot_previous: float | None = None
    dif_pivot_new: float | None = None
    dif_pivot_previous: float | None = None

    if len(low_pivots) >= 2:
        newer_index, newer_price = low_pivots[-1]
        older_index, older_price = low_pivots[-2]
        if (
            newer_price < older_price
            and dif_series[newer_index] > dif_series[older_index]
        ):
            divergence = "bullish"
            price_pivot_new, price_pivot_previous = newer_price, older_price
            dif_pivot_new = dif_series[newer_index]
            dif_pivot_previous = dif_series[older_index]

    if len(high_pivots) >= 2:
        newer_index, newer_price = high_pivots[-1]
        older_index, older_price = high_pivots[-2]
        if (
            newer_price > older_price
            and dif_series[newer_index] < dif_series[older_index]
        ):
            divergence = "bearish"
            price_pivot_new, price_pivot_previous = newer_price, older_price
            dif_pivot_new = dif_series[newer_index]
            dif_pivot_previous = dif_series[older_index]

    return IndicatorResult(
        name="macd_divergence",
        status=IndicatorStatus.OK,
        algorithm=DIVERGENCE_ALGORITHM,
        algorithm_version=DIVERGENCE_ALGORITHM_VERSION,
        parameters=parameters,
        window=lookback,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(raw), required_points),
        values={
            "divergence": divergence,
            "price_pivot_new": price_pivot_new,
            "price_pivot_previous": price_pivot_previous,
            "dif_pivot_new": dif_pivot_new,
            "dif_pivot_previous": dif_pivot_previous,
            "pivot_low_count": len(low_pivots),
            "pivot_high_count": len(high_pivots),
        },
    )
