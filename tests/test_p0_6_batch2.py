"""P0-6 batch 2: routed pullback setups, vetoes, confirmation gate, early window."""

from __future__ import annotations

from decimal import Decimal

from panfeng.automation.v2_pipeline import (
    _size_candidate,
    build_v2_candidates_from_signal_input,
)
from panfeng.contracts import SetupType
from panfeng.strategies.setup_evaluator import (
    evaluate_setup,
    evaluate_starter_confirmation,
    route_setup,
    structures_for_setup,
)

T1 = {"sellable_quantity": 0}


# ---------------------------------------------------------------- routing


def test_ma5_pullback_context_routes_trend_reclaim_to_ma_pullback():
    pullback = {"close": 99.5, "ma5": 100.0}
    reclaim_follow = {"close": 103.0, "ma5": 100.0}
    assert route_setup("trend_reclaim", pullback) is SetupType.MA_PULLBACK_CONFIRM
    assert route_setup("trend_reclaim", reclaim_follow) is SetupType.TREND_RECLAIM_VWAP
    assert route_setup("trend_reclaim", {"close": None, "ma5": None}) is (
        SetupType.TREND_RECLAIM_VWAP
    )


def test_base_building_routes_to_ma20_support_reclaim():
    assert route_setup("base_building", {}) is SetupType.MA20_SUPPORT_RECLAIM
    assert structures_for_setup(SetupType.MA20_SUPPORT_RECLAIM) == ("base_building",)
    assert structures_for_setup(SetupType.MA_PULLBACK_CONFIRM) == (
        "trend_pullback",
        "trend_reclaim",
    )


def test_trend_pullback_routes_to_ma_pullback_but_stays_fail_closed():
    """2026-11-11 结构规则空洞修复：新形态进严格评估，gate 一格不放宽。

    缺日内分钟证据（intraday_vwap / last_above_intraday_vwap /
    new_low_15m / new_low_30m）时仍必须 fail-closed，绝不产出 signal。
    """
    features = {
        "structure_stage": "trend_pullback",
        "close": 103.0,
        "ma5": 105.0,
        "ma20": 100.0,
        "ma60": 95.0,
        "ma5_slope_pct_5d": 0.80,
        "ma20_slope_pct_5d": 0.45,
        "invalidation_price": 90.0,
    }
    assert route_setup("trend_pullback", features) is SetupType.MA_PULLBACK_CONFIRM
    assert "trend_pullback" in structures_for_setup(SetupType.MA_PULLBACK_CONFIRM)
    evaluation = evaluate_setup(SetupType.MA_PULLBACK_CONFIRM, features, t1_context=T1)
    assert not evaluation.has_signal
    assert any(code.startswith("missing_required:") for code in evaluation.reason_codes)


# ------------------------------------------------- ma_pullback_confirm (212)


def _pullback_features(**overrides):
    features = {
        "structure_stage": "trend_reclaim",
        "close": 99.5,
        "ma5": 100.0,
        "ma10": 99.2,
        "ma20": 98.0,
        "ma5_slope_pct_5d": 0.30,
        "intraday_vwap": 99.0,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "invalidation_price": 96.0,
        "pressure": 105.0,
        "volume_price_state": "pullback_volume_ok",
    }
    features.update(overrides)
    return features


def test_ma_pullback_confirm_positive_case_signals():
    evaluation = evaluate_setup(
        "ma_pullback_confirm", _pullback_features(), t1_context=T1
    )
    assert evaluation.status == "signal"
    names = {item["name"] for item in evaluation.conditions}
    assert {"pullback_holds_ma10", "invalidation_below_price"} <= names


def test_ma_pullback_vetoes_sector_retreat_failed_vwap_and_volume_break():
    retreat = evaluate_setup(
        "ma_pullback_confirm",
        _pullback_features(sector_stage="retreat"),
        t1_context=T1,
    )
    assert retreat.status == "reject"
    assert "veto:sector_retreat" in retreat.reason_codes

    failed_vwap = evaluate_setup(
        "ma_pullback_confirm",
        _pullback_features(last_above_intraday_vwap=False),
        t1_context=T1,
    )
    assert failed_vwap.status == "reject"
    assert "veto:failed_reclaim_vwap" in failed_vwap.reason_codes

    volume_break = evaluate_setup(
        "ma_pullback_confirm",
        _pullback_features(close=97.0, ma20=98.0, volume_ratio_5=2.0),
        t1_context=T1,
    )
    assert volume_break.status == "reject"
    assert "veto:volume_break_ma20" in volume_break.reason_codes


def test_ma_pullback_supporting_conditions_cannot_flip_status():
    weak_support = evaluate_setup(
        "ma_pullback_confirm",
        _pullback_features(sector_sync=False, volume_ratio_5=0.5, macd_histogram=-0.2),
        t1_context=T1,
    )
    assert weak_support.status == "signal"


# --------------------------------------------- ma20_support_reclaim (215/216)


