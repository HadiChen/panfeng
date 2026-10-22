"""P1-2: size positions by volatility, not by a fixed notional.

The problem this closes was measured, not assumed.  On the real watchlist the
same 3% stop is 1.0 ATR on the calmest name and 0.40 ATR on the most volatile
one, so a fixed notional hands the *larger* position to the trade most likely
to be stopped out by ordinary noise.

Two properties matter and both are asserted here:

1. **It only ever shrinks.**  A stop wider than one ATR keeps its own distance.
   Widening it would be inventing risk rather than measuring it, so the
   normalised size can never exceed the un-normalised one.
2. **A missing ATR changes nothing and says so.**  No input means the previous
   behaviour stands, with a reason recorded - not a silently guessed ATR.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pandas as pd
import pytest

from panfeng.automation.signal_input import _extended_indicator_fields
from panfeng.automation.v2_pipeline import _size_candidate


CASH = Decimal("1000000")
BUDGET = Decimal("1000")


def size(**candidate_fields: object) -> dict[str, Any]:
    """Run the sizer and hand back the candidate it mutated.

    Typed loosely because the assertions compare the heterogeneous values the
    sizer writes back into the candidate.
    """
    candidate: dict[str, Any] = {
        "current_price": 10.0,
        "invalidation_price": 9.9,
    }
    candidate.update(candidate_fields)
    _size_candidate(candidate, risk_budget=BUDGET, available_cash=CASH)
    return candidate


# --------------------------------------------------------------------------- #
# The normalisation itself
# --------------------------------------------------------------------------- #


def test_a_stop_inside_one_atr_shrinks_the_position() -> None:
    """0.1 of risk per share against a 0.5 ATR is 0.2 ATR: inside the noise.

    Normalising to one ATR makes the divisor five times larger, so the position
    is five times smaller.  Without this the volatility of the name is ignored
    entirely.
    """
    normalised = size(atr=0.5)

    # 1000 / 0.5 = 2000 shares, round-lot already.
    assert normalised["desired_quantity"] == 2000
    assert normalised["volatility_normalised"] is True
    assert normalised["volatility_normalisation_reason"] == "stop_inside_one_atr"
    assert normalised["effective_risk_per_share"] == pytest.approx(0.5)


def test_the_same_trade_without_an_atr_is_much_larger() -> None:
    """The comparison that motivates the change, stated as a test.

    Same levels, same budget: 10000 shares when volatility is ignored, 2000 when
    it is not.  A five-fold difference on the name most likely to be stopped.
    """
    unnormalised = size()  # no ATR at all
    normalised = size(atr=0.5)

    assert unnormalised["desired_quantity"] == 10000
    assert normalised["desired_quantity"] == 2000
    assert normalised["desired_quantity"] < unnormalised["desired_quantity"]


def test_a_stop_wider_than_one_atr_is_left_alone() -> None:
    """Real room stays real room: the divisor is not widened further."""
    candidate = size(current_price=10.0, invalidation_price=9.0, atr=0.5)

    # 1.0 of risk against a 0.5 ATR is 2 ATRs - already outside the noise.
    # 1000 / 1.0 = 1000 shares.
    assert candidate["desired_quantity"] == 1000
    assert candidate["volatility_normalised"] is False
    assert candidate["volatility_normalisation_reason"] == "stop_wider_than_one_atr"


def test_a_stop_exactly_one_atr_is_not_widened() -> None:
    """The boundary is inclusive: at the floor there is nothing to correct."""
    candidate = size(current_price=10.0, invalidation_price=9.5, atr=0.5)

    assert candidate["desired_quantity"] == 2000
    assert candidate["volatility_normalised"] is False


def test_normalisation_never_increases_a_position() -> None:
    """The direction is the whole guarantee, so it is checked directly.

    Sweeps stop distances from well inside the noise to well outside it and
    asserts the normalised size never exceeds the size the old formula gave.
    """
    for risk in ("0.05", "0.1", "0.3", "0.5", "0.9", "1.5", "3.0"):
        risk_value = float(risk)
        price = 10.0
        with_atr = size(
            current_price=price,
            invalidation_price=price - risk_value,
            atr=0.5,
        )
        without_atr = size(
            current_price=price,
            invalidation_price=price - risk_value,
        )
        assert with_atr["desired_quantity"] <= without_atr["desired_quantity"], (
            f"risk {risk} produced a larger position after normalisation"
        )


# --------------------------------------------------------------------------- #
# Missing input degrades to the previous behaviour
# --------------------------------------------------------------------------- #


def test_without_an_atr_nothing_changes_and_the_reason_is_recorded() -> None:
    """An absent ATR is not zero and not a guess: the old formula stands."""
    candidate = size()

    assert candidate["desired_quantity"] == 10000
    assert candidate["volatility_normalised"] is False
    assert candidate["volatility_normalisation_reason"] == "atr_unknown"


@pytest.mark.parametrize("bad", [None, 0, -1, 0.0, True, "0.5"])
def test_a_non_positive_or_non_numeric_atr_falls_back(bad) -> None:
    """Junk in the ATR field must not silently normalise on it."""
    candidate = size(atr=bad)

    assert candidate["desired_quantity"] == 10000
    assert candidate["volatility_normalised"] is False
    assert candidate["volatility_normalisation_reason"] == "atr_unknown"


def test_sizing_still_refuses_without_a_price_or_invalidation() -> None:
    """The existing guards are untouched by the normalisation."""
    assert "desired_quantity" not in size(current_price=None, atr=0.5)
    assert "desired_quantity" not in size(invalidation_price=None, atr=0.5)
    assert "desired_quantity" not in size(
        current_price=10.0, invalidation_price=10.0, atr=0.5
    )


def test_the_cash_cap_still_binds_after_normalisation() -> None:
    """Normalisation must not let a position exceed the cash available."""
    candidate: dict[str, object] = {
        "current_price": 10.0,
        "invalidation_price": 9.9,
        "atr": 0.5,
    }
    _size_candidate(candidate, risk_budget=BUDGET, available_cash=Decimal("3000"))

    # 3000 / 10 = 300 shares affordable, below the 2000 the risk budget allows.
    assert candidate["desired_quantity"] == 300


# --------------------------------------------------------------------------- #
# The ATR has to actually reach the candidate
# --------------------------------------------------------------------------- #


def _history(count: int = 40) -> pd.DataFrame:
    rows = []
    price = 10.0
    for index in range(count):
        price = price + (0.2 if index % 3 else -0.15)
        amplitude = 0.15 + 0.10 * (index % 5)
        rows.append(
            {
                "trade_date": pd.Timestamp("2026-08-01") + pd.Timedelta(days=index),
                "high": price + amplitude,
                "low": price - amplitude * 0.6,
                "close": price,
                "volume": 1_000_000 + index,
            }
        )
    return pd.DataFrame(rows)


def test_the_data_layer_publishes_the_atr_with_provenance() -> None:
    """Without this field the sizing layer has nothing to normalise on."""
    fields = _extended_indicator_fields(
        _history(),
        code="600000.SH",
        data_date="2026-09-23",
        adjust="forward",
        source="hithink",
    )

    atr_value = fields["atr"]
    atr_pct = fields["atr_pct"]
    assert isinstance(atr_value, float) and atr_value > 0
    assert isinstance(atr_pct, float) and atr_pct > 0

    provenance = fields["extended_indicators"]
    assert isinstance(provenance, dict)
    entry = provenance["atr"]
    assert isinstance(entry, dict)
    assert entry["algorithm"] == "atr_wilder_rma"
    assert entry["status"] == "ok"


def test_the_data_layer_omits_the_atr_when_there_is_not_enough_history() -> None:
    """Too few bars means no key at all, so sizing falls back rather than
    consuming a short-seed ATR as if it were complete."""
    fields = _extended_indicator_fields(
        _history(5),
        code="600000.SH",
        data_date="2026-09-23",
        adjust="forward",
        source="hithink",
    )

    assert "atr" not in fields
    # The provenance entry still records the attempt and its failure.
    provenance = fields["extended_indicators"]
    assert isinstance(provenance, dict)
    entry = provenance["atr"]
    assert isinstance(entry, dict)
    assert entry["status"] == "unknown"


def test_the_data_layer_omits_the_atr_when_ohlc_is_missing() -> None:
    frame = _history().drop(columns=["high"])
    fields = _extended_indicator_fields(
        frame,
        code="600000.SH",
        data_date="2026-09-23",
        adjust="forward",
        source="hithink",
    )

    assert "atr" not in fields
