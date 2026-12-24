from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, cast

import pytest

from panfeng.contracts import (
    CANONICAL_OBJECT_TYPES,
    ActionDirective,
    ActionType,
    Classification,
    ConflictClassification,
    CandidateClassification,
    DecisionStatus,
    EvidenceKind,
    EvidenceStatus,
    SignalEvidence,
    RiskOverlay,
    RiskAssessment,
    RiskDecisionStatus,
    SetupType,
    SourceGate,
    StructureStage,
    validate_action_combination,
)


UTC = timezone.utc


def test_canonical_object_types_and_enums_are_stable():
    assert dict(CANONICAL_OBJECT_TYPES) == {
        "research_thesis": "research_thesis",
        "sector_view": "sector_view",
        "strategy_candidate": "strategy_candidate",
        "signal_evidence": "signal_evidence",
        "holding_account": "holding_account",
        "position_lot": "position_lot",
        "risk_overlay": "risk_overlay",
        "action_plan": "action_plan",
        "review_record": "review_record",
    }
    assert tuple(item.value for item in DecisionStatus) == (
        "ready",
        "partial",
        "blocked",
    )
    assert tuple(item.value for item in StructureStage) == (
        "downtrend",
        "base_building",
        "compression_turn",
        "prelaunch_turn",
        "trend_reclaim",
        "trend_pullback",
        "trend_extension",
        "breakdown",
        "unknown",
    )
    assert tuple(item.value for item in SetupType) == (
        "reversal_starter",
        "ma_pullback_confirm",
        "ma20_support_reclaim",
        "trend_reclaim_vwap",
        "breakout_follow",
        "range_pullback",
        "temporary_exit_watch",
        "watch_or_reject",
        "unknown",
    )
    assert tuple(item.value for item in RiskOverlay) == (
        "none",
        "acceleration_risk",
        "divergence_warning",
        "distribution_warning",
        "risk_veto",
        "unknown",
    )
    assert tuple(item.value for item in ActionType) == (
        "open",
        "add",
        "hold",
        "reduce",
        "temporary_exit_watch",
        "positive_t",
        "inverse_t",
        "exit",
        "no_action",
    )
    assert tuple(item.value for item in Classification) == (
        "starter_only",
        "confirmed_entry",
        "hold_manage",
        "temporary_exit_watch",
        "reject",
        "watch_only",
    )
    assert tuple(item.value for item in CandidateClassification) == (
        "today_actionable",
        "tomorrow_confirm",
        "watch_only",
        "reject",
    )
    assert tuple(item.value for item in ConflictClassification) == (
        "data_integrity",
        "hard_invalidation",
        "exit",
        "risk_veto",
        "hold_manage",
        "confirmed_entry",
        "starter_only",
        "watch_only",
    )
    assert tuple(item.value for item in RiskDecisionStatus) == (
        "none",
        "downgrade",
        "veto",
    )
    assert tuple(item.value for item in EvidenceStatus) == (
        "available",
        "stale",
        "single_source",
        "diverged",
        "conflict",
        "unavailable",
        "unknown",
    )


def test_signal_evidence_requires_valid_provenance_and_preserves_unknown():
    evidence = SignalEvidence(
        evidence_id="sector-breadth-1",
        kind=EvidenceKind.SECTOR,
        status=EvidenceStatus.UNKNOWN,
        as_of=datetime(2026, 9, 2, 9, 30, tzinfo=UTC),
        generated_at=datetime(2026, 9, 2, 9, 35, tzinfo=UTC),
        source=" hithink ",
        data_date="2026-09-02",
        confidence=0.65,
        is_hard_constraint=False,
        evidence_refs=("raw:sector:2026-09-02",),
    )

    payload = evidence.to_dict()

    assert payload["object_type"] == "signal_evidence"
    assert payload["status"] == "unknown"
    assert payload["source"] == "hithink"
    assert payload["data_date"] == "2026-09-02"
    assert payload["research_only"] is True


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("as_of", datetime(2026, 9, 2, 9, 30), "timezone-aware"),
        ("generated_at", datetime(2026, 9, 2, 9, 35), "timezone-aware"),
        ("source", "   ", "source must be a non-empty string"),
        ("data_date", "2026/09/02", "data_date must be an ISO date"),
        ("confidence", 1.2, "confidence must be between 0 and 1"),
        ("confidence", math.nan, "confidence must be finite"),
        ("confidence", math.inf, "confidence must be finite"),
        ("evidence_refs", ("",), "evidence_refs must contain non-empty strings"),
        ("research_only", False, "research_only must remain true"),
    ],
)
def test_signal_evidence_rejects_invalid_metadata(field, value, message):
    kwargs: dict[str, Any] = {
        "evidence_id": "evidence-1",
        "kind": "market",
        "status": EvidenceStatus.AVAILABLE,
        "as_of": datetime(2026, 9, 2, 9, 30, tzinfo=UTC),
        "generated_at": datetime(2026, 9, 2, 9, 35, tzinfo=UTC),
        "source": "hithink",
        "data_date": "2026-09-02",
        "confidence": 0.8,
        "is_hard_constraint": True,
        "evidence_refs": ("raw:market:2026-09-02",),
        "research_only": True,
    }
    kwargs[field] = value

    with pytest.raises(ValueError, match=message):
        SignalEvidence(**kwargs)


