"""Stable, presentation-oriented DTOs for the local dashboard."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum
from typing import Any

from panfeng.contracts import DecisionStatus

from pydantic import BaseModel, ConfigDict, Field


class SourceGateStatus(StrEnum):
    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    STALE = "stale"
    CONFLICT = "conflict"
    SINGLE_SOURCE = "single_source"


class ReviewResult(StrEnum):
    CONFIRMED = "confirmed"
    MISSED = "missed"
    NOT_MISSED = "not_missed"
    FALSE_POSITIVE = "false_positive"
    PENDING = "pending"
    AMBIGUOUS = "ambiguous"
    REVIEW_BLOCKED = "review_blocked"


class DashboardModel(BaseModel):
    model_config = ConfigDict(extra="allow")


class HealthResponse(DashboardModel):
    status: str
    database_readable: bool
    reports_readable: bool
    read_only: bool = True
    local_mode: bool = True


class MetaResponse(DashboardModel):
    api_version: str
    supported_report_schemas: list[int]
    supported_review_schemas: list[int]
    read_only: bool = True
    local_mode: bool = True


class ReportSummary(DashboardModel):
    report_id: str
    trade_date: date
    session: str
    generated_at: datetime
    decision_status: DecisionStatus
    schema_version: int
    input_digest: str


class ReportListResponse(DashboardModel):
    items: list[ReportSummary]
    next_cursor: str | None = None


class FinalAction(DashboardModel):
    rank: int
    action_type: str
    code: str | None = None
    classification: str | None = None
    executable: bool
    reason_codes: list[str] = Field(default_factory=list)
    summary: str | None = None
    evidence_refs: list[str] = Field(default_factory=list)


class OpportunityPool(DashboardModel):
    candidate_count: int = 0
    actionable_count: int = 0
    blocked_count: int = 0
    candidates: list[dict[str, Any]] = Field(default_factory=list)


class SourceObservation(DashboardModel):
    source: str
    status: str
    data_date: date | None = None
    checked_at: datetime | None = None
    last_success_at: datetime | None = None
    provider: str | None = None
    adjustment: str | None = None
    error: str | None = None


class SourceGateView(DashboardModel):
    status: SourceGateStatus
    allowed: bool
    reason: str | None = None
    observations: list[SourceObservation] = Field(default_factory=list)


class DataIntegrity(DashboardModel):
    status: str
    source_gates: dict[str, SourceGateView] = Field(default_factory=dict)
    reason_codes: list[str] = Field(default_factory=list)
    blocked_sections: list[str] = Field(default_factory=list)
    failed_ingestions: list[dict[str, Any]] = Field(default_factory=list)


class ReportDetail(ReportSummary):
    report_type: str
    research_only: bool
    offline: bool
    data_integrity: DataIntegrity
    market_state: dict[str, Any] = Field(default_factory=dict)
    sector_rotation: dict[str, Any] = Field(default_factory=dict)
    opportunity_pool: OpportunityPool
    final_actions: list[FinalAction] = Field(default_factory=list)
    fixed_watchlist: list[dict[str, Any]] = Field(default_factory=list)
    inputs: dict[str, Any] = Field(default_factory=dict)
    review: dict[str, Any] | None = None
    warnings: list[Any] = Field(default_factory=list)


class ReviewSummary(DashboardModel):
    review_id: str
    report_id: str
    review_date: date
    evaluation_horizon_trading_days: int
    confirmed_count: int
    missed_count: int
    false_positive_count: int
    pending_count: int
    ambiguous_count: int
    blocked_count: int


class ReviewSignal(DashboardModel):
    code: str
    review_result: ReviewResult
    name: str | None = None
    signal_classification: str | None = None
    signal_reason_codes: list[str] = Field(default_factory=list)
    review_reason_codes: list[str] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)


class ReviewSummaryCounts(DashboardModel):
    confirmed_count: int
    missed_count: int
    false_positive_count: int
    pending_count: int
    ambiguous_count: int
    blocked_count: int
    total_count: int = 0
    execution_error_count: int = 0
    not_missed_count: int = 0


class ReviewDetail(ReviewSummary):
    report_type: str
    signal_trade_date: date
    generated_at: datetime
    window_start: date
    window_end: date
    summary: ReviewSummaryCounts
    reviewed_signals: list[ReviewSignal] = Field(default_factory=list)


class ReviewListResponse(DashboardModel):
    items: list[ReviewSummary]


class DataQualityRow(DashboardModel):
    gate_key: str
    status: SourceGateStatus
    allowed: bool
    reason: str | None = None
    observations: list[SourceObservation] = Field(default_factory=list)


class DataQualityResponse(DashboardModel):
    report_id: str
    rows: list[DataQualityRow]


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(BaseModel):
    error: ErrorBody


class MinuteBar(DashboardModel):
    timestamp: str | None = None
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    volume: int | None = None
    turnover: float | None = None
    source: str | None = None


class MinuteBarListResponse(DashboardModel):
    thscode: str
    trade_date: str
    count: int
    bars: list[MinuteBar] = Field(default_factory=list)
