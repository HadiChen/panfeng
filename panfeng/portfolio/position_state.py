"""P1-3: the position state machine that drives holding actions.

A position moves through states in a fixed order of consideration - role, then
holding horizon, then structure stage, then near-term risk, then sector, and
only then the action.  Reversing that order is how a position gets sold because
an indicator wiggled.

Two rules here are load bearing:

- Price structure failing forces an exit.  No long-term narrative and no bullish
  divergence may hold the exit back - those are arguments, not structure.
- An auxiliary indicator changing on its own never triggers a clear-out, a buy
  or a T.  Only structure or risk evidence moves the state.

``hold_manage`` means "managing what is already held"; it is never permission to
chase new size in.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

from .ledger import canonical_position_role


ESTABLISHED = "established"
HOLDING = "holding"
MA5_BREAK_WATCH = "ma5_break_watch"
MA20_PLATFORM_SUPPORT = "ma20_platform_support"
REPAIRED = "repaired"
RISK_COMBINATION = "risk_combination"
REDUCE_MOBILE = "reduce_mobile"
TEMPORARY_EXIT = "temporary_exit"
REENTRY = "reentry"
EXITED = "exited"

_ALL_STATES = (
    ESTABLISHED,
    HOLDING,
    MA5_BREAK_WATCH,
    MA20_PLATFORM_SUPPORT,
    REPAIRED,
    RISK_COMBINATION,
    REDUCE_MOBILE,
    TEMPORARY_EXIT,
    REENTRY,
    EXITED,
)

# States in which new size may not be added: managing a holding is not the same
# as opening one.  A position under short-term watch or leaning on MA20 support
# is being managed, not offered - it belongs here for the same reason
# ``temporary_exit`` does.  ``position_gate`` reads this same set, so leaving
# them out would let ``allows_new_entry`` say yes to an entry the gate refuses.
_NO_NEW_ENTRY_STATES = frozenset(
    {
        TEMPORARY_EXIT,
        REDUCE_MOBILE,
        RISK_COMBINATION,
        MA5_BREAK_WATCH,
        MA20_PLATFORM_SUPPORT,
        EXITED,
    }
)

# Long horizons, expressed the way the lot ledger actually spells them.
# ``cycle_position`` is the canonical value; ``long_position`` is the historical
# alias kept so older callers keep working.
_LONG_HORIZONS = frozenset({"cycle_position", "long_position"})


@dataclass(frozen=True)
class PositionStateInput:
    """What the state machine is allowed to look at.

    Note what is absent: no momentum reading, no divergence flag, no narrative.
    Those are arguments and must not move a position on their own.
    """

    role: str = "trading"
    holding_horizon: str = "swing_position"
    structure_invalidated: bool = False
    ma5_broken: bool = False
    ma20_or_platform_broken: bool = False
    ma20_or_platform_holding: bool = False
    sector_retreating: bool = False
    thesis_falsified: bool = False
    risk_combination_active: bool = False
    structure_repaired: bool = False
    intraday_confirmed: bool = False
    reduce_mobile_requested: bool = False


@dataclass(frozen=True)
class StateTransition:
    """A recorded state change: where from, where to, and why."""

    previous: str
    current: str
    trade_date: str
    trigger_facts: tuple[str, ...]
    evidence: tuple[str, ...]
    lot_references: tuple[str, ...] = ()


def next_position_state(
    current: str,
    evidence_input: PositionStateInput,
    *,
    trade_date: str,
    lot_references: Sequence[str] = (),
) -> StateTransition:
    """Advance a position by one state, recording the reason.

    Structure beats everything else: if the price structure has failed, the
    position exits regardless of what the thesis or any supporting indicator
    says.  Short-term damage without structural failure only moves the mobile
    part out and keeps the observation with a re-entry condition.
    """

    if current not in _ALL_STATES:
        raise ValueError("current must be a known position state")

    facts: list[str] = []
    if evidence_input.structure_invalidated:
        facts.append("structure_invalidated")
    if evidence_input.thesis_falsified:
        facts.append("thesis_falsified")
    if evidence_input.ma20_or_platform_broken:
        facts.append("ma20_or_platform_broken")
    if evidence_input.sector_retreating:
        facts.append("sector_retreating")
    if evidence_input.ma5_broken:
        facts.append("ma5_broken")
    if evidence_input.risk_combination_active:
        facts.append("risk_combination_active")
    if evidence_input.structure_repaired:
        facts.append("structure_repaired")
    if evidence_input.intraday_confirmed:
        facts.append("intraday_confirmed")
    if evidence_input.ma20_or_platform_holding:
        facts.append("ma20_or_platform_holding")
    if evidence_input.reduce_mobile_requested:
        facts.append("reduce_mobile_requested")

    # Role is considered first: a core position on a long horizon is kept when
    # only the short term is damaged, because reducing it would give up the
    # part the thesis is actually about.
    #
    # Both values are normalized before comparing.  The ledger stores lots in
    # canonical form (``core_position`` / ``cycle_position``), so comparing raw
    # strings would silently miss every real lot: this branch would look
    # correct in tests that hand-build ``role="core"`` while doing nothing at
    # all against an actual position.  ``long_position`` is kept as an alias
    # because it was the historical name for the same horizon.
    role = canonical_position_role(evidence_input.role)
    core_long = (
        role == canonical_position_role("core")
        and evidence_input.holding_horizon in _LONG_HORIZONS
    )

    hard_exit = (
        evidence_input.structure_invalidated
        or evidence_input.thesis_falsified
        or (evidence_input.ma20_or_platform_broken and evidence_input.sector_retreating)
    )

    if hard_exit:
        state = EXITED
    elif evidence_input.ma5_broken and not evidence_input.structure_repaired:
        # Short-term damage without structural failure: give up the mobile part,
        # keep the observation and the re-entry condition.  A core long-term lot
        # is kept and only watched.
        state = MA5_BREAK_WATCH if core_long else TEMPORARY_EXIT
    elif evidence_input.risk_combination_active:
        state = RISK_COMBINATION
    elif evidence_input.reduce_mobile_requested:
        state = REDUCE_MOBILE
    elif (
        evidence_input.ma20_or_platform_broken
        and evidence_input.ma20_or_platform_holding
    ):
        state = MA20_PLATFORM_SUPPORT
    elif evidence_input.structure_repaired:
        state = REPAIRED
    elif current in {TEMPORARY_EXIT, REENTRY} and evidence_input.intraday_confirmed:
        state = REENTRY
    elif evidence_input.ma5_broken:
        state = MA5_BREAK_WATCH
    else:
        state = HOLDING

    return StateTransition(
        previous=current,
        current=state,
        trade_date=trade_date,
        trigger_facts=tuple(facts),
        evidence=tuple(facts),
        lot_references=tuple(lot_references),
    )


def replay_states(
    initial: str,
    steps: Sequence[tuple[str, PositionStateInput]],
    *,
    lot_references: Sequence[str] = (),
) -> tuple[StateTransition, ...]:
    """Drive one position across consecutive sessions.

    Because the machine is a pure function of (state, input), replaying the same
    inputs after a restart produces the same states - which is what lets a
    position survive a process restart.
    """

    state = initial
    transitions: list[StateTransition] = []
    for trade_date, evidence_input in steps:
        transition = next_position_state(
            state,
            evidence_input,
            trade_date=trade_date,
            lot_references=lot_references,
        )
        transitions.append(transition)
        state = transition.current
    return tuple(transitions)


def allows_new_entry(state: str) -> bool:
    """Whether a state permits adding new size.

    ``hold_manage`` covers managing what is held; it is not permission to chase.
    """

    return state not in _NO_NEW_ENTRY_STATES
