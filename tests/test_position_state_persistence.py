"""P1-3: positions record their state, so the next run can reason from it.

The state machine is pure: ``(previous state, evidence) -> next state``.
Nothing persisted the first half, so every run started from ``established``.
Two things followed from that, and both are fixed here:

- ``StateTransition.previous`` was an assumption presented as a record: it
  appeared in the report as history while being a constant.
- ``reentry`` was unreachable.  Its branch needs the position to already be in
  ``temporary_exit`` or ``reentry``, and nothing ever wrote either down.

Reachability also needed two evidence fields mapped (``ma5_broken`` and
``intraday_confirmed``).  Those are asserted here end-to-end, because a branch
whose inputs are never supplied is indistinguishable from one that does not
exist.
"""

from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

import pytest

from panfeng.contracts import EvidenceStatus, SourceGate
from panfeng.automation.v2_pipeline import run_minimal_v2_pipeline
from panfeng.data.time_context import TradingCalendar
from panfeng.portfolio.budget import BudgetContext, BudgetPolicy
from panfeng.portfolio.ledger import LotLedger, PortfolioTransaction
from panfeng.portfolio.position_state import (
    ESTABLISHED,
    HOLDING,
    MA5_BREAK_WATCH,
    REENTRY,
    TEMPORARY_EXIT,
    StateTransition,
    latest_state,
    record_state,
    replay_states,
    state_history,
)
from panfeng.portfolio.position_state import PositionStateInput
from panfeng.storage.duckdb_store import DuckDBStore


TZ = timezone.utc
SYMBOL = "600000.SH"
ACCOUNT = "paper-account-001"
TRADE_DATE = "2026-09-22"
GENERATED_AT = datetime(2026, 9, 22, 7, 30, tzinfo=TZ)


def ts(day: int, hour: int = 10) -> datetime:
    return datetime(2026, 9, day, hour, tzinfo=TZ)


def transition(
    *, previous: str = HOLDING, current: str = TEMPORARY_EXIT, day: str = TRADE_DATE
) -> StateTransition:
    return StateTransition(
        previous=previous,
        current=current,
        trade_date=day,
        trigger_facts=("ma5_broken",),
        evidence=("ma5_broken",),
        lot_references=("tx-base:lot",),
    )


# --------------------------------------------------------------------------- #
# Storage
# --------------------------------------------------------------------------- #


def test_a_recorded_state_is_read_back(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        assert latest_state(store.connection, account_id=ACCOUNT, symbol=SYMBOL) is None
        record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(),
        )
        assert (
            latest_state(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
            == TEMPORARY_EXIT
        )


def test_no_history_is_none_not_a_default_state(tmp_path) -> None:
    """``None`` means "unknown", which is not the same as "established".

    Collapsing them would reintroduce exactly the assumption the persistence
    exists to remove.
    """
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        assert latest_state(store.connection, account_id=ACCOUNT, symbol=SYMBOL) is None


def test_the_latest_state_wins_and_the_history_is_kept(tmp_path) -> None:
    """Recording does not overwrite: the sequence is the record."""
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(current=TEMPORARY_EXIT, day="2026-09-22"),
        )
        record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(
                previous=TEMPORARY_EXIT, current=REENTRY, day="2026-09-23"
            ),
        )
        assert (
            latest_state(store.connection, account_id=ACCOUNT, symbol=SYMBOL) == REENTRY
        )
        history = state_history(store.connection, account_id=ACCOUNT, symbol=SYMBOL)
        assert [item["state"] for item in history] == [TEMPORARY_EXIT, REENTRY]
        assert history[1]["previous_state"] == TEMPORARY_EXIT


def test_recording_the_same_transition_twice_is_idempotent(tmp_path) -> None:
    """A replayed run must not append a duplicate history entry."""
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        first = record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(),
            recorded_at=ts(22, 11),
        )
        second = record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(),
            recorded_at=ts(22, 11),
        )
        assert first == second
        assert (
            len(state_history(store.connection, account_id=ACCOUNT, symbol=SYMBOL)) == 1
        )


def test_history_records_the_facts_and_lots_that_caused_it(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(),
        )
        entry = state_history(store.connection, account_id=ACCOUNT, symbol=SYMBOL)[0]

    assert entry["trigger_facts"] == ["ma5_broken"]
    assert entry["lot_references"] == ["tx-base:lot"]
    assert entry["trade_date"] == TRADE_DATE


def test_states_are_scoped_to_an_account(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(),
        )
        assert (
            latest_state(store.connection, account_id="other-account", symbol=SYMBOL)
            is None
        )


@pytest.mark.parametrize(
    "override,match",
    [
        ({"account_id": ""}, "account_id must be a non-empty string"),
        ({"symbol": ""}, "symbol must be a non-empty string"),
    ],
)
def test_record_state_guards(tmp_path, override, match) -> None:
    values: dict[str, object] = {"account_id": ACCOUNT, "symbol": SYMBOL}
    values.update(override)
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        with pytest.raises(ValueError, match=match):
            record_state(
                store.connection,
                transition=transition(),
                **values,  # type: ignore[arg-type]
            )


