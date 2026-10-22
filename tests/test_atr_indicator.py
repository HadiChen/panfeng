"""P2-4: ATR and R multiples, reported through the P2-1 indicator protocol.

ATR is easy to get subtly wrong in ways that still look plausible, so the
numbers here are checked against a hand-computed reference rather than against
the implementation's own output.  The three specific traps this file pins:

1. **Wilder's smoothing, not a simple average.**  ``atr_t = (atr_{t-1} * (n-1)
   + tr_t) / n``.  Replacing it with a plain mean of true range gives a
   different number, and the difference grows with the window.
2. **True range needs yesterday's close**, so an n-day ATR needs n + 1 bars.
   Accepting n bars would mean shipping a short seed as if it were complete.
3. **A stop inside one ATR is inside noise.**  That is the whole point of
   sizing by volatility, so it is reported rather than left to be inferred.
"""

from __future__ import annotations

from decimal import Decimal

import pandas as pd
import pytest

from panfeng.indicators.protocol import IndicatorStatus
from panfeng.indicators.volatility import (
    ATR_ALGORITHM,
    NOISE_FLOOR_ATR,
    atr,
    risk_units,
)


DATA_DATE = "2026-09-23"
ADJUSTMENT = "forward"


def series(values: list[float]) -> pd.Series:
    return pd.Series(values, dtype="float64")


def compute(
    high: list[float],
    low: list[float],
    close: list[float],
    *,
    window: int = 14,
):
    return atr(
        series(high),
        series(low),
        series(close),
        window=window,
        data_date=DATA_DATE,
        adjustment_mode=ADJUSTMENT,
    )


def wilder_reference(
    high: list[float], low: list[float], close: list[float], window: int
) -> float:
    """Independent hand-rolled Wilder ATR, written from the definition."""
    true_ranges = [
        max(
            high[i] - low[i],
            abs(high[i] - close[i - 1]),
            abs(low[i] - close[i - 1]),
        )
        for i in range(1, len(close))
    ]
    value = sum(true_ranges[:window]) / window
    for tr in true_ranges[window:]:
        value = (value * (window - 1) + tr) / window
    return value


def bars(count: int) -> tuple[list[float], list[float], list[float]]:
    """A deterministic price path with **varying** true range.

    The range has to vary.  With a constant high-low spread the true range is
    constant too, and Wilder's recursion then equals a simple mean of true
    range exactly - so a constant-range fixture cannot tell the two apart, which
    is the one thing this file needs to do.
    """
    highs, lows, closes = [], [], []
    price = 10.0
    for index in range(count):
        price = price + (0.2 if index % 3 else -0.15)
        # Amplitude cycles so consecutive true ranges differ.
        amplitude = 0.15 + 0.10 * (index % 5)
        highs.append(price + amplitude)
        lows.append(price - amplitude * 0.6)
        closes.append(price)
    return highs, lows, closes


# --------------------------------------------------------------------------- #
# Correctness against an independent reference
# --------------------------------------------------------------------------- #


def test_atr_matches_a_hand_rolled_wilder_reference() -> None:
    highs, lows, closes = bars(20)
    result = compute(highs, lows, closes, window=14)

    assert result.status is IndicatorStatus.OK
    assert result.algorithm == ATR_ALGORITHM
    assert result.values["atr"] == pytest.approx(
        wilder_reference(highs, lows, closes, 14)
    )


def test_wilder_smoothing_is_not_a_simple_average_of_true_range() -> None:
    """Guards the trap directly: the two must differ on this input.

    If someone "simplifies" the recursion into a mean of true ranges, this test
    fails - which is the point, because on a trending input the two are close
    enough to look like a rounding difference.
    """
    highs, lows, closes = bars(30)
    result = compute(highs, lows, closes, window=14)
    atr_value = result.values["atr"]

    simple = []
    for index in range(1, len(closes)):
        simple.append(
            max(
                highs[index] - lows[index],
                abs(highs[index] - closes[index - 1]),
                abs(lows[index] - closes[index - 1]),
            )
        )
    window_mean = sum(simple[-14:]) / 14

    assert atr_value != pytest.approx(window_mean, abs=1e-12)


