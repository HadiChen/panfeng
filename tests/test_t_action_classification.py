"""Batch 7: deciding whether a T is warranted at all, and which kind.

What these pin down, and why:

- No sellable old lot means no T.  Fabricating one claims liquidity the account
  does not have.
- A failed structure means exit, never a T - a T assumes the thesis still holds.
- Positive T needs the whole picture: a base, a pullback to support, the
  intraday fall actually stopping, price back over VWAP/MA5, and the sector not
  going along with the weakness.  Missing any one of them means no action.
- Inverse T needs evidence the move is turning.  Rising a lot is not evidence;
  without overextension, a bearish divergence or capital leaving, a strong trend
  must not be sold just because it went up.
- When both readings fire at once the path is not clear, and no_action beats a
  guess.
"""

from __future__ import annotations

from typing import Any

import pytest

from panfeng.contracts import ActionType
from panfeng.portfolio.t1 import TEvidence, classify_t_action


def positive_t(**kwargs: object) -> TEvidence:
    base: dict[str, Any] = {
        "sellable_quantity": 500,
        "pullback_to_support": True,
        "intraday_stopped_falling": True,
        "reclaimed_vwap_or_ma5": True,
    }
    base.update(kwargs)
    return TEvidence(**base)  # type: ignore[arg-type]


def inverse_t(**kwargs: object) -> TEvidence:
    base: dict[str, Any] = {
        "sellable_quantity": 500,
        "fell_back_to_vwap_or_key_level": True,
        "overextended": True,
    }
    base.update(kwargs)
    return TEvidence(**base)  # type: ignore[arg-type]


def test_a_complete_positive_t_is_recognised():
    assert classify_t_action(positive_t()) is ActionType.POSITIVE_T


def test_no_sellable_base_means_no_t():
    assert classify_t_action(positive_t(sellable_quantity=0)) is None


def test_a_failed_structure_is_an_exit_not_a_t():
    assert classify_t_action(positive_t(structure_invalidated=True)) is None
    assert classify_t_action(inverse_t(structure_invalidated=True)) is None


def test_falling_without_a_stop_does_not_make_a_positive_t():
    """Still falling is not a pullback that has been bought."""

    assert classify_t_action(positive_t(intraday_stopped_falling=False)) is None


def test_no_pullback_to_support_does_not_make_a_positive_t():
    assert classify_t_action(positive_t(pullback_to_support=False)) is None


def test_a_sector_going_with_the_weakness_blocks_a_positive_t():
    assert classify_t_action(positive_t(sector_weakening=True)) is None


def test_not_reclaiming_vwap_or_ma5_blocks_a_positive_t():
    assert classify_t_action(positive_t(reclaimed_vwap_or_ma5=False)) is None


def test_overextension_that_falls_back_makes_an_inverse_t():
    assert classify_t_action(inverse_t()) is ActionType.INVERSE_T


def test_a_strong_trend_with_nothing_turning_is_not_sold():
    """Rising a lot is not evidence; something has to actually be turning."""

    assert classify_t_action(inverse_t(overextended=False)) is None


def test_a_bearish_divergence_alone_counts_as_turning():
    evidence = inverse_t(overextended=False, bearish_divergence=True)

    assert classify_t_action(evidence) is ActionType.INVERSE_T


def test_capital_leaving_counts_as_turning():
    evidence = inverse_t(overextended=False, capital_escape_enhancing=True)

    assert classify_t_action(evidence) is ActionType.INVERSE_T


def test_rising_a_lot_without_falling_back_is_not_an_inverse_t():
    assert classify_t_action(inverse_t(fell_back_to_vwap_or_key_level=False)) is None


def test_an_unclear_path_prefers_no_action():
    """Both readings firing at once means the path is not clear."""

    evidence = positive_t(fell_back_to_vwap_or_key_level=True, bearish_divergence=True)

    assert classify_t_action(evidence) is None


@pytest.mark.parametrize(
    "evidence",
    [
        TEvidence(),
        TEvidence(sellable_quantity=500),
        TEvidence(sellable_quantity=500, pullback_to_support=True),
    ],
)
def test_incomplete_evidence_never_produces_a_t(evidence):
    assert classify_t_action(evidence) is None
