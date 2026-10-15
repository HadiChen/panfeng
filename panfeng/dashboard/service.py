"""Read-only projection services for dashboard DTOs."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from pathlib import Path
import re
from typing import Any

from panfeng.dashboard.artifacts import (
    DashboardArtifactIdentityError,
    DashboardArtifactNotFoundError,
    DashboardArtifactUnsupportedSchemaError,
    DashboardArtifactValidationError,
    load_report_artifact,
    load_review_artifact,
)
from panfeng.dashboard.repository import (
    ReportCursor,
    ReportFilters,
    ReadOnlyReportRepository,
    ReportIndexRecord,
    ReviewIndexRecord,
)
from panfeng.contracts import DecisionStatus
from panfeng.dashboard.schemas import (
    DataIntegrity,
    DataQualityResponse,
    DataQualityRow,
    ReportDetail,
    ReportListResponse,
    ReportSummary,
    OpportunityPool,
    ReviewDetail,
    ReviewListResponse,
    ReviewSummary,
    SourceGateView,
    SourceObservation,
)


class DashboardServiceError(Exception):
    """Base class for stable dashboard service failures."""


class ReportNotFoundError(DashboardServiceError):
    """Raised when an indexed report cannot be found."""


class ReviewNotFoundError(DashboardServiceError):
    """Raised when an indexed review cannot be found."""


class ArtifactNotFoundError(DashboardServiceError):
    """Raised when an indexed artifact is missing."""


class UnsupportedArtifactError(DashboardServiceError):
    """Raised when an artifact schema is not supported."""


class ArtifactIdentityConflictError(DashboardServiceError):
    """Raised when an artifact does not match its index identity."""


class ArtifactValidationServiceError(DashboardServiceError):
    """Raised when an artifact is malformed or unsafe."""


class DashboardService:
    def __init__(
        self,
        repository: ReadOnlyReportRepository,
        *,
        daily_reports_root: str | Path,
    ) -> None:
        self.repository = repository
        self.daily_reports_root = Path(daily_reports_root)

    def minute_bars(self, *, thscode: str, trade_date: date) -> dict[str, Any]:
        """``minute_bars`` 证据的只读投影（TODO 189 数据基建出口）。"""

        bars = self.repository.read_minute_bars(thscode=thscode, trade_date=trade_date)
        return {
            "thscode": thscode,
            "trade_date": trade_date.isoformat(),
            "count": len(bars),
            "bars": bars,
        }

    def prior_close(self, *, thscode: str, trade_date: date) -> float | None:
        """Last close before ``trade_date`` for ``thscode`` (read-only)."""

        return self.repository.read_prior_close(thscode=thscode, trade_date=trade_date)

    def list_reports(
        self,
        *,
        filters: ReportFilters | None = None,
        limit: int = 50,
        cursor: ReportCursor | str | None = None,
    ) -> ReportListResponse:
        page = self.repository.list_reports(filters=filters, limit=limit, cursor=cursor)
        return ReportListResponse(
            items=[_report_summary(record) for record in page.records],
            next_cursor=page.next_cursor.encoded if page.next_cursor else None,
        )

    def get_latest_report(self) -> ReportDetail:
        page = self.repository.list_reports(limit=1)
        if not page.records:
            raise ReportNotFoundError("report not found")
        return self._load_report(page.records[0])

    def get_report_detail(self, report_id: str) -> ReportDetail:
        record = self.repository.get_report(report_id)
        if record is None:
            raise ReportNotFoundError("report not found")
        return self._load_report(record)

    def list_report_reviews(self, report_id: str) -> ReviewListResponse:
        if self.repository.get_report(report_id) is None:
            raise ReportNotFoundError("report not found")
        return ReviewListResponse(
            items=[
                _review_summary(record)
                for record in self.repository.list_reviews(report_id)
            ]
        )

    def get_review_detail(self, review_id: str) -> ReviewDetail:
        record = self.repository.get_review(review_id)
        if record is None:
            raise ReviewNotFoundError("review not found")
        try:
            artifact = load_review_artifact(
                record, daily_reports_root=self.daily_reports_root
            )
        except DashboardArtifactNotFoundError as exc:
            raise ArtifactNotFoundError("review artifact not found") from exc
        except DashboardArtifactUnsupportedSchemaError as exc:
            raise UnsupportedArtifactError(
                "review artifact schema is unsupported"
            ) from exc
        except DashboardArtifactIdentityError as exc:
            raise ArtifactIdentityConflictError(
                "review artifact identity conflict"
            ) from exc
        except DashboardArtifactValidationError as exc:
            raise ArtifactValidationServiceError(
                "review artifact validation failed"
            ) from exc
        return _review_detail(record, artifact.payload)

    def get_data_quality(self, report_id: str) -> DataQualityResponse:
        detail = self.get_report_detail(report_id)
        rows = [
            DataQualityRow(
                gate_key=gate_key,
                **gate.model_dump(),
            )
            for gate_key, gate in sorted(detail.data_integrity.source_gates.items())
        ]
        return DataQualityResponse(report_id=report_id, rows=rows)

    def _load_report(self, record: ReportIndexRecord) -> ReportDetail:
        try:
            artifact = load_report_artifact(
                record, daily_reports_root=self.daily_reports_root
            )
        except DashboardArtifactNotFoundError as exc:
            raise ArtifactNotFoundError("report artifact not found") from exc
        except DashboardArtifactUnsupportedSchemaError as exc:
            raise UnsupportedArtifactError(
                "report artifact schema is unsupported"
            ) from exc
        except DashboardArtifactIdentityError as exc:
            raise ArtifactIdentityConflictError(
                "report artifact identity conflict"
            ) from exc
        except DashboardArtifactValidationError as exc:
            raise ArtifactValidationServiceError(
                "report artifact validation failed"
            ) from exc
        return _report_detail(record, artifact.payload)


def _report_summary(record: ReportIndexRecord) -> ReportSummary:
    return ReportSummary(
        report_id=record.report_id,
        trade_date=record.trade_date,
        session=record.session,
        generated_at=record.generated_at,
        decision_status=DecisionStatus(record.decision_status),
        schema_version=record.schema_version,
        input_digest=record.input_digest,
    )


def _review_summary(record: ReviewIndexRecord) -> ReviewSummary:
    return ReviewSummary(
        review_id=record.review_id,
        report_id=record.report_id,
        review_date=record.review_date,
        evaluation_horizon_trading_days=record.evaluation_horizon_trading_days,
        confirmed_count=record.confirmed_count,
        missed_count=record.missed_count,
        false_positive_count=record.false_positive_count,
        pending_count=record.pending_count,
        ambiguous_count=record.ambiguous_count,
        blocked_count=record.blocked_count,
    )


def _report_detail(
    record: ReportIndexRecord, payload: Mapping[str, Any]
) -> ReportDetail:
    plain = _plain_json(payload)
    integrity = plain.get("data_integrity", {})
    integrity = _project_data_integrity(integrity)
    opportunity = plain.get("opportunity_pool", {})
    actions = plain.get("final_actions", [])
    return ReportDetail(
        **_report_summary(record).model_dump(),
        report_type=plain.get("report_type", ""),
        research_only=bool(plain.get("research_only", False)),
        offline=bool(plain.get("offline", False)),
        data_integrity=integrity,
        market_state=_sanitize_json(plain.get("market_state", {})),
        sector_rotation=_sanitize_json(plain.get("sector_rotation", {})),
        opportunity_pool=OpportunityPool.model_validate(
            {
                **_sanitize_json(opportunity),
                "candidates": _sanitize_json(opportunity.get("candidates", [])),
            }
        ),
        final_actions=[_sanitize_json(action) for action in actions],
        fixed_watchlist=_sanitize_json(plain.get("fixed_watchlist", [])),
        inputs=_sanitize_json(plain.get("inputs", {})),
        review=_sanitize_json(plain.get("review"))
        if plain.get("review") is not None
        else None,
        warnings=_sanitize_json(plain.get("warnings", [])),
    )


def _review_detail(
    record: ReviewIndexRecord, payload: Mapping[str, Any]
) -> ReviewDetail:
    plain = _plain_json(payload)
    summary = plain.get("summary", {})
    signals = plain.get("reviewed_signals", [])
    return ReviewDetail(
        **_review_summary(record).model_dump(),
        report_type=plain.get("report_type", ""),
        signal_trade_date=date.fromisoformat(plain["signal_trade_date"]),
        generated_at=plain["generated_at"],
        window_start=date.fromisoformat(plain["window_start"]),
        window_end=date.fromisoformat(plain["window_end"]),
        summary=summary,
        reviewed_signals=[_sanitize_json(signal) for signal in signals],
    )


def _project_data_integrity(value: Any) -> DataIntegrity:
    plain = _sanitize_json(_plain_json(value))
    gates = plain.get("source_gates", {})
    projected_gates: dict[str, SourceGateView] = {}
    for gate_key in sorted(gates):
        gate = gates[gate_key]
        projected_gates[gate_key] = SourceGateView(
            status=gate.get("status"),
            allowed=gate.get("allowed", False),
            reason=gate.get("reason"),
            observations=[
                SourceObservation(**item) for item in gate.get("observations", [])
            ],
        )
    return DataIntegrity(
        status=plain.get("status", ""),
        source_gates=projected_gates,
        reason_codes=plain.get("reason_codes", []),
        blocked_sections=plain.get("blocked_sections", []),
        failed_ingestions=plain.get("failed_ingestions", []),
    )


def _plain_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {key: _plain_json(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_plain_json(item) for item in value]
    if isinstance(value, list):
        return [_plain_json(item) for item in value]
    return value


def _sanitize_json(value: Any) -> Any:
    if isinstance(value, Mapping):
        return {
            str(key): _sanitize_json(item)
            for key, item in value.items()
            if not _is_sensitive_key(str(key))
        }
    if isinstance(value, list):
        return [_sanitize_json(item) for item in value]
    if isinstance(value, str):
        return _sanitize_text(value)
    return value


def _sanitize_text(value: str) -> str:
    if (
        "RAW_PROVIDER_RESPONSE" in value
        or "provider stderr" in value
        or "Traceback" in value
        or re.search(r"https?://", value, flags=re.IGNORECASE)
        or re.search(r"(?:^|[\s:(])/(?:[^/\s]+/)", value)
        or re.search(r"(?:^|[\s:(])[A-Za-z]:[\\/]", value)
    ):
        return "provider error redacted"
    return value[:512]


def _is_sensitive_key(key: str) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", "_", key.lower()).strip("_")
    return normalized in {
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "authorization",
        "password",
        "secret",
        "client_secret",
        "app_secret",
        "provider_url",
        "raw_url",
        "raw_response",
    }
