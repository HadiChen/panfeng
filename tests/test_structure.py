from panfeng.contracts import StructureStage
from panfeng.regime.structure import (
    UNKNOWN_NO_RULE_MATCHED,
    adapt_structure_stage_to_legacy_sector_stage,
    classify_structure,
)


def _row(**overrides):
    row = {
        "trade_date": "2026-09-03",
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.30,
        "ma20_slope_pct_5d": 0.02,
        "ma60_slope_pct_5d": -0.25,
        "ma_convergence_score": 2.2,
        "distance_ma5_pct": 1.01,
        "distance_ma20_pct": 2.04,
        "distance_ma60_pct": -4.76,
        "low_20": 94.0,
        "invalidation_price": 96.0,
        "intraday_vwap": 99.8,
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "market_context_direction": "tailwind",
    }
    row.update(overrides)
    return row


def test_structure_classifier_covers_all_canonical_stages():
    assert (
        classify_structure(
            _row(
                close=90.0,
                ma5=92.0,
                ma20=95.0,
                ma60=100.0,
                ma5_slope_pct_5d=-0.40,
                ma20_slope_pct_5d=-0.30,
                ma60_slope_pct_5d=-0.15,
                invalidation_price=85.0,
            )
        ).stage
        is StructureStage.DOWNTREND
    )

    assert (
        classify_structure(
            _row(
                close=95.5,
                ma5=95.0,
                ma20=95.0,
                ma60=101.0,
                ma5_slope_pct_5d=-0.02,
                ma20_slope_pct_5d=0.00,
                ma60_slope_pct_5d=-0.18,
                ma_convergence_score=6.0,
                invalidation_price=94.0,
            )
        ).stage
        is StructureStage.BASE_BUILDING
    )

    assert (
        classify_structure(
            _row(
                close=99.0,
                ma5=99.0,
                ma20=99.2,
                ma60=100.5,
                ma5_slope_pct_5d=0.18,
                ma20_slope_pct_5d=0.01,
                ma60_slope_pct_5d=-0.08,
                ma_convergence_score=1.5,
            )
        ).stage
        is StructureStage.COMPRESSION_TURN
    )

    assert classify_structure(_row()).stage is StructureStage.PRELAUNCH_TURN

    assert (
        classify_structure(
            _row(
                close=106.0,
                ma5=104.0,
                ma20=101.0,
                ma60=105.0,
                ma5_slope_pct_5d=0.45,
                ma20_slope_pct_5d=0.20,
                ma60_slope_pct_5d=-0.05,
                ma_convergence_score=2.8,
            )
        ).stage
        is StructureStage.TREND_RECLAIM
    )

    extension = classify_structure(
        _row(
            close=112.0,
            ma5=108.0,
            ma20=104.0,
            ma60=100.0,
            ma5_slope_pct_5d=0.80,
            ma20_slope_pct_5d=0.45,
            ma60_slope_pct_5d=0.20,
            ma_convergence_score=7.2,
        )
    )
    assert extension.stage is StructureStage.TREND_EXTENSION
    assert extension.winning_rule == "trend_extension"
    assert "prelaunch_turn" in extension.rejected_alternatives

    assert (
        classify_structure(_row(close=95.0, invalidation_price=96.0)).stage
        is StructureStage.BREAKDOWN
    )


def test_structure_classifier_prioritizes_hard_invalidation_and_propagates_unknown():
    breakdown = classify_structure(
        _row(
            close=95.0,
            ma5=108.0,
            ma20=104.0,
            ma60=100.0,
            ma5_slope_pct_5d=0.80,
            ma20_slope_pct_5d=0.45,
            ma60_slope_pct_5d=0.20,
            invalidation_price=96.0,
        )
    )
    assert breakdown.stage is StructureStage.BREAKDOWN
    assert breakdown.winning_rule == "hard_breakdown"

    unknown = classify_structure(_row(ma60_slope_pct_5d="unknown"))
    assert unknown.stage is StructureStage.UNKNOWN
    assert unknown.winning_rule == "missing_required:ma60_slope_pct_5d"


