from __future__ import annotations

from copy import deepcopy

import pytest

from panfeng.v2.compat import (
    adapt_v1_candidate,
    adapt_v1_final_action,
    adapt_v1_report,
)
from panfeng.v2.contracts import ActionType, Classification, DecisionStatus


def _candidate(*, classification: str, action_strength: str) -> dict[str, object]:
    return {
        "code": "002185.SZ",
        "name": "fixture",
        "classification": classification,
        "action_strength": action_strength,
        "reason_codes": ["range_ma5_pullback"],
        "source_status": {
            "daily": {
                "status": "available",
                "allowed": True,
                "reason": "ok",
                "observations": [],
            },
            "intraday": {
                "status": "available",
                "allowed": True,
                "reason": "ok",
                "observations": [],
            },
        },
    }


def _final_action(
    *, classification: str, action_type: str, executable: bool
) -> dict[str, object]:
    return {
        "rank": 1,
        "action_type": action_type,
        "code": "002185.SZ",
        "classification": classification,
        "executable": executable,
        "summary": "ok",
        "reason_codes": ["range_ma5_pullback"],
        "evidence_refs": ["#/opportunity_pool/candidates/0"],
    }


def test_adapt_v1_candidate_fails_closed_but_preserves_legacy_payload():
    candidate = _candidate(
        classification="today_actionable", action_strength="actionable"
    )
    original = deepcopy(candidate)

    adapted = adapt_v1_candidate(candidate, trade_date="2026-08-26", index=0)

    assert adapted.object_type == "strategy_candidate"
    assert adapted.candidate_id == "v1-candidate:2026-08-26:002185.SZ:0"
    assert adapted.classification is Classification.STARTER_ONLY
    assert adapted.action_type is ActionType.OPEN
    assert adapted.legacy_classification == "today_actionable"
    assert adapted.legacy_action_strength == "actionable"
    assert adapted.to_dict()["legacy_v1"]["classification"] == "today_actionable"
    assert candidate == original


def test_adapt_v1_candidate_never_promotes_actionable_into_confirmed_entry():
    adapted = adapt_v1_candidate(
        _candidate(classification="today_actionable", action_strength="actionable"),
        trade_date="2026-08-26",
        index=0,
    )

    assert adapted.classification is Classification.STARTER_ONLY
    assert adapted.classification is not Classification.CONFIRMED_ENTRY


def test_adapt_v1_hold_manage_candidate_maps_without_inventing_new_open():
    adapted = adapt_v1_candidate(
        _candidate(classification="watch_only", action_strength="hold_manage"),
        trade_date="2026-08-26",
        index=2,
    )

    assert adapted.classification is Classification.HOLD_MANAGE
    assert adapted.action_type is ActionType.HOLD


def test_adapt_v1_final_action_maps_known_types_and_preserves_legacy_fields():
    action = _final_action(
        classification="today_actionable",
        action_type="actionable",
        executable=True,
    )
    original = deepcopy(action)

    adapted = adapt_v1_final_action(action, trade_date="2026-08-26", index=0)

    assert adapted.object_type == "action_plan"
    assert adapted.action_plan_id == "v1-action:2026-08-26:002185.SZ:0"
    assert adapted.action_type is ActionType.OPEN
    assert adapted.classification is Classification.STARTER_ONLY
    assert adapted.legacy_action_type == "actionable"
    assert action == original


def test_adapt_v1_report_keeps_v1_json_unchanged_and_projects_canonical_views():
    candidate = _candidate(classification="watch_only", action_strength="small_watch")
    action = _final_action(
        classification="watch_only",
        action_type="watch",
        executable=False,
    )
    report = {
        "report_id": "2026-08-26-close-1",
        "trade_date": "2026-08-26",
        "generated_at": "2026-08-26T15:00:00+00:00",
        "decision_status": "partial",
        "research_only": True,
        "offline": True,
        "opportunity_pool": {"candidates": [candidate]},
        "final_actions": [action],
    }
    original = deepcopy(report)

    adapted = adapt_v1_report(report)

    assert adapted.report_id == "2026-08-26-close-1"
    assert adapted.decision_status is DecisionStatus.PARTIAL
    assert adapted.candidates[0].classification is Classification.WATCH_ONLY
    assert adapted.final_actions[0].action_type is ActionType.NO_ACTION
    assert report == original


@pytest.mark.parametrize(
    ("candidate", "action", "message"),
    [
        (
            _candidate(classification="watch_only", action_strength="mystery"),
            None,
            "unsupported legacy action_strength",
        ),
        (
            None,
            _final_action(
                classification="watch_only", action_type="mystery", executable=False
            ),
            "unsupported legacy final action_type",
        ),
    ],
)
def test_v1_unknown_values_fail_closed(candidate, action, message):
    if candidate is not None:
        with pytest.raises(ValueError, match=message):
            adapt_v1_candidate(candidate, trade_date="2026-08-26", index=0)
    else:
        with pytest.raises(ValueError, match=message):
            adapt_v1_final_action(action, trade_date="2026-08-26", index=0)
