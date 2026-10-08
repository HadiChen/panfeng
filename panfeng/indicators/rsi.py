"""Wilder-style relative strength index."""

from __future__ import annotations

import pandas as pd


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
