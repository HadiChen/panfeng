"""Batch 69 (Phase 5 / G3): Swing positive/inverse T, buyback commitment & probe matching."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from panfeng.automation.swing_t import evaluate_swing_t
from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import (
    ActionType,
    CandidateClassification,
    Classification,
    EvidenceStatus,
    HoldingAccount,
    SetupType,
    SourceGate,
    StructureStage,
)
from panfeng.data.time_context import TradingCalendar
from panfeng.execution.broker import (
    FILL_BASIS_PROBE,
    REASON_PROBE_MISSING,
    SessionBar,
    match_orders,
)
from panfeng.execution.orders import (
    PaperAccountState,
    PositionState,
    REASON_T_LEG,
    build_paper_orders,
    plan_is_fillable,
)
from panfeng.execution.settlement import settle_fills
from panfeng.execution.swing_t_review import (
    check_buyback_commitments,
    disclose_probe_drift,
    probe_slippage_disclosure,
)
from panfeng.portfolio.account import PortfolioRepository, import_account_snapshot
from panfeng.portfolio.budget import BudgetPolicy
from panfeng.portfolio.resolution import PortfolioBinding, resolve_portfolio
from panfeng.portfolio.t1 import (
    INVERSE_T,
    POSITIVE_T,
    BuybackCommitment,
    MarketSession,
    T1Position,
    TActionPlan,
    build_t_action_plan,
)
from panfeng.storage.duckdb_store import DuckDBStore

CST = ZoneInfo("Asia/Shanghai")
TRADE_DATE = "2026-09-16"
GENERATED_AT = datetime(2026, 9, 16, 2, 30, tzinfo=timezone.utc)  # 10:30 CST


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
    equity: float = 100000.0,
    risk_budget: float = 2000.0,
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


def _pos_t_cand(symbol: str = "600000.SH", **extra: Any) -> dict[str, Any]:
    cand: dict[str, Any] = {
        "candidate_id": f"{symbol}:{TRADE_DATE}:pos-t",
        "symbol": symbol,
        "code": symbol,
        "name": symbol,
        "strategy_id": "range_pullback",
        "strategy_version": "v2",
        "signal_stage": StructureStage.TREND_PULLBACK.value,
        "structure_stage": StructureStage.TREND_PULLBACK.value,
        "setup_type": SetupType.MA_PULLBACK_CONFIRM.value,
        "classification": Classification.HOLD_MANAGE.value,
        "candidate_classification": CandidateClassification.TODAY_ACTIONABLE.value,
        "role": "trading_position",
        "holding_horizon": "swing_position",
        "has_position": True,
        "current_price": 10.20,
        "day_low": 10.00,
        "ma5": 10.10,
        "ma20": 9.95,
        "entry_band": [10.05, 10.25],
        "pressure": 10.80,
        "invalidation_price": 9.80,
        "desired_quantity": 300,
        "last_above_vwap": True,
        "evidence_refs": [f"fact:{symbol}:{TRADE_DATE}"],
        "trade_date": TRADE_DATE,
        "generated_at": GENERATED_AT.isoformat(),
    }
    cand.update(extra)
    return cand


def _inv_t_cand(symbol: str = "600000.SH", **extra: Any) -> dict[str, Any]:
    cand: dict[str, Any] = {
        "candidate_id": f"{symbol}:{TRADE_DATE}:inv-t",
        "symbol": symbol,
        "code": symbol,
        "name": symbol,
        "strategy_id": "range_pullback",
        "strategy_version": "v2",
        "signal_stage": StructureStage.TREND_EXTENSION.value,
        "structure_stage": StructureStage.TREND_EXTENSION.value,
        "setup_type": SetupType.MA_PULLBACK_CONFIRM.value,
        "classification": Classification.HOLD_MANAGE.value,
        "candidate_classification": CandidateClassification.TODAY_ACTIONABLE.value,
        "role": "trading_position",
        "holding_horizon": "swing_position",
        "has_position": True,
        "current_price": 11.20,
        "pressure": 11.50,
        "entry_band": [10.70, 11.00],
        "invalidation_price": 10.30,
        "desired_quantity": 300,
        "overextended": True,
        "bearish_divergence": True,
        "vwap_lost": True,
        "evidence_refs": [f"fact:{symbol}:{TRADE_DATE}"],
        "trade_date": TRADE_DATE,
        "generated_at": GENERATED_AT.isoformat(),
    }
    cand.update(extra)
    return cand


# ---------------------------------------------------------------------------
# 1. BuybackCommitment on TActionPlan
# ---------------------------------------------------------------------------


def test_build_t_action_plan_buyback_commitment() -> None:
    state = T1Position(
        symbol="600000.SH",
        sellable_quantity=1000,
        locked_quantity=0,
        available_cash=Decimal("50000"),
    )
    market = MarketSession(
        symbol="600000.SH",
        as_of=GENERATED_AT,
        last_price=Decimal("10.50"),
    )
    inv_plan = build_t_action_plan(
        kind=INVERSE_T,
        state=state,
        market=market,
        desired_quantity=300,
        entry_band=(Decimal("10.10"), Decimal("10.40")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.80"),
    )
    assert isinstance(inv_plan, TActionPlan)
    assert isinstance(inv_plan.buyback_commitment, BuybackCommitment)
    assert inv_plan.buyback_commitment.quantity == 300
    assert inv_plan.buyback_commitment.symbol == "600000.SH"
    payload = inv_plan.buyback_commitment.to_dict()
    assert payload["quantity"] == 300
    assert payload["buyback_band"] == ["10.10", "10.40"]

    pos_plan = build_t_action_plan(
        kind=POSITIVE_T,
        state=state,
        market=market,
        desired_quantity=300,
        entry_band=(Decimal("10.10"), Decimal("10.40")),
        pressure=Decimal("11.00"),
        invalidation=Decimal("9.80"),
    )
    assert isinstance(pos_plan, TActionPlan)
    assert pos_plan.buyback_commitment is None


# ---------------------------------------------------------------------------
# 2. evaluate_swing_t channel & fail-closed guards
# ---------------------------------------------------------------------------


def test_evaluate_swing_t_positive_inverse_and_guards(tmp_path: Path) -> None:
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

    v_pos = evaluate_swing_t(
        _pos_t_cand(desired_quantity=1500),  # capped to sellable 1000
        position=pos,
        now=GENERATED_AT,
        stop_ruling={"t_allowed": True, "positive_t_allowed": True},
    )
    assert v_pos.triggered is True
    assert v_pos.action is ActionType.POSITIVE_T
    assert v_pos.quantity == 1000

    v_inv = evaluate_swing_t(
        _inv_t_cand(),
        position=pos,
        now=GENERATED_AT,
        stop_ruling={"t_allowed": True, "reverse_t_allowed": True},
    )
    assert v_inv.triggered is True
    assert v_inv.action is ActionType.INVERSE_T
    assert v_inv.quantity == 300

    # Stop forbids T -> blocked
    assert (
        evaluate_swing_t(
            _pos_t_cand(),
            position=pos,
            now=GENERATED_AT,
            stop_ruling={"t_allowed": False},
        ).triggered
        is False
    )

    # Core-only -> blocked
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
    assert (
        evaluate_swing_t(
            _pos_t_cand(role="core_position"),
            position=pos_core,
            now=GENERATED_AT,
            stop_ruling={"t_allowed": True},
        ).triggered
        is False
    )

    # T+1 locked -> blocked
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
    assert (
        evaluate_swing_t(
            _pos_t_cand(),
            position=pos_locked,
            now=GENERATED_AT,
            stop_ruling={"t_allowed": True},
        ).triggered
        is False
    )


# ---------------------------------------------------------------------------
# 3. Probe-basis matching, T-leg expansion, self-pairing settlement & review
# ---------------------------------------------------------------------------


def test_swing_t_probe_matching_self_pairing_and_review(tmp_path: Path) -> None:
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
    stop_ok = {
        "600000.SH": {
            "position_stop_state": "normal",
            "position_action": "hold_manage",
            "t_allowed": True,
            "positive_t_allowed": True,
            "reverse_t_allowed": True,
        }
    }

    # Observation-only default -> not fillable
    obs = run_minimal_v2_pipeline(
        run_id="run-t-obs",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "1" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "obs",
        candidate_provider=lambda: (_inv_t_cand(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings=stop_ok,
    )
    obs_plan = obs.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert obs_plan["action_type"] == "inverse_t"
    assert plan_is_fillable(obs_plan) is False
    assert "swing_t_observation_only" in obs_plan["reason_codes"]

    # Live mode -> fillable inverse_t with buyback commitment
    live = run_minimal_v2_pipeline(
        run_id="run-t-live",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "2" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "live",
        candidate_provider=lambda: (_inv_t_cand(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings=stop_ok,
        allow_swing_t_execution=True,
    )
    report = live.bundle.to_dict()
    plan = report["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "inverse_t"
    assert plan["action_source"] == "swing_t_inverse"
    assert plan_is_fillable(plan) is True
    assert plan["action_source_detail"]["buyback_commitment"]["quantity"] == 300

    after_buy_cash = Decimal("100000") - Decimal("10000") - Decimal("5")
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
                total_quantity=1000,
                sellable_quantity=1000,
                locked_quantity=0,
            )
        },
    )

    # Default expand_t_legs=False STILL refuses with t_legs_require_leg_expansion
    legacy_batch = build_paper_orders(
        report,
        account=account_state,
        policy=res.budget_policy,
        trade_date=TRADE_DATE,
        session="intraday",
        created_at=GENERATED_AT.isoformat(),
    )
    assert legacy_batch.orders == ()
    assert legacy_batch.rejections[0].reason_code == REASON_T_LEG

    # expand_t_legs=True emits paired sell + buy legs
    batch = build_paper_orders(
        report,
        account=account_state,
        policy=res.budget_policy,
        trade_date=TRADE_DATE,
        session="intraday",
        created_at=GENERATED_AT.isoformat(),
        expand_t_legs=True,
    )
    assert batch.rejections == () and len(batch.orders) == 2
    sell_leg = next(o for o in batch.orders if o.intent == "t_sell")
    buy_leg = next(o for o in batch.orders if o.intent == "t_buy")
    assert sell_leg.quantity == buy_leg.quantity == 300
    assert sell_leg.buyback_commitment is not None

    # Probe absent -> strictly refused (fail-closed)
    missing_probe = match_orders(
        (sell_leg,),
        account=account_state,
        policy=res.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("11.20"),
                probe_price=None,
            )
        },
        trade_date=TRADE_DATE,
        fill_basis=FILL_BASIS_PROBE,
    )
    assert missing_probe.fills == ()
    assert missing_probe.rejections[0].reason_code == REASON_PROBE_MISSING

    # Probe sell at 10:30 (11.20)
    sell_match = match_orders(
        (sell_leg,),
        account=account_state,
        policy=res.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("11.00"),
                probe_price=Decimal("11.20"),
                probe_at="2026-09-16T10:30:00+08:00",
            )
        },
        trade_date=TRADE_DATE,
        fill_basis=FILL_BASIS_PROBE,
    )
    assert sell_match.rejections == () and len(sell_match.fills) == 1
    assert sell_match.fills[0].fill_basis == "probe@10:30"

    # Unfulfilled buyback check catches sell-only fill!
    anomalies_unfilled = check_buyback_commitments(
        batch.orders, sell_match.fills, trade_date=TRADE_DATE
    )
    assert len(anomalies_unfilled) == 1
    assert anomalies_unfilled[0]["rule_id"] == "unfulfilled_buyback_commitment"

    # Probe buyback at 14:30 (10.90)
    buy_match = match_orders(
        (buy_leg,),
        account=account_state,
        policy=res.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("11.00"),
                probe_price=Decimal("10.90"),
                probe_at="2026-09-16T14:30:00+08:00",
            )
        },
        trade_date=TRADE_DATE,
        fill_basis=FILL_BASIS_PROBE,
    )
    assert buy_match.rejections == () and len(buy_match.fills) == 1
    assert buy_match.fills[0].fill_basis == "probe@14:30"

    both_fills = (*sell_match.fills, *buy_match.fills)
    assert (
        check_buyback_commitments(batch.orders, both_fills, trade_date=TRADE_DATE) == []
    )

    # Probe slippage disclosure
    disclosures = probe_slippage_disclosure(both_fills, {"600000.SH": Decimal("11.00")})
    assert len(disclosures) == 2

    # Settle both fills -> net quantity change is ZERO (1000 -> 1000)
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
        fills=both_fills,
        calendar=calendar,
        prices={"600000.SH": Decimal("11.00")},
        risk_per_share={"600000.SH": Decimal("0.50")},
        snapshot_at=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
    )
    qty_after = sum(p.total_quantity for p in settled.snapshot.portfolio.positions)
    assert qty_after == 1000
    assert settled.snapshot.portfolio.cash_balance > after_buy_cash
    assert settled.snapshot.account.reconciliation_status == "reconciled"


def test_stop_exit_and_reduce_beat_swing_t(tmp_path: Path) -> None:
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
        run_id="run-exit-beats-t",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "3" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out",
        candidate_provider=lambda: (_pos_t_cand(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={
            "600000.SH": {
                "position_stop_state": "confirmed_breakdown",
                "position_action": "exit_available",
                "stop_policy_id": "hb:exit",
                "role": "trading_position",
                "strategy_id": "range_pullback",
                "executable_quantity": 1000,
                "current_price": 10.20,
                "t_allowed": False,
                "ledger_conflict": False,
            }
        },
        allow_swing_t_execution=True,
    )
    plan = out.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "exit"
    assert plan["action_source"] == "position_stop_exit"

    # profit_reduce (REDUCE) also beats inverse_t
    out_pr = run_minimal_v2_pipeline(
        run_id="run-pr-beats-t",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "4" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "out-pr",
        candidate_provider=lambda: (_inv_t_cand(pressure=11.00),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings={
            "600000.SH": {
                "position_stop_state": "normal",
                "position_action": "hold_manage",
                "t_allowed": True,
                "positive_t_allowed": True,
                "reverse_t_allowed": True,
            }
        },
        allow_swing_t_execution=True,
    )
    pr_plan = out_pr.bundle.to_dict()["payload"]["execution_plans"][0]["plan"]
    assert pr_plan["action_type"] == "reduce"
    assert pr_plan["action_source"] == "profit_reduce"


def test_positive_t_probe_e2e_self_pairs_net_zero(tmp_path: Path) -> None:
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
    stop_ok = {
        "600000.SH": {
            "position_stop_state": "normal",
            "position_action": "hold_manage",
            "t_allowed": True,
            "positive_t_allowed": True,
            "reverse_t_allowed": True,
        }
    }
    live = run_minimal_v2_pipeline(
        run_id="run-pos-t-live",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "5" * 64,
        source_gate=_gate(),
        output_dir=tmp_path / "live-pos",
        candidate_provider=lambda: (_pos_t_cand(),),
        portfolio_snapshot=res.snapshot,
        budget_context=res.budget_context,
        budget_policy=res.budget_policy,
        risk_budget=Decimal("2000"),
        stop_rulings=stop_ok,
        allow_swing_t_execution=True,
    )
    report = live.bundle.to_dict()
    plan = report["payload"]["execution_plans"][0]["plan"]
    assert plan["action_type"] == "positive_t"
    assert plan["action_source"] == "observation_zone_t"
    assert plan_is_fillable(plan) is True

    after_buy_cash = Decimal("100000") - Decimal("10000") - Decimal("5")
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
        expand_t_legs=True,
    )
    assert batch.rejections == () and len(batch.orders) == 2
    buy_leg = next(o for o in batch.orders if o.intent == "t_buy")
    sell_leg = next(o for o in batch.orders if o.intent == "t_sell")
    assert buy_leg.buyback_commitment is None and sell_leg.buyback_commitment is None

    m_buy = match_orders(
        (buy_leg,),
        account=account_state,
        policy=res.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("10.30"),
                probe_price=Decimal("10.05"),
                probe_at="2026-09-16T10:30:00+08:00",
            )
        },
        trade_date=TRADE_DATE,
        fill_basis=FILL_BASIS_PROBE,
    )
    m_sell = match_orders(
        (sell_leg,),
        account=account_state,
        policy=res.budget_policy,
        bars={
            "600000.SH": SessionBar(
                symbol="600000.SH",
                trade_date=TRADE_DATE,
                close=Decimal("10.30"),
                probe_price=Decimal("10.45"),
                probe_at="2026-09-16T14:30:00+08:00",
            )
        },
        trade_date=TRADE_DATE,
        fill_basis=FILL_BASIS_PROBE,
    )
    assert m_buy.rejections == () and m_sell.rejections == ()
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
        fills=(*m_buy.fills, *m_sell.fills),
        calendar=calendar,
        prices={"600000.SH": Decimal("10.30")},
        risk_per_share={"600000.SH": Decimal("0.20")},
        snapshot_at=datetime(2026, 9, 16, 15, 0, tzinfo=CST),
    )
    qty_after = sum(p.total_quantity for p in settled.snapshot.portfolio.positions)
    assert qty_after == 1000
    assert settled.snapshot.portfolio.cash_balance > after_buy_cash
    assert settled.snapshot.account.reconciliation_status == "reconciled"


def test_probe_drift_disclosure_values_and_gaps() -> None:
    """探针漂移披露：每持仓票每时点一条，收盘价缺失的票不编数。

    diff 与 diff_pct 的号向与既有 probe_slippage_disclosure 一致：
    probe 价减收盘价——正 = 探针时点价高于收盘。
    """
    probe_marks = {
        "600000.SH": {"09:35": Decimal("10.10"), "10:30": Decimal("10.40")},
        "600036.SH": {"09:35": Decimal("39.00")},
    }
    close_bars = {"600000.SH": Decimal("10.80")}

    rows = disclose_probe_drift(probe_marks, close_bars)

    assert len(rows) == 2
    first, second = rows
    assert first["symbol"] == "600000.SH"
    assert first["probe_at"] == "09:35"
    assert first["probe_price"] == "10.10"
    assert first["close_price"] == "10.80"
    assert Decimal(first["diff"]) == Decimal("-0.70")
    assert first["diff_pct"] == f"{Decimal('-0.70') / Decimal('10.80') * 100:.4f}"
    assert second["probe_at"] == "10:30"
    assert Decimal(second["diff"]) == Decimal("-0.40")
    # 600036 没有收盘价：fail-closed 跳过，不编一个数凑披露。
    assert all(row["symbol"] != "600036.SH" for row in rows)


def test_probe_drift_disclosure_empty_without_inputs() -> None:
    """无持仓票或无探针数据 → 披露为空（观察模式的诚实空态）。"""
    assert disclose_probe_drift({}, {"600000.SH": Decimal("10.80")}) == []
    assert (
        disclose_probe_drift({"600000.SH": {}}, {"600000.SH": Decimal("10.80")}) == []
    )
