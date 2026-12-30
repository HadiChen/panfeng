from datetime import datetime, timedelta, timezone
import json
import sys
from typing import Any, cast

import pytest

from panfeng.data.source_status import (
    SourceGateVerdict,
    SourceObservation,
    evaluate,
    observe,
)
from panfeng.risk.levels import compute_risk_levels
from panfeng.strategies.rules import scan_records, scan_symbol
import tools.signal_scan as signal_scan_module
from tools.signal_scan import load_input, main, render_markdown


UTC = timezone.utc


def ready_daily():
    return evaluate(
        [
            observe(
                "hithink",
                ok=True,
                checked_at=datetime(2026, 8, 25, tzinfo=UTC),
                data_date="2026-08-25",
            )
        ]
    )


def ready_akshare_daily():
    return evaluate(
        [
            observe(
                "akshare",
                ok=True,
                checked_at=datetime(2026, 8, 25, tzinfo=UTC),
                requested_adjust="qfq",
                effective_adjust="qfq",
                data_date="2026-08-25",
            )
        ]
    )


def ready_intraday():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    return evaluate(
        [
            observe("tencent", ok=True, checked_at=checked, data_date="2026-08-25"),
            observe("akshare", ok=True, checked_at=checked, data_date="2026-08-25"),
        ],
        require_dual=True,
    )


def base_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "code": "002185.SZ",
        "name": "fixture",
        "trade_date": "2026-08-25",
        "close": 100.0,
        "low": 98.0,
        "ma5": 99.0,
        "ma20": 95.0,
        "ma60": 90.0,
        "rsi6": 58.0,
        "rsi14": 62.0,
        "volume_ratio_5": 1.05,
        "distance_ma5_pct": 1.01,
        "distance_ma20_pct": 5.26,
        "high_20": 110.0,
        "low_20": 88.0,
        "prior_high_20": 105.0,
        "relative_strength": 2.0,
        "market_regime": "range",
        "sector_stage": "right_side_confirmed",
        "technology_holding": False,
    }
    row.update(overrides)
    if "distance_ma5_pct" not in overrides and any(
        key in overrides for key in ("close", "ma5")
    ):
        close, ma5 = row["close"], row["ma5"]
        if not isinstance(close, bool) and not isinstance(ma5, bool) and ma5:
            row["distance_ma5_pct"] = (close / ma5 - 1) * 100
    if "distance_ma20_pct" not in overrides and any(
        key in overrides for key in ("close", "ma20")
    ):
        close, ma20 = row["close"], row["ma20"]
        if not isinstance(close, bool) and not isinstance(ma20, bool) and ma20:
            row["distance_ma20_pct"] = (close / ma20 - 1) * 100
    return row


