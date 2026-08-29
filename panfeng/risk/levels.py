"""Conservative, non-executable entry and risk levels for signal reports."""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


def _number(row: Mapping[str, Any], key: str) -> float | None:
    try:
        value = float(row[key])
    except (KeyError, TypeError, ValueError):
        return None
    return value if math.isfinite(value) else None


def _band(low: float | None, high: float | None) -> dict[str, float] | None:
    if low is None or high is None or low <= 0 or high <= low:
        return None
    return {"low": round(low, 4), "high": round(high, 4)}


def compute_risk_levels(row: Mapping[str, Any], *, setup: str | None = None) -> dict[str, Any]:
    """Compute report-only levels; missing inputs remain unavailable."""

    close = _number(row, "close")
    ma5 = _number(row, "ma5")
    ma20 = _number(row, "ma20")
    low_20 = _number(row, "low_20")
    high_20 = _number(row, "high_20")
    prior_high_20 = _number(row, "prior_high_20")
    distance_ma20 = _number(row, "distance_ma20_pct")
    rsi14 = _number(row, "rsi14")
    no_chase = bool(
        (distance_ma20 is not None and distance_ma20 >= 8.0)
        or (rsi14 is not None and rsi14 >= 80.0)
    )

    entry_band = None
    if close is not None:
        if setup == "range_pullback":
            anchor = ma5
        elif setup == "trend_breakout":
            anchor = prior_high_20
        else:
            anchor = ma20
        if anchor is not None and anchor > 0:
            lower_multiplier = 0.995 if setup == "trend_breakout" else 0.99
            entry_band = _band(anchor * lower_multiplier, min(close, anchor * 1.02))

    invalidation = None
    if ma20 is not None and low_20 is not None and ma20 > 0 and low_20 > 0:
        invalidation = round(min(ma20, low_20), 4)
    pressure = round(high_20, 4) if high_20 is not None and high_20 > 0 else None
    return {
        "entry_band": entry_band,
        "no_chase": no_chase,
        "pressure": pressure,
        "invalidation": invalidation,
        "t1_plan": {
            "buy_day": "starter_only",
            "sell_earliest": "next_trading_day",
            "note": "T+1: same-day buys are not eligible for same-day selling",
        },
    }
