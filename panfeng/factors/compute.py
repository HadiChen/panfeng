"""Factor family P2-1 Task 4: extended factor windows + fundamentals factors.

Composes with ``panfeng.screening.factors`` (batch 37): the 20d price/volume
factors stay the canonical implementation and are reused verbatim here.  This
module adds the longer windows (60/120d) and the valuation/quality/growth
factors unlocked by the new as-of fundamentals tables.

Missing inputs yield ``None`` (unknown), never a fabricated number — same
contract as the screening layer.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from panfeng.screening.factors import compute_factors as compute_price_factors_20d

PRICE_FACTOR_NAMES = (
    "momentum_20d",
    "volatility_20d",
    "liquidity_20d",
    "relative_strength_20d",
    "momentum_60d",
    "momentum_120d",
)

FUNDAMENTAL_FACTOR_NAMES = (
    "pe_ttm",
    "pb_mrq",
    "ps_ttm",
    "roe_weighted",
    "net_profit_yoy",
    "revenue_yoy",
)

FACTOR_NAMES = PRICE_FACTOR_NAMES + FUNDAMENTAL_FACTOR_NAMES

#: Rank direction per factor (True = higher is better).  Valuation factors are
#: "lower is better" for a value tilt; direction is metadata only — the rank
#: layer (factor_rank.py) keeps per-factor percentile ranks, no composite
#: score, so choosing direction here commits to nothing beyond disclosure.
FACTOR_HIGHER_IS_BETTER = {
    "momentum_20d": True,
    "volatility_20d": False,
    "liquidity_20d": True,
    "relative_strength_20d": True,
    "momentum_60d": True,
    "momentum_120d": True,
    "pe_ttm": False,
    "pb_mrq": False,
    "ps_ttm": False,
    "roe_weighted": True,
    "net_profit_yoy": True,
    "revenue_yoy": True,
}


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        result = float(value)
        if result != result or result in (float("inf"), float("-inf")):
            return None
        return result
    return None


def _as_date(value: object) -> date:
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value).strip())


def _window_momentum(closes: Sequence[float], window: int) -> float | None:
    if len(closes) < window + 1:
        return None
    base = closes[-(window + 1)]
    last = closes[-1]
    if base <= 0:
        return None
    return (last / base - 1.0) * 100.0


def _closes(
    history: Sequence[Mapping[str, object]], minimum: int
) -> list[float] | None:
    """Last ``minimum`` closes, or None if any of them is missing.

    Only the requested window is inspected: a bad row older than the window
    must not void a shorter-window factor (fail-closed per factor, not per row).
    """

    if len(history) < minimum:
        return None
    closes: list[float] = []
    for row in history[-minimum:]:
        close = _finite(row.get("close"))
        if close is None:
            return None
        closes.append(close)
    return closes


def compute_extended_factors(
    history: Sequence[Mapping[str, object]],
    *,
    benchmark_by_date: Mapping[date, float] | None = None,
    valuation: Mapping[str, Any] | None = None,
    fundamentals: Mapping[str, Any] | None = None,
) -> dict[str, float | None]:
    """Compute the full factor set for one symbol as of its latest bar.

    ``history`` must be chronological daily bars with ``trade_date``/``close``/
    ``turnover``.  ``valuation``/``fundamentals`` are the latest as-of-visible
    snapshots for the symbol (already visibility-checked by the caller).
    """

    values: dict[str, float | None] = {name: None for name in FACTOR_NAMES}
    values.update(
        compute_price_factors_20d(history, benchmark_by_date=benchmark_by_date)
    )
    closes = _closes(history, 121)
    if closes is not None:
        values["momentum_60d"] = _window_momentum(closes, 60)
        values["momentum_120d"] = _window_momentum(closes, 120)
    elif len(history) >= 61:
        closes = _closes(history, 61)
        if closes is not None:
            values["momentum_60d"] = _window_momentum(closes, 60)
    if valuation:
        for name in ("pe_ttm", "pb_mrq", "ps_ttm"):
            values[name] = _finite(valuation.get(name))
    if fundamentals:
        for name in ("roe_weighted", "net_profit_yoy", "revenue_yoy"):
            values[name] = _finite(fundamentals.get(name))
    return values


def factor_status(values: Mapping[str, float | None]) -> str:
    """Evidence status for one symbol's factor row (fail-closed vocabulary)."""

    if all(value is None for value in values.values()):
        return "unknown"
    if any(value is None for value in values.values()):
        return "partial"
    return "complete"
