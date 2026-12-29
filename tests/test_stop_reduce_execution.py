"""Batch 65 (G1): dynamic reduce sizing, suspected_breakdown & TEMPORARY_EXIT."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import (
    CandidateClassification,
    Classification,
    EvidenceStatus,
    HoldingAccount,
    RiskOverlay,
    SetupType,
    SourceGate,
    StructureStage,
)
from panfeng.data.time_context import TradingCalendar
from panfeng.execution.broker import SessionBar, match_orders
from panfeng.execution.orders import (
    PaperAccountState,
    PositionState,
    build_paper_orders,
    plan_is_fillable,
)
from panfeng.execution.settlement import settle_fills
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding, resolve_portfolio
from panfeng.stop.actions import (
    HoldingContext,
    RoleHolding,
    compute_dynamic_reduce_quantity,
    decide_position_actions,
)
from panfeng.storage.duckdb_store import DuckDBStore

CST = ZoneInfo("Asia/Shanghai")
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


def _policy() -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal("100000"),
        strategy_cap=Decimal("100000"),
        sector_cap=Decimal("100000"),
        correlation_cap=Decimal("100000"),
        hard_risk_cash_reserve=Decimal("1000"),
        buy_fee_rate=Decimal("0.00026"),
        buy_fee_minimum=Decimal("5"),
        sell_fee_rate=Decimal("0.0005"),
        slippage_rate=Decimal("0.001"),
    )


def _make_db(
    tmp_path: Path,
    lots: list[dict[str, Any]],
    *,
    cash: float = 50000.0,
    equity: float = 100000.0,
    risk_budget: float = 1000.0,
) -> Path:
    db = tmp_path / "paper.duckdb"
    transactions: list[dict[str, Any]] = []
    starting = Decimal(str(equity))
    spent = Decimal("0")
    for idx, lot in enumerate(lots):
        fee = Decimal("5")
        spent += Decimal(str(lot["quantity"])) * Decimal(str(lot["price"])) + fee
        transactions.append(
            {
                "transaction_id": lot.get("transaction_id", f"tx-{idx}"),
                "symbol": lot["symbol"],
                "side": "buy",
                "quantity": lot["quantity"],
                "price": str(lot["price"]),
                "fee": str(fee),
                "executed_at": lot.get("executed_at", "2026-09-14T14:57:00+08:00"),
                "role": lot["role"],
                "holding_horizon": lot.get("holding_horizon", "swing_position"),
                "strategy_id": lot["strategy_id"],
                "reconciliation_source": "paper_simulation",
                "source_action_id": lot.get("source_action_id", f"act-{idx}"),
            }
        )
    actual_cash = starting - spent
    payload = {
        "account": {
            "account_id": "paper-account-001",
            "starting_cash": str(starting),
            "cash_available": str(actual_cash),
            "cash_reserved": "1000",
            "total_equity": str(starting),
            "risk_budget": str(risk_budget),
            "total_risk_budget": str(risk_budget * 3),
            "used_risk_budget": "0",
            "snapshot_at": "2026-09-15T15:00:00+08:00",
            "version": 1,
            "reconciliation_status": "reconciled",
        },
        "transactions": transactions,
    }
    calendar = TradingCalendar(
        {
            d: ("preopen", "intraday", "close")
            for d in ("2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17")
        }
    )
    with DuckDBStore(db) as store:
        for bar_date in ("2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17"):
            store.connection.execute(
                """INSERT INTO daily_bars
                (thscode, trade_date, open, high, low, close, volume, turnover,
                 source, adjust, ingested_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                [
                    "600000.SH",
                    bar_date,
                    10.0,
                    10.0,
                    10.0,
                    10.0,
                    1000,
                    10000.0,
                    "hithink",
                    "none",
                ],
            )
        PortfolioRepository(store).save(
            import_account_snapshot(payload, calendar=calendar)
        )
    return db


def _resolve(db: Path):
    binding = PortfolioBinding(
        account_id="paper-account-001",
        budget_policy=_policy(),
        sector_by_symbol={"600000.SH": "881155.TI"},
    )
    with DuckDBStore(db, read_only=True) as store:
        return resolve_portfolio(
            connection=store.connection,
            binding=binding,
            trade_date=date(2026, 9, 16),
            as_of=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
        )


