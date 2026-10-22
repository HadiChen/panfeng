"""Composable phase-3 feature frame for one chronologically ordered series."""

from __future__ import annotations

import pandas as pd

from .ma import distance_from_moving_averages, moving_averages
from .rsi import rsi
from .volume import volume_features


def relative_strength(
    close: pd.Series, benchmark_close: pd.Series, window: int = 20
) -> pd.Series:
    """Return sector excess return versus a benchmark in percentage points."""

    if not isinstance(window, int) or window <= 0:
        raise ValueError("relative-strength window must be a positive integer")
    values = pd.to_numeric(close, errors="coerce")
    benchmark = pd.to_numeric(benchmark_close, errors="coerce")
    previous_values = values.shift(window)
    previous_benchmark = benchmark.shift(window)
    valid = (
        values.gt(0)
        & benchmark.gt(0)
        & previous_values.gt(0)
        & previous_benchmark.gt(0)
    )
    result = ((values / previous_values) - (benchmark / previous_benchmark)) * 100
    result = result.where(valid)
    return result.rename("relative_strength")


def build_features(frame: pd.DataFrame) -> pd.DataFrame:
    """Add phase-3 features while preserving source rows and missingness.

    The caller must provide ``close`` and ``volume`` columns sorted oldest to
    newest. No future values or synthetic warm-up values are introduced.
    """

    required = {"close", "volume"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise ValueError(f"feature input missing columns: {missing}")
    if "trade_date" in frame:
        dates = pd.to_datetime(frame["trade_date"], errors="coerce")
        if dates.isna().any() or not dates.is_monotonic_increasing:
            raise ValueError(
                "feature input trade_date must be valid and sorted ascending"
            )
    result = frame.copy()
    result = result.join(moving_averages(result["close"]))
    result = result.join(distance_from_moving_averages(result["close"]))
    result["rsi6"] = rsi(result["close"], 6)
    result["rsi14"] = rsi(result["close"], 14)
    result = result.join(volume_features(result["volume"]))
    close_values = pd.to_numeric(result["close"], errors="coerce")
    rolling_high = close_values.rolling(20, min_periods=20).max()
    rolling_low = close_values.rolling(20, min_periods=20).min()
    result["high_20"] = rolling_high
    result["low_20"] = rolling_low
    span = rolling_high - rolling_low
    result["high_low_20_position"] = ((close_values - rolling_low) / span).where(
        span.ne(0), 0.5
    )
    if "benchmark_close" in result:
        result["relative_strength"] = relative_strength(
            result["close"], result["benchmark_close"]
        )
    return result
