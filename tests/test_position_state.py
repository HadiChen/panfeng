"""P1-3: position state machine behaviour.

What these pin down, and why:

- Structure failing forces an exit, and nothing soft may hold it back.  A bullish
  divergence or a long-term narrative is an argument, not structure, and letting
  it veto an exit is how a broken position gets defended.
- An auxiliary reading moving on its own does not trigger a clear-out, a buy or
  a T.  Only structure or risk evidence moves the state.
- A core lot on a long horizon is kept when only the short term is damaged; the
  mobile part is what gets reduced.
- ``hold_manage`` is not permission to add new size.
- The machine is a pure function of (state, input), so replaying the same
  sessions after a restart lands on the same state.
"""

from __future__ import annotations

import pytest

from panfeng.portfolio.position_state import (
    EXITED,
    HOLDING,
    MA5_BREAK_WATCH,
    RISK_COMBINATION,
    TEMPORARY_EXIT,
    PositionStateInput,
    allows_new_entry,
    next_position_state,
    replay_states,
)


DATE = "2026-09-21"


def advance(current: str, **kwargs: object) -> str:
    return next_position_state(
        current,
        PositionStateInput(**kwargs),  # type: ignore[arg-type]
        trade_date=DATE,
    ).current


def test_a_healthy_position_stays_held():
    assert advance(HOLDING) == HOLDING


def test_structure_failure_forces_an_exit():
    state = advance(HOLDING, structure_invalidated=True)

    assert state == EXITED


def test_no_soft_argument_can_hold_back_a_structural_exit():
    """A bullish divergence or narrative input must not veto the exit."""

    transition = next_position_state(
        HOLDING,
        PositionStateInput(
            structure_invalidated=True,
            intraday_confirmed=True,
            structure_repaired=True,
            ma20_or_platform_holding=True,
        ),
        trade_date=DATE,
    )

    assert transition.current == EXITED
    assert "structure_invalidated" in transition.trigger_facts


def test_a_falsified_thesis_forces_an_exit_even_without_a_level_break():
    assert advance(HOLDING, thesis_falsified=True) == EXITED


def test_ma20_break_plus_sector_retreat_forces_an_exit():
    state = advance(HOLDING, ma20_or_platform_broken=True, sector_retreating=True)

    assert state == EXITED


def test_short_term_break_moves_the_mobile_part_out():
    state = advance(HOLDING, ma5_broken=True)

    assert state == TEMPORARY_EXIT


def test_a_core_long_horizon_lot_is_kept_when_only_the_short_term_breaks():
    state = advance(
        HOLDING, ma5_broken=True, role="core", holding_horizon="long_position"
    )

    assert state == MA5_BREAK_WATCH


def test_an_auxiliary_reading_alone_does_not_move_the_position():
    """Intraday confirmation with no structural change stays held."""

    state = advance(
        HOLDING,
        intraday_confirmed=True,
        ma20_or_platform_holding=True,
        structure_repaired=False,
    )

    assert state == HOLDING


def test_a_risk_combination_is_its_own_state():
    state = advance(HOLDING, risk_combination_active=True)

    assert state == RISK_COMBINATION


def test_hold_manage_does_not_permit_new_size():
    assert allows_new_entry(HOLDING) is True
    assert allows_new_entry(TEMPORARY_EXIT) is False
    assert allows_new_entry(EXITED) is False


def test_the_transition_records_where_it_came_from_and_why():
    transition = next_position_state(
        HOLDING,
        PositionStateInput(structure_invalidated=True, sector_retreating=True),
        trade_date=DATE,
        lot_references=("lot-1",),
    )

    assert transition.previous == HOLDING
    assert transition.current == EXITED
    assert transition.trade_date == DATE
    assert "structure_invalidated" in transition.trigger_facts
    assert transition.lot_references == ("lot-1",)


def test_replaying_the_same_sessions_lands_on_the_same_state():
    steps = [
        ("2026-09-21", PositionStateInput()),
        ("2026-09-22", PositionStateInput(ma5_broken=True)),
        ("2026-09-23", PositionStateInput(ma5_broken=True, structure_invalidated=True)),
    ]

    first = replay_states(HOLDING, steps)
    second = replay_states(HOLDING, steps)

    assert [item.current for item in first] == [HOLDING, TEMPORARY_EXIT, EXITED]
    assert [item.current for item in second] == [item.current for item in first]


def test_an_unknown_state_is_rejected():
    with pytest.raises(ValueError):
        next_position_state("loitering", PositionStateInput(), trade_date=DATE)
