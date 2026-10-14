"""Wilder-style relative strength index."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from .protocol import (
    IndicatorResult,
    IndicatorStatus,
    confidence_from_depth,
    now_utc,
    slice_digest,
    unknown_result,
)

RSI_ALGORITHM = "wilder_rsi"
RSI_ALGORITHM_VERSION = "1.0.0"

RSI_OVERBOUGHT = 70.0
RSI_OVERSOLD = 30.0


def rsi(close: pd.Series, period: int = 14) -> pd.Series:
    if not isinstance(period, int) or period <= 0:
        raise ValueError("RSI period must be positive")
    values = pd.to_numeric(close, errors="coerce")
    delta = values.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    average_gain = pd.Series(float("nan"), index=values.index, dtype=float)
    average_loss = pd.Series(float("nan"), index=values.index, dtype=float)
    for position in range(period, len(values)):
        current_gain = gain.iloc[position]
        current_loss = loss.iloc[position]
        if pd.isna(current_gain) or pd.isna(current_loss):
            continue
        previous_gain = average_gain.iloc[position - 1]
        previous_loss = average_loss.iloc[position - 1]
        if pd.isna(previous_gain) or pd.isna(previous_loss):
            window_gain = gain.iloc[position - period + 1 : position + 1]
            window_loss = loss.iloc[position - period + 1 : position + 1]
            if window_gain.isna().any() or window_loss.isna().any():
                continue
            average_gain.iloc[position] = float(window_gain.mean())
            average_loss.iloc[position] = float(window_loss.mean())
        else:
            average_gain.iloc[position] = (
                previous_gain * (period - 1) + current_gain
            ) / period
            average_loss.iloc[position] = (
                previous_loss * (period - 1) + current_loss
            ) / period

    result = pd.Series(float("nan"), index=values.index, dtype=float)
    positive_loss = average_loss > 0
    result.loc[positive_loss] = 100 - (
        100 / (1 + average_gain[positive_loss] / average_loss[positive_loss])
    )
    result.loc[(average_loss == 0) & (average_gain > 0)] = 100.0
    result.loc[(average_loss == 0) & (average_gain == 0)] = 50.0
    return result.rename(f"rsi{period}")


def _rsi_state(value: float) -> str:
    if value >= RSI_OVERBOUGHT:
        return "overbought"
    if value <= RSI_OVERSOLD:
        return "oversold"
    return "neutral"


def rsi_indicator(
    close: pd.Series,
    *,
    period: int = 14,
    data_date: str,
    adjustment_mode: str,
    calculated_at: datetime | None = None,
) -> IndicatorResult:
    """RSI as an auditable, replayable evidence producer (P2-2).

    Mirrors the warm-up honesty of the MACD producer: a value is only ``ok``
    once the Wilder smoothing has ``period`` points behind it.  Shorter slices
    return ``unknown`` rather than a partially warmed number, and a result that
    is merely missing its final point is unknown too — never a stale carry.
    """

    if not isinstance(period, int) or period <= 0:
        raise ValueError("RSI period must be a positive integer")
    if not isinstance(adjustment_mode, str) or not adjustment_mode.strip():
        raise ValueError("adjustment_mode must be a non-empty string")
    if not isinstance(data_date, str) or not data_date.strip():
        raise ValueError("data_date must be a non-empty string")

    parameters: dict[str, Any] = {"period": period}
    values = pd.to_numeric(close, errors="coerce")
    raw = [float(value) for value in values.tolist()]
    digest = slice_digest(raw) if raw else slice_digest([])
    required_points = period + 1

    if not raw:
        return unknown_result(
            name="rsi",
            algorithm=RSI_ALGORITHM,
            algorithm_version=RSI_ALGORITHM_VERSION,
            parameters=parameters,
            window=period,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=0.0,
            error="rsi input is empty",
        )

    usable = [value for value in raw if value == value]
    if len(usable) != len(raw):
        return unknown_result(
            name="rsi",
            algorithm=RSI_ALGORITHM,
            algorithm_version=RSI_ALGORITHM_VERSION,
            parameters=parameters,
            window=period,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(usable), required_points),
            error="rsi input contains missing closes",
        )

    if len(raw) < required_points:
        return unknown_result(
            name="rsi",
            algorithm=RSI_ALGORITHM,
            algorithm_version=RSI_ALGORITHM_VERSION,
            parameters=parameters,
            window=period,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(raw), required_points),
            error=f"rsi warm-up short: {len(raw)} of {required_points} points",
        )

    series = rsi(values, period=period)
    last_value = float(series.iloc[-1])
    if last_value != last_value:
        return unknown_result(
            name="rsi",
            algorithm=RSI_ALGORITHM,
            algorithm_version=RSI_ALGORITHM_VERSION,
            parameters=parameters,
            window=period,
            input_digest=digest,
            adjustment_mode=adjustment_mode.strip(),
            data_date=data_date.strip(),
            confidence=confidence_from_depth(len(raw), required_points),
            error="rsi final value is not computable (warm-up)",
        )

    return IndicatorResult(
        name="rsi",
        status=IndicatorStatus.OK,
        algorithm=RSI_ALGORITHM,
        algorithm_version=RSI_ALGORITHM_VERSION,
        parameters=parameters,
        window=period,
        input_digest=digest,
        adjustment_mode=adjustment_mode.strip(),
        data_date=data_date.strip(),
        calculated_at=calculated_at or now_utc(),
        confidence=confidence_from_depth(len(raw), required_points),
        values={
            "rsi": last_value,
            "state": _rsi_state(last_value),
        },
    )
