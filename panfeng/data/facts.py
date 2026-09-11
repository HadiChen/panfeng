"""Typed fact and provenance records for offline market-data validation."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import json
from types import MappingProxyType
from typing import Any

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
