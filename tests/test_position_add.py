"""Batch 68 (Phase 4 / G4): Profitable pullback ADD & observation-only default."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from panfeng.automation.position_add import evaluate_position_add
from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import (
    CandidateClassification,
    Classification,
    EvidenceStatus,
    HoldingAccount,
    RiskDecisionStatus,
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
from panfeng.portfolio.budget import (
    BudgetContext,
    BudgetPolicy,
    BudgetRequest,
    allocate_budget,
)
from panfeng.portfolio.resolution import PortfolioBinding, resolve_portfolio
from panfeng.portfolio.tradability import TradabilityEvidence
from panfeng.risk.action_plan import build_action_plan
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


def _policy(*, symbol_cap: str = "100000") -> BudgetPolicy:
    return BudgetPolicy(
        symbol_cap=Decimal(symbol_cap),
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
    risk_budget: float = 2000.0,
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


def _resolve(db: Path, *, symbol_cap: str = "100000") -> Any:
    binding = PortfolioBinding(
        account_id="paper-account-001",
        budget_policy=_policy(symbol_cap=symbol_cap),
        sector_by_symbol={},
    )
    with DuckDBStore(db, read_only=True) as store:
        return resolve_portfolio(
            connection=store.connection,
            binding=binding,
            trade_date=date.fromisoformat(TRADE_DATE),
            as_of=GENERATED_AT,
        )


def _add_candidate(
    symbol: str = "600000.SH",
    *,
    current_price: float = 11.0,
    classification: str = Classification.CONFIRMED_ENTRY.value,
    setup_type: str = SetupType.MA_PULLBACK_CONFIRM.value,
    structure_stage: str = StructureStage.TREND_PULLBACK.value,
    entry_band: list[float] | None = None,
    pressure: float | None = 12.5,
    invalidation_price: float | None = 10.4,
    last_above_vwap: bool = True,
    ma20: float | None = 10.8,
    **extra: Any,
) -> dict[str, Any]:
    cand: dict[str, Any] = {
        "candidate_id": f"{symbol}:{TRADE_DATE}:add-cand",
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
        "entry_band": [10.8, 11.2] if entry_band is None else entry_band,
        "pressure": pressure,
        "invalidation_price": invalidation_price,
        "desired_quantity": 500,
        "last_above_vwap": last_above_vwap,
        "ma20": ma20,
        "market_regime": "trend",
        "evidence_refs": [f"fact:{symbol}:{TRADE_DATE}"],
        "trade_date": TRADE_DATE,
        "generated_at": GENERATED_AT.isoformat(),
    }
    cand.update(extra)
    return cand


# ---------------------------------------------------------------------------
# 1. evaluate_position_add guards
# ---------------------------------------------------------------------------


def test_evaluate_position_add_triggers_and_guards(tmp_path: Path) -> None:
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

    ok = evaluate_position_add(
        _add_candidate(),
        position=pos,
        stop_ruling={"add_allowed": True},
        observation_only=True,
    )
    assert ok.triggered is True
    assert ok.observation_only is True
    assert ok.role == "trading_position"
    assert ok.strategy_id == "range_pullback"

    # Underwater -> blocked
    assert (
        evaluate_position_add(_add_candidate(current_price=9.9), position=pos).triggered
        is False
    )
    # Non-confirmed_entry -> blocked
    assert (
        evaluate_position_add(
            _add_candidate(classification=Classification.WATCH_ONLY.value), position=pos
        ).triggered
        is False
    )
    # Stop ruling forbids add -> blocked
    v_stop = evaluate_position_add(
        _add_candidate(), position=pos, stop_ruling={"add_allowed": False}
    )
    assert v_stop.triggered is False
    assert v_stop.blocked_reason == "stop_state_forbids_add"

    # Risk hard veto -> blocked
    class _Veto:
        hard_veto = True
        status = RiskDecisionStatus.VETO

    assert (
        evaluate_position_add(
            _add_candidate(), position=pos, assessment=_Veto()
        ).triggered
        is False
    )
    # Missing pullback/reclaim evidence -> blocked
    v_no_pb = evaluate_position_add(
        _add_candidate(
            structure_stage=StructureStage.TREND_EXTENSION.value,
            setup_type=SetupType.BREAKOUT_FOLLOW.value,
        ),
        position=pos,
    )
    assert v_no_pb.triggered is False
    assert v_no_pb.blocked_reason == "add_pullback_evidence_missing"
    # Missing reclaim confirmation -> blocked
    v_no_rec = evaluate_position_add(
        _add_candidate(last_above_vwap=False, ma20=11.5), position=pos
    )
    assert v_no_rec.triggered is False
    # Missing coherent levels -> blocked
    assert (
        evaluate_position_add(
            _add_candidate(invalidation_price=11.5), position=pos
        ).triggered
        is False
    )

    # Mixed (role, strategy_id) -> fail-closed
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
                "price": 10.2,
                "role": "core_position",
                "strategy_id": "breakout_follow",
                "transaction_id": "tx-b",
                "source_action_id": "act-b",
            },
        ],
    )
    pos_mixed = _resolve(db_mixed).snapshot.position("600000.SH")
    v_mixed = evaluate_position_add(_add_candidate(), position=pos_mixed)
    assert v_mixed.triggered is False
    assert v_mixed.blocked_reason == "mixed_role_strategy_position"


# ---------------------------------------------------------------------------
# 2. v2_pipeline observation-only default vs live execution & budget caps
# ---------------------------------------------------------------------------


def test_v2_pipeline_position_add_observation_only_by_default(tmp_path: Path) -> None:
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
    res = _resolve(db)
    out = run_minimal_v2_pipeline(
        run_id="run-add-obs",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "c" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (_add_candidate(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
    )
    plan = out.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "add"
    assert plan["action_source"] == "position_add"
    assert plan["action_source_detail"]["observation_only"] is True
    assert "position_add_observation_only" in plan["reason_codes"]
    assert plan_is_fillable(plan) is False


def test_v2_pipeline_position_add_live_e2e_and_symbol_cap(tmp_path: Path) -> None:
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
    res = _resolve(db, symbol_cap="15000")
    out = run_minimal_v2_pipeline(
        run_id="run-add-live",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "d" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-live",
        candidate_provider=lambda: (_add_candidate(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        allow_position_add_execution=True,
    )
    report = out.bundle.to_dict()
    plan = report["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "add"
    assert plan["order_side"] == "buy"
    assert plan["action_source"] == "position_add"
    assert plan["action_source_detail"]["observation_only"] is False
    assert plan_is_fillable(plan) is True
    # symbol_cap=15000, existing=10000 -> remaining=5000 -> floor(5000/11/100)*100 = 400
    assert plan["size"] == 400
    budget = report["payload"]["account_constraints"]["budget_decisions"][0]
    assert "capped_by_symbol_exposure" in budget["reason_codes"]

    after_buy_cash = Decimal("100000") - Decimal("10000") - Decimal("5")
    account_state = PaperAccountState(
        account_id="paper-account-001",
        cash_available=after_buy_cash,
        cash_reserved=Decimal("1000"),
        risk_budget=Decimal("2000"),
        used_risk_budget=Decimal("0"),
        total_risk_budget=Decimal("6000"),
        max_positions=1,  # Existing slot is reused for ADD!
        positions={
            "600000.SH": PositionState(
                symbol="600000.SH",
                total_quantity=1000,
                sellable_quantity=1000,
                locked_quantity=0,
            )
        },
    )
    batch = build_paper_orders(
        report,
        account=account_state,
        policy=res.budget_policy,
        trade_date=TRADE_DATE,
        session="intraday",
        created_at=GENERATED_AT.isoformat(),
    )
    assert batch.rejections == () and len(batch.orders) == 1
    assert (batch.orders[0].side, batch.orders[0].intent, batch.orders[0].quantity) == (
        "buy",
        "add",
        400,
    )
    matched = match_orders(
        batch.orders,
        account=account_state,
        policy=res.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                open=Decimal("11.00"),
                close=Decimal("11.00"),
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
        prices={"600000.SH": Decimal("11.00")},
        risk_per_share={"600000.SH": Decimal("0.60")},
        snapshot_at=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
    )
    qty_after = sum(p.total_quantity for p in settled.snapshot.portfolio.positions)
    assert qty_after == 1400
    assert settled.snapshot.portfolio.cash_balance < after_buy_cash
    assert settled.snapshot.account.reconciliation_status == "reconciled"


def test_loss_without_fresh_setup_regression_and_precedence(tmp_path: Path) -> None:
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
    res = _resolve(db)
    pos = res.snapshot.position("600000.SH")
    action_plan = build_action_plan(
        action="add",
        classification="confirmed_entry",
        entry_band=(9.0, 9.5),
        no_chase=False,
        pressure=11.0,
        invalidation=8.5,
        position_precondition="existing_position",
        evidence_refs=("fact:600000.SH:2026-09-16",),
        generated_at=GENERATED_AT,
        as_of=GENERATED_AT,
        source="test",
        data_date=TRADE_DATE,
        confidence=1.0,
        candidate_classification=CandidateClassification.TODAY_ACTIONABLE.value,
        source_gate=_gate(),
        risk_overlay=RiskOverlay.NONE,
    )
    decision = allocate_budget(
        (
            BudgetRequest(
                symbol="600000.SH",
                action_plan=action_plan,
                price=Decimal("9.2"),
                desired_quantity=200,
                role="trading_position",
                strategy_id="range_pullback",
                sector_id="unknown",
                correlation_id="unknown",
                has_fresh_setup=False,
                position=pos,
            ),
        ),
        BudgetContext(available_cash=Decimal("50000"), as_of=GENERATED_AT),
        res.budget_policy,
    )[0]
    assert decision.status == "rejected"
    assert "loss_without_fresh_setup" in decision.reason_codes

    # stop_reduce beats position_add
    out = run_minimal_v2_pipeline(
        run_id="run-reduce-beats-add",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "e" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-prec",
        candidate_provider=lambda: (_add_candidate(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={
            "600000.SH": {
                "position_stop_state": "suspected_breakdown",
                "position_action": "prepare_reduce_trading",
                "stop_policy_id": "hb:reduce",
                "role": "trading_position",
                "strategy_id": "range_pullback",
                "executable_quantity": 200,
                "current_price": 11.0,
                "structural_stop": 11.1,
                "disaster_stop": 10.5,
                "add_allowed": False,
                "ledger_conflict": False,
            }
        },
        allow_position_add_execution=True,
    )
    plan = out.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "reduce"
    assert plan["action_source"] == "position_stop_reduce"

    # Limit up / halted -> no fillable ADD
    out_up = run_minimal_v2_pipeline(
        run_id="run-limit-up",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "f" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-up",
        candidate_provider=lambda: (_add_candidate(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        tradability={"600000.SH": TradabilityEvidence(limit_up=True)},
        allow_position_add_execution=True,
    )
    p_up = out_up.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert p_up.get("action_source") != "position_add"
