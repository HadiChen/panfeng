"""自动止损退出接执行链：心跳 stop ruling → v2 退出计划 → paper 卖单。"""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.execution.orders import (
    PaperAccountState,
    PositionState,
    build_paper_orders,
)
from panfeng.execution.broker import SessionBar, match_orders
from tests.test_portfolio_resolution import candidate, persisted_project, resolve

GENERATED_AT = datetime(2026, 9, 16, 7, 0, tzinfo=timezone.utc)
TRADE_DATE = "2026-09-16"


def _gate() -> SourceGate:
    return SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date=TRADE_DATE,
    )


def _exit_ruling(symbol: str = "600000.SH") -> dict[str, object]:
    return {
        "position_stop_state": "confirmed_breakdown",
        "position_action": "exit_available",
        "stop_policy_id": f"heartbeat:{TRADE_DATE}:{symbol}",
        "add_allowed": False,
        "t_allowed": False,
        "role": "core_position",
        "strategy_id": "trend_core",
        "executable_quantity": 500,
        "requested_exit_quantity": 500,
        "blocked_quantity": 0,
        "blocked_reason": None,
        "ledger_conflict": False,
        "current_price": 10.0,
    }


def _run(tmp_path: Path, rulings: dict[str, dict[str, object]], *, as_of=None):
    database = persisted_project(tmp_path)
    resolution = resolve(database, as_of=as_of, trade_date=date(2026, 9, 16))
    result = run_minimal_v2_pipeline(
        run_id="run-stop-exit",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "1" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        stop_rulings=rulings,
    )
    return resolution, result.bundle.to_dict()


def test_exit_available_ruling_becomes_exit_plan_and_paper_sell_order(tmp_path: Path):
    resolution, report = _run(tmp_path, {"600000.SH": _exit_ruling()})
    payload = report["payload"]

    # 持仓为空候选池也能产出动作：自动止损不依赖当日候选生成。
    assert [c["candidate_id"] for c in payload["strategy_candidates"]] == [
        "run-stop-exit:600000.SH:stop-exit-candidate"
    ]
    action = payload["position_actions"][0]
    assert action["action_type"] == "exit"
    assert action["classification"] == "temporary_exit_watch"
    # 候选与动作计划的 setup_type 必须同口径，避免审计/筛选时读到两个值
    assert (
        payload["strategy_candidates"][0]["setup_type"]
        == action["setup_type"]
        == "watch_or_reject"
    )
    assert action["sellable_quantity"] == 500
    assert action["reason_codes"] == ["execution_plan_pending"]

    plan = payload["execution_plans"][0]
    assert plan["symbol"] == "600000.SH"
    assert plan["plan"]["action_type"] == "exit"
    assert plan["plan"]["order_side"] == "sell"
    assert plan["plan"]["size"] == 500
    assert plan["plan"]["trigger_price"] == 10.0
    assert plan["plan"]["reason_codes"] == ["execution_plan_pending"]

    budgets = payload["account_constraints"]["budget_decisions"]
    assert [(b["symbol"], b["status"], b["proposed_quantity"]) for b in budgets] == [
        ("600000.SH", "proposed", 500)
    ]

    account = PaperAccountState(
        account_id="paper-account-001",
        cash_available=Decimal("9000"),
        cash_reserved=Decimal("0"),
        risk_budget=Decimal("200"),
        used_risk_budget=Decimal("0"),
        total_risk_budget=Decimal("600"),
        max_positions=6,
        positions={
            "600000.SH": PositionState(
                symbol="600000.SH",
                total_quantity=500,
                sellable_quantity=500,
                locked_quantity=0,
            )
        },
    )
    batch = build_paper_orders(
        report,
        account=account,
        policy=resolution.budget_policy,
        trade_date=TRADE_DATE,
        session="intraday",
        created_at=GENERATED_AT.isoformat(),
    )
    assert batch.rejections == ()
    assert len(batch.orders) == 1
    order = batch.orders[0]
    assert (order.side, order.intent, order.quantity) == ("sell", "exit", 500)
    assert (order.role, order.strategy_id) == ("core_position", "trend_core")
    assert order.reference_price == Decimal("10.0")

    fills = match_orders(
        (order,),
        account=account,
        policy=resolution.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("10.0"),
                open=Decimal("10.0"),
            )
        },
        trade_date=TRADE_DATE,
        fill_basis="close",
    )
    assert [f.reason_code for f in fills.rejections] == []
    assert len(fills.fills) == 1
    fill = fills.fills[0]
    assert (fill.side, fill.quantity, fill.role, fill.strategy_id) == (
        "sell",
        500,
        "core_position",
        "trend_core",
    )


def test_stop_exit_takes_precedence_over_same_symbol_candidate(tmp_path: Path):
    database = persisted_project(tmp_path)
    resolution = resolve(database)
    result = run_minimal_v2_pipeline(
        run_id="run-stop-exit-override",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "2" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (candidate("600000.SH"),),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        stop_rulings={"600000.SH": _exit_ruling()},
    )
    payload = result.bundle.to_dict()["payload"]
    assert [p["symbol"] for p in payload["execution_plans"]] == ["600000.SH"]
    assert payload["execution_plans"][0]["plan"]["action_type"] == "exit"
    assert [a["action_type"] for a in payload["position_actions"]] == ["exit"]
    assert [c["candidate_id"] for c in payload["strategy_candidates"]] == [
        "run-stop-exit-override:600000.SH:stop-exit-candidate"
    ]


def test_a_t1_locked_lot_is_not_synthesized_into_a_sell(tmp_path: Path):
    database = persisted_project(tmp_path)
    resolution = resolve(
        database,
        trade_date=date(2026, 9, 15),
        as_of=datetime(2026, 9, 15, 15, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
    )
    result = run_minimal_v2_pipeline(
        run_id="run-stop-exit-locked",
        trade_date="2026-09-15",
        generated_at=datetime(2026, 9, 15, 7, 0, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "3" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        stop_rulings={"600000.SH": _exit_ruling()},
    )
    payload = result.bundle.to_dict()["payload"]
    assert [a["action_type"] for a in payload["position_actions"]] == ["no_action"]
    assert payload["execution_plans"] == [] or all(
        p["plan"]["action_type"] != "exit" for p in payload["execution_plans"]
    )
    assert payload["strategy_candidates"] == []


def test_ledger_conflict_or_missing_price_blocks_synthetic_exit(tmp_path: Path):
    for override in (
        {"ledger_conflict": True},
        {"current_price": None},
        {"position_action": "hold_manage"},
    ):
        case = tmp_path / "_".join(f"{k}-{v}" for k, v in override.items())
        case.mkdir()
        ruling = {**_exit_ruling(), **override}
        _resolution, report = _run(case, {"600000.SH": ruling})
        payload = report["payload"]
        assert [a["action_type"] for a in payload["position_actions"]] == ["no_action"]
        assert payload["strategy_candidates"] == []
