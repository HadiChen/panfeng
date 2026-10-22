"""Acceleration-risk grading is independent, downgrade-only, fail-closed."""

from panfeng.regime.acceleration import assess_acceleration_risk


def test_missing_distance_is_unknown_not_none():
    assert assess_acceleration_risk(distance_ma5_pct=None) == "unknown"
    assert assess_acceleration_risk(distance_ma5_pct="unknown") == "unknown"


def test_distance_bands_grade_suspected_then_confirmed():
    assert assess_acceleration_risk(distance_ma5_pct=5.0) == "none"
    assert assess_acceleration_risk(distance_ma5_pct=8.0) == "suspected"
    assert assess_acceleration_risk(distance_ma5_pct=9.4) == "suspected"
    assert assess_acceleration_risk(distance_ma5_pct=10.0) == "confirmed"


def test_rsi_extreme_alone_is_suspected_and_confirms_extension():
    assert assess_acceleration_risk(distance_ma5_pct=3.0, rsi14=81.0) == "suspected"
    assert assess_acceleration_risk(distance_ma5_pct=8.5, rsi14=81.0) == "confirmed"
    assert (
        assess_acceleration_risk(distance_ma5_pct=8.5, bollinger_percent_b=1.02)
        == "confirmed"
    )
    assert (
        assess_acceleration_risk(distance_ma5_pct=8.5, bollinger_percent_b=0.9)
        == "suspected"
    )


def test_non_finite_and_boolean_inputs_fail_closed_to_unknown():
    assert assess_acceleration_risk(distance_ma5_pct=float("nan")) == "unknown"
    assert assess_acceleration_risk(distance_ma5_pct=True) == "unknown"


# --------------------------------------------------------------------------- #
# TODO 189 序列级证据（2026-10-12）：连续加速与高位分歧
# --------------------------------------------------------------------------- #


def test_consecutive_acceleration_streak_alone_is_suspected():
    """连续 3 日 MA5 距离逐日扩大：独立的过热证据族，单族只到 suspected。"""

    assert (
        assess_acceleration_risk(distance_ma5_pct=5.0, consecutive_expansion_days=3)
        == "suspected"
    )


def test_consecutive_streak_confirms_extension():
    assert (
        assess_acceleration_risk(distance_ma5_pct=8.5, consecutive_expansion_days=3)
        == "confirmed"
    )
    # 不足 3 日不构成连击：回落到距离单族 suspected。
    assert (
        assess_acceleration_risk(distance_ma5_pct=8.5, consecutive_expansion_days=2)
        == "suspected"
    )
    # 计数缺失（无法计数）不参与，不伪造连续性。
    assert (
        assess_acceleration_risk(distance_ma5_pct=8.5, consecutive_expansion_days=None)
        == "suspected"
    )


def test_top_divergence_at_height_confirms_extension():
    assert (
        assess_acceleration_risk(
            distance_ma5_pct=8.5,
            bearish_divergence=True,
        )
        == "confirmed"
    )
    # 分级词表同样构成顶背离证据。
    assert (
        assess_acceleration_risk(
            distance_ma5_pct=8.5,
            divergence_grade="tactical_downgrade",
        )
        == "confirmed"
    )


def test_divergence_below_the_extension_band_is_not_acceleration_evidence():
    """低位顶背离归 overlay 的 momentum 族管，不算追高风险。"""

    assert (
        assess_acceleration_risk(
            distance_ma5_pct=5.0,
            bearish_divergence=True,
        )
        == "none"
    )


def test_bearish_divergence_false_is_checked_not_evidence():
    assert (
        assess_acceleration_risk(
            distance_ma5_pct=8.5,
            bearish_divergence=False,
        )
        == "suspected"
    )


def test_consecutive_streak_counter_from_feature_series():
    import pandas as pd

    from panfeng.automation.signal_input import (
        _consecutive_distance_expansion_days,
    )

    frame = pd.DataFrame({"distance_ma5_pct": [1.0, 2.0, 1.5, 2.5, 3.0, 3.5]})
    # 末段 1.5→2.5→3.0→3.5 连续扩大 3 日（1.5 之前是回落）。
    assert _consecutive_distance_expansion_days(frame) == 3

    flat = pd.DataFrame({"distance_ma5_pct": [2.0, 2.0, 2.0]})
    assert _consecutive_distance_expansion_days(flat) == 0

    short = pd.DataFrame({"distance_ma5_pct": [1.0]})
    assert _consecutive_distance_expansion_days(short) is None

    with_gap = pd.DataFrame({"distance_ma5_pct": [1.0, None, 3.0]})
    # 缺口被剔除后仍有两日可比：3.0 > 1.0 计 1 日（NaN 不伪造连续）。
    assert _consecutive_distance_expansion_days(with_gap) == 1

    assert _consecutive_distance_expansion_days(pd.DataFrame({"close": [1.0]})) is None


# --------------------------------------------------------------------------- #
# TODO 189：尾盘抢筹（probe 30m 窗口量能，双源一致后进入）
# --------------------------------------------------------------------------- #


def test_tail_end_chasing_alone_is_suspected():
    """尾窗放量（≥25%）且现价贴全天高点（≤2%）：单族证据只到 suspected。"""

    assert (
        assess_acceleration_risk(
            distance_ma5_pct=5.0,
            tail_volume_share=0.30,
            last_vs_day_high_pct=-0.5,
        )
        == "suspected"
    )


def test_tail_end_chasing_confirms_extension():
    assert (
        assess_acceleration_risk(
            distance_ma5_pct=8.5,
            tail_volume_share=0.30,
            last_vs_day_high_pct=-0.5,
        )
        == "confirmed"
    )


def test_tail_volume_without_price_at_high_is_not_chasing():
    """放量但远离高点（>2%）：两半证据缺一，不构成尾盘抢筹。"""

    assert (
        assess_acceleration_risk(
            distance_ma5_pct=5.0,
            tail_volume_share=0.30,
            last_vs_day_high_pct=-6.0,
        )
        == "none"
    )
    # 贴近高点但尾窗缩量：同样不构成。
    assert (
        assess_acceleration_risk(
            distance_ma5_pct=5.0,
            tail_volume_share=0.10,
            last_vs_day_high_pct=-0.5,
        )
        == "none"
    )


def test_missing_tail_evidence_keeps_existing_grades():
    assert (
        assess_acceleration_risk(
            distance_ma5_pct=8.5,
            tail_volume_share=None,
            last_vs_day_high_pct=-0.5,
        )
        == "suspected"
    )
