import math

import pandas as pd

from panfeng.indicators.structure_features import (
    UNKNOWN,
    build_structure_feature_snapshot,
    classify_slope_state,
    convergence_score_fact,
    distance_pct_fact,
    slope_pct_5d_fact,
)


def _float_value(value: float | bool | str) -> float:
    assert isinstance(value, float)
    return value


def test_structure_snapshot_marks_missing_ma_warmup_as_unknown():
    short = pd.DataFrame({"close": list(range(1, 60)), "volume": [100] * 59})
    short_snapshot = build_structure_feature_snapshot(
        short,
        daily_provenance=("daily:2026-09-02",),
    )

    assert short_snapshot["ma5"].value == 57.0
    assert short_snapshot["ma20"].value == 49.5
    assert short_snapshot["ma60"].value == UNKNOWN
    assert short_snapshot["ma_convergence_score"].value == UNKNOWN
    assert short_snapshot["ma60"].provenance == ("daily:2026-09-02",)

    full = pd.DataFrame({"close": list(range(1, 61)), "volume": [100] * 60})
    full_snapshot = build_structure_feature_snapshot(
        full,
        daily_provenance=("daily:2026-09-03",),
    )

    assert full_snapshot["ma5"].value == 58.0
    assert full_snapshot["ma20"].value == 50.5
    assert full_snapshot["ma60"].value == 30.5


def test_slope_fact_uses_five_day_linear_regression_and_threshold_edges():
    upward = slope_pct_5d_fact(
        pd.Series([100.0, 101.0, 102.0, 103.0, 104.0]),
        provenance=("daily:ma5",),
    )
    downward = slope_pct_5d_fact(
        pd.Series([104.0, 103.0, 102.0, 101.0, 100.0]),
        provenance=("daily:ma5",),
    )
    missing = slope_pct_5d_fact(
        pd.Series([1.0, 2.0, 3.0, 4.0]), provenance=("daily:ma5",)
    )

    assert math.isclose(_float_value(upward.value), (1.0 / 104.0) * 100.0, rel_tol=1e-9)
    assert math.isclose(
        _float_value(downward.value), (-1.0 / 100.0) * 100.0, rel_tol=1e-9
    )
    assert upward.provenance == ("daily:ma5",)
    assert missing.value == UNKNOWN

    assert classify_slope_state(0.10) == "up"
    assert classify_slope_state(0.0999) == "flat"
    assert classify_slope_state(-0.0999) == "flat"
    assert classify_slope_state(-0.10) == "down"
    assert classify_slope_state(UNKNOWN) == UNKNOWN


def test_convergence_and_distance_facts_remain_numeric_until_inputs_are_missing():
    convergence = convergence_score_fact(
        close=100.0,
        ma_values={"ma5": 101.0, "ma20": 100.4, "ma60": 99.6},
        provenance=("daily:2026-09-03",),
    )
    distance = distance_pct_fact(
        close=103.0,
        average=100.0,
        provenance=("daily:2026-09-03",),
    )
    missing = distance_pct_fact(
        close=103.0, average=UNKNOWN, provenance=("daily:2026-09-03",)
    )

    assert math.isclose(_float_value(convergence.value), 1.4, rel_tol=1e-9)
    assert math.isclose(_float_value(distance.value), 3.0, rel_tol=1e-9)
    assert missing.value == UNKNOWN


def test_intraday_vwap_and_path_facts_use_latest_window_without_guessing():
    intraday = pd.DataFrame(
        {
            "close": [10.00, 10.10, 10.20, 10.30, 10.35, 10.40],
            "low": [9.98, 10.05, 10.10, 10.20, 10.28, 10.32],
            "volume": [100, 100, 100, 100, 100, 200],
        }
    )

    snapshot = build_structure_feature_snapshot(
        pd.DataFrame({"close": list(range(1, 61)), "volume": [100] * 60}),
        intraday=intraday,
        daily_provenance=("daily:2026-09-03",),
        intraday_provenance=("intraday:2026-09-03T10:00:00+08:00",),
    )

    expected_vwap = (
        (10.00 * 100)
        + (10.10 * 100)
        + (10.20 * 100)
        + (10.30 * 100)
        + (10.35 * 100)
        + (10.40 * 200)
    ) / 700
    assert math.isclose(
        _float_value(snapshot["intraday_vwap"].value), expected_vwap, rel_tol=1e-9
    )
    assert snapshot["last_above_intraday_vwap"].value is True
    assert snapshot["new_low_15m"].value is False
    assert snapshot["new_low_30m"].value is False
    assert snapshot["intraday_vwap"].provenance == (
        "intraday:2026-09-03T10:00:00+08:00",
    )

    short_intraday = build_structure_feature_snapshot(
        pd.DataFrame({"close": list(range(1, 61)), "volume": [100] * 60}),
        intraday=intraday.iloc[:2],
        daily_provenance=("daily:2026-09-03",),
        intraday_provenance=("intraday:2026-09-03T09:35:00+08:00",),
    )
    assert short_intraday["new_low_15m"].value == UNKNOWN
    assert short_intraday["new_low_30m"].value == UNKNOWN


def test_empty_daily_frame_and_bad_intraday_inputs_fail_closed_as_unknown():
    empty_snapshot = build_structure_feature_snapshot(
        pd.DataFrame(
            {"close": pd.Series(dtype=float), "volume": pd.Series(dtype=float)}
        ),
        daily_provenance=("daily:2026-09-03",),
    )
    for key in (
        "ma5",
        "ma20",
        "ma60",
        "ma5_slope_pct_5d",
        "ma20_slope_pct_5d",
        "ma60_slope_pct_5d",
        "ma_convergence_score",
        "distance_ma5_pct",
        "distance_ma20_pct",
        "distance_ma60_pct",
    ):
        assert empty_snapshot[key].value == UNKNOWN

    invalid_intraday = build_structure_feature_snapshot(
        pd.DataFrame({"close": list(range(1, 61)), "volume": [100] * 60}),
        intraday=pd.DataFrame(
            {
                "close": [10.0, math.inf, 10.2],
                "low": [9.9, 9.8, math.nan],
                "volume": [100, -50, 100],
            }
        ),
        intraday_provenance=("intraday:bad",),
    )
    assert invalid_intraday["intraday_vwap"].value == UNKNOWN
    assert invalid_intraday["last_above_intraday_vwap"].value == UNKNOWN
    assert invalid_intraday["new_low_15m"].value == UNKNOWN