def test_range_ma5_pullback_is_actionable_only_with_dual_intraday_confirmation():
    result = scan_symbol(
        base_row(), daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert result.classification == "today_actionable"
    assert result.signal_stage == "right_side_confirmed"
    assert result.action_strength == "actionable"
    assert result.no_chase is False
    assert result.entry_band is not None
    assert result.t1_plan is not None
    assert result.entry_band["low"] < result.entry_band["high"]
    assert result.t1_plan["sell_earliest"] == "next_trading_day"


def test_akshare_daily_gate_is_valid_for_explicit_etf_fallback_row():
    result = scan_symbol(
        base_row(source="akshare"),
        daily_gate=ready_akshare_daily(),
        intraday_gate=ready_intraday(),
    )

    assert result.classification == "today_actionable"


def test_akshare_daily_gate_ignores_expected_hithink_unavailable_fallback_observation():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    gate = evaluate(
        [
            observe(
                "hithink", ok=False, checked_at=checked, error_message="FUYAO_3004"
            ),
            observe(
                "akshare",
                ok=True,
                checked_at=checked,
                requested_adjust="qfq",
                effective_adjust="qfq",
                data_date="2026-08-25",
            ),
        ]
    )

    result = scan_symbol(
        base_row(source="akshare"),
        daily_gate=gate,
        intraday_gate=ready_intraday(),
    )

    assert result.classification == "today_actionable"


def test_missing_intraday_confirmation_downgrades_without_emitting_today_actionable():
    result = scan_symbol(base_row(), daily_gate=ready_daily(), intraday_gate=None)
    assert result.classification == "tomorrow_confirm"
    assert result.action_strength == "small_watch"
    assert result.source_status["intraday"]["status"] == "unavailable"
    assert result.entry_band is None
    assert result.t1_plan["buy_day"] == "none"


def test_daily_source_gate_failure_rejects_candidate():
    blocked = evaluate([observe("hithink", ok=False, error_message="fund unavailable")])
    result = scan_symbol(base_row(), daily_gate=blocked, intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert result.action_strength == "delete"
    assert "daily_source_blocked" in result.reason_codes
    assert result.entry_band is None


def test_inconsistent_allowed_flag_cannot_bypass_nonavailable_status():
    inconsistent = SourceGateVerdict("unavailable", True, "bad input", ())
    result = scan_symbol(
        base_row(), daily_gate=inconsistent, intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


def test_available_gate_without_source_observation_fails_closed():
    unverifiable = SourceGateVerdict("available", True, "unverifiable input", ())
    result = scan_symbol(
        base_row(), daily_gate=unverifiable, intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


@pytest.mark.parametrize("allowed", [1, "true"])
def test_programmatic_non_boolean_gate_allowed_fails_closed(allowed):
    valid_observation = ready_daily().observations[0]
    forged = SourceGateVerdict(
        "available", allowed, "manually forged", (valid_observation,)
    )
    result = scan_symbol(base_row(), daily_gate=forged, intraday_gate=ready_intraday())

    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


def test_conflicted_observation_blocks_even_if_gate_claims_available():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    # Construct the inconsistent external object explicitly to bypass evaluate().
    inconsistent = SourceGateVerdict(
        "available",
        True,
        "bad aggregate",
        (
            observe("hithink", ok=True, checked_at=checked),
            observe(
                "akshare",
                ok=True,
                checked_at=checked,
                requested_adjust="qfq",
                effective_adjust="none",
            ),
        ),
    )
    result = scan_symbol(
        base_row(), daily_gate=inconsistent, intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


def test_duplicate_intraday_source_cannot_satisfy_dual_source_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    duplicate = SourceGateVerdict(
        "available",
        True,
        "bad aggregate",
        (
            observe("tencent", ok=True, checked_at=checked),
            observe("Tencent", ok=True, checked_at=checked),
        ),
    )
    result = scan_symbol(base_row(), daily_gate=ready_daily(), intraday_gate=duplicate)
    assert result.classification == "tomorrow_confirm"
    assert result.source_status["intraday"]["allowed"] is False


def test_wrong_source_identity_cannot_open_intraday_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    wrong_sources = SourceGateVerdict(
        "available",
        True,
        "wrong providers",
        (
            observe("hithink", ok=True, checked_at=checked),
            observe("akshare", ok=True, checked_at=checked),
        ),
    )
    result = scan_symbol(
        base_row(), daily_gate=ready_daily(), intraday_gate=wrong_sources
    )
    assert result.classification == "tomorrow_confirm"
    assert result.source_status["intraday"]["allowed"] is False


def test_intraday_data_date_must_match_signal_trade_date():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    wrong_date = SourceGateVerdict(
        "available",
        True,
        "bad aggregate",
        (
            observe("tencent", ok=True, checked_at=checked, data_date="2026-08-24"),
            observe("akshare", ok=True, checked_at=checked, data_date="2026-08-24"),
        ),
    )
    result = scan_symbol(base_row(), daily_gate=ready_daily(), intraday_gate=wrong_date)
    assert result.classification == "tomorrow_confirm"
    assert result.source_status["intraday"]["allowed"] is False


def test_daily_data_date_must_match_signal_trade_date():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    wrong_date = evaluate(
        [observe("hithink", ok=True, checked_at=checked, data_date="2026-08-24")]
    )
    result = scan_symbol(
        base_row(), daily_gate=wrong_date, intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


def test_intraday_data_date_is_preserved_in_machine_output():
    result = scan_symbol(
        base_row(), daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert {
        item["source"]: item["data_date"]
        for item in result.source_status["intraday"]["observations"]
    } == {"tencent": "2026-08-25", "akshare": "2026-08-25"}


def test_missing_signal_trade_date_fails_closed():
    row = base_row()
    del row["trade_date"]
    result = scan_symbol(row, daily_gate=ready_daily(), intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert "invalid_trade_date" in result.reason_codes


def test_malformed_signal_trade_date_fails_closed():
    result = scan_symbol(
        base_row(trade_date="2026-02-30"),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "reject"
    assert "invalid_trade_date" in result.reason_codes


def test_stale_observation_cannot_hide_behind_available_gate():
    checked = datetime(2026, 8, 25, tzinfo=UTC)
    stale = SourceGateVerdict(
        "available",
        True,
        "bad aggregate",
        (
            observe(
                "hithink",
                ok=True,
                checked_at=checked,
                last_success_at=checked - timedelta(days=2),
                max_age=timedelta(days=3),
            ),
        ),
    )
    result = scan_symbol(base_row(), daily_gate=stale, intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


@pytest.mark.parametrize(
    "observation",
    [
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25),
            datetime(2026, 8, 25),
            data_date="2026-08-25",
        ),
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25, tzinfo=UTC),
            datetime(2026, 8, 25, 0, 1, tzinfo=UTC),
            data_date="2026-08-25",
        ),
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25, tzinfo=UTC),
            datetime(2026, 8, 25, tzinfo=UTC),
            error_message="hidden upstream error",
            data_date="2026-08-25",
        ),
        SourceObservation(
            "hithink",
            "available",
            datetime(2026, 8, 25, tzinfo=UTC),
            datetime(2026, 8, 25, tzinfo=UTC),
            requested_adjust="qfq",
            effective_adjust="none",
            data_date="2026-08-25",
        ),
    ],
)
def test_programmatic_observation_cannot_bypass_gate_validation(observation):
    gate = SourceGateVerdict("available", True, "manually forged", (observation,))
    result = scan_symbol(base_row(), daily_gate=gate, intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False


def test_malformed_programmatic_timestamp_fails_closed_without_crashing_report():
    forged = SourceGateVerdict(
        "available",
        True,
        "manually forged",
        (
            SourceObservation(
                "hithink",
                "available",
                cast(Any, "2026-08-25T08:00:00Z"),
                cast(Any, "2026-08-25T08:00:00Z"),
                data_date="2026-08-25",
            ),
        ),
    )

    result = scan_symbol(base_row(), daily_gate=forged, intraday_gate=ready_intraday())

    assert result.classification == "reject"
    assert result.source_status["daily"]["allowed"] is False
    assert result.source_status["daily"]["observations"][0]["checked_at"] is None


def test_trend_breakout_overextension_becomes_chase_probe_watch():
    """2026-11-05 口径：超延展不再是 reject，而是小仓试错候选（watch_only）。"""
    result = scan_symbol(
        base_row(
            market_regime="trend",
            close=120.0,
            ma5=112.0,
            ma20=100.0,
            distance_ma20_pct=20.0,
            rsi14=84.0,
            high_20=120.0,
            prior_high_20=105.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "watch_only"
    assert result.signal_stage == "acceleration_climax"
    assert result.action_strength == "small_watch"
    assert result.no_chase is True
    assert "overextended" in result.reason_codes
    assert "chase_probe_allowed" in result.reason_codes
    assert result.entry_band is None


def test_no_chase_flag_can_never_coexist_with_actionable_classification():
    result = scan_symbol(
        base_row(ma20=100 / 1.09),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.no_chase is True
    # 2026-11-05 口径：超延展从 reject 升为 watch_only，但仍不许是可执行分类。
    assert result.classification == "watch_only"
    assert result.action_strength == "small_watch"
    assert result.entry_band is None


def test_prelaunch_sector_is_tomorrow_confirm_small_candidate():
    """2026-11-05 口径：pre_launch 升为小仓候选（tomorrow_confirm），
    但仍不是 today_actionable —— 小仓候选 ≠ 今日可执行。"""
    result = scan_symbol(
        base_row(
            sector_stage="pre_launch",
            market_regime="range",
            close=99.5,
            ma5=99.0,
            ma20=98.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "tomorrow_confirm"
    assert result.signal_stage == "pre_launch"
    assert result.action_strength == "small_watch"
    assert "prelaunch_probe_candidate" in result.reason_codes


def test_technology_repair_is_observation_only():
    result = scan_symbol(
        base_row(
            code="002156.SZ",
            technology_holding=True,
            sector_stage="retreat",
            market_regime="weak",
            close=96.0,
            low=94.0,
            ma5=95.0,
            ma20=100.0,
            rsi6=52.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "watch_only"
    assert result.signal_stage == "repair_watch"
    assert result.action_strength == "hold_manage"


def test_missing_indicator_fields_fail_closed():
    row = base_row()
    del row["ma5"]
    result = scan_symbol(row, daily_gate=ready_daily(), intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert result.action_strength == "delete"
    assert "missing_indicators" in result.reason_codes


def test_nonpositive_prices_fail_closed():
    result = scan_symbol(
        base_row(close=0.0), daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert "invalid_prices" in result.reason_codes


def test_malformed_low_above_close_fails_closed():
    result = scan_symbol(
        base_row(low=101.0), daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert "invalid_prices" in result.reason_codes


def test_trend_breakout_without_intraday_is_tomorrow_confirm():
    result = scan_symbol(
        base_row(
            market_regime="trend",
            sector_stage="right_side_confirmed",
            close=106.0,
            ma20=100.0,
            prior_high_20=105.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=None,
    )
    assert result.signal_stage == "right_side_confirmed"
    assert result.classification == "tomorrow_confirm"
    assert result.action_strength == "small_watch"


def test_risk_levels_do_not_fabricate_values_when_inputs_are_missing():
    levels = compute_risk_levels(
        {"close": 100.0, "ma20": None, "low_20": None}, setup="range_pullback"
    )
    assert levels["entry_band"] is None
    assert levels["pressure"] is None
    assert levels["invalidation"] is None
    assert levels["no_chase"] is False


def test_breakout_entry_band_anchors_to_prior_high_not_distant_ma20():
    levels = compute_risk_levels(
        base_row(close=106.0, ma20=90.0, prior_high_20=105.0),
        setup="trend_breakout",
    )
    assert levels["entry_band"] == {"low": 104.475, "high": 106.0}


def test_scan_records_caps_candidates_at_five_and_actionable_at_two_deterministically():
    rows = [
        base_row(code=f"00218{index}.SZ", name=f"name-{index}", market_regime="range")
        for index in range(1, 8)
    ]
    report = scan_records(
        rows, daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert report["candidate_count"] == 5
    assert report["actionable_count"] == 2
    assert (
        sum(
            item["classification"] == "today_actionable"
            for item in report["candidates"]
        )
        == 2
    )
    assert report["candidates"][0]["code"] == "002181.SZ"


def test_actionable_cap_downgrade_removes_executable_fields():
    rows = [base_row(code=f"00218{index}.SZ") for index in range(1, 4)]
    report = scan_records(
        rows, daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    downgraded = report["candidates"][2]
    assert downgraded["classification"] == "tomorrow_confirm"
    assert "actionable_cap" in downgraded["reason_codes"]
    assert downgraded["entry_band"] is None
    assert downgraded["t1_plan"]["buy_day"] == "none"
    assert downgraded["t1_plan"]["sell_earliest"] == "not_applicable"


def test_actionable_cap_is_applied_after_global_priority_ranking():
    lower_priority = [
        base_row(code="002181.SZ"),
        base_row(code="002182.SZ"),
    ]
    higher_priority = base_row(
        code="002199.SZ",
        market_regime="trend",
        close=106.0,
        ma20=100.0,
        prior_high_20=105.0,
    )
    report = scan_records(
        [*lower_priority, higher_priority],
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    actionable_codes = {
        item["code"]
        for item in report["candidates"]
        if item["classification"] == "today_actionable"
    }
    assert actionable_codes == {"002181.SZ", "002199.SZ"}


def test_rejects_do_not_crowd_actionable_or_watch_candidates_out_of_top_five():
    # 2026-11-05 口径后超延展行是 watch_only 候选而不是 reject，会让位给
    # 更高优先级候选 —— 本测试用真正的 reject（板块退潮）保住原意。
    rejects = [
        base_row(code=f"00000{index}.SZ", sector_stage="retreat")
        for index in range(1, 6)
    ]
    useful = [
        base_row(code="600001.SH"),
        base_row(code="600002.SH", sector_stage="pre_launch"),
    ]
    report = scan_records(
        [*rejects, *useful], daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    codes = [item["code"] for item in report["candidates"]]
    assert "600001.SH" in codes
    assert "600002.SH" in codes


def test_scan_records_preserves_source_status_in_machine_output():
    report = scan_records([base_row()], daily_gate=ready_daily(), intraday_gate=None)
    candidate = report["candidates"][0]
    assert candidate["source_status"]["daily"]["status"] == "available"
    assert candidate["source_status"]["intraday"]["status"] == "unavailable"
    assert candidate["source_status"]["daily"]["observations"][0]["source"] == "hithink"
    assert candidate["source_status"]["daily"]["observations"][0][
        "checked_at"
    ].startswith("2026-08-25")
    assert report["blocked_count"] == 1


def test_per_symbol_gate_overrides_global_gate():
    blocked = evaluate(
        [observe("hithink", ok=False, error_message="symbol unavailable")]
    )
    row = base_row()
    row["daily_gate"] = blocked
    report = scan_records(
        [row], daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert report["candidates"][0]["classification"] == "reject"
    assert report["candidates"][0]["source_status"]["daily"]["status"] == "unavailable"


def test_unknown_market_or_sector_state_fails_closed():
    market = scan_symbol(
        base_row(market_regime="mystery"),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    sector = scan_symbol(
        base_row(sector_stage="mystery"),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert market.classification == "reject"
    assert sector.classification == "reject"
    assert "invalid_state" in market.reason_codes


@pytest.mark.parametrize("market", ["range", "trend"])
def test_retreat_sector_never_promotes_a_new_entry(market):
    row = base_row(
        market_regime=market,
        sector_stage="retreat",
        close=106.0 if market == "trend" else 100.0,
        low=98.0,
        ma20=100.0 if market == "trend" else 95.0,
        prior_high_20=105.0,
    )
    result = scan_symbol(row, daily_gate=ready_daily(), intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert result.action_strength == "delete"
    assert "retreat" in result.reason_codes


def test_prelaunch_sector_cannot_be_promoted_by_breakout_rule():
    result = scan_symbol(
        base_row(
            market_regime="trend",
            sector_stage="pre_launch",
            close=106.0,
            ma20=100.0,
            prior_high_20=105.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "tomorrow_confirm"
    assert result.signal_stage == "pre_launch"
    assert "prelaunch_probe_candidate" in result.reason_codes


@pytest.mark.parametrize(
    "field", ["close", "ma5", "ma20", "rsi14", "distance_ma20_pct"]
)
def test_boolean_numeric_inputs_fail_closed(field):
    result = scan_symbol(
        base_row(**{field: True}),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "reject"
    assert "missing_indicators" in result.reason_codes


def test_boolean_optional_risk_input_cannot_create_actionable_levels():
    result = scan_symbol(
        base_row(low_20=True),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )

    assert result.classification == "reject"
    assert result.entry_band is None
    assert "invalid_indicator_types" in result.reason_codes


def test_non_boolean_technology_holding_flag_fails_closed():
    result = scan_symbol(
        base_row(technology_holding="false"),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "reject"
    assert "invalid_flags" in result.reason_codes


def test_actionable_signal_requires_complete_risk_levels():
    row = base_row()
    del row["low_20"]
    result = scan_symbol(row, daily_gate=ready_daily(), intraday_gate=ready_intraday())
    assert result.classification == "reject"
    assert result.entry_band is None
    assert result.invalidation is None
    assert "risk_levels_incomplete" in result.reason_codes


def test_actionable_signal_requires_valid_reward_to_risk_structure():
    result = scan_symbol(
        base_row(close=100.0, high_20=100.0),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "reject"
    assert result.entry_band is None
    assert "risk_levels_invalid" in result.reason_codes


def test_conflicting_precomputed_distance_fails_closed():
    result = scan_symbol(
        base_row(close=120.0, ma20=100.0, distance_ma20_pct=1.0, high_20=125.0),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert result.classification == "reject"
    assert "indicator_conflict" in result.reason_codes


@pytest.mark.parametrize(
    "code", ["", "002185", "sz002185", "../../002185.SZ", "885530.TI"]
)
def test_noncanonical_or_missing_symbol_fails_closed(code):
    result = scan_symbol(
        base_row(code=code), daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert result.classification == "reject"
    assert "invalid_symbol" in result.reason_codes


def test_trend_pullback_to_ma20_can_confirm_but_still_requires_intraday_gate():
    row = base_row(
        market_regime="trend",
        sector_stage="right_side_confirmed",
        close=101.0,
        low=99.0,
        ma5=103.0,
        ma20=100.0,
        distance_ma20_pct=1.0,
        prior_high_20=110.0,
    )
    confirmed = scan_symbol(
        row, daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    unconfirmed = scan_symbol(row, daily_gate=ready_daily(), intraday_gate=None)
    assert confirmed.classification == "today_actionable"
    assert "trend_breakout_pullback" in confirmed.reason_codes
    assert unconfirmed.classification == "tomorrow_confirm"


def test_signal_markdown_report_exposes_blocking_source_status():
    report = scan_records([base_row()], daily_gate=ready_daily(), intraday_gate=None)
    markdown = render_markdown(report)
    assert "tomorrow_confirm" in markdown
    assert "intraday" in markdown
    assert "today_actionable" not in markdown


def test_signal_input_loader_defaults_missing_gates_to_fail_closed(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text('{"rows": [{"code": "002185.SZ"}]}', encoding="utf-8")
    rows, daily_gate, intraday_gate = load_input(path)
    assert rows == [{"code": "002185.SZ"}]
    assert daily_gate is None
    assert intraday_gate is None


def test_signal_input_loader_applies_per_row_gate_overrides(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {"daily": {"status": "available", "allowed": True}},
                "rows": [
                    {
                        "code": "159652.SZ",
                        "gates": {"daily": {"status": "unavailable", "allowed": False}},
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rows, daily_gate, _ = load_input(path)
    assert daily_gate is not None and daily_gate.allowed is True
    assert rows[0]["daily_gate"].status == "unavailable"


def test_signal_input_explicit_null_row_gate_blocks_global_gate(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": "2026-08-25T08:00:00+00:00",
                                "data_date": "2026-08-25",
                            }
                        ],
                    }
                },
                "rows": [{**base_row(), "gates": {"daily": None}}],
            }
        ),
        encoding="utf-8",
    )
    rows, daily_gate, intraday_gate = load_input(path)
    report = scan_records(rows, daily_gate=daily_gate, intraday_gate=intraday_gate)
    assert report["candidates"][0]["classification"] == "reject"
    assert report["candidates"][0]["source_status"]["daily"]["allowed"] is False


def test_programmatic_invalid_row_gate_does_not_fall_back_to_global():
    row = base_row(daily_gate={"status": "available", "allowed": True})
    report = scan_records(
        [row], daily_gate=ready_daily(), intraday_gate=ready_intraday()
    )
    assert report["candidates"][0]["classification"] == "reject"
    assert report["candidates"][0]["source_status"]["daily"]["allowed"] is False


def test_signal_input_rejects_string_boolean_gate(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        '{"gates": {"daily": {"status": "available", "allowed": "false"}}, "rows": []}',
        encoding="utf-8",
    )
    try:
        load_input(path)
    except ValueError as exc:
        assert "allowed must be boolean" in str(exc)
    else:
        raise AssertionError("string boolean must not open a source gate")


def test_signal_input_available_gate_requires_explicit_allowed_flag(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                            }
                        ],
                    }
                },
                "rows": [base_row()],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="allowed is required"):
        load_input(path)


@pytest.mark.parametrize("bad_gate", ["available", 1, [], True])
def test_signal_input_rejects_malformed_explicit_gate(tmp_path, bad_gate):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps({"gates": {"daily": bad_gate}, "rows": []}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="source gate must be an object"):
        load_input(path)


@pytest.mark.parametrize("bad_row_gates", [[], "", 0, False])
def test_signal_input_rejects_nonobject_row_gates_even_when_empty(
    tmp_path, bad_row_gates
):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps({"rows": [{"code": "002185.SZ", "gates": bad_row_gates}]}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="row gates must be an object"):
        load_input(path)


def test_signal_input_rejects_observation_timestamp_without_timezone(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00",
                                "last_success_at": "2026-08-25T08:00:00",
                            }
                        ],
                    }
                },
                "rows": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="must include a timezone"):
        load_input(path)


def test_signal_input_preserves_source_observations(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": "2026-08-25T08:00:00+00:00",
                                "provider": "hithink-finance",
                                "data_date": "2026-08-25",
                                "requested_adjust": "forward",
                                "effective_adjust": "forward",
                            }
                        ],
                    }
                },
                "rows": [base_row()],
            }
        ),
        encoding="utf-8",
    )
    rows, daily_gate, intraday_gate = load_input(path)
    report = scan_records(rows, daily_gate=daily_gate, intraday_gate=intraday_gate)
    observation = report["candidates"][0]["source_status"]["daily"]["observations"][0]
    assert observation["provider"] == "hithink-finance"
    assert observation["data_date"] == "2026-08-25"
    assert observation["effective_adjust"] == "forward"


def test_signal_input_rejects_last_success_after_checked_at(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": "2026-08-25T08:01:00+00:00",
                            }
                        ],
                    }
                },
                "rows": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="cannot be after checked_at"):
        load_input(path)


def test_signal_input_rejects_available_observation_older_than_one_day(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": "2026-08-23T08:00:00+00:00",
                            }
                        ],
                    }
                },
                "rows": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="older than one day"):
        load_input(path)


def test_signal_input_rejects_available_observation_without_last_success(tmp_path):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": None,
                            }
                        ],
                    }
                },
                "rows": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="last_success_at is required"):
        load_input(path)


@pytest.mark.parametrize(
    ("observation", "message"),
    [
        ({"error": "upstream timeout"}, "cannot include an error"),
        (
            {"requested_adjust": "qfq", "effective_adjust": "none"},
            "requested and effective adjustments must match",
        ),
        ({"requested_adjust": "qfq"}, "effective_adjust is required"),
    ],
)
def test_signal_input_rejects_self_conflicting_available_observation(
    tmp_path, observation, message
):
    path = tmp_path / "signals.json"
    path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": "2026-08-25T08:00:00+00:00",
                                **observation,
                            }
                        ],
                    }
                },
                "rows": [],
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match=message):
        load_input(path)


