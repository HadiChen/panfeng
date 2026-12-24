"""P0-2 验收 #124/#125：规范 DTO 的构造/不可变/JSON 往返/JSON Schema/反例。

覆盖 `signal_evidence` / `source_gate` / `risk_overlay`(`RiskAssessment`) /
`review_record` / `position_lot` 五个已在 `panfeng.contracts` 落地的规范 DTO
（与现有 `tests/test_p0_2_strategy_candidate.py` 互补）。`strategy_candidate`
另见其专属测试。

反例覆盖（#125）：非法枚举、跨字段规则（generated_at<as_of、置信度越界、
research_only 必须为真、风险否决须配 risk_veto 覆盖、review status 闭集、
version 须整数、lot 数量须正、时间戳须带时区）。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

import pytest

from panfeng.contracts import (
    ActionPlan,
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceKind,
    EvidenceStatus,
    HoldingAccount,
    PositionLot,
    RiskAssessment,
    RiskDecisionStatus,
    RiskOverlay,
    ReviewRecord,
    SetupType,
    SignalEvidence,
    SourceGate,
    StructureStage,
    action_plan_json_schema,
    holding_account_json_schema,
    position_lot_json_schema,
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


# ---- PositionLot -------------------------------------------------------------


def _lot() -> PositionLot:
    return PositionLot(
        lot_id="lot:1",
        account_id="acct:1",
        symbol="600000",
        quantity=100,
        price=10.5,
        executed_at=datetime(2026, 9, 21, 7, 0, tzinfo=TZ),
        strategy_id="trend_reclaim_vwap",
        role="trading",
        reconciliation_source="broker_statement",
        reconciliation_status="reconciled",
        available_on="2026-09-22",
        opened_quantity=100,
        transaction_id="tx:1",
        source_action_id="ap:1",
        cost_basis=10.55,
        evidence_refs=("fact:fill:1",),
    )


def test_position_lot_round_trip_full_fields() -> None:
    lot = _lot()
    assert lot.object_type == "position_lot"
    restored = PositionLot.from_dict(lot.to_dict())
    assert restored == lot
    assert restored.digest() == lot.digest()
    assert restored.executed_at == lot.executed_at
    assert restored.cost_basis == 10.55
    assert restored.evidence_refs == ("fact:fill:1",)
    with pytest.raises(Exception):
        lot.quantity = 0  # type: ignore[misc]


def test_position_lot_minimal_omits_optional() -> None:
    lot = PositionLot(
        lot_id="lot:2",
        account_id="acct:1",
        symbol="000001",
        quantity=200,
        price=12.0,
        executed_at=AS_OF,
        strategy_id="ma_pullback_confirm",
        role="core",
        reconciliation_source="manual_import",
        reconciliation_status="pending",
    )
    payload = lot.to_dict()
    assert payload["version"] == 2
    assert "available_on" not in payload
    assert "cost_basis" not in payload
    assert "transaction_id" not in payload
    assert "evidence_refs" not in payload
    restored = PositionLot.from_dict(payload)
    assert restored == lot


def test_position_lot_schema_well_formed() -> None:
    schema = position_lot_json_schema()
    assert schema["properties"]["object_type"] == {"const": "position_lot"}
    assert "lot_id" in schema["required"]
    assert schema["additionalProperties"] is False
    assert schema["properties"]["reconciliation_status"]["enum"] == [
        "pending",
        "reconciled",
        "mismatch",
        "unknown",
    ]


def test_position_lot_counterexamples() -> None:
    base: dict[str, Any] = dict(
        lot_id="lot:x",
        account_id="acct:1",
        symbol="600000",
        quantity=100,
        price=10.5,
        executed_at=AS_OF,
        strategy_id="s",
        role="trading",
        reconciliation_source="broker",
        reconciliation_status="reconciled",
    )
    with pytest.raises(ValueError):  # quantity 必须为正
        PositionLot(**{**base, "quantity": 0})
    with pytest.raises(ValueError):  # quantity 必须整数
        PositionLot(**{**base, "quantity": 100.5})
    with pytest.raises(
        ValueError
    ):  # 非法 role（批次 32 起词表为 ledger 长形式，"tactical" 是第三套词表的残留值）
        PositionLot(**{**base, "role": "tactical"})
    with pytest.raises(ValueError):  # 非法对账状态
        PositionLot(**{**base, "reconciliation_status": "mismatched"})
    with pytest.raises(ValueError):  # 非法 status
        PositionLot(**{**base, "status": "frozen"})
    with pytest.raises(ValueError):  # 非法 horizon
        PositionLot(**{**base, "holding_horizon": "day_trade"})
    with pytest.raises(ValueError):  # naive 时间戳
        PositionLot(**{**base, "executed_at": datetime(2026, 9, 21, 7, 0)})
    with pytest.raises(ValueError):  # available_on 非 ISO date
        PositionLot(**{**base, "available_on": "09/22/2026"})
    with pytest.raises(ValueError):  # price 非有限
        PositionLot(**{**base, "price": float("nan")})
    with pytest.raises(ValueError):  # opened_quantity 负数
        PositionLot(**{**base, "opened_quantity": -1})
    with pytest.raises(ValueError):  # version 须整数
        PositionLot(**{**base, "version": "2"})
    with pytest.raises(ValueError):  # 缺必填
        PositionLot.from_dict({"object_type": "position_lot", "lot_id": "l"})


# ---- ActionPlan 可选键（TODO:114：source_gate / t1_plan）----------------------


def _plan() -> ActionPlan:
    return ActionPlan(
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
        action_plan_id="plan-1",
        candidate_id="cand-1",
        account_id="acct:1",
        entry_band=(10.0, 10.5),
        pressure=12.0,
        invalidation=9.0,
        executable=True,
    )


def test_action_plan_without_optional_keys_is_byte_compatible() -> None:
    plan = _plan()
    payload = plan.to_dict()
    # 不带新字段时序列化产物与历史版本逐字节一致（不改变产物约束）
    assert "source_gate" not in payload
    assert "t1_plan" not in payload
    restored = ActionPlan.from_dict(payload)
    assert restored == plan
    # 旧产物 dict（无新键）仍可反序列化
    legacy = dict(payload)
    assert ActionPlan.from_dict(legacy) == plan


def test_action_plan_with_optional_keys_round_trips() -> None:
    base = _plan()
    gate = _gate()
    t1 = {
        "buy_confirm": {
            "trigger": "open above 10.2",
            "wait": "no volume",
            "cancel": "gap down",
            "invalidation": "break 9.8",
            "becomes_sellable": "2026-09-23",
        }
    }
    plan = ActionPlan(
        action_type=base.action_type,
        classification=base.classification,
        decision_status=base.decision_status,
        structure_stage=base.structure_stage,
        setup_type=base.setup_type,
        risk_overlay=base.risk_overlay,
        evidence_status=base.evidence_status,
        generated_at=base.generated_at,
        as_of=base.as_of,
        source=base.source,
        data_date=base.data_date,
        confidence=base.confidence,
        is_hard_constraint=base.is_hard_constraint,
        evidence_refs=base.evidence_refs,
        executable=base.executable,
        action_plan_id=base.action_plan_id,
        candidate_id=base.candidate_id,
        account_id=base.account_id,
        entry_band=base.entry_band,
        pressure=base.pressure,
        invalidation=base.invalidation,
        source_gate=gate,
        t1_plan=t1,
    )
    payload = plan.to_dict()
    assert payload["source_gate"] == gate.to_dict()
    assert payload["t1_plan"] == t1
    restored = ActionPlan.from_dict(payload)
    assert restored == plan
    assert restored.digest() == plan.digest()
    assert restored.source_gate is not None and restored.source_gate.gate_id == "g:1"


def test_action_plan_optional_key_counterexamples() -> None:
    base = _plan()
    init_fields = {
        f: getattr(base, f) for f in base.__dataclass_fields__ if f != "object_type"
    }

    def variant(**overrides: Any) -> ActionPlan:
        return ActionPlan(**{**init_fields, **overrides})

    with pytest.raises(ValueError):  # source_gate 必须是 SourceGate 或 None
        variant(source_gate={"gate_id": "g"})
    with pytest.raises(ValueError):  # t1_plan 须为 mapping
        variant(t1_plan="tomorrow")
    with pytest.raises(ValueError):  # t1_plan 键须非空字符串
        variant(t1_plan={"": {"trigger": "x"}})
    with pytest.raises(ValueError):  # t1_plan 场景须为 mapping
        variant(t1_plan={"buy_confirm": "no"})
    # 未知键仍拒绝
    payload = base.to_dict() | {"forged": True}
    with pytest.raises(ValueError):
        ActionPlan.from_dict(payload)


def test_action_plan_schema_optional_keys() -> None:
    schema = action_plan_json_schema()
    assert "source_gate" in schema["properties"]
    assert "t1_plan" in schema["properties"]
    # 可选键不得进入 required（历史产物兼容）
    assert "source_gate" not in schema["required"]
    assert "t1_plan" not in schema["required"]


# ---- HoldingAccount（自 portfolio 层迁移的规范 DTO）--------------------------


def _account() -> HoldingAccount:
    return HoldingAccount(
        account_id="acct:1",
        starting_cash=Decimal("100000"),
        cash_available=Decimal("98500.5"),
        cash_reserved=Decimal("1500"),
        total_equity=Decimal("100250.25"),
        risk_budget=Decimal("10000"),
        used_risk_budget=Decimal("3000"),
        snapshot_at=datetime(2026, 9, 22, 7, 0, tzinfo=TZ),
        version=3,
        reconciliation_status="reconciled",
    )


def test_holding_account_round_trip_and_byte_compatible_to_dict() -> None:
    account = _account()
    payload = account.to_dict()
    # 与迁移前 portfolio 版逐字节一致（content_hash 是持久化比对键）
    assert payload == {
        "account_id": "acct:1",
        "starting_cash": "100000",
        "cash_available": "98500.5",
        "cash_reserved": "1500",
        "total_equity": "100250.25",
        "risk_budget": "10000",
        "total_risk_budget": "10000",
        "used_risk_budget": "3000",
        "peak_equity": "100250.25",
        "snapshot_at": "2026-09-22T07:00:00+00:00",
        "version": 3,
        "reconciliation_status": "reconciled",
    }
    restored = HoldingAccount.from_dict(payload)
    assert restored == account
    assert restored.digest() == account.digest()
    with pytest.raises(Exception):
        account.cash_available = Decimal("0")  # type: ignore[misc]


def test_holding_account_schema_and_counterexamples() -> None:
    schema = holding_account_json_schema()
    assert schema["properties"]["reconciliation_status"]["enum"] == [
        "pending",
        "reconciled",
        "mismatch",
        "unknown",
    ]
    assert schema["additionalProperties"] is False
    base = _account()
    fields = {f: getattr(base, f) for f in base.__dataclass_fields__}

    def variant(**overrides: Any) -> HoldingAccount:
        return HoldingAccount(**{**fields, **overrides})  # type: ignore[arg-type]

    with pytest.raises(ValueError):  # 金额非负
        variant(cash_available=Decimal("-1"))
    with pytest.raises(ValueError):  # reserved 不得超过 available
        variant(cash_reserved=Decimal("99999"))
    with pytest.raises(ValueError):  # total_risk_budget 非负
        variant(total_risk_budget=Decimal("-1"))
    with pytest.raises(ValueError):  # peak_equity 不得低于当前权益
        variant(peak_equity=Decimal("1"))
    with pytest.raises(ValueError):  # 金额拒绝 float（精确数量域）
        variant(starting_cash=100000.5)
    with pytest.raises(ValueError):  # 金额须有限
        variant(total_equity=Decimal("NaN"))
    with pytest.raises(ValueError):  # snapshot_at 须带时区
        variant(snapshot_at=datetime(2026, 9, 22, 7, 0))
    with pytest.raises(ValueError):  # version 须正整数
        variant(version=0)
    with pytest.raises(ValueError):  # 对账状态闭集
        variant(reconciliation_status="reconciled_maybe")
    with pytest.raises(ValueError):  # 缺必填
        HoldingAccount.from_dict({"account_id": "a"})


def test_all_schemas_present_and_closed() -> None:
    # 每个已落地 DTO 都应有 draft-2020-12 schema 且禁止额外属性
    for schema in (
        action_plan_json_schema(),
        signal_evidence_json_schema(),
        source_gate_json_schema(),
        risk_assessment_json_schema(),
        review_record_json_schema(),
        holding_account_json_schema(),
        position_lot_json_schema(),
    ):
        assert schema["$schema"].endswith("draft/2020-12/schema")
        assert schema["additionalProperties"] is False
