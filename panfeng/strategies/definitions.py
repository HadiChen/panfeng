"""Built-in versioned strategy definitions; no order or account side effects.

Two generations live here:

* ``V1_DEFINITIONS`` / ``V2_DEFINITIONS`` -- the original declarative entries.
  Nothing in the v2 decision chain ever resolved them: today they are only read
  by lifecycle reporting, backtesting and pre-registration validation, each of
  which looks a definition up *by id*.  They stay registered but never claim
  ``active``.
* ``SETUP_DEFINITIONS`` -- the strategies the decision chain actually runs.
  They are **derived from** ``SETUP_SPECS`` (single source of truth for
  required/supporting/veto) and ``SETUP_STRUCTURE_MAP`` (single source of truth
  for which structure stage routes where).  Nothing here duplicates a field
  that already exists in those tables.

A setup that no structure stage routes to keeps its evaluation semantics but is
registered as ``candidate``: it is real code, it just cannot claim any symbol
yet.  Marking it active would advertise a strategy the router never selects.
"""

from __future__ import annotations

from panfeng.contracts import SetupType

from .registry import (
    FieldRequirement,
    LifecycleStatus,
    OutputContract,
    StrategyDefinition,
    StrategyRegistry,
    ValidationStatus,
)
from .setup_evaluator import (
    SETUP_SPECS,
    structures_for_setup,
)


