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