def test_atr_pct_is_atr_over_the_latest_close() -> None:
    highs, lows, closes = bars(20)
    result = compute(highs, lows, closes, window=14)

    assert result.values["atr_pct"] == pytest.approx(result.values["atr"] / closes[-1])


def test_true_range_uses_the_previous_close_on_a_gap() -> None:
    """A gap up makes |high - previous close| the true range, not high - low."""
    highs = [10.0, 10.0, 13.0]
    lows = [9.5, 9.5, 12.5]
    closes = [9.8, 9.7, 12.9]
    result = compute(highs, lows, closes, window=2)

    # Second bar's range: max(0.5, |13.0 - 9.7|, |12.5 - 9.7|) = 3.3
    # First bar's range:  max(0.5, |10.0 - 9.8|, |9.5 - 9.8|) = 0.5
    expected_seed = (0.5 + 3.3) / 2
    assert result.values["atr"] == pytest.approx(expected_seed)


# --------------------------------------------------------------------------- #
# Warm-up and input integrity
# --------------------------------------------------------------------------- #


def test_atr_needs_one_more_bar_than_its_window() -> None:
    """n bars cannot make an n-day ATR: true range needs a previous close."""
    highs, lows, closes = bars(14)
    result = compute(highs, lows, closes, window=14)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert "warm-up" in (result.error or "")


def test_atr_is_measured_with_window_plus_one_bars() -> None:
    highs, lows, closes = bars(15)
    result = compute(highs, lows, closes, window=14)

    assert result.status is IndicatorStatus.OK
    assert result.confidence == pytest.approx(1.0)


def test_confidence_scales_with_the_history_supplied() -> None:
    highs, lows, closes = bars(19)
    result = compute(highs, lows, closes, window=14)

    assert result.status is IndicatorStatus.OK
    # 19 bars give 18 true ranges against a required 14, so the window is
    # comfortably covered and confidence saturates.
    assert result.confidence == pytest.approx(1.0)


def test_a_bar_with_high_below_low_is_rejected() -> None:
    """Corrupt data would quietly shrink the range and understate volatility."""
    highs, lows, closes = bars(20)
    highs[5] = lows[5] - 1.0
    result = compute(highs, lows, closes, window=14)

    assert result.status is IndicatorStatus.UNKNOWN
    assert "high below its low" in (result.error or "")


def test_missing_values_are_unknown_rather_than_filled() -> None:
    highs, lows, closes = bars(20)
    closes[7] = float("nan")
    result = compute(highs, lows, closes, window=14)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert "missing" in (result.error or "")


def test_mismatched_lengths_are_rejected() -> None:
    highs, lows, closes = bars(20)
    result = compute(highs, lows, closes[:-1], window=14)

    assert result.status is IndicatorStatus.UNKNOWN
    assert "different lengths" in (result.error or "")


def test_empty_input_is_unknown() -> None:
    result = compute([], [], [], window=14)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}


def test_an_unknown_result_never_carries_values() -> None:
    """The protocol's rule, checked on this producer's own failures."""
    result = compute([], [], [], window=14)

    assert result.status is IndicatorStatus.UNKNOWN
    assert result.values == {}
    assert result.error


# --------------------------------------------------------------------------- #
# Determinism and provenance
# --------------------------------------------------------------------------- #


def test_the_same_input_produces_the_same_digest_and_value() -> None:
    highs, lows, closes = bars(20)
    first = compute(highs, lows, closes, window=14)
    second = compute(highs, lows, closes, window=14)

    assert first.input_digest == second.input_digest
    assert first.values == second.values


def test_a_different_price_path_changes_the_digest() -> None:
    highs, lows, closes = bars(20)
    other_highs, other_lows, other_closes = bars(21)
    first = compute(highs, lows, closes, window=14)
    second = compute(other_highs, other_lows, other_closes, window=14)

    assert first.input_digest != second.input_digest


def test_protocol_fields_are_populated() -> None:
    highs, lows, closes = bars(20)
    result = compute(highs, lows, closes, window=14)
    payload = result.to_dict()

    assert payload["algorithm"] == ATR_ALGORITHM
    assert payload["algorithm_version"]
    assert payload["window"] == 14
    assert payload["adjustment_mode"] == ADJUSTMENT
    assert payload["data_date"] == DATA_DATE
    assert payload["calculated_at"]


