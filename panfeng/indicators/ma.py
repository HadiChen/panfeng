"""Moving-average and price-distance calculations."""

from __future__ import annotations

import pandas as pd


def moving_averages(close: pd.Series, windows: tuple[int, ...] = (5, 10, 20, 60)) -> pd.DataFrame:
    """Return right-aligned simple moving averages without forward filling."""

    _validate_windows(windows)
    values = pd.to_numeric(close, errors="coerce")
    return pd.DataFrame({f"ma{window}": values.rolling(window, min_periods=window).mean() for window in windows}, index=close.index)


def distance_from_moving_averages(close: pd.Series, windows: tuple[int, ...] = (5, 20)) -> pd.DataFrame:
    """Return percentage distance from each MA; unavailable periods stay NaN."""

    _validate_windows(windows)
    values = pd.to_numeric(close, errors="coerce")
    result = {}
    for window in windows:
        average = values.rolling(window, min_periods=window).mean()
        result[f"distance_ma{window}_pct"] = ((values / average.mask(average.eq(0))) - 1.0) * 100.0
    return pd.DataFrame(result, index=close.index)


def _validate_windows(windows: tuple[int, ...]) -> None:
    if not windows or any(not isinstance(window, int) or window <= 0 for window in windows):
        raise ValueError("moving-average windows must be positive integers")
    if len(set(windows)) != len(windows):
        raise ValueError("moving-average windows must be unique")
