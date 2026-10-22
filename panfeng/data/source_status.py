"""Source health observations and fail-closed signal gating.

The adapters are allowed to return partial coverage, but downstream signal
code must distinguish a usable observation from stale, unavailable, or
cross-source-conflicted data.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Iterable, Literal, cast, get_args


SourceStatus = Literal[
    "available",
    "stale",
    "unavailable",
    "conflict",
    "single_source",
    "diverged",
]
UTC = timezone.utc


@dataclass(frozen=True)
class SourceObservation:
    source: str
    status: SourceStatus
    checked_at: datetime
    last_success_at: datetime | None = None
    provider: str | None = None
    requested_adjust: str | None = None
    effective_adjust: str | None = None
    error_message: str | None = None
    data_date: str | None = None
    content_hash: str | None = None


@dataclass(frozen=True)
class SourceGateVerdict:
    status: SourceStatus
    allowed: bool
    reason: str
    observations: tuple[SourceObservation, ...]


def _utc(value: datetime) -> datetime:
    if (
        not isinstance(value, datetime)
        or value.tzinfo is None
        or value.utcoffset() is None
    ):
        raise ValueError("source timestamps must be timezone-aware")
    return value.astimezone(UTC)


def _source_name(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("source must be a non-empty string")
    return value.strip()


def _canonical_source_name(value: object) -> str:
    return _source_name(value).lower()


def _optional_text(value: object) -> str | None:
    return str(value) if value is not None else None


def _status_literal(value: object, *, field: str) -> SourceStatus:
    status = str(value)
    # P0-2: was the same vocabulary re-typed as literals below the Literal
    # definition; the Literal itself is now the single source.
    if status not in frozenset(get_args(SourceStatus)):
        raise ValueError(f"unsupported {field}: {status}")
    return cast(SourceStatus, status)


def _iso_date(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("source observation data_date must be an ISO date")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("source observation data_date must be an ISO date") from exc
    if parsed.isoformat() != value:
        raise ValueError("source observation data_date must be an ISO date")
    return value


def _iso_timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(f"source observation {field} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(
            f"source observation {field} must be an ISO timestamp"
        ) from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("source timestamps must be timezone-aware")
    return parsed


def _serialize_timestamp(value: datetime | None) -> str | None:
    if value is None:
        return None
    return _utc(value).astimezone(value.tzinfo).isoformat()


def _required_sources_text(required_sources: frozenset[str]) -> str:
    names = sorted(required_sources)
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return f"{', '.join(names[:-1])}, and {names[-1]}"


def _normalized_required_sources(required_sources: frozenset[str]) -> frozenset[str]:
    return frozenset(_canonical_source_name(source) for source in required_sources)


def source_observation_to_dict(observation: SourceObservation) -> dict[str, object]:
    """Serialize a source observation with explicit timestamp offsets."""

    if not isinstance(observation, SourceObservation):
        raise ValueError("observation must be a SourceObservation")
    return {
        "source": _canonical_source_name(observation.source),
        "status": observation.status,
        "checked_at": _serialize_timestamp(observation.checked_at),
        "last_success_at": _serialize_timestamp(observation.last_success_at),
        "provider": _optional_text(observation.provider),
        "requested_adjust": _optional_text(observation.requested_adjust),
        "effective_adjust": _optional_text(observation.effective_adjust),
        "error": _optional_text(observation.error_message),
        "data_date": _iso_date(observation.data_date),
        "content_hash": _optional_text(observation.content_hash),
    }


def _gate_block_reason(
    gate: SourceGateVerdict,
    *,
    required_sources: frozenset[str],
    expected_data_date: str | None,
) -> tuple[SourceStatus, bool, str]:
    normalized_required_sources = _normalized_required_sources(required_sources)
    available_sources = {
        _canonical_source_name(item.source)
        for item in gate.observations
        if item.status == "available" and item.source.strip()
    }
    if any(observation_issue(item) is not None for item in gate.observations):
        return "conflict", False, "invalid source observation metadata"
    derived = evaluate(
        gate.observations, require_dual=len(normalized_required_sources) > 1
    )
    missing_sources = normalized_required_sources - available_sources
    if missing_sources:
        status: SourceStatus = (
            "single_source"
            if len(normalized_required_sources) > 1 and available_sources
            else "unavailable"
        )
        return (
            status,
            False,
            f"required signal sources are missing: {_required_sources_text(missing_sources)}",
        )
    if not derived.allowed or derived.status != "available":
        return derived.status, False, derived.reason
    if expected_data_date is not None:
        required_dates = {
            item.data_date
            for item in gate.observations
            if item.status == "available"
            and _canonical_source_name(item.source)
            in (normalized_required_sources or available_sources)
        }
        if required_dates != {expected_data_date}:
            status = (
                "unavailable"
                if not required_dates or required_dates == {None}
                else "conflict"
            )
            return (
                status,
                False,
                "source data_date provenance is missing or inconsistent",
            )
    return derived.status, derived.allowed, derived.reason


def source_gate_to_dict(
    gate: SourceGateVerdict | None,
    *,
    required_sources: frozenset[str] = frozenset(),
    expected_data_date: str | None = None,
) -> dict[str, object]:
    """Serialize a source gate while revalidating downstream safety checks."""

    if gate is None:
        return {
            "status": "unavailable",
            "allowed": False,
            "reason": "no source gate supplied",
            "observations": [],
        }
    observations = [source_observation_to_dict(item) for item in gate.observations]
    status, allowed, reason = _gate_block_reason(
        gate,
        required_sources=required_sources,
        expected_data_date=_iso_date(expected_data_date),
    )
    return {
        "status": status,
        "allowed": allowed,
        "reason": reason,
        "observations": observations,
    }


def source_observation_from_dict(value: Mapping[str, object]) -> SourceObservation:
    """Parse and validate a serialized source observation."""

    if not isinstance(value, Mapping):
        raise ValueError("source observation must be an object")
    status = _status_literal(
        value.get("status", "unavailable"), field="source observation status"
    )
    observation = SourceObservation(
        source=_canonical_source_name(value.get("source")),
        status=status,
        checked_at=_iso_timestamp(value.get("checked_at"), "checked_at"),
        last_success_at=(
            _iso_timestamp(value.get("last_success_at"), "last_success_at")
            if value.get("last_success_at") is not None
            else None
        ),
        provider=_optional_text(value.get("provider")),
        requested_adjust=_optional_text(value.get("requested_adjust")),
        effective_adjust=_optional_text(value.get("effective_adjust")),
        error_message=_optional_text(value.get("error")),
        data_date=_iso_date(value.get("data_date")),
        content_hash=_optional_text(value.get("content_hash")),
    )
    issue = observation_issue(observation)
    if issue is not None:
        raise ValueError(issue)
    return observation


def source_gate_from_dict(
    value: Mapping[str, object] | None,
) -> SourceGateVerdict | None:
    """Parse a serialized source gate without reopening a fail-closed status."""

    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("source gate must be an object")
    status = _status_literal(
        value.get("status", "unavailable"), field="source gate status"
    )
    if status == "available" and "allowed" not in value:
        raise ValueError("source gate allowed is required for available status")
    allowed_value = value.get("allowed", False)
    if not isinstance(allowed_value, bool):
        raise ValueError("source gate allowed must be boolean")
    raw_observations = value.get("observations", [])
    if not isinstance(raw_observations, list):
        raise ValueError("source gate observations must be a list")
    observations = tuple(
        source_observation_from_dict(item) for item in raw_observations
    )
    reason = str(value.get("reason", "input source status"))
    if status != "available" or not allowed_value:
        return SourceGateVerdict(status, False, reason, observations)
    derived = evaluate(observations)
    if derived.status != "available":
        return derived
    return SourceGateVerdict("available", True, derived.reason, observations)


def observation_issue(
    observation: SourceObservation,
    *,
    available_max_age: timedelta = timedelta(days=1),
) -> str | None:
    """Return why an observation is internally unsafe, if anything."""

    if not isinstance(observation, SourceObservation):
        return "observation must be a SourceObservation"
    if not isinstance(observation.source, str) or not observation.source.strip():
        return "source must be a non-empty string"
    try:
        checked = _utc(observation.checked_at)
        success = (
            _utc(observation.last_success_at)
            if observation.last_success_at is not None
            else None
        )
    except ValueError as exc:
        return str(exc)
    if success is not None and success > checked:
        return "last_success_at cannot be after checked_at"
    if observation.status != "available":
        return None
    if success is None:
        return "available observation requires last_success_at"
    if checked - success > available_max_age:
        return "available observation last_success_at is older than one day"
    if observation.error_message:
        return "available observation cannot include an error"
    requested = observation.requested_adjust
    effective = observation.effective_adjust
    if requested is not None and (
        not isinstance(requested, str)
        or not isinstance(effective, str)
        or requested.lower() != effective.lower()
    ):
        return "available observation requested and effective adjustments must match"
    return None


def observe(
    source: str,
    *,
    ok: bool,
    checked_at: datetime | None = None,
    last_success_at: datetime | None = None,
    max_age: timedelta = timedelta(days=1),
    provider: str | None = None,
    requested_adjust: str | None = None,
    effective_adjust: str | None = None,
    error_message: str | None = None,
    data_date: str | None = None,
    content_hash: str | None = None,
) -> SourceObservation:
    """Create a source-level observation without hiding an upstream error."""

    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a non-empty string")
    if not isinstance(ok, bool):
        raise ValueError("ok must be boolean")
    checked = _utc(checked_at or datetime.now(UTC))
    success = _utc(last_success_at) if last_success_at else (checked if ok else None)
    adjustment_conflict = (
        ok
        and requested_adjust is not None
        and (
            effective_adjust is None
            or str(requested_adjust).lower() != str(effective_adjust).lower()
        )
    )
    success_after_check = success is not None and success > checked
    hidden_error = ok and bool(error_message)
    status: SourceStatus
    if adjustment_conflict or success_after_check or hidden_error:
        status = "conflict"
        if adjustment_conflict:
            error_message = error_message or (
                "effective adjustment is missing"
                if effective_adjust is None
                else "requested and effective adjustments differ"
            )
        elif success_after_check:
            error_message = (
                error_message or "last_success_at cannot be after checked_at"
            )
    elif not ok:
        status = "unavailable"
    elif success is not None and checked - success > max_age:
        status = "stale"
    else:
        status = "available"
    return SourceObservation(
        source=source,
        status=status,
        checked_at=checked,
        last_success_at=success,
        provider=provider,
        requested_adjust=requested_adjust,
        effective_adjust=effective_adjust,
        error_message=error_message,
        data_date=data_date,
        content_hash=content_hash,
    )


def evaluate(
    observations: Iterable[SourceObservation],
    *,
    require_dual: bool = False,
    conflict: bool = False,
) -> SourceGateVerdict:
    """Aggregate source observations into the only status signal code needs.

    A single source is useful for diagnostics, but never passes a dual-source
    confirmation gate. Conflicts and unavailable/stale data always fail closed.
    """

    items = tuple(observations)
    if any(observation_issue(item) is not None for item in items):
        return SourceGateVerdict(
            "conflict", False, "invalid source observation metadata", items
        )
    if conflict or any(item.status == "conflict" for item in items):
        return SourceGateVerdict("conflict", False, "source values conflict", items)
    if any(item.status == "diverged" for item in items):
        return SourceGateVerdict("diverged", False, "source values diverged", items)
    available = tuple(item for item in items if item.status == "available")
    available_sources = {
        item.source.strip().lower() for item in available if item.source.strip()
    }
    if require_dual and len(available_sources) < 2 and available:
        return SourceGateVerdict(
            "single_source", False, "dual-source confirmation is incomplete", items
        )
    if len(available_sources) >= (2 if require_dual else 1):
        return SourceGateVerdict(
            "available", True, "required source coverage is available", items
        )
    if any(item.status == "stale" for item in items):
        return SourceGateVerdict(
            "stale", False, "only stale source coverage is available", items
        )
    return SourceGateVerdict(
        "unavailable", False, "no usable source coverage is available", items
    )


def evaluate_executable_gate(
    observations: Iterable[SourceObservation],
    *,
    required_sources: frozenset[str],
    conflict: bool = False,
) -> SourceGateVerdict:
    """Evaluate a stricter executable gate that distinguishes divergence."""

    items = tuple(observations)
    if any(observation_issue(item) is not None for item in items):
        return SourceGateVerdict(
            "conflict", False, "invalid source observation metadata", items
        )
    if conflict or any(item.status == "conflict" for item in items):
        return SourceGateVerdict("conflict", False, "source values conflict", items)
    normalized_required = frozenset(
        _canonical_source_name(source) for source in required_sources
    )
    stale_sources = {
        _canonical_source_name(item.source)
        for item in items
        if item.status == "stale"
        and (
            not normalized_required
            or _canonical_source_name(item.source) in normalized_required
        )
    }
    available = tuple(
        item
        for item in items
        if item.status == "available"
        and (
            not normalized_required
            or _canonical_source_name(item.source) in normalized_required
        )
    )
    available_sources = {_canonical_source_name(item.source) for item in available}
    if not available_sources and stale_sources:
        return SourceGateVerdict(
            "stale", False, "only stale source coverage is available", items
        )
    if normalized_required and available_sources != normalized_required:
        status: SourceStatus = "single_source" if available_sources else "unavailable"
        return SourceGateVerdict(
            status, False, "required executable sources are missing", items
        )
    available_dates = {
        item.data_date for item in available if item.data_date is not None
    }
    if len(available_dates) > 1:
        return SourceGateVerdict(
            "diverged", False, "available sources disagree on data_date", items
        )
    content_hashes = {item.content_hash for item in available if item.content_hash}
    if len(content_hashes) > 1:
        return SourceGateVerdict("diverged", False, "available sources diverged", items)
    if available and (
        not normalized_required or available_sources == normalized_required
    ):
        return SourceGateVerdict(
            "available", True, "required executable source coverage is available", items
        )
    if stale_sources:
        return SourceGateVerdict(
            "stale", False, "only stale source coverage is available", items
        )
    return SourceGateVerdict(
        "unavailable", False, "no executable source coverage is available", items
    )


def require_executable_gate(gate: SourceGateVerdict) -> None:
    """Raise when an executable gate is not fully available."""

    require_signal_ready(gate)


def require_signal_ready(gate: SourceGateVerdict) -> None:
    """Raise instead of allowing an unsafe signal to be emitted."""

    if (
        not isinstance(gate.allowed, bool)
        or not gate.allowed
        or gate.status != "available"
    ):
        raise SourceGateError(
            f"source gate blocked signal: {gate.status} ({gate.reason})"
        )
    if not gate.observations or any(
        item.status != "available" or observation_issue(item) is not None
        for item in gate.observations
    ):
        raise SourceGateError(
            "source gate blocked signal: conflict (invalid source observation metadata)"
        )


class SourceGateError(RuntimeError):
    """Raised when data quality is insufficient for a signal."""
