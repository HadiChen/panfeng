import pytest
from panfeng.risk.conflicts import ProposedAction, resolve_conflicts


def test_conflicts_use_deterministic_priority_and_retain_alternatives():
    result = resolve_conflicts(
        (
            ProposedAction("000001.SZ", "open", "starter"),
            ProposedAction("000001.SZ", "exit", "exit"),
        )
    )
    assert result.action.action == "exit"
    assert len(result.rejected) == 1


def test_equal_priority_mutually_exclusive_actions_are_rejected():
    with pytest.raises(ValueError, match="unresolved"):
        resolve_conflicts(
            (
                ProposedAction("000001.SZ", "positive_t", "hold"),
                ProposedAction("000001.SZ", "inverse_t", "hold"),
            )
        )


def test_canonical_account_classifications_are_ranked_without_legacy_aliases():
    result = resolve_conflicts(
        (
            ProposedAction("000001.SZ", "no_action", "watch_only"),
            ProposedAction("000001.SZ", "open", "starter_only"),
            ProposedAction("000001.SZ", "hold", "hold_manage"),
        )
    )

    assert result.action.action == "hold"
    assert result.action.classification == "hold_manage"


def test_conflict_priority_matches_documented_order():
    result = resolve_conflicts(
        (
            ProposedAction("000001.SZ", "no_action", "watch_only"),
            ProposedAction("000001.SZ", "open", "starter_only"),
            ProposedAction("000001.SZ", "open", "confirmed_entry"),
            ProposedAction("000001.SZ", "hold", "hold_manage"),
            ProposedAction("000001.SZ", "no_action", "risk_veto"),
            ProposedAction("000001.SZ", "exit", "exit"),
            ProposedAction("000001.SZ", "exit", "hard_invalidation"),
            ProposedAction("000001.SZ", "no_action", "data_integrity"),
        )
    )

    assert result.action.classification == "data_integrity"
    assert [item.canonical_classification.value for item in result.rejected] == [
        "hard_invalidation",
        "exit",
        "risk_veto",
        "hold_manage",
        "confirmed_entry",
        "starter_only",
        "watch_only",
    ]


def test_resolution_is_independent_of_input_iteration_order():
    actions = (
        ProposedAction(
            "000001.SZ",
            "open",
            "starter_only",
            reason_codes=("starter",),
            evidence_refs=("evidence:starter",),
        ),
        ProposedAction(
            "000001.SZ",
            "hold",
            "hold_manage",
            reason_codes=("holding",),
            evidence_refs=("evidence:holding",),
        ),
        ProposedAction(
            "000001.SZ",
            "no_action",
            "watch_only",
            reason_codes=("watch",),
            evidence_refs=("evidence:watch",),
        ),
    )

    forward = resolve_conflicts(actions)
    reverse = resolve_conflicts(tuple(reversed(actions)))

    assert forward == reverse
    assert forward.resolution_rule == "priority:hold_manage"
    assert forward.winner_evidence_refs == ("evidence:holding",)
    assert forward.suppressed_evidence_refs == (
        "evidence:starter",
        "evidence:watch",
    )


def test_identical_family_reasons_do_not_duplicate_winner_reason_codes():
    result = resolve_conflicts(
        (
            ProposedAction(
                "000001.SZ",
                "hold",
                "hold_manage",
                reason_codes=("vwap_lost", "vwap_lost"),
            ),
            ProposedAction("000001.SZ", "no_action", "watch_only"),
        )
    )

    assert result.reason_codes == ("vwap_lost",)


def test_same_exit_priority_chooses_more_protective_action_deterministically():
    actions = (
        ProposedAction("000001.SZ", "reduce", "exit"),
        ProposedAction("000001.SZ", "exit", "exit"),
    )

    forward = resolve_conflicts(actions)
    reverse = resolve_conflicts(tuple(reversed(actions)))

    assert forward == reverse
    assert forward.action.action == "exit"
    assert [item.canonical_action.value for item in forward.rejected] == ["reduce"]
