from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.t1 import (
    FLAT_OPEN,
    HIGH_OPEN,
    LOW_OPEN,
    NextDayScenario,
    NextDayScenarios,
)
from panfeng.reports.execution_plan import project_execution_plan
from panfeng.risk.action_plan import build_action_plan


TZ = ZoneInfo("Asia/Shanghai")


def ts(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 9, day, hour, minute, tzinfo=TZ)


def action_plan(*, executable: bool = True):
    return build_action_plan(
        action_plan_id="action:600000.SH:execution",
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.5),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        blocking_reasons=() if executable else ("risk_veto",),
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
    )


def next_day_scenarios() -> NextDayScenarios:
    """All three openings, each stating when the lot becomes sellable."""

    def one(kind: str, trigger: str, wait: str) -> NextDayScenario:
        return NextDayScenario(
            kind,
            trigger=trigger,
            wait=wait,
            cancel="板块同步转弱",
            invalidation="跌破失效位离场",
            becomes_sellable="次日开盘起可卖",
        )

    return NextDayScenarios(
        gap_up=one(HIGH_OPEN, "高开超过前收盘 2%", "兑现、持有或换手"),
        flat_open=one(FLAT_OPEN, "平开于前收盘正负 1% 内", "看 VWAP、MA5 与板块承接"),
        gap_down=one(LOW_OPEN, "低开超过前收盘 2%", "减仓并处理锁定仓"),
    )


def portfolio_snapshot():
    ledger = LotLedger(starting_cash=Decimal("20000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-old",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(1, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-today",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10"),
            executed_at=ts(2, 10),
            role="trading",
            strategy_id="trend_follow",
            reconciliation_source="broker_import",
        )
    )
    return ledger.snapshot_at(ts(2, 14))


def test_execution_projection_contains_action_and_t1_constraints():
    plan = project_execution_plan(
        action_plan(),
        portfolio_snapshot(),
        size=200,
        intraday_evidence_status="available",
        next_day_plan="high_open",
        next_day_scenarios=next_day_scenarios(),
        strategy_conditions={"required": ("close", "ma5", "ma20")},
    )

    assert plan.action_type == "open"
    assert plan.trigger_price == 10.0
    assert plan.entry_band == (10.0, 10.5)
    assert plan.no_chase is False
    assert plan.pressure == 11.0
    assert plan.invalidation == 9.5
    assert plan.size == 200
    assert plan.sellable_quantity == 500
    assert plan.locked_quantity == 500
    assert plan.intraday_evidence_status == "available"
    assert plan.next_day_plan == "high_open"
    assert plan.executable is True
    assert plan.reason_codes == ()


def test_execution_projection_retains_blocking_reasons_and_disables_execution():
    plan = project_execution_plan(
        action_plan(executable=False),
        portfolio_snapshot(),
        size=200,
        intraday_evidence_status="diverged",
        next_day_plan="flat_open",
    )

    assert plan.executable is False
    assert "risk_veto" in plan.reason_codes
    assert "intraday_evidence_blocked" in plan.reason_codes


def test_execution_projection_rejects_unknown_next_day_plan():
    with pytest.raises(ValueError, match="next_day_plan must be one of"):
        project_execution_plan(
            action_plan(),
            portfolio_snapshot(),
            size=200,
            intraday_evidence_status="available",
            next_day_plan="tomorrow_up",
        )


def test_execution_projection_rejects_untyped_action_mapping():
    with pytest.raises(ValueError, match="canonical ActionPlan"):
        project_execution_plan(
            {  # type: ignore[arg-type]
                "action": "open",
                "entry_band": (10.0, 10.5),
                "no_chase": False,
                "executable": True,
                "reason_codes": (),
            },
            size=100,
            intraday_evidence_status="available",
            next_day_plan="flat_open",
        )


def test_exit_cannot_exceed_t1_sellable_quantity():
    plan = build_action_plan(
        action_plan_id="exit:600000.SH",
        action="exit",
        classification="temporary_exit_watch",
        entry_band=None,
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="long",
        sellable_quantity=100,
        evidence_refs=("evidence:exit",),
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
    )

    execution = project_execution_plan(
        plan,
        size=200,
        sellable_quantity=100,
        locked_quantity=400,
        intraday_evidence_status="available",
        next_day_plan="low_open",
    )

    assert execution.executable is False
    assert "insufficient_sellable_quantity" in execution.reason_codes


def test_single_price_entry_band_is_not_marked_invalid():
    plan = build_action_plan(
        action_plan_id="open:600000.SH:single-price",
        action="open",
        classification="confirmed_entry",
        entry_band=(10.0, 10.0),
        no_chase=False,
        pressure=11.0,
        invalidation=9.5,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
    )

    execution = project_execution_plan(
        plan,
        size=100,
        sellable_quantity=0,
        locked_quantity=0,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
        strategy_conditions={"required": ("close", "ma5")},
    )

    assert execution.executable is True
    assert "invalid_entry_band" not in execution.reason_codes


@pytest.mark.parametrize(
    ("action", "classification"),
    (("reduce", "hold_manage"), ("exit", "temporary_exit_watch")),
)
def test_sell_actions_do_not_require_entry_band(action, classification):
    plan = build_action_plan(
        action_plan_id=f"{action}:600000.SH:no-entry",
        action=action,
        classification=classification,
        entry_band=None,
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="long",
        sellable_quantity=200,
        evidence_refs=("evidence:sell",),
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
    )

    execution = project_execution_plan(
        plan,
        size=100,
        sellable_quantity=200,
        locked_quantity=0,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
    )

    assert execution.executable is True
    assert "required_action_levels_missing" not in execution.reason_codes


