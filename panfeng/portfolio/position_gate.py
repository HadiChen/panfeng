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

``structure_invalidated`` comes from ``structure_stage == "breakdown"`` (P0-5
defines breakdown as structural failure) or a risk hard veto.  ``ma5_broken``
is deliberately **not** mapped: no production field carries an MA5 break, and
deriving one from a slope would be a guess.  Missing evidence stays False,
which lands the machine on its least severe state.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from panfeng.contracts import ActionType, Classification
from panfeng.portfolio.ledger import Position, canonical_position_role

from .position_state import (
    ESTABLISHED,
    EXITED,
    HOLDING,
    MA20_PLATFORM_SUPPORT,
    MA5_BREAK_WATCH,
    REDUCE_MOBILE,
    RISK_COMBINATION,
    TEMPORARY_EXIT,
    PositionStateInput,
    next_position_state,
)


# States that forbid opening or adding: managing what is held is not the same
# as opening new exposure.  Damaged-but-supporting counts as managing, not as
# a fresh opportunity.
_NO_ENTRY_STATES = frozenset(
    {
        RISK_COMBINATION,
        REDUCE_MOBILE,
        TEMPORARY_EXIT,
        MA5_BREAK_WATCH,
        MA20_PLATFORM_SUPPORT,
        EXITED,
    }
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
    """
    for lot in position.lots:
        value = getattr(lot, "role", None)
        if isinstance(value, str) and value.strip():
            return canonical_position_role(value.strip())
    return canonical_position_role(default)


def held_horizon(position: Position, *, default: str) -> str:
    """The holding horizon a held position was bought under.

    Same simplification as the role read: the first lot wins.  A position can
    mix horizons and the machine needs one to decide whether short-term damage
    should cost the whole position.
    """
    for lot in position.lots:
        value = getattr(lot, "holding_horizon", None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return default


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
    )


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
        # Give up the mobile part rather than holding or adding to it.
        if action in (
            ActionType.HOLD,
            ActionType.OPEN,
            ActionType.ADD,
            ActionType.POSITIVE_T,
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
        if action in (
            ActionType.REDUCE,
            ActionType.EXIT,
            ActionType.OPEN,
            ActionType.ADD,
        ):
            return (
                ActionType.HOLD,
                Classification.HOLD_MANAGE.value,
                ("position_state_core_ma5_watch",),
            )
        return action, None, ()

    if state in _NO_ENTRY_STATES and action in (ActionType.OPEN, ActionType.ADD):
        return (
            ActionType.HOLD,
            Classification.HOLD_MANAGE.value,
            ("position_state_no_new_entry",),
        )

    if state == HOLDING and action in (ActionType.OPEN, ActionType.ADD):
        # hold_manage is not permission to chase.
        return (
            ActionType.HOLD,
            Classification.HOLD_MANAGE.value,
            ("position_state_holding_no_new_entry",),
        )

    return action, None, ()


class PositionGateResult:
    """What the gate decided about one held position."""

    __slots__ = ("action", "classification", "reason_codes", "state", "transition")

    def __init__(
        self,
        *,
        action: ActionType,
        state: str,
        transition: Any,
        reason_codes: tuple[str, ...],
        classification: str | None = None,
    ) -> None:
        self.action = action
        self.state = state
        self.transition = transition
        self.reason_codes = reason_codes
        # None means the caller keeps the classification it already has.
        self.classification = classification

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
) -> PositionGateResult:
    """Run one held position through the state machine and constrain ``action``.

    Returns the (possibly unchanged) action, the state reached, the recorded
    transition, and reason codes describing any tightening that happened.
    """
    role = held_role(position, default=fallback_role)
    horizon = held_horizon(position, default="swing_position")
    transition = next_position_state(
        ESTABLISHED,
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
    )
