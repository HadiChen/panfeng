from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any

import pytest

from panfeng.contracts import (
    CANONICAL_OBJECT_TYPES,
    ActionDirective,
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    SignalEvidence,
    RiskOverlay,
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
        kind="sector",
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
    )

    assert gate.to_dict() == {
        "gate_id": "gate-sector-2026-09-02",
        "status": "single_source",
        "reason": "sector breadth is only available from one provider",
        "evidence_refs": ["evidence:sector-breadth-1"],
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
        )
