"""Canonical v2 contracts for additive research-only workflows."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import StrEnum
import hashlib
import json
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
        "risk_overlay": "risk_overlay",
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
    TREND_PULLBACK = "trend_pullback"
    TREND_EXTENSION = "trend_extension"
    BREAKDOWN = "breakdown"
    UNKNOWN = "unknown"


class SetupType(StrEnum):
    REVERSAL_STARTER = "reversal_starter"
    MA_PULLBACK_CONFIRM = "ma_pullback_confirm"
    MA20_SUPPORT_RECLAIM = "ma20_support_reclaim"
    TREND_RECLAIM_VWAP = "trend_reclaim_vwap"
    BREAKOUT_FOLLOW = "breakout_follow"
    RANGE_PULLBACK = "range_pullback"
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


class RiskDecisionStatus(StrEnum):
    NONE = "none"
    DOWNGRADE = "downgrade"
    VETO = "veto"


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


class CandidateClassification(StrEnum):
    TODAY_ACTIONABLE = "today_actionable"
    TOMORROW_CONFIRM = "tomorrow_confirm"
    WATCH_ONLY = "watch_only"
    REJECT = "reject"


class ConflictClassification(StrEnum):
    DATA_INTEGRITY = "data_integrity"
    HARD_INVALIDATION = "hard_invalidation"
    EXIT = "exit"
    RISK_VETO = "risk_veto"
    HOLD_MANAGE = "hold_manage"
    CONFIRMED_ENTRY = "confirmed_entry"
    STARTER_ONLY = "starter_only"
    WATCH_ONLY = "watch_only"


class EvidenceKind(StrEnum):
    """The closed set of v2 evidence types (TODO.md:102).

    ``SignalEvidence.kind`` used to be any non-empty string, so a typo in a
    producer silently created a new, never-consumed evidence type.  The family
    is closed and validated on construction.

    Known gap, being closed (P0-3): the production chain now projects each
    signal-input row's real observations into :class:`SignalEvidence` objects
    (``panfeng.automation.evidence.build_signal_evidence``, carried on the
    candidate's ``evidence`` key).  ``RiskAssessment.evidence_families`` keeps
    its coarse rule-family vocabulary deliberately -- it marks which rule
    families contributed a downgrade/veto, which is a different concept from
    the evidence type of an observation, not a vocabulary conflict.
    """

    MARKET = "market"
    SECTOR = "sector"
    STRUCTURE = "structure"
    MOMENTUM = "momentum"
    DIVERGENCE = "divergence"
    CHIP = "chip"
    VOLATILITY = "volatility"
    INTRADAY = "intraday"


class EvidenceStatus(StrEnum):
    AVAILABLE = "available"
    STALE = "stale"
    SINGLE_SOURCE = "single_source"
    DIVERGED = "diverged"
    CONFLICT = "conflict"
    UNAVAILABLE = "unavailable"
    UNKNOWN = "unknown"


class Side(StrEnum):
    """The single trade-direction vocabulary (P0-2: previously eight modules
    each redefined {"buy", "sell"} as literals)."""

    BUY = "buy"
    SELL = "sell"


class Session(StrEnum):
    """The single run-session vocabulary.  The three trading sessions drive
    the data pipeline; ``offline``/``review`` are automation-only modes that
    bypass trading-day guards."""

    PREOPEN = "preopen"
    INTRADAY = "intraday"
    CLOSE = "close"
    OFFLINE = "offline"
    REVIEW = "review"


class MarketRegime(StrEnum):
    """The single market-regime vocabulary (P0-2: previously three modules
    each redefined {"trend", "range", "weak"})."""

    TREND = "trend"
    RANGE = "range"
    WEAK = "weak"


# Direction subsets of ActionType (P0-2: execution_plan, orders, anomaly and
# paper_evidence each kept their own literal frozensets, and the three
# "buy-side" copies disagreed on whether the T buy leg belongs).  Consumers
# pick the subset they mean; membership has one definition here.
BUY_DIRECTION_ACTIONS = frozenset(
    {ActionType.OPEN, ActionType.ADD, ActionType.POSITIVE_T}
)
SELL_DIRECTION_ACTIONS = frozenset(
    {ActionType.REDUCE, ActionType.EXIT, ActionType.INVERSE_T}
)
T_LEG_ACTIONS = frozenset({ActionType.POSITIVE_T, ActionType.INVERSE_T})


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

_ACTION_PLAN_KEYS = frozenset(
    {
        "object_type",
        "action_type",
        "classification",
        "decision_status",
        "structure_stage",
        "setup_type",
        "risk_overlay",
        "evidence_status",
        "generated_at",
        "as_of",
        "source",
        "data_date",
        "confidence",
        "is_hard_constraint",
        "evidence_refs",
        "executable",
        "action_plan_id",
        "candidate_id",
        "account_id",
        "entry_band",
        "no_chase",
        "current_price",
        "chase_forbidden_above",
        "pressure",
        "invalidation",
        "position_precondition",
        "sellable_quantity",
        "locked_quantity",
        "reason_codes",
        "research_only",
    }
)

# TODO.md:114 keys that are part of the canonical field list but optional:
# omitted entirely from ``to_dict`` when unset, never required by ``from_dict``
# (historical artifacts predate them) and not listed in the schema ``required``.
_ACTION_PLAN_OPTIONAL_KEYS = frozenset({"source_gate", "t1_plan"})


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
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _jsonable(to_dict())
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_jsonable(item) for item in value]
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    return value


def _freeze_value(value: Any) -> Any:
    to_dict = getattr(value, "to_dict", None)
    if callable(to_dict):
        return _freeze_value(to_dict())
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


def _timestamp_value(value: object, field_name: str) -> datetime:
    if isinstance(value, datetime):
        return _coerce_timestamp(value, field_name)
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a timezone-aware timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a timezone-aware timestamp") from exc
    return _coerce_timestamp(parsed, field_name)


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


def _coerce_optional_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    return _coerce_float(value, field_name=field_name)


def _coerce_non_negative_int(value: object, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{field_name} must be a non-negative integer")
    return value


def _coerce_entry_band(value: object) -> tuple[float, float] | None:
    if value is None:
        return None
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError("entry_band must contain two numbers")
    return (
        _coerce_float(value[0], field_name="entry_band[0]"),
        _coerce_float(value[1], field_name="entry_band[1]"),
    )


def _coerce_enum(value: object, enum_type: type[EnumT], field_name: str) -> EnumT:
    if isinstance(value, enum_type):
        return value
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a valid {enum_type.__name__}")
    try:
        return enum_type(value)
    except ValueError as exc:
        raise ValueError(f"{field_name} must be a valid {enum_type.__name__}") from exc


# Public parsing surface (P0-2): these coercion helpers are consumed
# cross-module (reports/compat.py, reports/decision_bundle.py,
# regime/market_context.py used to import the underscore-privileged names).
# The underscore spellings stay the internal style; these aliases are the
# published API and the only names other modules may import.
text_value = _text
to_jsonable = _jsonable
freeze_value = _freeze_value
coerce_date = _coerce_date
coerce_float = _coerce_float
coerce_timestamp = _coerce_timestamp
timestamp_text = _timestamp_text
coerce_bool = _coerce_bool
coerce_enum = _coerce_enum


def validate_action_combination(actions: Sequence[ActionType | str]) -> ActionType:
    normalized = tuple(
        _coerce_enum(action, ActionType, "action_type") for action in actions
    )
    if len(normalized) != 1:
        raise ValueError("single canonical action is required")
    return normalized[0]


def _canonical_digest(payload: Mapping[str, Any]) -> str:
    """Stable SHA-256 digest of a canonical DTO's normalized ``to_dict`` form."""
    raw = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


@dataclass(frozen=True)
class SignalEvidence:
    evidence_id: str
    kind: EvidenceKind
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
        object.__setattr__(self, "kind", _coerce_enum(self.kind, EvidenceKind, "kind"))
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
            "kind": self.kind.value,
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

    def digest(self) -> str:
        return _canonical_digest(self.to_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "SignalEvidence":
        if not isinstance(value, Mapping):
            raise ValueError("signal_evidence must be a mapping")
        if value.get("object_type") != CANONICAL_OBJECT_TYPES["signal_evidence"]:
            raise ValueError("object_type must be signal_evidence")
        for required in (
            "evidence_id",
            "kind",
            "status",
            "as_of",
            "generated_at",
            "source",
            "data_date",
            "confidence",
            "is_hard_constraint",
            "evidence_refs",
        ):
            if required not in value:
                raise ValueError(f"signal_evidence missing required field: {required}")
        return cls(
            evidence_id=str(value["evidence_id"]),
            kind=_coerce_enum(value["kind"], EvidenceKind, "kind"),
            status=_coerce_enum(value["status"], EvidenceStatus, "status"),
            as_of=_timestamp_value(value["as_of"], "as_of"),
            generated_at=_timestamp_value(value["generated_at"], "generated_at"),
            source=value.get("source"),  # type: ignore[arg-type]
            data_date=str(value["data_date"]),
            confidence=value.get("confidence"),  # type: ignore[arg-type]
            is_hard_constraint=value.get("is_hard_constraint"),  # type: ignore[arg-type]
            evidence_refs=tuple(value["evidence_refs"]),
            research_only=value.get("research_only", True),
        )


@dataclass(frozen=True)
class SourceGate:
    gate_id: str
    status: EvidenceStatus
    reason: str
    evidence_refs: tuple[str, ...]
    reason_codes: tuple[str, ...] = ()
    source_identity: tuple[str, ...] = ()
    last_success_at: datetime | None = None
    data_date: str | None = None
    adjustment_mode: str | None = None
    error_refs: tuple[str, ...] = ()
    object_type: str = field(default="source_gate", init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "gate_id", _text(self.gate_id, "gate_id"))
        object.__setattr__(
            self, "status", _coerce_enum(self.status, EvidenceStatus, "status")
        )
        object.__setattr__(self, "reason", _text(self.reason, "reason"))
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(
                self.evidence_refs,
                field_name="evidence_refs",
                allow_empty=True,
            ),
        )
        object.__setattr__(
            self,
            "reason_codes",
            _string_tuple(
                self.reason_codes, field_name="reason_codes", allow_empty=True
            ),
        )
        object.__setattr__(
            self,
            "source_identity",
            _string_tuple(
                self.source_identity,
                field_name="source_identity",
                allow_empty=True,
            ),
        )
        object.__setattr__(
            self,
            "last_success_at",
            None
            if self.last_success_at is None
            else _coerce_timestamp(self.last_success_at, "last_success_at"),
        )
        object.__setattr__(
            self,
            "data_date",
            None
            if self.data_date is None
            else _coerce_date(self.data_date, "data_date"),
        )
        object.__setattr__(
            self,
            "adjustment_mode",
            None
            if self.adjustment_mode is None
            else _text(self.adjustment_mode, "adjustment_mode"),
        )
        object.__setattr__(
            self,
            "error_refs",
            _string_tuple(self.error_refs, field_name="error_refs", allow_empty=True),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "gate_id": self.gate_id,
            "status": self.status.value,
            "reason": self.reason,
            "evidence_refs": list(self.evidence_refs),
            "reason_codes": list(self.reason_codes),
            "source_identity": list(self.source_identity),
            "last_success_at": (
                None
                if self.last_success_at is None
                else _timestamp_text(self.last_success_at)
            ),
            "data_date": self.data_date,
            "adjustment_mode": self.adjustment_mode,
            "error_refs": list(self.error_refs),
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "SourceGate":
        if not isinstance(value, Mapping):
            raise ValueError("source_gate must be a mapping")
        for required in ("gate_id", "status", "reason", "evidence_refs"):
            if required not in value:
                raise ValueError(f"source_gate missing required field: {required}")
        return cls(
            gate_id=str(value["gate_id"]),
            status=_coerce_enum(value["status"], EvidenceStatus, "status"),
            reason=str(value["reason"]),
            evidence_refs=tuple(value["evidence_refs"]),  # type: ignore[arg-type]
            reason_codes=tuple(value.get("reason_codes", ())),  # type: ignore[arg-type]
            source_identity=tuple(value.get("source_identity", ())),  # type: ignore[arg-type]
            last_success_at=(
                None
                if value.get("last_success_at") is None
                else _timestamp_value(value["last_success_at"], "last_success_at")
            ),
            data_date=value.get("data_date"),  # type: ignore[arg-type]
            adjustment_mode=value.get("adjustment_mode"),  # type: ignore[arg-type]
            error_refs=tuple(value.get("error_refs", ())),  # type: ignore[arg-type]
        )

    def digest(self) -> str:
        return _canonical_digest(self.to_dict())


@dataclass(frozen=True)
class RiskAssessment:
    status: RiskDecisionStatus
    overlay: RiskOverlay
    reason_codes: tuple[str, ...]
    evidence_families: tuple[str, ...]
    evidence_refs: tuple[str, ...] = ()
    hard_veto: bool = False
    generated_at: datetime | None = None
    source_gate: SourceGate | None = None
    action_before: ActionType | None = None
    action_after: ActionType | None = None
    research_only: bool = True
    object_type: str = field(default=CANONICAL_OBJECT_TYPES["risk_overlay"], init=False)

    def __post_init__(self) -> None:
        status = _coerce_enum(self.status, RiskDecisionStatus, "risk status")
        overlay = _coerce_enum(self.overlay, RiskOverlay, "risk overlay")
        reason_codes = _string_tuple(
            self.reason_codes, field_name="reason_codes", allow_empty=True
        )
        evidence_families = _string_tuple(
            self.evidence_families,
            field_name="evidence_families",
            allow_empty=True,
        )
        evidence_refs = _string_tuple(
            self.evidence_refs, field_name="evidence_refs", allow_empty=True
        )
        hard_veto = _coerce_bool(self.hard_veto, "hard_veto")
        generated_at = (
            None
            if self.generated_at is None
            else _coerce_timestamp(self.generated_at, "generated_at")
        )
        if self.source_gate is not None and not isinstance(
            self.source_gate, SourceGate
        ):
            raise ValueError("source_gate must be a SourceGate")
        if (self.action_before is None) != (self.action_after is None):
            raise ValueError("action_before and action_after must be provided together")
        action_before = (
            None
            if self.action_before is None
            else _coerce_enum(self.action_before, ActionType, "action_before")
        )
        action_after = (
            None
            if self.action_after is None
            else _coerce_enum(self.action_after, ActionType, "action_after")
        )
        if status is RiskDecisionStatus.NONE and overlay is not RiskOverlay.NONE:
            raise ValueError("risk status none requires overlay none")
        if overlay is RiskOverlay.RISK_VETO and status is not RiskDecisionStatus.VETO:
            raise ValueError("risk_veto overlay requires veto status")
        if status is RiskDecisionStatus.VETO and overlay is not RiskOverlay.RISK_VETO:
            raise ValueError("risk veto status requires risk_veto overlay")
        if status is RiskDecisionStatus.DOWNGRADE and overlay not in {
            RiskOverlay.ACCELERATION_RISK,
            RiskOverlay.DIVERGENCE_WARNING,
            RiskOverlay.DISTRIBUTION_WARNING,
        }:
            raise ValueError("risk downgrade requires a warning overlay")
        if hard_veto != (status is RiskDecisionStatus.VETO):
            raise ValueError("hard_veto must match veto status")
        if status is not RiskDecisionStatus.NONE and not reason_codes:
            raise ValueError("risk downgrade or veto requires reason codes")
        if self.research_only is not True:
            raise ValueError("research_only must remain true")
        object.__setattr__(self, "status", status)
        object.__setattr__(self, "overlay", overlay)
        object.__setattr__(self, "reason_codes", reason_codes)
        object.__setattr__(self, "evidence_families", evidence_families)
        object.__setattr__(self, "evidence_refs", evidence_refs)
        object.__setattr__(self, "hard_veto", hard_veto)
        object.__setattr__(self, "generated_at", generated_at)
        object.__setattr__(self, "action_before", action_before)
        object.__setattr__(self, "action_after", action_after)

    def to_dict(self) -> dict[str, object]:
        return {
            "object_type": self.object_type,
            "status": self.status.value,
            "overlay": self.overlay.value,
            "reason_codes": list(self.reason_codes),
            "evidence_families": list(self.evidence_families),
            "evidence_refs": list(self.evidence_refs),
            "hard_veto": self.hard_veto,
            "generated_at": (
                None
                if self.generated_at is None
                else _timestamp_text(self.generated_at)
            ),
            "source_gate": (
                None if self.source_gate is None else self.source_gate.to_dict()
            ),
            "action_before": (
                None if self.action_before is None else self.action_before.value
            ),
            "action_after": (
                None if self.action_after is None else self.action_after.value
            ),
            "research_only": True,
        }

    def digest(self) -> str:
        return _canonical_digest(self.to_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "RiskAssessment":
        if not isinstance(value, Mapping):
            raise ValueError("risk assessment must be a mapping")
        if value.get("object_type") != CANONICAL_OBJECT_TYPES["risk_overlay"]:
            raise ValueError("object_type must be risk_overlay")
        for required in ("status", "overlay", "reason_codes", "evidence_families"):
            if required not in value:
                raise ValueError(f"risk assessment missing required field: {required}")
        source_gate = value.get("source_gate")
        action_before = value.get("action_before")
        action_after = value.get("action_after")
        return cls(
            status=_coerce_enum(value["status"], RiskDecisionStatus, "status"),
            overlay=_coerce_enum(value["overlay"], RiskOverlay, "overlay"),
            reason_codes=tuple(value["reason_codes"]),
            evidence_families=tuple(value["evidence_families"]),
            evidence_refs=tuple(value.get("evidence_refs", ())),
            hard_veto=value.get("hard_veto", False),
            generated_at=(
                None
                if value.get("generated_at") is None
                else _timestamp_value(value["generated_at"], "generated_at")
            ),
            source_gate=(
                None if source_gate is None else SourceGate.from_dict(source_gate)
            ),
            action_before=(
                None
                if action_before is None
                else _coerce_enum(action_before, ActionType, "action_before")
            ),
            action_after=(
                None
                if action_after is None
                else _coerce_enum(action_after, ActionType, "action_after")
            ),
            research_only=value.get("research_only", True),
        )


@dataclass(frozen=True)
class ActionPlan:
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
    action_plan_id: str | None = None
    candidate_id: str | None = None
    account_id: str | None = None
    entry_band: tuple[float, float] | None = None
    no_chase: bool = False
    current_price: float | None = None
    chase_forbidden_above: float | None = None
    pressure: float | None = None
    invalidation: float | None = None
    position_precondition: str | None = None
    sellable_quantity: int = 0
    locked_quantity: int = 0
    source_gate: SourceGate | None = None
    t1_plan: Mapping[str, Mapping[str, Any]] | None = None
    reason_codes: tuple[str, ...] = ()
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
        action_plan_id = (
            None
            if self.action_plan_id is None
            else _text(self.action_plan_id, "action_plan_id")
        )
        candidate_id = (
            None
            if self.candidate_id is None
            else _text(self.candidate_id, "candidate_id")
        )
        account_id = (
            None if self.account_id is None else _text(self.account_id, "account_id")
        )
        entry_band = _coerce_entry_band(self.entry_band)
        no_chase = _coerce_bool(self.no_chase, "no_chase")
        current_price = _coerce_optional_float(self.current_price, "current_price")
        chase_forbidden_above = _coerce_optional_float(
            self.chase_forbidden_above, "chase_forbidden_above"
        )
        pressure = _coerce_optional_float(self.pressure, "pressure")
        invalidation = _coerce_optional_float(self.invalidation, "invalidation")
        position_precondition = (
            None
            if self.position_precondition is None
            else _text(self.position_precondition, "position_precondition")
        )
        sellable_quantity = _coerce_non_negative_int(
            self.sellable_quantity, "sellable_quantity"
        )
        locked_quantity = _coerce_non_negative_int(
            self.locked_quantity, "locked_quantity"
        )
        if self.source_gate is not None and not isinstance(
            self.source_gate, SourceGate
        ):
            raise ValueError("source_gate must be a SourceGate or None")
        if self.t1_plan is not None:
            if not isinstance(self.t1_plan, Mapping):
                raise ValueError("t1_plan must be a mapping or None")
            normalized_t1: dict[str, dict[str, Any]] = {}
            for scenario_kind, scenario in self.t1_plan.items():
                if not isinstance(scenario_kind, str) or not scenario_kind.strip():
                    raise ValueError("t1_plan keys must be non-empty strings")
                if not isinstance(scenario, Mapping):
                    raise ValueError("t1_plan scenarios must be mappings")
                normalized_t1[scenario_kind] = dict(scenario)
            t1_plan: Mapping[str, Mapping[str, Any]] | None = normalized_t1
        else:
            t1_plan = None
        reason_codes = _string_tuple(
            self.reason_codes,
            field_name="reason_codes",
            allow_empty=True,
        )
        buy_action = action_type in {ActionType.OPEN, ActionType.ADD}
        if executable and action_plan_id is None:
            raise ValueError("executable action requires action_plan_id")
        if executable and decision_status is DecisionStatus.PARTIAL:
            raise ValueError("partial decision status cannot emit executable action")
        if buy_action:
            if entry_band is None or pressure is None or invalidation is None:
                if executable:
                    raise ValueError("executable buy requires complete action levels")
                reason_codes = tuple(
                    dict.fromkeys(reason_codes + ("required_action_levels_missing",))
                )
            elif not (invalidation < entry_band[0] <= entry_band[1] < pressure):
                reason_codes = tuple(
                    dict.fromkeys(reason_codes + ("invalid_action_levels",))
                )
        if entry_band is not None and entry_band[0] > entry_band[1]:
            reason_codes = tuple(dict.fromkeys(reason_codes + ("invalid_entry_band",)))
        if (
            no_chase
            and current_price is not None
            and chase_forbidden_above is not None
            and current_price >= chase_forbidden_above
        ):
            reason_codes = tuple(dict.fromkeys(reason_codes + ("chase_forbidden",)))
        if reason_codes:
            executable = False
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
            _string_tuple(
                self.evidence_refs,
                field_name="evidence_refs",
                allow_empty=not executable,
            ),
        )
        object.__setattr__(self, "executable", executable)
        object.__setattr__(self, "action_plan_id", action_plan_id)
        object.__setattr__(self, "candidate_id", candidate_id)
        object.__setattr__(self, "account_id", account_id)
        object.__setattr__(self, "entry_band", entry_band)
        object.__setattr__(self, "no_chase", no_chase)
        object.__setattr__(self, "current_price", current_price)
        object.__setattr__(self, "chase_forbidden_above", chase_forbidden_above)
        object.__setattr__(self, "pressure", pressure)
        object.__setattr__(self, "invalidation", invalidation)
        object.__setattr__(self, "position_precondition", position_precondition)
        object.__setattr__(self, "sellable_quantity", sellable_quantity)
        object.__setattr__(self, "locked_quantity", locked_quantity)
        object.__setattr__(self, "source_gate", self.source_gate)
        object.__setattr__(self, "t1_plan", t1_plan)
        object.__setattr__(self, "reason_codes", reason_codes)

    @property
    def action(self) -> str:
        return self.action_type.value

    def to_dict(self) -> dict[str, object]:
        # Re-checked here, at the boundary where the plan is published, because
        # ``__post_init__`` is not the only writer: this module itself uses
        # ``object.__setattr__`` to normalise fields, so a tampered or
        # hand-constructed object can reach a serializer carrying a flag the
        # constructor would have refused.  The report is what ships, so the
        # report is where the claim has to hold.
        if self.research_only is not True:
            raise ValueError("research_only must remain true")
        result: dict[str, object] = {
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
            "action_plan_id": self.action_plan_id,
            "candidate_id": self.candidate_id,
            "account_id": self.account_id,
            "entry_band": None if self.entry_band is None else list(self.entry_band),
            "no_chase": self.no_chase,
            "current_price": self.current_price,
            "chase_forbidden_above": self.chase_forbidden_above,
            "pressure": self.pressure,
            "invalidation": self.invalidation,
            "position_precondition": self.position_precondition,
            "sellable_quantity": self.sellable_quantity,
            "locked_quantity": self.locked_quantity,
            "reason_codes": list(self.reason_codes),
            "research_only": True,
        }
        # TODO.md:114 optional keys: omitted entirely when unset so plans built
        # before these fields existed serialize byte-identically.
        if self.source_gate is not None:
            result["source_gate"] = self.source_gate.to_dict()
        if self.t1_plan is not None:
            result["t1_plan"] = {
                kind: dict(scenario) for kind, scenario in self.t1_plan.items()
            }
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "ActionPlan":
        if not isinstance(value, Mapping):
            raise ValueError("action plan must be an object")
        keys = set(value)
        unknown = sorted(keys - _ACTION_PLAN_KEYS - _ACTION_PLAN_OPTIONAL_KEYS)
        if unknown:
            raise ValueError(
                f"action plan contains unknown fields: {', '.join(unknown)}"
            )
        missing = sorted(_ACTION_PLAN_KEYS - keys)
        if missing:
            raise ValueError(
                f"action plan missing required fields: {', '.join(missing)}"
            )
        if value.get("object_type") != CANONICAL_OBJECT_TYPES["action_plan"]:
            raise ValueError("object_type must be action_plan")
        if (
            not isinstance(value.get("action_plan_id"), str)
            or not str(value.get("action_plan_id")).strip()
        ):
            raise ValueError("action_plan_id must be a non-empty string")
        return cls(
            action_type=_coerce_enum(
                value.get("action_type"), ActionType, "action_type"
            ),
            classification=_coerce_enum(
                value.get("classification"), Classification, "classification"
            ),
            decision_status=_coerce_enum(
                value.get("decision_status"), DecisionStatus, "decision_status"
            ),
            structure_stage=_coerce_enum(
                value.get("structure_stage"), StructureStage, "structure_stage"
            ),
            setup_type=_coerce_enum(value.get("setup_type"), SetupType, "setup_type"),
            risk_overlay=_coerce_enum(
                value.get("risk_overlay"), RiskOverlay, "risk_overlay"
            ),
            evidence_status=_coerce_enum(
                value.get("evidence_status"), EvidenceStatus, "evidence_status"
            ),
            generated_at=_timestamp_value(value.get("generated_at"), "generated_at"),
            as_of=_timestamp_value(value.get("as_of"), "as_of"),
            source=value.get("source"),  # type: ignore[arg-type]
            data_date=value.get("data_date"),  # type: ignore[arg-type]
            confidence=value.get("confidence"),  # type: ignore[arg-type]
            is_hard_constraint=value.get("is_hard_constraint"),  # type: ignore[arg-type]
            evidence_refs=tuple(value.get("evidence_refs", ())),  # type: ignore[arg-type]
            executable=value.get("executable"),  # type: ignore[arg-type]
            action_plan_id=value.get("action_plan_id"),  # type: ignore[arg-type]
            candidate_id=value.get("candidate_id"),  # type: ignore[arg-type]
            account_id=value.get("account_id"),  # type: ignore[arg-type]
            entry_band=value.get("entry_band"),  # type: ignore[arg-type]
            no_chase=value.get("no_chase", False),  # type: ignore[arg-type]
            current_price=value.get("current_price"),  # type: ignore[arg-type]
            chase_forbidden_above=value.get("chase_forbidden_above"),  # type: ignore[arg-type]
            pressure=value.get("pressure"),  # type: ignore[arg-type]
            invalidation=value.get("invalidation"),  # type: ignore[arg-type]
            position_precondition=value.get("position_precondition"),  # type: ignore[arg-type]
            sellable_quantity=value.get("sellable_quantity", 0),  # type: ignore[arg-type]
            locked_quantity=value.get("locked_quantity", 0),  # type: ignore[arg-type]
            source_gate=(
                None
                if value.get("source_gate") is None
                else SourceGate.from_dict(value["source_gate"])  # type: ignore[arg-type]
            ),
            t1_plan=value.get("t1_plan"),  # type: ignore[arg-type]
            reason_codes=tuple(value.get("reason_codes", ())),  # type: ignore[arg-type]
            research_only=value.get("research_only", True),  # type: ignore[arg-type]
        )

    def digest(self) -> str:
        raw = json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


ActionDirective = ActionPlan


def action_plan_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 ActionPlan",
        "type": "object",
        "additionalProperties": False,
        "required": sorted(_ACTION_PLAN_KEYS),
        "properties": {
            "object_type": {"const": "action_plan"},
            "action_plan_id": {"type": "string", "minLength": 1},
            "candidate_id": {"type": ["string", "null"]},
            "account_id": {"type": ["string", "null"]},
            "action_type": {"enum": [item.value for item in ActionType]},
            "classification": {"enum": [item.value for item in Classification]},
            "decision_status": {"enum": [item.value for item in DecisionStatus]},
            "structure_stage": {"enum": [item.value for item in StructureStage]},
            "setup_type": {"enum": [item.value for item in SetupType]},
            "risk_overlay": {"enum": [item.value for item in RiskOverlay]},
            "evidence_status": {"enum": [item.value for item in EvidenceStatus]},
            "generated_at": {"type": "string", "format": "date-time"},
            "as_of": {"type": "string", "format": "date-time"},
            "source": {"type": "string", "minLength": 1},
            "data_date": {"type": "string", "format": "date"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "is_hard_constraint": {"type": "boolean"},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "executable": {"type": "boolean"},
            "entry_band": {
                "type": ["array", "null"],
                "minItems": 2,
                "maxItems": 2,
                "items": {"type": "number"},
            },
            "no_chase": {"type": "boolean"},
            "current_price": {"type": ["number", "null"]},
            "chase_forbidden_above": {"type": ["number", "null"]},
            "pressure": {"type": ["number", "null"]},
            "invalidation": {"type": ["number", "null"]},
            "position_precondition": {"type": ["string", "null"]},
            "sellable_quantity": {"type": "integer", "minimum": 0},
            "locked_quantity": {"type": "integer", "minimum": 0},
            "source_gate": {"type": "object"},
            "t1_plan": {
                "type": "object",
                "additionalProperties": {"type": "object"},
            },
            "reason_codes": {"type": "array", "items": {"type": "string"}},
            "research_only": {"const": True},
        },
    }


_HOLDING_ACCOUNT_RECONCILIATION = frozenset(
    {"pending", "reconciled", "mismatch", "unknown"}
)


def _coerce_decimal(value: object, field_name: str) -> Decimal:
    """Exact-quantity decimal for account amounts; float is rejected on purpose."""
    if isinstance(value, Decimal):
        result = value
    elif isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError(f"{field_name} must be a decimal")
    else:
        try:
            result = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError(f"{field_name} must be a decimal") from exc
    if not result.is_finite():
        raise ValueError(f"{field_name} must be finite")
    return result


def _decimal_text(value: Decimal) -> str:
    text = format(value, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


@dataclass(frozen=True)
class HoldingAccount:
    """Canonical reconciled account snapshot (TODO.md:112).

    Migrated verbatim from the portfolio layer (``portfolio/account.py``) on
    2026-10-09 so the contract entry holds exactly one definition and the
    portfolio repository imports it from here.  Amounts stay ``Decimal`` on
    purpose -- cash and risk budget are exact quantities, not measurements.

    Persistence note: ``portfolio/account.py`` stores ``sha256(to_dict())`` as
    the row ``content_hash``, so ``to_dict`` (text decimals, UTC ISO snapshot
    timestamp, this exact key set) must stay byte-identical -- changing it
    would invalidate every persisted digest.  Reconciliation traceability rides
    on ``reconciliation_status`` + the versioned transaction ledger rows; the
    per-lot view is the separate ``PositionLot`` contract.
    """

    account_id: str
    starting_cash: Decimal
    cash_available: Decimal
    cash_reserved: Decimal
    total_equity: Decimal
    risk_budget: Decimal
    used_risk_budget: Decimal
    snapshot_at: datetime
    version: int
    reconciliation_status: str
    # 2026-12-25 两层风险预算 + 回撤熔断基准：
    #   * ``risk_budget`` = 单笔风险预算（权益 × 1%）；
    #   * ``total_risk_budget`` = 总在场风险帽（权益 × 3%），缺省回退为
    #     ``risk_budget``（旧 payload/旧契约语义：单笔与总帽混用，fail-closed）；
    #   * ``peak_equity`` = 历史峰值权益，缺省回退为 ``total_equity``（不从
    #     无记录的历史里编造回撤）。
    # ``used_risk_budget`` 是按持仓成本到当前有效结构止损（含上移后的止损线）
    # 重述的本金在险事实，
    # 不是"已被批准的额度"，因此不再用帽做字段级硬约束；帽在预算/下单层
    # 对新开仓生效。
    peak_equity: Decimal | None = None
    total_risk_budget: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.account_id, str) or not self.account_id.strip():
            raise ValueError("account_id must not be empty")
        for field_name in (
            "starting_cash",
            "cash_available",
            "cash_reserved",
            "total_equity",
            "risk_budget",
            "used_risk_budget",
        ):
            coerced = _coerce_decimal(getattr(self, field_name), field_name)
            if coerced < 0:
                raise ValueError(f"{field_name} must be non-negative")
            object.__setattr__(self, field_name, coerced)
        if self.cash_reserved > self.cash_available:
            raise ValueError("cash_reserved cannot exceed cash_available")
        if self.peak_equity is None:
            peak = self.total_equity
        else:
            peak = _coerce_decimal(self.peak_equity, "peak_equity")
            if peak < 0:
                raise ValueError("peak_equity must be non-negative")
            if peak < self.total_equity:
                raise ValueError("peak_equity cannot be below total_equity")
        object.__setattr__(self, "peak_equity", peak)
        if self.total_risk_budget is None:
            total_budget = self.risk_budget
        else:
            total_budget = _coerce_decimal(self.total_risk_budget, "total_risk_budget")
            if total_budget < 0:
                raise ValueError("total_risk_budget must be non-negative")
        object.__setattr__(self, "total_risk_budget", total_budget)
        if (
            not isinstance(self.snapshot_at, datetime)
            or self.snapshot_at.tzinfo is None
            or self.snapshot_at.utcoffset() is None
        ):
            raise ValueError("snapshot_at must be timezone-aware")
        if isinstance(self.version, bool) or not isinstance(self.version, int):
            raise ValueError("version must be a positive integer")
        if self.version < 1:
            raise ValueError("version must be a positive integer")
        if self.reconciliation_status not in _HOLDING_ACCOUNT_RECONCILIATION:
            raise ValueError("unsupported reconciliation_status")

    def to_dict(self) -> dict[str, object]:
        return {
            "account_id": self.account_id,
            "starting_cash": _decimal_text(self.starting_cash),
            "cash_available": _decimal_text(self.cash_available),
            "cash_reserved": _decimal_text(self.cash_reserved),
            "total_equity": _decimal_text(self.total_equity),
            "risk_budget": _decimal_text(self.risk_budget),
            "total_risk_budget": _decimal_text(self.total_risk_budget),  # type: ignore[arg-type]
            "used_risk_budget": _decimal_text(self.used_risk_budget),
            "peak_equity": _decimal_text(self.peak_equity),  # type: ignore[arg-type]
            "snapshot_at": self.snapshot_at.astimezone(timezone.utc).isoformat(),
            "version": self.version,
            "reconciliation_status": self.reconciliation_status,
        }

    def digest(self) -> str:
        return _canonical_digest(self.to_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "HoldingAccount":
        if not isinstance(value, Mapping):
            raise ValueError("holding_account must be a mapping")
        for required in (
            "account_id",
            "starting_cash",
            "cash_available",
            "total_equity",
            "risk_budget",
            "snapshot_at",
            "version",
            "reconciliation_status",
        ):
            if required not in value:
                raise ValueError(f"holding_account missing required field: {required}")
        version = value["version"]
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise ValueError("version must be a positive integer")
        peak_value = value.get("peak_equity")
        total_budget_value = value.get("total_risk_budget")
        return cls(
            account_id=str(value["account_id"]),
            starting_cash=_coerce_decimal(value["starting_cash"], "starting_cash"),
            cash_available=_coerce_decimal(value["cash_available"], "cash_available"),
            cash_reserved=_coerce_decimal(
                value.get("cash_reserved", "0"), "cash_reserved"
            ),
            total_equity=_coerce_decimal(value["total_equity"], "total_equity"),
            risk_budget=_coerce_decimal(value["risk_budget"], "risk_budget"),
            used_risk_budget=_coerce_decimal(
                value.get("used_risk_budget", "0"), "used_risk_budget"
            ),
            snapshot_at=_timestamp_value(value["snapshot_at"], "snapshot_at"),
            version=version,
            reconciliation_status=str(value["reconciliation_status"]),
            peak_equity=None
            if peak_value is None
            else _coerce_decimal(peak_value, "peak_equity"),
            total_risk_budget=None
            if total_budget_value is None
            else _coerce_decimal(total_budget_value, "total_risk_budget"),
        )


# The single source of the position-role vocabulary.  The canonical values are
# the long forms the ledger persists; the short forms are accepted aliases and
# are normalised on entry (P0-2: previously "core"/"trading" lived here while
# the ledger canonicalised to "core_position"/"trading_position" and
# review_stats invented a third set -- three vocabularies for one concept).
POSITION_LOT_ROLES = frozenset({"core_position", "trading_position"})
POSITION_ROLE_ALIASES = {
    "core": "core_position",
    "trading": "trading_position",
}

POSITION_LOT_HORIZONS = frozenset(
    {"cycle_position", "swing_position", "tactical_position"}
)
# Historical alias that predates the canonical vocabulary; accepted on entry,
# normalised to ``cycle_position`` (P0-2: position_state/position_gate used to
# carry their own frozenset containing this out-of-vocabulary value).
HORIZON_ALIASES = {
    "long_position": "cycle_position",
}

_POSITION_LOT_STATUSES = frozenset({"open", "closed"})
_POSITION_LOT_RECONCILIATION = frozenset(
    {"pending", "reconciled", "mismatch", "unknown"}
)


def canonical_position_role(value: object) -> str:
    """Normalise any accepted role spelling to the canonical long form."""
    role = _text(value, "role")
    return POSITION_ROLE_ALIASES.get(role, role)


def canonical_holding_horizon(value: object) -> str:
    """Normalise any accepted horizon spelling to the canonical form."""
    horizon = _text(value, "holding_horizon")
    return HORIZON_ALIASES.get(horizon, horizon)


@dataclass(frozen=True)
class PositionLot:
    """Canonical per-lot holding record (TODO.md:112).

    P0-2 gap: ``holding_account`` / ``position_lot`` had no canonical DTO at the
    contract entry.  ``HoldingAccount`` has since been migrated verbatim from
    the portfolio layer onto the contract entry; the operational ``Lot`` (and
    its DB persistence) still lives in ``portfolio/ledger.py`` and the main
    chain still carries lots as anonymous dicts -- this is the contract that
    object must satisfy: unified fields plus transaction and reconciliation
    source traceability (``transaction_id`` / ``source_action_id`` /
    ``reconciliation_source`` / ``reconciliation_status``).

    ``cost_basis`` is recorded for P&L and portfolio management only -- it never
    participates in identity, sellability or reconciliation decisions; those run
    off ``price`` / ``available_on`` / the ledger's own consumptions.

    Naming note: the canonical class is ``PositionLot`` (not the portfolio's
    ``Lot``) so the contract-entry name does not collide with the operational
    type; migrating the portfolio layer onto this DTO is the single-entry
    follow-up (TODO.md:112 wiring), deliberately not bundled into the same
    change that defines the contract.
    """

    lot_id: str
    account_id: str
    symbol: str
    quantity: int
    price: float
    executed_at: datetime
    strategy_id: str
    role: str  # canonical: "core_position" | "trading_position" ("core"/"trading" accepted as aliases)
    reconciliation_source: str
    reconciliation_status: str  # pending | reconciled | mismatch | unknown
    asset_type: str = "stock"
    available_on: str | None = None  # ISO date; None = not sellable yet
    opened_quantity: int | None = None
    holding_horizon: str = "swing_position"
    status: str = "open"  # "open" | "closed"
    transaction_id: str | None = None
    source_action_id: str | None = None
    cost_basis: float | None = None  # P&L / management only
    evidence_refs: tuple[str, ...] = ()
    version: int = 2
    object_type: str = field(default=CANONICAL_OBJECT_TYPES["position_lot"], init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "lot_id", _text(self.lot_id, "lot_id"))
        object.__setattr__(self, "account_id", _text(self.account_id, "account_id"))
        object.__setattr__(self, "symbol", _text(self.symbol, "symbol"))
        object.__setattr__(self, "strategy_id", _text(self.strategy_id, "strategy_id"))
        object.__setattr__(
            self,
            "reconciliation_source",
            _text(self.reconciliation_source, "reconciliation_source"),
        )
        if isinstance(self.quantity, bool) or not isinstance(self.quantity, int):
            raise ValueError("quantity must be an integer")
        if self.quantity <= 0:
            raise ValueError("quantity must be positive")
        object.__setattr__(
            self,
            "price",
            _coerce_float(self.price, field_name="price", minimum=0.0, maximum=None),
        )
        object.__setattr__(
            self, "executed_at", _timestamp_value(self.executed_at, "executed_at")
        )
        if isinstance(self.role, str):
            object.__setattr__(self, "role", canonical_position_role(self.role))
        if self.role not in POSITION_LOT_ROLES:
            raise ValueError("role must be core_position or trading_position")
        if isinstance(self.holding_horizon, str):
            object.__setattr__(
                self, "holding_horizon", canonical_holding_horizon(self.holding_horizon)
            )
        if self.holding_horizon not in POSITION_LOT_HORIZONS:
            raise ValueError("unsupported holding_horizon")
        if self.status not in _POSITION_LOT_STATUSES:
            raise ValueError("lot status must be open or closed")
        if self.reconciliation_status not in _POSITION_LOT_RECONCILIATION:
            raise ValueError("unsupported reconciliation_status")
        if self.available_on is not None:
            object.__setattr__(
                self, "available_on", _coerce_date(self.available_on, "available_on")
            )
        if self.opened_quantity is not None:
            object.__setattr__(
                self,
                "opened_quantity",
                _coerce_non_negative_int(self.opened_quantity, "opened_quantity"),
            )
        if self.transaction_id is not None:
            object.__setattr__(
                self, "transaction_id", _text(self.transaction_id, "transaction_id")
            )
        if self.source_action_id is not None:
            object.__setattr__(
                self,
                "source_action_id",
                _text(self.source_action_id, "source_action_id"),
            )
        if self.cost_basis is not None:
            object.__setattr__(
                self,
                "cost_basis",
                _coerce_float(
                    self.cost_basis, field_name="cost_basis", minimum=0.0, maximum=None
                ),
            )
        object.__setattr__(
            self,
            "evidence_refs",
            _string_tuple(
                self.evidence_refs, field_name="evidence_refs", allow_empty=True
            ),
        )
        if not isinstance(self.version, int) or isinstance(self.version, bool):
            raise ValueError("version must be an integer")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "object_type": self.object_type,
            "lot_id": self.lot_id,
            "account_id": self.account_id,
            "symbol": self.symbol,
            "asset_type": self.asset_type,
            "quantity": self.quantity,
            "price": self.price,
            "executed_at": _timestamp_text(self.executed_at),
            "strategy_id": self.strategy_id,
            "role": self.role,
            "reconciliation_source": self.reconciliation_source,
            "reconciliation_status": self.reconciliation_status,
            "holding_horizon": self.holding_horizon,
            "status": self.status,
            "version": self.version,
        }
        if self.available_on is not None:
            result["available_on"] = self.available_on
        if self.opened_quantity is not None:
            result["opened_quantity"] = self.opened_quantity
        if self.transaction_id is not None:
            result["transaction_id"] = self.transaction_id
        if self.source_action_id is not None:
            result["source_action_id"] = self.source_action_id
        if self.cost_basis is not None:
            result["cost_basis"] = self.cost_basis
        if self.evidence_refs:
            result["evidence_refs"] = list(self.evidence_refs)
        return result

    def digest(self) -> str:
        return _canonical_digest(self.to_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "PositionLot":
        if not isinstance(value, Mapping):
            raise ValueError("position_lot must be a mapping")
        if value.get("object_type") != CANONICAL_OBJECT_TYPES["position_lot"]:
            raise ValueError("object_type must be position_lot")
        for required in (
            "lot_id",
            "account_id",
            "symbol",
            "quantity",
            "price",
            "executed_at",
            "strategy_id",
            "role",
            "reconciliation_source",
            "reconciliation_status",
        ):
            if required not in value:
                raise ValueError(f"position_lot missing required field: {required}")
        return cls(
            lot_id=str(value["lot_id"]),
            account_id=str(value["account_id"]),
            symbol=str(value["symbol"]),
            quantity=value["quantity"],
            price=value["price"],
            executed_at=value["executed_at"],
            strategy_id=str(value["strategy_id"]),
            role=str(value["role"]),
            reconciliation_source=str(value["reconciliation_source"]),
            reconciliation_status=str(value["reconciliation_status"]),
            asset_type=value.get("asset_type", "stock"),
            available_on=value.get("available_on"),
            opened_quantity=value.get("opened_quantity"),
            holding_horizon=value.get("holding_horizon", "swing_position"),
            status=value.get("status", "open"),
            transaction_id=value.get("transaction_id"),
            source_action_id=value.get("source_action_id"),
            cost_basis=value.get("cost_basis"),
            evidence_refs=tuple(value.get("evidence_refs", ())),
            version=value.get("version", 2),
        )


@dataclass(frozen=True)
class ReviewRecord:
    """Canonical lifecycle record tying a decision run to its post-hoc review.

    The decision chain emits this in a ``pending`` (or ``blocked``) state as the
    output of its review/lifecycle layer; the separate ``tools/review_signals.py``
    fills in ``outcome`` once realized bars exist.  ``review_record`` is already a
    registered canonical object type, so this is the contract that object must
    satisfy (P0-1 gap: the review/lifecycle layer had no DTO, only an anonymous
    inline dict in the bundle builder).

    P0-2 (TODO.md:113): the canonical record now carries the full audit surface -
    the bound candidate / action-plan identity, the expected vs actual path, the
    miss attribution (data / strategy / execution), the lessons, the original
    ``DecisionBundle`` summary it reviews, the realized market-source traceability,
    the review period and a schema ``version``.  Fields that only exist after the
    fact stay optional so a ``pending`` record serializes without them.
    """

    review_id: str
    decision_run_id: str
    status: str  # "pending" | "blocked" | "completed"
    reason_codes: tuple[str, ...] = ()
    created_at: str | None = None
    forward_window: Mapping[str, Any] | None = None
    outcome: Mapping[str, Any] | None = None
    candidate_id: str | None = None
    action_plan_id: str | None = None
    review_date: str | None = None
    expected_path: Mapping[str, Any] | None = None
    actual_path: Mapping[str, Any] | None = None
    miss_reason: str | None = None
    data_issue: str | None = None
    strategy_issue: str | None = None
    execution_issue: str | None = None
    lessons: tuple[str, ...] = ()
    bundle_summary: Mapping[str, Any] | None = None
    market_source_refs: tuple[str, ...] = ()
    period: str | None = None
    version: int = 2
    object_type: str = field(
        default=CANONICAL_OBJECT_TYPES["review_record"], init=False
    )

    def __post_init__(self) -> None:
        if not isinstance(self.review_id, str) or not self.review_id.strip():
            raise ValueError("review_id must be a non-empty string")
        if (
            not isinstance(self.decision_run_id, str)
            or not self.decision_run_id.strip()
        ):
            raise ValueError("decision_run_id must be a non-empty string")
        if self.status not in {"pending", "blocked", "completed"}:
            raise ValueError("review status must be pending, blocked or completed")
        if not isinstance(self.reason_codes, (tuple, list)):
            raise ValueError("reason_codes must be a sequence")
        object.__setattr__(
            self, "reason_codes", tuple(str(code) for code in self.reason_codes)
        )
        if self.candidate_id is not None:
            object.__setattr__(
                self, "candidate_id", _text(self.candidate_id, "candidate_id")
            )
        if self.action_plan_id is not None:
            object.__setattr__(
                self, "action_plan_id", _text(self.action_plan_id, "action_plan_id")
            )
        if self.review_date is not None:
            object.__setattr__(
                self, "review_date", _coerce_date(self.review_date, "review_date")
            )
        if self.miss_reason is not None:
            object.__setattr__(
                self, "miss_reason", _text(self.miss_reason, "miss_reason")
            )
        if self.data_issue is not None:
            object.__setattr__(self, "data_issue", _text(self.data_issue, "data_issue"))
        if self.strategy_issue is not None:
            object.__setattr__(
                self, "strategy_issue", _text(self.strategy_issue, "strategy_issue")
            )
        if self.execution_issue is not None:
            object.__setattr__(
                self, "execution_issue", _text(self.execution_issue, "execution_issue")
            )
        if self.period is not None:
            object.__setattr__(self, "period", _text(self.period, "period"))
        object.__setattr__(
            self,
            "lessons",
            _string_tuple(self.lessons, field_name="lessons", allow_empty=True),
        )
        object.__setattr__(
            self,
            "market_source_refs",
            _string_tuple(
                self.market_source_refs,
                field_name="market_source_refs",
                allow_empty=True,
            ),
        )
        if not isinstance(self.version, int) or isinstance(self.version, bool):
            raise ValueError("version must be an integer")

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "review_id": self.review_id,
            "decision_run_id": self.decision_run_id,
            "status": self.status,
            "reason_codes": list(self.reason_codes),
            "version": self.version,
        }
        if self.created_at is not None:
            result["created_at"] = self.created_at
        if self.forward_window is not None:
            result["forward_window"] = dict(self.forward_window)
        if self.outcome is not None:
            result["outcome"] = dict(self.outcome)
        if self.candidate_id is not None:
            result["candidate_id"] = self.candidate_id
        if self.action_plan_id is not None:
            result["action_plan_id"] = self.action_plan_id
        if self.review_date is not None:
            result["review_date"] = self.review_date
        if self.expected_path is not None:
            result["expected_path"] = dict(self.expected_path)
        if self.actual_path is not None:
            result["actual_path"] = dict(self.actual_path)
        if self.miss_reason is not None:
            result["miss_reason"] = self.miss_reason
        if self.data_issue is not None:
            result["data_issue"] = self.data_issue
        if self.strategy_issue is not None:
            result["strategy_issue"] = self.strategy_issue
        if self.execution_issue is not None:
            result["execution_issue"] = self.execution_issue
        if self.lessons:
            result["lessons"] = list(self.lessons)
        if self.bundle_summary is not None:
            result["bundle_summary"] = dict(self.bundle_summary)
        if self.market_source_refs:
            result["market_source_refs"] = list(self.market_source_refs)
        if self.period is not None:
            result["period"] = self.period
        return result

    def digest(self) -> str:
        return _canonical_digest(self.to_dict())

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ReviewRecord":
        if not isinstance(value, Mapping):
            raise ValueError("review_record must be a mapping")
        for required in ("review_id", "decision_run_id", "status"):
            if required not in value:
                raise ValueError(f"review_record missing required field: {required}")
        return cls(
            review_id=str(value["review_id"]),
            decision_run_id=str(value["decision_run_id"]),
            status=str(value["status"]),
            reason_codes=tuple(str(code) for code in value.get("reason_codes", ())),
            created_at=value.get("created_at"),
            forward_window=value.get("forward_window"),
            outcome=value.get("outcome"),
            candidate_id=value.get("candidate_id"),
            action_plan_id=value.get("action_plan_id"),
            review_date=value.get("review_date"),
            expected_path=value.get("expected_path"),
            actual_path=value.get("actual_path"),
            miss_reason=value.get("miss_reason"),
            data_issue=value.get("data_issue"),
            strategy_issue=value.get("strategy_issue"),
            execution_issue=value.get("execution_issue"),
            lessons=tuple(value.get("lessons", ())),
            bundle_summary=value.get("bundle_summary"),
            market_source_refs=tuple(value.get("market_source_refs", ())),
            period=value.get("period"),
            version=value.get("version", 2),
        )


@dataclass(frozen=True)
class StrategyCandidate:
    """Canonical structure/setup candidate produced by the decision chain.

    P0-2 (TODO.md:109): the main chain previously projected candidates as an
    anonymous dict.  This is the contract that object must satisfy, with the
    full field set the audit called missing (``asset_type`` / ``strategy_version``
    / ``action_strength`` / ``risk_snapshot`` / ``source_gate`` / ``trade_date`` /
    ``generated_at`` / transition history) and a clean separation between the
    time-validity ``candidate_classification`` and the account-action
    ``classification`` that belongs on ``ActionPlan`` (TODO.md:95 forbids mixing
    the two on one object).
    """

    candidate_id: str
    symbol: str
    strategy_id: str
    strategy_version: str
    signal_stage: StructureStage
    candidate_classification: CandidateClassification
    setup: Mapping[str, Any]
    evidence_refs: tuple[str, ...]
    trade_date: str
    generated_at: datetime
    name: str | None = None
    asset_type: str = "stock"
    action_strength: float | None = None
    structure_snapshot: Mapping[str, Any] | None = None
    risk_snapshot: Mapping[str, Any] | None = None
    source_gate: SourceGate | None = None
    transition_history: tuple[Mapping[str, Any], ...] = ()
    object_type: str = field(
        default=CANONICAL_OBJECT_TYPES["strategy_candidate"], init=False
    )

    def __post_init__(self) -> None:
        candidate_id = _text(self.candidate_id, "candidate_id")
        symbol = _text(self.symbol, "symbol")
        strategy_id = _text(self.strategy_id, "strategy_id")
        strategy_version = _text(self.strategy_version, "strategy_version")
        signal_stage = _coerce_enum(self.signal_stage, StructureStage, "signal_stage")
        candidate_classification = _coerce_enum(
            self.candidate_classification,
            CandidateClassification,
            "candidate_classification",
        )
        if not isinstance(self.setup, Mapping):
            raise ValueError("setup must be a mapping")
        trade_date = _coerce_date(self.trade_date, "trade_date")
        generated_at = _coerce_timestamp(self.generated_at, "generated_at")
        if generated_at.date().isoformat() > trade_date:
            raise ValueError("generated_at cannot be after trade_date")
        action_strength = _coerce_optional_float(
            self.action_strength, "action_strength"
        )
        evidence_refs = _string_tuple(
            self.evidence_refs, field_name="evidence_refs", allow_empty=False
        )
        if not evidence_refs:
            raise ValueError("strategy candidate requires evidence_refs")
        if self.source_gate is None:
            source_gate = None
        elif isinstance(self.source_gate, SourceGate):
            source_gate = self.source_gate
        elif isinstance(self.source_gate, Mapping):
            source_gate = SourceGate.from_dict(self.source_gate)
        else:
            raise ValueError("source_gate must be SourceGate or mapping")
        if not isinstance(self.transition_history, Sequence) or isinstance(
            self.transition_history, (str, bytes)
        ):
            raise ValueError("transition_history must be a sequence of mappings")
        transition_history = tuple(
            dict(item) if isinstance(item, Mapping) else _raise_mapping(item)
            for item in self.transition_history
        )
        object.__setattr__(self, "candidate_id", candidate_id)
        object.__setattr__(self, "symbol", symbol)
        object.__setattr__(self, "strategy_id", strategy_id)
        object.__setattr__(self, "strategy_version", strategy_version)
        object.__setattr__(self, "signal_stage", signal_stage)
        object.__setattr__(self, "candidate_classification", candidate_classification)
        object.__setattr__(self, "trade_date", trade_date)
        object.__setattr__(self, "generated_at", generated_at)
        object.__setattr__(self, "action_strength", action_strength)
        object.__setattr__(self, "evidence_refs", evidence_refs)
        object.__setattr__(self, "source_gate", source_gate)
        object.__setattr__(self, "transition_history", transition_history)

    def to_dict(self) -> dict[str, Any]:
        result: dict[str, Any] = {
            "object_type": self.object_type,
            "candidate_id": self.candidate_id,
            "symbol": self.symbol,
            "strategy_id": self.strategy_id,
            "strategy_version": self.strategy_version,
            "signal_stage": self.signal_stage.value,
            "candidate_classification": self.candidate_classification.value,
            "setup": dict(self.setup),
            "evidence_refs": list(self.evidence_refs),
            "trade_date": self.trade_date,
            "generated_at": _timestamp_text(self.generated_at),
            "asset_type": self.asset_type,
        }
        if self.name is not None:
            result["name"] = self.name
        if self.action_strength is not None:
            result["action_strength"] = self.action_strength
        if self.structure_snapshot is not None:
            result["structure_snapshot"] = dict(self.structure_snapshot)
        if self.risk_snapshot is not None:
            result["risk_snapshot"] = dict(self.risk_snapshot)
        if self.source_gate is not None:
            result["source_gate"] = self.source_gate.to_dict()
        if self.transition_history:
            result["transition_history"] = [dict(t) for t in self.transition_history]
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "StrategyCandidate":
        if not isinstance(value, Mapping):
            raise ValueError("strategy_candidate must be a mapping")
        if value.get("object_type") != CANONICAL_OBJECT_TYPES["strategy_candidate"]:
            raise ValueError("object_type must be strategy_candidate")
        for required in (
            "candidate_id",
            "symbol",
            "strategy_id",
            "strategy_version",
            "signal_stage",
            "candidate_classification",
            "setup",
            "evidence_refs",
            "trade_date",
            "generated_at",
        ):
            if required not in value:
                raise ValueError(
                    f"strategy_candidate missing required field: {required}"
                )
        transition_history = value.get("transition_history", ())
        if not isinstance(transition_history, Sequence) or isinstance(
            transition_history, (str, bytes)
        ):
            raise ValueError("transition_history must be a sequence of mappings")
        return cls(
            candidate_id=str(value["candidate_id"]),
            symbol=str(value["symbol"]),
            strategy_id=str(value["strategy_id"]),
            strategy_version=str(value["strategy_version"]),
            signal_stage=_coerce_enum(
                value["signal_stage"], StructureStage, "signal_stage"
            ),
            candidate_classification=_coerce_enum(
                value["candidate_classification"],
                CandidateClassification,
                "candidate_classification",
            ),
            setup=value["setup"],  # type: ignore[arg-type]
            evidence_refs=tuple(value["evidence_refs"]),  # type: ignore[arg-type]
            trade_date=str(value["trade_date"]),
            generated_at=_timestamp_value(value["generated_at"], "generated_at"),
            name=value.get("name"),  # type: ignore[arg-type]
            asset_type=value.get("asset_type", "stock"),  # type: ignore[arg-type]
            action_strength=value.get("action_strength"),  # type: ignore[arg-type]
            structure_snapshot=value.get("structure_snapshot"),  # type: ignore[arg-type]
            risk_snapshot=value.get("risk_snapshot"),  # type: ignore[arg-type]
            source_gate=(
                None
                if value.get("source_gate") is None
                else SourceGate.from_dict(value["source_gate"])  # type: ignore[arg-type]
            ),
            transition_history=tuple(transition_history),
        )

    def digest(self) -> str:
        raw = json.dumps(
            self.to_dict(),
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        return hashlib.sha256(raw).hexdigest()


def _raise_mapping(item: object) -> Mapping[str, Any]:
    raise ValueError("transition_history items must be mappings")


def strategy_candidate_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 StrategyCandidate",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "candidate_id",
            "symbol",
            "strategy_id",
            "strategy_version",
            "signal_stage",
            "candidate_classification",
            "setup",
            "evidence_refs",
            "trade_date",
            "generated_at",
            "asset_type",
        ],
        "properties": {
            "object_type": {"const": "strategy_candidate"},
            "candidate_id": {"type": "string", "minLength": 1},
            "symbol": {"type": "string", "minLength": 1},
            "name": {"type": ["string", "null"]},
            "strategy_id": {"type": "string", "minLength": 1},
            "strategy_version": {"type": "string", "minLength": 1},
            "signal_stage": {
                "type": "string",
                "enum": [s.value for s in StructureStage],
            },
            "candidate_classification": {
                "type": "string",
                "enum": [c.value for c in CandidateClassification],
            },
            "setup": {"type": "object"},
            "evidence_refs": {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "minItems": 1,
            },
            "trade_date": {"type": "string", "format": "date"},
            "generated_at": {"type": "string"},
            "asset_type": {"type": "string"},
            "action_strength": {"type": ["number", "null"]},
            "structure_snapshot": {"type": ["object", "null"]},
            "risk_snapshot": {"type": ["object", "null"]},
            "source_gate": {"type": ["object", "null"]},
            "transition_history": {"type": "array", "items": {"type": "object"}},
        },
    }


def signal_evidence_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 SignalEvidence",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "evidence_id",
            "kind",
            "status",
            "as_of",
            "generated_at",
            "source",
            "data_date",
            "confidence",
            "is_hard_constraint",
            "evidence_refs",
            "research_only",
        ],
        "properties": {
            "object_type": {"const": "signal_evidence"},
            "evidence_id": {"type": "string", "minLength": 1},
            "kind": {"type": "string", "enum": [k.value for k in EvidenceKind]},
            "status": {"type": "string", "enum": [s.value for s in EvidenceStatus]},
            "as_of": {"type": "string"},
            "generated_at": {"type": "string"},
            "source": {"type": "string"},
            "data_date": {"type": "string", "format": "date"},
            "confidence": {"type": "number", "minimum": 0.0, "maximum": 1.0},
            "is_hard_constraint": {"type": "boolean"},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "research_only": {"const": True},
        },
    }