def test_source_gate_uses_canonical_evidence_status():
    gate = SourceGate(
        gate_id="gate-sector-2026-09-02",
        status=EvidenceStatus.SINGLE_SOURCE,
        reason="sector breadth is only available from one provider",
        evidence_refs=("evidence:sector-breadth-1",),
        reason_codes=("sector_single_source",),
        source_identity=("hithink:index.history",),
        last_success_at=datetime(2026, 9, 2, 9, 20, tzinfo=UTC),
        data_date="2026-09-02",
        adjustment_mode="none",
        error_refs=("error:sector-secondary-missing",),
    )

    assert gate.to_dict() == {
        "gate_id": "gate-sector-2026-09-02",
        "status": "single_source",
        "reason": "sector breadth is only available from one provider",
        "evidence_refs": ["evidence:sector-breadth-1"],
        "reason_codes": ["sector_single_source"],
        "source_identity": ["hithink:index.history"],
        "last_success_at": "2026-09-02T09:20:00+00:00",
        "data_date": "2026-09-02",
        "adjustment_mode": "none",
        "error_refs": ["error:sector-secondary-missing"],
    }


def test_risk_assessment_preserves_source_gate_and_action_transition():
    gate = SourceGate(
        gate_id="risk-gate-1",
        status=EvidenceStatus.AVAILABLE,
        reason="sources available",
        evidence_refs=("evidence:source",),
    )
    assessment = RiskAssessment(
        status=RiskDecisionStatus.DOWNGRADE,
        overlay=RiskOverlay.DIVERGENCE_WARNING,
        reason_codes=("momentum_failure",),
        evidence_families=("momentum",),
        evidence_refs=("evidence:macd",),
        generated_at=datetime(2026, 9, 2, 9, 35, tzinfo=UTC),
        source_gate=gate,
        action_before=ActionType.ADD,
        action_after=ActionType.HOLD,
    )

    payload = assessment.to_dict()
    source_gate = cast(dict[str, object], payload["source_gate"])
    assert payload["object_type"] == "risk_overlay"
    assert payload["generated_at"] == "2026-09-02T09:35:00+00:00"
    assert source_gate["gate_id"] == "risk-gate-1"
    assert payload["action_before"] == "add"
    assert payload["action_after"] == "hold"


def test_risk_assessment_rejects_veto_overlay_without_veto_status():
    with pytest.raises(ValueError, match="risk_veto overlay requires veto status"):
        RiskAssessment(
            status=RiskDecisionStatus.DOWNGRADE,
            overlay=RiskOverlay.RISK_VETO,
            reason_codes=("source_conflict",),
            evidence_families=("risk",),
            hard_veto=False,
        )


def test_automation_package_preserves_existing_public_exports():
    from panfeng import automation

    assert set(automation.__all__) == {
        "AutomationConfig",
        "load_automation_config",
        "MinimalV2PipelineResult",
        "run_minimal_v2_pipeline",
    }


def test_validate_action_combination_requires_one_canonical_action():
    assert validate_action_combination((ActionType.OPEN,)) is ActionType.OPEN

    with pytest.raises(ValueError, match="single canonical action"):
        validate_action_combination((ActionType.OPEN, ActionType.EXIT))