def _reduce_ruling(
    symbol: str = "600000.SH",
    *,
    current_price: float = 9.94,
    structural_stop: float = 10.00,
    disaster_stop: float = 9.60,
    executable_quantity: int = 200,
    strategy_id: str = "range_pullback",
    ledger_conflict: bool = False,
) -> dict[str, Any]:
    return {
        "position_stop_state": "suspected_breakdown",
        "position_action": "prepare_reduce_trading",
        "stop_policy_id": f"heartbeat:{TRADE_DATE}:{symbol}",
        "add_allowed": False,
        "t_allowed": False,
        "role": "trading_position",
        "strategy_id": strategy_id,
        "executable_quantity": executable_quantity,
        "requested_exit_quantity": executable_quantity,
        "blocked_quantity": 0,
        "blocked_reason": None,
        "ledger_conflict": ledger_conflict,
        "current_price": current_price,
        "structural_stop": structural_stop,
        "disaster_stop": disaster_stop,
    }


def _candidate(symbol: str, *, close: float = 9.94) -> dict[str, Any]:
    return {
        "candidate_id": f"{symbol}:{TRADE_DATE}:ma_pullback_confirm",
        "code": symbol,
        "symbol": symbol,
        "name": symbol,
        "asset_type": "stock",
        "strategy_id": "range_pullback",
        "strategy_version": "1.0.0",
        "structure_stage": StructureStage.TREND_PULLBACK.value,
        "signal_stage": StructureStage.TREND_PULLBACK.value,
        "setup_type": SetupType.MA_PULLBACK_CONFIRM.value,
        "setup": {"setup_type": SetupType.MA_PULLBACK_CONFIRM.value},
        "classification": Classification.CONFIRMED_ENTRY.value,
        "candidate_classification": CandidateClassification.TODAY_ACTIONABLE.value,
        "current_price": close,
        "entry_band": [close - 0.1, close + 0.1],
        "trigger_price": close,
        "pressure": close + 1.0,
        "invalidation": close - 0.5,
        "invalidation_price": close - 0.5,
        "no_chase": False,
        "ma5": close + 0.5,
        "ma20": close + 0.8,
        "ma60": close - 1.0,
        "atr": 0.3,
        "sector_id": "881155.TI",
        "sector_stage": "right_side_confirmed",
        "market_regime": "trend",
        "has_position": True,
        "has_fresh_setup": False,
        "reason_codes": [],
        "evidence_refs": [f"fact:signal_input:{TRADE_DATE}:{symbol}"],
        "trade_date": TRADE_DATE,
        "generated_at": GENERATED_AT.isoformat(),
    }


# ---------------------------------------------------------------------------
# 1. Dynamic reduce sizing math
# ---------------------------------------------------------------------------


def test_dynamic_reduce_single_lot_clears_full_lot() -> None:
    sizing = compute_dynamic_reduce_quantity(
        sellable_quantity=100,
        current_price=Decimal("29.10"),
        structural_stop=Decimal("29.20"),
        disaster_stop=Decimal("28.00"),
        risk_budget=Decimal("1000"),
    )
    assert sizing.quantity == 100
    assert sizing.single_lot_exit is True
    assert sizing.risk_cap_triggered is False


def test_dynamic_reduce_shallow_and_deep_breach() -> None:
    shallow = compute_dynamic_reduce_quantity(
        sellable_quantity=1000,
        current_price=Decimal("9.94"),
        structural_stop=Decimal("10.00"),
        disaster_stop=Decimal("9.60"),
        risk_budget=Decimal("2000"),
    )
    assert shallow.breach_depth == Decimal("0.15")
    assert shallow.quantity == 200
    assert shallow.depth_quantity == 200
    assert shallow.risk_cap_triggered is False
    assert shallow.single_lot_exit is False

    deep = compute_dynamic_reduce_quantity(
        sellable_quantity=1000,
        current_price=Decimal("9.70"),
        structural_stop=Decimal("10.00"),
        disaster_stop=Decimal("9.60"),
        risk_budget=Decimal("2000"),
    )
    assert deep.breach_depth == Decimal("0.75")
    assert deep.quantity == 800
    assert deep.risk_cap_triggered is False


def test_dynamic_reduce_minimum_one_lot_at_structural_line() -> None:
    sizing = compute_dynamic_reduce_quantity(
        sellable_quantity=1000,
        current_price=Decimal("10.00"),
        structural_stop=Decimal("10.00"),
        disaster_stop=Decimal("9.60"),
    )
    assert sizing.breach_depth == Decimal("0")
    assert sizing.quantity == 100


def test_dynamic_reduce_risk_cap_guardrail_increases_cut() -> None:
    sizing = compute_dynamic_reduce_quantity(
        sellable_quantity=5000,
        current_price=Decimal("19.90"),
        structural_stop=Decimal("20.00"),
        disaster_stop=Decimal("19.00"),
        risk_budget=Decimal("1000"),
    )
    # depth = 0.10 -> 5 lots = 500; remaining 4500 * 0.90 = 4050 > 1000.
    # max keep lots = floor(1000 / (0.90 * 100)) = 11 lots -> cut 39 lots = 3900.
    assert sizing.depth_quantity == 500
    assert sizing.risk_cap_quantity == 3900
    assert sizing.quantity == 3900
    assert sizing.risk_cap_triggered is True