def source_gate_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 SourceGate",
        "type": "object",
        "additionalProperties": False,
        "required": ["gate_id", "status", "reason", "evidence_refs"],
        "properties": {
            "gate_id": {"type": "string", "minLength": 1},
            "status": {"type": "string", "enum": [s.value for s in EvidenceStatus]},
            "reason": {"type": "string"},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "reason_codes": {"type": "array", "items": {"type": "string"}},
            "source_identity": {"type": "array", "items": {"type": "string"}},
            "last_success_at": {"type": ["string", "null"]},
            "data_date": {"type": ["string", "null"]},
            "adjustment_mode": {"type": ["string", "null"]},
            "error_refs": {"type": "array", "items": {"type": "string"}},
        },
    }


def risk_assessment_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 RiskAssessment",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "status",
            "overlay",
            "reason_codes",
            "evidence_families",
        ],
        "properties": {
            "object_type": {"const": "risk_overlay"},
            "status": {
                "type": "string",
                "enum": [s.value for s in RiskDecisionStatus],
            },
            "overlay": {"type": "string", "enum": [o.value for o in RiskOverlay]},
            "reason_codes": {"type": "array", "items": {"type": "string"}},
            "evidence_families": {"type": "array", "items": {"type": "string"}},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "hard_veto": {"type": "boolean"},
            "generated_at": {"type": ["string", "null"]},
            "source_gate": {"type": ["object", "null"]},
            "action_before": {
                "type": ["string", "null"],
                "enum": [a.value for a in ActionType] + [None],
            },
            "action_after": {
                "type": ["string", "null"],
                "enum": [a.value for a in ActionType] + [None],
            },
            "research_only": {"const": True},
        },
    }


