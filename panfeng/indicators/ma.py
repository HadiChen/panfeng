"""Moving-average and price-distance calculations."""

from __future__ import annotations

import math

import pandas as pd


def moving_averages(
    close: pd.Series, windows: tuple[int, ...] = (5, 10, 20, 60)
) -> pd.DataFrame:
    """Return right-aligned simple moving averages without forward filling."""

    _validate_windows(windows)
    values = pd.to_numeric(close, errors="coerce")
    return pd.DataFrame(
        {
            f"ma{window}": values.rolling(window, min_periods=window).mean()
            for window in windows
        },
        index=close.index,
    )


def distance_from_moving_averages(
    close: pd.Series, windows: tuple[int, ...] = (5, 20)
) -> pd.DataFrame:
    """Return percentage distance from each MA; unavailable periods stay NaN."""

    _validate_windows(windows)
    values = pd.to_numeric(close, errors="coerce")
    result = {}
    for window in windows:
        average = values.rolling(window, min_periods=window).mean()
        result[f"distance_ma{window}_pct"] = (
            (values / average.mask(average.eq(0))) - 1.0
        ) * 100.0
    return pd.DataFrame(result, index=close.index)


def moving_average_slopes(
    frame: pd.DataFrame,
    *,
    columns: tuple[str, ...],
    lookback: int = 5,
) -> pd.DataFrame:
    """Return rolling percentage slopes for the requested MA columns."""

    if not isinstance(lookback, int) or lookback <= 1:
        raise ValueError("slope lookback must be an integer greater than 1")
    output: dict[str, pd.Series] = {}
    for column in columns:
        values = pd.to_numeric(frame[column], errors="coerce")
        output[f"{column}_slope_pct_5d"] = values.rolling(
            lookback, min_periods=lookback
        ).apply(_slope_pct_window, raw=True)
    return pd.DataFrame(output, index=frame.index)


def convergence_score(
    close: pd.Series,
    averages: pd.DataFrame,
    *,
    columns: tuple[str, ...],
) -> pd.Series:
    """Estimate how tightly the requested averages are converging."""

    close_values = pd.to_numeric(close, errors="coerce")
    average_values = averages.loc[:, list(columns)].apply(
        pd.to_numeric, errors="coerce"
    )
    max_values = average_values.max(axis=1)
    min_values = average_values.min(axis=1)
    result = ((max_values - min_values) / close_values.mask(close_values.eq(0))) * 100.0
    return result.mask(average_values.isna().any(axis=1))


def _validate_windows(windows: tuple[int, ...]) -> None:
    if not windows or any(
        not isinstance(window, int) or window <= 0 for window in windows
    ):
        raise ValueError("moving-average windows must be positive integers")
    if len(set(windows)) != len(windows):
        raise ValueError("moving-average windows must be unique")


def _slope_pct_window(values: pd.Series | list[float] | object) -> float:
    series = pd.Series(values, dtype=float)
    if series.isna().any():
        return math.nan
    latest = float(series.iloc[-1])
    if latest == 0:
        return math.nan
    count = len(series)
    x_values = list(range(count))
    x_sum = sum(x_values)
    y_sum = float(series.sum())
    xy_sum = sum(index * float(value) for index, value in enumerate(series))
    x2_sum = sum(index * index for index in x_values)
    denominator = count * x2_sum - x_sum * x_sum
    if denominator == 0:
        return math.nan
    slope = (count * xy_sum - x_sum * y_sum) / denominator
    return (slope / latest) * 100.0
