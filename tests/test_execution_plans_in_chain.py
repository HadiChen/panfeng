"""P1-5: one execution-plan producer, and per-symbol plans in the report.

Until this batch the report's execution-plan block was built twice.  The pinned
``project_execution_plan`` contract existed and validated everything - but only
tests called it.  Production rebuilt the block by hand from the serialized
action dict one level up, which is a second, lossy producer: it carried no
validation and dropped the pressure, invalidation, size and quantity fields the
contract defines.  Two producers for one plan is how they drift apart.

The report now also carries one plan per symbol instead of only the run's
headline, so the per-symbol detail is no longer something a reader has to infer
from the action dict.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from panfeng.contracts import ActionType
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.reports.execution_plan import project_execution_plan
from tests.test_entry_levels_in_chain import (
    GENERATED_AT,
    SYMBOL,
    _action_plan,
    candidate,
    run_chain,
)


TZ = timezone(timedelta(hours=8))


# --------------------------------------------------------------------------- #
# The contract's own derivation
# --------------------------------------------------------------------------- #


_CLASS_FOR_ACTION = {
    # ``confirmed_entry`` is the only classification that may open or add;
    # ``hold_manage`` may reduce and run both T legs; ``exit`` belongs to the
    # watch/reject classifications.
    "open": "confirmed_entry",
    "add": "confirmed_entry",
    "positive_t": "hold_manage",
    "inverse_t": "hold_manage",
    "reduce": "hold_manage",
    "exit": "temporary_exit_watch",
    "hold": "hold_manage",
    "temporary_exit_watch": "temporary_exit_watch",
    "no_action": "watch_only",
}


def _plan_side(action: str) -> str:
    from panfeng.contracts import Classification

    buy = action in {"open", "add", "positive_t"}
    plan = _action_plan(
        action_type=ActionType(action),
        classification=Classification(_CLASS_FOR_ACTION[action]),
        entry_band=(9.9, 10.2) if buy else None,
        pressure=11.0 if buy else None,
        invalidation=9.0 if buy else None,
    )
    return project_execution_plan(
        plan,
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
    ).order_side


def test_the_order_side_follows_the_action() -> None:
    """A T action contains a buy leg even though it reads like managing a holding."""
    assert _plan_side("open") == "buy"
    assert _plan_side("add") == "buy"
    assert _plan_side("positive_t") == "buy"
    assert _plan_side("reduce") == "sell"
    assert _plan_side("exit") == "sell"
    assert _plan_side("inverse_t") == "sell"
    # Managing a holding and declining to act place no order at all.
    assert _plan_side("hold") == "none"
    assert _plan_side("no_action") == "none"
    assert _plan_side("temporary_exit_watch") == "none"


def test_a_plan_without_levels_is_not_executable_even_when_the_action_is() -> None:
    """The contract's own guard, not the action's, decides the plan."""
    plan = _action_plan(action_type=ActionType.OPEN)

    execution = project_execution_plan(
        plan,
        size=100,
        intraday_evidence_status="available",
        next_day_plan="flat_open",
    )

    assert execution.executable is False
    assert "required_action_levels_missing" in execution.reason_codes


# --------------------------------------------------------------------------- #
# In the chain
# --------------------------------------------------------------------------- #


def test_a_buy_plan_carries_the_full_level_set(tmp_path: Path) -> None:
    """The fields the hand-rolled producer dropped are all there now.

    ``desired_quantity`` is what the budget sizes from; without it the budget
    refuses with ``desired_quantity_missing`` and the size is honestly 0.
    """
    payload = run_chain(tmp_path, cand=candidate(desired_quantity=500))

    plans = payload["execution_plans"]
    assert len(plans) == 1
    body = plans[0]["plan"]
    assert plans[0]["symbol"] == SYMBOL

    assert body["action_type"] == "open"
    assert body["order_side"] == "buy"
    # Levels and quantities the old envelope never carried.
    assert body["pressure"] == 11.0
    assert body["invalidation"] == 9.0
    assert body["entry_band"] == [9.9, 10.2]
    assert body["size"] == 500
    assert body["sellable_quantity"] == 0
    assert body["locked_quantity"] == 0
    assert body["intraday_evidence_status"] == "available"


def test_the_envelope_is_projected_not_rebuilt(tmp_path: Path) -> None:
    """The run's headline comes from the same contract, so it carries them too."""
    payload = run_chain(tmp_path, cand=candidate(desired_quantity=500))

    envelope = payload["execution_plan"]
    plan = payload["execution_plans"][0]["plan"]
    assert envelope["action_type"] == "open"
    assert envelope["order_side"] == "buy"
    assert envelope["pressure"] == 11.0
    assert envelope["invalidation"] == 9.0
    assert envelope["size"] == plan["size"]
    # The envelope says what the contract said - not something slightly kinder.
    assert envelope["executable"] is (
        plan["executable"] and payload["data_integrity"]["status"] == "ready"
    )


