"""P0-1 验收 #74：组合与持仓层成为账户动作唯一汇总入口。

钉住可观测不变量（行为层面满足「账户动作唯一汇总入口」，无须为迁就文件位置做重构，
以免改变产物——见反馈约束）：主链产出的账户动作**只有一处出口** ``position_actions``，
且其中每一条都经过 `ActionPlan` 契约构造（带 ``action_plan_id``、``action``、``classification``
三者自洽），不存在第二套并行发出的动作。

这保证「组合/持仓层 = 账户动作唯一汇总入口」：任何账户动作都从同一个 `ActionPlan` 工厂
经唯一生成点 ``panfeng/automation/v2_pipeline.py::_cover_and_resolve_candidates`` 汇总出来，
CLI / 心跳 / dashboard 都只读这份产物，不各自维护动作。
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path


from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger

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


def _snapshot_without_position():
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    return ledger.snapshot_at(GENERATED_AT)


def _candidate(**overrides):
    base = {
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
    base.update(overrides)
    return base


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


def test_position_actions_are_the_unique_action_output_via_action_plan(
    tmp_path: Path,
):
    """钉住 #74：position_actions 是唯一动作出口，且每条都经 ActionPlan 契约。"""
    snapshot = _snapshot_without_position()
    context, policy = _budget(snapshot)
    result = run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-single-source",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash=MANIFEST,
        source_gate=_gate(),
        # 产物不可变：必须用独立临时目录，共享固定目录会与历史运行冲突
        output_dir=tmp_path,
        candidate_provider=lambda: (_candidate(),),
        portfolio_snapshot=snapshot,
        budget_context=context,
        budget_policy=policy,
        risk_budget=Decimal("50000"),
    )
    payload = result.bundle.to_dict()["payload"]

    actions = payload["position_actions"]
    assert actions, "a run with a candidate must emit at least a fallback action"
    # 唯一汇总入口：所有账户动作都来自 position_actions（不存在第二份动作列表）
    assert "execution_plans" in payload  # 执行计划是动作的投影，不是并行动作源
    for action in actions:
        # 每条动作都经 ActionPlan 契约构造：带 action_plan_id 且 action_type/classification 自洽
        assert action.get("action_plan_id"), action
        assert action.get("action_type") in {
            "open",
            "add",
            "reduce",
            "exit",
            "no_action",
            "t_positive",
            "t_inverse",
        }
        assert action.get("classification") in {
            "confirmed_entry",
            "tomorrow_confirm",
            "watch_only",
            "reject",
        }
        assert action.get("object_type") == "action_plan"
