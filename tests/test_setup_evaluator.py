from panfeng.contracts import SetupType
from panfeng.strategies.setup_evaluator import SETUP_SPECS, evaluate_setup


def _features():
    return {
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 95.0,
        "structure_stage": "prelaunch_turn",
        "intraday_vwap": 99.0,
        "market_context_direction": "tailwind",
        "trigger_price": 100.0,
        "invalidation_price": 95.0,
        "ma5_slope_pct_5d": 0.2,
        "ma20_slope_pct_5d": 0.0,
        "ma60_slope_pct_5d": -0.1,
        "sector_stage": "pre_launch",
        "new_low_15m": False,
        "new_low_30m": False,
        "last_above_intraday_vwap": True,
        "volume_price_state": "pullback_volume_ok",
        "pressure": 110.0,
        # TODO 185：prelaunch 确认证据。fixture 代表"已确认可试错"的 prelaunch 行，
        # 不带改善证据的行按新口径应停在 watch（见 test_p0_5_prelaunch_confirmation）。
        "macd_histogram": 0.5,
    }


def test_all_required_setups_declare_required_supporting_and_veto_fields():
    assert set(SETUP_SPECS) == set(SetupType) - {SetupType.UNKNOWN}
    assert all(
        spec.required or spec.setup is SetupType.WATCH_OR_REJECT
        for spec in SETUP_SPECS.values()
    )
    assert all(
        spec.required + spec.supporting + spec.veto for spec in SETUP_SPECS.values()
    )


def test_setup_evaluator_returns_signal_with_levels_and_t1_context():
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER, _features(), t1_context={"sellable_quantity": 500}
    )
    assert result.has_signal
    assert result.trigger_price == 100.0
    assert result.invalidation_price == 95.0
    assert result.no_chase is False


def test_missing_core_or_t1_and_chase_fail_closed():
    result = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        {"close": 110.0, "ma5": 99.0, "ma20": 98.0, "trigger_price": 100.0},
        t1_context=None,
    )
    assert result.status == "reject"
    assert "t1_context_missing" in result.reason_codes
    assert result.no_chase is True


def test_veto_field_downgrades_setup():
    features = _features() | {"risk_veto": True}
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER, features, t1_context={"sellable_quantity": 0}
    )
    assert result.status == "reject"
    assert "veto:risk_veto" in result.reason_codes


def test_reversal_starter_rejects_downward_ma_intraday_new_low_and_sector_retreat():
    features = _features() | {
        "ma5_slope_pct_5d": -0.30,
        "ma20_slope_pct_5d": -0.15,
        "ma60_slope_pct_5d": -0.40,
        "new_low_15m": True,
        "new_low_30m": True,
        "sector_stage": "retreat",
    }
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        features,
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "reject"
    assert any(item.startswith("condition_failed:") for item in result.reason_codes)
    states = {item["name"]: item["state"] for item in result.conditions}
    assert states["ma5_turning_up"] == "failed"
    assert states["sector_not_retreat"] == "failed"


def test_reversal_starter_keeps_optional_intraday_unknown_as_signal():
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features()
        | {
            "ma5_slope_pct_5d": 0.2,
            "ma20_slope_pct_5d": 0.0,
            "ma60_slope_pct_5d": -0.1,
            "sector_stage": "pre_launch",
            "new_low_15m": "unknown",
            "new_low_30m": "unknown",
        },
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "signal"
    assert any(item["state"] == "unknown" for item in result.conditions)


def test_reversal_starter_rejects_price_below_invalidation():
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features()
        | {
            "ma5_slope_pct_5d": 0.2,
            "ma20_slope_pct_5d": 0.0,
            "ma60_slope_pct_5d": -0.1,
            "sector_stage": "pre_launch",
            "invalidation_price": 101.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "reject"
    assert "veto:price_below_invalidation" in result.reason_codes


def test_required_unknown_is_watch_but_optional_intraday_unknown_does_not_block_reversal():
    result = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features()
        | {
            "ma5_slope_pct_5d": "unknown",
            "new_low_15m": "unknown",
            "new_low_30m": "unknown",
        },
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "watch"
    assert "condition_unknown:ma5_turning_up" in result.reason_codes


def test_ma_pullback_requires_vwap_path_volume_and_pressure_space():
    features = _features() | {
        "structure_stage": "trend_extension",
        "pressure": 110.0,
        "volume_price_state": "pullback_volume_ok",
    }
    result = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        features,
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "signal"
    rejected = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        features
        | {"last_above_intraday_vwap": False, "volume_price_state": "distribution"},
        t1_context={"sellable_quantity": 0},
    )
    assert rejected.status == "reject"
    assert "condition_failed:reclaimed_vwap" in rejected.reason_codes


def test_ma20_support_reclaim_rejects_break_and_sector_retreat():
    result = evaluate_setup(
        SetupType.MA20_SUPPORT_RECLAIM,
        _features()
        | {
            "ma20_break": True,
            "sector_stage": "retreat",
            "volume_price_state": "distribution",
        },
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "reject"
    assert "veto:ma20_break" in result.reason_codes


def test_trend_reclaim_and_breakout_need_market_sector_and_intraday_confirmation():
    trend = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma20_slope_pct_5d": 0.2,
            "intraday_vwap": 100.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert trend.status == "signal"
    breakout = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        _features()
        | {
            "structure_stage": "trend_extension",
            "close": 111.0,
            "prior_high_20": 110.0,
            "volume_ratio_5": 1.4,
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "intraday_vwap": 100.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert breakout.status == "signal"


def test_temporary_exit_watch_requires_short_term_weakness_but_not_entry_levels():
    result = evaluate_setup(
        SetupType.TEMPORARY_EXIT_WATCH,
        _features() | {"distance_ma5_pct": 6.0, "last_above_intraday_vwap": False},
    )
    assert result.status == "signal"
