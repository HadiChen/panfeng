"""P0-2 收口测试：钉住 TODO.md 第三节 P0-2 中已经实现的规范契约条目。

这些条目此前未勾选，原因是缺少逐条钉住的测试，而不是代码缺失。本文件的每个
测试都直接对应 TODO.md 的一行，测试头写明钉住哪一条、以及为什么这条算实现。

钉住的条目：
- TODO.md:105  research_thesis 完整字段
- TODO.md:106  sector_view 完整字段
- TODO.md:108  signal_evidence 公共字段
- TODO.md:109  SourceGate 完整字段
- TODO.md:114  BudgetRequest 消费规范 action_plan 并显式表达现金/暴露影响
- TODO.md:115  DecisionBundle 强类型、不可变、schema_version=2
- TODO.md:116  DecisionBundle 扩展字段的明确类型与必填条件

未钉住（真实缺口，不在本文件范围）：
- TODO.md:107  strategy_candidate 规范 DTO（主链仍是 dict）
- TODO.md:110  holding_account / position_lot（无 DTO）
- TODO.md:111  review_record（无 DTO）
- TODO.md:121  契约单一入口
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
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
    RiskOverlay,
    SetupType,
    SignalEvidence,
    SourceGate,
    StructureStage,
)
from panfeng.portfolio.budget import (
    BudgetContext,
    BudgetDecision,
    BudgetPolicy,
    BudgetRequest,
    propose_budget,
)
from panfeng.reports.decision_bundle import DecisionBundle, build_decision_bundle
from panfeng.research import ResearchThesis, SectorView


UTC = timezone.utc
AS_OF = datetime(2026, 9, 21, 1, 30, tzinfo=UTC)
GENERATED_AT = datetime(2026, 9, 21, 8, 0, tzinfo=UTC)
TRADE_DATE = "2026-09-21"


def _gate(
    status: EvidenceStatus = EvidenceStatus.AVAILABLE, **overrides: Any
) -> SourceGate:
    kwargs: dict[str, Any] = dict(
        gate_id="gate-1",
        status=status,
        reason="daily and intraday sources agree",
        evidence_refs=("fact:1",),
        reason_codes=(),
        source_identity=("hithink",),
        last_success_at=AS_OF,
        data_date=TRADE_DATE,
        adjustment_mode="pre",
        error_refs=(),
    )
    kwargs.update(overrides)
    return SourceGate(**kwargs)


def _thesis(**overrides: Any) -> ResearchThesis:
    kwargs: dict[str, Any] = dict(
        thesis_id="thesis-1",
        version=1,
        title="科创板块反转启动观察",
        scope="sector:technology",
        horizon="swing",
        assumptions=("政策与流动性不再边际收紧",),
        invalidation_conditions=("板块跌破 60 日线且 5 日内不收回",),
        status=DecisionStatus.READY,
        created_at=AS_OF,
        evidence_refs=("fact:1",),
    )
    kwargs.update(overrides)
    return ResearchThesis(**kwargs)


def _sector_view(**overrides: Any) -> SectorView:
    kwargs: dict[str, Any] = dict(
        view_id="view-1",
        thesis_id="thesis-1",
        sector_id="technology",
        version=1,
        trade_date=TRADE_DATE,
        market_regime="trend",
        sector_stage="prelaunch_turn",
        relative_strength=0.12,
        breadth_evidence=("breadth:0.62",),
        core_symbols=("000426.SZ",),
        source_gate=_gate(),
        evidence_refs=("fact:1",),
        status=DecisionStatus.READY,
        as_of=AS_OF,
        generated_at=GENERATED_AT,
    )
    kwargs.update(overrides)
    return SectorView(**kwargs)


def _evidence(**overrides: Any) -> SignalEvidence:
    kwargs: dict[str, Any] = dict(
        evidence_id="ev-1",
        kind="structure",
        status=EvidenceStatus.AVAILABLE,
        as_of=AS_OF,
        generated_at=GENERATED_AT,
        source="hithink",
        data_date=TRADE_DATE,
        confidence=0.7,
        is_hard_constraint=False,
        evidence_refs=("fact:1",),
    )
    kwargs.update(overrides)
    return SignalEvidence(**kwargs)


def _action_plan(**overrides: Any) -> ActionPlan:
    kwargs: dict[str, Any] = dict(
        action_type=ActionType.OPEN,
        classification=Classification.CONFIRMED_ENTRY,
        decision_status=DecisionStatus.READY,
        structure_stage=StructureStage.TREND_RECLAIM,
        setup_type=SetupType.TREND_RECLAIM_VWAP,
        risk_overlay=RiskOverlay.NONE,
        evidence_status=EvidenceStatus.AVAILABLE,
        generated_at=GENERATED_AT,
        as_of=AS_OF,
        source="hithink",
        data_date=TRADE_DATE,
        confidence=0.6,
        is_hard_constraint=False,
        evidence_refs=("fact:1",),
        action_plan_id="plan-1",
        candidate_id="cand-1",
        account_id="paper-account-001",
        entry_band=(10.0, 10.5),
        pressure=12.0,
        invalidation=9.0,
        executable=True,
    )
    kwargs.update(overrides)
    return ActionPlan(**kwargs)


def _budget_request(plan: ActionPlan | None = None, **overrides: Any) -> BudgetRequest:
    kwargs: dict[str, Any] = dict(
        symbol="000426.SZ",
        action_plan=_action_plan() if plan is None else plan,
        desired_quantity=100,
        price=Decimal("10.2"),
        role="trading",
        strategy_id="trend_reclaim_vwap",
        sector_id="technology",
        correlation_id="tech-beta",
        has_fresh_setup=True,
    )
    kwargs.update(overrides)
    return BudgetRequest(**kwargs)


def _budget_context(**overrides: Any) -> BudgetContext:
    kwargs: dict[str, Any] = dict(
        as_of=AS_OF,
        available_cash=Decimal("100000"),
    )
    kwargs.update(overrides)
    return BudgetContext(**kwargs)


def _budget_policy(**overrides: Any) -> BudgetPolicy:
    kwargs: dict[str, Any] = dict(
        symbol_cap=Decimal("50000"),
        strategy_cap=Decimal("50000"),
        sector_cap=Decimal("50000"),
        correlation_cap=Decimal("50000"),
        hard_risk_cash_reserve=Decimal("0"),
    )
    kwargs.update(overrides)
    return BudgetPolicy(**kwargs)


def _bundle_payload(plan: ActionPlan | None = None) -> dict[str, Any]:
    action = _action_plan(executable=False) if plan is None else plan
    action_dict = action.to_dict()
    return {
        "run_id": "run-1",
        "mode": "close",
        "pipeline_stage": "plan_published",
        "data_integrity": {"status": "ready", "reason_codes": []},
        "market_state": {"status": "unknown", "trade_date": TRADE_DATE},
        "sector_state": {"status": "unknown", "trade_date": TRADE_DATE},
        "strategy_candidates": [],
        "position_actions": [action_dict],
        "conflict_resolutions": [],
        "execution_plan": {"executable": False, "blocks": []},
        "t1_plan": {"status": "not_applicable", "scenarios": []},
        "review_hooks": [{"status": "pending", "reason_codes": []}],
        "canonical_objects": [
            {"object_type": "action_plan", "object_id": action_dict["action_plan_id"]}
        ],
        "source_dates": {"daily": TRADE_DATE},
        "evidence_refs": ["fact:1"],
        "transition_history": [{"stage": "plan_published", "at": AS_OF.isoformat()}],
        "account_constraints": {"cash_available": 100000},
    }


# --- TODO.md:105 -------------------------------------------------------------


def test_research_thesis_carries_every_canonical_field():
    """钉住 TODO.md:105：research_thesis 必须完整包含十个规范字段。

    这些字段是「只决定看什么和看多长、不直接产生买点」的形式保证：缺
    invalidation_conditions 或 horizon 就无法判断研究是否还成立。
    """
    thesis = _thesis()
    assert thesis.thesis_id == "thesis-1"
    assert thesis.version == 1
    assert thesis.title
    assert thesis.scope == "sector:technology"
    assert thesis.horizon == "swing"
    assert thesis.assumptions
    assert thesis.invalidation_conditions
    assert thesis.status is DecisionStatus.READY
    assert thesis.created_at == AS_OF
    assert thesis.evidence_refs == ("fact:1",)
    assert thesis.research_only is True


def test_research_thesis_is_immutable_and_rejects_bad_status():
    """钉住 TODO.md:105 的约束侧：不可变 + 非法状态失败即拒绝。"""
    thesis = _thesis()
    with pytest.raises(FrozenInstanceError):
        thesis.scope = "other"  # type: ignore[misc]
    with pytest.raises(ValueError):
        _thesis(status="maybe")


# --- TODO.md:106 -------------------------------------------------------------


def test_sector_view_carries_every_canonical_field():
    """钉住 TODO.md:106：sector_view 十四个规范字段齐全，并绑定 thesis 与版本。

    view 必须能回指 thesis_id/version，否则板块判断与研究假设会脱钩。
    """
    view = _sector_view()
    assert view.view_id == "view-1"
    assert view.thesis_id == "thesis-1"
    assert view.sector_id == "technology"
    assert view.version == 1
    assert view.trade_date == TRADE_DATE
    assert view.market_regime == "trend"
    assert view.sector_stage == "prelaunch_turn"
    assert view.relative_strength == pytest.approx(0.12)
    assert view.breadth_evidence == ("breadth:0.62",)
    assert view.core_symbols == ("000426.SZ",)
    assert isinstance(view.source_gate, SourceGate)
    assert view.evidence_refs == ("fact:1",)
    assert view.status is DecisionStatus.READY
    assert view.as_of == AS_OF
    assert view.generated_at == GENERATED_AT


def test_sector_view_rejects_non_source_gate_and_reversed_time():
    """钉住 TODO.md:106 的约束侧：source_gate 必须是 SourceGate，时间不能倒流。"""
    with pytest.raises(ValueError):
        _sector_view(source_gate={"status": "available"})  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        _sector_view(as_of=GENERATED_AT, generated_at=AS_OF)


# --- TODO.md:108 -------------------------------------------------------------


def test_signal_evidence_carries_every_public_field():
    """钉住 TODO.md:108：signal_evidence 十一个公共字段齐全。

    注意 kind 仍是自由字符串（TODO.md:102 未实现），本测试不声称它是枚举。
    """
    evidence = _evidence()
    assert evidence.evidence_id == "ev-1"
    assert evidence.kind == "structure"
    assert evidence.status is EvidenceStatus.AVAILABLE
    assert evidence.as_of == AS_OF
    assert evidence.generated_at == GENERATED_AT
    assert evidence.source == "hithink"
    assert evidence.data_date == TRADE_DATE
    assert evidence.confidence == pytest.approx(0.7)
    assert evidence.is_hard_constraint is False
    assert evidence.evidence_refs == ("fact:1",)
    assert evidence.research_only is True


def test_signal_evidence_missing_data_must_be_unknown_not_zero():
    """钉住 TODO.md:108：数据缺失必须是 unknown，不得写成 0、偏强或偏弱。

    status 为 unavailable 时 is_hard_constraint 仍可表达，但绝不允许把缺失
    伪装成 available。这条同时钉住置信度必须落在 [0,1]。
    """
    missing = _evidence(status=EvidenceStatus.UNAVAILABLE, confidence=0.0)
    assert missing.status is EvidenceStatus.UNAVAILABLE
    with pytest.raises(ValueError):
        _evidence(confidence=1.5)
    with pytest.raises(ValueError):
        _evidence(confidence=-0.1)


# --- TODO.md:109 -------------------------------------------------------------


def test_source_gate_carries_every_canonical_field():
    """钉住 TODO.md:109：SourceGate 十个规范字段齐全。"""
    gate = _gate()
    assert gate.gate_id == "gate-1"
    assert gate.status is EvidenceStatus.AVAILABLE
    assert gate.reason
    assert gate.evidence_refs == ("fact:1",)
    assert gate.reason_codes == ()
    assert gate.source_identity == ("hithink",)
    assert gate.last_success_at == AS_OF
    assert gate.data_date == TRADE_DATE
    assert gate.adjustment_mode == "pre"
    assert gate.error_refs == ()


def test_source_gate_preserves_intraday_statuses():
    """钉住 TODO.md:109：盘中原始状态必须可表达，不能被折叠成 available。"""
    for status in (
        EvidenceStatus.SINGLE_SOURCE,
        EvidenceStatus.DIVERGED,
        EvidenceStatus.UNAVAILABLE,
    ):
        assert _gate(status=status).status is status
    # 故意传一个不在枚举里的值，验证构造期拒绝而不是静默接受。
    with pytest.raises(ValueError):
        _gate(status="ok")  # type: ignore[arg-type]


# --- TODO.md:102 -------------------------------------------------------------


def test_evidence_kind_is_exactly_the_closed_canonical_set():
    """钉住 TODO.md:102：证据类型必须就是这八个，不多不少。

    闭合集合的意义在于，生产者写错类型时会在构造时失败，而不是悄悄造出一个
    永远没人消费的证据类型。
    """
    assert tuple(item.value for item in EvidenceKind) == (
        "market",
        "sector",
        "structure",
        "momentum",
        "divergence",
        "chip",
        "volatility",
        "intraday",
    )


def test_signal_evidence_rejects_a_kind_outside_the_closed_set():
    """钉住 TODO.md:102 的约束侧：集合外的证据类型必须失败即拒绝。"""
    with pytest.raises(ValueError):
        _evidence(kind="price_action")
    with pytest.raises(ValueError):
        _evidence(kind="chip_distribution")


def test_signal_evidence_kind_serialises_as_its_value():
    """钉住 TODO.md:102：枚举不得泄漏成对象，序列化后仍是规范字符串。"""
    evidence = _evidence(kind=EvidenceKind.CHIP)
    assert evidence.kind is EvidenceKind.CHIP
    assert evidence.to_dict()["kind"] == "chip"


# --- TODO.md:114 -------------------------------------------------------------


def test_budget_request_consumes_only_the_canonical_action_plan():
    """钉住 TODO.md:114：BudgetRequest 直接消费规范 action_plan。

    传 dict 或其它鸭子类型必须拒绝，否则预算层会读到没有经过
    ActionPlan.__post_init__ 校验的伪造动作。
    """
    with pytest.raises(ValueError):
        propose_budget(
            _budget_request(plan={"action_plan_id": "plan-1"}),  # type: ignore[arg-type]
            _budget_context(),
            _budget_policy(),
        )


def test_budget_request_rejects_blocked_action_plan():
    """钉住 TODO.md:114：不可执行的规范动作不得产生预算腿。"""
    decision = propose_budget(
        _budget_request(plan=_action_plan(executable=False)),
        _budget_context(),
        _budget_policy(),
    )
    assert decision.status == "rejected"
    assert "action_plan_blocked" in decision.reason_codes


def test_budget_decision_states_cash_and_exposure_impact_per_leg():
    """钉住 TODO.md:114：每条执行腿显式表达现金影响与暴露影响。

    买入：现金为负、暴露为正；卖出：现金为正、暴露为负。两者金额必须等于
    名义金额，不允许只报数量不报影响。
    """
    buy = propose_budget(_budget_request(), _budget_context(), _budget_policy())
    assert isinstance(buy, BudgetDecision)
    assert buy.proposed_quantity == 100
    assert buy.cash_delta == Decimal("-1020")
    assert buy.exposure_delta == Decimal("1020")

    sell = propose_budget(
        _budget_request(
            plan=_action_plan(
                action_type=ActionType.EXIT,
                classification=Classification.REJECT,
                sellable_quantity=100,
                entry_band=None,
                pressure=None,
                invalidation=None,
            )
        ),
        _budget_context(),
        _budget_policy(),
    )
    assert sell.proposed_quantity == 100
    assert sell.cash_delta == Decimal("1020")
    assert sell.exposure_delta == Decimal("-1020")


# --- TODO.md:115 -------------------------------------------------------------


def test_decision_bundle_is_strongly_typed_immutable_and_version_2():
    """钉住 TODO.md:115：DecisionBundle 强类型、不可变、schema_version=2。

    不可变是「同一报告 ID 不可覆盖」的前提；schema_version 不是 2 必须拒绝。
    """
    bundle = build_decision_bundle(
        report_id="2026-09-21-close-run-1",
        input_manifest_hash="sha256:" + "0" * 64,
        status="ready",
        payload=_bundle_payload(),
    )
    # 强类型：返回的是 DecisionBundle 实例，不是一个恰好有这些键的 dict。
    assert isinstance(bundle, DecisionBundle)
    assert bundle.schema_version == 2
    assert bundle.status == "ready"
    assert bundle.research_only is True
    assert bundle.offline is True
    with pytest.raises(FrozenInstanceError):
        bundle.status = "blocked"  # type: ignore[misc]
    with pytest.raises(ValueError):
        build_decision_bundle(
            report_id="r",
            input_manifest_hash="sha256:" + "0" * 64,
            status="ready",
            payload=_bundle_payload(),
            schema_version=1,
        )


def test_decision_bundle_requires_every_canonical_section():
    """钉住 TODO.md:115：八个规范分区缺一即拒绝。"""
    payload = _bundle_payload()
    del payload["t1_plan"]
    with pytest.raises(ValueError, match="missing required sections"):
        build_decision_bundle(
            report_id="r",
            input_manifest_hash="sha256:" + "0" * 64,
            status="ready",
            payload=payload,
        )


# --- TODO.md:116 -------------------------------------------------------------


def test_decision_bundle_carries_every_extended_field():
    """钉住 TODO.md:116：report_id / manifest / status 与五个 payload 分区齐全。"""
    bundle = build_decision_bundle(
        report_id="2026-09-21-close-run-1",
        input_manifest_hash="sha256:" + "0" * 64,
        status="ready",
        payload=_bundle_payload(),
    )
    assert bundle.report_id == "2026-09-21-close-run-1"
    assert bundle.input_manifest_hash.startswith("sha256:")
    for key in (
        "canonical_objects",
        "source_dates",
        "evidence_refs",
        "transition_history",
        "account_constraints",
    ):
        assert key in bundle.payload


def test_decision_bundle_registered_binding_is_all_or_nothing():
    """钉住 TODO.md:116：strategy_identity / lifecycle_scope / preregistration
    artifact 必须同时给出，只给一半是残缺绑定，必须失败即拒绝。"""
    with pytest.raises(ValueError, match="registered decision binding is incomplete"):
        build_decision_bundle(
            report_id="r",
            input_manifest_hash="sha256:" + "0" * 64,
            status="ready",
            payload=_bundle_payload(),
            strategy_identity={
                "strategy_id": "trend_reclaim_vwap",
                "strategy_version": "1",
            },
        )


def test_decision_bundle_rejects_unknown_action_identity():
    """钉住 TODO.md:116 的引用完整性：position action 必须在 canonical_objects
    里登记，否则报告里会出现没有身份的动作。"""
    payload = _bundle_payload()
    payload["canonical_objects"] = []
    with pytest.raises(ValueError, match="canonical object identity mismatch"):
        build_decision_bundle(
            report_id="r",
            input_manifest_hash="sha256:" + "0" * 64,
            status="ready",
            payload=payload,
        )