def test_window_must_be_a_positive_integer() -> None:
    highs, lows, closes = bars(20)
    for bad in (0, -1, True):
        with pytest.raises(ValueError):
            compute(highs, lows, closes, window=bad)  # type: ignore[arg-type]


# --------------------------------------------------------------------------- #
# R multiples and risk-based sizing
# --------------------------------------------------------------------------- #


def test_risk_units_report_risk_reward_and_ratio() -> None:
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.50"),
        pressure=Decimal("11.50"),
    )

    assert units.risk_per_share == Decimal("0.50")
    assert units.reward_per_share == Decimal("1.50")
    assert units.reward_risk_ratio == Decimal("3")
    assert units.risk_unit_r == Decimal("0.50")


def test_risk_units_size_the_position_from_the_budget() -> None:
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.50"),
        pressure=Decimal("11.50"),
        risk_budget=Decimal("2000"),
    )

    # 2000 / 0.50 = 4000 shares, already a round lot.
    assert units.sized_quantity == 4000


def test_sizing_rounds_down_to_whole_lots() -> None:
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.00"),
        pressure=Decimal("12.00"),
        risk_budget=Decimal("450"),
    )

    # 450 / 1.00 = 450 -> 400 after whole-lot rounding.
    assert units.sized_quantity == 400


def test_a_budget_too_small_for_one_lot_yields_no_size() -> None:
    """Below one lot there is no position; zero shares would be a fake answer."""
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.90"),
        pressure=Decimal("11.00"),
        risk_budget=Decimal("5"),
    )

    assert units.sized_quantity is None


def test_atr_r_says_how_much_room_the_stop_has() -> None:
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.50"),
        pressure=Decimal("11.50"),
        atr_value=Decimal("0.25"),
    )

    # 0.50 of risk against a 0.25 ATR is 2 ATRs of room.
    assert units.atr_r == Decimal("2")
    assert units.stop_inside_noise is False


def test_a_stop_inside_one_atr_is_flagged_as_noise() -> None:
    """This is the sizing insight: a tight stop is not a tight stop in ATR terms."""
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.80"),
        pressure=Decimal("11.00"),
        atr_value=Decimal("0.50"),
    )

    assert units.atr_r == Decimal("0.4")
    assert units.atr_r < NOISE_FLOOR_ATR
    assert units.stop_inside_noise is True


def test_the_noise_verdict_is_unknown_without_an_atr() -> None:
    """ "Not checked" must not be reported as "checked and fine"."""
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.50"),
        pressure=Decimal("11.50"),
    )

    assert units.atr_r is None
    assert units.stop_inside_noise is None


def test_levels_that_do_not_stack_up_are_rejected() -> None:
    """Same ordering the buy contract requires, so bad levels get no size."""
    with pytest.raises(ValueError, match="invalidation < entry < pressure"):
        risk_units(
            entry=Decimal("10.00"),
            invalidation=Decimal("10.50"),
            pressure=Decimal("11.50"),
        )
    with pytest.raises(ValueError, match="invalidation < entry < pressure"):
        risk_units(
            entry=Decimal("10.00"),
            invalidation=Decimal("9.50"),
            pressure=Decimal("9.80"),
        )


def test_serialisation_keeps_unknowns_distinct_from_zero() -> None:
    units = risk_units(
        entry=Decimal("10.00"),
        invalidation=Decimal("9.50"),
        pressure=Decimal("11.50"),
    )
    payload = units.to_dict()

    assert payload["atr_r"] is None
    assert payload["sized_quantity"] is None
    assert payload["stop_inside_noise"] is None
    assert payload["risk_per_share"] == "0.50"


def test_a_non_positive_atr_is_rejected() -> None:
    with pytest.raises(ValueError, match="atr_value must be positive"):
        risk_units(
            entry=Decimal("10.00"),
            invalidation=Decimal("9.50"),
            pressure=Decimal("11.50"),
            atr_value=Decimal("0"),
        )
