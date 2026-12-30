"""Sector rotation stage rules with explicit overextension and retreat gates."""

from __future__ import annotations

import math

import pandas as pd


def classify_sector_stage(row: pd.Series) -> str:
    required = ("close", "ma5", "ma20", "relative_strength")
    if any(pd.isna(row.get(column)) for column in required):
        return "unavailable"
    try:
        close = float(row["close"])
        ma5 = float(row["ma5"])
        ma20 = float(row["ma20"])
        relative_strength = float(row["relative_strength"])
    except (TypeError, ValueError):
        return "unavailable"
    if not all(math.isfinite(value) for value in (close, ma5, ma20, relative_strength)):
        return "unavailable"
    if close <= 0 or ma20 <= 0:
        return "unavailable"
    extension_pct = (close / ma20 - 1.0) * 100
    rsi14 = row.get("rsi14")

    try:
        rsi14_value = None if pd.isna(rsi14) else float(rsi14)
    except (TypeError, ValueError):
        return "unavailable"
    if rsi14_value is not None and not math.isfinite(rsi14_value):
        return "unavailable"
    if extension_pct >= 10 or (rsi14_value is not None and rsi14_value >= 80):
        return "acceleration_climax"
    if close < ma20 and ma5 <= ma20:
        return "retreat"
    if close > ma20 and ma5 > ma20 and relative_strength > 0:
        return "right_side_confirmed"
    if ma5 > ma20 and relative_strength >= 0:
        return "pre_launch"
    # Explicit positive gate for repair_watch: only sectors holding at or above
    # MA20 (lagging relative strength or lagging MA5) enter repair_watch.
    # Dead-cat bounces still below MA20 (close < ma20 with ma5 > ma20 and
    # relative_strength < 0) stay in retreat.
    if close >= ma20:
        return "repair_watch"
    return "retreat"


def sector_stage(frame: pd.DataFrame) -> pd.Series:
    return frame.apply(classify_sector_stage, axis=1).rename("sector_stage")