def test_dynamic_reduce_zero_when_locked_and_rejects_bad_geometry() -> None:
    locked = compute_dynamic_reduce_quantity(
        sellable_quantity=0,
        current_price=Decimal("9.94"),
        structural_stop=Decimal("10.00"),
        disaster_stop=Decimal("9.60"),
    )
    assert locked.quantity == 0
    with pytest.raises(ValueError):
        compute_dynamic_reduce_quantity(
            sellable_quantity=1000,
            current_price=Decimal("9.94"),
            structural_stop=Decimal("9.60"),
            disaster_stop=Decimal("9.60"),
        )
    with pytest.raises(ValueError):
        compute_dynamic_reduce_quantity(
            sellable_quantity=1000,
            current_price=Decimal("0"),
            structural_stop=Decimal("10.00"),
            disaster_stop=Decimal("9.60"),
        )


# ---------------------------------------------------------------------------
# 2. stop/actions.py decide_position_actions for suspected_breakdown
# ---------------------------------------------------------------------------


def _holding(
    *, trading_sellable: int = 1000, trading_locked: int = 0, core_sellable: int = 2000
) -> HoldingContext:
    return HoldingContext(
        symbol="600000.SH",
        roles=(
            RoleHolding(
                role="trading_position",
                stop_policy_id="sp-t",
                holding_horizon="swing_position",
                sellable_quantity=trading_sellable,
                locked_quantity=trading_locked,
                structural_stop=Decimal("10.00"),
                disaster_stop=Decimal("9.60"),
            ),
            RoleHolding(
                role="core_position",
                stop_policy_id="sp-c",
                holding_horizon="cycle_position",
                sellable_quantity=core_sellable,
                locked_quantity=0,
                structural_stop=Decimal("9.00"),
                disaster_stop=Decimal("8.50"),
            ),
        ),
    )


def test_decide_actions_suspected_breakdown_sizes_trading_only() -> None:
    now = datetime(2026, 9, 16, 13, 30, tzinfo=CST)
    rulings = decide_position_actions(
        state="suspected_breakdown",
        holding=_holding(),
        now=now,
        current_price=Decimal("9.94"),
        risk_budget=Decimal("2000"),
    )
    by_role = {r.role: r for r in rulings}
    assert by_role["trading_position"].position_action == "prepare_reduce_trading"
    assert by_role["trading_position"].executable_quantity == 200
    assert by_role["trading_position"].requested_exit_quantity == 200
    assert by_role["trading_position"].blocked_quantity == 0
    assert by_role["core_position"].executable_quantity == 0


def test_decide_actions_suspected_breakdown_conflicts_and_locked() -> None:
    now = datetime(2026, 9, 16, 13, 30, tzinfo=CST)
    conflict = {
        r.role: r
        for r in decide_position_actions(
            state="suspected_breakdown",
            holding=_holding(),
            now=now,
            current_price=Decimal("9.94"),
            ledger_conflict=True,
        )
    }
    assert conflict["trading_position"].executable_quantity == "unknown"
    assert conflict["trading_position"].blocked_reason == "ledger_conflict"

    blocked = {
        r.role: r
        for r in decide_position_actions(
            state="suspected_breakdown",
            holding=_holding(),
            now=now,
            current_price=Decimal("9.94"),
            market_blocked_reason="limit_down_no_fill",
        )
    }
    assert blocked["trading_position"].executable_quantity == 0
    assert blocked["trading_position"].blocked_quantity == 1000
    assert blocked["trading_position"].blocked_reason == "limit_down_no_fill"

    locked = {
        r.role: r
        for r in decide_position_actions(
            state="suspected_breakdown",
            holding=_holding(trading_sellable=0, trading_locked=500),
            now=now,
            current_price=Decimal("9.94"),
        )
    }
    assert locked["trading_position"].executable_quantity == 0
    assert locked["trading_position"].next_day_scenarios is not None


