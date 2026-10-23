"""Cross-sectional factor computation over frozen daily bars (batch 37, P3-1a).

Only price/volume-derived factors are implemented: momentum, volatility,
liquidity and relative strength.  Quality/growth/value have **no data source**
in this repo (no fundamentals table) and are deliberately absent — a proxy
would fabricate evidence.  Turnover rate / volume ratio / market cap are
forbidden by design (source unavailable; using them would fabricate evidence).

Missing inputs yield ``None`` (unknown), never a fabricated number.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

FACTOR_NAMES = (
    "momentum_20d",
    "volatility_20d",
    "liquidity_20d",
    "relative_strength_20d",
)
FACTOR_WINDOW = 20

#: Rank direction per factor: True = higher value is better (rank 1 = best).
FACTOR_HIGHER_IS_BETTER = {
    "momentum_20d": True,
    "volatility_20d": False,
    "liquidity_20d": True,
    "relative_strength_20d": True,
}

#: Factors that cannot be computed in this repo and why (persisted into the
#: artifact so the gap is visible, not silent).
DATA_GATED_FACTORS = {
    "quality": "no fundamentals table in repo",
    "growth": "no fundamentals table in repo",
    "value": "no valuation fields in repo",
}


def compute_factors(
    history: Sequence[Mapping[str, object]],
    *,
    benchmark_by_date: Mapping[date, float] | None = None,
) -> dict[str, float | None]:
    """Compute one symbol's factor values from its chronological daily bars.

    ``history`` rows need ``trade_date`` (ISO str or date), ``close``,
    ``volume`` and ``turnover``; fewer than ``FACTOR_WINDOW + 1`` rows or any
    non-finite input yields ``None`` for the affected factor.
    """

    if len(history) < FACTOR_WINDOW + 1:
        return {name: None for name in FACTOR_NAMES}
    closes: list[float] = []
    turnovers: list[float] = []
    turnover_complete = True
    dates: list[date] = []
    for row in history[-(FACTOR_WINDOW + 1) :]:
        close = _finite(row.get("close"))
        if close is None:
            return {name: None for name in FACTOR_NAMES}
        closes.append(close)
        dates.append(_as_date(row.get("trade_date")))
        turnover = _finite(row.get("turnover"))
        if turnover is None:
            # 缺失成交量不得静默补 0：liquidity_20d 直接缺省（fail-closed）
            turnover_complete = False
        else:
            turnovers.append(turnover)

    momentum = _momentum(closes)
    volatility = _volatility(closes)
    liquidity = _liquidity(turnovers) if turnover_complete else None
    relative = _relative_strength(dates, closes, benchmark_by_date or {})
    return {
        "momentum_20d": momentum,
        "volatility_20d": volatility,
        "liquidity_20d": liquidity,
        "relative_strength_20d": relative,
    }


def _momentum(closes: list[float]) -> float | None:
    base = closes[0]
    last = closes[-1]
    if base <= 0:
        return None
    return (last / base - 1.0) * 100.0


def _volatility(closes: list[float]) -> float | None:
    returns = [
        (closes[i] / closes[i - 1] - 1.0)
        for i in range(1, len(closes))
        if closes[i - 1] > 0
    ]
    if len(returns) < FACTOR_WINDOW:
        return None
    mean = sum(returns) / len(returns)
    variance = sum((r - mean) ** 2 for r in returns) / len(returns)
    return (variance**0.5) * 100.0


def _liquidity(turnovers: list[float]) -> float | None:
    window = turnovers[-FACTOR_WINDOW:]
    if len(window) < FACTOR_WINDOW:
        return None
    return sum(window) / len(window)


def _relative_strength(
    dates: list[date],
    closes: list[float],
    benchmark_by_date: Mapping[date, float],
) -> float | None:
    if not benchmark_by_date:
        return None
    start_date = dates[0]
    end_date = dates[-1]
    base = _benchmark_on_or_before(benchmark_by_date, start_date)
    last = _benchmark_on_or_before(benchmark_by_date, end_date)
    if base is None or last is None or base <= 0:
        return None
    if closes[0] <= 0:
        return None
    stock_return = closes[-1] / closes[0] - 1.0
    benchmark_return = last / base - 1.0
    return (stock_return - benchmark_return) * 100.0


def _benchmark_on_or_before(
    benchmark_by_date: Mapping[date, float], day: date
) -> float | None:
    candidates = [d for d in benchmark_by_date if d <= day]
    if not candidates:
        return None
    return benchmark_by_date[max(candidates)]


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
