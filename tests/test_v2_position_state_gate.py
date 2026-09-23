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
        # Exited: anything but exit/no_action becomes an exit.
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
    ],
)
def test_the_gate_only_ever_tightens(state, action, expected) -> None:
    constrained, _classification, _reasons = constrain_action_by_state(action, state)
    assert constrained is expected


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