# ---------------------------------------------------------------------------
# 3. End-to-end suspected_breakdown -> v2_pipeline -> orders -> broker -> settle
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("qty,expected_reduce", [(1000, 200), (100, 100)])
def test_stop_reduce_executes_and_settles_end_to_end(
    tmp_path: Path, qty: int, expected_reduce: int
) -> None:
    db = _make_db(
        tmp_path,
        lots=[
            {
                "symbol": "600000.SH",
                "quantity": qty,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
        cash=50000.0,
        equity=50000.0 + qty * 10.0,
        risk_budget=2000.0,
    )
    resolution = _resolve(db)
    result = run_minimal_v2_pipeline(
        run_id="run-stop-reduce",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "4" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={"600000.SH": _reduce_ruling(executable_quantity=expected_reduce)},
    )
    report = result.bundle.to_dict()
    plan = report["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "reduce"
    assert plan["order_side"] == "sell"
    assert plan["size"] == expected_reduce
    assert plan["action_source"] == "position_stop_reduce"
    assert plan["reason_codes"] == ["execution_plan_pending"]
    detail = plan["action_source_detail"]
    assert detail["structural_stop"] == 10.0
    assert detail["disaster_stop"] == 9.6
    assert "breach_depth" in detail and "risk_cap_triggered" in detail
    assert plan_is_fillable(plan) is True

    start_cash = Decimal("50000") + Decimal(qty) * Decimal("10")
    after_buy_cash = Decimal("50000") - Decimal("5")
    account_state = PaperAccountState(
        account_id="paper-account-001",
        cash_available=after_buy_cash,
        cash_reserved=Decimal("1000"),
        risk_budget=Decimal("2000"),
        used_risk_budget=Decimal("0"),
        total_risk_budget=Decimal("6000"),
        max_positions=6,
        positions={
            "600000.SH": PositionState(
                symbol="600000.SH",
                total_quantity=qty,
                sellable_quantity=qty,
                locked_quantity=0,
            )
        },
    )
    batch = build_paper_orders(
        report,
        account=account_state,
        policy=resolution.budget_policy,
        trade_date=TRADE_DATE,
        session="intraday",
        created_at=GENERATED_AT.isoformat(),
    )
    assert batch.rejections == ()
    assert len(batch.orders) == 1
    assert (batch.orders[0].side, batch.orders[0].intent, batch.orders[0].quantity) == (
        "sell",
        "reduce",
        expected_reduce,
    )

    matched = match_orders(
        batch.orders,
        account=account_state,
        policy=resolution.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("9.94"),
                open=Decimal("9.94"),
            )
        },
        trade_date=TRADE_DATE,
        fill_basis="close",
    )
    assert matched.rejections == ()
    assert len(matched.fills) == 1

    calendar = TradingCalendar(
        {
            d: ("preopen", "intraday", "close")
            for d in ("2026-09-14", "2026-09-15", "2026-09-16", "2026-09-17")
        }
    )
    with DuckDBStore(db) as store:
        loaded = PortfolioRepository(store).load("paper-account-001", calendar=calendar)
    account = HoldingAccount(
        account_id="paper-account-001",
        starting_cash=start_cash,
        cash_available=after_buy_cash,
        cash_reserved=Decimal("1000"),
        total_equity=start_cash,
        risk_budget=Decimal("2000"),
        total_risk_budget=Decimal("6000"),
        used_risk_budget=Decimal("0"),
        snapshot_at=datetime(2026, 9, 15, 15, 0, tzinfo=CST),
        version=1,
        reconciliation_status="reconciled",
    )
    settled = settle_fills(
        account=account,
        existing_transactions=loaded.portfolio.transactions,
        fills=matched.fills,
        calendar=calendar,
        prices={"600000.SH": Decimal("9.94")},
        risk_per_share={"600000.SH": Decimal("0.40")},
        snapshot_at=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
    )
    remaining_qty = sum(p.total_quantity for p in settled.snapshot.portfolio.positions)
    assert remaining_qty == qty - expected_reduce
    assert settled.snapshot.portfolio.cash_balance > after_buy_cash


def test_stop_reduce_fails_closed_for_mixed_trading_groups(tmp_path: Path) -> None:
    db = _make_db(
        tmp_path,
        lots=[
            {
                "transaction_id": "tx-a",
                "symbol": "600000.SH",
                "quantity": 500,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            },
            {
                "transaction_id": "tx-b",
                "symbol": "600000.SH",
                "quantity": 500,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "ma_pullback_confirm",
            },
        ],
    )
    resolution = _resolve(db)
    result = run_minimal_v2_pipeline(
        run_id="run-stop-reduce-mixed",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "5" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={"600000.SH": _reduce_ruling()},
    )
    payload = result.bundle.to_dict()["payload"]
    assert all(p["plan"]["action_type"] != "reduce" for p in payload["execution_plans"])


def test_stop_reduce_replaces_buy_and_loses_to_exit(tmp_path: Path) -> None:
    db = _make_db(
        tmp_path,
        lots=[
            {
                "symbol": "600000.SH",
                "quantity": 1000,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    resolution = _resolve(db)
    reduce_wins = run_minimal_v2_pipeline(
        run_id="run-reduce-over-buy",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "6" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out1",
        candidate_provider=lambda: (_candidate("600000.SH"),),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={"600000.SH": _reduce_ruling()},
    )
    plans = reduce_wins.bundle.to_dict()["payload"]["execution_plans"]
    assert [p["symbol"] for p in plans] == ["600000.SH"]
    assert plans[0]["plan"]["action_type"] == "reduce"

    exit_ruling = {
        **_reduce_ruling(),
        "position_stop_state": "confirmed_breakdown",
        "position_action": "exit_available",
        "executable_quantity": 1000,
        "requested_exit_quantity": 1000,
    }
    exit_wins = run_minimal_v2_pipeline(
        run_id="run-exit-over-reduce",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "7" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out2",
        candidate_provider=lambda: (_candidate("600000.SH"),),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={"600000.SH": exit_ruling},
    )
    exit_plans = exit_wins.bundle.to_dict()["payload"]["execution_plans"]
    assert exit_plans[0]["plan"]["action_type"] == "exit"
    assert exit_plans[0]["plan"]["action_source"] == "position_stop_exit"


# ---------------------------------------------------------------------------
# 4. TEMPORARY_EXIT (position_gate) -> v2_pipeline -> orders.py
# ---------------------------------------------------------------------------


def _temp_exit_candidate(symbol: str = "600000.SH") -> dict[str, Any]:
    return {
        **_candidate(symbol, close=9.5),
        "ma20_broken": True,
        "ma20_reclaim_failure": True,
        "risk_overlay": RiskOverlay.NONE.value,
    }


def test_temporary_exit_reduces_full_trading_position(tmp_path: Path) -> None:
    db = _make_db(
        tmp_path,
        lots=[
            {
                "symbol": "600000.SH",
                "quantity": 700,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    resolution = _resolve(db)
    result = run_minimal_v2_pipeline(
        run_id="run-temp-exit",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "8" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (_temp_exit_candidate(),),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
    )
    report = result.bundle.to_dict()
    plan = report["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "reduce"
    assert plan["order_side"] == "sell"
    assert plan["size"] == 700
    assert plan["action_source"] == "position_state_temporary_exit"
    assert plan["reason_codes"] == ["execution_plan_pending"]
    assert plan_is_fillable(plan) is True


def test_temporary_exit_fails_closed_for_core_only_or_mixed_groups(
    tmp_path: Path,
) -> None:
    core_dir = tmp_path / "core_only"
    core_dir.mkdir()
    db_core = _make_db(
        core_dir,
        lots=[
            {
                "symbol": "600000.SH",
                "quantity": 700,
                "price": 10.0,
                "role": "core_position",
                "strategy_id": "trend_core",
            }
        ],
    )
    res_core = _resolve(db_core)
    out_core = run_minimal_v2_pipeline(
        run_id="run-temp-exit-core",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "9" * 64,
        source_gate=_gate(),
        output_dir=core_dir / "out",
        candidate_provider=lambda: (_temp_exit_candidate(),),
        portfolio_snapshot=res_core.snapshot,
        budget_context=res_core.budget_context,
        budget_policy=res_core.budget_policy,
        risk_budget=Decimal("2000"),
    )
    core_plan = out_core.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert "temporary_exit_core_only_no_auto_reduce" in core_plan["reason_codes"]
    assert plan_is_fillable(core_plan) is False

    mixed_dir = tmp_path / "mixed"
    mixed_dir.mkdir()
    db_mixed = _make_db(
        mixed_dir,
        lots=[
            {
                "transaction_id": "tx-1",
                "symbol": "600000.SH",
                "quantity": 300,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            },
            {
                "transaction_id": "tx-2",
                "symbol": "600000.SH",
                "quantity": 400,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "ma_pullback_confirm",
            },
        ],
    )
    res_mixed = _resolve(db_mixed)
    out_mixed = run_minimal_v2_pipeline(
        run_id="run-temp-exit-mixed",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "a" * 64,
        source_gate=_gate(),
        output_dir=mixed_dir / "out",
        candidate_provider=lambda: (_temp_exit_candidate(),),
        portfolio_snapshot=res_mixed.snapshot,
        budget_context=res_mixed.budget_context,
        budget_policy=res_mixed.budget_policy,
        risk_budget=Decimal("2000"),
    )
    mixed_plan = out_mixed.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert "mixed_role_strategy_position" in mixed_plan["reason_codes"]
    assert plan_is_fillable(mixed_plan) is False
