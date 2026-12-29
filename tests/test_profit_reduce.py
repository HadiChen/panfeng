"""Batch 67 (Phase 3 / G2b): High-level weakening profit reduce tests."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from panfeng.automation.profit_reduce import (
    compute_profit_reduce_quantity,
    evaluate_profit_reduce,
)
from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import (
    CandidateClassification,
    Classification,
    EvidenceStatus,
    HoldingAccount,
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
from panfeng.portfolio.tradability import TradabilityEvidence
from panfeng.storage.duckdb_store import DuckDBStore

CST = ZoneInfo("Asia/Shanghai")
TRADE_DATE = "2026-09-16"
GENERATED_AT = datetime(2026, 9, 16, 7, 0, tzinfo=timezone.utc)


def _gate(status: EvidenceStatus = EvidenceStatus.AVAILABLE) -> SourceGate:
    return SourceGate(
        gate_id="gate",
        status=status,
        reason="ok" if status is EvidenceStatus.AVAILABLE else "degraded",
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
    equity: float = 100000.0,
    risk_budget: float = 1000.0,
    snapshot_at: str = "2026-09-15T15:00:00+08:00",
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
            "snapshot_at": snapshot_at,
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
        for d in ("2026-09-14", "2026-09-15", "2026-09-16"):
            for lot in lots:
                store.connection.execute(
                    """INSERT OR IGNORE INTO daily_bars
                    (thscode, trade_date, open, high, low, close, volume, turnover,
                     source, adjust, ingested_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, current_timestamp)""",
                    [
                        lot["symbol"],
                        d,
                        float(lot["price"]),
                        float(lot["price"]),
                        float(lot["price"]),
                        float(lot["price"]),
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


def _resolve(db: Path) -> Any:
    binding = PortfolioBinding(
        account_id="paper-account-001",
        budget_policy=_policy(),
        sector_by_symbol={},
    )
    with DuckDBStore(db, read_only=True) as store:
        return resolve_portfolio(
            connection=store.connection,
            binding=binding,
            trade_date=date.fromisoformat(TRADE_DATE),
            as_of=GENERATED_AT,
        )


def _candidate(
    symbol: str = "600000.SH",
    *,
    current_price: float = 12.0,
    pressure: float | None = 11.8,
    day_high: float | None = None,
    classification: str = Classification.HOLD_MANAGE.value,
    setup_type: str = SetupType.MA_PULLBACK_CONFIRM.value,
    structure_stage: str = StructureStage.TREND_EXTENSION.value,
    **extra: Any,
) -> dict[str, Any]:
    cand: dict[str, Any] = {
        "candidate_id": f"{symbol}:{TRADE_DATE}:cand",
        "symbol": symbol,
        "code": symbol,
        "name": symbol,
        "strategy_id": "range_pullback",
        "strategy_version": "v2",
        "signal_stage": structure_stage,
        "structure_stage": structure_stage,
        "setup_type": setup_type,
        "classification": classification,
        "candidate_classification": CandidateClassification.TODAY_ACTIONABLE.value,
        "role": "trading_position",
        "holding_horizon": "swing_position",
        "has_position": True,
        "current_price": current_price,
        "pressure": pressure,
        "invalidation_price": 10.5,
        "entry_band": [11.5, 11.9],
        "evidence_refs": [f"fact:{symbol}:{TRADE_DATE}"],
        "trade_date": TRADE_DATE,
        "generated_at": GENERATED_AT.isoformat(),
    }
    if day_high is not None:
        cand["day_high"] = day_high
    cand.update(extra)
    return cand


# ---------------------------------------------------------------------------
# 1. Dynamic whole-lot sizing math
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("sellable", "families", "expected_qty", "single_lot"),
    [
        (0, 3, 0, False),
        (50, 3, 0, False),
        (100, 2, 100, True),
        (100, 4, 100, True),
        (2800, 1, 0, False),
        (2800, 2, 1000, False),
        (2800, 3, 1900, False),
        (2800, 4, 2800, False),
        (500, 2, 200, False),
        (500, 3, 400, False),
        (500, 4, 500, False),
    ],
)
def test_compute_profit_reduce_quantity_whole_lots(
    sellable: int, families: int, expected_qty: int, single_lot: bool
) -> None:
    matched_fams = tuple(f"fam_{i}" for i in range(families))
    sizing = compute_profit_reduce_quantity(
        sellable_quantity=sellable,
        matched_families=matched_fams,
        matched_signals=matched_fams,
        high_level_reasons=("pressure_touched",),
        current_price=Decimal("12.00"),
        average_cost=Decimal("10.00"),
        pressure=Decimal("11.80"),
    )
    assert sizing.quantity == expected_qty
    assert sizing.quantity % 100 == 0
    assert sizing.single_lot_exit is single_lot


# ---------------------------------------------------------------------------
# 2. Evidence-family evaluation & fail-closed boundaries
# ---------------------------------------------------------------------------


def test_evaluate_profit_reduce_triggers_on_two_plus_families(tmp_path: Path) -> None:
    db = _make_db(
        tmp_path,
        [
            {
                "symbol": "600000.SH",
                "quantity": 2800,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    pos = _resolve(db).snapshot.position("600000.SH")
    verdict = evaluate_profit_reduce(
        _candidate(
            acceleration_risk="confirmed",
            bearish_divergence=True,
            vwap_lost=True,
        ),
        position=pos,
        now=GENERATED_AT,
    )
    assert verdict.triggered is True
    assert verdict.sizing is not None
    assert set(verdict.sizing.matched_families) == {
        "momentum",
        "intraday",
        "risk_or_sector",
    }
    assert verdict.sizing.quantity == 1900


def test_evaluate_profit_reduce_no_double_count_top_structure_and_stalling(
    tmp_path: Path,
) -> None:
    db = _make_db(
        tmp_path,
        [
            {
                "symbol": "600000.SH",
                "quantity": 1000,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    pos = _resolve(db).snapshot.position("600000.SH")
    verdict = evaluate_profit_reduce(
        _candidate(top_structure=True, high_volume_stalling=True),
        position=pos,
        now=GENERATED_AT,
    )
    assert verdict.triggered is False
    assert verdict.blocked_reason == "insufficient_weakening_families"


def test_evaluate_profit_reduce_fail_closed_guards(tmp_path: Path) -> None:
    # Single early divergence -> no trigger
    db = _make_db(
        tmp_path,
        [
            {
                "symbol": "600000.SH",
                "quantity": 1000,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    pos = _resolve(db).snapshot.position("600000.SH")
    v_single = evaluate_profit_reduce(
        _candidate(bearish_divergence=True, divergence_grade="early_warning"),
        position=pos,
        now=GENERATED_AT,
    )
    assert v_single.triggered is False

    # Underwater -> no trigger even with 3 families
    v_loss = evaluate_profit_reduce(
        _candidate(
            current_price=9.8,
            pressure=9.5,
            acceleration_risk="confirmed",
            bearish_divergence=True,
            vwap_lost=True,
        ),
        position=pos,
        now=GENERATED_AT,
    )
    assert v_loss.triggered is False
    assert v_loss.blocked_reason == "not_in_floating_profit"

    # Missing high-level context -> fail-closed
    v_no_high = evaluate_profit_reduce(
        _candidate(
            current_price=12.0,
            pressure=13.0,
            day_high=12.2,
            acceleration_risk="none",
            top_structure=False,
            high_position=False,
            bearish_divergence=True,
            vwap_lost=True,
        ),
        position=pos,
        now=GENERATED_AT,
    )
    assert v_no_high.triggered is False
    assert v_no_high.blocked_reason == "high_level_context_missing"

    # T+1 locked -> no trigger
    db_locked = _make_db(
        tmp_path / "locked",
        [
            {
                "symbol": "600000.SH",
                "quantity": 1000,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
                "executed_at": "2026-09-16T09:35:00+08:00",
            }
        ],
        snapshot_at="2026-09-16T10:00:00+08:00",
    )
    pos_locked = _resolve(db_locked).snapshot.position("600000.SH")
    v_locked = evaluate_profit_reduce(
        _candidate(
            acceleration_risk="confirmed",
            bearish_divergence=True,
            vwap_lost=True,
        ),
        position=pos_locked,
        now=GENERATED_AT,
    )
    assert v_locked.triggered is False
    assert v_locked.blocked_reason == "insufficient_sellable_quantity"

    # Core-only position untouched (§5.2)
    db_core = _make_db(
        tmp_path / "core",
        [
            {
                "symbol": "600000.SH",
                "quantity": 1000,
                "price": 10.0,
                "role": "core_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    pos_core = _resolve(db_core).snapshot.position("600000.SH")
    v_core = evaluate_profit_reduce(
        _candidate(
            role="core_position",
            acceleration_risk="confirmed",
            bearish_divergence=True,
            vwap_lost=True,
        ),
        position=pos_core,
        now=GENERATED_AT,
    )
    assert v_core.triggered is False
    assert v_core.blocked_reason == "profit_reduce_core_only_untouched"

    # Mixed trading strategy groups -> fail-closed
    db_mixed = _make_db(
        tmp_path / "mixed",
        [
            {
                "symbol": "600000.SH",
                "quantity": 500,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            },
            {
                "symbol": "600000.SH",
                "quantity": 500,
                "price": 10.5,
                "role": "trading_position",
                "strategy_id": "breakout_follow",
                "transaction_id": "tx-b",
                "source_action_id": "act-b",
            },
        ],
    )
    pos_mixed = _resolve(db_mixed).snapshot.position("600000.SH")
    v_mixed = evaluate_profit_reduce(
        _candidate(
            acceleration_risk="confirmed",
            bearish_divergence=True,
            vwap_lost=True,
        ),
        position=pos_mixed,
        now=GENERATED_AT,
    )
    assert v_mixed.triggered is False
    assert v_mixed.blocked_reason == "mixed_role_strategy_position"


# ---------------------------------------------------------------------------
# 3. Pipeline wiring, precedence, conflicts & E2E settlement
# ---------------------------------------------------------------------------


def test_v2_pipeline_profit_reduce_e2e_settlement(tmp_path: Path) -> None:
    db = _make_db(
        tmp_path,
        [
            {
                "symbol": "600000.SH",
                "quantity": 2800,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    resolution = _resolve(db)
    cand = _candidate(
        current_price=12.0,
        pressure=11.8,
        classification=Classification.CONFIRMED_ENTRY.value,
        acceleration_risk="confirmed",
        bearish_divergence=True,
        vwap_lost=True,
    )
    result = run_minimal_v2_pipeline(
        run_id="run-profit-reduce",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "7" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
    )
    report = result.bundle.to_dict()
    plan = report["payload"]["execution_plans"][0]["plan"]
    cand_out = report["payload"]["strategy_candidates"][0]
    assert plan["action_type"] == "reduce"
    assert plan["order_side"] == "sell"
    assert cand_out["classification"] == "hold_manage"
    assert plan["size"] == 1900
    assert plan["action_source"] == "profit_reduce"
    assert plan["reason_codes"] == ["execution_plan_pending"]
    detail = plan["action_source_detail"]
    assert set(detail["matched_families"]) == {"momentum", "intraday", "risk_or_sector"}
    assert detail["quantity"] == 1900
    assert detail["total_lots"] == 28
    assert plan_is_fillable(plan) is True

    # Orders -> Match -> Settle
    after_buy_cash = Decimal("100000") - Decimal("28000") - Decimal("5")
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
                total_quantity=2800,
                sellable_quantity=2800,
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
        1900,
    )
    matched = match_orders(
        batch.orders,
        account=account_state,
        policy=resolution.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                open=Decimal("12.00"),
                close=Decimal("12.00"),
            )
        },
        trade_date=TRADE_DATE,
        fill_basis="close",
    )
    assert matched.rejections == () and len(matched.fills) == 1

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
        starting_cash=Decimal("100000"),
        cash_available=after_buy_cash,
        cash_reserved=Decimal("1000"),
        total_equity=Decimal("100000"),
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
        prices={"600000.SH": Decimal("12.00")},
        risk_per_share={"600000.SH": Decimal("1.00")},
        snapshot_at=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
    )
    remaining_qty = sum(p.total_quantity for p in settled.snapshot.portfolio.positions)
    assert remaining_qty == 900
    assert settled.snapshot.portfolio.cash_balance > after_buy_cash
    assert settled.snapshot.account.reconciliation_status == "reconciled"


def test_v2_pipeline_stop_exit_and_stop_reduce_beat_profit_reduce(
    tmp_path: Path,
) -> None:
    db = _make_db(
        tmp_path,
        [
            {
                "symbol": "600000.SH",
                "quantity": 2800,
                "price": 10.0,
                "role": "trading_position",
                "strategy_id": "range_pullback",
            }
        ],
    )
    resolution = _resolve(db)
    cand = _candidate(
        current_price=12.0,
        pressure=11.8,
        acceleration_risk="confirmed",
        bearish_divergence=True,
        vwap_lost=True,
    )
    # 1) Stop EXIT wins
    out_exit = run_minimal_v2_pipeline(
        run_id="run-exit-beats",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "8" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-exit",
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={
            "600000.SH": {
                "position_stop_state": "confirmed_breakdown",
                "position_action": "exit_available",
                "stop_policy_id": "hb:exit",
                "role": "trading_position",
                "strategy_id": "range_pullback",
                "executable_quantity": 2800,
                "current_price": 12.0,
                "ledger_conflict": False,
            }
        },
    )
    p_exit = out_exit.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert p_exit["action_type"] == "exit"
    assert p_exit["action_source"] == "position_stop_exit"

    # 2) Stop REDUCE wins
    out_reduce = run_minimal_v2_pipeline(
        run_id="run-reduce-beats",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "9" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-reduce",
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={
            "600000.SH": {
                "position_stop_state": "suspected_breakdown",
                "position_action": "prepare_reduce_trading",
                "stop_policy_id": "hb:reduce",
                "role": "trading_position",
                "strategy_id": "range_pullback",
                "executable_quantity": 600,
                "current_price": 12.0,
                "structural_stop": 12.1,
                "disaster_stop": 11.5,
                "ledger_conflict": False,
            }
        },
    )
    p_reduce = out_reduce.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert p_reduce["action_type"] == "reduce"
    assert p_reduce["action_source"] == "position_stop_reduce"


def test_v2_pipeline_profit_reduce_blocked_when_untradable_or_gate_degraded(
    tmp_path: Path,
) -> None:
    db = _make_db(
        tmp_path,
        [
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
    cand = _candidate(
        current_price=12.0,
        pressure=11.8,
        acceleration_risk="confirmed",
        bearish_divergence=True,
        vwap_lost=True,
    )
    # Gate not available -> no profit_reduce
    out_gate = run_minimal_v2_pipeline(
        run_id="run-gate-blocked",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "a" * 64,
        source_gate=_gate(EvidenceStatus.STALE),
        output_dir=tmp_path / "out-gate",
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
    )
    out_gate_plans = out_gate.bundle.to_dict()["payload"]["execution_plans"]
    assert all(
        p["plan"].get("action_source") != "profit_reduce" for p in out_gate_plans
    )

    # Halted/limit-down -> no fillable profit_reduce
    out_halted = run_minimal_v2_pipeline(
        run_id="run-halted",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "b" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-halted",
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=resolution.snapshot,
        budget_context=resolution.budget_context,
        budget_policy=resolution.budget_policy,
        risk_budget=Decimal("2000"),
        tradability={"600000.SH": TradabilityEvidence(suspended=True)},
    )
    p_halted = out_halted.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert p_halted.get("action_source") != "profit_reduce"
