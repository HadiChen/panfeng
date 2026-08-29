"""Deterministic broad-market regime rules."""

from __future__ import annotations

import math

import pandas as pd


def classify_market_regime(row: pd.Series) -> str:
    required = ("close", "ma20", "ma60")
    if any(pd.isna(row.get(column)) for column in required):
        return "unavailable"
    try:
        close, ma20, ma60 = (float(row[column]) for column in required)
    except (TypeError, ValueError):
        return "unavailable"
    if not all(math.isfinite(value) for value in (close, ma20, ma60)):
        return "unavailable"
    if close > ma20 and ma20 > ma60:
        return "trend"
    if close < ma20 and ma20 < ma60:
        return "weak"
    return "range"


def market_regime(frame: pd.DataFrame) -> pd.Series:
    """Classify each row; callers can gate signals on ``unavailable``."""

    return frame.apply(classify_market_regime, axis=1).rename("market_regime")