def test_structure_classifier_marks_missing_required_field_as_chain_defect():
    row = _row()
    del row["close"]
    decision = classify_structure(row)
    assert decision.stage is StructureStage.UNKNOWN
    assert decision.transition == "unknown"
    assert decision.winning_rule == "missing_required:close"


def test_structure_classifier_marks_non_numeric_required_field_as_chain_defect():
    decision = classify_structure(_row(ma5=True))
    assert decision.stage is StructureStage.UNKNOWN
    assert decision.transition == "unknown"
    assert decision.winning_rule == "non_numeric:ma5"


def test_structure_classifier_marks_invalid_trade_date_as_chain_defect():
    decision = classify_structure(_row(trade_date="2026/09/03"))
    assert decision.stage is StructureStage.UNKNOWN
    assert decision.transition == "unknown"
    assert decision.winning_rule == "invalid_trade_date"


def test_intraday_path_does_not_rewrite_daily_structure_stage():
    decision = classify_structure(
        _row(last_above_intraday_vwap=False, new_low_15m=True, new_low_30m=True)
    )
    assert decision.stage is StructureStage.PRELAUNCH_TURN


def test_market_context_does_not_rewrite_daily_structure_stage():
    decision = classify_structure(_row(market_context_direction="headwind"))
    assert decision.stage is StructureStage.PRELAUNCH_TURN


def test_structure_classifier_uses_same_day_candidate_boundary_and_no_flapping():
    first = classify_structure(
        _row(),
        previous_stage=StructureStage.DOWNTREND,
        previous_trade_date="2026-09-03",
    )
    assert first.stage is StructureStage.PRELAUNCH_TURN
    assert first.transition == "stage_candidate"

    repeated = classify_structure(
        _row(),
        previous_stage=StructureStage.PRELAUNCH_TURN,
        previous_transition="stage_candidate",
        previous_trade_date="2026-09-03",
    )
    assert repeated.stage is StructureStage.PRELAUNCH_TURN
    assert repeated.transition == "stage_candidate"

    confirmed = classify_structure(
        _row(trade_date="2026-09-04"),
        previous_stage=StructureStage.PRELAUNCH_TURN,
        previous_transition="stage_candidate",
        previous_trade_date="2026-09-03",
    )
    assert confirmed.stage is StructureStage.PRELAUNCH_TURN
    assert confirmed.transition == "stage_confirmed"


def test_structure_classifier_rejects_invalid_trade_date_even_without_previous_state():
    decision = classify_structure(_row(trade_date="2026/09/03"))
    assert decision.stage is StructureStage.UNKNOWN
    assert decision.transition == "unknown"


def test_legacy_sector_stage_adapter_is_explicit_and_compatible():
    assert (
        adapt_structure_stage_to_legacy_sector_stage(StructureStage.UNKNOWN)
        == "unavailable"
    )
    assert (
        adapt_structure_stage_to_legacy_sector_stage(StructureStage.BREAKDOWN)
        == "retreat"
    )
    assert (
        adapt_structure_stage_to_legacy_sector_stage(StructureStage.PRELAUNCH_TURN)
        == "pre_launch"
    )
    assert (
        adapt_structure_stage_to_legacy_sector_stage(StructureStage.TREND_RECLAIM)
        == "right_side_confirmed"
    )
    assert (
        adapt_structure_stage_to_legacy_sector_stage(
            StructureStage.TREND_EXTENSION,
            close=111.0,
            ma20=100.0,
            rsi14=70.0,
        )
        == "acceleration_climax"
    )


def test_downtrend_requires_its_own_explicit_conditions():
    """P0-5: downtrend is a rule, not a catch-all."""

    # All three averages falling, price below MA20/MA60: downtrend.
    explicit = classify_structure(
        _row(
            close=90.0,
            ma5=92.0,
            ma20=95.0,
            ma60=100.0,
            ma5_slope_pct_5d=-0.40,
            ma20_slope_pct_5d=-0.30,
            ma60_slope_pct_5d=-0.15,
            invalidation_price=85.0,
        )
    )
    assert explicit.stage is StructureStage.DOWNTREND
    assert explicit.winning_rule == "downtrend"

    # A rebound too weak to hold MA5 still reads downtrend while the medium
    # and long averages keep falling.
    weak_rebound = classify_structure(
        _row(
            close=90.0,
            ma5=92.0,
            ma20=95.0,
            ma60=100.0,
            ma5_slope_pct_5d=0.0,
            ma20_slope_pct_5d=-0.30,
            ma60_slope_pct_5d=-0.15,
            invalidation_price=85.0,
        )
    )
    assert weak_rebound.stage is StructureStage.DOWNTREND


