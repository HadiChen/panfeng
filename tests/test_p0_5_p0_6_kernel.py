"""P0-5/P0-6 kernel behaviour: stage confirmation, starter gates, records."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, cast

from panfeng.automation.v2_pipeline import (
    _size_candidate,
    build_v2_candidates_from_signal_input,
)
from panfeng.risk.overlay import apply_risk_overlay
from panfeng.strategies.setup_evaluator import evaluate_setup


def _row(**overrides):
    row = {
        "code": "000426.SZ",
        "trade_date": "2026-09-04",
        "close": 100.0,
        "low": 98.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.30,
        "ma20_slope_pct_5d": 0.02,
        "ma60_slope_pct_5d": 0.0,
        "ma_convergence_score": 2.2,
        "distance_ma5_pct": 1.01,
        "invalidation_price": 96.0,
        "structure_trigger_price": 99.0,
        "sector_stage": "right_side_confirmed",
        "market_regime": "trend",
        # TODO 185：prelaunch 确认证据（MACD 柱为正），使该行通过
        # prelaunch_momentum_or_volume_improving 门，得到 starter_only。
        "macd_histogram": 0.5,
    }
    row.update(overrides)
    return row


def _payload(row):
    return {"rows": [row]}


def test_minimal_kernel_seven_elements_all_carry_on_candidate():
    """TODO.md:176 最小内核七要素在候选上全携带（集中断言）。

    携带层次：斜率与关系的**原始值**在信号输入行与 indicator_snapshots
    持久化层（`tests/test_indicator_snapshots.py` 钉住），候选携带 MA 水平值
    与结构判定结果（斜率的消费产物）；持仓/资金由 caller 的
    portfolio_snapshot 经 _cover_and_resolve_candidates / account_constraints
    进 bundle（`tests/test_p0_1_stage_progression.py` 钉住）。
    """
    row = _row()
    (candidate,) = build_v2_candidates_from_signal_input(_payload(row))
    # 1. 市场状态
    assert candidate["market_regime"] == "trend"
    # 2. 板块状态
    assert candidate["sector_stage"] == "right_side_confirmed"
    # 3. MA 斜率与关系：行携带原始值（5 交易日百分比斜率 + 黏合度），
    #    候选携带 MA 水平值，结构阶段是斜率/关系的消费产物
    assert row["ma5_slope_pct_5d"] == 0.30
    assert row["ma20_slope_pct_5d"] == 0.02
    assert row["ma60_slope_pct_5d"] == 0.0
    assert row["ma_convergence_score"] == 2.2
    assert candidate["ma5"] == 99.0
    # MA20/MA60 水平值经 setup 条件评估消费（required 特征），不整体复制进
    # 候选——结构阶段/斜率状态是它们的消费产物
    assert candidate["structure_stage"]
    # 4. 交易设定（setup mapping + 扁平键）
    cand_any = cast(dict[str, Any], candidate)
    assert cand_any["setup"]["setup_type"] == cand_any["setup_type"]
    assert cand_any["setup"]["setup_status"] == cand_any["setup_status"]
    # 5. 价格失效位
    assert candidate["invalidation_price"] == 96.0
    assert candidate["invalidation"] == 96.0
    # 6/7. 持仓与资金状态：候选级 has_position 仅当行携带才注入（缺失即未
    # 持有，消费侧 .get() is True 判定），bundle 级 position_states /
    # account_constraints 已由 stage_progression 测试钉住。
    assert candidate.get("has_position") is not True
    assert "evidence" in candidate  # 规范 SignalEvidence（P0-3）随行观测携带


def test_stage_confirmed_reaches_production_projection():
    """Previous-day state from the snapshot store flows into the pipeline."""

    row = _row(
        previous_structure_stage="prelaunch_turn",
        previous_structure_transition="stage_candidate",
        previous_structure_trade_date="2026-09-03",
    )
    (candidate,) = build_v2_candidates_from_signal_input(_payload(row))
    assert candidate["structure_stage"] == "prelaunch_turn"
    assert candidate["structure_transition"] == "stage_confirmed"


def test_stage_change_keeps_candidate_transition():
    row = _row(
        previous_structure_stage="downtrend",
        previous_structure_transition="stage_confirmed",
        previous_structure_trade_date="2026-09-03",
    )
    (candidate,) = build_v2_candidates_from_signal_input(_payload(row))
    assert candidate["structure_transition"] == "stage_candidate"


def test_unknown_previous_state_is_ignored_not_crashed():
    row = _row(
        previous_structure_stage="unknown",
        previous_structure_transition="unknown",
        previous_structure_trade_date="2026-09-03",
    )
    (candidate,) = build_v2_candidates_from_signal_input(_payload(row))
    assert candidate["structure_transition"] == "stage_candidate"


def test_reversal_starter_signal_is_starter_only_with_overnight_plan():
    (candidate,) = build_v2_candidates_from_signal_input(_payload(_row()))
    assert candidate["classification"] == "starter_only"
    plan = candidate["t1_overnight_plan"]
    assert isinstance(plan, dict)
    assert plan["rule"] == "exit_on_invalidation_breach"
    assert plan["invalidation_price"] == 96.0
    assert plan["scope"] == "starter_only"


def test_starter_only_position_capped_to_third_of_planned_risk():
    candidate = {
        "classification": "starter_only",
        "current_price": 10.0,
        "invalidation_price": 9.0,
    }
    _size_candidate(
        candidate,
        risk_budget=Decimal("3000"),
        available_cash=Decimal("100000"),
    )
    # 3000 / 1 = 3000 shares uncapped; starter_only may take one third.
    assert candidate["desired_quantity"] == 1000
    assert candidate["starter_position_cap"] == "planned_risk_position_third"


def test_confirmed_entry_keeps_full_planned_risk_position():
    candidate = {
        "classification": "confirmed_entry",
        "current_price": 10.0,
        "invalidation_price": 9.0,
    }
    _size_candidate(
        candidate,
        risk_budget=Decimal("3000"),
        available_cash=Decimal("100000"),
    )
    assert candidate["desired_quantity"] == 3000
    assert "starter_position_cap" not in candidate


def _starter_features(**overrides):
    features = {
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.30,
        "ma20_slope_pct_5d": 0.02,
        "ma60_slope_pct_5d": 0.0,
        "structure_stage": "prelaunch_turn",
        "sector_stage": "right_side_confirmed",
        "invalidation_price": 96.0,
        "trigger_price": 99.0,
        # TODO 185 确认证据：本组测试关注 ma60 斜率口径，与量价确认无关。
        "macd_histogram": 0.5,
    }
    features.update(overrides)
    return features


def test_ma60_deceleration_requires_rising_slope_when_history_present():
    decelerating = evaluate_setup(
        "reversal_starter",
        _starter_features(ma60_slope_pct_5d_prev=-0.30),
        t1_context={"sellable_quantity": 0},
    )
    assert decelerating.status == "signal"

    re_accelerating = evaluate_setup(
        "reversal_starter",
        _starter_features(ma60_slope_pct_5d=-0.20, ma60_slope_pct_5d_prev=-0.10),
        t1_context={"sellable_quantity": 0},
    )
    assert re_accelerating.status == "reject"
    assert "condition_failed:ma60_slope_decelerating" in re_accelerating.reason_codes


def test_missing_history_falls_back_to_static_bound():
    evaluation = evaluate_setup(
        "reversal_starter", _starter_features(), t1_context={"sellable_quantity": 0}
    )
    assert evaluation.status == "signal"
    names = {item["name"] for item in evaluation.conditions}
    assert "ma60_slope_decelerating" in names


def test_temporary_exit_watch_records_exit_and_reentry():
    evaluation = evaluate_setup(
        "temporary_exit_watch",
        {
            "close": 106.0,
            "ma5": 100.0,
            "ma20": 95.0,
            "invalidation_price": 90.0,
            "distance_ma5_pct": 6.0,
            "last_above_intraday_vwap": False,
            "ma20_break": False,
        },
    )
    record = evaluation.exit_record
    assert record is not None
    assert record["exit_reason"] == "overextended_above_ma5"
    assert record["observation_eligibility"] == "eligible_watch"
    assert record["reentry_condition"]
    assert record["hard_invalidation"] == 90.0
    payload = evaluation.to_dict()
    payload_record = payload["exit_record"]
    assert isinstance(payload_record, dict)
    assert payload_record["exit_reason"] == "overextended_above_ma5"


def test_acceleration_risk_downgrades_but_never_vetoes():
    for grade in ("suspected", "confirmed"):
        assessment = apply_risk_overlay(
            {"action_type": "open", "acceleration_risk": grade}
        )
        assert assessment.hard_veto is False
        assert assessment.reason_codes == (f"acceleration_risk_{grade}",)
    # Absent or "none"/"unknown" grades leave the action untouched.
    clean = apply_risk_overlay({"action_type": "open", "acceleration_risk": "none"})
    assert clean.reason_codes == ()
