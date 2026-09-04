"""Built-in versioned strategy definitions; no order or account side effects."""

from __future__ import annotations

from .registry import (
    FieldRequirement,
    OutputContract,
    StrategyDefinition,
    StrategyRegistry,
)


_OUTPUT = OutputContract(
    ("setup", "trigger_price", "invalidation_price", "no_chase", "reason_codes")
)


def _definition(
    strategy_id: str,
    family: str,
    requirements: tuple[FieldRequirement, ...],
    *,
    evidence_basis: str = "candidate",
) -> StrategyDefinition:
    return StrategyDefinition(
        strategy_id=strategy_id,
        strategy_version="1.0.0",
        family=family,
        applicable_market_regimes=("trend", "range", "weak"),
        input_requirements=requirements,
        output_contract=_OUTPUT,
        evidence_basis=evidence_basis,
    )


V1_DEFINITIONS = (
    _definition(
        "ma5_pullback_right_side",
        "trend",
        (FieldRequirement("close"), FieldRequirement("ma5"), FieldRequirement("ma20")),
        evidence_basis="v1_backtest",
    ),
    _definition(
        "trend_breakout_pullback",
        "breakout",
        (
            FieldRequirement("close"),
            FieldRequirement("high_20"),
            FieldRequirement("volume_ratio_5"),
        ),
        evidence_basis="v1_backtest",
    ),
    _definition(
        "sector_prelaunch_starter",
        "sector_rotation",
        (
            FieldRequirement("sector_stage"),
            FieldRequirement("close"),
            FieldRequirement("ma20"),
        ),
        evidence_basis="v1_backtest",
    ),
)

V2_DEFINITIONS = (
    _definition(
        "v2_trend_structure",
        "trend_structure",
        (
            FieldRequirement("structure_stage"),
            FieldRequirement("market_context_direction"),
            FieldRequirement("evidence_refs"),
        ),
    ),
    _definition(
        "v2_setup_evaluator",
        "setup",
        (
            FieldRequirement("setup"),
            FieldRequirement("trigger_price"),
            FieldRequirement("invalidation_price"),
        ),
    ),
)


def default_registry() -> StrategyRegistry:
    return StrategyRegistry(V1_DEFINITIONS + V2_DEFINITIONS)