def holding_account_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 HoldingAccount",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "account_id",
            "starting_cash",
            "cash_available",
            "cash_reserved",
            "total_equity",
            "risk_budget",
            "total_risk_budget",
            "used_risk_budget",
            "peak_equity",
            "snapshot_at",
            "version",
            "reconciliation_status",
        ],
        "properties": {
            "account_id": {"type": "string", "minLength": 1},
            "starting_cash": {"type": "string"},
            "cash_available": {"type": "string"},
            "cash_reserved": {"type": "string"},
            "total_equity": {"type": "string"},
            "risk_budget": {"type": "string"},
            "total_risk_budget": {"type": "string"},
            "used_risk_budget": {"type": "string"},
            "peak_equity": {"type": "string"},
            "snapshot_at": {"type": "string", "format": "date-time"},
            "version": {"type": "integer", "minimum": 1},
            "reconciliation_status": {
                "type": "string",
                "enum": ["pending", "reconciled", "mismatch", "unknown"],
            },
        },
    }


def position_lot_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 PositionLot",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "lot_id",
            "account_id",
            "symbol",
            "asset_type",
            "quantity",
            "price",
            "executed_at",
            "strategy_id",
            "role",
            "reconciliation_source",
            "reconciliation_status",
            "holding_horizon",
            "status",
            "version",
        ],
        "properties": {
            "object_type": {"const": "position_lot"},
            "lot_id": {"type": "string", "minLength": 1},
            "account_id": {"type": "string", "minLength": 1},
            "symbol": {"type": "string", "minLength": 1},
            "asset_type": {"type": "string"},
            "quantity": {"type": "integer", "exclusiveMinimum": 0},
            "price": {"type": "number", "minimum": 0.0},
            "executed_at": {"type": "string", "format": "date-time"},
            "strategy_id": {"type": "string", "minLength": 1},
            "role": {"type": "string", "enum": ["core", "trading"]},
            "reconciliation_source": {"type": "string", "minLength": 1},
            "reconciliation_status": {
                "type": "string",
                "enum": ["pending", "reconciled", "mismatch", "unknown"],
            },
            "available_on": {"type": "string", "format": "date"},
            "opened_quantity": {"type": "integer", "minimum": 0},
            "holding_horizon": {
                "type": "string",
                "enum": [
                    "cycle_position",
                    "swing_position",
                    "tactical_position",
                ],
            },
            "status": {"type": "string", "enum": ["open", "closed"]},
            "transaction_id": {"type": "string", "minLength": 1},
            "source_action_id": {"type": "string", "minLength": 1},
            "cost_basis": {"type": "number", "minimum": 0.0},
            "evidence_refs": {"type": "array", "items": {"type": "string"}},
            "version": {"type": "integer"},
        },
    }


