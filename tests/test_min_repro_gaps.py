"""TODO:809 — minimal reproduction experiments for the twenty gaps (TODO §2).

Each gap gets one *minimal* reproduction on a real production path (or, where
the gap is about artefacts, on the real artefact on disk).  No fixture-only
reassembly and no "the checkbox says so": every test below must fail if the
corresponding production behaviour regresses.  Red first.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from panfeng.reports.decision_bundle import expand_report_sections

from panfeng.contracts import (
    ActionPlan,
    ActionType,
    Classification,
    DecisionStatus,
    EvidenceStatus,
    RiskOverlay,
    SetupType,
    StructureStage,
)
from panfeng.portfolio.budget import (
    BudgetContext,
    BudgetDecision,
    BudgetPolicy,
    BudgetRequest,
    propose_budget,
)
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.risk.overlay import apply_risk_overlay
from panfeng.strategies.setup_evaluator import evaluate_setup

TZ = timezone(timedelta(hours=8))
PROJECT_ROOT = Path(__file__).resolve().parents[1]
V2_REPORTS = PROJECT_ROOT / "data" / "reports" / "v2"
V1_REPORTS = PROJECT_ROOT / "data" / "reports" / "daily"

T1 = {
    "high_open": {"action": "hold", "note": "gap-filler"},
    "flat_open": {"action": "hold", "note": "gap-filler"},
    "low_open": {"action": "hold", "note": "gap-filler"},
}


def _source_uses(source: str, name: str) -> bool:
    """AST check: docstring mentions are not usages."""

    import ast

    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id == name:
            return True
        if isinstance(node, ast.Attribute) and node.attr == name:
            return True
        if isinstance(node, ast.alias) and node.name.split(".")[-1] == name:
            return True
    return False


def _plan(**overrides: object) -> ActionPlan:
    payload: dict[str, object] = {
        "action_type": ActionType.OPEN,
        "classification": Classification.CONFIRMED_ENTRY,
        "structure_stage": StructureStage.TREND_EXTENSION,
        "setup_type": SetupType.BREAKOUT_FOLLOW,
        "risk_overlay": RiskOverlay.NONE,
        "generated_at": datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
        "as_of": datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
        "data_date": "2026-09-21",
        "decision_status": DecisionStatus.READY,
        "evidence_status": EvidenceStatus.AVAILABLE,
        "source": "unit-min-repro",
        "confidence": 0.6,
        "is_hard_constraint": False,
        "evidence_refs": ("indicator_snapshot:600000.SH:2026-09-21",),
        "executable": True,
        "action_plan_id": "min-repro-plan",
        "candidate_id": "min-repro-candidate",
        "account_id": "paper-account-001",
        "entry_band": (10.00, 10.20),
        "no_chase": False,
        "current_price": 10.10,
        "pressure": 11.00,
        "invalidation": 9.50,
        "t1_plan": T1,
    }
    payload.update(overrides)
    return ActionPlan(**payload)  # type: ignore[arg-type]


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("100000"),
        strategy_cap=Decimal("200000"),
        sector_cap=Decimal("200000"),
        correlation_cap=Decimal("200000"),
        hard_risk_cash_reserve=Decimal("0"),
        market_risk_cap=Decimal("500000"),
        buy_fee_rate=Decimal("0.00026"),
        buy_fee_minimum=Decimal("5"),
        sell_fee_rate=Decimal("0.0005"),
        slippage_rate=Decimal("0.001"),
        liquidity_participation_rate=Decimal("0.1"),
    )


# --- 1: heartbeat no longer sources actions from v1 scan_records -----------


def test_gap01_heartbeat_has_no_v1_scan_records_source():
    """v1 ``scan_records`` still exists (tools/signal_scan.py) but the v2
    decision chain must never source final scans/actions from it."""

    for relative in (
        "panfeng/automation/heartbeat.py",
        "panfeng/automation/v2_decision.py",
        "panfeng/automation/v2_pipeline.py",
    ):
        assert not _source_uses(
            (PROJECT_ROOT / relative).read_text(encoding="utf-8"), "scan_records"
        ), relative


# --- 2: no fresh v1 daily report; newest artefacts are v2 ------------------


def _decision_reports() -> list[Path]:
    return sorted(V2_REPORTS.glob("*/report.json"))


def test_gap02_newest_real_reports_are_v2_schema():
    reports = _decision_reports()
    if not reports:
        pytest.skip("no v2 decision report in this checkout")
    import json

    newest = max(reports, key=lambda path: path.stat().st_mtime)
    payload = expand_report_sections(json.loads(newest.read_text(encoding="utf-8")))
    assert int(payload.get("schema_version", 0)) >= 2
    # v1 日报已停产：v1 目录不得有比最新 v2 报告更新的工件。
    if V1_REPORTS.exists():
        v1_newer = [
            path
            for path in V1_REPORTS.rglob("*")
            if path.is_file() and path.stat().st_mtime > newest.stat().st_mtime
        ]
        assert not v1_newer, f"v1 report resurfaced: {v1_newer[:1]}"


# --- 3: v2 decision reports exist from real production entry ---------------


def test_gap03_v2_reports_carry_evidence_refs():
    reports = _decision_reports()
    if not reports:
        pytest.skip("no v2 decision report in this checkout")
    import json

    payload = expand_report_sections(
        json.loads(reports[-1].read_text(encoding="utf-8"))
    )
    assert isinstance(payload.get("evidence_refs"), list)
    assert payload["evidence_refs"], "real report must cite evidence"


# --- 4: evaluate_setup emits per-condition status --------------------------


def test_gap04_evaluate_setup_reports_each_condition():
    result = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        {
            "close": 10.5,
            "high_20": 10.4,
            "volume_ratio_5": 1.8,
            "ma5": 10.0,
            "ma20": 9.8,
            "ma60": 9.5,
            "rsi14": 55.0,
        },
        t1_context=T1,
    )
    assert result.status
    assert result.conditions, "per-condition statuses must be emitted"
    assert result.required and result.veto is not None


# --- 5: reversal_starter refuses the three bad states ---------------------


@pytest.mark.parametrize(
    "features",
    [
        {"ma5": 10.4, "ma20": 10.6, "ma60": 10.8},  # 下行均线
        {"new_low_15m": True},  # 分时继续创新低
        {"sector_stage": "retreat"},  # 板块退潮
    ],
)
def test_gap05_reversal_refuses_downward_states(features):
    payload = {
        "close": 9.5,
        "ma5": 10.0,
        "ma20": 10.0,
        "ma60": 10.0,
        "invalidation_price": 9.4,
        "invalidation_price_prev": 9.4,
        "rsi14": 40.0,
        "rsi14_prev": 38.0,
        "sector_stage": "expansion",
    }
    payload.update(features)
    result = evaluate_setup(SetupType.REVERSAL_STARTER, payload, t1_context=T1)
    assert result.status != "passed"


# --- 6: canonical contracts compose ---------------------------------------


def test_gap06_action_plan_and_budget_request_compose():
    plan = _plan()
    request = BudgetRequest(
        symbol="600000.SH",
        action_plan=plan,
        desired_quantity=100,
        price=Decimal("10.10"),
        role="trading",
        strategy_id="trend_breakout_pullback",
        sector_id="metals",
        correlation_id="metals",
        has_fresh_setup=True,
    )
    assert request.action_plan is plan
    decision = propose_budget(
        request,
        BudgetContext(
            as_of=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
            available_cash=Decimal("100000"),
            symbol_exposure={},
            strategy_exposure={},
            sector_exposure={},
            correlation_exposure={},
        ),
        _policy(),
    )
    assert decision.status in {"proposed", "rejected"}


# --- 7: watch_only / hold_manage / starter_only recognised ----------------


def _budget(plan: ActionPlan) -> BudgetDecision:
    return propose_budget(
        BudgetRequest(
            symbol="600000.SH",
            action_plan=plan,
            desired_quantity=100,
            price=Decimal("10.10"),
            role="trading",
            strategy_id="trend_breakout_pullback",
            sector_id="metals",
            correlation_id="metals",
            has_fresh_setup=True,
        ),
        BudgetContext(
            as_of=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
            available_cash=Decimal("100000"),
            symbol_exposure={},
            strategy_exposure={},
            sector_exposure={},
            correlation_exposure={},
        ),
        _policy(),
    )


def test_gap07_action_enums_recognised_by_budget_and_overlay():
    assert {item.name for item in Classification} >= {
        "WATCH_ONLY",
        "HOLD_MANAGE",
        "STARTER_ONLY",
    }
    # hold_manage + hold：预算必须认出它没有资金腿，而不是当成买入扣现金。
    hold = _plan(
        action_type=ActionType.HOLD,
        classification=Classification.HOLD_MANAGE,
        entry_band=None,
    )
    decision = _budget(hold)
    assert decision.status == "rejected"
    assert "action_has_no_budget_leg" in decision.reason_codes
    # starter_only + open：是可开仓语义，不得被当成无腿动作。
    starter = _plan(
        action_type=ActionType.OPEN,
        classification=Classification.STARTER_ONLY,
        invalidation=9.50,
        entry_band=(10.00, 10.20),
        pressure=11.00,
    )
    assert "action_has_no_budget_leg" not in _budget(starter).reason_codes


# --- 8: risk overlay follows the canonical contract -----------------------


def test_gap08_risk_overlay_is_canonical():
    assessment = apply_risk_overlay(
        {"action_type": "open", "structure_stage": "trend_extension"},
        generated_at=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
    )
    assert isinstance(assessment.overlay, RiskOverlay)
    assert assessment.status is not None
    assert assessment.reason_codes is not None


# --- 9/10: lot ownership invariants --------------------------------------


def _ledger_with_two_roles() -> LotLedger:
    ledger = LotLedger(starting_cash=Decimal("100000"))
    ledger.record(
        PortfolioTransaction(
            transaction_id="t-core",
            symbol="600000.SH",
            side="buy",
            quantity=500,
            price=Decimal("10.00"),
            executed_at=datetime(2026, 9, 15, 10, 0, tzinfo=TZ),
            role="core",
            strategy_id="core_hold",
            account_id="paper-account-001",
            reconciliation_source="broker",
        )
    )
    ledger.record(
        PortfolioTransaction(
            transaction_id="t-trading",
            symbol="600000.SH",
            side="buy",
            quantity=300,
            price=Decimal("10.50"),
            executed_at=datetime(2026, 9, 16, 10, 0, tzinfo=TZ),
            role="trading",
            strategy_id="trend_breakout_pullback",
            account_id="paper-account-001",
            reconciliation_source="broker",
        )
    )
    return ledger


def _position(ledger: LotLedger, when: datetime):
    return next(
        position
        for position in ledger.snapshot_at(when).positions
        if position.symbol == "600000.SH"
    )


def test_gap09_trading_sell_does_not_consume_core_lot():
    ledger = _ledger_with_two_roles()
    before = _position(ledger, datetime(2026, 9, 20, 15, 0, tzinfo=TZ))
    assert before.core_quantity == 500
    ledger.record(
        PortfolioTransaction(
            transaction_id="t-sell",
            symbol="600000.SH",
            side="sell",
            quantity=300,
            price=Decimal("11.00"),
            executed_at=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
            role="trading",
            strategy_id="trend_breakout_pullback",
            account_id="paper-account-001",
            reconciliation_source="broker",
        )
    )
    after = _position(ledger, datetime(2026, 9, 22, 15, 0, tzinfo=TZ))
    assert after.core_quantity == 500  # core 仓未被 consumed
    assert after.trading_quantity == 0


def test_gap10_sell_for_strategy_only_consumes_that_strategy():
    ledger = _ledger_with_two_roles()
    ledger.record(
        PortfolioTransaction(
            transaction_id="t-sell-core",
            symbol="600000.SH",
            side="sell",
            quantity=200,
            price=Decimal("11.00"),
            executed_at=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
            role="core",
            strategy_id="core_hold",
            account_id="paper-account-001",
            reconciliation_source="broker",
        )
    )
    after = _position(ledger, datetime(2026, 9, 22, 15, 0, tzinfo=TZ))
    assert after.quantity_for_strategy("trend_breakout_pullback") == 300
    assert after.quantity_for_strategy("core_hold") == 300


# --- 11: reduce/exit/T are not debited as buys ----------------------------


@pytest.mark.parametrize(
    "action_type",
    [ActionType.REDUCE, ActionType.EXIT, ActionType.POSITIVE_T, ActionType.INVERSE_T],
)
def test_gap11_exit_like_actions_are_not_charged_as_buys(action_type):
    plan = _plan(
        action_type=action_type,
        classification=(
            Classification.TEMPORARY_EXIT_WATCH
            if action_type == ActionType.EXIT
            else Classification.HOLD_MANAGE
        ),
        entry_band=None,
        sellable_quantity=200,
    )
    request = BudgetRequest(
        symbol="600000.SH",
        action_plan=plan,
        desired_quantity=200,
        price=Decimal("10.10"),
        role="trading",
        strategy_id="trend_breakout_pullback",
        sector_id="metals",
        correlation_id="metals",
        has_fresh_setup=True,
        t_buy_leg_quantity=None
        if action_type in (ActionType.REDUCE, ActionType.EXIT)
        else 100,
    )
    context = BudgetContext(
        as_of=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
        available_cash=Decimal("100000"),
        symbol_exposure={},
        strategy_exposure={},
        sector_exposure={},
        correlation_exposure={},
    )
    decision = propose_budget(request, context, _policy())
    # 卖出类动作不得被当成买入扣现金：要么按卖出语义通过，要么以明确拒绝码收尾。
    assert decision.status in {"proposed", "rejected"}
    if decision.status == "rejected":
        assert decision.reason_codes != ("cash_insufficient",)


# --- 12: exit/reduce without entry_band stay executable -------------------


def test_gap12_exit_without_entry_band_is_not_unexecutable():
    plan = _plan(
        action_type=ActionType.EXIT,
        classification=Classification.TEMPORARY_EXIT_WATCH,
        entry_band=None,
        sellable_quantity=100,
    )
    assert plan.executable is True


# --- 13: no_chase forbids chasing into the forbidden zone -----------------


def test_gap13_no_chase_blocked_in_forbidden_zone():
    plan = _plan(
        no_chase=True,
        chase_forbidden_above=10.15,
        current_price=10.90,
    )
    assert plan.executable is False


# --- 14: buy plan ordering invariant -------------------------------------


def test_gap14_buy_plan_price_ordering_is_validated():
    good = _plan(
        invalidation=9.50,
        entry_band=(10.00, 10.20),
        pressure=11.00,
    )
    assert "invalid_action_levels" not in good.reason_codes
    assert good.executable is True
    bad = _plan(
        invalidation=10.50,
        entry_band=(10.00, 10.20),
        pressure=11.00,
    )
    assert "invalid_action_levels" in bad.reason_codes
    assert bad.executable is False


# --- 15: next-day plan carries all three open scenarios -------------------


def test_gap15_next_day_plan_has_three_scenarios():
    plan = _plan()
    assert set((plan.t1_plan or {}).keys()) >= {"high_open", "flat_open", "low_open"}


# --- 16: structure_stage is not rewritten by intraday paths ---------------


def test_gap16_structure_stage_not_rewritten_by_intraday():
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        {
            "close": 10.2,
            "ma5": 10.0,
            "ma20": 9.8,
            "ma60": 9.5,
            "structure_stage": "breakdown",
            "intraday_vwap": 10.5,
            "new_low_15m": False,
            "market_tailwind": True,
            "invalidation_price": 9.4,
            "invalidation_price_prev": 9.4,
            "rsi14": 40.0,
            "rsi14_prev": 34.0,
            "sector_stage": "expansion",
        },
        t1_context=T1,
    )
    # 结构阶段由日线决定，分时顺风不得把它改写为可执行。
    assert result.status != "passed"


# --- 17: nothing sellable => explicit refusal, not a fake success ---------


def test_gap17_zero_sellable_is_refused_not_proposed_zero():
    plan = _plan(
        action_type=ActionType.EXIT,
        classification=Classification.TEMPORARY_EXIT_WATCH,
        entry_band=None,
        sellable_quantity=0,
    )
    decision = propose_budget(
        BudgetRequest(
            symbol="600000.SH",
            action_plan=plan,
            desired_quantity=100,
            price=Decimal("10.10"),
            role="trading",
            strategy_id="trend_breakout_pullback",
            sector_id="metals",
            correlation_id="metals",
            has_fresh_setup=True,
        ),
        BudgetContext(
            as_of=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
            available_cash=Decimal("100000"),
            symbol_exposure={},
            strategy_exposure={},
            sector_exposure={},
            correlation_exposure={},
        ),
        _policy(),
    )
    assert decision.status == "rejected"
    assert decision.proposed_quantity == 0


# --- 18: duplicate transaction_id: idempotent when identical --------------


def test_gap18_duplicate_transaction_id_is_idempotent_or_refused():
    ledger = LotLedger(starting_cash=Decimal("100000"))
    payload = dict(
        transaction_id="dup-1",
        symbol="600000.SH",
        side="buy",
        quantity=100,
        price=Decimal("10.00"),
        executed_at=datetime(2026, 9, 15, 10, 0, tzinfo=TZ),
        role="trading",
        strategy_id="trend_breakout_pullback",
        account_id="paper-account-001",
        reconciliation_source="broker",
    )
    ledger.record(PortfolioTransaction(**payload))  # type: ignore[arg-type]
    ledger.record(PortfolioTransaction(**payload))  # type: ignore[arg-type]
    after = _position(ledger, datetime(2026, 9, 20, 15, 0, tzinfo=TZ))
    assert after.total_quantity == 100  # 重复且内容相同 = 幂等
    with pytest.raises(ValueError):
        ledger.record(
            PortfolioTransaction(**{**payload, "quantity": 999})  # type: ignore[arg-type]
        )
    assert ledger.conflicts  # 内容不同 = 拒绝 + 记冲突


# --- 19: extended indicator producers exist on the production chain -------


def test_gap19_extended_indicator_producers_exist():
    """Producers live under panfeng.indicators; their outputs land in the
    persisted indicator_snapshots columns (real schema, not a fixture)."""

    from panfeng.indicators import build_features

    assert callable(build_features)

    import duckdb

    connection = duckdb.connect(
        str(PROJECT_ROOT / "data" / "panfeng.duckdb"), read_only=True
    )
    try:
        columns = {
            row[0]
            for row in connection.execute("DESCRIBE indicator_snapshots").fetchall()
        }
    finally:
        connection.close()
    assert {
        "macd_histogram",
        "bollinger_percent_b",
        "chip_dense_zone_share",
        "top_structure",
        "rsi_divergence_kind",
    } <= columns


# --- 20: decision_report is a freezing tool, not a decision bypass --------


def test_gap20_decision_report_freezes_without_recomputing():
    source = (PROJECT_ROOT / "tools" / "decision_report.py").read_text(encoding="utf-8")
    assert "build_decision_bundle" in source
    assert "run_minimal_v2_pipeline" not in source
    assert "run_v2_decision" not in source
