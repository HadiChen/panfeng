import math

import pandas as pd
import pytest

from panfeng.indicators import (
    build_features,
    moving_averages,
    relative_strength,
    rsi,
    volume_features,
)
from panfeng.regime import (
    classify_market_regime,
    classify_sector_stage,
    market_regime,
    sector_stage,
)


def test_moving_average_and_distance_are_right_aligned():
    close = pd.Series([1, 2, 3, 4, 5], dtype=float)
    averages = moving_averages(close, windows=(5,))
    assert math.isclose(averages.iloc[-1, 0], 3.0)
    assert pd.isna(averages.iloc[3, 0])
    features = build_features(
        pd.DataFrame({"close": close, "volume": [10, 10, 10, 10, 10]})
    )
    assert pd.isna(features.iloc[3]["distance_ma5_pct"])
    assert math.isclose(features.iloc[-1]["distance_ma5_pct"], (5 / 3 - 1) * 100)


def test_rsi_handles_monotonic_and_flat_fixtures():
    rising = rsi(pd.Series(range(1, 22), dtype=float), period=6)
    flat = rsi(pd.Series([10.0] * 10), period=6)
    assert rising.iloc[-1] == 100.0
    assert flat.iloc[-1] == 50.0
    assert pd.isna(rising.iloc[4])


def test_rsi_matches_wilder_reference_value():
    close = pd.Series(
        [
            44.34,
            44.09,
            44.15,
            43.61,
            44.33,
            44.83,
            45.10,
            45.42,
            45.84,
            46.08,
            45.89,
            46.03,
            45.61,
            46.28,
            46.28,
            46.00,
            46.03,
            46.41,
            46.22,
            45.64,
            46.21,
        ]
    )
    assert math.isclose(rsi(close, period=14).iloc[14], 70.464135, rel_tol=1e-6)


def test_rsi_resets_warmup_after_a_missing_price():
    close = pd.Series(
        [1, 2, 3, 4, 5, 6, 7, None, 9, 10, 11, 12, 13, 14, 15, 16], dtype=float
    )
    result = rsi(close, period=6)
    assert result.iloc[6] == 100.0
    assert result.iloc[7:14].isna().all()
    assert result.iloc[14] == 100.0


def test_indicator_parameters_reject_ambiguous_windows():
    with pytest.raises(ValueError, match="positive integers"):
        moving_averages(pd.Series([1.0]), windows=(0,))
    with pytest.raises(ValueError, match="unique"):
        moving_averages(pd.Series([1.0]), windows=(5, 5))
    with pytest.raises(ValueError, match="positive"):
        rsi(pd.Series([1.0]), period=0)


def test_distance_from_zero_price_baseline_stays_numeric_and_unavailable():
    result = build_features(pd.DataFrame({"close": [0.0] * 20, "volume": [100] * 20}))
    assert pd.api.types.is_float_dtype(result["distance_ma5_pct"])
    assert pd.isna(result.iloc[-1]["distance_ma5_pct"])


def test_volume_ratios_compare_current_and_previous_five_day_windows():
    result = volume_features(pd.Series(range(1, 11), dtype=float))
    assert math.isclose(result.iloc[4]["volume_ratio_5"], 5 / 3)
    assert math.isclose(result.iloc[9]["volume_5_vs_prev5_ratio"], 8 / 3)
    assert pd.isna(result.iloc[8]["volume_5_vs_prev5_ratio"])


def test_feature_frame_contains_20_day_position_and_no_warmup_fabrication():
    frame = pd.DataFrame({"close": range(1, 22), "volume": [100] * 21})
    result = build_features(frame)
    assert result.iloc[-1]["high_20"] == 21
    assert result.iloc[-1]["low_20"] == 2
    assert result.iloc[-1]["high_low_20_position"] == 1.0
    assert pd.isna(result.iloc[18]["high_20"])


def test_feature_history_is_not_changed_by_appending_future_rows():
    base = pd.DataFrame({"close": range(1, 25), "volume": [100] * 24})
    extended = pd.concat(
        [base, pd.DataFrame({"close": [1000], "volume": [9999]})], ignore_index=True
    )
    base_features = build_features(base)
    extended_features = build_features(extended).iloc[: len(base)]
    pd.testing.assert_frame_equal(base_features, extended_features)


def test_missing_latest_close_keeps_price_features_unavailable():
    frame = pd.DataFrame(
        {
            "close": [float(index) for index in range(1, 21)] + [None],
            "volume": [100] * 21,
        }
    )
    result = build_features(frame)
    latest = result.iloc[-1]
    for column in [
        "ma5",
        "ma20",
        "ma60",
        "rsi6",
        "rsi14",
        "distance_ma5_pct",
        "high_low_20_position",
    ]:
        assert pd.isna(latest[column]), column


def test_feature_builder_rejects_unsorted_trade_dates_instead_of_reordering_silently():
    frame = pd.DataFrame(
        {
            "trade_date": ["2026-08-25", "2026-08-24"],
            "close": [2.0, 1.0],
            "volume": [100, 100],
        }
    )
    with pytest.raises(ValueError, match="sorted ascending"):
        build_features(frame)


