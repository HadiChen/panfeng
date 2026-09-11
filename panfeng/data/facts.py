"""Typed fact and provenance records for offline market-data validation."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from types import MappingProxyType
from typing import Any

from panfeng.contracts import SourceGate
from panfeng.data.time_context import TimeContext


ASSET_TYPES = frozenset({"stock", "etf", "index", "sector_index"})
DATA_KINDS = frozenset({"daily_history", "daily_snapshot", "intraday"})


def _text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value.strip()


def _aware(value: datetime | None, field_name: str) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")
    return value


def _iso_date(value: date | str | None, field_name: str) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        raise ValueError(f"{field_name} must be an ISO date")
    if isinstance(value, date):
        return value.isoformat()
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO date")
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError(f"{field_name} must be an ISO date")
    return value


def _hash_text(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    text = _text(value, field_name)
    if not text.startswith("sha256:") or len(text) != 71:
        raise ValueError(f"{field_name} must be a sha256 digest")
    return text


def _reason_codes(values: Iterable[object]) -> tuple[str, ...]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        code = _text(value, "reason_codes item")
        if code not in seen:
            seen.add(code)
            result.append(code)
    return tuple(result)


def _freeze_value(value: Any) -> Any:
    if isinstance(value, Mapping):
        return MappingProxyType(
            {
                str(key): _freeze_value(item)
                for key, item in sorted(value.items(), key=lambda item: str(item[0]))
            }
        )
    if isinstance(value, list | tuple):
        return tuple(_freeze_value(item) for item in value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def _jsonable(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _jsonable(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]))
        }
    if isinstance(value, tuple | list):
        return [_jsonable(item) for item in value]
    if isinstance(value, MappingProxyType):
        return {
            str(key): _jsonable(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]))
        }
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


@dataclass(frozen=True)
class FactValidationIssue:
    code: str
    message: str
    thscode: str | None = None
    source: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "code", _text(self.code, "code"))
        object.__setattr__(self, "message", _text(self.message, "message"))
        if self.thscode is not None:
            object.__setattr__(self, "thscode", _text(self.thscode, "thscode"))
        if self.source is not None:
            object.__setattr__(self, "source", _text(self.source, "source"))


@dataclass(frozen=True)
class FrozenRunInputManifest:
    run_id: str
    payload: Mapping[str, Any]
    digest: str

    @classmethod
    def freeze(
        cls, *, run_id: str, payload: Mapping[str, Any]
    ) -> "FrozenRunInputManifest":
        frozen = _freeze_value(payload)
        if not isinstance(frozen, MappingProxyType):
            raise ValueError("payload must be a mapping")
        canonical = json.dumps(
            _jsonable(frozen), ensure_ascii=False, separators=(",", ":"), sort_keys=True
        )
        digest = "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return cls(run_id=_text(run_id, "run_id"), payload=frozen, digest=digest)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "payload": _jsonable(self.payload),
            "digest": self.digest,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, object]) -> "FrozenRunInputManifest":
        if not isinstance(value, Mapping):
            raise ValueError("frozen manifest must be a mapping")
        run_id = value.get("run_id")
        payload = value.get("payload")
        digest = value.get("digest")
        if not isinstance(payload, Mapping):
            raise ValueError("frozen manifest payload must be a mapping")
        expected = cls.freeze(run_id=_text(run_id, "run_id"), payload=payload)
        if digest != expected.digest:
            raise ValueError("frozen manifest digest does not match payload")
        return expected


@dataclass(frozen=True)
class DailyBarFact:
    fact_key: str
    thscode: str
    asset_type: str
    data_kind: str
    source: str
    requested_at: datetime | None
    checked_at: datetime | None
    as_of: datetime | None
    data_date: str | None
    timezone: str
    requested_adjust: str | None = None
    effective_adjust: str | None = None
    raw_path: str | None = None
    raw_content_hash: str | None = None
    reason_codes: tuple[str, ...] = ()
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: int | None = None
    turnover: float | None = None
    timestamp_ms: int | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "fact_key", _text(self.fact_key, "fact_key"))
        object.__setattr__(self, "thscode", _text(self.thscode, "thscode").upper())
        asset_type = _text(self.asset_type, "asset_type")
        if asset_type not in ASSET_TYPES:
            raise ValueError("asset_type must be stock, etf, index, or sector_index")
        object.__setattr__(self, "asset_type", asset_type)
        data_kind = _text(self.data_kind, "data_kind")
        if data_kind not in DATA_KINDS:
            raise ValueError("unsupported data_kind")
        object.__setattr__(self, "data_kind", data_kind)
        object.__setattr__(self, "source", _text(self.source, "source").lower())
        requested_at = _aware(self.requested_at, "requested_at")
        checked_at = _aware(self.checked_at, "checked_at")
        as_of = _aware(self.as_of, "as_of")
        if (
            requested_at is not None
            and checked_at is not None
            and requested_at > checked_at
        ):
            raise ValueError("requested_at cannot be after checked_at")
        if as_of is not None and checked_at is not None and checked_at > as_of:
            raise ValueError("checked_at cannot be after as_of")
        object.__setattr__(self, "requested_at", requested_at)
        object.__setattr__(self, "checked_at", checked_at)
        object.__setattr__(self, "as_of", as_of)
        object.__setattr__(self, "data_date", _iso_date(self.data_date, "data_date"))
        object.__setattr__(self, "timezone", _text(self.timezone, "timezone"))
        if self.requested_adjust is not None:
            object.__setattr__(
                self,
                "requested_adjust",
                _text(self.requested_adjust, "requested_adjust"),
            )
        if self.effective_adjust is not None:
            object.__setattr__(
                self,
                "effective_adjust",
                _text(self.effective_adjust, "effective_adjust"),
            )
        if self.raw_path is not None:
            object.__setattr__(self, "raw_path", _text(self.raw_path, "raw_path"))
        object.__setattr__(
            self,
            "raw_content_hash",
            _hash_text(self.raw_content_hash, "raw_content_hash"),
        )
        object.__setattr__(self, "reason_codes", _reason_codes(self.reason_codes))


def daily_bar_fact_to_dict(fact: DailyBarFact) -> dict[str, object]:
    """Return the stable JSON representation used by frozen v2 inputs."""

    if not isinstance(fact, DailyBarFact):
        raise ValueError("fact must be a DailyBarFact")
    return {
        "fact_key": fact.fact_key,
        "thscode": fact.thscode,
        "asset_type": fact.asset_type,
        "data_kind": fact.data_kind,
        "source": fact.source,
        "requested_at": _timestamp_text(fact.requested_at),
        "checked_at": _timestamp_text(fact.checked_at),
        "as_of": _timestamp_text(fact.as_of),
        "data_date": fact.data_date,
        "timezone": fact.timezone,
        "requested_adjust": fact.requested_adjust,
        "effective_adjust": fact.effective_adjust,
        "raw_path": fact.raw_path,
        "raw_content_hash": fact.raw_content_hash,
        "reason_codes": list(fact.reason_codes),
        "open": fact.open,
        "high": fact.high,
        "low": fact.low,
        "close": fact.close,
        "volume": fact.volume,
        "turnover": fact.turnover,
        "timestamp_ms": fact.timestamp_ms,
    }


def daily_bar_fact_from_dict(value: Mapping[str, object]) -> DailyBarFact:
    """Load a DailyBarFact without weakening its constructor invariants."""

    if not isinstance(value, Mapping):
        raise ValueError("daily bar fact must be a mapping")
    reason_codes = value.get("reason_codes", ())
    if not isinstance(reason_codes, (list, tuple)):
        raise ValueError("reason_codes must be a list")
    return DailyBarFact(
        fact_key=_required_text(value, "fact_key"),
        thscode=_required_text(value, "thscode"),
        asset_type=_required_text(value, "asset_type"),
        data_kind=_required_text(value, "data_kind"),
        source=_required_text(value, "source"),
        requested_at=_timestamp_from_dict(value.get("requested_at"), "requested_at"),
        checked_at=_timestamp_from_dict(value.get("checked_at"), "checked_at"),
        as_of=_timestamp_from_dict(value.get("as_of"), "as_of"),
        data_date=_optional_text(value.get("data_date")),
        timezone=_required_text(value, "timezone"),
        requested_adjust=_optional_text(value.get("requested_adjust")),
        effective_adjust=_optional_text(value.get("effective_adjust")),
        raw_path=_optional_text(value.get("raw_path")),
        raw_content_hash=_optional_text(value.get("raw_content_hash")),
        reason_codes=tuple(reason_codes),
        open=_optional_float(value.get("open"), "open"),
        high=_optional_float(value.get("high"), "high"),
        low=_optional_float(value.get("low"), "low"),
        close=_optional_float(value.get("close"), "close"),
        volume=_optional_int(value.get("volume"), "volume"),
        turnover=_optional_float(value.get("turnover"), "turnover"),
        timestamp_ms=_optional_int(value.get("timestamp_ms"), "timestamp_ms"),
    )


@dataclass(frozen=True)
class FrozenV2FactInput:
    """The only fact/provenance payload that may enter the v2 pipeline."""

    run_id: str
    trade_date: str
    mode: str
    time_context: TimeContext
    universe_manifest: FrozenRunInputManifest
    facts: tuple[DailyBarFact, ...]
    input_manifest: FrozenRunInputManifest
    source_gate: SourceGate
    evidence_refs: tuple[str, ...]
    source_observations: tuple[Mapping[str, object], ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "run_id", _text(self.run_id, "run_id"))
        object.__setattr__(self, "trade_date", _iso_date(self.trade_date, "trade_date"))
        object.__setattr__(self, "mode", _text(self.mode, "mode"))
        if not isinstance(self.time_context, TimeContext):
            raise ValueError("time_context must be a TimeContext")
        if not isinstance(self.universe_manifest, FrozenRunInputManifest):
            raise ValueError("universe_manifest must be a FrozenRunInputManifest")
        if not isinstance(self.input_manifest, FrozenRunInputManifest):
            raise ValueError("input_manifest must be a FrozenRunInputManifest")
        facts = tuple(self.facts)
        if not facts or any(not isinstance(fact, DailyBarFact) for fact in facts):
            raise ValueError("facts must contain DailyBarFact items")
        object.__setattr__(self, "facts", facts)
        if not isinstance(self.source_gate, SourceGate):
            raise ValueError("source_gate must be a SourceGate")
        object.__setattr__(self, "evidence_refs", _reason_codes(self.evidence_refs))

    def facts_integrity_dict(self) -> dict[str, object]:
        return {
            "manifest_digest": self.input_manifest.digest,
            "universe_digest": self.universe_manifest.digest,
            "run_id": self.run_id,
            "trade_date": self.trade_date,
            "time_context": {
                "trade_date": self.time_context.trade_date.isoformat(),
                "session": self.time_context.session,
                "as_of": self.time_context.as_of.isoformat(),
                "checked_at": self.time_context.checked_at.isoformat(),
            },
            "items": [daily_bar_fact_to_dict(fact) for fact in self.facts],
        }

    def to_payload(self) -> dict[str, object]:
        """Return the JSON-safe frozen input stored by signal-input artifacts."""

        return self.input_manifest.to_dict()


def _required_value(value: Mapping[str, object], field_name: str) -> object:
    if field_name not in value:
        raise ValueError(f"{field_name} is required")
    return value[field_name]


def _required_text(value: Mapping[str, object], field_name: str) -> str:
    return _text(_required_value(value, field_name), field_name)


def _optional_text(value: object) -> str | None:
    return None if value is None else _text(value, "optional text")


def _timestamp_text(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _timestamp_from_dict(value: object, field_name: str) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be an ISO timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"{field_name} must be an ISO timestamp") from exc
    return _aware(parsed, field_name)


def _optional_float(value: object, field_name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise ValueError(f"{field_name} must be numeric")
    return float(value)


def _optional_int(value: object, field_name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{field_name} must be an integer")
    return value


def validate_daily_bar_facts(
    facts: Sequence[DailyBarFact],
    *,
    time_context: TimeContext,
) -> tuple[FactValidationIssue, ...]:
    expected_date = time_context.expected_data_date.isoformat()
    seen: set[str] = set()
    issues: list[FactValidationIssue] = []
    for fact in facts:
        if fact.fact_key in seen:
            issues.append(
                FactValidationIssue(
                    code="duplicate_fact",
                    message="duplicate fact_key is not allowed",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        else:
            seen.add(fact.fact_key)
        if fact.requested_adjust is not None and (
            fact.effective_adjust is None
            or fact.requested_adjust.lower() != fact.effective_adjust.lower()
        ):
            issues.append(
                FactValidationIssue(
                    code="adjustment_mismatch",
                    message="requested and effective adjustments differ",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.data_date is None:
            issues.append(
                FactValidationIssue(
                    code="missing_data_date",
                    message="data_date is required for executable facts",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        elif fact.data_date < expected_date:
            issues.append(
                FactValidationIssue(
                    code="stale_data_date",
                    message="fact data_date is older than the allowed point-in-time date",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        elif fact.data_date > expected_date:
            issues.append(
                FactValidationIssue(
                    code="future_data_date",
                    message="future rows are not allowed",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.checked_at is not None and fact.checked_at > time_context.checked_at:
            issues.append(
                FactValidationIssue(
                    code="future_checked_at",
                    message="fact was checked after the point-in-time cutoff",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if (
            fact.requested_at is not None
            and fact.requested_at > time_context.checked_at
        ):
            issues.append(
                FactValidationIssue(
                    code="future_requested_at",
                    message="fact was requested after the point-in-time cutoff",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.as_of is not None and fact.as_of > time_context.checked_at:
            issues.append(
                FactValidationIssue(
                    code="future_as_of",
                    message="fact became available after the point-in-time cutoff",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.volume == 0 and fact.asset_type in {"stock", "etf"}:
            issues.append(
                FactValidationIssue(
                    code="zero_volume_bar",
                    message="zero-volume stock or ETF bars are blocked as suspended or unavailable",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.requested_at is None:
            issues.append(
                FactValidationIssue(
                    code="missing_requested_at",
                    message="requested_at provenance is missing",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.checked_at is None:
            issues.append(
                FactValidationIssue(
                    code="missing_checked_at",
                    message="checked_at provenance is missing",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.as_of is None:
            issues.append(
                FactValidationIssue(
                    code="missing_as_of",
                    message="as_of provenance is missing",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
        if fact.raw_path is None or fact.raw_content_hash is None:
            issues.append(
                FactValidationIssue(
                    code="missing_raw_provenance",
                    message="raw response reference/hash is missing",
                    thscode=fact.thscode,
                    source=fact.source,
                )
            )
    return tuple(issues)