def test_row_matching_no_stage_classifies_unknown_not_downtrend():
    """Price above MA60 with broken short averages matches nothing.

    The old catch-all would have called this downtrend; fail-closed says
    unknown instead of silently claiming a stage the row does not have.
    """

    decision = classify_structure(
        _row(
            close=110.0,
            ma5=100.0,
            ma20=105.0,
            ma60=108.0,
            ma5_slope_pct_5d=-0.40,
            ma20_slope_pct_5d=-0.30,
            ma60_slope_pct_5d=0.50,
            ma_convergence_score=6.0,
            invalidation_price=85.0,
        )
    )
    assert decision.stage is StructureStage.UNKNOWN
    assert decision.winning_rule == UNKNOWN_NO_RULE_MATCHED


def test_trend_pullback_closes_the_right_side_rule_gap():
    """三条均线斜率全 up 的趋势里回踩到 MA5 下方、仍守住 MA20。

    旧规则互斥：``_is_trend_extension`` 要 ``close > ma5``，
    ``_is_trend_reclaim`` 要 MA60 斜率 ∈ {flat, down}，于是这类教科书级
    回踩两边都不收，静默落 ``unknown`` → 路由到 ``watch_or_reject``。
    2026-11-11 诊断里 56 行 unknown 主要就是这一族。
    """
    decision = classify_structure(
        _row(
            close=103.0,
            ma5=105.0,
            ma20=100.0,
            ma60=95.0,
            ma5_slope_pct_5d=0.80,
            ma20_slope_pct_5d=0.45,
            ma60_slope_pct_5d=0.20,
            invalidation_price=90.0,
        )
    )
    assert decision.stage is StructureStage.TREND_PULLBACK
    assert decision.winning_rule == "trend_pullback"


def test_trend_pullback_does_not_swallow_other_stages():
    # 站在 MA5 之上仍是 trend_extension —— 新规则不得抢它的优先级。
    extension = classify_structure(
        _row(
            close=112.0,
            ma5=108.0,
            ma20=104.0,
            ma60=100.0,
            ma5_slope_pct_5d=0.80,
            ma20_slope_pct_5d=0.45,
            ma60_slope_pct_5d=0.20,
            invalidation_price=90.0,
        )
    )
    assert extension.stage is StructureStage.TREND_EXTENSION
    assert extension.winning_rule == "trend_extension"

    # MA60 走平/下行仍是 trend_reclaim（原有判据不受影响）。
    reclaim = classify_structure(
        _row(
            close=106.0,
            ma5=104.0,
            ma20=101.0,
            ma60=105.0,
            ma5_slope_pct_5d=0.45,
            ma20_slope_pct_5d=0.20,
            ma60_slope_pct_5d=-0.05,
            invalidation_price=90.0,
        )
    )
    assert reclaim.stage is StructureStage.TREND_RECLAIM

    # 跌破失效位仍是 hard_breakdown，哪怕均线还是多头排列。
    breakdown = classify_structure(
        _row(
            close=89.0,
            ma5=105.0,
            ma20=100.0,
            ma60=95.0,
            ma5_slope_pct_5d=0.80,
            ma20_slope_pct_5d=0.45,
            ma60_slope_pct_5d=0.20,
            invalidation_price=90.0,
        )
    )
    assert breakdown.stage is StructureStage.BREAKDOWN

    # 回踩过深、连 MA20 都失守，不归 pullback，仍 fail-closed unknown。
    deep = classify_structure(
        _row(
            close=98.0,
            ma5=105.0,
            ma20=100.0,
            ma60=95.0,
            ma5_slope_pct_5d=0.80,
            ma20_slope_pct_5d=0.45,
            ma60_slope_pct_5d=0.20,
            invalidation_price=90.0,
        )
    )
    assert deep.stage is StructureStage.UNKNOWN
