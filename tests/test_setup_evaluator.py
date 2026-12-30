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


def test_ma_pullback_accepts_flat_volume_reclaim_state():
    # 12-14 数据校准：收复 MA5 的平量（volume_ratio 0.5~1.0）是健康回踩形态，
    # reclaim_volume_normal 与 reclaim_volume_ok 同为量价配合；回踩日量比
    # 中位 0.81，原语义将其拒之门外。
    features = _features() | {
        "structure_stage": "trend_extension",
        "volume_price_state": "reclaim_volume_normal",
        "volume_ratio_5": 0.9,
    }
    result = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        features,
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "signal"
    states = {item["name"]: item["state"] for item in result.conditions}
    assert states["volume_price_support"] == "passed"
    assert states["volume_confirms"] == "passed"


def test_ma_pullback_volume_confirms_rejects_dry_and_heavy_outside_healthy_band():
    # 健康回踩带 0.5~1.2 之外：>1.2 放量（1.2~1.5 桶五年回测期望最差 -0.59%）
    # 与 <0.5 枯竭（-0.60%）都不再算"量能确认"。supporting 层语义修正。
    heavy = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        _features() | {"structure_stage": "trend_extension", "volume_ratio_5": 1.4},
        t1_context={"sellable_quantity": 0},
    )
    states_heavy = {item["name"]: item["state"] for item in heavy.conditions}
    assert states_heavy["volume_confirms"] == "failed"
    dry = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        _features() | {"structure_stage": "trend_extension", "volume_ratio_5": 0.4},
        t1_context={"sellable_quantity": 0},
    )
    states_dry = {item["name"]: item["state"] for item in dry.conditions}
    assert states_dry["volume_confirms"] == "failed"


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
            "sector_stage": "right_side_confirmed",
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            # anchored VWAP sits within 3% of MA60 (95.0): reclaiming into a
            # level the longer-horizon money already paid.
            "vwap_20": 96.0,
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
            "sector_stage": "right_side_confirmed",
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


def test_trend_reclaim_requires_ma10_turn_up_and_fails_on_falling_medium_average():
    result = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": -0.3,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 96.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert result.status == "reject"
    assert "condition_failed:ma10_turn_up" in result.reason_codes


def test_trend_reclaim_price_at_ma60_allows_shallow_pullback_only():
    # Within 2% below MA60 the reclaim still reads as "回踩确认".
    shallow = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "right_side_confirmed",
            "close": 93.5,
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 95.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert shallow.status == "signal"
    # A deep fall below MA60 is not a confirmed reclaim.
    deep = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "right_side_confirmed",
            "close": 90.0,
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 95.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert deep.status == "reject"
    assert "condition_failed:price_at_ma60" in deep.reason_codes


def test_trend_reclaim_vwap_must_sit_near_ma60():
    near = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "right_side_confirmed",
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 96.5,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert near.status == "signal"
    # A far-away anchored VWAP means the "reclaim" is chasing extended price.
    far = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "right_side_confirmed",
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 103.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert far.status == "reject"
    assert "condition_failed:vwap_near_anchor" in far.reason_codes
    # Missing anchored VWAP is unknown, not failed: watch, never reject.
    blind = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "right_side_confirmed",
            "market_context_direction": "tailwind",
            "sector_sync": True,
            "ma5_slope_pct_5d": 0.2,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert blind.status == "watch"


def test_reversal_starter_supporting_conditions_cannot_veto_or_rescue():
    # Supporting evidence weak (no divergence, sector not confirming): the
    # required gates still decide.  The supporting block must not flip a
    # signal into anything else.  (The prelaunch confirmation gate at
    # required=True is TODO 185 semantics and deliberately untouched -- the
    # fixture's positive histogram keeps that gate fed while the helpers
    # under test stay weak.)
    weak = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features() | {"sector_sync": False, "bullish_divergence": False},
        t1_context={"sellable_quantity": 500},
    )
    assert weak.status == "signal"
    names = {item["name"] for item in weak.conditions}
    assert "macd_improve_or_divergence" in names
    assert "sector_repair_or_leader" in names
    states = {item["name"]: item["state"] for item in weak.conditions}
    assert states["sector_repair_or_leader"] == "failed"

    # Strong supporting evidence also cannot rescue a failed required gate.
    rescued = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features()
        | {
            "structure_stage": "compression_turn",
            "ma5_slope_pct_5d": -1.0,
            "bullish_divergence": True,
            "sector_sync": True,
        },
        t1_context={"sellable_quantity": 500},
    )
    assert rescued.status == "reject"


