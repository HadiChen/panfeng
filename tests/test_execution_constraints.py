"""P1-5: limit moves and T+1 make the stop-loss assumption fail.

The sizing chain divides by the stop distance, which is only the risk actually
taken if the stop can be filled there.  On a limit-down day it cannot: the
market trades at one price and can gap straight through.  And a lot bought
today cannot be sold today at all, so its first day is unhedgeable.

The numbers here are chosen so the arithmetic is checkable by hand, and the
board limits are asserted directly because getting them wrong would silently
misprice every limit-move calculation downstream.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from panfeng.portfolio.execution_constraints import (
    BSE_LIMIT,
    BUDGET_LIMIT_MOVES_WARNING,
    GROWTH_BOARD_LIMIT,
    MAIN_BOARD_LIMIT,
    ST_LIMIT,
    assess_execution_risk,
    board_of,
    ticker_of,
)


# --------------------------------------------------------------------------- #
# Board limits
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "ticker,board,limit",
    [
        ("600183", "main", MAIN_BOARD_LIMIT),
        ("601899", "main", MAIN_BOARD_LIMIT),
        ("000001", "main", MAIN_BOARD_LIMIT),
        ("002156", "main", MAIN_BOARD_LIMIT),
        ("300499", "gem", GROWTH_BOARD_LIMIT),
        ("301018", "gem", GROWTH_BOARD_LIMIT),
        ("688008", "star", GROWTH_BOARD_LIMIT),
        ("689009", "star", GROWTH_BOARD_LIMIT),
        ("830799", "bse", BSE_LIMIT),
        ("920002", "bse", BSE_LIMIT),
    ],
)
def test_board_limits_match_the_rule(ticker, board, limit) -> None:
    assert board_of(ticker) == (board, limit)


def test_st_uses_the_narrower_limit_when_the_caller_says_so() -> None:
    """ST lives in the name, not the code, so it has to be supplied."""
    assert board_of("600183", is_st=True) == ("st", ST_LIMIT)
    # A growth-board ST keeps the ST limit, not the board's 20%.
    assert board_of("300499", is_st=True) == ("st", ST_LIMIT)


def test_an_unknown_st_flag_errings_toward_the_wider_limit() -> None:
    """Not knowing ST means assuming 10%, not 5%.

    Assuming the narrower limit would understate risk on every name whose ST
    flag we could not read - the wrong direction to be wrong in.
    """
    assert board_of("600183")[1] == MAIN_BOARD_LIMIT
    assert board_of("600183")[1] > ST_LIMIT


def test_a_blank_ticker_is_rejected() -> None:
    with pytest.raises(ValueError, match="ticker must be a non-empty string"):
        board_of("")
    with pytest.raises(ValueError, match="thscode must be a non-empty string"):
        ticker_of("")


def test_ticker_of_strips_the_exchange_suffix() -> None:
    assert ticker_of("600183.SH") == "600183"
    assert ticker_of(" 300499.SZ ") == "300499"


# --------------------------------------------------------------------------- #
# Planned risk versus the risk a limit move cannot avoid
# --------------------------------------------------------------------------- #


def test_a_stop_inside_a_limit_move_cannot_be_honoured() -> None:
    """3% stop on a 10% limit board: the gap can jump right over it.

    Entry 100, invalidation 97 is 3 of planned risk.  A limit-down day costs 10
    a share, so the realised loss is the limit move, not the stop.
    """
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
    )

    assert risk.planned_risk_per_share == Decimal("3")
    assert risk.limit_move_loss_per_share == Decimal("10")
    assert risk.stop_inside_a_limit_move is True
    assert risk.worst_case_risk_per_share == Decimal("10")
    assert risk.worst_case_exceeds_plan is True
    assert "stop_inside_a_limit_move" in risk.reason_codes


def test_a_stop_wider_than_a_limit_move_is_not_gapped_through() -> None:
    """A 15% stop on a 10% board is beyond what one day can do."""
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("85"),
    )

    assert risk.planned_risk_per_share == Decimal("15")
    assert risk.stop_inside_a_limit_move is False
    assert risk.worst_case_risk_per_share == Decimal("15")
    assert risk.worst_case_exceeds_plan is False
    assert risk.reason_codes == ()


def test_a_growth_board_name_needs_a_wider_stop_to_clear_its_limit() -> None:
    """Same 12% stop: safe on the main board, inside a 20% limit on GEM."""
    main_board = assess_execution_risk(
        ticker="600183", entry=Decimal("100"), invalidation=Decimal("88")
    )
    gem = assess_execution_risk(
        ticker="300499", entry=Decimal("100"), invalidation=Decimal("88")
    )

    assert main_board.stop_inside_a_limit_move is False
    assert gem.stop_inside_a_limit_move is True


def test_worst_case_is_never_smaller_than_the_plan() -> None:
    """The worst case can only be worse; it must not flatter a wide stop."""
    for invalidation in ("99", "95", "90", "80"):
        risk = assess_execution_risk(
            ticker="600183",
            entry=Decimal("100"),
            invalidation=Decimal(invalidation),
        )
        assert risk.worst_case_risk_per_share >= risk.planned_risk_per_share


# --------------------------------------------------------------------------- #
# Budget consumption
# --------------------------------------------------------------------------- #


def test_limit_moves_to_consume_budget_is_a_position_level_question() -> None:
    """A budget of 1000, a 3 stop on 300 shares, and a 10 limit move.

    Planned risk is 3 x 300 = 900, comfortably inside the budget - the plan
    looks fine.  One limit move is 10 x 300 = 3000, which is three times the
    budget.  So the answer is 1000 / 3000 = 0.33 limit moves, not the 100 the
    per-share calculation would have claimed.
    """
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("1000"),
        quantity=300,
    )

    assert risk.quantity == 300
    assert risk.worst_case_total_loss == Decimal("3000")
    assert risk.limit_moves_to_consume_budget is not None
    assert round(risk.limit_moves_to_consume_budget, 2) == Decimal("0.33")
    assert risk.plan_covers_worst_case is False
    assert "limit_run_consumes_budget" in risk.reason_codes


def test_budget_consumption_needs_a_quantity_to_be_answerable() -> None:
    """No quantity means no answer - not a one-share answer.

    Dividing a budget by a per-share loss describes a single-share position,
    which is not what anyone is trading.  Reporting that number as "limit moves
    to consume the budget" was the earlier mistake; ``None`` is the honest
    result until a quantity exists.
    """
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("1000"),
    )

    assert risk.quantity is None
    assert risk.worst_case_total_loss is None
    assert risk.limit_moves_to_consume_budget is None
    assert risk.plan_covers_worst_case is None
    assert "limit_run_consumes_budget" not in risk.reason_codes


def test_a_budget_that_absorbs_a_limit_move_is_not_flagged() -> None:
    """A wide stop on a small position can survive one limit move."""
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("30000"),
        quantity=300,
    )

    assert risk.limit_moves_to_consume_budget == Decimal("10")
    assert risk.plan_covers_worst_case is True
    assert "limit_run_consumes_budget" not in risk.reason_codes


def test_a_run_of_limit_days_against_a_budget_is_flagged() -> None:
    """Below a few limit moves the risk is account-level, not trade-level."""
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("2500"),
        quantity=100,  # 1000 of loss per limit move -> 2.5 limit moves
    )

    assert risk.limit_moves_to_consume_budget == Decimal("2.5")
    assert risk.limit_moves_to_consume_budget < BUDGET_LIMIT_MOVES_WARNING
    assert "limit_run_consumes_budget" in risk.reason_codes


def test_a_non_positive_quantity_is_rejected() -> None:
    with pytest.raises(ValueError, match="quantity must be a positive integer"):
        assess_execution_risk(
            ticker="600183",
            entry=Decimal("100"),
            invalidation=Decimal("97"),
            quantity=0,
        )


# --------------------------------------------------------------------------- #
# T+1
# --------------------------------------------------------------------------- #


def test_a_lot_bought_today_has_no_same_day_stop() -> None:
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        t1_locked=True,
    )

    assert risk.t1_locked is True
    assert "t1_locked_blocks_same_day_stop" in risk.reason_codes


def test_t1_is_not_assumed() -> None:
    """Default is not locked: claiming a lock that is not there would be a
    fabricated risk, the same class of error as hiding one."""
    risk = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
    )

    assert risk.t1_locked is False
    assert "t1_locked_blocks_same_day_stop" not in risk.reason_codes


# --------------------------------------------------------------------------- #
# Input guards and serialisation
# --------------------------------------------------------------------------- #


def test_an_invalidation_above_entry_is_rejected() -> None:
    """The measure is downward risk; an upward "stop" is a different question."""
    with pytest.raises(ValueError, match="invalidation must be below entry"):
        assess_execution_risk(
            ticker="600183",
            entry=Decimal("100"),
            invalidation=Decimal("105"),
        )


def test_non_positive_levels_are_rejected() -> None:
    with pytest.raises(ValueError, match="entry must be a positive Decimal"):
        assess_execution_risk(
            ticker="600183", entry=Decimal("0"), invalidation=Decimal("1")
        )
    with pytest.raises(ValueError, match="invalidation must be a positive Decimal"):
        assess_execution_risk(
            ticker="600183", entry=Decimal("100"), invalidation=Decimal("0")
        )


def test_a_non_positive_budget_is_rejected() -> None:
    with pytest.raises(ValueError, match="risk_budget must be positive"):
        assess_execution_risk(
            ticker="600183",
            entry=Decimal("100"),
            invalidation=Decimal("97"),
            risk_budget=Decimal("0"),
        )


def test_serialisation_keeps_the_two_risks_apart() -> None:
    risk = assess_execution_risk(
        ticker="300499",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("200"),
        t1_locked=True,
    )
    payload = risk.to_dict()

    assert payload["board"] == "gem"
    # Compared as numbers: a Decimal keeps the scale it was produced at, so the
    # string may be "20" or "20.00" without the value differing.
    assert Decimal(str(payload["limit_pct"])) == GROWTH_BOARD_LIMIT
    assert Decimal(str(payload["planned_risk_per_share"])) == Decimal("3")
    assert Decimal(str(payload["limit_move_loss_per_share"])) == Decimal("20")
    assert Decimal(str(payload["worst_case_risk_per_share"])) == Decimal("20")
    assert payload["worst_case_exceeds_plan"] is True
    assert payload["t1_locked"] is True
    codes = payload["reason_codes"]
    assert isinstance(codes, list)
    assert "t1_locked_blocks_same_day_stop" in codes


def test_the_candidate_carries_the_assessment_from_the_sizing_step() -> None:
    """The chain has to actually attach this, or the modelling stays inert."""
    from panfeng.automation.v2_pipeline import _size_candidate

    candidate: dict[str, object] = {
        "code": "600183.SH",
        "current_price": 100.0,
        "invalidation_price": 97.0,
    }
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("100000")
    )

    risk = candidate["execution_risk"]
    assert isinstance(risk, dict)
    assert risk["board"] == "main"
    assert risk["t1_locked"] is True
    # The quantity the sizer chose is carried, so the budget question is
    # answered at position scale rather than per share.
    assert risk["quantity"] == candidate["desired_quantity"]
    codes = risk["reason_codes"]
    assert isinstance(codes, list)
    assert "stop_inside_a_limit_move" in codes
    assert "t1_locked_blocks_same_day_stop" in codes


def test_the_assessment_does_not_change_the_size() -> None:
    """It reports; it does not resize.  Sizing is asserted unchanged here so a
    future "improvement" that starts shrinking positions has to face this test
    and the policy question behind it."""
    from panfeng.automation.v2_pipeline import _size_candidate

    sized: dict[str, object] = {
        "code": "600183.SH",
        "current_price": 100.0,
        "invalidation_price": 97.0,
    }
    _size_candidate(
        sized, risk_budget=Decimal("1000"), available_cash=Decimal("100000")
    )
    # 1000 / 3 = 333 -> 300 after whole-lot rounding.  No ATR, no limit sizing.
    assert sized["desired_quantity"] == 300


def test_a_gap_risk_without_a_usable_price_leaves_the_key_absent() -> None:
    """A candidate the assessor cannot evaluate carries no key at all, which
    downstream reads as unknown rather than as "no risk"."""
    from panfeng.automation.v2_pipeline import _size_candidate

    candidate: dict[str, object] = {
        "code": "600183.SH",
        "current_price": 100.0,
        "invalidation_price": 105.0,  # above entry: not a long risk measure
    }
    _size_candidate(
        candidate, risk_budget=Decimal("1000"), available_cash=Decimal("100000")
    )

    assert "execution_risk" not in candidate


def test_the_same_inputs_produce_the_same_assessment() -> None:
    first = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("250"),
        t1_locked=True,
    )
    second = assess_execution_risk(
        ticker="600183",
        entry=Decimal("100"),
        invalidation=Decimal("97"),
        risk_budget=Decimal("250"),
        t1_locked=True,
    )

    assert first == second
    assert first.to_dict() == second.to_dict()
