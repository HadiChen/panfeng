"""P0-2 验收 #126：DecisionBundle 分区强类型反序列化。

此前 `DecisionBundle.__post_init__` 只检查分区键存在（除 position_actions
已被强类型化为 ActionPlan 外），其余分区都是裸 dict。本文件钉住
`deserialize_decision_bundle_payload` —— 消费方（web/e2e、dashboard、review
工具）应当使用的统一强类型反序列化入口：

1. `position_actions` 反序列化为 `ActionPlan` 实例列表；
2. `review_hooks` 反序列化为 `ReviewRecord` 实例列表（严格 from_dict，主链
   P2-1 后产出的规范形状）；
3. 其余分区（data_integrity / strategy_candidates 等）保持 dict（TODO:126 尾部，
   strategy_candidates 待 P2-1c 主链接入）。

`__post_init__` 层面不强校验 review_hooks 形状：主链存在历史旧形状
（hook_id + forward_window.status，无顶层 status）与 P2-1 后的规范形状并存，
强制校验会破坏既有产物（兼容硬约束），故强类型化交给消费方按需调用的入口。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from panfeng.contracts import (
    ActionPlan,
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    ReviewRecord,
    RiskOverlay,
    SetupType,
    StructureStage,
)
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    deserialize_decision_bundle_payload,
)


GEN_AT = datetime(2026, 9, 22, 7, 30, tzinfo=timezone.utc)
AS_OF = datetime(2026, 9, 22, 7, 0, tzinfo=timezone.utc)


def _action_dict() -> dict[str, object]:
    plan = ActionPlan(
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
        entry_band=(10.0, 10.5),
        pressure=12.0,
        invalidation=9.0,
        executable=True,
    )
    return plan.to_dict()


def _review_dict() -> dict[str, object]:
    return ReviewRecord(
        review_id="2026-09-22-close:review",
        decision_run_id="2026-09-22-close",
        status="pending",
        reason_codes=(),
        version=2,
    ).to_dict()


def _candidate_dict() -> dict[str, object]:
    return {
        "object_type": "strategy_candidate",
        "candidate_id": "600000.SH:2026-09-22:reversal_starter",
        "symbol": "600000.SH",
        "strategy_id": "reversal_starter",
        "strategy_version": "1.0.0",
        "signal_stage": "prelaunch_turn",
        "candidate_classification": "tomorrow_confirm",
        "setup": {"setup_type": "reversal_starter", "setup_status": "signal"},
        "evidence_refs": ["fact:signal_input:2026-09-22:600000.SH"],
        "trade_date": "2026-09-22",
        "generated_at": "2026-09-22T07:00:00+00:00",
        "asset_type": "stock",
    }


def _payload(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "data_integrity": {"status": "ready", "reason_codes": []},
        "market_state": {"status": "unknown", "trade_date": "2026-09-22"},
        "sector_state": {"status": "unknown", "trade_date": "2026-09-22"},
        "strategy_candidates": [_candidate_dict()],
        "position_actions": [_action_dict()],
        "execution_plan": {"executable": False, "blocks": []},
        "t1_plan": {"status": "not_applicable", "scenarios": []},
        "review_hooks": [_review_dict()],
        "canonical_objects": [{"object_type": "action_plan", "object_id": "plan-1"}],
        "source_dates": {"facts": "2026-09-22", "signal": "2026-09-22"},
        "evidence_refs": ["#/strategy_candidates/0"],
        "transition_history": [{"stage": "plan_published"}],
        "account_constraints": {"cash_available": 100000},
    }
    base.update(overrides)
    return base


def _bundle(**overrides: object):
    kwargs: dict[str, object] = dict(
        report_id="report-2026-09-22-close-1",
        input_manifest_hash="sha256:" + "a" * 64,
        status="ready",
        payload=_payload(),
    )
    kwargs.update(overrides)
    return build_decision_bundle(**kwargs)  # type: ignore[arg-type]


def test_deserialize_position_actions_to_action_plan() -> None:
    parsed = deserialize_decision_bundle_payload(_payload())
    actions = parsed["position_actions"]
    assert len(actions) == 1
    assert isinstance(actions[0], ActionPlan)
    assert actions[0].action_plan_id == "plan-1"


def test_deserialize_review_hooks_to_review_record() -> None:
    parsed = deserialize_decision_bundle_payload(_payload())
    hooks = parsed["review_hooks"]
    assert len(hooks) == 1
    assert isinstance(hooks[0], ReviewRecord)
    assert hooks[0].status == "pending"
    assert hooks[0].decision_run_id == "2026-09-22-close"


def test_deserialize_preserves_other_sections_as_dict() -> None:
    parsed = deserialize_decision_bundle_payload(_payload())
    # 尚未有规范 DTO 的分区保持 dict
    assert isinstance(parsed["data_integrity"], dict)
    assert isinstance(parsed["source_dates"], dict)


def test_deserialize_strategy_candidates_to_strategy_candidate() -> None:
    from panfeng.contracts import StrategyCandidate

    parsed = deserialize_decision_bundle_payload(_payload())
    candidates = parsed["strategy_candidates"]
    assert len(candidates) == 1
    assert isinstance(candidates[0], StrategyCandidate)
    assert candidates[0].symbol == "600000.SH"
    assert candidates[0].strategy_version == "1.0.0"
    assert candidates[0].setup["setup_type"] == "reversal_starter"


def test_deserialize_rejects_pre_batch2_legacy_candidates() -> None:
    # 批次 2 之前的旧产物（无 object_type/setup mapping）按设计拒绝严格解析；
    # 消费旧产物的应继续读裸 dict。
    legacy = _payload(
        strategy_candidates=[{"candidate_id": "c1", "symbol": "600000.SH"}]
    )
    with pytest.raises(ValueError, match="canonical StrategyCandidate"):
        deserialize_decision_bundle_payload(legacy)


def test_deserialize_strict_rejects_bad_review_hook() -> None:
    # 缺 ReviewRecord 必填字段 decision_run_id -> from_dict 失败
    bad = _payload(
        review_hooks=[
            {"review_id": "x", "status": "pending", "reason_codes": [], "version": 2}
        ]
    )
    with pytest.raises(ValueError, match="canonical ReviewRecord"):
        deserialize_decision_bundle_payload(bad)