def _support_features(**overrides):
    features = {
        "structure_stage": "base_building",
        "close": 99.0,
        "ma20": 100.0,
        "ma60": 105.0,
        "ma20_slope_pct_5d": 0.0,
        "intraday_vwap": 98.5,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "invalidation_price": 95.0,
        "sector_stage": "right_side_confirmed",
        "volume_price_state": "neutral",
    }
    features.update(overrides)
    return features


def test_ma20_support_positive_case_signals_and_chip_only_explains():
    evaluation = evaluate_setup(
        "ma20_support_reclaim", _support_features(), t1_context=T1
    )
    assert evaluation.status == "signal"
    # Chip evidence is a supporting reading: present or absent, it cannot
    # create or kill the setup by itself.
    with_chip = evaluate_setup(
        "ma20_support_reclaim",
        _support_features(chip_dense_zone_low=98.0),
        t1_context=T1,
    )
    assert with_chip.status == "signal"


def test_ma20_support_requires_price_to_stay_near_both_sides_of_ma20():
    """A reclaim setup is a support test, not a chase above the anchor.

    ``close >= ma20 * 0.98`` alone accepts a price arbitrarily far above MA20.
    The bounded side is explicit: within 3% above the medium average, matching
    the existing breakout-pullback caliber.
    """
    near = evaluate_setup(
        "ma20_support_reclaim",
        _support_features(close=102.9, ma20=100.0),
        t1_context=T1,
    )
    assert near.status == "signal"

    extended = evaluate_setup(
        "ma20_support_reclaim",
        _support_features(close=103.1, ma20=100.0),
        t1_context=T1,
    )
    assert extended.status == "reject"
    assert "condition_failed:price_near_ma20" in extended.reason_codes


def test_ma20_support_rejects_break_and_sector_retreat():
    broken = evaluate_setup(
        "ma20_support_reclaim", _support_features(ma20_break=True), t1_context=T1
    )
    assert broken.status == "reject"

    retreat = evaluate_setup(
        "ma20_support_reclaim", _support_features(sector_stage="retreat"), t1_context=T1
    )
    assert retreat.status == "reject"
    assert "veto:sector_retreat" in retreat.reason_codes


# ---------------------------------------- trend_reclaim_vwap supporting (218)


def test_trend_reclaim_supporting_conditions_record_not_gate():
    evaluation = evaluate_setup(
        "trend_reclaim_vwap",
        {
            "structure_stage": "trend_reclaim",
            "close": 103.0,
            "ma60": 101.0,
            "ma5": 100.0,
            "ma20": 98.0,
            "ma5_slope_pct_5d": 0.30,
            "ma10_slope_pct_5d": 0.15,
            "ma20_slope_pct_5d": 0.20,
            "ma60_slope_pct_5d": -0.05,
            # anchored VWAP within 3% of MA60 (101.0) - the reclaim is not
            # chasing extended price (TODO 220).
            "vwap_20": 100.0,
            "intraday_vwap": 102.0,
            "last_above_intraday_vwap": True,
            "new_low_15m": False,
            "new_low_30m": False,
            "invalidation_price": 99.0,
            "market_context_direction": "tailwind",
            "sector_stage": "right_side_confirmed",
            "sector_sync": True,
        },
        t1_context=T1,
    )
    assert evaluation.status == "signal"
    names = {item["name"] for item in evaluation.conditions}
    assert {"volume_healthy", "macd_not_exhausted", "anchored_vwap_support"} <= names
    states = {
        item["name"]: item["state"]
        for item in evaluation.conditions
        if item["name"] in {"volume_healthy", "macd_not_exhausted"}
    }
    assert states == {"volume_healthy": "unknown", "macd_not_exhausted": "unknown"}


# ---------------------------------------- starter confirmation gate (226/192)


def test_starter_confirmation_requires_trigger_ma5_and_sector():
    confirmed = evaluate_starter_confirmation(
        {
            "close": 101.0,
            "trigger_price": 99.0,
            "ma5_slope_pct_5d": 0.30,
            "sector_sync": True,
            "invalidation_price": 96.0,
        },
        t1_context=T1,
    )
    assert confirmed.status == "signal"

    ma5_turned_down = evaluate_starter_confirmation(
        {
            "close": 101.0,
            "trigger_price": 99.0,
            "ma5_slope_pct_5d": -0.20,
            "sector_sync": True,
            "invalidation_price": 96.0,
        },
        t1_context=T1,
    )
    assert ma5_turned_down.status == "reject"
    assert "condition_failed:ma5_not_returned_down" in ma5_turned_down.reason_codes

    no_sector = evaluate_starter_confirmation(
        {
            "close": 101.0,
            "trigger_price": 99.0,
            "ma5_slope_pct_5d": 0.30,
            "sector_sync": False,
            "invalidation_price": 96.0,
        },
        t1_context=T1,
    )
    assert no_sector.status == "reject"


# ------------------------------------------------- early session window (225)