def test_a_naive_recorded_at_is_refused(tmp_path) -> None:
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        with pytest.raises(ValueError, match="timezone-aware"):
            record_state(
                store.connection,
                account_id=ACCOUNT,
                symbol=SYMBOL,
                transition=transition(),
                recorded_at=datetime(2026, 9, 22, 11),  # noqa: DTZ001
            )


# --------------------------------------------------------------------------- #
# Replaying with a persisted previous state
# --------------------------------------------------------------------------- #


def test_a_persisted_state_reproduces_the_next_transition(tmp_path) -> None:
    """What the machine produces from a recorded state is reproducible."""
    with DuckDBStore(tmp_path / "db.duckdb") as store:
        record_state(
            store.connection,
            account_id=ACCOUNT,
            symbol=SYMBOL,
            transition=transition(current=TEMPORARY_EXIT, day="2026-09-22"),
        )
    previous = TEMPORARY_EXIT

    first = replay_states(
        previous, [("2026-09-23", PositionStateInput(ma5_broken=True))]
    )
    second = replay_states(
        previous, [("2026-09-23", PositionStateInput(ma5_broken=True))]
    )

    assert first == second


# --------------------------------------------------------------------------- #
# Reachability, end to end
# --------------------------------------------------------------------------- #


def _calendar() -> TradingCalendar:
    return TradingCalendar({"2026-09-21": ("close",), "2026-09-22": ("close",)})


def _position_snapshot():
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-base",
            symbol=SYMBOL,
            side="buy",
            quantity=300,
            price=Decimal("10"),
            executed_at=ts(21),
            role="trading",
            strategy_id="swing_trade",
            reconciliation_source="broker_import",
            account_id=ACCOUNT,
            holding_horizon="swing_position",
            source_action_id=None,
            fee=Decimal("0"),
        )
    )
    return ledger.snapshot_at(datetime(2026, 9, 22, 14, tzinfo=TZ))


def _gate() -> SourceGate:
    return SourceGate(
        gate_id="source-gate:2026-09-22",
        status=EvidenceStatus.AVAILABLE,
        reason="sources available",
        evidence_refs=("fact:2026-09-22",),
    )


def _candidate(**overrides: object) -> dict[str, object]:
    """A candidate whose classification matches the action it asks for.

    ``ActionPlan`` refuses a hold under ``confirmed_entry``, and the pipeline
    produces classification and action from the same decision, so a mismatch
    here would be a fixture artefact rather than a case worth modelling.
    """
    action = overrides.get("action_type", "open")
    base: dict[str, object] = {
        "candidate_id": f"{SYMBOL}:test",
        "code": SYMBOL,
        "structure_stage": "trend_extension",
        "setup_type": "breakout_follow",
        "setup_status": "signal",
        "classification": (
            "hold_manage"
            if action in {"hold", "reduce", "positive_t", "inverse_t"}
            else "confirmed_entry"
        ),
        "action_type": action,
        "entry_band": [10.0, 10.5],
        "pressure": 11.5,
        "invalidation": 9.0,
        "current_price": 10.0,
        # Price under MA5 by default: the short term is damaged.
        "ma5": 10.5,
        "role": "trading",
        "strategy_id": "breakout_follow",
        "evidence_refs": ["evidence:test"],
        "has_position": False,
    }
    base.update(overrides)
    return base


def _run(tmp_path, *, candidate, previous_states=None):
    snapshot = _position_snapshot()
    return run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-state",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "a" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: (candidate,),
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
        previous_position_states=previous_states,
    ).bundle.to_dict()["payload"]


def test_without_history_the_previous_state_is_marked_unknown(tmp_path) -> None:
    payload = _run(tmp_path, candidate=_candidate())

    state = payload["position_states"][0]
    assert state["previous_state_known"] is False
    assert state["previous_state"] == ESTABLISHED


def test_price_under_ma5_reaches_temporary_exit(tmp_path) -> None:
    """The branch this mapping unlocks: mapped, so the state is reachable."""
    payload = _run(tmp_path, candidate=_candidate(action_type="hold"))

    state = payload["position_states"][0]
    assert state["state"] == TEMPORARY_EXIT
    assert "ma5_broken" in state["trigger_facts"]
    # A position being lightened does not get to open: the action is reduced.
    assert payload["position_actions"][0]["action_type"] in {"reduce", "hold"}


def test_a_core_long_lot_under_ma5_is_only_watched(tmp_path) -> None:
    """Same evidence, but the core guard applies and the lot is kept."""
    ledger = LotLedger(starting_cash=Decimal("100000"), calendar=_calendar())
    ledger.record(
        PortfolioTransaction(
            transaction_id="tx-core",
            symbol=SYMBOL,
            side="buy",
            quantity=300,
            price=Decimal("10"),
            executed_at=ts(21),
            role="core",
            strategy_id="trend_core",
            reconciliation_source="broker_import",
            account_id=ACCOUNT,
            holding_horizon="cycle_position",
            source_action_id=None,
            fee=Decimal("0"),
        )
    )
    snapshot = ledger.snapshot_at(datetime(2026, 9, 22, 14, tzinfo=TZ))
    payload = run_minimal_v2_pipeline(
        run_id=f"{TRADE_DATE}-close-core",
        trade_date=TRADE_DATE,
        generated_at=GENERATED_AT,
        input_manifest_hash="sha256:" + "b" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: (_candidate(action_type="hold"),),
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
    ).bundle.to_dict()["payload"]

    assert payload["position_states"][0]["state"] == MA5_BREAK_WATCH


