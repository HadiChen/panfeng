"""Relative sector-strength producer (P2-2): an auditable excess-return indicator.

The raw math (stock vs benchmark cumulative return over a window) lives in
``features.relative_strength``; this wrapper turns it into an ``IndicatorResult``
so the value carries its algorithm identity, window, benchmark basis and
provenance like every other P2-1 producer.  When the benchmark series is
missing, the result is ``unknown`` — a stock with no sector benchmark cannot be
graded against one, and the core price-structure setting must not be blocked.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from .features import relative_strength as _relative_strength_series
from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

RELATIVE_STRENGTH_ALGORITHM = "sector_excess_return"
RELATIVE_STRENGTH_ALGORITHM_VERSION = "1.0.0"

DEFAULT_RELATIVE_STRENGTH_WINDOW = 20


def relative_strength_indicator(
    close: pd.Series,
    benchmark_close: pd.Series,
    *,
    window: int = DEFAULT_RELATIVE_STRENGTH_WINDOW,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    if not isinstance(window, int) or window <= 0:
        raise ValueError("relative-strength window must be a positive integer")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")
    if len(close) != len(benchmark_close):
        raise ValueError("close and benchmark_close must share the same length")

    parameters: dict[str, Any] = {"window": window}
    close_raw = [
        float(value) for value in pd.to_numeric(close, errors="coerce").tolist()
    ]
    bench_raw = [
        float(value)
        for value in pd.to_numeric(benchmark_close, errors="coerce").tolist()
    ]
    digest = slice_digest(close_raw)
    required_points = window + 1

    def _unknown(error: str, confidence: float) -> IndicatorResult:
        return unknown_result(
            name="relative_strength",
            algorithm=RELATIVE_STRENGTH_ALGORITHM,
            algorithm_version=RELATIVE_STRENGTH_ALGORITHM_VERSION,
            parameters=parameters,
            window=window,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence,
            error=error,
        )

    if not close_raw:
        return _unknown("relative_strength input is empty", 0.0)

    # Benchmark fully missing (NaN throughout) => no basis to grade against.
    bench_usable = [value for value in bench_raw if value == value]
    if not bench_usable:
        return _unknown("relative_strength benchmark is missing", 0.0)

    if len(close_raw) < required_points:
        return _unknown(
            f"relative_strength warm-up short: {len(close_raw)} of {required_points} points",
            confidence_from_depth(len(close_raw), required_points),
        )

    series = _relative_strength_series(
        pd.Series(close_raw), pd.Series(bench_raw), window=window
    )
    last_value = series.iloc[-1]
    if last_value != last_value:
        return _unknown(
            "relative_strength final value is not computable (warm-up)",
            confidence_from_depth(len(close_raw), required_points),
        )

    return IndicatorResult(
        name="relative_strength",
        status=IndicatorStatus.OK,
        algorithm=RELATIVE_STRENGTH_ALGORITHM,
        algorithm_version=RELATIVE_STRENGTH_ALGORITHM_VERSION,
        parameters=parameters,
        window=window,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(close_raw), required_points),
        values={
            "relative_strength": float(last_value),
            "window": window,
        },
    )