def test_action_directive_rejects_invalid_classification_and_execution_gates():
    directive = ActionDirective(
        action_type=ActionType.OPEN,
        classification=Classification.STARTER_ONLY,
        decision_status=DecisionStatus.READY,
        structure_stage=StructureStage.PRELAUNCH_TURN,
        setup_type=SetupType.REVERSAL_STARTER,
        risk_overlay=RiskOverlay.NONE,
        evidence_status=EvidenceStatus.AVAILABLE,
        generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
        as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
        source="eastmoney",
        data_date="2026-09-02",
        confidence=0.72,
        is_hard_constraint=True,
        evidence_refs=("evidence:entry-1",),
        executable=True,
        action_plan_id="action:starter-valid",
        entry_band=(10.0, 10.5),
        pressure=11.0,
        invalidation=9.5,
    )

    payload = directive.to_dict()

    assert payload["classification"] == "starter_only"
    assert payload["action_type"] == "open"
    assert payload["executable"] is True

    with pytest.raises(
        ValueError, match="classification watch_only cannot emit action open"
    ):
        ActionDirective(
            action_type=ActionType.OPEN,
            classification=Classification.WATCH_ONLY,
            decision_status=DecisionStatus.READY,
            structure_stage=StructureStage.UNKNOWN,
            setup_type=SetupType.UNKNOWN,
            risk_overlay=RiskOverlay.NONE,
            evidence_status=EvidenceStatus.AVAILABLE,
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            source="eastmoney",
            data_date="2026-09-02",
            confidence=0.72,
            is_hard_constraint=True,
            evidence_refs=("evidence:entry-1",),
            executable=False,
        )

    with pytest.raises(
        ValueError, match="blocked decision status cannot emit executable action"
    ):
        ActionDirective(
            action_type=ActionType.OPEN,
            classification=Classification.STARTER_ONLY,
            decision_status=DecisionStatus.BLOCKED,
            structure_stage=StructureStage.PRELAUNCH_TURN,
            setup_type=SetupType.REVERSAL_STARTER,
            risk_overlay=RiskOverlay.NONE,
            evidence_status=EvidenceStatus.AVAILABLE,
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            source="eastmoney",
            data_date="2026-09-02",
            confidence=0.72,
            is_hard_constraint=True,
            evidence_refs=("evidence:entry-1",),
            executable=True,
            action_plan_id="action:starter-blocked",
            entry_band=(10.0, 10.5),
            pressure=11.0,
            invalidation=9.5,
        )

    with pytest.raises(
        ValueError, match="evidence status unknown cannot emit executable action"
    ):
        ActionDirective(
            action_type=ActionType.OPEN,
            classification=Classification.STARTER_ONLY,
            decision_status=DecisionStatus.READY,
            structure_stage=StructureStage.PRELAUNCH_TURN,
            setup_type=SetupType.REVERSAL_STARTER,
            risk_overlay=RiskOverlay.NONE,
            evidence_status=EvidenceStatus.UNKNOWN,
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            source="eastmoney",
            data_date="2026-09-02",
            confidence=0.72,
            is_hard_constraint=True,
            evidence_refs=("evidence:entry-1",),
            executable=True,
            action_plan_id="action:starter-unknown",
            entry_band=(10.0, 10.5),
            pressure=11.0,
            invalidation=9.5,
        )

    with pytest.raises(ValueError, match="risk_veto cannot emit executable action"):
        ActionDirective(
            action_type=ActionType.OPEN,
            classification=Classification.STARTER_ONLY,
            decision_status=DecisionStatus.READY,
            structure_stage=StructureStage.PRELAUNCH_TURN,
            setup_type=SetupType.REVERSAL_STARTER,
            risk_overlay=RiskOverlay.RISK_VETO,
            evidence_status=EvidenceStatus.AVAILABLE,
            generated_at=datetime(2026, 9, 2, 15, 0, tzinfo=UTC),
            as_of=datetime(2026, 9, 2, 14, 55, tzinfo=UTC),
            source="eastmoney",
            data_date="2026-09-02",
            confidence=0.72,
            is_hard_constraint=True,
            evidence_refs=("evidence:entry-1",),
            executable=True,
            action_plan_id="action:starter-veto",
            entry_band=(10.0, 10.5),
            pressure=11.0,
            invalidation=9.5,
        )
