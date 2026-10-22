from datetime import datetime, timezone

import pytest

from panfeng.strategies.candidates import CandidateStateMachine


UTC = timezone.utc


def test_candidate_progression_records_history_and_evidence_without_actions():
    machine = CandidateStateMachine(
        candidate_id="c1",
        strategy_id="v2_trend_structure",
        strategy_version="1.0.0",
        setup="reversal_starter",
        evidence_refs=("e1",),
    )
    for state in ("setup_confirmed", "risk_covered", "capital_available"):
        machine.advance(
            state, at=datetime(2026, 9, 4, 10, 0, tzinfo=UTC), evidence_refs=(state,)
        )
    machine.advance(
        "execution_ready",
        at=datetime(2026, 9, 4, 10, 1, tzinfo=UTC),
        evidence_refs=("ready",),
    )
    assert machine.state == "execution_ready"
    assert len(machine.history) == 4
    assert "action" not in machine.snapshot()
    assert "order" not in machine.snapshot()


def test_starter_can_remain_candidate_and_invalidated_candidate_is_rejected():
    machine = CandidateStateMachine(
        candidate_id="c2",
        strategy_id="v2_trend_structure",
        strategy_version="1.0.0",
        setup="reversal_starter",
    )
    assert machine.state == "candidate"
    assert (
        machine.reject(
            at=datetime(2026, 9, 4, 10, 0, tzinfo=UTC),
            reason_codes=("missing_core_evidence",),
        )
        == "watch_or_reject"
    )
    with pytest.raises(ValueError):
        machine.advance(
            "execution_ready",
            at=datetime(2026, 9, 4, 10, 1, tzinfo=UTC),
            evidence_refs=(),
        )


def test_naive_transition_timestamp_is_rejected():
    machine = CandidateStateMachine(
        candidate_id="c3",
        strategy_id="v2_trend_structure",
        strategy_version="1.0.0",
        setup="watch_or_reject",
    )
    with pytest.raises(ValueError, match="timezone"):
        machine.advance("setup_confirmed", at=datetime(2026, 9, 4, 10, 0))


def test_candidate_cannot_skip_lifecycle_stages_or_reject_with_naive_time():
    machine = CandidateStateMachine(
        candidate_id="c4",
        strategy_id="v2_trend_structure",
        strategy_version="1.0.0",
        setup="reversal_starter",
    )
    with pytest.raises(ValueError, match="one stage"):
        machine.advance(
            "risk_covered",
            at=datetime(2026, 9, 4, 10, 0, tzinfo=UTC),
        )
    with pytest.raises(ValueError, match="timezone"):
        machine.reject(
            at=datetime(2026, 9, 4, 10, 0),
            reason_codes=("invalid",),
        )
