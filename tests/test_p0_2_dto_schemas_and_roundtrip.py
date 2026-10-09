"""P0-2 验收 #124/#125：规范 DTO 的构造/不可变/JSON 往返/JSON Schema/反例。

覆盖 `signal_evidence` / `source_gate` / `risk_overlay`(`RiskAssessment`) /
`review_record` 四个已在 `panfeng.contracts` 落地的规范 DTO（与现有
`tests/test_p0_2_strategy_candidate.py` 互补）。`strategy_candidate` 另见其专属测试。

反例覆盖（#125）：非法枚举、跨字段规则（generated_at<as_of、置信度越界、
research_only 必须为真、风险否决须配 risk_veto 覆盖、review status 闭集、version 须整数）。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from panfeng.contracts import (
    EvidenceKind,
    EvidenceStatus,
    RiskAssessment,
    RiskDecisionStatus,
    RiskOverlay,
    ReviewRecord,
    SignalEvidence,
    SourceGate,
    action_plan_json_schema,
    review_record_json_schema,
    risk_assessment_json_schema,
    signal_evidence_json_schema,
    source_gate_json_schema,
)

TZ = timezone.utc
AS_OF = datetime(2026, 9, 22, 7, 0, tzinfo=TZ)
GEN_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)


def _evidence() -> SignalEvidence:
    return SignalEvidence(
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


def _gate() -> SourceGate:
    return SourceGate(
        gate_id="g:1",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("fact:1",),
    )


def _risk() -> RiskAssessment:
    return RiskAssessment(
        status=RiskDecisionStatus.NONE,
        overlay=RiskOverlay.NONE,
        reason_codes=(),
        evidence_families=(),
    )


def _review() -> ReviewRecord:
    return ReviewRecord(
        review_id="r:1",
        decision_run_id="run:1",
        status="pending",
        reason_codes=("a",),
        candidate_id="c:1",
        action_plan_id="ap:1",
        review_date="2026-09-23",
        expected_path={"exit": "invalidation_breach"},
        actual_path={"exit": "target"},
        miss_reason="late_fill",
        data_issue="stale_close",
        strategy_issue=None,
        execution_issue="slippage",
        lessons=("recheck_ma5",),
        bundle_summary={"report_id": "run:1"},
        market_source_refs=("src:close",),
        period="t+1",
    )


# ---- SignalEvidence ----------------------------------------------------------


def test_signal_evidence_round_trip_and_immutable() -> None:
    ev = _evidence()
    assert ev.object_type == "signal_evidence"
    restored = SignalEvidence.from_dict(ev.to_dict())
    assert restored == ev
    assert restored.digest() == ev.digest()
    with pytest.raises(Exception):
        ev.evidence_id = "x"  # type: ignore[misc]


def test_signal_evidence_schema_well_formed() -> None:
    schema = signal_evidence_json_schema()
    assert schema["properties"]["object_type"] == {"const": "signal_evidence"}
    assert "object_type" in schema["required"]
    assert schema["additionalProperties"] is False


def test_signal_evidence_counterexamples() -> None:
    with pytest.raises(ValueError):  # 非法枚举
        SignalEvidence(
            evidence_id="e",
            kind="not_kind",  # type: ignore[arg-type]
            status=EvidenceStatus.AVAILABLE,
            as_of=AS_OF,
            generated_at=GEN_AT,
            source="s",
            data_date="2026-09-22",
            confidence=0.5,
            is_hard_constraint=False,
            evidence_refs=("f",),
        )
    with pytest.raises(ValueError):  # generated_at < as_of
        SignalEvidence(
            evidence_id="e",
            kind=EvidenceKind.STRUCTURE,
            status=EvidenceStatus.AVAILABLE,
            as_of=GEN_AT,
            generated_at=AS_OF,
            source="s",
            data_date="2026-09-22",
            confidence=0.5,
            is_hard_constraint=False,
            evidence_refs=("f",),
        )
    with pytest.raises(ValueError):  # 置信度越界
        SignalEvidence(
            evidence_id="e",
            kind=EvidenceKind.STRUCTURE,
            status=EvidenceStatus.AVAILABLE,
            as_of=AS_OF,
            generated_at=GEN_AT,
            source="s",
            data_date="2026-09-22",
            confidence=1.5,
            is_hard_constraint=False,
            evidence_refs=("f",),
        )
    with pytest.raises(ValueError):  # research_only 必须为真
        SignalEvidence(
            evidence_id="e",
            kind=EvidenceKind.STRUCTURE,
            status=EvidenceStatus.AVAILABLE,
            as_of=AS_OF,
            generated_at=GEN_AT,
            source="s",
            data_date="2026-09-22",
            confidence=0.5,
            is_hard_constraint=False,
            evidence_refs=("f",),
            research_only=False,
        )


# ---- SourceGate --------------------------------------------------------------


def test_source_gate_round_trip() -> None:
    gate = _gate()
    assert gate.object_type == "source_gate"
    restored = SourceGate.from_dict(gate.to_dict())
    assert restored == gate


def test_source_gate_schema_and_counterexamples() -> None:
    schema = source_gate_json_schema()
    assert "gate_id" in schema["required"]
    assert schema["additionalProperties"] is False
    with pytest.raises(ValueError):  # 缺必填
        SourceGate.from_dict({"gate_id": "g"})
    with pytest.raises(ValueError):  # 非法 status 枚举
        SourceGate(
            gate_id="g",
            status="not_status",  # type: ignore[arg-type]
            reason="r",
            evidence_refs=("f",),
        )


# ---- RiskAssessment ----------------------------------------------------------


def test_risk_assessment_round_trip() -> None:
    risk = _risk()
    assert risk.object_type == "risk_overlay"
    restored = RiskAssessment.from_dict(risk.to_dict())
    assert restored == risk


def test_risk_assessment_schema_and_counterexamples() -> None:
    schema = risk_assessment_json_schema()
    assert schema["properties"]["object_type"] == {"const": "risk_overlay"}
    # 否决状态须配 risk_veto 覆盖
    with pytest.raises(ValueError):
        RiskAssessment(
            status=RiskDecisionStatus.VETO,
            overlay=RiskOverlay.NONE,
            reason_codes=("veto",),
            evidence_families=(),
        )
    # hard_veto 须与 veto 状态一致
    with pytest.raises(ValueError):
        RiskAssessment(
            status=RiskDecisionStatus.NONE,
            overlay=RiskOverlay.NONE,
            reason_codes=(),
            evidence_families=(),
            hard_veto=True,
        )


# ---- ReviewRecord ------------------------------------------------------------


def test_review_record_round_trip_full_fields() -> None:
    rec = _review()
    assert rec.object_type == "review_record"
    restored = ReviewRecord.from_dict(rec.to_dict())
    assert restored == rec
    assert restored.digest() == rec.digest()
    # 新字段全部往返
    assert restored.candidate_id == "c:1"
    assert restored.action_plan_id == "ap:1"
    assert restored.lessons == ("recheck_ma5",)
    assert restored.market_source_refs == ("src:close",)
    assert restored.version == 2


def test_review_record_pending_minimal_omits_optional() -> None:
    rec = ReviewRecord(review_id="r", decision_run_id="run", status="pending")
    payload = rec.to_dict()
    assert payload["version"] == 2
    assert "candidate_id" not in payload
    assert "outcome" not in payload
    assert "expected_path" not in payload


def test_review_record_schema_and_counterexamples() -> None:
    schema = review_record_json_schema()
    assert "review_id" in schema["required"]
    assert schema["properties"]["status"]["enum"] == [
        "pending",
        "blocked",
        "completed",
    ]
    with pytest.raises(ValueError):  # 非法 status
        ReviewRecord(review_id="r", decision_run_id="d", status="weird")
    with pytest.raises(ValueError):  # 缺必填
        ReviewRecord.from_dict({"review_id": "r"})
    with pytest.raises(ValueError):  # version 须整数
        ReviewRecord(
            review_id="r",
            decision_run_id="d",
            status="pending",
            version="2",  # type: ignore[arg-type]
        )


def test_all_schemas_present_and_closed() -> None:
    # 每个已落地 DTO 都应有 draft-2020-12 schema 且禁止额外属性
    for schema in (
        action_plan_json_schema(),
        signal_evidence_json_schema(),
        source_gate_json_schema(),
        risk_assessment_json_schema(),
        review_record_json_schema(),
    ):
        assert schema["$schema"].endswith("draft/2020-12/schema")
        assert schema["additionalProperties"] is False
