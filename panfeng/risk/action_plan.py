"""Build the single canonical research-only action plan."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any

from panfeng.contracts import (
    ActionPlan,
    ActionType,
    CandidateClassification,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    SourceGate,
    StructureStage,
)


_LEGACY_TIME = datetime(1970, 1, 1, tzinfo=timezone.utc)


def build_action_plan(
    *,
    action: str,
    classification: str,
    entry_band: tuple[float, float] | None,
    no_chase: bool,
    pressure: float | None,
    invalidation: float | None,
    position_precondition: str,
    evidence_refs: tuple[str, ...],
    blocking_reasons: tuple[str, ...] = (),
    action_plan_id: str | None = None,
    candidate_id: str | None = None,
    account_id: str | None = None,
    decision_status: DecisionStatus | str = DecisionStatus.READY,
    structure_stage: StructureStage | str = StructureStage.UNKNOWN,
    setup_type: SetupType | str = SetupType.UNKNOWN,
    risk_overlay: RiskOverlay | str = RiskOverlay.NONE,
    evidence_status: EvidenceStatus | str = EvidenceStatus.AVAILABLE,
    generated_at: datetime | None = None,
    as_of: datetime | None = None,
    source: str | None = None,
    data_date: str | None = None,
    confidence: float | None = None,
    is_hard_constraint: bool = True,
    current_price: float | None = None,
    chase_forbidden_above: float | None = None,
    sellable_quantity: int = 0,
    locked_quantity: int = 0,
    candidate_classification: str | None = None,
    source_gate: SourceGate | None = None,
    t1_plan: Mapping[str, Mapping[str, Any]] | None = None,
) -> ActionPlan:
    action_type = ActionType(action)
    classification_value = Classification(classification)
    reasons = tuple(dict.fromkeys(blocking_reasons))
    if any(
        value is None for value in (generated_at, as_of, source, data_date, confidence)
    ):
        reasons = tuple(dict.fromkeys(reasons + ("action_plan_provenance_missing",)))
    if action_type in {ActionType.OPEN, ActionType.ADD} and (
        entry_band is None or pressure is None or invalidation is None
    ):
        reasons = tuple(dict.fromkeys(reasons + ("required_action_levels_missing",)))
    # Time-validity gate: a candidate the run classified as anything other than
    # ``today_actionable`` may not become an executable action.  This is the
    # concrete expression of the preopen gate (TODO.md:79) - the main chain must
    # be able to say "no same-day action without same-day evidence".  When the
    # classification is unknown (legacy no-action path) this adds nothing.
    if (
        candidate_classification is not None
        and CandidateClassification(candidate_classification)
        is not CandidateClassification.TODAY_ACTIONABLE
    ):
        reasons = tuple(dict.fromkeys(reasons + ("candidate_not_today_actionable",)))
    executable = (
        not reasons and action_type is not ActionType.NO_ACTION and bool(evidence_refs)
    )
    resolved_id = action_plan_id or (
        f"legacy:{action_type.value}:{classification_value.value}"
    )
    return ActionPlan(
        action_type=action_type,
        classification=classification_value,
        decision_status=DecisionStatus(decision_status),
        structure_stage=StructureStage(structure_stage),
        setup_type=SetupType(setup_type),
        risk_overlay=RiskOverlay(risk_overlay),
        evidence_status=EvidenceStatus(evidence_status),
        generated_at=generated_at or _LEGACY_TIME,
        as_of=as_of or _LEGACY_TIME,
        source=source or "unknown",
        data_date=data_date or "1970-01-01",
        confidence=0.0 if confidence is None else confidence,
        is_hard_constraint=is_hard_constraint,
        evidence_refs=tuple(evidence_refs),
        executable=executable,
        action_plan_id=resolved_id,
        candidate_id=candidate_id,
        account_id=account_id,
        entry_band=entry_band,
        no_chase=no_chase,
        current_price=current_price,
        chase_forbidden_above=chase_forbidden_above,
        pressure=pressure,
        invalidation=invalidation,
        position_precondition=position_precondition,
        sellable_quantity=sellable_quantity,
        locked_quantity=locked_quantity,
        source_gate=source_gate,
        t1_plan=t1_plan,
        reason_codes=reasons,
    )


__all__ = ["ActionPlan", "build_action_plan"]