def test_relative_strength_is_excess_return_and_missing_safe():
    sector = pd.Series([100, 101, 102, 110, 120], dtype=float)
    benchmark = pd.Series([100, 100, 101, 105, 110], dtype=float)
    result = relative_strength(sector, benchmark, window=2)
    assert pd.isna(result.iloc[1])
    assert math.isclose(result.iloc[4], ((120 / 102) - (110 / 101)) * 100)
    frame = build_features(
        pd.DataFrame(
            {"close": sector, "volume": [100] * 5, "benchmark_close": benchmark}
        )
    )
    assert "relative_strength" in frame
    assert pd.isna(frame.iloc[1]["relative_strength"])
    assert pd.isna(
        relative_strength(pd.Series([0.0, 1.0]), pd.Series([1.0, 1.0]), window=1).iloc[
            -1
        ]
    )


def test_market_regime_rules_are_deterministic_and_fail_closed():
    assert (
        classify_market_regime(pd.Series({"close": 110, "ma20": 105, "ma60": 100}))
        == "trend"
    )
    assert (
        classify_market_regime(pd.Series({"close": 90, "ma20": 95, "ma60": 100}))
        == "weak"
    )
    assert (
        classify_market_regime(pd.Series({"close": 100, "ma20": 105, "ma60": 100}))
        == "range"
    )
    assert (
        classify_market_regime(pd.Series({"close": 100, "ma20": None, "ma60": 100}))
        == "unavailable"
    )
    assert (
        classify_market_regime(pd.Series({"close": 100, "ma20": 100, "ma60": 100}))
        == "range"
    )
    assert (
        classify_market_regime(pd.Series({"close": "bad", "ma20": 100, "ma60": 100}))
        == "unavailable"
    )


def test_state_vectorizers_preserve_index_and_return_unavailable_rows():
    frame = pd.DataFrame(
        [
            {"close": 110, "ma20": 105, "ma60": 100},
            {"close": 100, "ma20": None, "ma60": 100},
            {"close": 90, "ma20": 95, "ma60": 100},
        ],
        index=["a", "b", "c"],
    )
    assert market_regime(frame).to_dict() == {
        "a": "trend",
        "b": "unavailable",
        "c": "weak",
    }
    sector_frame = pd.DataFrame(
        [
            {"close": 99, "ma5": 101, "ma20": 100, "relative_strength": 1},
            {"close": 100, "ma5": 100, "ma20": None, "relative_strength": 1},
        ],
        index=["x", "y"],
    )
    assert sector_stage(sector_frame).to_dict() == {
        "x": "pre_launch",
        "y": "unavailable",
    }


def test_sector_stage_prioritizes_climax_then_confirmation_and_retreat():
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 111,
                    "ma5": 108,
                    "ma20": 100,
                    "relative_strength": 5,
                    "rsi14": 70,
                }
            )
        )
        == "acceleration_climax"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 105,
                    "ma5": 103,
                    "ma20": 100,
                    "relative_strength": 2,
                    "rsi14": 60,
                }
            )
        )
        == "right_side_confirmed"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 99,
                    "ma5": 101,
                    "ma20": 100,
                    "relative_strength": 1,
                    "rsi14": 55,
                }
            )
        )
        == "pre_launch"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 95,
                    "ma5": 96,
                    "ma20": 100,
                    "relative_strength": -2,
                    "rsi14": 40,
                }
            )
        )
        == "retreat"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 102,
                    "ma5": 101,
                    "ma20": 100,
                    "relative_strength": 0.0,
                    "rsi14": 55,
                }
            )
        )
        == "pre_launch"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 102,
                    "ma5": 101,
                    "ma20": 100,
                    "relative_strength": -0.5,
                    "rsi14": 55,
                }
            )
        )
        == "repair_watch"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 102,
                    "ma5": 99,
                    "ma20": 100,
                    "relative_strength": -1.5,
                    "rsi14": 52,
                }
            )
        )
        == "repair_watch"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 100,
                    "ma5": 99,
                    "ma20": 100,
                    "relative_strength": -0.5,
                    "rsi14": 50,
                }
            )
        )
        == "repair_watch"
    )
    assert (
        classify_sector_stage(
            pd.Series(
                {
                    "close": 99,
                    "ma5": 101,
                    "ma20": 100,
                    "relative_strength": -1.0,
                    "rsi14": 48,
                }
            )
        )
        == "retreat"
    )
    assert (
        classify_sector_stage(
            pd.Series({"close": 100, "ma5": 100, "ma20": None, "relative_strength": 1})
        )
        == "unavailable"
    )
    assert (
        classify_sector_stage(
            pd.Series({"close": 0, "ma5": 1, "ma20": 0, "relative_strength": 1})
        )
        == "unavailable"
    )
    assert (
        classify_sector_stage(
            pd.Series({"close": 100, "ma5": "bad", "ma20": 100, "relative_strength": 1})
        )
        == "unavailable"
    )
