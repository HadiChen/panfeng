"""Bollinger bands as an auditable producer (P2-4).

The standard deviation uses the **population** convention (divide by ``n``),
which is what pandas does by default and what most A-share charting packages
display.  It differs from the sample convention (``n - 1``) by a widening factor
of ``sqrt(n / (n - 1))`` — about 2.6% on a 20-day window.  That is small enough
to look like noise and large enough to move a band touch, so the convention is
pinned by the cross-check in the tests rather than left implicit.

Band width and %B are reported instead of any "squeeze" verdict: whether a
narrow band *means* something depends on price structure and volume, and those
are judged downstream, not here.
"""

from __future__ import annotations

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

ALGORITHM = "bollinger_sma_population_std"
ALGORITHM_VERSION = "1.0.0"


def bollinger(
    close: pd.Series,
    *,
    window: int = 20,
    num_std: float = 2.0,
    data_date: str,
    adjustment_mode: str,
) -> IndicatorResult:
    """Bollinger bands over the most recent ``window`` closes."""

    if isinstance(window, bool) or not isinstance(window, int) or window <= 0:
        raise ValueError("window must be a positive integer")
    if (
        isinstance(num_std, bool)
        or not isinstance(num_std, (int, float))
        or num_std <= 0
    ):
        raise ValueError("num_std must be a positive number")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")

    parameters = {"window": window, "num_std": float(num_std)}
    values = pd.to_numeric(close, errors="coerce").tolist()
    digest = slice_digest([float(value) for value in values if value == value])

    if not values:
        return unknown_result(
            name="bollinger",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="bollinger input is empty",
        )

    if any(value != value for value in values):
        return unknown_result(
            name="bollinger",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="bollinger input contains missing closes",
        )

    if len(values) < window:
        return unknown_result(
            name="bollinger",
            algorithm=ALGORITHM,
            algorithm_version=ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(values), window),
            error=f"bollinger warm-up short: {len(values)} of {window} points",
        )

    window_values = [float(value) for value in values[-window:]]
    middle = sum(window_values) / window
    variance = sum((value - middle) ** 2 for value in window_values) / window
    std = variance**0.5
    upper = middle + float(num_std) * std
    lower = middle - float(num_std) * std
    span = upper - lower
    latest = window_values[-1]

    return IndicatorResult(
        name="bollinger",
        status=IndicatorStatus.OK,
        algorithm=ALGORITHM,
        algorithm_version=ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=now_utc(),
        confidence=confidence_from_depth(len(values), window),
        values={
            "middle": middle,
            "upper": upper,
            "lower": lower,
            "std": std,
            "bandwidth": span / middle if middle else 0.0,
            "percent_b": (latest - lower) / span if span else 0.5,
        },
    )