def test_scan_records_rejects_duplicate_symbols():
    with pytest.raises(ValueError, match="duplicate signal symbol"):
        scan_records(
            [base_row(), base_row(name="duplicate")],
            daily_gate=ready_daily(),
            intraday_gate=ready_intraday(),
        )


def test_signal_cli_writes_machine_and_markdown_reports(tmp_path, monkeypatch):
    input_path = tmp_path / "input.json"
    output_json = tmp_path / "signals.json"
    output_md = tmp_path / "signals.md"
    input_path.write_text(
        json.dumps(
            {
                "gates": {
                    "daily": {
                        "status": "available",
                        "allowed": True,
                        "observations": [
                            {
                                "source": "hithink",
                                "status": "available",
                                "checked_at": "2026-08-25T08:00:00+00:00",
                                "last_success_at": "2026-08-25T08:00:00+00:00",
                                "data_date": "2026-08-25",
                            }
                        ],
                    }
                },
                "rows": [base_row()],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "signal_scan.py",
            "--input",
            str(input_path),
            "--output-json",
            str(output_json),
            "--output-markdown",
            str(output_md),
        ],
    )
    assert main() == 0
    report = json.loads(output_json.read_text(encoding="utf-8"))
    assert report["schema_version"] == 1
    assert report["artifact_type"] == "signal_scan"
    assert report["trade_date"] == "2026-08-25"
    assert report["candidate_count"] == 1
    assert "tomorrow_confirm" in output_md.read_text(encoding="utf-8")


def test_signal_markdown_escapes_table_delimiters_and_line_breaks():
    report = scan_records(
        [base_row(name="alpha | beta\nnext")],
        daily_gate=ready_daily(),
        intraday_gate=None,
    )
    markdown = render_markdown(report)
    assert "alpha \\| beta<br>next" in markdown
    assert "alpha | beta\nnext" not in markdown


def test_signal_markdown_escapes_raw_html_and_backticks():
    report = scan_records(
        [base_row(name="<img src=x> `fake`")],
        daily_gate=ready_daily(),
        intraday_gate=None,
    )
    markdown = render_markdown(report)
    assert "<img" not in markdown
    assert "&lt;img src=x&gt; \\`fake\\`" in markdown


def test_build_signal_artifact_adds_v1_metadata_without_changing_phase4_payload():
    report = scan_records([base_row()], daily_gate=ready_daily(), intraday_gate=None)

    artifact = signal_scan_module.build_signal_artifact(report, trade_date="2026-08-25")

    assert artifact["schema_version"] == 1
    assert artifact["artifact_type"] == "signal_scan"
    assert artifact["trade_date"] == "2026-08-25"
    assert artifact["candidate_count"] == report["candidate_count"]
    assert artifact["actionable_count"] == report["actionable_count"]
    assert artifact["blocked_count"] == report["blocked_count"]
    assert artifact["candidates"] == report["candidates"]


@pytest.mark.parametrize("trade_date", [None, "", "20260825", "2026-02-30", True])
def test_build_signal_artifact_rejects_missing_or_non_iso_trade_date_even_for_empty_scan(
    trade_date,
):
    report = scan_records([], daily_gate=None, intraday_gate=None)

    with pytest.raises(ValueError, match="trade_date"):
        signal_scan_module.build_signal_artifact(report, trade_date=trade_date)


def test_signal_cli_rejects_multiple_trade_dates_in_one_artifact(tmp_path, monkeypatch):
    input_path = tmp_path / "input.json"
    input_path.write_text(
        json.dumps(
            {"rows": [base_row(), base_row(code="002186.SZ", trade_date="2026-08-24")]}
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(sys, "argv", ["signal_scan.py", "--input", str(input_path)])

    with pytest.raises(ValueError, match="single ISO trade_date"):
        main()


def test_signal_cli_rejects_empty_input_without_verifiable_trade_date(
    tmp_path, monkeypatch
):
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps({"rows": []}), encoding="utf-8")
    monkeypatch.setattr(sys, "argv", ["signal_scan.py", "--input", str(input_path)])

    with pytest.raises(ValueError, match="trade_date"):
        main()


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"max_candidates": -1}, "max_candidates"),
        ({"max_candidates": True}, "max_candidates"),
        ({"max_actionable": -1}, "max_actionable"),
        ({"max_actionable": "2"}, "max_actionable"),
    ],
)
def test_scan_records_rejects_invalid_limits(kwargs, message):
    with pytest.raises(ValueError, match=message):
        scan_records(
            [base_row()],
            daily_gate=ready_daily(),
            intraday_gate=ready_intraday(),
            **kwargs,
        )


