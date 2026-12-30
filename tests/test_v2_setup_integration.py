from datetime import datetime, timezone
from decimal import Decimal

from panfeng.automation.v2_pipeline import (
    build_v2_candidates_from_signal_input,
    run_minimal_v2_pipeline,
)
from panfeng.contracts import EvidenceStatus, SourceGate, SetupType, StructureStage
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger


def _row(**overrides):
    row = {
        "code": "000603.SZ",
        "name": "sample",
        "trade_date": "2026-09-10",
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.2,
        "ma20_slope_pct_5d": 0.0,
        "ma60_slope_pct_5d": -0.1,
        "ma_convergence_score": 2.0,
        "prior_high_20": 103.0,
        "volume_ratio_5": 1.1,
        "market_regime": "range",
        "sector_stage": "pre_launch",
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "structure_provenance": ["fact:000603.SZ:2026-09-10"],
    }
    row.update(overrides)
    return row


def test_signal_input_rows_are_projected_into_structure_and_setup_candidates():
    candidates = build_v2_candidates_from_signal_input({"rows": [_row()]})
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["structure_stage"] == StructureStage.PRELAUNCH_TURN.value
    assert candidate["setup_type"] == SetupType.REVERSAL_STARTER.value
    assert "setup_evaluation" in candidate


