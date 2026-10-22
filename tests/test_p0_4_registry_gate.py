"""P0-4: a strategy that is not eligible must not reach anything downstream.

The gate sits at candidate generation on purpose: every downstream consumer
(risk overlay, conflict resolution, budget, report, execution plan) reads the
candidate list, so refusing to build the candidate is what keeps a paused or
retired strategy out of all of them at once. These tests verify both halves -
the strategy is gone, and nothing downstream grew to fill the gap.
"""

from datetime import datetime, timezone
from collections.abc import Mapping

import pytest

from panfeng.automation.v2_pipeline import (
    build_v2_candidates_from_signal_input,
    run_minimal_v2_pipeline,
)
from panfeng.contracts import EvidenceStatus, SetupType, SourceGate
from panfeng.strategies.definitions import default_registry
from panfeng.strategies.registry import StrategyRegistry


def _reason_codes(candidate: Mapping[str, object]) -> list[str]:
    """Read reason codes as strings.

    Candidates are ``dict[str, object]``, so mypy cannot know the payload shape
    a test is reaching into; narrowing here keeps the assertions honest rather
    than sprinkling ``cast`` everywhere.
    """

    value = candidate.get("reason_codes")
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def _row(**overrides):
    """A row whose structure routes to REVERSAL_STARTER (prelaunch_turn)."""
    row = {
        "code": "000603.SZ",
        "name": "sample",
        "trade_date": "2026-09-10",
        "close": 100.0,
        "ma5": 99.0,
        "ma20": 98.0,
        "ma60": 105.0,
        "ma5_slope_pct_5d": 0.2,
        "ma20_slope_pct_5d": 0.0,
        "ma60_slope_pct_5d": -0.1,
        "ma_convergence_score": 2.0,
        "prior_high_20": 103.0,
        "volume_ratio_5": 1.1,
        "market_regime": "range",
        "sector_stage": "pre_launch",
        "last_above_intraday_vwap": True,
        "new_low_15m": False,
        "new_low_30m": False,
        "structure_provenance": ["fact:000603.SZ:2026-09-10"],
    }
    row.update(overrides)
    return row


def _with_state(strategy_id: str, state: str) -> StrategyRegistry:
    """Pin one strategy to ``state`` without walking the transition graph.

    Some states (``candidate``) cannot be reached *from* ``active``, and proving
    the transition is illegal is another test's job. Here we only care that
    whatever state the registry reports, the gate honours it.
    """

    from dataclasses import replace

    registry = default_registry()
    current = registry.latest(strategy_id)
    moved = replace(current, lifecycle_status=state)
    rest = tuple(item for item in registry.all() if item.strategy_id != strategy_id)
    return StrategyRegistry(rest + (moved,))


def _gate() -> SourceGate:
    return SourceGate(
        gate_id="gate",
        status=EvidenceStatus.AVAILABLE,
        reason="ok",
        evidence_refs=("source:sample",),
        data_date="2026-09-10",
    )


# --- baseline: eligibility restored must keep working -----------------------


def test_eligible_setup_still_produces_its_own_candidate():
    """Guard against the gate swallowing strategies it was meant to let through.

    If this breaks, every useful strategy silently became watch-only, and the
    pipeline would report ready with zero actions for the wrong reason.
    """

    candidates = build_v2_candidates_from_signal_input({"rows": [_row()]})
    assert len(candidates) == 1
    assert candidates[0]["setup_type"] == SetupType.REVERSAL_STARTER.value
    assert candidates[0]["strategy_id"] == SetupType.REVERSAL_STARTER.value
    assert candidates[0]["suppressed_setup"] is None
    assert not [
        item
        for item in _reason_codes(candidates[0])
        if item.startswith("strategy_not_eligible")
    ]


# --- the gate itself --------------------------------------------------------