def test_reversal_starter_supporting_reads_macd_improvement_and_divergence():
    improving = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features() | {"macd_histogram": -0.1, "macd_histogram_prev": -0.4},
        t1_context={"sellable_quantity": 500},
    )
    by_name = {item["name"]: item["state"] for item in improving.conditions}
    assert by_name["macd_improve_or_divergence"] == "passed"
    diverged = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features() | {"bullish_divergence": True},
        t1_context={"sellable_quantity": 500},
    )
    by_name = {item["name"]: item["state"] for item in diverged.conditions}
    assert by_name["macd_improve_or_divergence"] == "passed"


def test_breakout_follow_supporting_conditions_and_vetoes():
    base = _features() | {
        "structure_stage": "trend_extension",
        "sector_stage": "right_side_confirmed",
        "close": 111.0,
        "prior_high_20": 110.0,
        "volume_ratio_5": 1.4,
        "market_context_direction": "tailwind",
        "sector_sync": True,
        "trigger_price": 110.0,
    }
    clean = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW, base, t1_context={"sellable_quantity": 0}
    )
    assert clean.status == "signal"

    # Helpers: positive relative strength passes, missing stays unknown.
    strong = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        base | {"relative_strength": 1.2},
        t1_context={"sellable_quantity": 0},
    )
    by_name = {item["name"]: item["state"] for item in strong.conditions}
    assert by_name["relative_strength_positive"] == "passed"
    shallow = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        base | {"close": 111.5},
        t1_context={"sellable_quantity": 0},
    )
    by_name = {item["name"]: item["state"] for item in shallow.conditions}
    assert by_name["shallow_pullback_after_breakout"] == "passed"

    # Veto: heavy volume stalling back below the broken level.
    faded = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        base | {"close": 109.0, "volume_ratio_5": 2.2},
        t1_context={"sellable_quantity": 0},
    )
    assert faded.status == "reject"
    assert "veto:failed_breakout" in faded.reason_codes

    # Veto: retreating sector.
    retreat = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        base | {"sector_stage": "retreat"},
        t1_context={"sellable_quantity": 0},
    )
    assert retreat.status == "reject"
    assert "veto:sector_retreat" in retreat.reason_codes

    # Veto: the explicit strong-risk channel.
    risked = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        base | {"risk_veto": True},
        t1_context={"sellable_quantity": 0},
    )
    assert risked.status == "reject"
    assert "veto:risk_veto" in risked.reason_codes


def test_temporary_exit_watch_requires_short_term_weakness_but_not_entry_levels():
    result = evaluate_setup(
        SetupType.TEMPORARY_EXIT_WATCH,
        _features() | {"distance_ma5_pct": 6.0, "last_above_intraday_vwap": False},
    )
    assert result.status == "signal"


def test_acceleration_climax_vetoes_all_buy_setups():
    cases = [
        (SetupType.REVERSAL_STARTER, _features()),
        (
            SetupType.MA_PULLBACK_CONFIRM,
            _features() | {"structure_stage": "trend_extension"},
        ),
        (
            SetupType.MA20_SUPPORT_RECLAIM,
            _features() | {"structure_stage": "base_building", "ma20": 100.0},
        ),
        (
            SetupType.TREND_RECLAIM_VWAP,
            _features()
            | {
                "structure_stage": "trend_reclaim",
                "sector_sync": True,
                "ma10_slope_pct_5d": 0.1,
                "ma20_slope_pct_5d": 0.2,
                "vwap_20": 96.0,
                "intraday_vwap": 100.0,
                "trigger_price": 110.0,
            },
        ),
        (
            SetupType.BREAKOUT_FOLLOW,
            _features()
            | {
                "structure_stage": "trend_extension",
                "close": 111.0,
                "prior_high_20": 110.0,
                "volume_ratio_5": 1.4,
                "sector_sync": True,
                "intraday_vwap": 100.0,
                "trigger_price": 110.0,
            },
        ),
        (
            SetupType.RANGE_PULLBACK,
            _features()
            | {
                "market_regime": "range",
                "close": 100.0,
                "ma5": 99.0,
                "low": 98.5,
                "trigger_price": 100.0,
            },
        ),
    ]
    for setup, features in cases:
        result = evaluate_setup(
            setup,
            features | {"sector_stage": "acceleration_climax"},
            t1_context={"sellable_quantity": 0},
        )
        assert result.status == "reject", (setup, result.reason_codes)
        assert "veto:sector_overheated" in result.reason_codes, setup


