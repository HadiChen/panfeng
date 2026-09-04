from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class LifecycleDecision:
    status: str
    reason_codes: tuple[str, ...]


def score_lifecycle(
    *, trades: int, oos_trades: int, max_drawdown: float, promotion_min_trades: int = 30
) -> LifecycleDecision:
    if trades < promotion_min_trades or oos_trades == 0:
        return LifecycleDecision("candidate", ("insufficient_independent_evidence",))
    if max_drawdown <= -0.30:
        return LifecycleDecision("paused", ("drawdown_limit",))
    if max_drawdown <= -0.20:
        return LifecycleDecision("downgraded", ("drawdown_warning",))
    return LifecycleDecision("active", ())
