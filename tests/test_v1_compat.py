from __future__ import annotations

from copy import deepcopy
from types import MappingProxyType
from typing import Any, cast

import pytest

from panfeng.contracts import ActionType, Classification, DecisionStatus
from panfeng.reports.compat import (
    adapt_v1_candidate,
    adapt_v1_final_action,
    adapt_v1_report,
)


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


def _report(
    *,
    opportunity_pool: object | None = None,
    final_actions: object | None = None,
) -> dict[str, object]:
    return {
        "report_id": "2026-08-26-close-1",
        "trade_date": "2026-08-26",
        "generated_at": "2026-08-26T15:00:00+00:00",
        "decision_status": "partial",
        "research_only": True,
        "offline": True,
        "opportunity_pool": (
            {
                "candidates": [
                    _candidate(
                        classification="watch_only", action_strength="small_watch"
                    )
                ]
            }
            if opportunity_pool is None
            else opportunity_pool
        ),
        "final_actions": (
            [
                _final_action(
                    classification="watch_only", action_type="watch", executable=False
                )
            ]
            if final_actions is None
            else final_actions
        ),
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


@pytest.mark.parametrize("trade_date", ["2026/08/26", "08-26-2026", " "])
def test_adapt_v1_candidate_rejects_invalid_trade_date(trade_date):
    with pytest.raises(ValueError, match="trade_date must be an ISO date"):
        adapt_v1_candidate(
            _candidate(classification="today_actionable", action_strength="actionable"),
            trade_date=trade_date,
            index=0,
        )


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


@pytest.mark.parametrize("trade_date", ["2026/08/26", "08-26-2026", " "])
def test_adapt_v1_final_action_rejects_invalid_trade_date(trade_date):
    with pytest.raises(ValueError, match="trade_date must be an ISO date"):
        adapt_v1_final_action(
            _final_action(
                classification="today_actionable",
                action_type="actionable",
                executable=True,
            ),
            trade_date=trade_date,
            index=0,
        )


@pytest.mark.parametrize("value", ["false", "true", 0, 1, None])
def test_adapt_v1_final_action_requires_boolean_executable(value):
    action = _final_action(
        classification="today_actionable",
        action_type="actionable",
        executable=True,
    )
    action["executable"] = value

    with pytest.raises(ValueError, match="executable must be boolean"):
        adapt_v1_final_action(action, trade_date="2026-08-26", index=0)


def test_adapt_v1_report_keeps_v1_json_unchanged_and_projects_canonical_views():
    report = _report()
    original = deepcopy(report)

    adapted = adapt_v1_report(report)

    assert adapted.report_id == "2026-08-26-close-1"
    assert adapted.decision_status is DecisionStatus.PARTIAL
    assert adapted.candidates[0].classification is Classification.WATCH_ONLY
    assert adapted.final_actions[0].action_type is ActionType.NO_ACTION
    assert report == original


@pytest.mark.parametrize(
    "trade_date",
    ["2026/08/26", "08-26-2026", " "],
)
def test_adapt_v1_report_rejects_invalid_trade_date(trade_date):
    report = _report()
    report["trade_date"] = trade_date

    with pytest.raises(ValueError, match="trade_date must be an ISO date"):
        adapt_v1_report(report)


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("opportunity_pool", None, "opportunity_pool must be an object"),
        ("opportunity_pool", [], "opportunity_pool must be an object"),
        (
            "opportunity_pool",
            {"candidates": None},
            "opportunity_pool candidates must be a list",
        ),
        (
            "opportunity_pool",
            {
                "candidates": (
                    _candidate(
                        classification="watch_only", action_strength="small_watch"
                    ),
                )
            },
            "opportunity_pool candidates must be a list",
        ),
        ("final_actions", None, "final_actions must be a list"),
        (
            "final_actions",
            (
                _final_action(
                    classification="watch_only", action_type="watch", executable=False
                ),
            ),
            "final_actions must be a list",
        ),
    ],
)
def test_adapt_v1_report_rejects_malformed_container_shapes(field, value, message):
    report = _report()
    report[field] = value

    with pytest.raises(ValueError, match=message):
        adapt_v1_report(report)


def test_adapted_candidate_legacy_payload_is_recursively_frozen():
    candidate = _candidate(
        classification="today_actionable",
        action_strength="actionable",
    )
    adapted = adapt_v1_candidate(candidate, trade_date="2026-08-26", index=0)
    legacy_payload = cast(dict[str, Any], adapted.to_dict()["legacy_payload"])
    frozen_payload = cast(MappingProxyType[str, Any], adapted.legacy_payload)

    with pytest.raises(TypeError):
        cast(MappingProxyType[str, Any], frozen_payload["source_status"])["daily"][
            "allowed"
        ] = False
    with pytest.raises(AttributeError):
        getattr(cast(object, frozen_payload["reason_codes"]), "append")("late-mutation")

    candidate["source_status"] = cast(dict[str, object], candidate["source_status"])
    cast(dict[str, object], candidate["source_status"])["daily"] = cast(
        dict[str, object], cast(dict[str, object], candidate["source_status"])["daily"]
    )
    cast(
        dict[str, object], cast(dict[str, object], candidate["source_status"])["daily"]
    )["allowed"] = False
    cast(list[str], candidate["reason_codes"]).append("mutated-input")

    assert legacy_payload["source_status"]["daily"]["allowed"] is True
    assert legacy_payload["reason_codes"] == ["range_ma5_pullback"]


def test_adapted_report_legacy_payload_is_recursively_frozen():
    report = _report()
    adapted = adapt_v1_report(report)
    legacy_payload = cast(dict[str, Any], adapted.to_dict()["legacy_payload"])
    frozen_payload = cast(MappingProxyType[str, Any], adapted.legacy_payload)

    with pytest.raises(TypeError):
        cast(MappingProxyType[str, Any], frozen_payload["opportunity_pool"])[
            "candidates"
        ][0]["name"] = "mutated"
    with pytest.raises(AttributeError):
        getattr(cast(object, frozen_payload["final_actions"]), "append")({})

    report["opportunity_pool"] = cast(dict[str, object], report["opportunity_pool"])
    candidates = cast(
        list[dict[str, object]],
        cast(dict[str, object], report["opportunity_pool"])["candidates"],
    )
    candidates[0]["name"] = "changed-after-adapt"

    assert legacy_payload["opportunity_pool"]["candidates"][0]["name"] == "fixture"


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