def test_repair_watch_sector_allows_range_pullback_but_blocks_trend_breakout():
    range_res = scan_symbol(
        base_row(
            sector_stage="repair_watch",
            market_regime="range",
            close=100.5,
            ma5=100.0,
            low=99.5,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert "invalid_state" not in range_res.reason_codes
    assert range_res.signal_stage == "repair_watch"
    assert range_res.classification == "tomorrow_confirm"
    assert range_res.action_strength == "small_watch"
    assert "sector_repair_watch_starter" in range_res.reason_codes

    breakout_res = scan_symbol(
        base_row(
            sector_stage="repair_watch",
            market_regime="trend",
            close=106.0,
            ma20=100.0,
            prior_high_20=105.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert "trend_breakout" not in breakout_res.reason_codes
    assert breakout_res.classification == "reject"
    assert "no_rule_match" in breakout_res.reason_codes


def test_sector_overheated_rejects_while_stock_overextension_keeps_chase_probe():
    sector_hot = scan_symbol(
        base_row(
            sector_stage="acceleration_climax",
            market_regime="range",
            close=100.5,
            ma5=100.0,
            low=99.5,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert sector_hot.classification == "reject"
    assert sector_hot.action_strength == "delete"
    assert "sector_overheated" in sector_hot.reason_codes

    stock_hot = scan_symbol(
        base_row(
            sector_stage="right_side_confirmed",
            market_regime="trend",
            close=120.0,
            ma5=115.0,
            ma20=100.0,
            distance_ma20_pct=20.0,
            rsi14=84.0,
            high_20=120.0,
            prior_high_20=105.0,
        ),
        daily_gate=ready_daily(),
        intraday_gate=ready_intraday(),
    )
    assert stock_hot.classification == "watch_only"
    assert stock_hot.action_strength == "small_watch"
    assert "chase_probe_allowed" in stock_hot.reason_codes