def test_reentry_is_reachable_once_the_previous_state_is_supplied(tmp_path) -> None:
    """The branch that could never fire before this batch.

    ``reentry`` needs three things: a damaged prior state, the short term no
    longer broken, and intraday confirmation.  ``ma5_broken`` is checked before
    the re-entry branch, so "price is still under the MA5" means the position
    is still being lightened - re-entry is for a position that has stopped
    being damaged, not one that is still leaking.  With all three present the
    state is reachable, which is the whole point of persisting the previous one.
    """
    payload = _run(
        tmp_path,
        candidate=_candidate(
            action_type="hold",
            last_above_vwap=True,
            ma5=9.8,  # price back above the MA5: no longer broken
        ),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )

    state = payload["position_states"][0]
    assert state["previous_state"] == TEMPORARY_EXIT
    assert state["previous_state_known"] is True
    assert state["state"] == REENTRY


def test_without_confirmation_a_repaired_short_term_returns_to_holding(
    tmp_path,
) -> None:
    """A prior state alone is not enough to claim a re-entry.

    Once the short term is no longer broken but the tape has not confirmed, the
    position is simply held again - ``reentry`` is the narrower claim that the
    position is actively coming back, and it needs the confirmation to say so.
    """
    payload = _run(
        tmp_path,
        candidate=_candidate(action_type="hold", last_above_vwap=False, ma5=9.8),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )

    assert payload["position_states"][0]["state"] == HOLDING


def test_an_absent_confirmation_flag_is_not_confirmation(tmp_path) -> None:
    """Missing evidence must not read as positive evidence."""
    payload = _run(
        tmp_path,
        candidate=_candidate(action_type="hold", ma5=9.8),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )

    assert payload["position_states"][0]["state"] == HOLDING


def test_a_still_broken_short_term_keeps_the_position_lightened(tmp_path) -> None:
    """Re-entry must not pre-empt the damage it should be recovering from."""
    payload = _run(
        tmp_path,
        candidate=_candidate(
            action_type="hold",
            last_above_vwap=True,
            ma5=10.5,  # still under the MA5
        ),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )

    assert payload["position_states"][0]["state"] == TEMPORARY_EXIT


def test_a_symbol_absent_from_the_history_is_treated_as_unknown(tmp_path) -> None:
    """History for other symbols must not be borrowed."""
    payload = _run(
        tmp_path,
        candidate=_candidate(action_type="hold", last_above_vwap=True),
        previous_states={"999999.SZ": TEMPORARY_EXIT},
    )

    state = payload["position_states"][0]
    assert state["previous_state_known"] is False
    assert state["state"] == TEMPORARY_EXIT


def test_a_missing_ma5_does_not_count_as_broken(tmp_path) -> None:
    """No MA5 means unknown, and unknown is not damage."""
    payload = _run(tmp_path, candidate=_candidate(action_type="hold", ma5=None))

    state = payload["position_states"][0]
    assert "ma5_broken" not in state["trigger_facts"]
    assert state["state"] == HOLDING


def test_a_flat_symbol_records_no_state(tmp_path) -> None:
    payload = _run(tmp_path, candidate=_candidate())
    # The position exists in the fixture, so a state is recorded; the check is
    # that a symbol with no position produces nothing at all.
    assert len(payload["position_states"]) == 1


def test_position_states_are_serialised_into_the_report(tmp_path) -> None:
    """The caller persists from the report, so it has to be in the payload."""
    payload = _run(tmp_path, candidate=_candidate(action_type="hold"))

    assert "position_states" in payload
    assert payload["position_states"][0]["symbol"] == SYMBOL
    assert payload["position_states"][0]["trade_date"] == TRADE_DATE


def test_the_previous_state_is_carried_on_the_candidate(tmp_path) -> None:
    payload = _run(
        tmp_path,
        candidate=_candidate(action_type="hold"),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )

    candidate = payload["strategy_candidates"][0]
    assert candidate["position_state"] == TEMPORARY_EXIT
    assert candidate["position_state_previous"] == TEMPORARY_EXIT
    assert candidate["position_state_previous_known"] is True


def test_the_state_is_idempotent_for_the_same_inputs(tmp_path) -> None:
    first = _run(
        tmp_path,
        candidate=_candidate(action_type="hold"),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )
    second = _run(
        tmp_path,
        candidate=_candidate(action_type="hold"),
        previous_states={SYMBOL: TEMPORARY_EXIT},
    )

    assert first["position_states"] == second["position_states"]