@pytest.mark.parametrize("state", ["candidate", "downgraded", "paused", "retired"])
def test_ineligible_strategy_is_suppressed_for_every_non_active_state(state):
    registry = _with_state("reversal_starter", state)
    candidates = build_v2_candidates_from_signal_input(
        {"rows": [_row()]}, registry=registry
    )

    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["setup_type"] == SetupType.WATCH_OR_REJECT.value
    assert candidate["strategy_id"] == SetupType.WATCH_OR_REJECT.value
    assert candidate["suppressed_setup"] == "reversal_starter"
    assert "strategy_not_eligible:reversal_starter" in _reason_codes(candidate)


def test_suppressed_strategy_does_not_signal():
    """Downgrading to watch must also mean "no signal", not just "renamed"."""

    registry = _with_state("reversal_starter", "paused")
    candidate = build_v2_candidates_from_signal_input(
        {"rows": [_row()]}, registry=registry
    )[0]
    assert candidate["setup_status"] != "signal"
    assert candidate["classification"] != "starter_only"


def test_suppressed_strategy_owns_nothing_in_the_decision_report(tmp_path):
    """End-to-end: the paused strategy claims nothing downstream.

    It is deliberately still *mentioned* (``suppressed_setup`` and its reason
    code) so a review can explain what happened. P0-4 forbids ownership, not
    disclosure: what must be absent is every field that attributes a candidate,
    risk decision, budget line or action to it.
    """

    registry = _with_state("reversal_starter", "paused")
    result = run_minimal_v2_pipeline(
        run_id="run-suppressed",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "9" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: build_v2_candidates_from_signal_input(
            {"rows": [_row()]}, registry=registry
        ),
    )

    payload = result.bundle.to_dict()["payload"]

    # Ownership fields: nothing downstream belongs to a paused strategy.
    for candidate in payload["strategy_candidates"]:
        assert candidate["strategy_id"] != "reversal_starter"
        assert candidate["setup_type"] != "reversal_starter"
    for action in payload["position_actions"]:
        assert action["setup_type"] != "reversal_starter"
        assert action.get("strategy_id") != "reversal_starter"
    for decision in payload.get("account_constraints", {}).get("budget_decisions", []):
        assert decision.get("strategy_id") != "reversal_starter"

    action = payload["position_actions"][0]
    assert action["action_type"] == "no_action"
    assert action["setup_type"] == SetupType.WATCH_OR_REJECT.value


def test_suppression_is_recorded_not_silent(tmp_path):
    """A review must be able to tell why a normal stage produced nothing."""

    registry = _with_state("reversal_starter", "paused")
    result = run_minimal_v2_pipeline(
        run_id="run-suppressed-audit",
        trade_date="2026-09-10",
        generated_at=datetime(2026, 9, 10, 10, tzinfo=timezone.utc),
        input_manifest_hash="sha256:" + "8" * 64,
        source_gate=_gate(),
        output_dir=tmp_path,
        candidate_provider=lambda: build_v2_candidates_from_signal_input(
            {"rows": [_row()]}, registry=registry
        ),
    )
    candidate = result.bundle.to_dict()["payload"]["strategy_candidates"][0]
    assert candidate["suppressed_setup"] == "reversal_starter"
    assert "strategy_not_eligible:reversal_starter" in candidate["reason_codes"]
    # The structure that did fire is still visible; only the strategy is gone.
    assert candidate["structure_stage"] == "prelaunch_turn"


# --- "no signal" stays representable ----------------------------------------


def test_watch_or_reject_itself_is_eligible():
    """P0-4: strategies are allowed to have nothing to say.

    If watch/reject were ineligible too, every quiet day would become an error
    instead of a legitimate outcome.
    """

    registry = default_registry()
    assert registry.is_eligible(SetupType.WATCH_OR_REJECT.value)


def test_another_structure_still_routes_normally_while_one_is_paused():
    """Suppressing one strategy must not blank out unrelated symbols."""

    registry = _with_state("reversal_starter", "paused")
    quiet = _row(
        code="600000.SH",
        ma5_slope_pct_5d=-0.5,
        ma20_slope_pct_5d=-0.4,
        ma60_slope_pct_5d=-0.6,
        close=90.0,
    )
    candidates = build_v2_candidates_from_signal_input(
        {"rows": [quiet]}, registry=registry
    )
    assert len(candidates) == 1
    assert candidates[0]["suppressed_setup"] is None
