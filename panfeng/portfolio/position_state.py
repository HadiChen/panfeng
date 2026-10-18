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
from datetime import datetime, timezone
import hashlib
from typing import Any, Sequence

from panfeng.contracts import canonical_holding_horizon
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
    # P0-2: the "long_position" spelling is normalised through the single
    # contracts alias map instead of a local frozenset carrying an
    # out-of-vocabulary value.
    horizon = evidence_input.holding_horizon
    core_long = (
        role == canonical_position_role("core")
        and isinstance(horizon, str)
        and canonical_holding_horizon(horizon) == "cycle_position"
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


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
#
# The machine is pure: (previous state, evidence) -> next state.  Persisting
# the result is what makes ``previous`` a record rather than a constant, and
# what makes states that depend on history - ``reentry`` above all - reachable.


def latest_state(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
) -> str | None:
    """The state most recently recorded for a position, or ``None``.

    ``None`` means "no history", which is different from "we know it is
    ``established``": the first run on a position has no previous state at all,
    and inventing one is what the persistence is here to stop.
    """
    row = connection.execute(
        """SELECT state FROM position_state_history
           WHERE account_id = ? AND symbol = ?
           ORDER BY trade_date DESC, recorded_at DESC, record_id DESC
           LIMIT 1""",
        [account_id, symbol],
    ).fetchone()
    return None if row is None else str(row[0])


def record_state(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
    transition: StateTransition,
    recorded_at: datetime | None = None,
) -> str:
    """Append a transition to the position's history and return its record id.

    Append-only: the previous row is never rewritten, so a position's state
    history is the sequence of rows rather than the latest value of a mutable
    field.
    """
    if not isinstance(account_id, str) or not account_id.strip():
        raise ValueError("account_id must be a non-empty string")
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("symbol must be a non-empty string")
    if not isinstance(transition, StateTransition):
        raise ValueError("transition must be a StateTransition")
    stamp = recorded_at or datetime.now(timezone.utc)
    if stamp.tzinfo is None or stamp.utcoffset() is None:
        raise ValueError("recorded_at must be timezone-aware")

    record_id = hashlib.sha256(
        "|".join(
            (
                account_id,
                symbol,
                transition.trade_date,
                transition.previous,
                transition.current,
                stamp.astimezone(timezone.utc).isoformat(),
            )
        ).encode("utf-8")
    ).hexdigest()
    connection.execute(
        """INSERT OR IGNORE INTO position_state_history
        (record_id, account_id, symbol, state, previous_state, trade_date,
         trigger_facts, evidence_refs, lot_references, recorded_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [
            record_id,
            account_id,
            symbol,
            transition.current,
            transition.previous,
            transition.trade_date,
            ",".join(transition.trigger_facts),
            ",".join(transition.evidence),
            ",".join(transition.lot_references),
            stamp,
        ],
    )
    return record_id


def state_history(
    connection: Any,
    *,
    account_id: str,
    symbol: str,
) -> tuple[dict[str, object], ...]:
    """Every recorded transition for a position, oldest first."""
    rows = connection.execute(
        """SELECT record_id, state, previous_state, CAST(trade_date AS VARCHAR),
                  trigger_facts, evidence_refs, lot_references,
                  CAST(recorded_at AS VARCHAR)
           FROM position_state_history
           WHERE account_id = ? AND symbol = ?
           ORDER BY trade_date, recorded_at, record_id""",
        [account_id, symbol],
    ).fetchall()
    return tuple(
        {
            "record_id": row[0],
            "state": row[1],
            "previous_state": row[2],
            "trade_date": row[3],
            "trigger_facts": row[4].split(",") if row[4] else [],
            "evidence_refs": row[5].split(",") if row[5] else [],
            "lot_references": row[6].split(",") if row[6] else [],
            "recorded_at": row[7],
        }
        for row in rows
    )
