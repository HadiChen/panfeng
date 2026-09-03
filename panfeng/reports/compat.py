"""Fail-closed v1 compatibility adapters for the additive contracts layer."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from panfeng.contracts import (
    ActionType,
    CANONICAL_OBJECT_TYPES,
    Classification,
    DecisionStatus,
    _coerce_bool,
    _coerce_date,
    _coerce_enum,
    _coerce_timestamp,
    _freeze_value,
    _jsonable,
    _text,
    _timestamp_text,
)


def _legacy_text(value: object, field_name: str) -> str:
    return _text(value, field_name)


def _copy_payload(value: Mapping[str, Any]) -> Any:
    return _freeze_value(deepcopy(dict(value)))


def _candidate_id(code: str, trade_date: str, index: int) -> str:
    return f"v1-candidate:{trade_date}:{code}:{index}"


def _action_plan_id(code: str, trade_date: str, index: int) -> str:
    return f"v1-action:{trade_date}:{code}:{index}"


def _canonical_candidate_state(
    *,
    legacy_classification: str,
    legacy_action_strength: str,
) -> tuple[Classification, ActionType]:
    if legacy_action_strength == "actionable":
        if legacy_classification != "today_actionable":
            raise ValueError(
                "unsupported legacy classification/action_strength combination"
            )
        return Classification.STARTER_ONLY, ActionType.OPEN
    if legacy_action_strength == "small_watch":
        if legacy_classification not in {"tomorrow_confirm", "watch_only"}:
            raise ValueError(
                "unsupported legacy classification/action_strength combination"
            )
        return Classification.WATCH_ONLY, ActionType.NO_ACTION
    if legacy_action_strength == "hold_manage":
        if legacy_classification not in {"watch_only", "tomorrow_confirm"}:
            raise ValueError(
                "unsupported legacy classification/action_strength combination"
            )
        return Classification.HOLD_MANAGE, ActionType.HOLD
    if legacy_action_strength == "delete":
        if legacy_classification != "reject":
            raise ValueError(
                "unsupported legacy classification/action_strength combination"
            )
        return Classification.REJECT, ActionType.NO_ACTION
    if legacy_action_strength == "no_chase":
        if legacy_classification != "reject":
            raise ValueError(
                "unsupported legacy classification/action_strength combination"
            )
        return Classification.REJECT, ActionType.NO_ACTION
    raise ValueError("unsupported legacy action_strength")


def _canonical_final_action_type(
    *,
    legacy_action_type: str,
    legacy_classification: str,
) -> tuple[Classification | None, ActionType]:
    if legacy_action_type == "actionable":
        if legacy_classification != "today_actionable":
            raise ValueError(
                "unsupported legacy final action_type/classification combination"
            )
        return Classification.STARTER_ONLY, ActionType.OPEN
    if legacy_action_type == "confirm":
        if legacy_classification != "tomorrow_confirm":
            raise ValueError(
                "unsupported legacy final action_type/classification combination"
            )
        return Classification.WATCH_ONLY, ActionType.NO_ACTION
    if legacy_action_type == "watch":
        if legacy_classification != "watch_only":
            raise ValueError(
                "unsupported legacy final action_type/classification combination"
            )
        return Classification.WATCH_ONLY, ActionType.NO_ACTION
    if legacy_action_type == "no_action":
        if legacy_classification == "reject":
            return Classification.REJECT, ActionType.NO_ACTION
        if legacy_classification in {"blocked_summary", "no_eligible_action"}:
            return None, ActionType.NO_ACTION
        if legacy_classification == "watch_only":
            return Classification.WATCH_ONLY, ActionType.NO_ACTION
        raise ValueError(
            "unsupported legacy final action_type/classification combination"
        )
    raise ValueError("unsupported legacy final action_type")


@dataclass(frozen=True)
class AdaptedV1Candidate:
    candidate_id: str
    code: str
    trade_date: str
    classification: Classification
    action_type: ActionType
    legacy_classification: str
    legacy_action_strength: str
    legacy_payload: Any
    object_type: str = field(
        default=CANONICAL_OBJECT_TYPES["strategy_candidate"], init=False
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_type": self.object_type,
            "candidate_id": self.candidate_id,
            "code": self.code,
            "trade_date": self.trade_date,
            "classification": self.classification.value,
            "action_type": self.action_type.value,
            "legacy_v1": {
                "classification": self.legacy_classification,
                "action_strength": self.legacy_action_strength,
            },
            "legacy_payload": _jsonable(self.legacy_payload),
        }


@dataclass(frozen=True)
class AdaptedV1FinalAction:
    action_plan_id: str
    code: str
    trade_date: str
    classification: Classification | None
    action_type: ActionType
    executable: bool
    legacy_action_type: str
    legacy_classification: str
    legacy_payload: Any
    object_type: str = field(default=CANONICAL_OBJECT_TYPES["action_plan"], init=False)

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "object_type": self.object_type,
            "action_plan_id": self.action_plan_id,
            "code": self.code,
            "trade_date": self.trade_date,
            "action_type": self.action_type.value,
            "executable": self.executable,
            "legacy_v1": {
                "action_type": self.legacy_action_type,
                "classification": self.legacy_classification,
            },
            "legacy_payload": _jsonable(self.legacy_payload),
        }
        payload["classification"] = (
            None if self.classification is None else self.classification.value
        )
        return payload


@dataclass(frozen=True)
class AdaptedV1Report:
    report_id: str
    trade_date: str
    generated_at: datetime
    decision_status: DecisionStatus
    research_only: bool
    offline: bool
    candidates: tuple[AdaptedV1Candidate, ...]
    final_actions: tuple[AdaptedV1FinalAction, ...]
    legacy_payload: Any

    def to_dict(self) -> dict[str, Any]:
        return {
            "report_id": self.report_id,
            "trade_date": self.trade_date,
            "generated_at": _timestamp_text(self.generated_at),
            "decision_status": self.decision_status.value,
            "research_only": self.research_only,
            "offline": self.offline,
            "candidates": [item.to_dict() for item in self.candidates],
            "final_actions": [item.to_dict() for item in self.final_actions],
            "legacy_payload": _jsonable(self.legacy_payload),
        }


def adapt_v1_candidate(
    candidate: Mapping[str, Any],
    *,
    trade_date: str,
    index: int,
) -> AdaptedV1Candidate:
    if not isinstance(candidate, Mapping):
        raise ValueError("candidate must be an object")
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError("index must be a non-negative integer")
    trade_date_text = _coerce_date(trade_date, "trade_date")
    code = _legacy_text(candidate.get("code"), "code")
    legacy_classification = _legacy_text(
        candidate.get("classification"), "classification"
    )
    legacy_action_strength = _legacy_text(
        candidate.get("action_strength"), "action_strength"
    )
    classification, action_type = _canonical_candidate_state(
        legacy_classification=legacy_classification,
        legacy_action_strength=legacy_action_strength,
    )
    return AdaptedV1Candidate(
        candidate_id=_candidate_id(code, trade_date_text, index),
        code=code,
        trade_date=trade_date_text,
        classification=classification,
        action_type=action_type,
        legacy_classification=legacy_classification,
        legacy_action_strength=legacy_action_strength,
        legacy_payload=_copy_payload(candidate),
    )


def adapt_v1_final_action(
    action: Mapping[str, Any],
    *,
    trade_date: str,
    index: int,
) -> AdaptedV1FinalAction:
    if not isinstance(action, Mapping):
        raise ValueError("action must be an object")
    if isinstance(index, bool) or not isinstance(index, int) or index < 0:
        raise ValueError("index must be a non-negative integer")
    trade_date_text = _coerce_date(trade_date, "trade_date")
    code = _legacy_text(action.get("code"), "code")
    legacy_action_type = _legacy_text(action.get("action_type"), "action_type")
    legacy_classification = _legacy_text(action.get("classification"), "classification")
    classification, action_type = _canonical_final_action_type(
        legacy_action_type=legacy_action_type,
        legacy_classification=legacy_classification,
    )
    executable = _coerce_bool(action.get("executable", False), "executable")
    if action_type is ActionType.NO_ACTION and executable:
        raise ValueError("non-actionable legacy final action cannot be executable")
    return AdaptedV1FinalAction(
        action_plan_id=_action_plan_id(code, trade_date_text, index),
        code=code,
        trade_date=trade_date_text,
        classification=classification,
        action_type=action_type,
        executable=executable,
        legacy_action_type=legacy_action_type,
        legacy_classification=legacy_classification,
        legacy_payload=_copy_payload(action),
    )


def adapt_v1_report(report: Mapping[str, Any]) -> AdaptedV1Report:
    if not isinstance(report, Mapping):
        raise ValueError("report must be an object")
    report_id = _legacy_text(report.get("report_id"), "report_id")
    trade_date = _coerce_date(report.get("trade_date"), "trade_date")
    generated_at = _coerce_timestamp(
        datetime.fromisoformat(
            _legacy_text(report.get("generated_at"), "generated_at").replace(
                "Z", "+00:00"
            )
        ),
        "generated_at",
    )
    decision_status = _coerce_enum(
        report.get("decision_status"), DecisionStatus, "decision_status"
    )
    if report.get("research_only") is not True:
        raise ValueError("research_only must remain true")
    if report.get("offline") is not True:
        raise ValueError("offline must remain true")
    opportunity_pool = report.get("opportunity_pool", {})
    if not isinstance(opportunity_pool, Mapping):
        raise ValueError("opportunity_pool must be an object")
    raw_candidates = opportunity_pool.get("candidates", [])
    if not isinstance(raw_candidates, Sequence) or isinstance(
        raw_candidates, (str, bytes)
    ):
        raise ValueError("opportunity_pool candidates must be a list")
    raw_actions = report.get("final_actions", [])
    if not isinstance(raw_actions, Sequence) or isinstance(raw_actions, (str, bytes)):
        raise ValueError("final_actions must be a list")
    candidates = tuple(
        adapt_v1_candidate(candidate, trade_date=trade_date, index=index)
        for index, candidate in enumerate(raw_candidates)
    )
    final_actions = tuple(
        adapt_v1_final_action(action, trade_date=trade_date, index=index)
        for index, action in enumerate(raw_actions)
    )
    return AdaptedV1Report(
        report_id=report_id,
        trade_date=trade_date,
        generated_at=generated_at,
        decision_status=decision_status,
        research_only=True,
        offline=True,
        candidates=candidates,
        final_actions=final_actions,
        legacy_payload=_copy_payload(report),
    )


__all__ = [
    "AdaptedV1Candidate",
    "AdaptedV1FinalAction",
    "AdaptedV1Report",
    "adapt_v1_candidate",
    "adapt_v1_final_action",
    "adapt_v1_report",
]
