"""Conservative, non-executable entry and risk levels for signal reports.

The band is anchored to a structural reference (MA5 for a pullback, the prior
20-day high for a breakout, MA20 otherwise) and its *structural* top is
``anchor * 1.02``.  Two different numbers come out of that and the difference
matters:

- ``entry_band.high`` is clamped to the close, so the band never asks for more
  than the market is offering today;
- ``chase_forbidden_above`` is the **unclamped** structural top.

Keeping them separate is what makes "do not chase" work.  When price has run
past the plan, the band stays where the plan put it while the current price sits
above ``chase_forbidden_above``, so the action is refused.  Clamping both would
let the band ride up with the price, which is exactly the widening the product
requires us to refuse.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any


# Beyond this distance from MA5 the low-risk entry is gone: the pullback level
# the plan was built on is no longer within reach.  The threshold reuses the
# value this codebase already treats as "overextended from MA5" in
# ``setup_evaluator`` (the ``overextended_or_vwap_lost`` check), so one number
# describes the same condition everywhere rather than two that can drift.
MISSED_LOW_RISK_ENTRY_MA5_PCT = 5.0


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


def compute_risk_levels(
    row: Mapping[str, Any], *, setup: str | None = None
) -> dict[str, Any]:
    """Compute report-only levels; missing inputs remain unavailable."""

    close = _number(row, "close")
    ma5 = _number(row, "ma5")
    ma20 = _number(row, "ma20")
    low_20 = _number(row, "low_20")
    high_20 = _number(row, "high_20")
    prior_high_20 = _number(row, "prior_high_20")
    distance_ma20 = _number(row, "distance_ma20_pct")
    distance_ma5 = _number(row, "distance_ma5_pct")
    rsi14 = _number(row, "rsi14")
    no_chase = bool(
        (distance_ma20 is not None and distance_ma20 >= 8.0)
        or (rsi14 is not None and rsi14 >= 80.0)
    )
    # A strong stock can be perfectly healthy and still have left its low-risk
    # entry behind.  Reporting that is not a sell signal and not a rejection of
    # the thesis; it says the *entry* is no longer the risk-defined one.
    missed_low_risk_entry = bool(
        distance_ma5 is not None and distance_ma5 >= MISSED_LOW_RISK_ENTRY_MA5_PCT
    )

    entry_band = None
    chase_forbidden_above = None
    if close is not None:
        if setup == "range_pullback":
            anchor = ma5
        elif setup == "trend_breakout":
            anchor = prior_high_20
        else:
            anchor = ma20
        if anchor is not None and anchor > 0:
            lower_multiplier = 0.995 if setup == "trend_breakout" else 0.99
            structural_top = anchor * 1.02
            entry_band = _band(anchor * lower_multiplier, min(close, structural_top))
            chase_forbidden_above = round(structural_top, 4)

    invalidation = None
    if ma20 is not None and low_20 is not None and ma20 > 0 and low_20 > 0:
        invalidation = round(min(ma20, low_20), 4)
    pressure = round(high_20, 4) if high_20 is not None and high_20 > 0 else None
    return {
        "entry_band": entry_band,
        "no_chase": no_chase,
        "chase_forbidden_above": chase_forbidden_above,
        "missed_low_risk_entry": missed_low_risk_entry,
        "pressure": pressure,
        "invalidation": invalidation,
        "t1_plan": {
            "buy_day": "starter_only",
            "sell_earliest": "next_trading_day",
            "note": "T+1: same-day buys are not eligible for same-day selling",
        },
    }


def describe_entry_quality(levels: Mapping[str, Any]) -> tuple[str, ...]:
    """Reason codes describing why the entry is or is not risk-defined.

    Kept next to the numbers so the report, the contract and the tests all read
    one definition of "the entry is gone" instead of three.
    """
    reasons: list[str] = []
    if levels.get("missed_low_risk_entry") is True:
        reasons.append("missed_low_risk_entry")
    return tuple(reasons)
