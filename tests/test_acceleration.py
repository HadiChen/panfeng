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