def review_record_json_schema() -> dict[str, Any]:
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "Panfeng v2 ReviewRecord",
        "type": "object",
        "additionalProperties": False,
        "required": [
            "object_type",
            "review_id",
            "decision_run_id",
            "status",
            "reason_codes",
            "version",
        ],
        "properties": {
            "object_type": {"const": "review_record"},
            "review_id": {"type": "string", "minLength": 1},
            "decision_run_id": {"type": "string", "minLength": 1},
            "status": {"type": "string", "enum": ["pending", "blocked", "completed"]},
            "reason_codes": {"type": "array", "items": {"type": "string"}},
            "created_at": {"type": ["string", "null"]},
            "forward_window": {"type": ["object", "null"]},
            "outcome": {"type": ["object", "null"]},
            "candidate_id": {"type": ["string", "null"]},
            "action_plan_id": {"type": ["string", "null"]},
            "review_date": {"type": ["string", "null"]},
            "expected_path": {"type": ["object", "null"]},
            "actual_path": {"type": ["object", "null"]},
            "miss_reason": {"type": ["string", "null"]},
            "data_issue": {"type": ["string", "null"]},
            "strategy_issue": {"type": ["string", "null"]},
            "execution_issue": {"type": ["string", "null"]},
            "lessons": {"type": "array", "items": {"type": "string"}},
            "bundle_summary": {"type": ["object", "null"]},
            "market_source_refs": {"type": "array", "items": {"type": "string"}},
            "period": {"type": ["string", "null"]},
            "version": {"type": "integer"},
        },
    }


