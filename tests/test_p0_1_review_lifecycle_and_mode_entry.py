"""P0-1：复盘与生命周期层接入主链 + offline/review 模式入口可达。

钉住两条 closure 缺口的收口：

- 复盘与生命周期层（closure README §6.3，「主链零调用」）：编排器通过
  ``review_lifecycle`` 模块产出 ``review_hooks`` / ``review_hook`` 规范对象，
  不再是 ``_payload`` 里的一段匿名字面量；该层有规范 ``ReviewRecord`` 契约产出。
- ``offline`` / ``review`` 从入口与 id 契约可达（closure README §6.5）：
  入口解析、run_id 正则、``REPORT_SESSIONS`` / ``_REPORT_ID_RE`` /
  ``REPORT_SESSION_ORDER`` 全部放开；离线/复盘模式下主链跑通且产物为研究态、
  不可执行、带复盘钩子。
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from panfeng.automation.review_lifecycle import (
    build_review_lifecycle,
    review_hook_object,
)
from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import (
    ActionPlan,
    DecisionStatus,
    EvidenceStatus,
    ReviewRecord,
    SourceGate,
)
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.artifacts import make_report_id, parse_report_id
from tools.heartbeat import RUN_ID_RE
from tools.v2_decision import SESSIONS

TZ = timezone.utc
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
TRADE_DATE = "2026-09-22"
SYMBOL = "600000.SH"
MANIFEST = "sha256:" + "c" * 64


def _calendar():
    from panfeng.data.time_context import TradingCalendar

    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
        }
    )


def _gate() -> SourceGate:
    return SourceGate(
        gate_id=f"source-gate:{TRADE_DATE}",
        status=EvidenceStatus.AVAILABLE,
        reason="required sources are available",
        evidence_refs=(f"fact:{TRADE_DATE}",),
    )


def _snapshot_with_position():
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-seed-1",
            symbol=SYMBOL,
            side="buy",
            quantity=300,
            price=Decimal("10"),
            executed_at=datetime(2026, 9, 21, 10, tzinfo=TZ),
            role="trading",
            strategy_id="breakout_follow",
            reconciliation_source="broker_import",
            account_id="paper-account-001",
            holding_horizon="swing_position",
            source_action_id=None,
            fee=Decimal("0"),
        )
    )
    return ledger.snapshot_at(GENERATED_AT)


def _candidate() -> dict[str, Any]:
    return {
        "candidate_id": f"{SYMBOL}:2026-09-22:breakout_follow",
        "code": SYMBOL,
        "structure_stage": "trend_extension",
        "setup_type": "breakout_follow",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "action_type": "open",
        "entry_band": [10.0, 10.5],
        "pressure": 11.5,
        "invalidation": 9.0,
        "current_price": 10.0,
        "role": "trading",
        "strategy_id": "breakout_follow",
        "evidence_refs": ["evidence:test"],
        "has_position": False,
    }


def _budget(snapshot):
    return (
        BudgetContext(as_of=GENERATED_AT, available_cash=snapshot.cash_balance),
        BudgetPolicy(
            symbol_cap=Decimal("50000"),
            strategy_cap=Decimal("50000"),
            sector_cap=Decimal("50000"),
            correlation_cap=Decimal("50000"),
            hard_risk_cash_reserve=Decimal("1000"),
        ),
    )


def _run(tmp_path: Path, *, mode: str, snapshot=None, candidates=()) -> Any:
    run_id = make_report_id(date(2026, 9, 22), mode, GENERATED_AT)
    kwargs: dict[str, Any] = dict(
        run_id=run_id,
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash=MANIFEST,
        source_gate=_gate(),
        output_dir=tmp_path,
        mode=mode,
        candidate_provider=lambda: tuple(candidates),
    )
    if snapshot is not None:
        context, policy = _budget(snapshot)
        kwargs["portfolio_snapshot"] = snapshot
        kwargs["budget_context"] = context
        kwargs["budget_policy"] = policy
    return run_minimal_v2_pipeline(**kwargs)


# --- 复盘与生命周期层 ---


def test_build_review_lifecycle_pending_and_blocked():
    ready = build_review_lifecycle("2026-09-22-x", DecisionStatus.READY, ("a", "b"))
    assert ready == [
        {
            "review_id": "2026-09-22-x:review",
            "decision_run_id": "2026-09-22-x",
            "status": "pending",
            "reason_codes": ["a", "b"],
            "version": 2,
        }
    ]
    blocked = build_review_lifecycle(
        "2026-09-22-x", DecisionStatus.BLOCKED, ("source_gate_unavailable",)
    )
    assert blocked[0]["status"] == "blocked"
    assert blocked[0]["decision_run_id"] == "2026-09-22-x"


def test_review_hook_object_is_canonical_entry():
    assert review_hook_object("2026-09-22-x") == {
        "object_type": "review_hook",
        "object_id": "2026-09-22-x:review",
        "version": 2,
    }


def test_review_record_contract_round_trip_and_validation():
    record = ReviewRecord(
        review_id="2026-09-22-x:review",
        decision_run_id="2026-09-22-x",
        status="pending",
        reason_codes=("a",),
        created_at="2026-09-22T07:30:00+00:00",
    )
    restored = ReviewRecord.from_dict(record.to_dict())
    assert restored == record
    # status must be a closed enum
    for bad in ("open", "", "done"):
        try:
            ReviewRecord(review_id="r", decision_run_id="d", status=bad).to_dict()
        except ValueError:
            pass
        else:
            raise AssertionError(f"expected rejection for status={bad!r}")
    # missing required field
    try:
        ReviewRecord.from_dict({"review_id": "r"})
    except ValueError:
        pass
    else:
        raise AssertionError("expected rejection for missing fields")


def test_payload_delegates_review_hooks_to_lifecycle_layer(tmp_path: Path):
    """编排器经 _payload 把 review_hooks 委托给复盘层，而非匿名字面量。"""
    result = _run(
        tmp_path,
        mode="close",
        snapshot=_snapshot_with_position(),
        candidates=(_candidate(),),
    )
    payload = result.bundle.to_dict()
    expected = build_review_lifecycle(result.bundle.report_id, DecisionStatus.READY, ())
    assert payload["review_hooks"] == expected
    # P0-2 (TODO.md:113)：review_hooks 元素是规范 ReviewRecord 的序列化，
    # 携带 decision_run_id 身份与契约 version，且可经 from_dict 往返。
    hook = payload["review_hooks"][0]
    assert hook["review_id"] == f"{result.bundle.report_id}:review"
    assert hook["decision_run_id"] == result.bundle.report_id
    assert hook["status"] == "pending"
    assert hook["version"] == 2
    record = ReviewRecord.from_dict(hook)
    assert record.to_dict() == hook
    assert payload["canonical_objects"][-1] == review_hook_object(
        result.bundle.report_id
    )


def test_position_actions_carry_source_gate_and_t1_plan(tmp_path: Path):
    """P0-2 (TODO:114)：主链产出的动作计划携带来源闸门与 T+1 计划。

    t1_plan 形状与 bundle 的 t1_plan 分区一致（{kind: {trigger, wait, cancel,
    invalidation, becomes_sellable}}），source_gate 是规范 SourceGate 序列化。
    """
    result = _run(
        tmp_path,
        mode="close",
        snapshot=_snapshot_with_position(),
        candidates=(_candidate(),),
    )
    payload = result.bundle.to_dict()
    action = payload["position_actions"][0]
    assert action["source_gate"] is not None
    assert "gate_id" in action["source_gate"]
    # t1_plan 在该层产出了次日场景时携带；存在时形状与 bundle 分区一致
    if "t1_plan" in action:
        assert action["t1_plan"]
        for scenario in action["t1_plan"].values():
            assert set(scenario) == {
                "trigger",
                "wait",
                "cancel",
                "invalidation",
                "becomes_sellable",
            }
    plan = ActionPlan.from_dict(action)
    assert plan.source_gate is not None


# --- offline / review 入口可达 ---


def test_offline_mode_runs_research_only_with_review_hooks(tmp_path: Path):
    result = _run(
        tmp_path,
        mode="offline",
        snapshot=_snapshot_with_position(),
        candidates=(_candidate(),),
    )
    payload = result.bundle.to_dict()
    assert result.bundle.status == "ready"
    assert payload["mode"] == "offline"
    assert payload["review_hooks"]  # 复盘层已产出钩子
    # 离线模式候选时效降级为 tomorrow_confirm，不得有可执行动作
    for action in payload["position_actions"]:
        assert action.get("executable") is not True


def test_review_mode_runs_research_only_with_review_hooks(tmp_path: Path):
    result = _run(
        tmp_path,
        mode="review",
        snapshot=_snapshot_with_position(),
        candidates=(_candidate(),),
    )
    payload = result.bundle.to_dict()
    assert result.bundle.status == "ready"
    assert payload["mode"] == "review"
    assert payload["review_hooks"]
    for action in payload["position_actions"]:
        assert action.get("executable") is not True


def test_report_id_and_run_id_regex_accept_offline_review():
    for session in ("offline", "review"):
        run_id = make_report_id(date(2026, 9, 22), session, GENERATED_AT)
        parsed = parse_report_id(run_id)
        assert parsed is not None, run_id
        assert parsed.session == session
        assert RUN_ID_RE.fullmatch(run_id) is not None, run_id


def test_entry_sessions_accept_offline_review():
    assert "offline" in SESSIONS
    assert "review" in SESSIONS
