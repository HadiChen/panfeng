"""Gate v2 actions through the P1-3 position state machine.

This module is the single place where ``position_state`` meets the v2
production chain.  It lives apart from ``v2_pipeline`` for two reasons:

- The state machine is a constraint on what may be done to an *existing*
  position, not a decision source.  Keeping it here makes that boundary hard
  to cross by accident.
- It owns the mapping from pipeline evidence to state-machine inputs, which is
  the part most likely to drift.

The gate can only **tighten** an action.  Every branch either leaves the action
alone or moves it toward doing less, so a mapping gap degrades to the current
behaviour rather than to a surprise trade.

What is mapped, and what is not:

``structure_invalidated`` comes from ``structure_stage == "breakdown"``,
``structure_damage`` or ``invalidation_breached``.  A risk **hard veto is not**
structural failure: vetoes also cover data problems, and selling because two
feeds disagreed would be the worst possible reading of them.  Vetoes land on
``risk_combination`` instead.

Two inputs were previously unmapped and are now mapped, each from evidence the
signal input genuinely carries:

- ``ma5_broken`` reads "price ended under its MA5".  That is a *state*, not an
  event: the machine asks whether the short term is damaged, and this answers
  it without needing the previous session.  With it mapped, ``temporary_exit``
  and ``ma5_break_watch`` become reachable.
- ``intraday_confirmed`` reads ``last_above_vwap``.  Only a literal ``True``
  counts; absence is not confirmation, and treating a missing flag as
  confirmed would fire re-entry on no evidence.

Both still require a *persisted* previous state for the states that depend on
history - ``reentry`` above all, whose branch needs the position to already be
in ``temporary_exit`` or ``reentry``.  Missing evidence stays False, which lands
the machine on its least severe state.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, TypeGuard

from panfeng.contracts import ActionType, Classification, canonical_holding_horizon
from panfeng.portfolio.ledger import Position, canonical_position_role

from .position_state import (
    ESTABLISHED,
    EXITED,
    HOLDING,
    MA5_BREAK_WATCH,
    TEMPORARY_EXIT,
    PositionStateInput,
    _NO_NEW_ENTRY_STATES,
    next_position_state,
)

# Actions that put on new exposure.  ``positive_t`` belongs here because its
# first leg buys; ``inverse_t`` does not, because it sells first and is
# therefore a way of reducing.  Treating "has a buy leg" and "is new exposure"
# as the same thing would forbid the one T that a damaged position may still
# use to lighten up.
_ENTRY_ACTIONS = (
    ActionType.OPEN,
    ActionType.ADD,
    ActionType.POSITIVE_T,
)


__all__ = [
    "PositionGateResult",
    "constrain_action_by_state",
    "gate_position_action",
    "held_horizon",
    "held_role",
]


def held_role(position: Position, *, default: str) -> str:
    """The canonical role of a held position, read off the lots themselves.

    This is deliberately *not* the value used for sellable/locked lookups.
    Those keep using the candidate's role so a core lot can never be spent by a
    trading candidate - a pinned fail-closed behaviour.  The gate needs the
    position's own role instead, because guarding a core lot is only possible
    if it knows the lot is core.

    When lots disagree the **most protected** role wins.  A position can mix
    core and trading lots, and picking whichever lot happens to be first would
    silently drop the core guard whenever a trading lot sorted first - which is
    exactly the kind of ordering-dependent protection that cannot be relied on.
    Guarding too much costs an opportunity; guarding too little costs the
    position the thesis was about.
    """
    roles = {
        canonical_position_role(value.strip())
        for value in (getattr(lot, "role", None) for lot in position.lots)
        if isinstance(value, str) and value.strip()
    }
    if not roles:
        return canonical_position_role(default)
    if canonical_position_role("core") in roles:
        return canonical_position_role("core")
    if canonical_position_role("trading") in roles:
        return canonical_position_role("trading")
    # Sorted rather than popped: a set has no order, and a guard that depends
    # on iteration order is not a guard.
    return sorted(roles)[0]


def held_horizon(position: Position, *, default: str) -> str:
    """The holding horizon a held position was bought under.

    Same rule as the role: the longest horizon present wins, because a long
    horizon is what keeps short-term damage from costing the whole position.
    """
    horizons = {
        value.strip()
        for value in (getattr(lot, "holding_horizon", None) for lot in position.lots)
        if isinstance(value, str) and value.strip()
    }
    if not horizons:
        return default
    # P0-2: normalise through the single contracts alias map; the returned
    # value is canonical ("long_position" was previously returned verbatim).
    normalized = {canonical_holding_horizon(value) for value in horizons}
    if "cycle_position" in normalized:
        return "cycle_position"
    return default if default in normalized else sorted(normalized)[0]


def build_state_input(
    candidate: Mapping[str, Any],
    *,
    assessment: Any,
    role: str,
    holding_horizon: str,
) -> PositionStateInput:
    """Map what the pipeline actually knows onto state-machine inputs.

    A risk hard veto is **not** treated as structural failure.  Vetoes cover
    data problems too - a source conflict or diverged intraday feed means the
    evidence is untrustworthy, not that the price structure broke.  Calling
    that a structural exit would sell a position because two feeds disagreed,
    so vetoes land on ``risk_combination`` (stop adding) while only real
    structural damage forces an exit.
    """
    stage = candidate.get("structure_stage")
    hard_veto = bool(getattr(assessment, "hard_veto", False))
    ma20_or_platform_broken = bool(
        candidate.get("ma20_break") is True
        or candidate.get("platform_neckline_break") is True
    )
    return PositionStateInput(
        role=role,
        holding_horizon=holding_horizon,
        structure_invalidated=(
            stage == "breakdown"
            or candidate.get("structure_damage") is True
            or candidate.get("invalidation_breached") is True
        ),
        thesis_falsified=candidate.get("hard_invalidation") is True,
        ma20_or_platform_broken=ma20_or_platform_broken,
        # "Holding" means damaged but not confirmed lost.
        ma20_or_platform_holding=(
            ma20_or_platform_broken
            and candidate.get("ma20_reclaim_failure") is not True
        ),
        sector_retreating=candidate.get("sector_retreat") is True,
        risk_combination_active=hard_veto,
        ma5_broken=_ma5_broken(candidate),
        intraday_confirmed=_intraday_confirmed(candidate),
    )


def _ma5_broken(candidate: Mapping[str, Any]) -> bool:
    """Whether price sits below its MA5.

    This is a *state*, not an event: the machine asks "is the short term
    damaged", and "price ended the session under the MA5" answers that without
    needing yesterday's close as well.  Labelling it an event would need a
    previous-session comparison the candidate does not carry, and inventing one
    would be worse than defining the field honestly.

    Both inputs have to be present and numeric.  A missing MA5 is unknown, and
    unknown must not read as "not broken" - the machine treats a missing input
    as its least severe state, which is only correct if we genuinely do not
    know.
    """
    close = candidate.get("current_price")
    ma5 = candidate.get("ma5")
    if not _is_number(close) or not _is_number(ma5):
        return False
    return float(close) < float(ma5)


def _intraday_confirmed(candidate: Mapping[str, Any]) -> bool:
    """Whether the intraday tape says the position is holding up.

    Read from ``last_above_vwap``: price back above the session's VWAP is the
    positive intraday evidence the signal input actually carries.  Only a
    literal ``True`` counts - absence is not confirmation, and treating a
    missing flag as confirmed would fire the re-entry branch on no evidence.
    """
    return candidate.get("last_above_vwap") is True


def _is_number(value: object) -> TypeGuard[int | float]:
    """A real number: ``bool`` is excluded because it is an ``int`` in Python.

    Declared as a ``TypeGuard`` so the caller's ``close`` is narrowed after the
    check instead of staying ``Any | None``.
    """
    return not isinstance(value, bool) and isinstance(value, (int, float))


def constrain_action_by_state(
    action: ActionType,
    state: str,
) -> tuple[ActionType, str | None, tuple[str, ...]]:
    """Let the state machine only ever tighten an action.

    The machine never proposes an action of its own; it constrains one that
    setup, risk and conflict resolution already produced.

    The classification is returned alongside because ``ActionPlan`` enforces
    that the two agree (``confirmed_entry`` may not emit ``hold``, and so on).
    Moving an action without moving its classification would trip that check,
    so every branch below names a pair that the contract actually allows.
    ``None`` means "leave the existing classification alone".
    """
    if state == EXITED:
        # Structural failure outranks everything: no narrative and no setup
        # verdict may keep a broken position open.
        if action not in (ActionType.EXIT, ActionType.NO_ACTION):
            return (
                ActionType.EXIT,
                Classification.REJECT.value,
                ("position_state_exited",),
            )
        return action, None, ()

    if state == TEMPORARY_EXIT:
        # Hand back the mobile part.  Both T kinds are included: a positive T
        # opens the buy leg, and an inverse T plans to buy back, neither of
        # which belongs on a position that is being lightened.
        if action in (
            ActionType.HOLD,
            ActionType.OPEN,
            ActionType.ADD,
            ActionType.POSITIVE_T,
            ActionType.INVERSE_T,
        ):
            return (
                ActionType.REDUCE,
                Classification.TEMPORARY_EXIT_WATCH.value,
                ("position_state_temporary_exit",),
            )
        return action, None, ()

    if state == MA5_BREAK_WATCH:
        # A core long lot keeps its exposure through short-term damage.  This
        # is the guard that used to be dead code because the horizon value it
        # compared never matched what lots carry.
        if action in (ActionType.REDUCE, ActionType.EXIT) or action in _ENTRY_ACTIONS:
            return (
                ActionType.HOLD,
                Classification.HOLD_MANAGE.value,
                ("position_state_core_ma5_watch",),
            )
        return action, None, ()

    if state in _NO_NEW_ENTRY_STATES and action in _ENTRY_ACTIONS:
        return (
            ActionType.HOLD,
            Classification.HOLD_MANAGE.value,
            ("position_state_no_new_entry",),
        )

    if state == HOLDING and action in (ActionType.OPEN, ActionType.ADD):
        # hold_manage is not permission to chase.  A T is left alone: managing
        # a position with one is what hold_manage is for.
        return (
            ActionType.HOLD,
            Classification.HOLD_MANAGE.value,
            ("position_state_holding_no_new_entry",),
        )

    return action, None, ()


class PositionGateResult:
    """What the gate decided about one held position."""

    __slots__ = (
        "action",
        "classification",
        "previous_state_known",
        "reason_codes",
        "state",
        "transition",
    )

    def __init__(
        self,
        *,
        action: ActionType,
        state: str,
        transition: Any,
        reason_codes: tuple[str, ...],
        classification: str | None = None,
        previous_state_known: bool = False,
    ) -> None:
        self.action = action
        self.state = state
        self.transition = transition
        self.reason_codes = reason_codes
        # None means the caller keeps the classification it already has.
        self.classification = classification
        # False when the gate had to assume the previous state because no
        # persisted history was supplied.
        self.previous_state_known = previous_state_known

    @property
    def constrained(self) -> bool:
        return bool(self.reason_codes)


def gate_position_action(
    *,
    action: ActionType,
    position: Position,
    candidate: Mapping[str, Any],
    assessment: Any,
    trade_date: str,
    fallback_role: str = "trading",
    previous_state: str | None = None,
) -> PositionGateResult:
    """Run one held position through the state machine and constrain ``action``.

    ``previous_state`` is the state the position was left in.  Nothing persists
    it yet, so callers normally leave it unset and the machine starts from
    ``ESTABLISHED``.  Two consequences are worth stating plainly, because both
    are reachability limits rather than details:

    - ``transition.previous`` is then an assumption, not a record.  The result
      reports ``previous_state_known=False`` so nobody reads it as history.
    - ``REENTRY`` needs the position to already be in ``TEMPORARY_EXIT`` or
      ``REENTRY``, so the re-entry branch cannot fire without a persisted
      previous state.  Threading one through is what would make it reachable.
    """
    role = held_role(position, default=fallback_role)
    horizon = held_horizon(position, default="swing_position")
    transition = next_position_state(
        previous_state if previous_state is not None else ESTABLISHED,
        build_state_input(
            candidate,
            assessment=assessment,
            role=role,
            holding_horizon=horizon,
        ),
        trade_date=trade_date,
        lot_references=tuple(lot.lot_id for lot in position.lots),
    )
    constrained_action, classification, reason_codes = constrain_action_by_state(
        action, transition.current
    )
    return PositionGateResult(
        action=constrained_action,
        state=transition.current,
        transition=transition,
        reason_codes=reason_codes,
        classification=classification,
        previous_state_known=previous_state is not None,
    )
