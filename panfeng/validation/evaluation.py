from __future__ import annotations
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class EvaluationResult:
    trades: int
    win_rate: float
    total_return: float
    max_drawdown: float
    turnover: float
    confidence_interval: tuple[float, float]
    missing_bars: int


def evaluate_returns(
    returns: tuple[float, ...], *, turnover: float = 0.0, missing_bars: int = 0
) -> EvaluationResult:
    if any(not math.isfinite(value) for value in returns):
        raise ValueError("returns must be finite")
    equity = 1.0
    peak = 1.0
    drawdown = 0.0
    for value in returns:
        equity *= 1.0 + value
        peak = max(peak, equity)
        drawdown = min(drawdown, equity / peak - 1.0)
    wins = sum(value > 0 for value in returns)
    win_rate = wins / len(returns) if returns else 0.0
    margin = (
        1.96 * math.sqrt(win_rate * (1 - win_rate) / len(returns)) if returns else 0.0
    )
    return EvaluationResult(
        len(returns),
        win_rate,
        equity - 1.0,
        drawdown,
        turnover,
        (max(0.0, win_rate - margin), min(1.0, win_rate + margin)),
        missing_bars,
    )
