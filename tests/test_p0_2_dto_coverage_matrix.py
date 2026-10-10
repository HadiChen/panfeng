"""P0-2 验收 #124/#125：DTO 测试覆盖矩阵补缺。

盘点（8 DTO × 10 维度）发现的缺口集中在此钉住。绝大多数缺口是
「实现已存在于 `contracts.py`、仅缺测试钉住」，本文件逐条补齐：

- ActionPlan：不可变、naive 时间戳、非有限置信度、executable 空证据、
  classification 位混入时效值（TODO:95 对称反例）
- SignalEvidence：naive 时间戳、非法 data_date、非有限置信度、空 ID/证据
- SourceGate：不可变、digest 稳定、naive last_success_at、非法 data_date、空 gate_id
- RiskAssessment：不可变、digest 稳定、naive generated_at、from_dict 错 object_type
- ReviewRecord：不可变、非法 review_date、空 ID
- StrategyCandidate：非有限 action_strength、空 candidate_id
- PositionLot：空 lot_id
- HoldingAccount：空 account_id
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, cast

import pytest

from panfeng.contracts import (
    ActionPlan,
    ActionType,
    CandidateClassification,
    Classification,
    DecisionStatus,
    EvidenceKind,
    EvidenceStatus,
    HoldingAccount,
    PositionLot,
    ReviewRecord,
    RiskAssessment,
    RiskDecisionStatus,
    RiskOverlay,
    SetupType,
    SignalEvidence,
    SourceGate,
    StructureStage,
)

TZ = timezone.utc
GEN_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
AS_OF = datetime(2026, 9, 22, 7, 0, tzinfo=TZ)


def _plan(**overrides: Any) -> ActionPlan:
    fields: dict[str, Any] = dict(
        action_type=ActionType.OPEN,
        classification=Classification.CONFIRMED_ENTRY,
        decision_status=DecisionStatus.READY,
        structure_stage=StructureStage.TREND_RECLAIM,
        setup_type=SetupType.TREND_RECLAIM_VWAP,
        risk_overlay=RiskOverlay.NONE,
        evidence_status=EvidenceStatus.AVAILABLE,
        generated_at=GEN_AT,
        as_of=AS_OF,
        source="hithink",
        data_date="2026-09-22",
        confidence=0.6,
        is_hard_constraint=False,
        evidence_refs=("fact:1",),
        executable=True,
        action_plan_id="plan-1",
        entry_band=(10.0, 10.5),
        pressure=12.0,
        invalidation=9.0,
    )
    fields.update(overrides)
    return ActionPlan(**fields)


def _signal(**overrides: Any) -> SignalEvidence:
    fields: dict[str, Any] = dict(
        evidence_id="ev:1",
        kind=EvidenceKind.STRUCTURE,
        status=EvidenceStatus.AVAILABLE,
        as_of=AS_OF,
        generated_at=GEN_AT,
        source="signal_input",
        data_date="2026-09-22",
        confidence=0.8,
        is_hard_constraint=False,
        evidence_refs=("fact:1",),
    )
    fields.update(overrides)
    return SignalEvidence(**fields)


def _gate(**overrides: Any) -> SourceGate:
    fields: dict[str, Any] = dict(
        gate_id="g:1",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("fact:1",),
    )
    fields.update(overrides)
    return SourceGate(**fields)


def _risk(**overrides: Any) -> RiskAssessment:
    fields: dict[str, Any] = dict(
        status=RiskDecisionStatus.NONE,
        overlay=RiskOverlay.NONE,
        reason_codes=(),
        evidence_families=(),
    )
    fields.update(overrides)
    return RiskAssessment(**fields)


def _review(**overrides: Any) -> ReviewRecord:
    fields: dict[str, Any] = dict(
        review_id="r:1",
        decision_run_id="run:1",
        status="pending",
        reason_codes=("a",),
        version=2,
    )
    fields.update(overrides)
    return ReviewRecord(**fields)


def _lot(**overrides: Any) -> PositionLot:
    fields: dict[str, Any] = dict(
        lot_id="lot:1",
        account_id="acct:1",
        symbol="600000",
        quantity=100,
        price=10.5,
        executed_at=AS_OF,
        strategy_id="trend_reclaim_vwap",
        role="trading",
        reconciliation_source="broker_statement",
        reconciliation_status="reconciled",
    )
    fields.update(overrides)
    return PositionLot(**fields)


def _account(**overrides: Any) -> HoldingAccount:
    fields: dict[str, Any] = dict(
        account_id="acct:1",
        starting_cash=Decimal("100000"),
        cash_available=Decimal("98500.5"),
        cash_reserved=Decimal("1500"),
        total_equity=Decimal("100250.25"),
        risk_budget=Decimal("10000"),
        used_risk_budget=Decimal("3000"),
        snapshot_at=GEN_AT,
        version=3,
        reconciliation_status="reconciled",
    )
    fields.update(overrides)
    return HoldingAccount(**fields)


# ---- ActionPlan ---------------------------------------------------------------


def test_action_plan_is_frozen() -> None:
    plan = _plan()
    with pytest.raises(FrozenInstanceError):
        plan.confidence = 0.9  # type: ignore[misc]


def test_action_plan_rejects_naive_timestamps() -> None:
    with pytest.raises(ValueError):
        _plan(generated_at=datetime(2026, 9, 22, 7, 30))
    with pytest.raises(ValueError):
        _plan(as_of=datetime(2026, 9, 22, 7, 0))


def test_action_plan_rejects_non_finite_confidence() -> None:
    with pytest.raises(ValueError):
        _plan(confidence=float("nan"))
    with pytest.raises(ValueError):
        _plan(confidence=float("inf"))


def test_action_plan_rejects_executable_without_evidence_refs() -> None:
    with pytest.raises(ValueError):
        _plan(evidence_refs=())


def test_action_plan_classification_slot_refuses_time_validity_value() -> None:
    # TODO:95 对称反例：时效值（candidate_classification 词表）装进
    # classification（账户动作词表）位必须被拒。
    with pytest.raises(ValueError):
        _plan(classification="today_actionable")  # type: ignore[arg-type]


# ---- SignalEvidence -----------------------------------------------------------


def test_signal_evidence_rejects_naive_timestamps() -> None:
    with pytest.raises(ValueError):
        _signal(as_of=datetime(2026, 9, 22, 7, 0))
    with pytest.raises(ValueError):
        _signal(generated_at=datetime(2026, 9, 22, 7, 30))


def test_signal_evidence_rejects_bad_data_date() -> None:
    with pytest.raises(ValueError):
        _signal(data_date="09/22/2026")


def test_signal_evidence_rejects_non_finite_confidence() -> None:
    with pytest.raises(ValueError):
        _signal(confidence=float("nan"))
    with pytest.raises(ValueError):
        _signal(confidence=float("inf"))


def test_signal_evidence_rejects_empty_identity_and_refs() -> None:
    with pytest.raises(ValueError):
        _signal(evidence_id="")
    with pytest.raises(ValueError):
        _signal(evidence_id="   ")
    with pytest.raises(ValueError):
        _signal(evidence_refs=())


# ---- SourceGate ---------------------------------------------------------------


def test_source_gate_is_frozen_and_digest_stable() -> None:
    gate = _gate()
    with pytest.raises(FrozenInstanceError):
        gate.status = EvidenceStatus.UNAVAILABLE  # type: ignore[misc]
    restored = SourceGate.from_dict(gate.to_dict())
    assert restored == gate
    assert restored.digest() == gate.digest()


def test_source_gate_rejects_naive_last_success_at() -> None:
    with pytest.raises(ValueError):
        _gate(last_success_at=datetime(2026, 9, 22, 7, 0))


def test_source_gate_rejects_bad_data_date_and_empty_gate_id() -> None:
    with pytest.raises(ValueError):
        _gate(data_date="09/22/2026")
    with pytest.raises(ValueError):
        _gate(gate_id="")
    with pytest.raises(ValueError):
        _gate(gate_id="   ")


# ---- RiskAssessment -----------------------------------------------------------


def test_risk_assessment_is_frozen_and_digest_stable() -> None:
    risk = _risk()
    with pytest.raises(FrozenInstanceError):
        risk.status = RiskDecisionStatus.VETO  # type: ignore[misc]
    restored = RiskAssessment.from_dict(cast(dict[str, Any], risk.to_dict()))
    assert restored == risk
    assert restored.digest() == risk.digest()


def test_risk_assessment_rejects_naive_generated_at_and_bad_object_type() -> None:
    with pytest.raises(ValueError):
        _risk(generated_at=datetime(2026, 9, 22, 7, 30))
    payload = cast(dict[str, Any], _risk().to_dict()) | {"object_type": "wrong"}
    with pytest.raises(ValueError):
        RiskAssessment.from_dict(payload)


# ---- ReviewRecord -------------------------------------------------------------


def test_review_record_is_frozen() -> None:
    rec = _review()
    with pytest.raises(FrozenInstanceError):
        rec.status = "completed"  # type: ignore[misc]


def test_review_record_rejects_bad_review_date() -> None:
    with pytest.raises(ValueError):
        _review(review_date="09/23/2026")


def test_review_record_rejects_empty_ids() -> None:
    with pytest.raises(ValueError):
        _review(review_id="")
    with pytest.raises(ValueError):
        _review(decision_run_id="   ")


# ---- StrategyCandidate / PositionLot / HoldingAccount -------------------------


def test_strategy_candidate_rejects_non_finite_action_strength() -> None:
    from panfeng.contracts import StrategyCandidate

    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c:1",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1.0.0",
            signal_stage=StructureStage.TREND_RECLAIM,
            candidate_classification=CandidateClassification.TOMORROW_CONFIRM,
            setup={"setup_type": "s"},
            evidence_refs=("fact:1",),
            trade_date="2026-09-22",
            generated_at=GEN_AT,
            action_strength=float("nan"),
        )
    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="c:1",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1.0.0",
            signal_stage=StructureStage.TREND_RECLAIM,
            candidate_classification=CandidateClassification.TOMORROW_CONFIRM,
            setup={"setup_type": "s"},
            evidence_refs=("fact:1",),
            trade_date="2026-09-22",
            generated_at=GEN_AT,
            action_strength=float("inf"),
        )


def test_strategy_candidate_rejects_blank_candidate_id() -> None:
    from panfeng.contracts import StrategyCandidate

    with pytest.raises(ValueError):
        StrategyCandidate(
            candidate_id="   ",
            symbol="600000.SH",
            strategy_id="s",
            strategy_version="1.0.0",
            signal_stage=StructureStage.TREND_RECLAIM,
            candidate_classification=CandidateClassification.TOMORROW_CONFIRM,
            setup={"setup_type": "s"},
            evidence_refs=("fact:1",),
            trade_date="2026-09-22",
            generated_at=GEN_AT,
        )


def test_position_lot_rejects_blank_lot_id() -> None:
    with pytest.raises(ValueError):
        _lot(lot_id="")
    with pytest.raises(ValueError):
        _lot(lot_id="   ")


def test_holding_account_rejects_blank_account_id() -> None:
    with pytest.raises(ValueError):
        _account(account_id="")
    with pytest.raises(ValueError):
        _account(account_id="   ")
