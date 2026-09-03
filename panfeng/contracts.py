"""Canonical v2 contracts for additive research-only workflows."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from enum import StrEnum
import math
from types import MappingProxyType
from typing import Any, TypeVar


UTC = timezone.utc
EnumT = TypeVar("EnumT", bound=StrEnum)
CANONICAL_OBJECT_TYPES = MappingProxyType(
    {
        "research_thesis": "research_thesis",
        "sector_view": "sector_view",
        "strategy_candidate": "strategy_candidate",
        "signal_evidence": "signal_evidence",
        "holding_account": "holding_account",
        "position_lot": "position_lot",
        "action_plan": "action_plan",
        "review_record": "review_record",
    }
)


class DecisionStatus(StrEnum):
    READY = "ready"
    PARTIAL = "partial"
    BLOCKED = "blocked"


class StructureStage(StrEnum):
    DOWNTREND = "downtrend"
    BASE_BUILDING = "base_building"
    COMPRESSION_TURN = "compression_turn"
    PRELAUNCH_TURN = "prelaunch_turn"
    TREND_RECLAIM = "trend_reclaim"
    TREND_EXTENSION = "trend_extension"
    BREAKDOWN = "breakdown"
    UNKNOWN = "unknown"


class SetupType(StrEnum):
    REVERSAL_STARTER = "reversal_starter"
    MA_PULLBACK_CONFIRM = "ma_pullback_confirm"
    MA20_SUPPORT_RECLAIM = "ma20_support_reclaim"
    TREND_RECLAIM_VWAP = "trend_reclaim_vwap"
    BREAKOUT_FOLLOW = "breakout_follow"
    TEMPORARY_EXIT_WATCH = "temporary_exit_watch"
    WATCH_OR_REJECT = "watch_or_reject"
    UNKNOWN = "unknown"


class RiskOverlay(StrEnum):
    NONE = "none"
    ACCELERATION_RISK = "acceleration_risk"
    DIVERGENCE_WARNING = "divergence_warning"
    DISTRIBUTION_WARNING = "distribution_warning"
    RISK_VETO = "risk_veto"
    UNKNOWN = "unknown"


class ActionType(StrEnum):
    OPEN = "open"
    ADD = "add"
    HOLD = "hold"
    REDUCE = "reduce"
    TEMPORARY_EXIT_WATCH = "temporary_exit_watch"
    POSITIVE_T = "positive_t"
    INVERSE_T = "inverse_t"
    EXIT = "exit"
    NO_ACTION = "no_action"


class Classification(StrEnum):
    STARTER_ONLY = "starter_only"
    CONFIRMED_ENTRY = "confirmed_entry"
    HOLD_MANAGE = "hold_manage"
    TEMPORARY_EXIT_WATCH = "temporary_exit_watch"
    REJECT = "reject"
    WATCH_ONLY = "watch_only"


class EvidenceStatus(StrEnum):
    AVAILABLE = "available"
    STALE = "stale"
    SINGLE_SOURCE = "single_source"
    DIVERGED = "diverged"
    CONFLICT = "conflict"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


_ALLOWED_ACTIONS = {
    Classification.STARTER_ONLY: frozenset({ActionType.OPEN}),
    Classification.CONFIRMED_ENTRY: frozenset({ActionType.OPEN, ActionType.ADD}),
    Classification.HOLD_MANAGE: frozenset(
        {
            ActionType.HOLD,
            ActionType.REDUCE,
            ActionType.POSITIVE_T,
            ActionType.INVERSE_T,
        }
    ),
    Classification.TEMPORARY_EXIT_WATCH: frozenset(
        {
            ActionType.TEMPORARY_EXIT_WATCH,
            ActionType.REDUCE,
            ActionType.EXIT,
        }
    ),
    Classification.REJECT: frozenset({ActionType.NO_ACTION, ActionType.EXIT}),
    Classification.WATCH_ONLY: frozenset({ActionType.NO_ACTION}),
}


def _text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _string_tuple(
    values: Iterable[object],
    *,
    field_name: str,
    allow_empty: bool = False,
) -> tuple[str, ...]:
    items: list[str] = []
    for value in values:
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field_name} must contain non-empty strings")
        items.append(value.strip())
    result = tuple(items)
    if not allow_empty and not items:
        raise ValueError(f"{field_name} must contain non-empty strings")
    return result


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType(
            {str(key): _freeze_value(item) for key, item in value.items()}
        )
    if isinstance(value, list):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_value(item) for item in value)
    return value


def _coerce_date(value: object, field_name: str) -> str:
    if isinstance(value, datetime):
        raise ValueError(f"{field_name} must be an ISO date")
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError(f"{field_name} must be an ISO date")
    return value


def _coerce_timestamp(value: object, field_name: str) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError(f"{field_name} must be timezone-aware")
    return value.astimezone(UTC)


def _timestamp_text(value: datetime) -> str:
    return value.astimezone(UTC).isoformat()


def _coerce_float(
    value: object,
    *,
    field_name: str,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field_name} must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{field_name} must be finite")
    if minimum is not None and result < minimum:
        raise ValueError(f"{field_name} must be between 0 and 1")
    if maximum is not None and result > maximum:
        raise ValueError(f"{field_name} must be between 0 and 1")
    return result


def _coerce_bool(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field_name} must be boolean")
    return value


def _coerce_enum(value: object, enum_type: type[EnumT], field_name: str) -> EnumT:
    if isinstance(value, enum_type):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a valid {enum_type.__name__}")
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid {enum_type.__name__}") from exc


def validate_action_combination(actions: Sequence[ActionType | str]) -> ActionType:
    normalized = tuple(
        _coerce_enum(action, ActionType, "action_type") for action in actions
    )
    if len(normalized) != 1:
        raise ValueError("single canonical action is required")
    return normalized[0]


@dataclass(frozen=True)
class SignalEvidence:
    evidence_id: str
    kind: str
    status: EvidenceStatus
    as_of: datetime
    generated_at: datetime
    source: str
    data_date: str
    confidence: float
    is_hard_constraint: bool
    evidence_refs: tuple[str, ...]
    research_only: bool = True
    object_type: str = field(
        default=CANONICAL_OBJECT_TYPES["signal_evidence"], init=False
    )

    def __post_init__(self) -> None:
        object.__setattr__(self, "evidence_id", _text(self.evidence_id, "evidence_id"))
        object.__setattr__(self, "kind", _text(self.kind, "kind"))
        object.__setattr__(
            self, "status", _coerce_enum(self.status, EvidenceStatus, "status")
        )
        as_of = _coerce_timestamp(self.as_of, "as_of")
        generated_at = _coerce_timestamp(self.generated_at, "generated_at")
        if generated_at < as_of:
            raise ValueError("generated_at cannot be earlier than as_of")
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "generated_at", generated_at)
        object.__setattr__(self, "source", _text(self.source, "source").lower())
        object.__setattr__(self, "data_date", _coerce_date(self.data_date, "data_date"))
        object.__setattr__(
            self,
            "confidence",
            _coerce_float(
                self.confidence,
                field_name="confidence",
                minimum=0.0,
                maximum=1.0,
            ),
        )
        object.__setattr__(
            self,
            "is_hard_constraint",
            _coerce_bool(self.is_hard_constraint, "is_hard_constraint"),
        )
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

    def to_dict(self) -> dict[str, object]:
        return {
            "object_type": self.object_type,
            "evidence_id": self.evidence_id,
            "kind": self.kind,
            "status": self.status.value,
            "as_of": _timestamp_text(self.as_of),
            "generated_at": _timestamp_text(self.generated_at),
            "source": self.source,
            "data_date": self.data_date,
            "confidence": self.confidence,
            "is_hard_constraint": self.is_hard_constraint,
            "evidence_refs": list(self.evidence_refs),
            "research_only": True,
        }


@dataclass(frozen=True)
class SourceGate:
    gate_id: str
    status: EvidenceStatus
    reason: str
    evidence_refs: tuple[str, ...]

    def __post_init__(self) -> None:
        object.__setattr__(self, "gate_id", _text(self.gate_id, "gate_id"))
        object.__setattr__(
            self, "status", _coerce_enum(self.status, EvidenceStatus, "status")
        )
        object.__setattr__(self, "reason", _text(self.reason, "reason"))
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "gate_id": self.gate_id,
            "status": self.status.value,
            "reason": self.reason,
            "evidence_refs": list(self.evidence_refs),
        }


@dataclass(frozen=True)
class ActionDirective:
    action_type: ActionType
    classification: Classification
    decision_status: DecisionStatus
    structure_stage: StructureStage
    setup_type: SetupType
    risk_overlay: RiskOverlay
    evidence_status: EvidenceStatus
    generated_at: datetime
    as_of: datetime
    source: str
    data_date: str
    confidence: float
    is_hard_constraint: bool
    evidence_refs: tuple[str, ...]
    executable: bool = False
    research_only: bool = True
    object_type: str = field(default=CANONICAL_OBJECT_TYPES["action_plan"], init=False)

    def __post_init__(self) -> None:
        action_type = validate_action_combination((self.action_type,))
        classification = _coerce_enum(
            self.classification, Classification, "classification"
        )
        decision_status = _coerce_enum(
            self.decision_status, DecisionStatus, "decision_status"
        )
        structure_stage = _coerce_enum(
            self.structure_stage, StructureStage, "structure_stage"
        )
        setup_type = _coerce_enum(self.setup_type, SetupType, "setup_type")
        risk_overlay = _coerce_enum(self.risk_overlay, RiskOverlay, "risk_overlay")
        evidence_status = _coerce_enum(
            self.evidence_status, EvidenceStatus, "evidence_status"
        )
        generated_at = _coerce_timestamp(self.generated_at, "generated_at")
        as_of = _coerce_timestamp(self.as_of, "as_of")
        if generated_at < as_of:
            raise ValueError("generated_at cannot be earlier than as_of")
        if action_type not in _ALLOWED_ACTIONS[classification]:
            raise ValueError(
                f"classification {classification.value} cannot emit action {action_type.value}"
            )
        executable = _coerce_bool(self.executable, "executable")
        if executable and action_type is ActionType.NO_ACTION:
            raise ValueError("no_action cannot be executable")
        if executable and decision_status is DecisionStatus.BLOCKED:
            raise ValueError("blocked decision status cannot emit executable action")
        if executable and evidence_status is not EvidenceStatus.AVAILABLE:
            raise ValueError(
                f"evidence status {evidence_status.value} cannot emit executable action"
            )
        if executable and risk_overlay is RiskOverlay.RISK_VETO:
            raise ValueError("risk_veto cannot emit executable action")
        if self.research_only is not True:
            raise ValueError("research_only must remain true")

        object.__setattr__(self, "action_type", action_type)
        object.__setattr__(self, "classification", classification)
        object.__setattr__(self, "decision_status", decision_status)
        object.__setattr__(self, "structure_stage", structure_stage)
        object.__setattr__(self, "setup_type", setup_type)
        object.__setattr__(self, "risk_overlay", risk_overlay)
        object.__setattr__(self, "evidence_status", evidence_status)
        object.__setattr__(self, "generated_at", generated_at)
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "source", _text(self.source, "source").lower())
        object.__setattr__(self, "data_date", _coerce_date(self.data_date, "data_date"))
        object.__setattr__(
            self,
            "confidence",
            _coerce_float(
                self.confidence,
                field_name="confidence",
                minimum=0.0,
                maximum=1.0,
            ),
        )
        object.__setattr__(
            self,
            "is_hard_constraint",
            _coerce_bool(self.is_hard_constraint, "is_hard_constraint"),
        )
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(self.evidence_refs, field_name="evidence_refs"),
        )
        object.__setattr__(self, "executable", executable)

    def to_dict(self) -> dict[str, object]:
        return {
            "object_type": self.object_type,
            "action_type": self.action_type.value,
            "classification": self.classification.value,
            "decision_status": self.decision_status.value,
            "structure_stage": self.structure_stage.value,
            "setup_type": self.setup_type.value,
            "risk_overlay": self.risk_overlay.value,
            "evidence_status": self.evidence_status.value,
            "generated_at": _timestamp_text(self.generated_at),
            "as_of": _timestamp_text(self.as_of),
            "source": self.source,
            "data_date": self.data_date,
            "confidence": self.confidence,
            "is_hard_constraint": self.is_hard_constraint,
            "evidence_refs": list(self.evidence_refs),
            "executable": self.executable,
            "research_only": True,
        }


__all__ = [
    "ActionDirective",
    "ActionType",
    "CANONICAL_OBJECT_TYPES",
    "Classification",
    "DecisionStatus",
    "EvidenceStatus",
    "RiskOverlay",
    "SetupType",
    "SignalEvidence",
    "SourceGate",
    "StructureStage",
    "UTC",
    "validate_action_combination",
]