__all__ = [
    "ActionDirective",
    "ReviewRecord",
    "ActionPlan",
    "ActionType",
    "BUY_DIRECTION_ACTIONS",
    "CANONICAL_OBJECT_TYPES",
    "CandidateClassification",
    "Classification",
    "ConflictClassification",
    "DecisionStatus",
    "EvidenceKind",
    "EvidenceStatus",
    "HORIZON_ALIASES",
    "MarketRegime",
    "POSITION_LOT_HORIZONS",
    "POSITION_LOT_ROLES",
    "POSITION_ROLE_ALIASES",
    "RiskOverlay",
    "RiskAssessment",
    "RiskDecisionStatus",
    "SELL_DIRECTION_ACTIONS",
    "Session",
    "SetupType",
    "Side",
    "SignalEvidence",
    "SourceGate",
    "HoldingAccount",
    "PositionLot",
    "StrategyCandidate",
    "StructureStage",
    "T_LEG_ACTIONS",
    "UTC",
    "canonical_holding_horizon",
    "canonical_position_role",
    "coerce_bool",
    "coerce_date",
    "coerce_enum",
    "coerce_timestamp",
    "freeze_value",
    "text_value",
    "timestamp_text",
    "to_jsonable",
    "validate_action_combination",
    "action_plan_json_schema",
    "holding_account_json_schema",
    "position_lot_json_schema",
    "review_record_json_schema",
    "risk_assessment_json_schema",
    "signal_evidence_json_schema",
    "source_gate_json_schema",
    "strategy_candidate_json_schema",
]