def test_repair_watch_allows_pullbacks_but_blocks_breakout_and_reclaim():
    pullback = evaluate_setup(
        SetupType.MA_PULLBACK_CONFIRM,
        _features()
        | {"structure_stage": "trend_extension", "sector_stage": "repair_watch"},
        t1_context={"sellable_quantity": 0},
    )
    assert pullback.status == "signal", pullback.reason_codes

    range_pb = evaluate_setup(
        SetupType.RANGE_PULLBACK,
        _features()
        | {
            "market_regime": "range",
            "sector_stage": "repair_watch",
            "close": 100.0,
            "ma5": 99.0,
            "low": 98.5,
            "trigger_price": 100.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert range_pb.status == "signal", range_pb.reason_codes

    reclaim = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "repair_watch",
            "sector_sync": True,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 96.0,
            "intraday_vwap": 100.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert reclaim.status == "reject"
    assert "condition_failed:sector_strong_for_breakout" in reclaim.reason_codes

    breakout = evaluate_setup(
        SetupType.BREAKOUT_FOLLOW,
        _features()
        | {
            "structure_stage": "trend_extension",
            "sector_stage": "repair_watch",
            "close": 111.0,
            "prior_high_20": 110.0,
            "volume_ratio_5": 1.4,
            "sector_sync": True,
            "intraday_vwap": 100.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert breakout.status == "reject"
    assert "condition_failed:sector_strong_for_breakout" in breakout.reason_codes


def test_trend_reclaim_vetoes_sector_retreat():
    reclaim = evaluate_setup(
        SetupType.TREND_RECLAIM_VWAP,
        _features()
        | {
            "structure_stage": "trend_reclaim",
            "sector_stage": "retreat",
            "sector_sync": True,
            "ma10_slope_pct_5d": 0.1,
            "ma20_slope_pct_5d": 0.2,
            "vwap_20": 96.0,
            "intraday_vwap": 100.0,
            "trigger_price": 110.0,
        },
        t1_context={"sellable_quantity": 0},
    )
    assert reclaim.status == "reject"
    assert "veto:sector_retreat" in reclaim.reason_codes


def test_breakout_and_reclaim_sector_whitelist_fail_closed():
    reclaim_base = _features() | {
        "structure_stage": "trend_reclaim",
        "sector_sync": True,
        "ma10_slope_pct_5d": 0.1,
        "ma20_slope_pct_5d": 0.2,
        "vwap_20": 96.0,
        "intraday_vwap": 100.0,
        "trigger_price": 110.0,
    }
    breakout_base = _features() | {
        "structure_stage": "trend_extension",
        "close": 111.0,
        "prior_high_20": 110.0,
        "volume_ratio_5": 1.4,
        "sector_sync": True,
        "intraday_vwap": 100.0,
        "trigger_price": 110.0,
    }
    for setup, base in (
        (SetupType.TREND_RECLAIM_VWAP, reclaim_base),
        (SetupType.BREAKOUT_FOLLOW, breakout_base),
    ):
        strong = evaluate_setup(
            setup,
            base | {"sector_stage": "right_side_confirmed"},
            t1_context={"sellable_quantity": 0},
        )
        assert strong.status == "signal", (setup, strong.reason_codes)

        pre_launch = evaluate_setup(
            setup,
            base | {"sector_stage": "pre_launch"},
            t1_context={"sellable_quantity": 0},
        )
        assert pre_launch.status == "reject", setup
        assert "condition_failed:sector_strong_for_breakout" in pre_launch.reason_codes

        unavailable = evaluate_setup(
            setup,
            base | {"sector_stage": "unavailable"},
            t1_context={"sellable_quantity": 0},
        )
        assert unavailable.status == "watch", setup
        assert (
            "condition_unknown:sector_strong_for_breakout" in unavailable.reason_codes
        )

        omitted = {k: v for k, v in base.items() if k != "sector_stage"}
        missing = evaluate_setup(setup, omitted, t1_context={"sellable_quantity": 0})
        assert missing.status == "watch", setup
        assert "condition_unknown:sector_strong_for_breakout" in missing.reason_codes


def test_reversal_starter_blocks_repair_watch_and_fails_closed_on_unavailable():
    repair = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features() | {"sector_stage": "repair_watch"},
        t1_context={"sellable_quantity": 0},
    )
    assert repair.status == "reject"
    assert "veto:sector_repair_watch" in repair.reason_codes

    unavailable = evaluate_setup(
        SetupType.REVERSAL_STARTER,
        _features() | {"sector_stage": "unavailable"},
        t1_context={"sellable_quantity": 0},
    )
    assert unavailable.status == "watch"
    assert "condition_unknown:sector_not_retreat" in unavailable.reason_codes

    for stage in ("pre_launch", "right_side_confirmed"):
        allowed = evaluate_setup(
            SetupType.REVERSAL_STARTER,
            _features() | {"sector_stage": stage},
            t1_context={"sellable_quantity": 0},
        )
        assert allowed.status == "signal", (stage, allowed.reason_codes)
