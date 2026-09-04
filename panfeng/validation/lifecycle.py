from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class LifecyclePolicy:
    min_backtest_trades: int = 50
    min_oos_trades: int = 20
    min_paper_trades: int = 10
    min_profitable_samples: int = 2
    active_drawdown_limit: float = -0.10
    downgrade_drawdown_limit: float = -0.20
    pause_drawdown_limit: float = -0.30
    retire_drawdown_limit: float = -0.50
    retire_false_positive_rate: float = 0.60


@dataclass(frozen=True)
class LifecycleDecision:
    status: str
    reason_codes: tuple[str, ...]
    strategy_id: str | None = None
    strategy_version: str | None = None
    market_regime: str | None = None
    sector_stage: str | None = None
    setup: str | None = None
    position: str | None = None


def score_lifecycle(
    *,
    trades: int,
    oos_trades: int,
    max_drawdown: float,
    paper_trades: int = 0,
    profitable_samples: int = 0,
    false_positive_rate: float = 0.0,
    strategy_id: str | None = None,
    strategy_version: str | None = None,
    market_regime: str | None = None,
    sector_stage: str | None = None,
    setup: str | None = None,
    position: str | None = None,
    policy: LifecyclePolicy | None = None,
) -> LifecycleDecision:
    policy = policy or LifecyclePolicy()
    counts = (trades, oos_trades, paper_trades, profitable_samples)
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in counts
    ):
        raise ValueError("trade counts must be non-negative")
    if not math.isfinite(max_drawdown) or max_drawdown > 0:
        raise ValueError("max_drawdown must be finite and non-positive")
    if (
        not math.isfinite(false_positive_rate)
        or false_positive_rate < 0
        or false_positive_rate > 1
    ):
        raise ValueError("false_positive_rate must be between 0 and 1")
    _validate_policy(policy)

    insufficient: list[str] = []
    if trades < policy.min_backtest_trades:
        insufficient.append("backtest_evidence")
    if oos_trades < policy.min_oos_trades:
        insufficient.append("oos_evidence")
    if paper_trades < policy.min_paper_trades:
        insufficient.append("paper_evidence")
    if profitable_samples < policy.min_profitable_samples:
        insufficient.append("profitable_samples")
    if insufficient:
        return LifecycleDecision(
            "candidate",
            tuple(insufficient),
            strategy_id=strategy_id,
            strategy_version=strategy_version,
            market_regime=market_regime,
            sector_stage=sector_stage,
            setup=setup,
            position=position,
        )

    if (
        false_positive_rate >= policy.retire_false_positive_rate
        or max_drawdown <= policy.retire_drawdown_limit
    ):
        return _decision(
            "retired",
            ("retirement_triggered",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    if max_drawdown <= policy.pause_drawdown_limit:
        return _decision(
            "paused",
            ("drawdown_limit",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    if max_drawdown <= policy.downgrade_drawdown_limit:
        return _decision(
            "downgraded",
            ("drawdown_warning",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    if max_drawdown <= policy.active_drawdown_limit:
        return _decision(
            "downgraded",
            ("drawdown_warning",),
            strategy_id,
            strategy_version,
            market_regime,
            sector_stage,
            setup,
            position,
        )
    return _decision(
        "active",
        (),
        strategy_id,
        strategy_version,
        market_regime,
        sector_stage,
        setup,
        position,
    )


def _validate_policy(policy: LifecyclePolicy) -> None:
    count_thresholds = (
        policy.min_backtest_trades,
        policy.min_oos_trades,
        policy.min_paper_trades,
        policy.min_profitable_samples,
    )
    if any(
        isinstance(value, bool) or not isinstance(value, int) or value < 0
        for value in count_thresholds
    ):
        raise ValueError("policy trade thresholds must be non-negative integers")
    drawdown_thresholds = (
        policy.retire_drawdown_limit,
        policy.pause_drawdown_limit,
        policy.downgrade_drawdown_limit,
        policy.active_drawdown_limit,
    )
    if any(not math.isfinite(value) or value > 0 for value in drawdown_thresholds):
        raise ValueError("policy drawdown limits must be finite and non-positive")
    if drawdown_thresholds != tuple(sorted(drawdown_thresholds)):
        raise ValueError("policy drawdown limits must be ordered")
    if (
        not math.isfinite(policy.retire_false_positive_rate)
        or not 0 <= policy.retire_false_positive_rate <= 1
    ):
        raise ValueError("policy false-positive threshold must be between 0 and 1")


def _decision(
    status: str,
    reason_codes: tuple[str, ...],
    strategy_id: str | None,
    strategy_version: str | None,
    market_regime: str | None,
    sector_stage: str | None,
    setup: str | None,
    position: str | None,
) -> LifecycleDecision:
    return LifecycleDecision(
        status,
        reason_codes,
        strategy_id=strategy_id,
        strategy_version=strategy_version,
        market_regime=market_regime,
        sector_stage=sector_stage,
        setup=setup,
        position=position,
    )
