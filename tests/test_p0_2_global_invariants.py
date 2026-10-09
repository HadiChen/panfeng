"""P0-2 TODO.md:119：六条全局不变量的集中钉死测试。

这六条不变量的实现此前散落在 contracts / portfolio / reports / risk 各层，
各自有零散测试但没有一处把它们「固定为全局不变量」——任何一条被静默放松
（例如校验挪位置后忘了调用）都不会有集中的红灯。本文件按 TODO 原文逐条钉住：

1. 报告日期、行情日期和来源日期可追溯
   → ``ActionPlan.data_date`` 只收 ISO 日期（行情日期）；
     registered bundle 缺 ``source_dates.signal`` 时 fail-closed（来源日期）；
     bundle 顶层 ``source_dates`` 分区必须存在（报告日期与来源日期绑定，
     主链形状由 v2 管线集成测试钉住，见 tests/test_paper_tracking.py）。
2. 一个计划不能同时买入和退出
   → ``validate_action_combination`` 只允许恰好一个规范动作；
     同标的多提案互斥（POSITIVE_T + INVERSE_T）裁决直接抛错而不是静默挑一个。
3. 当日买入不得计入当日可卖
   → 当日开仓 lot 在当日 ``sellability_at == locked_today_buy``、
     ``available_on`` 为次一交易日，次日才转为 ``sellable_position``。
4. 阻断来源或硬否决下不得 executable=true
   → 参数化枚举：BLOCKED 决策状态、全部非 AVAILABLE 来源状态、RISK_VETO
     覆盖，构造 ``executable=True`` 必须抛错。
5. 同一报告 ID 不可覆盖
   → 同内容重放幂等；同 report_id 不同内容写盘必须 ``immutable conflict``。
6. 同标的多策略冲突必须显式记录
   → 裁决结果必须显式携带 winner / rejected / resolution_rule，
     被抑制提案的证据引用不得丢失。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from panfeng.contracts import (
    ActionPlan,
    ActionType,
    Classification,
    ConflictClassification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    StructureStage,
    validate_action_combination,
)
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.decision_bundle import (
    build_decision_bundle,
    write_decision_bundle,
)
from panfeng.risk.conflicts import ProposedAction, resolve_conflicts
from panfeng.validation.preregistration import load_preregistration_binding

TZ = timezone.utc
AS_OF = datetime(2026, 9, 22, 7, 0, tzinfo=TZ)
GEN_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
TRADE_DATE = "2026-09-22"
_PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _plan(**overrides: object) -> ActionPlan:
    kwargs: dict[str, object] = dict(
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
        data_date=TRADE_DATE,
        confidence=0.6,
        is_hard_constraint=False,
        evidence_refs=("fact:1",),
        action_plan_id="plan-1",
    )
    kwargs.update(overrides)
    return ActionPlan(**kwargs)  # type: ignore[arg-type]


def _payload() -> dict[str, object]:
    action_dict = _plan().to_dict()
    return {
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
            {
                "object_type": "action_plan",
                "object_id": action_dict["action_plan_id"],
            }
        ],
        "source_dates": {"facts": TRADE_DATE, "signal": TRADE_DATE},
        "evidence_refs": ["fact:1"],
        "transition_history": [{"stage": "plan_published"}],
        "account_constraints": {"cash_available": 100000},
    }


def _bundle(**overrides: object):
    kwargs: dict[str, object] = dict(
        report_id="report-2026-09-22-close-1",
        input_manifest_hash="sha256:" + "a" * 64,
        status="ready",
        payload=_payload(),
    )
    kwargs.update(overrides)
    return build_decision_bundle(**kwargs)  # type: ignore[arg-type]


# ---- 不变量 1：报告日期、行情日期和来源日期可追溯 ------------------------------


def test_invariant_1_market_data_date_must_be_iso_traceable() -> None:
    """行情日期不可追溯的计划不能存在：data_date 必须是 ISO 日期。"""
    with pytest.raises(ValueError):
        _plan(data_date="09/22/2026")
    with pytest.raises(ValueError):
        _plan(data_date="2026-9-22")
    assert _plan(data_date="2026-09-22").data_date == TRADE_DATE


def test_invariant_1_registered_bundle_fails_closed_without_signal_date() -> None:
    """注册绑定的决策缺来源日期必须 fail-closed，而不是当作未知继续。"""
    binding = load_preregistration_binding(
        "docs/v2/implementation-plan/scoped-promotion/ma5-preregistration.json",
        project_root=_PROJECT_ROOT,
    )
    payload = _payload()
    payload["strategy_candidates"] = (
        {
            "object_type": "strategy_candidate",
            "candidate_id": "candidate:600000.SH:invariants",
            "strategy_id": binding.strategy_id,
            "strategy_version": binding.strategy_version,
            "market_regime": binding.lifecycle_scope["market_regime"],
            "sector_stage": binding.lifecycle_scope["sector_stage"],
            "setup": binding.lifecycle_scope["setup"],
            "position": binding.lifecycle_scope["position"],
            "version": 2,
            "source_date": "2026-09-09",
        },
    )
    payload["review_hooks"] = ()
    payload["source_dates"] = {"facts": "2026-09-09"}
    payload["evidence_refs"] = ["#/strategy_candidates/0"]
    with pytest.raises(ValueError, match="source_dates.signal"):
        build_decision_bundle(
            report_id="report-2026-09-09-registered-1",
            input_manifest_hash="sha256:" + "b" * 64,
            status="ready",
            payload=payload,
            strategy_identity={
                "strategy_id": binding.strategy_id,
                "strategy_version": binding.strategy_version,
            },
            lifecycle_scope=dict(binding.lifecycle_scope),
            preregistration_artifact=binding.reference(),
        )


def test_invariant_1_bundle_always_carries_source_dates_partition() -> None:
    payload = _payload()
    del payload["source_dates"]
    with pytest.raises(ValueError, match="missing required sections"):
        build_decision_bundle(
            report_id="report-2026-09-22-close-2",
            input_manifest_hash="sha256:" + "c" * 64,
            status="ready",
            payload=payload,
        )


# ---- 不变量 2：一个计划不能同时买入和退出 -------------------------------------


def test_invariant_2_a_plan_cannot_buy_and_exit_at_once() -> None:
    with pytest.raises(ValueError, match="single canonical action"):
        validate_action_combination((ActionType.OPEN, ActionType.EXIT))
    with pytest.raises(ValueError, match="single canonical action"):
        validate_action_combination((ActionType.ADD, ActionType.REDUCE))


def test_invariant_2_mutually_exclusive_t_legs_refuse_silent_arbitration() -> None:
    """正 T 与反 T 同现时不能静默挑一个赢家——必须显式失败。"""
    with pytest.raises(ValueError, match="mutually exclusive"):
        resolve_conflicts(
            (
                ProposedAction(
                    symbol="600000.SH",
                    action=ActionType.POSITIVE_T,
                    classification=ConflictClassification.HOLD_MANAGE,
                ),
                ProposedAction(
                    symbol="600000.SH",
                    action=ActionType.INVERSE_T,
                    classification=ConflictClassification.HOLD_MANAGE,
                ),
            )
        )


# ---- 不变量 3：当日买入不得计入当日可卖 ---------------------------------------


def _buy_tx(day: int) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=f"tx-buy-{day}",
        symbol="600000.SH",
        side="buy",
        quantity=100,
        price=Decimal("10"),
        executed_at=datetime(2026, 9, day, 10, 0, tzinfo=TZ),
        role="trading",
        strategy_id="trend_reclaim_vwap",
        reconciliation_source="broker_import",
    )


def test_invariant_3_same_day_buy_is_not_sellable_same_day() -> None:
    ledger = LotLedger(starting_cash=Decimal("100000"))
    ledger.record(_buy_tx(22))
    snapshot = ledger.snapshot_at(datetime(2026, 9, 22, 15, 0, tzinfo=TZ))
    lot = snapshot.position("600000.SH")
    assert lot is not None and lot.lots
    held = lot.lots[0]
    # 当日：锁定
    assert held.sellability_at(datetime(2026, 9, 22, 15, 0, tzinfo=TZ)) == (
        "locked_today_buy"
    )
    assert held.is_sellable_at(datetime(2026, 9, 22, 15, 0, tzinfo=TZ)) is False
    # T+1（无交易日历时即次日）：解锁
    assert held.available_on == date(2026, 9, 23)
    assert held.sellability_at(datetime(2026, 9, 23, 10, 0, tzinfo=TZ)) == (
        "sellable_position"
    )


# ---- 不变量 4：阻断来源或硬否决下不得 executable=true -------------------------


@pytest.mark.parametrize("status", [DecisionStatus.BLOCKED, DecisionStatus.PARTIAL])
def test_invariant_4_blocked_decision_cannot_emit_executable(
    status: DecisionStatus,
) -> None:
    with pytest.raises(ValueError):
        _plan(decision_status=status, executable=True)


@pytest.mark.parametrize("evidence_status", list(EvidenceStatus))
def test_invariant_4_every_blocked_source_state_refuses_executable(
    evidence_status: EvidenceStatus,
) -> None:
    if evidence_status is EvidenceStatus.AVAILABLE:
        return
    with pytest.raises(ValueError):
        _plan(evidence_status=evidence_status, executable=True)


def test_invariant_4_risk_veto_cannot_emit_executable() -> None:
    with pytest.raises(ValueError):
        _plan(risk_overlay=RiskOverlay.RISK_VETO, executable=True)


def test_invariant_4_any_reason_code_forces_fail_closed() -> None:
    plan = _plan(
        entry_band=(10.0, 10.5),
        pressure=12.0,
        invalidation=9.0,
        reason_codes=("late_signal",),
        executable=True,
    )
    assert plan.executable is False


# ---- 不变量 5：同一报告 ID 不可覆盖 -------------------------------------------


def test_invariant_5_report_id_replay_is_idempotent_content_change_is_refused(
    tmp_path: Path,
) -> None:
    first = write_decision_bundle(tmp_path, _bundle())
    # 同内容重放：幂等允许，字节一致
    replay = write_decision_bundle(tmp_path, _bundle())
    assert replay["report_sha256"] == first["report_sha256"]
    # 同 report_id 不同内容：拒绝覆盖
    with pytest.raises(ValueError, match="immutable v2 decision artifact conflict"):
        write_decision_bundle(
            tmp_path,
            _bundle(input_manifest_hash="sha256:" + "d" * 64),
        )


# ---- 不变量 6：同标的多策略冲突必须显式记录 ------------------------------------


def test_invariant_6_conflict_resolution_is_explicit_not_silent() -> None:
    decision = resolve_conflicts(
        (
            ProposedAction(
                symbol="600000.SH",
                action=ActionType.HOLD,
                classification=ConflictClassification.HOLD_MANAGE,
                reason_codes=("steady_trend",),
                evidence_refs=("fact:hold",),
            ),
            ProposedAction(
                symbol="600000.SH",
                action=ActionType.EXIT,
                classification=ConflictClassification.EXIT,
                reason_codes=("hard_invalidation",),
                evidence_refs=("fact:exit",),
            ),
        )
    )
    # 赢家与被抑制者都必须显式存在
    assert decision.action.canonical_action is ActionType.EXIT
    assert len(decision.rejected) == 1
    assert decision.rejected[0].canonical_action is ActionType.HOLD
    assert decision.resolution_rule == "priority:exit"
    # 被抑制提案的证据引用不得丢失
    assert decision.suppressed_evidence_refs == ("fact:hold",)
    assert decision.winner_evidence_refs == ("fact:exit",)


def test_invariant_6_conflict_needs_at_least_one_proposal_per_symbol() -> None:
    with pytest.raises(ValueError, match="at least one action"):
        resolve_conflicts(())
    with pytest.raises(ValueError, match="one symbol"):
        resolve_conflicts(
            (
                ProposedAction(
                    symbol="600000.SH",
                    action=ActionType.HOLD,
                    classification=ConflictClassification.HOLD_MANAGE,
                ),
                ProposedAction(
                    symbol="000001.SZ",
                    action=ActionType.HOLD,
                    classification=ConflictClassification.HOLD_MANAGE,
                ),
            )
        )
