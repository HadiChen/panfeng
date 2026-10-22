"""The P1-3 position state machine, wired into the v2 production chain.

``tests/test_p1_position_and_t_chain.py`` proves the machine is correct against
a real ledger.  This file proves the v2 chain actually *uses* it -- which it
did not, before this batch: ``next_position_state`` had no production caller at
all.

The gate only ever tightens, so each test here asserts the direction of the
change, not just that something changed.  A mapping gap must degrade to the
existing decision rather than to a surprise trade.

Reachability note: the pipeline has no field carrying an MA5 break, so
``ma5_broken`` is deliberately left unmapped and ``TEMPORARY_EXIT`` /
``MA5_BREAK_WATCH`` are not reachable from the chain today.  That is a stated
limit, not an oversight -- see
``docs/v2/implementation-plan/end-to-end/evidence/batch-12-position-state-in-chain/README.md``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.position_gate import (
    constrain_action_by_state,
    gate_position_action,
)
from panfeng.contracts import ActionType

import pytest


TZ = timezone.utc
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)
TRADE_DATE = "2026-09-22"
SYMBOL = "600000.SH"


def ts(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=TZ)


def _calendar():
    from panfeng.data.time_context import TradingCalendar

    return TradingCalendar(
        {
            "2026-09-21": ("close",),
            "2026-09-22": ("preopen", "intraday", "close"),
            "2026-09-23": ("preopen", "intraday", "close"),
        }
    )


def _buy(
    tx_id: str,
    *,
    day: int = 21,
    role: str = "trading",
    strategy_id: str = "swing_trade",
    horizon: str = "swing_position",
    quantity: int = 300,
    price: str = "10",
) -> PortfolioTransaction:
    return PortfolioTransaction(
        transaction_id=tx_id,
        symbol=SYMBOL,
        side="buy",
        quantity=quantity,
        price=Decimal(price),
        executed_at=ts(day, 10),
        role=role,
        strategy_id=strategy_id,
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon=horizon,
        source_action_id=None,
        fee=Decimal("0"),
    )


def ledger_with(*transactions: PortfolioTransaction) -> LotLedger:
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    for tx in transactions:
        ledger.record(tx)
    return ledger


def snapshot_with(*transactions: PortfolioTransaction):
    return ledger_with(*transactions).snapshot_at(datetime(2026, 9, 22, 14, tzinfo=TZ))


def gate() -> SourceGate:
    return SourceGate(
        gate_id="source-gate:2026-09-22",
        status=EvidenceStatus.AVAILABLE,
        reason="required sources are available",
        evidence_refs=("fact:2026-09-22",),
    )


def candidate(**overrides: Any) -> dict[str, Any]:
    """A candidate with complete levels so budget/execution can proceed."""
    base: dict[str, Any] = {
        "candidate_id": f"{SYMBOL}:test",
        "code": SYMBOL,
        "structure_stage": "trend_extension",
        "setup_type": "breakout_follow",
        "setup_status": "signal",
        "classification": "confirmed_entry",
        "action_type": "open",
        "entry_band": [10.0, 10.5],
        "pressure": 11.5,
        "invalidation": 9.0,
        "current_price": 10.0,
        "role": "trading",
        "strategy_id": "breakout_follow",
        "evidence_refs": ["evidence:test"],
        "has_position": False,
    }
    base.update(overrides)
    return base


def run_with_position(
    tmp_path: Path,
    *,
    snapshot,
    cand: dict[str, Any],
) -> dict[str, Any]:
    result = run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-position-gate",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "a" * 64,
        source_gate=gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: (cand,),
        portfolio_snapshot=snapshot,
        budget_context=BudgetContext(
            as_of=GENERATED_AT, available_cash=snapshot.cash_balance
        ),
        budget_policy=BudgetPolicy(
            symbol_cap=Decimal("50000"),
            strategy_cap=Decimal("50000"),
            sector_cap=Decimal("50000"),
            correlation_cap=Decimal("50000"),
            hard_risk_cash_reserve=Decimal("1000"),
        ),
    )
    return result.bundle.to_dict()["payload"]


# --------------------------------------------------------------------------- #
# The gate is actually called (the gap this batch closes)
# --------------------------------------------------------------------------- #


def test_position_state_is_recorded_for_a_held_position(tmp_path: Path) -> None:
    """A held symbol carries a ``position_state``; a flat one does not.

    Before this batch the machine had no production caller at all, so this
    field did not exist anywhere in the report.
    """
    snapshot = snapshot_with(_buy("tx-base"))
    payload = run_with_position(tmp_path, snapshot=snapshot, cand=candidate())

    assert payload["strategy_candidates"][0]["position_state"] == "holding"


def test_position_state_is_none_without_a_position(tmp_path: Path) -> None:
    """The machine governs holdings; with nothing held it stays out of the way."""
    payload = run_with_position(tmp_path, snapshot=snapshot_with(), cand=candidate())
    assert "position_state" not in payload["strategy_candidates"][0]


# --------------------------------------------------------------------------- #
# Tightening, never loosening
# --------------------------------------------------------------------------- #


def test_structural_breakdown_forces_an_exit(tmp_path: Path) -> None:
    """A breakdown structure on a held position overrides a hold/add verdict."""
    snapshot = snapshot_with(_buy("tx-base"))
    payload = run_with_position(
        tmp_path,
        snapshot=snapshot,
        cand=candidate(structure_stage="breakdown", action_type="hold"),
    )
    assert payload["strategy_candidates"][0]["position_state"] == "exited"
    action = payload["position_actions"][0]
    assert action["action_type"] == "exit"
    assert "position_state_exited" in action["reason_codes"]


def test_a_data_problem_veto_stops_adding_without_forcing_an_exit(
    tmp_path: Path,
) -> None:
    """A source conflict is untrustworthy evidence, not a broken structure.

    Selling because two feeds disagreed would be the worst possible reading of
    a data problem, so the veto lands on ``risk_combination`` - stop adding -
    and does not force an exit.
    """
    snapshot = snapshot_with(_buy("tx-base"))
    payload = run_with_position(
        tmp_path,
        snapshot=snapshot,
        cand=candidate(source_conflict=True, action_type="open"),
    )
    assert payload["strategy_candidates"][0]["position_state"] == "risk_combination"
    # The risk layer already vetoed this to no_action; the gate must not
    # promote it back to a hold - that would be loosening, not tightening.
    action = payload["position_actions"][0]
    assert action["action_type"] == "no_action"


def test_real_structural_damage_forces_an_exit(tmp_path: Path) -> None:
    """Structural damage - not a data problem - is what forces the exit."""
    snapshot = snapshot_with(_buy("tx-base"))
    payload = run_with_position(
        tmp_path,
        snapshot=snapshot,
        cand=candidate(structure_damage=True, action_type="hold"),
    )
    assert payload["strategy_candidates"][0]["position_state"] == "exited"
    action = payload["position_actions"][0]
    assert action["action_type"] == "exit"
    assert "position_state_exited" in action["reason_codes"]


def test_holding_does_not_permit_chasing_new_size(tmp_path: Path) -> None:
    """hold_manage is not permission to open: an open on a held symbol is held.

    This is the P1-3 rule that ``hold_manage`` only manages what is already
    there, applied inside the chain rather than only in the machine's tests.
    """
    snapshot = snapshot_with(_buy("tx-base"))
    payload = run_with_position(
        tmp_path, snapshot=snapshot, cand=candidate(action_type="open")
    )
    assert payload["strategy_candidates"][0]["position_state"] == "holding"
    action = payload["position_actions"][0]
    assert action["action_type"] == "hold"
    assert "position_state_holding_no_new_entry" in action["reason_codes"]


def test_ma20_platform_support_blocks_new_entry(tmp_path: Path) -> None:
    """Damaged-but-supporting: the position is managed, not added to."""
    snapshot = snapshot_with(_buy("tx-base"))
    payload = run_with_position(
        tmp_path,
        snapshot=snapshot,
        cand=candidate(ma20_break=True, action_type="open"),
    )
    assert (
        payload["strategy_candidates"][0]["position_state"] == "ma20_platform_support"
    )
    action = payload["position_actions"][0]
    assert action["action_type"] == "hold"
    assert "position_state_no_new_entry" in action["reason_codes"]


# --------------------------------------------------------------------------- #
# Gate unit behaviour: only tightening
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "state,action,expected",
    [
        ("exited", ActionType.HOLD, ActionType.EXIT),
        ("exited", ActionType.ADD, ActionType.EXIT),
        ("exited", ActionType.OPEN, ActionType.EXIT),
        ("exited", ActionType.REDUCE, ActionType.EXIT),
        ("exited", ActionType.EXIT, ActionType.EXIT),  # already leaving: unchanged
        ("exited", ActionType.NO_ACTION, ActionType.NO_ACTION),
        # Temporary exit: hold/add/open become a reduce.
        ("temporary_exit", ActionType.HOLD, ActionType.REDUCE),
        ("temporary_exit", ActionType.OPEN, ActionType.REDUCE),
        ("temporary_exit", ActionType.REDUCE, ActionType.REDUCE),
        ("temporary_exit", ActionType.EXIT, ActionType.EXIT),  # not loosened
        # Core watching: never cut the core, never add either.
        ("ma5_break_watch", ActionType.REDUCE, ActionType.HOLD),
        ("ma5_break_watch", ActionType.EXIT, ActionType.HOLD),
        ("ma5_break_watch", ActionType.OPEN, ActionType.HOLD),
        ("ma5_break_watch", ActionType.HOLD, ActionType.HOLD),
        # Holding: no chasing.
        ("holding", ActionType.OPEN, ActionType.HOLD),
        ("holding", ActionType.ADD, ActionType.HOLD),
        ("holding", ActionType.HOLD, ActionType.HOLD),
        ("holding", ActionType.REDUCE, ActionType.REDUCE),  # managing is allowed
        ("holding", ActionType.EXIT, ActionType.EXIT),
        # A positive T's first leg buys, so it counts as new exposure.
        # A healthy position manages itself with either T - that is what
        # hold_manage is for.
        ("holding", ActionType.POSITIVE_T, ActionType.POSITIVE_T),
        ("holding", ActionType.INVERSE_T, ActionType.INVERSE_T),
        # A position that may not take new exposure may not open a buy leg,
        # but may still sell first.
        ("ma20_platform_support", ActionType.POSITIVE_T, ActionType.HOLD),
        ("ma20_platform_support", ActionType.INVERSE_T, ActionType.INVERSE_T),
        ("risk_combination", ActionType.POSITIVE_T, ActionType.HOLD),
        ("ma5_break_watch", ActionType.POSITIVE_T, ActionType.HOLD),
        # Being lightened means no buying back either.
        ("temporary_exit", ActionType.INVERSE_T, ActionType.REDUCE),
        ("temporary_exit", ActionType.POSITIVE_T, ActionType.REDUCE),
    ],
)
def test_the_gate_only_ever_tightens(state, action, expected) -> None:
    constrained, _classification, _reasons = constrain_action_by_state(action, state)
    assert constrained is expected


def test_the_gate_never_allows_an_entry_the_machine_forbids() -> None:
    """One-way consistency between ``allows_new_entry`` and the gate.

    The two answer different questions - the machine's set is a floor, the gate
    may be stricter - but the dangerous direction is fixed: a state the machine
    calls closed must never come out of the gate still opening.  This caught a
    real split when ``ma5_break_watch`` and ``ma20_platform_support`` were in
    the gate's set but not the machine's.
    """
    from panfeng.portfolio.position_state import _ALL_STATES, allows_new_entry

    for state in _ALL_STATES:
        if allows_new_entry(state):
            continue
        constrained, _classification, reasons = constrain_action_by_state(
            ActionType.OPEN, state
        )
        assert constrained is not ActionType.OPEN, (
            f"{state} forbids new entries but the gate left an open in place"
        )
        assert reasons


def test_an_unknown_state_leaves_the_action_alone() -> None:
    """A state the gate does not recognise must not become a decision."""
    constrained, classification, reasons = constrain_action_by_state(
        ActionType.REDUCE, "whatever"
    )
    assert constrained is ActionType.REDUCE
    assert classification is None
    assert reasons == ()


@pytest.mark.parametrize(
    "state,action",
    [
        ("exited", ActionType.HOLD),
        ("temporary_exit", ActionType.HOLD),
        ("ma5_break_watch", ActionType.OPEN),
        ("holding", ActionType.OPEN),
    ],
)
def test_a_tightened_action_carries_a_classification_that_allows_it(
    state, action
) -> None:
    """``ActionPlan`` rejects an action its classification cannot emit.

    The gate therefore has to move both or the run dies with
    ``risk_resolution_failed`` instead of deciding anything.
    """
    from panfeng.contracts import _ALLOWED_ACTIONS, Classification

    constrained, classification, _ = constrain_action_by_state(action, state)
    assert classification is not None
    assert constrained in _ALLOWED_ACTIONS[Classification(classification)]


def test_the_gate_reads_role_off_the_lots_not_the_candidate() -> None:
    """A core lot is guarded even when the candidate declares itself trading.

    The candidate's ``role`` drives sellable/locked lookups and stays a
    fail-closed mismatch on purpose; the gate must still see the lot's own role
    or the core guard could never fire.
    """

    snapshot = snapshot_with(
        _buy(
            "tx-core",
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
        )
    )
    position = snapshot.position(SYMBOL)
    assert position is not None

    gated = gate_position_action(
        action=ActionType.REDUCE,
        position=position,
        candidate=candidate(role="trading"),
        assessment=None,
        trade_date=TRADE_DATE,
        fallback_role="trading",
    )
    # No structural damage, so the machine holds -- the point is that it read
    # core/cycle_position rather than the candidate's trading/swing.
    assert gated.state == "holding"
    assert gated.transition.trigger_facts == ()


def test_a_mixed_position_is_guarded_as_the_most_protected_role() -> None:
    """Core + trading lots in one symbol must not depend on lot ordering.

    Taking whichever lot came first meant a trading lot sorted first would drop
    the core guard entirely -- protection that depends on ordering is not
    protection.  With both present the position is treated as core, so
    short-term damage keeps it watched instead of cutting the core exposure.
    """
    snapshot = snapshot_with(
        _buy(
            "tx-trading",
            role="trading",
            strategy_id="swing_trade",
            horizon="swing_position",
        ),
        _buy(
            "tx-core",
            role="core",
            strategy_id="trend_core",
            horizon="cycle_position",
            price="12",
        ),
    )
    position = snapshot.position(SYMBOL)
    assert position is not None

    from panfeng.portfolio.position_gate import held_horizon, held_role

    assert held_role(position, default="trading") == "core_position"
    assert held_horizon(position, default="swing_position") == "cycle_position"


def test_a_position_with_only_trading_lots_is_still_trading() -> None:
    """The conservative read must not turn every position into a core one."""
    snapshot = snapshot_with(
        _buy("tx-trading", role="trading", strategy_id="swing_trade")
    )
    position = snapshot.position(SYMBOL)
    assert position is not None

    from panfeng.portfolio.position_gate import held_horizon, held_role

    assert held_role(position, default="trading") == "trading_position"
    assert held_horizon(position, default="swing_position") == "swing_position"


# --------------------------------------------------------------------------- #
# Honesty about what is not persisted
# --------------------------------------------------------------------------- #


def test_the_gate_reports_when_it_had_to_assume_the_previous_state() -> None:
    """``transition.previous`` is an assumption unless history was supplied.

    Nothing persists a position's state yet, so a consumer that reads
    ``previous`` as a record would be reading a constant.  The gate says which
    it is.
    """
    snapshot = snapshot_with(_buy("tx-base"))
    position = snapshot.position(SYMBOL)
    assert position is not None

    without_history = gate_position_action(
        action=ActionType.HOLD,
        position=position,
        candidate=candidate(),
        assessment=None,
        trade_date=TRADE_DATE,
    )
    assert without_history.previous_state_known is False
    assert without_history.transition.previous == "established"

    with_history = gate_position_action(
        action=ActionType.HOLD,
        position=position,
        candidate=candidate(),
        assessment=None,
        trade_date=TRADE_DATE,
        previous_state="temporary_exit",
    )
    assert with_history.previous_state_known is True
    assert with_history.transition.previous == "temporary_exit"


def test_reentry_is_not_reachable_from_the_chain_today() -> None:
    """Re-entry needs two things the chain does not have, so it cannot fire.

    The state machine only re-enters from ``temporary_exit`` or ``reentry``
    *and* with intraday confirmation.  Nothing persists a previous state, and
    the signal input carries no positive intraday confirmation (only negative
    evidence like ``vwap_lost``).  This test states that limit instead of
    leaving it to be discovered as a silent dead branch.

    The machine itself does support re-entry - that is covered in
    ``tests/test_position_state.py`` - so closing this gap is a matter of
    supplying the two inputs, not of changing the machine.
    """
    snapshot = snapshot_with(_buy("tx-base"))
    position = snapshot.position(SYMBOL)
    assert position is not None

    # No previous state, no confirmation.
    assert (
        gate_position_action(
            action=ActionType.HOLD,
            position=position,
            candidate=candidate(intraday_confirmed=True),
            assessment=None,
            trade_date=TRADE_DATE,
        ).state
        == "holding"
    )

    # A previous state alone is still not enough: the confirmation input is
    # never mapped, so the branch has nothing to fire on.
    assert (
        gate_position_action(
            action=ActionType.HOLD,
            position=position,
            candidate=candidate(intraday_confirmed=True),
            assessment=None,
            trade_date=TRADE_DATE,
            previous_state="temporary_exit",
        ).state
        == "holding"
    )

    # The machine does re-enter once both inputs are actually present.
    from panfeng.portfolio.position_state import (
        PositionStateInput,
        next_position_state,
    )

    assert (
        next_position_state(
            "temporary_exit",
            PositionStateInput(intraday_confirmed=True),
            trade_date=TRADE_DATE,
        ).current
        == "reentry"
    )