_COMMON_OUTPUT = OutputContract(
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
        output_contract=_COMMON_OUTPUT,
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


#: How each routed setup is characterised for registration purposes.  Only
#: metadata that does *not* already live in ``SETUP_SPECS`` appears here.
_SETUP_METADATA: dict[SetupType, dict[str, object]] = {
    SetupType.REVERSAL_STARTER: {
        "family": "mean_reversion",
        "candidate_rules": (
            "structure_stage in (prelaunch_turn, compression_turn)",
            "ma60_slope_pct_5d > -0.25",
            "ma20_slope_pct_5d >= -0.10",
            "ma5_slope_pct_5d > 0",
            "close >= min(ma5, ma20, ma60)",
        ),
        "invalidation_policy": ("invalidation_price", "price_below_invalidation"),
        "validation_status": ValidationStatus.PAPER_TRADING.value,
    },
    SetupType.BREAKOUT_FOLLOW: {
        "family": "breakout",
        "candidate_rules": (
            "structure_stage == trend_extension",
            "close breaks prior_high_20",
            "volume_ratio_5 expands",
        ),
        "invalidation_policy": ("invalidation_price", "failed_breakout"),
        "validation_status": ValidationStatus.BACKTESTED.value,
    },
    SetupType.TREND_RECLAIM_VWAP: {
        "family": "trend_structure",
        "candidate_rules": (
            "structure_stage == trend_reclaim",
            "last_above_intraday_vwap",
            "no new 15m/30m low",
        ),
        "invalidation_policy": ("invalidation_price", "vwap_failure"),
        "validation_status": ValidationStatus.BACKTESTED.value,
    },
    SetupType.WATCH_OR_REJECT: {
        "family": "watch_only",
        "candidate_rules": (
            "no other setup claimed the structure stage",
            "always allowed to produce no signal",
        ),
        "invalidation_policy": (),
        "validation_status": ValidationStatus.VALIDATED.value,
    },
    SetupType.TEMPORARY_EXIT_WATCH: {
        "family": "risk_exit",
        "candidate_rules": ("unrouted: no structure stage selects this setup",),
        "invalidation_policy": ("invalidation_price", "confirmed_swing_escape"),
        "validation_status": ValidationStatus.UNVALIDATED.value,
    },
    SetupType.MA_PULLBACK_CONFIRM: {
        "family": "trend_structure",
        "candidate_rules": (
            "route: trend_reclaim with MA5 pullback proximity (|close/ma5-1| <= 2%)",
            "route: trend_pullback (MA60 still rising, close <= ma5 and > ma20)",
        ),
        "invalidation_policy": ("invalidation_price", "failed_reclaim"),
        "validation_status": ValidationStatus.UNVALIDATED.value,
    },
    SetupType.MA20_SUPPORT_RECLAIM: {
        "family": "trend_structure",
        "candidate_rules": ("route: base_building (price holding MA20 support)",),
        "invalidation_policy": ("invalidation_price", "ma20_break"),
        "validation_status": ValidationStatus.UNVALIDATED.value,
    },
    SetupType.RANGE_PULLBACK: {
        "family": "range_structure",
        "candidate_rules": (
            "market-level override: market_regime == range",
            "v1 rule: low <= ma5 * 1.015 and ma5 <= close <= ma5 * 1.03",
        ),
        "invalidation_policy": ("invalidation_price", "price_below_invalidation"),
        "validation_status": ValidationStatus.UNVALIDATED.value,
    },
}

#: A setup the router can reach is a strategy the decision chain may actually
#: use; one it cannot reach stays a candidate no matter how complete its spec.
_ROUTED_SETUPS = frozenset(setup for setup in SetupType if structures_for_setup(setup))


def _setup_definition(setup: SetupType) -> StrategyDefinition:
    spec = SETUP_SPECS[setup]
    meta = _SETUP_METADATA[setup]
    requirements = (
        tuple(FieldRequirement(name, "required") for name in spec.required)
        + tuple(FieldRequirement(name, "supporting") for name in spec.supporting)
        + tuple(FieldRequirement(name, "veto") for name in spec.veto)
    )
    return StrategyDefinition(
        strategy_id=setup.value,
        strategy_version="1.0.0",
        family=str(meta["family"]),
        applicable_market_regimes=("trend", "range", "weak"),
        input_requirements=requirements,
        output_contract=_COMMON_OUTPUT,
        lifecycle_status=(
            LifecycleStatus.ACTIVE.value
            if setup in _ROUTED_SETUPS
            else LifecycleStatus.CANDIDATE.value
        ),
        applicable_sectors=(),
        applicable_structures=structures_for_setup(setup),
        candidate_rules=tuple(meta["candidate_rules"]),  # type: ignore[arg-type]
        invalidation_policy=tuple(meta["invalidation_policy"]),  # type: ignore[arg-type]
        max_actions_per_session=1,
        capital_role="trading",
        validation_status=str(meta["validation_status"]),
        evidence_basis="setup_spec",
    )


#: Those setup types that carry an evaluation spec.  ``SetupType.UNKNOWN`` has
#: none, so registering it would invent inputs nobody can supply.
SETUP_DEFINITIONS: tuple[StrategyDefinition, ...] = tuple(
    _setup_definition(setup) for setup in SETUP_SPECS
)


def default_registry() -> StrategyRegistry:
    return StrategyRegistry(
        V1_DEFINITIONS
        + V2_DEFINITIONS
        + SETUP_DEFINITIONS
        + RESEARCH_DEFINITIONS
        + (
            MEAN_REVERSION_REPAIR_DEFINITION,
            EVENT_INTRADAY_PLAN_DEFINITION,
            ML_PROBABILITY_RANK_DEFINITION,
        )
    )


#: Batch 37/38 research families (P3-1a/1b): cross-sectional factor ranking and
#: sector-rotation ranking.  They output ranks/tiers only — never candidates —
#: so they stay ``candidate`` (never eligible) and carry research-only output
#: contracts with no action fields.
_RESEARCH_FACTORS = (
    FieldRequirement("daily_history", "required"),
    FieldRequirement("benchmark_daily_history", "required"),
)

FACTOR_RANK_DEFINITION = StrategyDefinition(
    strategy_id="cross_section_factor_rank",
    strategy_version="1.1.0",
    family="cross_section_factor",
    applicable_market_regimes=("trend", "range", "weak"),
    input_requirements=_RESEARCH_FACTORS,
    output_contract=OutputContract(
        ("rank", "tier", "factor_values", "factor_percentiles", "reason_codes")
    ),
    candidate_rules=(
        "rank only: per-factor cross-sectional percentiles + median-rank tiers",
        "valuation/quality/growth snapshots are as-of first-fetch visible; "
        "missing or future rows stay unknown and are never scored",
        "no composite score: weights are deliberately not chosen (v2.1 P2-1)",
        "artifact is research-only; never generates account actions",
    ),
    validation_status=ValidationStatus.UNVALIDATED.value,
    evidence_basis="factor_oos_ic",
)

SECTOR_ROTATION_DEFINITION = StrategyDefinition(
    strategy_id="sector_rotation_rank",
    strategy_version="1.0.0",
    family="sector_rotation",
    applicable_market_regimes=("trend", "range", "weak"),
    input_requirements=_RESEARCH_FACTORS,
    output_contract=OutputContract(
        ("rank", "sector_stage", "relative_strength", "reason_codes")
    ),
    candidate_rules=(
        "rank only: sector_stage + relative strength over in-DB indices",
        "acceleration_climax flagged as chase risk; benchmark retreat => risk_off",
        "artifact is research-only; never generates account actions",
    ),
    validation_status=ValidationStatus.UNVALIDATED.value,
    evidence_basis="factor_oos_ic",
)

#: Rotation family (P2-1, 2026-10-22 Task 0 calibre): THS industry indices are
#: the ranking anchor; ETF is only a tradability map.  Per-dimension percentiles
#: with a median-rank tier — **no composite score** (v2.1); the drill-down is
#: filter-only over the trend family.
INDUSTRY_ROTATION_DEFINITION = StrategyDefinition(
    strategy_id="industry_rotation",
    strategy_version="1.0.0",
    family="industry_rotation",
    applicable_market_regimes=("trend", "range", "weak"),
    input_requirements=_RESEARCH_FACTORS,
    output_contract=OutputContract(
        (
            "industry_rank",
            "industry_tier",
            "dimension_percentiles",
            "drilldown_candidates",
            "reason_codes",
        )
    ),
    candidate_rules=(
        "rank only: per-dimension percentiles (momentum/excess/trend_quality/"
        "activity) + median-rank tier; no composite score (v2.1)",
        "THS industry indices (881xxx/884xxx) are the ranking anchor; "
        "ETF only maps tradability and is data-blocked",
        "drill-down is filter-only over the trend family: it narrows, "
        "never widens or re-scores",
        "artifact is research-only; never generates account actions",
    ),
    validation_status=ValidationStatus.UNVALIDATED.value,
    evidence_basis="factor_oos_ic",
)

RESEARCH_DEFINITIONS: tuple[StrategyDefinition, ...] = (
    FACTOR_RANK_DEFINITION,
    SECTOR_ROTATION_DEFINITION,
    INDUSTRY_ROTATION_DEFINITION,
)

#: Batch 39 (P3-1c): mean-reversion repair backtest strategy.  The production
#: decision chain keeps routing reversal rows through REVERSAL_STARTER (active);
#: this definition mirrors the backtest-only mean_reversion_repair rules and
#: stays ``candidate`` until it accumulates its own OOS/paper evidence chain.
MEAN_REVERSION_REPAIR_DEFINITION = StrategyDefinition(
    strategy_id="mean_reversion_repair",
    strategy_version="1.0.0",
    family="mean_reversion",
    applicable_market_regimes=("trend", "range", "weak"),
    input_requirements=(
        FieldRequirement("ma60_slope_decelerating", "required"),
        FieldRequirement("stop_decline_reclaim_ma5", "required"),
        FieldRequirement("rsi14", "required"),
        FieldRequirement("low_20", "required"),
        FieldRequirement("sector_retreat", "veto"),
    ),
    output_contract=_COMMON_OUTPUT,
    candidate_rules=(
        "entry: ma60 5d slope decelerating + close reclaims ma5 from below",
        "entry: rsi14 prev < 35 and turning up; close above 20d closing low",
        "exit: close < ma20 or close < entry-time 20d closing low",
        "small position by policy (position_cash_pct=0.1); sector veto lives",
        "in the production REVERSAL_STARTER spec (backtest feed has no sector)",
    ),
    invalidation_policy=("invalidation_price", "ma20_break"),
    validation_status=ValidationStatus.BACKTESTED.value,
    evidence_basis="backtest_walk_forward",
)

#: Batch 40 (P3-1d): event / auction / intraday plan (TODO:736-737).  Builds
#: the T+1 execution plan for limit-up events from decision-time-available
#: evidence only; the auction dimension is data-gated (no snapshot source).
#: Minute-level validation (completeness / cross-source / fill / slippage /
#: T+1) is independent of daily-bar conclusions.  Research-only, never
#: eligible.
EVENT_INTRADAY_PLAN_DEFINITION = StrategyDefinition(
    strategy_id="event_intraday_plan",
    strategy_version="1.0.0",
    family="event_intraday",
    applicable_market_regimes=("trend", "range", "weak"),
    input_requirements=(
        FieldRequirement("limit_up_pool_events", "required"),
        FieldRequirement("minute_bars", "supporting"),
    ),
    output_contract=OutputContract(
        (
            "event_evidence",
            "execution_window",
            "intraday_conditions",
            "fill_plan",
            "reason_codes",
        )
    ),
    candidate_rules=(
        "decision-time discipline: event rows ingested after generated_at are",
        "rejected fail-closed; auction is data-gated, never predicted",
        "price ceiling = limit-up price (no chasing); fill basis next_open",
        "untradable events refuse via refuse_untradable, never self-computed",
        "minute validation is independent of daily-bar validation conclusions",
    ),
    validation_status=ValidationStatus.UNVALIDATED.value,
    evidence_basis="intraday_independent_validation",
)

#: Batch 41 (P3-1e): machine-learning probability/rank family (TODO:738-739).
#: Enabled only after the four readiness gates pass (stable features, clear
#: labels, purged/embargoed time split, enough samples); until then it stays a
#: research-only candidate.  Outputs probability / rank / risk estimate and
#: declares that structure, budget, position and execution constraints remain
#: downstream.
ML_PROBABILITY_RANK_DEFINITION = StrategyDefinition(
    strategy_id="ml_probability_rank",
    strategy_version="1.0.0",
    family="machine_learning",
    applicable_market_regimes=("trend", "range", "weak"),
    input_requirements=(
        FieldRequirement("stable_feature_panel", "required"),
        FieldRequirement("clear_label", "required"),
        FieldRequirement("purged_time_split", "required"),
        FieldRequirement("lookahead_check", "veto"),
        FieldRequirement("feature_drift_check", "veto"),
    ),
    output_contract=OutputContract(
        ("probability", "rank", "risk_estimate", "reason_codes")
    ),
    candidate_rules=(
        "enabled only when all four readiness gates pass (fail-closed)",
        "no sklearn/scipy: dependency-free logistic baseline, auditable",
        "probability clipped to [0.01, 0.99]; extreme share disclosed",
        "structure invalidation / budget / position / execution stay downstream",
        "artifact is research-only; never generates account actions",
    ),
    validation_status=ValidationStatus.UNVALIDATED.value,
    evidence_basis="ml_readiness_gate",
)
