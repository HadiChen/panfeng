"""Divergence producers: price vs an indicator, as three independent evidence types.

P2-2 requires divergence to be computed from MACD, RSI *and* relative sector
strength, with each result saved on its own so one missing type can never be
mistaken for another.  MACD divergence already lives in ``momentum.py``; this
module carries the RSI and relative-strength variants through a single shared
pivot engine so the three share identical bearish/bullish semantics.

A bearish (top) reading means price printed a higher high while the indicator
failed to confirm; a bullish (bottom) reading is the mirror image.  Without two
comparable swing pivots on both series the answer is ``unknown`` — ``none``
would falsely claim "we compared and found nothing".
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from .momentum import _pivot_points
from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

RSI_DIVERGENCE_ALGORITHM = "rsi_pivot_divergence"
RSI_DIVERGENCE_ALGORITHM_VERSION = "1.0.0"

RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM = "relative_strength_pivot_divergence"
RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION = "1.0.0"

DEFAULT_DIVERGENCE_LOOKBACK = 60
DEFAULT_PIVOT_RADIUS = 2


def _validate_common(
    price: pd.Series,
    indicator: pd.Series,
    *,
    lookback: int,
    pivot_radius: int,
    data_date: str,
    adjustment_mode: str,
) -> tuple[list[float], list[float], str, str] | None:
    if not isinstance(lookback, int) or lookback <= 0:
        raise ValueError("lookback must be a positive integer")
    if not isinstance(pivot_radius, int) or pivot_radius <= 0:
        raise ValueError("pivot_radius must be a positive integer")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")
    if len(price) != len(indicator):
        raise ValueError("price and indicator must share the same length")

    price = pd.to_numeric(price, errors="coerce")
    indicator = pd.to_numeric(indicator, errors="coerce")
    # An indicator such as RSI is NaN until its warm-up clears.  Divergence is
    # only meaningful where *both* series are valid, so align on the common
    # finite mask rather than rejecting the whole input as "missing" — otherwise
    # every RSI/relative-strength divergence would collapse to unknown.
    mask = price.notna() & indicator.notna()
    price = price[mask]
    indicator = indicator[mask]

    price_raw = [float(value) for value in price.tolist()]
    indicator_raw = [float(value) for value in indicator.tolist()]
    digest = slice_digest(price_raw)
    return price_raw, indicator_raw, digest, adjustment_mode.strip()


def price_indicator_divergence(
    price: pd.Series,
    indicator: pd.Series,
    *,
    lookback: int = DEFAULT_DIVERGENCE_LOOKBACK,
    pivot_radius: int = DEFAULT_PIVOT_RADIUS,
    data_date: str,
    adjustment_mode: str,
    name: str,
    algorithm: str,
    algorithm_version: str,
    required_points: int,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    """Generic price-vs-indicator pivot divergence.

    ``required_points`` is the indicator's own warm-up; a slice shorter than it
    is ``unknown``.  The divergence itself needs two swing pivots on *both*
    series, so the lookback window starts after the warm-up tail.
    """

    common = _validate_common(
        price,
        indicator,
        lookback=lookback,
        pivot_radius=pivot_radius,
        data_date=data_date,
        adjustment_mode=adjustment_mode,
    )
    if common is None:
        raise AssertionError("divergence common result is None")
    price_raw, indicator_raw, digest, adjust = common
    parameters: dict[str, Any] = {
        "lookback": lookback,
        "pivot_radius": pivot_radius,
    }

    def _unknown(error: str, confidence: float) -> IndicatorResult:
        return unknown_result(
            name=name,
            algorithm=algorithm,
            algorithm_version=algorithm_version,
            parameters=parameters,
            window=lookback,
            input_digest=digest,
            adjustment_mode=adjust,
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if not price_raw:
        return _unknown("divergence input is empty", 0.0)
    if any(value != value for value in price_raw) or any(
        value != value for value in indicator_raw
    ):
        return _unknown("divergence input contains missing values", 0.0)
    if len(price_raw) < required_points:
        return _unknown(
            f"divergence warm-up short: {len(price_raw)} of {required_points} points",
            confidence_from_depth(len(price_raw), required_points),
        )

    start = max(required_points - 1, len(price_raw) - lookback)
    price_low = _pivot_points(price_raw, radius=pivot_radius, start=start, kind="low")
    price_high = _pivot_points(price_raw, radius=pivot_radius, start=start, kind="high")
    ind_low = _pivot_points(indicator_raw, radius=pivot_radius, start=start, kind="low")
    ind_high = _pivot_points(
        indicator_raw, radius=pivot_radius, start=start, kind="high"
    )

    if len(price_low) < 2 and len(price_high) < 2:
        return _unknown(
            "divergence has no comparable swing pivots",
            confidence_from_depth(len(price_raw), required_points),
        )

    divergence = "none"
    price_pivot_new = price_pivot_previous = None
    indicator_pivot_new = indicator_pivot_previous = None

    if len(price_low) >= 2 and len(ind_low) >= 2:
        p_new_index, p_new = price_low[-1]
        p_old_index, p_old = price_low[-2]
        i_new = indicator_raw[p_new_index]
        i_old = indicator_raw[p_old_index]
        if p_new < p_old and i_new > i_old:
            divergence = "bullish"
            price_pivot_new, price_pivot_previous = p_new, p_old
            indicator_pivot_new, indicator_pivot_previous = i_new, i_old

    if divergence == "none" and len(price_high) >= 2 and len(ind_high) >= 2:
        p_new_index, p_new = price_high[-1]
        p_old_index, p_old = price_high[-2]
        i_new = indicator_raw[p_new_index]
        i_old = indicator_raw[p_old_index]
        if p_new > p_old and i_new < i_old:
            divergence = "bearish"
            price_pivot_new, price_pivot_previous = p_new, p_old
            indicator_pivot_new, indicator_pivot_previous = i_new, i_old

    return IndicatorResult(
        name=name,
        status=IndicatorStatus.OK,
        algorithm=algorithm,
        algorithm_version=algorithm_version,
        parameters=parameters,
        window=lookback,
        input_digest=digest,
        adjustment_mode=adjust,
        data_date=data_date.strip(),
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(price_raw), required_points),
        values={
            "divergence": divergence,
            "price_pivot_new": price_pivot_new,
            "price_pivot_previous": price_pivot_previous,
            "indicator_pivot_new": indicator_pivot_new,
            "indicator_pivot_previous": indicator_pivot_previous,
            "pivot_low_count": len(price_low),
            "pivot_high_count": len(price_high),
        },
    )


def rsi_divergence(
    close: pd.Series,
    rsi_series: pd.Series,
    *,
    lookback: int = DEFAULT_DIVERGENCE_LOOKBACK,
    pivot_radius: int = DEFAULT_PIVOT_RADIUS,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    return price_indicator_divergence(
        close,
        rsi_series,
        lookback=lookback,
        pivot_radius=pivot_radius,
        data_date=data_date,
        adjustment_mode=adjustment_mode,
        name="rsi_divergence",
        algorithm=RSI_DIVERGENCE_ALGORITHM,
        algorithm_version=RSI_DIVERGENCE_ALGORITHM_VERSION,
        required_points=15,
        calculated_at=calculated_at,
    )


def relative_strength_divergence(
    close: pd.Series,
    relative_strength_series: pd.Series,
    *,
    lookback: int = DEFAULT_DIVERGENCE_LOOKBACK,
    pivot_radius: int = DEFAULT_PIVOT_RADIUS,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    return price_indicator_divergence(
        close,
        relative_strength_series,
        lookback=lookback,
        pivot_radius=pivot_radius,
        data_date=data_date,
        adjustment_mode=adjustment_mode,
        name="relative_strength_divergence",
        algorithm=RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM,
        algorithm_version=RELATIVE_STRENGTH_DIVERGENCE_ALGORITHM_VERSION,
        required_points=21,
        calculated_at=calculated_at,
    )