def test_a_blocked_action_is_not_reported_as_executable(tmp_path: Path) -> None:
    """The old envelope called a blocked plan executable.

    It keyed ``executable`` off the run status alone, so a plan carrying
    ``portfolio_resolution_pending`` was reported as executable while the action
    it was derived from said the opposite - a reason code and an executable
    flag contradicting each other in the same block.
    """
    payload = run_chain(tmp_path, cand=candidate(desired_quantity=500))

    action = payload["position_actions"][0]
    envelope = payload["execution_plan"]
    assert action["executable"] is False
    assert action["reason_codes"]
    assert envelope["executable"] is False
    # The reasons still travel with the envelope, so the refusal is auditable.
    assert envelope["reason_codes"]


def test_the_three_scenarios_still_reach_the_t1_block(tmp_path: Path) -> None:
    """Moving producers must not lose the per-opening detail."""
    payload = run_chain(tmp_path, cand=candidate())

    t1 = payload["t1_plan"]
    assert set(t1) == {"high_open", "flat_open", "low_open"}
    for kind in ("high_open", "flat_open", "low_open"):
        for field in ("trigger", "wait", "cancel", "invalidation", "becomes_sellable"):
            assert t1[kind][field], f"{kind}.{field} must be non-empty"

    assert set(payload["execution_plan"]["next_day_scenarios"]) == {
        "high_open",
        "flat_open",
        "low_open",
    }


def _held_snapshot() -> Any:
    """A flat account holding 500 sellable shares of the tested symbol."""
    held = PortfolioTransaction(
        transaction_id="tx-held",
        symbol=SYMBOL,
        side="buy",
        quantity=500,
        price=Decimal("9"),
        executed_at=datetime(2026, 9, 21, 10, 0, tzinfo=TZ),
        role="trading",
        strategy_id="trend_reclaim_vwap",
        reconciliation_source="broker_import",
        account_id="paper-account-001",
        holding_horizon="swing_position",
        source_action_id=None,
        fee=Decimal("0"),
    )
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=None)
    ledger.record(held)
    return ledger.snapshot_at(GENERATED_AT)


def test_a_sell_plan_reports_the_sell_side(tmp_path: Path) -> None:
    """A held symbol asked to reduce projects a sell-side plan."""
    payload = run_chain(
        tmp_path,
        cand=candidate(
            action_type="reduce",
            classification="hold_manage",
            current_price=10.0,
        ),
        snapshot=_held_snapshot(),
    )

    plan = payload["execution_plans"][0]["plan"]
    assert plan["action_type"] == "reduce"
    assert plan["order_side"] == "sell"
    assert plan["sellable_quantity"] == 500
    assert plan["size"] <= 500


def test_a_blocked_plan_is_not_executable_in_the_report(tmp_path: Path) -> None:
    """The contract's own refusals reach the report, not just the action.

    ``chase_forbidden`` is the refusal that matters here — the price is above
    the level the plan forbids chasing above.  ``missed_low_risk_entry`` is
    only a label and must not be mistaken for one.
    """
    payload = run_chain(
        tmp_path,
        cand=candidate(no_chase=True, current_price=11.5, chase_forbidden_above=10.2),
    )

    plan = payload["execution_plans"][0]["plan"]
    assert plan["executable"] is False
    assert "chase_forbidden" in plan["reason_codes"]
    assert payload["execution_plan"]["executable"] is False


def test_a_size_of_zero_is_reported_as_such(tmp_path: Path) -> None:
    """A plan the budget refused projects size 0 and says so."""
    payload = run_chain(
        tmp_path,
        cand=candidate(entry_band=None, pressure=None, invalidation=None),
    )

    plan = payload["execution_plans"][0]["plan"]
    assert plan["size"] == 0
    assert plan["executable"] is False
    assert "required_action_levels_missing" in plan["reason_codes"]


def test_every_position_action_has_a_projected_plan(tmp_path: Path) -> None:
    """One plan per action: nothing is left to be inferred from the dict."""
    payload = run_chain(tmp_path, cand=candidate(desired_quantity=500))

    assert len(payload["execution_plans"]) == len(payload["position_actions"])


@pytest.mark.parametrize(
    "action,side",
    [
        ("open", "buy"),
        ("reduce", "sell"),
        ("hold", "none"),
    ],
)
def test_the_reported_side_matches_the_action(
    tmp_path: Path, action: str, side: str
) -> None:
    classification = {
        "open": "confirmed_entry",
        "reduce": "hold_manage",
        "hold": "hold_manage",
    }[action]
    payload = run_chain(
        tmp_path,
        cand=candidate(
            action_type=action,
            classification=classification,
            current_price=10.0,
        ),
        snapshot=_held_snapshot() if action != "open" else None,
    )

    assert payload["execution_plans"][0]["plan"]["order_side"] == side