# ---------------------------------------------------------------------------
# 批次 43（TODO:425）：执行计划三字段——仓位比例 / 策略条件 / 成交限制
# ---------------------------------------------------------------------------


def test_position_ratio_uses_cost_basis_equity_and_band_mid_reference():
    snapshot = portfolio_snapshot()
    plan = action_plan()
    execution = project_execution_plan(
        plan,
        snapshot,
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
    )
    # 独立复算：权益 = 现金 + 全部 lot 成本；参考价 = 入场区间中点（非 current_price）。
    equity = snapshot.cash_balance + sum(
        lot.cost for position in snapshot.positions for lot in position.lots
    )
    expected_ratio = float((100 * Decimal("10.25")) / equity)
    assert execution.position_ratio is not None
    assert execution.position_ratio["equity_basis"] == "cost_basis"
    assert execution.position_ratio["equity"] == pytest.approx(float(equity))
    assert execution.position_ratio["planned_notional"] == pytest.approx(1025.0)
    assert execution.position_ratio["ratio"] == pytest.approx(expected_ratio)
    assert execution.to_dict()["position_ratio"]["ratio"] == pytest.approx(
        expected_ratio
    )


def test_position_ratio_none_with_reason_when_snapshot_missing():
    execution = project_execution_plan(
        action_plan(),
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
    )
    assert execution.position_ratio is None
    assert "position_ratio_unavailable" in execution.reason_codes


def test_position_ratio_none_when_no_reference_price():
    # 无 entry_band、无 current_price 的 open（不可执行）：比例必须 null 不猜。
    plan = build_action_plan(
        action_plan_id="open:600000.SH:no-price",
        action="open",
        classification="confirmed_entry",
        entry_band=None,
        no_chase=False,
        pressure=None,
        invalidation=None,
        position_precondition="flat",
        evidence_refs=("evidence:entry",),
        blocking_reasons=("risk_veto",),
        generated_at=ts(2, 15),
        as_of=ts(2, 14, 55),
        source="hithink",
        data_date="2026-09-02",
        confidence=0.8,
    )
    execution = project_execution_plan(
        plan,
        portfolio_snapshot(),
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
    )
    assert execution.position_ratio is None
    assert "position_ratio_unavailable" in execution.reason_codes


def test_strategy_conditions_carried_and_validated():
    conditions = {
        "required": ("close", "ma5"),
        "supporting": ("relative_strength",),
        "veto": ("limit_down_pool",),
    }
    execution = project_execution_plan(
        action_plan(),
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
        strategy_conditions=conditions,
    )
    assert execution.strategy_conditions == {
        "required": ("close", "ma5"),
        "supporting": ("relative_strength",),
        "veto": ("limit_down_pool",),
    }
    assert execution.to_dict()["strategy_conditions"]["required"] == ["close", "ma5"]
    # 缺省键补空，不静默丢。
    minimal = project_execution_plan(
        action_plan(),
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
        strategy_conditions={"required": ("close",)},
    )
    assert minimal.strategy_conditions == {
        "required": ("close",),
        "supporting": (),
        "veto": (),
    }
    with pytest.raises(ValueError):
        project_execution_plan(
            action_plan(),
            size=100,
            intraday_evidence_status="available",
            next_day_plan="flat_open",
            next_day_scenarios=next_day_scenarios(),
            strategy_conditions={"bogus": ("x",)},
        )


def test_open_or_add_without_strategy_conditions_is_blocked():
    for action, classification in (
        ("open", "confirmed_entry"),
        ("add", "confirmed_entry"),
    ):
        plan = build_action_plan(
            action_plan_id=f"{action}:600000.SH:no-conds",
            action=action,
            classification=classification,
            entry_band=(10.0, 10.5),
            no_chase=False,
            pressure=11.0,
            invalidation=9.5,
            position_precondition="flat",
            sellable_quantity=200,
            evidence_refs=("evidence:entry",),
            generated_at=ts(2, 15),
            as_of=ts(2, 14, 55),
            source="hithink",
            data_date="2026-09-02",
            confidence=0.8,
        )
        execution = project_execution_plan(
            plan,
            size=100,
            sellable_quantity=200,
            locked_quantity=0,
            intraday_evidence_status="available",
            next_day_plan="flat_open",
            next_day_scenarios=next_day_scenarios(),
        )
        assert "strategy_conditions_missing" in execution.reason_codes
        assert execution.executable is False


def test_execution_constraints_reported_and_never_gating():
    constraints = {
        "board": "main",
        "daily_limit_pct": "0.10",
        "limit_moves_to_stop": "1",
        "t1_locked": True,
    }
    without = project_execution_plan(
        action_plan(),
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
    )
    with_c = project_execution_plan(
        action_plan(),
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
        next_day_scenarios=next_day_scenarios(),
        execution_constraints=constraints,
    )
    assert with_c.to_dict()["execution_constraints"] == constraints
    # 纯报告：executable 与 reason_codes 不因约束存在而变化。
    assert with_c.executable == without.executable
    assert with_c.reason_codes == without.reason_codes
    with pytest.raises(ValueError):
        project_execution_plan(
            action_plan(),
            size=100,
            intraday_evidence_status="available",
            next_day_plan="flat_open",
            next_day_scenarios=next_day_scenarios(),
            execution_constraints="not-a-mapping",  # type: ignore[arg-type]
        )