def _breakout_row(**overrides):
    row = {
        "code": "000426.SZ",
        "trade_date": "2026-09-04",
        "close": 110.0,
        "ma5": 100.0,
        "ma20": 97.0,
        "ma60": 94.0,
        "ma5_slope_pct_5d": 0.50,
        "ma20_slope_pct_5d": 0.30,
        "ma60_slope_pct_5d": 0.20,
        "ma_convergence_score": 14.5,
        "prior_high_20": 108.0,
        "volume_ratio_5": 1.5,
        "intraday_vwap": 109.0,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "invalidation_price": 100.0,
        "structure_trigger_price": 108.0,
        "sector_stage": "right_side_confirmed",
        "sector_sync": True,
        "market_regime": "trend",
        "probe_window_end": "14:30",
    }
    row.update(overrides)
    return row


def test_early_window_blocks_confirmed_entry_above_trigger():
    payload = {"rows": [_breakout_row(probe_window_end="10:30")], "mode": "intraday"}
    (candidate,) = build_v2_candidates_from_signal_input(payload)
    assert candidate["setup_status"] == "signal"
    # The breakout signal itself stands, but an early window may only start a
    # probe: confirmed_entry is not available yet.
    assert candidate["classification"] == "starter_only"
    assert candidate["t1_overnight_plan"] is not None


def test_early_window_below_trigger_is_watch_not_entry():
    # Signal intact (close still above the breakout prior high) but below the
    # explicit trigger level: the early window allows no entry at all.
    payload = {
        "rows": [
            _breakout_row(
                probe_window_end="10:30", close=108.5, structure_trigger_price=109.0
            )
        ],
        "mode": "intraday",
    }
    (candidate,) = build_v2_candidates_from_signal_input(payload)
    assert candidate["classification"] == "watch_only"
    reason_codes = candidate["reason_codes"]
    assert isinstance(reason_codes, list)
    assert "early_window_no_trigger_above" in reason_codes


def test_late_window_and_close_mode_keep_confirmed_entry():
    late = build_v2_candidates_from_signal_input(
        {"rows": [_breakout_row(probe_window_end="14:30")], "mode": "intraday"}
    )[0]
    assert late["classification"] == "confirmed_entry"

    close_mode = build_v2_candidates_from_signal_input(
        {"rows": [_breakout_row(probe_window_end="10:30")], "mode": "close"}
    )[0]
    assert close_mode["classification"] == "confirmed_entry"


def test_explicit_close_mode_restores_real_confirmed_entry_time_validity():
    """The final signal artifact has no mode; the decision service knows it.

    On 2026-11-10 a real ``ma_pullback_confirm`` row passed every setup gate.
    Reading only ``payload["mode"]`` made that close run look mode-less and
    downgrade it to ``tomorrow_confirm``, which ActionPlan then refused as
    ``candidate_not_today_actionable``.  Both explicit-mode and literal
    payload-mode projections must keep the row actionable.
    """
    payload = {"rows": [_breakout_row(probe_window_end="10:30", close=109.5)]}
    explicit = build_v2_candidates_from_signal_input(payload, mode="close")[0]
    assert explicit["classification"] == "confirmed_entry"
    assert explicit["candidate_classification"] == "today_actionable"

    # Direct callers that still carry mode on the artifact keep that fallback.
    embedded = build_v2_candidates_from_signal_input(payload | {"mode": "close"})[0]
    assert embedded["candidate_classification"] == "today_actionable"

    # No mode anywhere remains fail-closed.
    missing = build_v2_candidates_from_signal_input(payload)[0]
    assert missing["candidate_classification"] == "tomorrow_confirm"


def test_unknown_window_end_fails_closed_to_early():
    payload = {"rows": [_breakout_row(probe_window_end="unknown")], "mode": "intraday"}
    (candidate,) = build_v2_candidates_from_signal_input(payload)
    assert candidate["classification"] == "starter_only"


# ---------------------------------------------- sizing hierarchy (TODO 218)


def test_trend_reclaim_sizes_below_pullback_confirm():
    reclaim = {
        "classification": "confirmed_entry",
        "setup_type": "trend_reclaim_vwap",
        "current_price": 10.0,
        "invalidation_price": 9.0,
    }
    _size_candidate(
        reclaim, risk_budget=Decimal("3000"), available_cash=Decimal("100000")
    )
    assert reclaim["desired_quantity"] == 1500
    assert reclaim["position_scale"] == "trend_reclaim_half"

    pullback = {
        "classification": "confirmed_entry",
        "setup_type": "ma_pullback_confirm",
        "current_price": 10.0,
        "invalidation_price": 9.0,
    }
    _size_candidate(
        pullback, risk_budget=Decimal("3000"), available_cash=Decimal("100000")
    )
    assert pullback["desired_quantity"] == 3000
    assert "position_scale" not in pullback


def test_breakout_follow_sizes_at_half_the_planned_risk_position():
    # TODO 224: a breakout follow is a probe into extension and sizes at half
    # the planned risk position, mirroring the reclaim discipline.
    breakout = {
        "classification": "confirmed_entry",
        "setup_type": "breakout_follow",
        "current_price": 10.0,
        "invalidation_price": 9.0,
    }
    _size_candidate(
        breakout, risk_budget=Decimal("3000"), available_cash=Decimal("100000")
    )
    assert breakout["desired_quantity"] == 1500
    assert breakout["position_scale"] == "breakout_follow_half"
