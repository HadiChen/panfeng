"""Strict immutable dashboard loaders for indexed report and review artifacts."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
import json
import math
from pathlib import Path
from types import MappingProxyType
from typing import Any

from panfeng.dashboard.repository import (
    DECISION_STATUSES,
    ReportIndexRecord,
    ReviewIndexRecord,
)
from panfeng.reports.artifacts import validate_report_id, validate_review_id
from panfeng.reports.review import REVIEW_RESULTS


ARTIFACT_PREFIX = Path("data/reports/daily")
REPORT_TYPE = "daily_decision_report"
REVIEW_TYPE = "signal_review"


class DashboardArtifactError(Exception):
    """Base class for public dashboard artifact loader failures."""


class DashboardArtifactNotFoundError(DashboardArtifactError):
    """Raised when the indexed artifact file does not exist."""


class DashboardArtifactValidationError(DashboardArtifactError):
    """Raised when the indexed artifact path or payload fails validation."""


class DashboardArtifactUnsupportedSchemaError(DashboardArtifactValidationError):
    """Raised when an artifact uses a schema version this dashboard cannot read."""


class DashboardArtifactIdentityError(DashboardArtifactValidationError):
    """Raised when an indexed artifact does not match its immutable identity."""


@dataclass(frozen=True)
class LoadedReportArtifact:
    report_id: str
    trade_date: date
    session: str
    path: Path
    payload: Mapping[str, Any]


@dataclass(frozen=True)
class LoadedReviewArtifact:
    review_id: str
    report_id: str
    review_date: date
    path: Path
    payload: Mapping[str, Any]


def load_report_artifact(
    index_record: ReportIndexRecord, *, daily_reports_root: str | Path
) -> LoadedReportArtifact:
    if not _is_report_index_record(index_record):
        raise DashboardArtifactValidationError("report artifact validation failed")
    try:
        validate_report_id(
            index_record.report_id,
            trade_date=index_record.trade_date,
            session=index_record.session,
        )
    except (TypeError, ValueError) as exc:
        raise DashboardArtifactValidationError(
            "report artifact validation failed"
        ) from exc
    path, relative_path = _resolve_indexed_path(
        index_record.json_path, daily_reports_root=daily_reports_root
    )
    expected_parts = (
        index_record.trade_date.isoformat(),
        index_record.report_id,
        "report.json",
    )
    if relative_path.parts != expected_parts:
        raise DashboardArtifactValidationError("report artifact validation failed")

    payload = _read_json_object(path, label="report artifact")
    try:
        schema_version = _required_int(payload.get("schema_version"))
    except DashboardArtifactValidationError:
        raise
    if schema_version != 1:
        raise DashboardArtifactUnsupportedSchemaError(
            "report artifact schema is unsupported"
        )
    if _required_text(payload.get("report_type")) != REPORT_TYPE:
        raise DashboardArtifactIdentityError("report artifact identity does not match")
    if (
        _required_text(payload.get("report_id")) != index_record.report_id
        or _required_date_text(payload.get("trade_date")) != index_record.trade_date
        or _required_text(payload.get("session")) != index_record.session
        or _required_text(payload.get("decision_status")) not in DECISION_STATUSES
    ):
        raise DashboardArtifactIdentityError("report artifact identity does not match")
        raise DashboardArtifactValidationError("report artifact validation failed")

    return LoadedReportArtifact(
        report_id=index_record.report_id,
        trade_date=index_record.trade_date,
        session=index_record.session,
        path=path,
        payload=_freeze_json_value(payload),
    )


def load_review_artifact(
    index_record: ReviewIndexRecord, *, daily_reports_root: str | Path
) -> LoadedReviewArtifact:
    if not _is_review_index_record(index_record):
        raise DashboardArtifactValidationError("review artifact validation failed")
    try:
        report_trade_date, report_session = _report_identity(index_record.report_id)
        validate_report_id(
            index_record.report_id,
            trade_date=report_trade_date,
            session=report_session,
        )
        validate_review_id(
            index_record.review_id,
            report_id=index_record.report_id,
            review_date=index_record.review_date,
            evaluation_horizon_trading_days=index_record.evaluation_horizon_trading_days,
        )
    except (TypeError, ValueError) as exc:
        raise DashboardArtifactValidationError(
            "review artifact validation failed"
        ) from exc
    path, relative_path = _resolve_indexed_path(
        index_record.json_path, daily_reports_root=daily_reports_root
    )
    if len(relative_path.parts) != 4 or relative_path.parts != (
        report_trade_date.isoformat(),
        index_record.report_id,
        "reviews",
        f"{index_record.review_id}.json",
    ):
        raise DashboardArtifactValidationError("review artifact validation failed")

    payload = _read_json_object(path, label="review artifact")
    if _required_int(payload.get("schema_version")) != 1:
        raise DashboardArtifactUnsupportedSchemaError(
            "review artifact schema is unsupported"
        )
    if (
        _required_text(payload.get("report_type")) != REVIEW_TYPE
        or _required_text(payload.get("review_id")) != index_record.review_id
        or _required_text(payload.get("report_id")) != index_record.report_id
        or _required_date_text(payload.get("review_date")) != index_record.review_date
        or _required_int(payload.get("evaluation_horizon_trading_days"))
        != index_record.evaluation_horizon_trading_days
    ):
        raise DashboardArtifactIdentityError("review artifact identity does not match")
        raise DashboardArtifactValidationError("review artifact validation failed")
    _validate_reviewed_signals(payload.get("reviewed_signals"))

    return LoadedReviewArtifact(
        review_id=index_record.review_id,
        report_id=index_record.report_id,
        review_date=index_record.review_date,
        path=path,
        payload=_freeze_json_value(payload),
    )


def _resolve_indexed_path(
    index_path: str, *, daily_reports_root: str | Path
) -> tuple[Path, Path]:
    candidate = _validated_relative_path(index_path)
    try:
        suffix = candidate.relative_to(ARTIFACT_PREFIX)
    except ValueError as exc:
        raise DashboardArtifactValidationError("artifact validation failed") from exc
    if len(suffix.parts) < 1:
        raise DashboardArtifactValidationError("artifact validation failed")

    root = Path(daily_reports_root).resolve()
    target = root / suffix
    resolved = target.resolve(strict=False)
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise DashboardArtifactValidationError("artifact validation failed") from exc
    return target, suffix


def _validated_relative_path(value: Any) -> Path:
    if not isinstance(value, str):
        raise DashboardArtifactValidationError("artifact validation failed")
    candidate = Path(value)
    if (
        not value
        or value != value.strip()
        or candidate.is_absolute()
        or candidate.anchor
        or value.startswith("~")
        or value.startswith("./")
        or value.startswith(".\\")
        or value == "."
        or "\\" in value
        or ":" in value
        or any(part in {"..", "."} for part in candidate.parts)
    ):
        raise DashboardArtifactValidationError("artifact validation failed")
    return candidate


def _is_report_index_record(value: Any) -> bool:
    return all(
        hasattr(value, field)
        for field in (
            "report_id",
            "trade_date",
            "session",
            "json_path",
        )
    )


def _is_review_index_record(value: Any) -> bool:
    return all(
        hasattr(value, field)
        for field in (
            "review_id",
            "report_id",
            "review_date",
            "evaluation_horizon_trading_days",
            "json_path",
        )
    )


def _report_identity(report_id: Any) -> tuple[date, str]:
    if not isinstance(report_id, str) or len(report_id) < 12:
        raise ValueError("report identity is invalid")
    try:
        report_date = date.fromisoformat(report_id[:10])
    except ValueError as exc:
        raise ValueError("report identity is invalid") from exc
    remainder = report_id[11:]
    session = remainder.split("-", 1)[0]
    if not session:
        raise ValueError("report identity is invalid")
    return report_date, session


def _read_json_object(path: Path, *, label: str) -> dict[str, Any]:
    try:
        raw = path.read_bytes()
    except FileNotFoundError as exc:
        raise DashboardArtifactNotFoundError(f"{label} not found") from exc
    except OSError as exc:
        raise DashboardArtifactValidationError(f"{label} validation failed") from exc

    try:
        content = json.loads(
            raw.decode("utf-8"), parse_constant=_reject_non_finite_constant
        )
        _validate_json_safe(content, path=label)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise DashboardArtifactValidationError(f"{label} validation failed") from exc
    if not isinstance(content, dict):
        raise DashboardArtifactValidationError(f"{label} validation failed")
    return content


def _reject_non_finite_constant(_: str) -> None:
    raise ValueError("artifact contains non-finite JSON values")


def _validate_json_safe(value: Any, *, path: str) -> None:
    if value is None or isinstance(value, (bool, str, int)):
        return
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError(f"{path} contains non-finite JSON values")
        return
    if isinstance(value, list):
        for index, item in enumerate(value):
            _validate_json_safe(item, path=f"{path}[{index}]")
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"{path} contains a non-string object key")
            _validate_json_safe(item, path=f"{path}.{key}")
        return
    raise ValueError(f"{path} contains a non-JSON-safe value")


def _freeze_json_value(value: Any) -> Any:
    if isinstance(value, MappingProxyType):
        return value
    if isinstance(value, Mapping):
        return MappingProxyType(
            {str(key): _freeze_json_value(item) for key, item in value.items()}
        )
    if isinstance(value, list):
        return tuple(_freeze_json_value(item) for item in value)
    if isinstance(value, tuple):
        return tuple(_freeze_json_value(item) for item in value)
    if isinstance(value, float) and not math.isfinite(value):
        raise DashboardArtifactValidationError("artifact validation failed")
    return value


def _required_text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DashboardArtifactValidationError("artifact validation failed")
    return value


def _required_int(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DashboardArtifactValidationError("artifact validation failed")
    return value


def _required_date_text(value: Any) -> date:
    if not isinstance(value, str):
        raise DashboardArtifactValidationError("artifact validation failed")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise DashboardArtifactValidationError("artifact validation failed") from exc


def _validate_reviewed_signals(value: Any) -> None:
    if not isinstance(value, list):
        raise DashboardArtifactValidationError("review artifact validation failed")
    for item in value:
        if not isinstance(item, dict):
            raise DashboardArtifactValidationError("review artifact validation failed")
        if _required_text(item.get("review_result")) not in REVIEW_RESULTS:
            raise DashboardArtifactValidationError("review artifact validation failed")