def test_pipeline_report_contains_real_structure_setup_projection(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    result = run_minimal_v2_pipeline(
        run_id="run-1",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "a" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: build_v2_candidates_from_signal_input(
            {"rows": [_row()]}
        ),
    )
    payload = result.bundle.to_dict()["payload"]
    assert payload["strategy_candidates"][0]["setup_type"] == "reversal_starter"
    assert payload["position_actions"][0]["structure_stage"] == "prelaunch_turn"
    assert payload["position_actions"][0]["setup_type"] == "reversal_starter"


def test_pipeline_applies_risk_and_resolves_same_symbol_strategies(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    candidates = (
        {
            "candidate_id": "000603.SZ:starter",
            "code": "000603.SZ",
            "structure_stage": "prelaunch_turn",
            "setup_type": "reversal_starter",
            "setup_status": "signal",
            "classification": "starter_only",
            "action_type": "open",
            "momentum_failure": True,
            "evidence_refs": ["evidence:starter"],
        },
        {
            "candidate_id": "000603.SZ:holding",
            "code": "000603.SZ",
            "structure_stage": "trend_extension",
            "setup_type": "breakout_follow",
            "setup_status": "signal",
            "classification": "hold_manage",
            "action_type": "hold",
            "has_position": True,
            "evidence_refs": ["evidence:holding"],
        },
    )

    result = run_minimal_v2_pipeline(
        run_id="run-risk-conflict",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "b" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: candidates,
    )

    payload = result.bundle.to_dict()["payload"]
    projected = {item["candidate_id"]: item for item in payload["strategy_candidates"]}
    # No account is bound, so ``portfolio_resolved`` is skipped rather than
    # forged; the plan and review hooks are still produced, so the run ends at
    # ``review_pending``.  It used to stall at ``risk_covered``.
    assert result.stage == "review_pending"
    assert projected["000603.SZ:starter"]["risk_overlay"]["status"] == "downgrade"
    assert projected["000603.SZ:holding"]["risk_overlay"]["status"] == "none"
    assert payload["conflict_resolutions"] == [
        {
            "symbol": "000603.SZ",
            "winner": {
                "action_type": "hold",
                "classification": "hold_manage",
                "evidence_refs": ["evidence:holding"],
                "reason_codes": [],
            },
            "suppressed": [
                {
                    "action_type": "open",
                    "classification": "starter_only",
                    "evidence_refs": ["evidence:starter"],
                    "reason_codes": ["momentum_failure"],
                }
            ],
            "resolution_rule": "priority:hold_manage",
            "reconfirmation_conditions": [],
        }
    ]
    assert payload["position_actions"][0]["classification"] == "hold_manage"
    assert payload["position_actions"][0]["action_type"] == "hold"
    assert payload["position_actions"][0]["executable"] is False
    assert (
        "portfolio_resolution_pending" in payload["position_actions"][0]["reason_codes"]
    )


def test_pipeline_hard_invalidation_suppresses_all_soft_bullish_fields(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    candidate = {
        "candidate_id": "000603.SZ:invalidated",
        "code": "000603.SZ",
        "structure_stage": "breakdown",
        "setup_type": "watch_or_reject",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "action_type": "open",
        "hard_invalidation": True,
        "market_tailwind": True,
        "sector_tailwind": True,
        "momentum_positive": True,
        "volume_positive": True,
        "vwap_reclaimed": True,
        "evidence_refs": ["evidence:hard-invalidation"],
    }

    result = run_minimal_v2_pipeline(
        run_id="run-hard-invalidation",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "c" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: (candidate,),
    )

    payload = result.bundle.to_dict()["payload"]
    risk = payload["strategy_candidates"][0]["risk_overlay"]
    assert risk["status"] == "veto"
    assert risk["hard_veto"] is True
    assert risk["reason_codes"] == ["hard_invalidation"]
    assert payload["position_actions"][0]["action_type"] == "no_action"
    assert payload["position_actions"][0]["classification"] == "reject"
    assert payload["position_actions"][0]["executable"] is False


def test_pipeline_preserves_starter_only_until_portfolio_resolution(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    candidate = {
        "candidate_id": "000603.SZ:starter",
        "code": "000603.SZ",
        "structure_stage": "prelaunch_turn",
        "setup_type": "reversal_starter",
        "setup_status": "signal",
        "classification": "starter_only",
        "action_type": "open",
        "evidence_refs": ["evidence:starter"],
    }

    result = run_minimal_v2_pipeline(
        run_id="run-starter",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "d" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: (candidate,),
    )

    action = result.bundle.to_dict()["payload"]["position_actions"][0]
    assert result.stage == "review_pending"
    assert action["classification"] == "starter_only"
    assert action["action_type"] == "open"
    assert action["executable"] is False
    assert "portfolio_resolution_pending" in action["reason_codes"]


def test_pipeline_resolves_account_budget_before_execution_plan(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    generated_at = datetime(2026, 9, 10, 10, tzinfo=timezone.utc)
    portfolio = LotLedger(starting_cash=Decimal("10000")).snapshot_at(generated_at)
    candidate = {
        "candidate_id": "000603.SZ:confirmed",
        "code": "000603.SZ",
        "structure_stage": "trend_reclaim",
        "setup_type": "trend_reclaim_vwap",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "market_regime": "trend",  # 批次 60 组合层仓位总闸；trend cap=1.0 不改本测试语义
        "action_type": "open",
        "entry_band": [9.8, 10.0],
        "pressure": 11.0,
        "invalidation": 9.5,
        "desired_quantity": 300,
        "current_price": 10.0,
        "role": "trading",
        "strategy_id": "ma5_pullback",
        "sector_id": "nonferrous",
        "correlation_id": "metals",
        "has_fresh_setup": True,
        "evidence_refs": ["evidence:confirmed"],
    }

    result = run_minimal_v2_pipeline(
        run_id="run-portfolio-resolved",
        trade_date="2026-09-10",
        generated_at=generated_at,
        input_manifest_hash="sha256:" + "f" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: (candidate,),
        portfolio_snapshot=portfolio,
        budget_context=BudgetContext(
            as_of=generated_at,
            available_cash=Decimal("10000"),
        ),
        budget_policy=BudgetPolicy(
            symbol_cap=Decimal("5000"),
            strategy_cap=Decimal("5000"),
            sector_cap=Decimal("5000"),
            correlation_cap=Decimal("5000"),
            hard_risk_cash_reserve=Decimal("2000"),
        ),
    )

    payload = result.bundle.to_dict()["payload"]
    action = payload["position_actions"][0]
    assert result.stage == "review_pending"
    assert action["sellable_quantity"] == 0
    assert action["locked_quantity"] == 0
    assert action["executable"] is False
    assert "portfolio_resolution_pending" not in action["reason_codes"]
    assert "execution_plan_pending" in action["reason_codes"]
    assert payload["account_constraints"]["cash_available"] == "10000"
    assert payload["account_constraints"]["cash_reserved"] == "2000"
    assert payload["account_constraints"]["budget_decisions"] == [
        {
            "decision_id": f"{payload['run_id']}:000603.SZ:budget",
            "symbol": "000603.SZ",
            "status": "proposed",
            "proposed_quantity": 300,
            "binding_cap": None,
            "reason_codes": [],
            "cash_delta": "-3000.0",
            "exposure_delta": "3000.0",
            "level_headrooms": [
                {"level": "market_risk", "headroom": None},
                {"level": "correlation", "headroom": "5000"},
                {"level": "sector", "headroom": "5000"},
                {"level": "strategy", "headroom": "5000"},
                {"level": "symbol", "headroom": "5000"},
            ],
        }
    ]


def test_pipeline_allocates_one_shared_budget_across_multiple_candidates(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    generated_at = datetime(2026, 9, 10, 10, tzinfo=timezone.utc)
    portfolio = LotLedger(starting_cash=Decimal("3000")).snapshot_at(generated_at)

    def candidate(symbol: str) -> dict[str, object]:
        return {
            "candidate_id": f"{symbol}:confirmed",
            "code": symbol,
            "structure_stage": "trend_reclaim",
            "setup_type": "trend_reclaim_vwap",
            "setup_status": "signal",
            "classification": "confirmed_entry",
            "market_regime": "trend",  # 批次 60 组合层仓位总闸；trend cap=1.0 不改本测试语义
            "action_type": "open",
            "entry_band": [9.8, 10.0],
            "pressure": 11.0,
            "invalidation": 9.5,
            "desired_quantity": 300,
            "current_price": 10.0,
            "role": "trading",
            "strategy_id": f"strategy:{symbol}",
            "sector_id": "nonferrous",
            "correlation_id": "metals",
            "has_fresh_setup": True,
            "evidence_refs": [f"evidence:{symbol}"],
        }

    result = run_minimal_v2_pipeline(
        run_id="run-shared-budget",
        trade_date="2026-09-10",
        generated_at=generated_at,
        input_manifest_hash="sha256:" + "1" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: (
            candidate("600020.SH"),
            candidate("600010.SH"),
        ),
        portfolio_snapshot=portfolio,
        budget_context=BudgetContext(
            as_of=generated_at,
            available_cash=Decimal("3000"),
        ),
        budget_policy=BudgetPolicy(
            symbol_cap=Decimal("10000"),
            strategy_cap=Decimal("10000"),
            sector_cap=Decimal("10000"),
            correlation_cap=Decimal("10000"),
        ),
    )

    decisions = {
        item["symbol"]: item
        for item in result.bundle.to_dict()["payload"]["account_constraints"][
            "budget_decisions"
        ]
    }
    assert decisions["600010.SH"]["proposed_quantity"] == 300
    assert decisions["600020.SH"]["status"] == "rejected"
    assert decisions["600020.SH"]["proposed_quantity"] == 0


def test_pipeline_fails_closed_on_positive_and_inverse_t_conflict(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    candidates = tuple(
        {
            "candidate_id": f"000603.SZ:{action_type}",
            "code": "000603.SZ",
            "structure_stage": "trend_extension",
            "setup_type": "breakout_follow",
            "setup_status": "signal",
            "classification": "hold_manage",
            "action_type": action_type,
            "has_position": True,
            "evidence_refs": [f"evidence:{action_type}"],
        }
        for action_type in ("positive_t", "inverse_t")
    )

    result = run_minimal_v2_pipeline(
        run_id="run-t-conflict",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "e" * 64,
        source_gate=gate,
        output_dir=tmp_path,
        candidate_provider=lambda: candidates,
    )

    payload = result.bundle.to_dict()["payload"]
    assert result.bundle.status == "partial"
    assert result.stage == "candidates_generated"
    assert payload["data_integrity"]["reason_codes"] == ["risk_resolution_failed"]
    assert payload["position_actions"][0]["action_type"] == "no_action"
    assert payload["position_actions"][0]["executable"] is False


def test_repair_watch_downgrades_pullbacks_to_starter_only_and_blocks_breakout():
    range_row = _row(
        code="600001.SH",
        market_regime="range",
        sector_stage="repair_watch",
        close=10.0,
        ma5=9.9,
        low=9.85,
        ma20=9.8,
        ma60=9.5,
        invalidation_price=9.5,
    )
    ma_pb_row = _row(
        code="600002.SH",
        market_regime="trend",
        sector_stage="repair_watch",
        close=99.0,
        ma5=100.0,
        ma10=98.5,
        ma20=97.0,
        ma60=95.0,
        ma5_slope_pct_5d=0.2,
        ma20_slope_pct_5d=0.2,
        ma60_slope_pct_5d=0.2,
        volume_price_state="pullback_volume_ok",
        intraday_vwap=98.5,
        pressure=110.0,
        invalidation_price=95.0,
    )
    breakout_row = _row(
        code="600003.SH",
        market_regime="trend",
        sector_stage="repair_watch",
        close=111.0,
        ma5=108.0,
        ma20=102.0,
        ma60=95.0,
        ma5_slope_pct_5d=0.3,
        ma20_slope_pct_5d=0.2,
        ma60_slope_pct_5d=0.2,
        prior_high_20=110.0,
        volume_ratio_5=1.4,
        intraday_vwap=109.0,
        sector_sync=True,
        invalidation_price=102.0,
    )
    candidates = {
        item["code"]: item
        for item in build_v2_candidates_from_signal_input(
            {"rows": [range_row, ma_pb_row, breakout_row]},
            mode="close",
        )
    }

    def _reasons(item: dict[str, object]) -> list[object]:
        raw = item["reason_codes"]
        assert isinstance(raw, list)
        return raw

    rp = candidates["600001.SH"]
    assert rp["setup_type"] == SetupType.RANGE_PULLBACK.value
    assert rp["classification"] == "starter_only"
    assert "sector_repair_watch_starter" in _reasons(rp)
    assert rp["position_scale"] == "sector_repair_watch_third"
    assert rp["t1_overnight_plan"] is not None

    mp = candidates["600002.SH"]
    assert mp["setup_type"] == SetupType.MA_PULLBACK_CONFIRM.value
    assert mp["classification"] == "starter_only"
    assert "sector_repair_watch_starter" in _reasons(mp)
    assert mp["position_scale"] == "sector_repair_watch_third"
    assert mp["t1_overnight_plan"] is not None

    bo = candidates["600003.SH"]
    assert bo["setup_type"] == SetupType.BREAKOUT_FOLLOW.value
    assert bo["classification"] == "watch_only"
    assert "condition_failed:sector_strong_for_breakout" in _reasons(bo)

    reversal_repair = _row(
        code="600004.SH",
        sector_stage="repair_watch",
        close=100.0,
        ma5=99.0,
        ma20=98.0,
        ma60=105.0,
        invalidation_price=95.0,
        macd_histogram=0.5,
    )
    range_pre_launch = _row(
        code="600005.SH",
        market_regime="range",
        sector_stage="pre_launch",
        close=10.0,
        ma5=9.9,
        low=9.85,
        ma20=9.8,
        ma60=9.5,
        invalidation_price=9.5,
    )
    breakout_unavailable = _row(
        code="600006.SH",
        market_regime="trend",
        sector_stage="unavailable",
        close=111.0,
        ma5=108.0,
        ma20=102.0,
        ma60=95.0,
        ma5_slope_pct_5d=0.3,
        ma20_slope_pct_5d=0.2,
        ma60_slope_pct_5d=0.2,
        prior_high_20=110.0,
        volume_ratio_5=1.4,
        intraday_vwap=109.0,
        sector_sync=True,
        invalidation_price=102.0,
    )
    guarded = {
        item["code"]: item
        for item in build_v2_candidates_from_signal_input(
            {"rows": [reversal_repair, range_pre_launch, breakout_unavailable]},
            mode="close",
        )
    }
    assert guarded["600004.SH"]["classification"] == "watch_only"
    assert "veto:sector_repair_watch" in _reasons(guarded["600004.SH"])
    assert guarded["600005.SH"]["classification"] == "watch_only"
    assert "condition_failed:sector_ready_for_range_pullback" in _reasons(
        guarded["600005.SH"]
    )
    assert guarded["600006.SH"]["classification"] == "watch_only"
    assert "condition_unknown:sector_strong_for_breakout" in _reasons(
        guarded["600006.SH"]
    )


def test_pipeline_sizes_repair_watch_pullback_at_one_third_of_confirmed(tmp_path):
    gate = SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )
    generated_at = datetime(2026, 9, 10, 10, tzinfo=timezone.utc)
    portfolio = LotLedger(starting_cash=Decimal("200000")).snapshot_at(generated_at)

    def _run(tag: str, sector_stage: str) -> dict[str, object]:
        row = _row(
            code="600001.SH",
            market_regime="range",
            sector_stage=sector_stage,
            close=10.0,
            ma5=9.9,
            low=9.85,
            ma20=9.8,
            ma60=9.5,
            invalidation_price=9.5,
        )
        result = run_minimal_v2_pipeline(
            run_id=f"run-{tag}",
            trade_date="2026-09-10",
            generated_at=generated_at,
            input_manifest_hash="sha256:" + ("1" if tag == "strong" else "2") * 64,
            source_gate=gate,
            output_dir=tmp_path / tag,
            candidate_provider=lambda: build_v2_candidates_from_signal_input(
                {"rows": [row]}, mode="close"
            ),
            portfolio_snapshot=portfolio,
            budget_context=BudgetContext(
                as_of=generated_at,
                available_cash=Decimal("200000"),
            ),
            budget_policy=BudgetPolicy(
                symbol_cap=Decimal("100000"),
                strategy_cap=Decimal("100000"),
                sector_cap=Decimal("100000"),
                correlation_cap=Decimal("100000"),
            ),
            risk_budget=Decimal("1800"),
        )
        return result.bundle.to_dict()["payload"]["strategy_candidates"][0]

    strong = _run("strong", "right_side_confirmed")
    repair = _run("repair", "repair_watch")
    assert strong["classification"] == "confirmed_entry"
    assert repair["classification"] == "starter_only"
    assert strong["desired_quantity"] == 1800
    assert repair["desired_quantity"] == 600
    assert repair["starter_position_cap"] == "planned_risk_position_third"
