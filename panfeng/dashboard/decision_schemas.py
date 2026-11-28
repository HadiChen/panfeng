"""Stable API DTOs for the v2 read-only decision projection."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import Field

from panfeng.contracts import DecisionStatus
from panfeng.dashboard.decision_summary import Blocker, Verdict
from panfeng.dashboard.schemas import DashboardModel


class DecisionSummary(DashboardModel):
    """One v2 decision as listed by the read-only projection.

    ``trade_date`` / ``session`` / ``generated_at`` come from the report id and
    are ``None`` for artifacts that were not produced by ``make_report_id``
    (hand-made validation directories): those have no knowable identity, so the
    projection reports "unknown" instead of inventing a date.
    """

    report_id: str
    schema_version: int
    input_manifest_hash: str
    # SHA-256 of the on-disk ``report.json`` bytes, computed at read time. The UI
    # can compare it against a known-good value to detect silent tampering.
    content_sha256: str = ""
    status: DecisionStatus
    research_only: bool
    offline: bool
    trade_date: date | None = None
    session: str | None = None
    generated_at: datetime | None = None


class DecisionDetail(DecisionSummary):
    # R-3：只读投影层派生的结论句与结构化阻断项。冻结工件不含这两段，
    # 派生失败时 verdict=None（前端显示「未取证」，不是「无阻断」）。
    verdict: Verdict | None = None
    blockers: list[Blocker] = Field(default_factory=list)
    data_integrity: dict[str, Any]
    market_state: dict[str, Any]
    sector_state: dict[str, Any]
    strategy_candidates: list[dict[str, Any]]
    position_actions: list[dict[str, Any]]
    execution_plan: dict[str, Any]
    # 批次 56：每标的执行计划原样透传；旧于该段的工件缺省为空。
    execution_plans: list[dict[str, Any]] = Field(default_factory=list)
    # 批次 56：pipeline 审阅阶段（如 review_pending）；缺该段的工件为 None。
    pipeline_stage: str | None = None
    t1_plan: dict[str, Any]
    review_hooks: dict[str, Any] | list[Any]
    canonical_objects: list[dict[str, Any]]
    source_dates: dict[str, Any]
    evidence_refs: list[str]
    transition_history: list[dict[str, Any]]
    account_constraints: dict[str, Any]
    # P2-5/P3-3：行为风险提醒（只读展示件）。旧于该段的工件缺省为空 ——
    # 展示层绝不补值或重算。
    behavioral_reminders: list[dict[str, Any]] = Field(default_factory=list)
    # P3-3 / 786: conflict resolutions and the registered lifecycle scope are
    # part of the frozen bundle; older artifacts that lack them project empty.
    conflict_resolutions: list[dict[str, Any]] = Field(default_factory=list)
    lifecycle_scope: dict[str, Any] = Field(default_factory=dict)


class MarketBenchmarkContext(DashboardModel):
    """一个基准指数截至决策交易日的可复核数字（R-4）。"""

    thscode: str
    trade_date: date | None
    close: float | None
    ma20: float | None
    ma60: float | None
    status: str
    bar_count: int


class DecisionMarketContextResponse(DashboardModel):
    """决策包涉及的所有基准的市场明细，按基准代码排序。

    ``status`` 与冻结工件的 ``market_state.status`` 同源判据；数字由
    ``index_daily_bars`` 现算。任一基准不可得时该基准 ``status=unavailable``
    且数字为 None，前端不拿它冒充 weak。
    """

    report_id: str
    trade_date: date | None
    benchmarks: list[MarketBenchmarkContext] = Field(default_factory=list)


class DecisionListResponse(DashboardModel):
    items: list[DecisionSummary] = Field(default_factory=list)
    # ``report_id`` of the previous page's last item, or None on the last page.
    next_cursor: str | None = None


class CandidateDetail(DashboardModel):
    report_id: str
    candidate_id: str
    index: int
    candidate: dict[str, Any]
    evidence_refs: list[str] = Field(default_factory=list)


class DecisionEvidence(DashboardModel):
    report_id: str
    data_integrity: dict[str, Any]
    source_dates: dict[str, Any]
    evidence_refs: list[str]


class DecisionDataQualityRow(DashboardModel):
    """One v2 source gate as shown by the read-only data-quality view.

    ``allowed`` is not invented here: ``v2_pipeline`` blocks the whole decision
    whenever a gate is not ``available``, so the same rule decides the flag.
    """

    gate_key: str
    status: str
    allowed: bool
    reason: str | None = None
    reason_codes: list[str] = Field(default_factory=list)
    data_date: date | None = None
    last_success_at: datetime | None = None
    source_identity: list[str] = Field(default_factory=list)
    evidence_count: int = 0
    error_count: int = 0


class DecisionQualityObservation(DashboardModel):
    """One point-in-time fact, projected through a strict field allowlist.

    Facts carry ``raw_path`` (an absolute local path) and ``raw_content_hash``;
    neither may reach a read-only API response.
    """

    source: str
    thscode: str | None = None
    data_kind: str | None = None
    data_date: date | None = None
    checked_at: datetime | None = None
    adjustment: str | None = None
    fact_key: str | None = None
    reason_codes: list[str] = Field(default_factory=list)


class DecisionDataQualityResponse(DashboardModel):
    report_id: str
    status: str
    reason_codes: list[str] = Field(default_factory=list)
    rows: list[DecisionDataQualityRow] = Field(default_factory=list)
    observations: list[DecisionQualityObservation] = Field(default_factory=list)


class DecisionAccountSnapshot(DashboardModel):
    report_id: str
    account_constraints: dict[str, Any]
    position_actions: list[dict[str, Any]]
    t1_plan: dict[str, Any]


class DecisionReviewHooks(DashboardModel):
    report_id: str
    review_hooks: dict[str, Any] | list[Any]
    transition_history: list[dict[str, Any]]


class TimeSeriesPoint(DashboardModel):
    """One read-only time-series sample (P3-3 / 784 contract).

    ``price`` / ``vwap`` / ``ma5`` / ``ma20`` are server-computed from the
    frozen ``minute_bars`` evidence. The browser must consume them verbatim and
    never recompute, fill gaps, or infer actions.
    """

    time: str
    open: float | None = None
    high: float | None = None
    low: float | None = None
    close: float | None = None
    price: float | None = None
    vwap: float | None = None
    ma5: float | None = None
    ma20: float | None = None
    volume: int | None = None
    turnover: float | None = None


class TimeSeriesAction(DashboardModel):
    """A decision-level action annotation over the whole series."""

    time: str | None = None
    label: str
    action_type: str


class TimeSeriesGap(DashboardModel):
    """An explicit gap marker (e.g. overnight open gap vs prior close)."""

    time: str
    gap_type: str
    pct: float | None = None


class DecisionTimeSeriesResponse(DashboardModel):
    """Persistent v2 read-only time-series contract consumed by ECharts."""

    report_id: str
    thscode: str
    trade_date: date | None = None
    source_status: str
    points: list[TimeSeriesPoint] = Field(default_factory=list)
    actions: list[TimeSeriesAction] = Field(default_factory=list)
    gaps: list[TimeSeriesGap] = Field(default_factory=list)


class SummaryCandidate(DashboardModel):
    """Ten-field read-only candidate row (R-5 / 7.4).

    Full fields stay on the existing detail endpoint.  Missing values are
    ``None`` — never 0 / "" — so the UI cannot mistake a gap for a measurement.
    """

    code: str
    name: str | None = None
    structure: str | None = None
    setup: str | None = None
    classification: str | None = None
    price: float | None = None
    trigger: float | None = None
    invalidation: float | None = None
    blockers: list[str] = Field(default_factory=list)
    executable: bool | None = None


class DecisionSummaryResponse(DashboardModel):
    report_id: str
    verdict: Verdict | None = None
    market: dict[str, Any] = Field(default_factory=dict)
    sectors: list[dict[str, Any]] = Field(default_factory=list)
    candidates: list[SummaryCandidate] = Field(default_factory=list)
    positions: list[dict[str, Any]] = Field(default_factory=list)
    gates: list[dict[str, Any]] = Field(default_factory=list)


__all__ = [
    "CandidateDetail",
    "DecisionSummaryResponse",
    "DecisionAccountSnapshot",
    "DecisionDataQualityResponse",
    "DecisionDataQualityRow",
    "DecisionDetail",
    "DecisionEvidence",
    "DecisionListResponse",
    "DecisionReviewHooks",
    "DecisionSummary",
    "DecisionQualityObservation",
]
