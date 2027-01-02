"""GET-only FastAPI application for the local read-only dashboard."""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from pathlib import Path, PurePosixPath
import re
from typing import Any
from urllib.parse import unquote
import uuid

from panfeng.reports.artifacts import parse_report_id

import duckdb
from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError

from panfeng.dashboard.config import DashboardConfig, load_dashboard_config
from panfeng.dashboard.db_unavailable import DashboardDatabaseUnavailableError
from panfeng.dashboard.artifact_files import (
    ArtifactInvalidError as DbArtifactInvalidError,
    ArtifactMissingError as DbArtifactMissingError,
)
from panfeng.dashboard.account_api import (
    AccountFilterError,
    AccountNoDataError,
    AccountQueryService,
)
from panfeng.dashboard.market_api import (
    MarketFilterError,
    MarketNoDataError,
    MarketQueryService,
)
from panfeng.dashboard.market_schemas import (
    BarsResponse,
    IndicatorResponse,
    LimitPoolsResponse,
    SectorsResponse,
    SentimentResponse,
    SymbolDirectoryResponse,
)
from panfeng.dashboard.account_schemas import (
    AccountSummaryResponse,
    LotsResponse,
    OperationMetricsResponse,
    PaperRoundResponse,
    ReportRunsResponse,
    SourceStatusResponse,
    StopAdjustmentsResponse,
    TransactionsResponse,
)
from panfeng.dashboard.review_api import (
    ReviewAggregateService,
    ReviewFilterError,
)
from panfeng.dashboard.review_schemas import (
    AnomaliesResponse,
    MfeMaeResponse,
)
from panfeng.dashboard.decision_api import (
    DEFAULT_DECISION_LIMIT,
    MAX_DECISION_LIMIT,
    DecisionAccountSnapshot,
    CandidateDetail,
    DecisionArtifactConflictError,
    DecisionArtifactInvalidError,
    DecisionArtifactMissingError,
    DecisionBundleStore,
    DecisionDataQualityResponse,
    DecisionDetail,
    DecisionEvidence,
    DecisionFilterError,
    DecisionFilters,
    DecisionListResponse,
    DecisionMarketContextResponse,
    DecisionNotFoundError,
    DecisionProjectionService,
    DecisionReviewHooks,
    DecisionSummaryResponse,
    DecisionTimeSeriesResponse,
)
from panfeng.dashboard.lifecycle_api import (
    PaperCalendarService,
    PoolLifecycleService,
    TodayRunsService,
)
from panfeng.dashboard.lifecycle_schemas import (
    PoolCurrentResponse,
    PoolDiffResponse,
    PoolVersionsResponse,
    PnlCalendarResponse,
    TodayRunsResponse,
)
from panfeng.dashboard.repository import ReadOnlyReportRepository, ReportFilters
from panfeng.dashboard.research_api import (
    DEFAULT_FACTOR_TOP,
    DEFAULT_ROTATION_TOP,
    AttributionResponse,
    EventGatesResponse,
    FactorRankingResponse,
    MlObservationResponse,
    MlReadinessResponse,
    ResearchArtifactInvalidError,
    ResearchArtifactMissingError,
    ResearchFilterError,
    ResearchProjectionService,
    ResearchArtifactStore,
    RotationRankingResponse,
    StopBaselineReplayResponse,
    WalkForwardResponse,
)
from panfeng.contracts import DecisionStatus
from panfeng.dashboard.schemas import (
    DataQualityResponse,
    ErrorBody,
    ErrorResponse,
    HealthResponse,
    MetaResponse,
    MinuteBarListResponse,
    ReportDetail,
    ReportListResponse,
    ReviewDetail,
    ReviewListResponse,
)
from panfeng.dashboard.service import (
    ArtifactIdentityConflictError,
    ArtifactNotFoundError,
    ArtifactValidationServiceError,
    DashboardService,
    ReportNotFoundError,
    ReviewNotFoundError,
    UnsupportedArtifactError,
)


def create_app(
    config: DashboardConfig | None = None,
    *,
    service: DashboardService | None = None,
    decision_service: DecisionProjectionService | None = None,
    research_service: ResearchProjectionService | None = None,
    market_service: MarketQueryService | None = None,
    account_service: AccountQueryService | None = None,
    review_service: ReviewAggregateService | None = None,
    pool_service: PoolLifecycleService | None = None,
    calendar_service: PaperCalendarService | None = None,
    today_runs_service: TodayRunsService | None = None,
) -> FastAPI:
    """Build an app without opening storage until a request needs it."""

    active_config = config or load_dashboard_config()
    app = FastAPI(
        title="Panfeng Local Dashboard",
        version="1.0",
        description="Local read-only views of immutable Panfeng reports.",
    )
    app.state.dashboard_config = active_config
    app.state.dashboard_service = service
    app.state.decision_service = decision_service
    app.state.research_service = research_service
    app.state.market_service = market_service
    app.state.account_service = account_service
    app.state.review_service = review_service
    app.state.pool_service = pool_service
    app.state.calendar_service = calendar_service
    app.state.today_runs_service = today_runs_service

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        request.state.request_id = request_id[:128]
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        return response

    @app.exception_handler(DashboardApiError)
    async def dashboard_error_handler(request: Request, exc: DashboardApiError):
        return _error_response(request, exc.code, exc.message, exc.status_code)

    @app.exception_handler(ValueError)
    async def value_error_handler(request: Request, exc: ValueError):
        return _error_response(request, "invalid_request", str(exc), 422)

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(
        request: Request, exc: RequestValidationError
    ):
        return _error_response(
            request, "invalid_request", "invalid request parameters", 422
        )

    @app.exception_handler(ValidationError)
    async def pydantic_validation_error_handler(request: Request, exc: ValidationError):
        return _error_response(
            request, "artifact_invalid", "artifact validation failed", 422
        )

    def get_service() -> Generator[DashboardService, None, None]:
        injected = app.state.dashboard_service
        if injected is not None:
            yield injected
            return
        repository = ReadOnlyReportRepository(active_config.database_path)
        try:
            yield DashboardService(
                repository, daily_reports_root=active_config.daily_reports_root
            )
        finally:
            repository.close()

    def get_decision_service() -> Generator[DecisionProjectionService, None, None]:
        injected = app.state.decision_service
        if injected is not None:
            yield injected
            return
        yield DecisionProjectionService(
            DecisionBundleStore(active_config.project_root / "data" / "reports" / "v2")
        )

    def get_research_service() -> Generator[ResearchProjectionService, None, None]:
        injected = app.state.research_service
        if injected is not None:
            yield injected
            return
        # config 的 __post_init__ 已把三个根解析到 project_root 之内；此处再
        # 兜一次底 —— 配置缺失就是错误，不退回任何猜测路径。
        factor_root = active_config.factor_reports_root
        rotation_root = active_config.rotation_reports_root
        event_root = active_config.event_reports_root
        evidence_root = active_config.evidence_root
        if (
            factor_root is None
            or rotation_root is None
            or event_root is None
            or evidence_root is None
        ):
            raise RuntimeError("research artifact roots are not configured")
        yield ResearchProjectionService(
            ResearchArtifactStore(
                factor_root=factor_root,
                rotation_root=rotation_root,
                event_root=event_root,
                evidence_root=evidence_root,
            ),
            database_path=active_config.database_path,
        )

    def get_market_service() -> Generator[MarketQueryService, None, None]:
        injected = app.state.market_service
        if injected is not None:
            yield injected
            return
        market = MarketQueryService(active_config.database_path)
        try:
            yield market
        finally:
            market.close()

    def get_account_service() -> Generator[AccountQueryService, None, None]:
        injected = app.state.account_service
        if injected is not None:
            yield injected
            return
        account = AccountQueryService(
            active_config.database_path,
            v2_reports_root=active_config.project_root / "data" / "reports" / "v2",
        )
        try:
            yield account
        finally:
            account.close()

    def get_review_service() -> Generator[ReviewAggregateService, None, None]:
        injected = app.state.review_service
        if injected is not None:
            yield injected
            return
        review = ReviewAggregateService(
            active_config.database_path,
            project_root=active_config.project_root,
        )
        try:
            yield review
        finally:
            review.close()

    def get_pool_service() -> PoolLifecycleService:
        injected = app.state.pool_service
        if injected is not None:
            return injected
        return PoolLifecycleService(
            active_config.project_root, evidence_root=active_config.evidence_root
        )

    def get_calendar_service() -> PaperCalendarService:
        injected = app.state.calendar_service
        if injected is not None:
            return injected
        return PaperCalendarService(active_config.project_root)

    def get_today_runs_service() -> TodayRunsService:
        injected = app.state.today_runs_service
        if injected is not None:
            return injected
        return TodayRunsService(active_config.project_root)

    @app.get("/api/v1/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(
            status="ok",
            database_readable=active_config.database_path.is_file(),
            reports_readable=active_config.daily_reports_root.is_dir(),
        )

    @app.get("/api/v1/meta", response_model=MetaResponse)
    def meta() -> MetaResponse:
        return MetaResponse(
            api_version="v1",
            supported_report_schemas=[1],
            supported_review_schemas=[1],
        )

    @app.get("/api/v1/reports", response_model=ReportListResponse)
    def reports(
        trade_date: date | None = Query(default=None),
        trade_date_from: date | None = Query(default=None),
        trade_date_to: date | None = Query(default=None),
        session: str | None = Query(default=None),
        decision_status: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=500),
        cursor: str | None = Query(default=None),
        dashboard_service: DashboardService = Depends(get_service),
    ) -> ReportListResponse:
        filters = ReportFilters(
            trade_date=trade_date,
            trade_date_from=trade_date_from,
            trade_date_to=trade_date_to,
            sessions=(session,) if session is not None else (),
            decision_statuses=(decision_status,) if decision_status is not None else (),
        )
        return dashboard_service.list_reports(
            filters=filters, limit=limit, cursor=cursor
        )

    @app.get("/api/v1/reports/latest", response_model=ReportDetail)
    def latest_report(
        dashboard_service: DashboardService = Depends(get_service),
    ) -> ReportDetail:
        return dashboard_service.get_latest_report()

    @app.get("/api/v1/reports/{report_id}", response_model=ReportDetail)
    def report_detail(
        report_id: str,
        dashboard_service: DashboardService = Depends(get_service),
    ) -> ReportDetail:
        return dashboard_service.get_report_detail(_bounded_id(report_id, "report_id"))

    @app.get("/api/v1/reports/{report_id}/reviews", response_model=ReviewListResponse)
    def report_reviews(
        report_id: str,
        dashboard_service: DashboardService = Depends(get_service),
    ) -> ReviewListResponse:
        return dashboard_service.list_report_reviews(
            _bounded_id(report_id, "report_id")
        )

    @app.get(
        "/api/v1/reports/{report_id}/data-quality",
        response_model=DataQualityResponse,
    )
    def report_data_quality(
        report_id: str,
        dashboard_service: DashboardService = Depends(get_service),
    ) -> DataQualityResponse:
        return dashboard_service.get_data_quality(_bounded_id(report_id, "report_id"))

    @app.get("/api/v1/reviews/{review_id}", response_model=ReviewDetail)
    def review_detail(
        review_id: str,
        dashboard_service: DashboardService = Depends(get_service),
    ) -> ReviewDetail:
        return dashboard_service.get_review_detail(_bounded_id(review_id, "review_id"))

    @app.get("/api/v1/decisions", response_model=DecisionListResponse)
    def decisions(
        trade_date: date | None = Query(default=None),
        trade_date_from: date | None = Query(default=None),
        trade_date_to: date | None = Query(default=None),
        session: str | None = Query(default=None),
        status: DecisionStatus | None = Query(default=None),
        limit: int = Query(default=DEFAULT_DECISION_LIMIT, ge=1, le=MAX_DECISION_LIMIT),
        cursor: str | None = Query(default=None),
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionListResponse:
        return decision_service.list_decisions(
            DecisionFilters(
                trade_date=trade_date,
                trade_date_from=trade_date_from,
                trade_date_to=trade_date_to,
                session=session,
                status=status,
            ),
            limit=limit,
            cursor=cursor,
        )

    @app.get("/api/v1/decisions/latest", response_model=DecisionDetail)
    def latest_decision(
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionDetail:
        return decision_service.latest()

    @app.get("/api/v1/decisions/{report_id}", response_model=DecisionDetail)
    def decision_detail(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionDetail:
        return decision_service.detail(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v1/decisions/{report_id}/candidates/{candidate_id}",
        response_model=CandidateDetail,
    )
    def decision_candidate(
        report_id: str,
        candidate_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> CandidateDetail:
        return decision_service.candidate(
            _bounded_id(report_id, "report_id"),
            _bounded_id(candidate_id, "candidate_id"),
        )

    @app.get("/api/v1/decisions/{report_id}/evidence", response_model=DecisionEvidence)
    def decision_evidence(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionEvidence:
        return decision_service.evidence(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v1/decisions/{report_id}/account",
        response_model=DecisionAccountSnapshot,
    )
    def decision_account(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionAccountSnapshot:
        return decision_service.account(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v1/decisions/{report_id}/data-quality",
        response_model=DecisionDataQualityResponse,
    )
    def decision_data_quality(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionDataQualityResponse:
        return decision_service.data_quality(_bounded_id(report_id, "report_id"))

    @app.get("/api/v1/decisions/{report_id}/review", response_model=DecisionReviewHooks)
    def decision_review(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionReviewHooks:
        return decision_service.review(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v1/market/minute-bars/{thscode}",
        response_model=MinuteBarListResponse,
    )
    def market_minute_bars(
        thscode: str,
        trade_date: date = Query(..., description="交易日 YYYY-MM-DD"),
        service: DashboardService = Depends(get_service),
    ) -> MinuteBarListResponse:
        return MinuteBarListResponse(
            **service.minute_bars(
                thscode=_bounded_id(thscode, "thscode"), trade_date=trade_date
            )
        )

    @app.get(
        "/api/v1/decisions/{report_id}/timeseries/{thscode}",
        response_model=DecisionTimeSeriesResponse,
    )
    def decision_timeseries(
        report_id: str,
        thscode: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
        service: DashboardService = Depends(get_service),
    ) -> DecisionTimeSeriesResponse:
        rid = _bounded_id(report_id, "report_id")
        tsc = _bounded_id(thscode, "thscode")
        identity = parse_report_id(rid)
        trade_date = identity.trade_date if identity is not None else None
        bars: list[dict[str, Any]] = []
        prior_close: float | None = None
        if trade_date is not None:
            bars_response = service.minute_bars(thscode=tsc, trade_date=trade_date)
            bars = bars_response.get("bars") or []
            prior_close = service.prior_close(thscode=tsc, trade_date=trade_date)
        return decision_service.timeseries(rid, tsc, bars, prior_close)

    # --- P3-3 / TODO:780-784: 独立 /api/v2 只读命名空间 -------------------
    # /api/v2 与 /api/v1/decisions* 共享同一 fail-closed 投影服务与强类型响应模型
    # （同一现行契约，接口版本号不同）；命名空间独立，写方法显式拒绝。
    @app.get("/api/v2/decisions", response_model=DecisionListResponse)
    def v2_decisions(
        trade_date: date | None = Query(default=None),
        trade_date_from: date | None = Query(default=None),
        trade_date_to: date | None = Query(default=None),
        session: str | None = Query(default=None),
        status: DecisionStatus | None = Query(default=None),
        limit: int = Query(default=DEFAULT_DECISION_LIMIT, ge=1, le=MAX_DECISION_LIMIT),
        cursor: str | None = Query(default=None),
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionListResponse:
        return decision_service.list_decisions(
            DecisionFilters(
                trade_date=trade_date,
                trade_date_from=trade_date_from,
                trade_date_to=trade_date_to,
                session=session,
                status=status,
            ),
            limit=limit,
            cursor=cursor,
        )

    @app.get("/api/v2/decisions/latest", response_model=DecisionDetail)
    def v2_latest_decision(
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionDetail:
        return decision_service.latest()

    @app.get("/api/v2/decisions/{report_id}", response_model=DecisionDetail)
    def v2_decision_detail(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionDetail:
        return decision_service.detail(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v2/decisions/{report_id}/summary",
        response_model=DecisionSummaryResponse,
    )
    def v2_decision_summary(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionSummaryResponse:
        return decision_service.summary(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v2/decisions/{report_id}/market-context",
        response_model=DecisionMarketContextResponse,
    )
    def v2_decision_market_context(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
        market: MarketQueryService = Depends(get_market_service),
    ) -> DecisionMarketContextResponse:
        return decision_service.market_context(
            _bounded_id(report_id, "report_id"), market
        )

    @app.get(
        "/api/v2/decisions/{report_id}/candidates/{candidate_id}",
        response_model=CandidateDetail,
    )
    def v2_decision_candidate(
        report_id: str,
        candidate_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> CandidateDetail:
        return decision_service.candidate(
            _bounded_id(report_id, "report_id"),
            _bounded_id(candidate_id, "candidate_id"),
        )

    @app.get(
        "/api/v2/decisions/{report_id}/evidence",
        response_model=DecisionEvidence,
    )
    def v2_decision_evidence(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionEvidence:
        return decision_service.evidence(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v2/decisions/{report_id}/account",
        response_model=DecisionAccountSnapshot,
    )
    def v2_decision_account(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionAccountSnapshot:
        return decision_service.account(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v2/decisions/{report_id}/data-quality",
        response_model=DecisionDataQualityResponse,
    )
    def v2_decision_data_quality(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionDataQualityResponse:
        return decision_service.data_quality(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v2/decisions/{report_id}/review",
        response_model=DecisionReviewHooks,
    )
    def v2_decision_review(
        report_id: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
    ) -> DecisionReviewHooks:
        return decision_service.review(_bounded_id(report_id, "report_id"))

    @app.get(
        "/api/v2/decisions/{report_id}/timeseries/{thscode}",
        response_model=DecisionTimeSeriesResponse,
    )
    def v2_decision_timeseries(
        report_id: str,
        thscode: str,
        decision_service: DecisionProjectionService = Depends(get_decision_service),
        service: DashboardService = Depends(get_service),
    ) -> DecisionTimeSeriesResponse:
        rid = _bounded_id(report_id, "report_id")
        tsc = _bounded_id(thscode, "thscode")
        identity = parse_report_id(rid)
        trade_date = identity.trade_date if identity is not None else None
        bars: list[dict[str, Any]] = []
        prior_close: float | None = None
        if trade_date is not None:
            bars_response = service.minute_bars(thscode=tsc, trade_date=trade_date)
            bars = bars_response.get("bars") or []
            prior_close = service.prior_close(thscode=tsc, trade_date=trade_date)
        return decision_service.timeseries(rid, tsc, bars, prior_close)

    # 批次 57：研究族只读端点（UI 优化批次 C-1）。工件原样透传、不重算，
    # 写方法由下面的 v2 通配守卫统一 405。
    @app.get("/api/v2/research/factor-ranking", response_model=FactorRankingResponse)
    def v2_research_factor_ranking(
        date: str | None = Query(default=None),
        top: int = Query(default=DEFAULT_FACTOR_TOP),
        sort: str | None = Query(default=None),
        evidence_status: str | None = Query(default=None),
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> FactorRankingResponse:
        return research_service.factor_ranking(
            trade_date=date, top=top, sort=sort, evidence_status=evidence_status
        )

    @app.get(
        "/api/v2/research/rotation-ranking", response_model=RotationRankingResponse
    )
    def v2_research_rotation_ranking(
        date: str | None = Query(default=None),
        top: int = Query(default=DEFAULT_ROTATION_TOP),
        tier: str | None = Query(default=None),
        full_equity_curve: bool = Query(default=False),
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> RotationRankingResponse:
        return research_service.rotation_ranking(
            trade_date=date,
            top=top,
            tier=tier,
            full_equity_curve=full_equity_curve,
        )

    @app.get(
        "/api/v2/research/stop-baseline-replay",
        response_model=StopBaselineReplayResponse,
    )
    def v2_research_stop_baseline_replay(
        include_positions: bool = Query(default=False),
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> StopBaselineReplayResponse:
        return research_service.stop_baseline_replay(
            include_positions=include_positions
        )

    @app.get("/api/v2/research/walk-forward", response_model=WalkForwardResponse)
    def v2_research_walk_forward(
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> WalkForwardResponse:
        return research_service.walk_forward()

    @app.get("/api/v2/research/ml-readiness", response_model=MlReadinessResponse)
    def v2_research_ml_readiness(
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> MlReadinessResponse:
        return research_service.ml_readiness()

    @app.get("/api/v2/research/ml-observation", response_model=MlObservationResponse)
    def v2_research_ml_observation(
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> MlObservationResponse:
        return research_service.ml_observation()

    @app.get("/api/v2/research/event-gates", response_model=EventGatesResponse)
    def v2_research_event_gates(
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> EventGatesResponse:
        return research_service.event_gates()

    @app.get("/api/v2/research/attribution/{kind}", response_model=AttributionResponse)
    def v2_research_attribution(
        kind: str,
        records: bool = Query(default=False),
        research_service: ResearchProjectionService = Depends(get_research_service),
    ) -> AttributionResponse:
        return research_service.attribution(kind, include_records=records)

    # ------------------------------------------------------------------ #
    # 批次 58：库表只读端点 + 复盘聚合（C-1b）。全部 GET-only，必须注册在
    # v2 通配 405 守卫之前。
    # ------------------------------------------------------------------ #

    @app.get("/api/v2/market/daily-bars/{thscode:path}", response_model=BarsResponse)
    def v2_market_daily_bars(
        thscode: str,
        limit: int = Query(default=120),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> BarsResponse:
        return market.daily_bars(
            table="daily_bars",
            thscode=thscode,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
        )

    @app.get("/api/v2/market/index-bars/{thscode:path}", response_model=BarsResponse)
    def v2_market_index_bars(
        thscode: str,
        limit: int = Query(default=120),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> BarsResponse:
        return market.daily_bars(
            table="index_daily_bars",
            thscode=thscode,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
        )

    @app.get("/api/v2/market/fund-bars/{thscode:path}", response_model=BarsResponse)
    def v2_market_fund_bars(
        thscode: str,
        limit: int = Query(default=120),
        date_from: str | None = Query(default=None),
        date_to: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> BarsResponse:
        return market.daily_bars(
            table="fund_daily_bars",
            thscode=thscode,
            limit=limit,
            date_from=date_from,
            date_to=date_to,
        )

    @app.get("/api/v2/market/limit-pools", response_model=LimitPoolsResponse)
    def v2_market_limit_pools(
        date: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> LimitPoolsResponse:
        return market.limit_pools(date_value=date)

    @app.get("/api/v2/market/sentiment", response_model=SentimentResponse)
    def v2_market_sentiment(
        date: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> SentimentResponse:
        return market.sentiment(date_value=date)

    @app.get("/api/v2/sectors", response_model=SectorsResponse)
    def v2_sectors(
        date: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> SectorsResponse:
        return market.sectors(date_value=date)

    @app.get("/api/v2/indicators/{thscode:path}", response_model=IndicatorResponse)
    def v2_indicators(
        thscode: str,
        date: str | None = Query(default=None),
        market: MarketQueryService = Depends(get_market_service),
    ) -> IndicatorResponse:
        return market.indicator(thscode=thscode, date_value=date)

    @app.get("/api/v2/market/symbols", response_model=SymbolDirectoryResponse)
    def v2_market_symbols(
        market: MarketQueryService = Depends(get_market_service),
    ) -> SymbolDirectoryResponse:
        return market.symbol_directory()

    @app.get("/api/v2/account/summary", response_model=AccountSummaryResponse)
    def v2_account_summary(
        account: AccountQueryService = Depends(get_account_service),
    ) -> AccountSummaryResponse:
        return account.summary()

    @app.get("/api/v2/account/transactions", response_model=TransactionsResponse)
    def v2_account_transactions(
        limit: int = Query(default=100),
        account: AccountQueryService = Depends(get_account_service),
    ) -> TransactionsResponse:
        return account.transactions(limit=limit)

    @app.get("/api/v2/account/lots", response_model=LotsResponse)
    def v2_account_lots(
        limit: int = Query(default=100),
        account: AccountQueryService = Depends(get_account_service),
    ) -> LotsResponse:
        return account.lots(limit=limit)

    @app.get("/api/v2/account/paper-round", response_model=PaperRoundResponse)
    def v2_account_paper_round(
        date: str | None = Query(default=None),
        account: AccountQueryService = Depends(get_account_service),
    ) -> PaperRoundResponse:
        return account.paper_round(date_value=date)

    @app.get("/api/v2/account/stop-adjustments", response_model=StopAdjustmentsResponse)
    def v2_account_stop_adjustments(
        account_id: str | None = Query(default=None),
        symbol: str | None = Query(default=None),
        limit: int = Query(default=100),
        account: AccountQueryService = Depends(get_account_service),
    ) -> StopAdjustmentsResponse:
        return account.stop_adjustments(
            account_id=account_id, symbol=symbol, limit=limit
        )

    @app.get("/api/v2/ops/source-status", response_model=SourceStatusResponse)
    def v2_ops_source_status(
        window_days: int = Query(default=7),
        account: AccountQueryService = Depends(get_account_service),
    ) -> SourceStatusResponse:
        return account.source_status(window_days=window_days)

    @app.get("/api/v2/ops/metrics", response_model=OperationMetricsResponse)
    def v2_ops_metrics(
        date: str | None = Query(default=None),
        account: AccountQueryService = Depends(get_account_service),
    ) -> OperationMetricsResponse:
        return account.metrics(date_value=date)

    @app.get("/api/v2/ops/runs", response_model=ReportRunsResponse)
    def v2_ops_runs(
        limit: int = Query(default=50),
        account: AccountQueryService = Depends(get_account_service),
    ) -> ReportRunsResponse:
        return account.runs(limit=limit)

    @app.get("/api/v2/reviews/anomalies", response_model=AnomaliesResponse)
    def v2_reviews_anomalies(
        date: str | None = Query(default=None),
        review: ReviewAggregateService = Depends(get_review_service),
    ) -> AnomaliesResponse:
        return review.anomalies(date_value=date)

    @app.get("/api/v2/reviews/mfe-mae", response_model=MfeMaeResponse)
    def v2_reviews_mfe_mae(
        from_: str | None = Query(default=None, alias="from"),
        to: str | None = Query(default=None),
        review: ReviewAggregateService = Depends(get_review_service),
    ) -> MfeMaeResponse:
        return review.mfe_mae(from_value=from_, to_value=to)

    @app.get("/api/v2/pool/current", response_model=PoolCurrentResponse)
    def v2_pool_current(
        pool: PoolLifecycleService = Depends(get_pool_service),
    ) -> PoolCurrentResponse:
        return pool.current()

    @app.get("/api/v2/pool/diff", response_model=PoolDiffResponse)
    def v2_pool_diff(
        pool: PoolLifecycleService = Depends(get_pool_service),
    ) -> PoolDiffResponse:
        return pool.diff()

    @app.get("/api/v2/pool/versions", response_model=PoolVersionsResponse)
    def v2_pool_versions(
        pool: PoolLifecycleService = Depends(get_pool_service),
    ) -> PoolVersionsResponse:
        return pool.versions()

    @app.get("/api/v2/account/pnl-calendar", response_model=PnlCalendarResponse)
    def v2_account_pnl_calendar(
        month: str = Query(default=...),
        calendar: PaperCalendarService = Depends(get_calendar_service),
    ) -> PnlCalendarResponse:
        return calendar.month(month)

    @app.get("/api/v2/ops/today-runs", response_model=TodayRunsResponse)
    def v2_ops_today_runs(
        date: str = Query(default=...),
        runs: TodayRunsService = Depends(get_today_runs_service),
    ) -> TodayRunsResponse:
        return runs.date_runs(date)

    @app.api_route(
        "/api/v2/{v2_path:path}",
        methods=["POST", "PUT", "PATCH", "DELETE"],
        include_in_schema=False,
    )
    def v2_write_methods_rejected(v2_path: str) -> JSONResponse:
        # TODO:780: 写方法必须明确拒绝，且不得改变账户/批次/工件/运行状态。
        return JSONResponse(
            status_code=405,
            content={
                "error": {
                    "code": "v2_read_only",
                    "message": (
                        "the v2 dashboard serves GET queries only; "
                        "write methods are rejected"
                    ),
                }
            },
        )

    install_service_error_mapping(app)
    return app


class DashboardApiError(Exception):
    def __init__(self, code: str, message: str, status_code: int) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def _bounded_id(value: str, field: str) -> str:
    if (
        not value
        or len(value) > 256
        or value != value.strip()
        or "/" in value
        or "\\" in value
    ):
        raise DashboardApiError("invalid_request", f"invalid {field}", 422)
    return value


def _error_response(
    request: Request, code: str, message: str, status_code: int
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", uuid.uuid4().hex)
    safe_message = _safe_message(message)
    body = ErrorResponse(
        error=ErrorBody(code=code, message=safe_message, request_id=request_id)
    )
    return JSONResponse(status_code=status_code, content=body.model_dump(mode="json"))


def _safe_message(message: str) -> str:
    if not isinstance(message, str):
        return "dashboard request failed"
    if re.search(
        r"raw_provider_response|select\s|traceback|https?://|"
        r"api[-_ ]?key|access[-_ ]?token|refresh[-_ ]?token|"
        r"client[-_ ]?secret|authorization|bearer\s|\btoken\b|\bsecret\b",
        message,
        flags=re.IGNORECASE,
    ):
        return "dashboard request failed"
    if (
        re.search(r"(?:^|[\s:(='\"])/(?!/)[^\s]+", message)
        or re.search(r"(?:^|[\s:(='\"])[A-Za-z]:[\\/]", message)
        or re.search(r"(?:^|[\s:(='\"])(?:\\{2,}|//+)[^\\/\s]+[\\/]+", message)
    ):
        return "dashboard request failed"
    return message[:512]


def install_service_error_mapping(app: FastAPI) -> None:
    """Map service exceptions after app creation (keeps the factory testable)."""

    mappings = (
        (
            DashboardDatabaseUnavailableError,
            "database_unavailable",
            "database is unavailable",
            503,
        ),
        (duckdb.Error, "database_unavailable", "database is unavailable", 503),
        (ReportNotFoundError, "report_not_found", "report not found", 404),
        (ReviewNotFoundError, "review_not_found", "review not found", 404),
        (
            ArtifactNotFoundError,
            "artifact_missing",
            "indexed artifact is unavailable",
            404,
        ),
        (
            UnsupportedArtifactError,
            "unsupported_artifact_schema",
            "artifact schema is unsupported",
            422,
        ),
        (
            ArtifactIdentityConflictError,
            "artifact_identity_conflict",
            "artifact identity conflict",
            409,
        ),
        (
            ArtifactValidationServiceError,
            "artifact_invalid",
            "artifact validation failed",
            422,
        ),
        (DecisionNotFoundError, "decision_not_found", "decision not found", 404),
        (
            DecisionArtifactMissingError,
            "decision_artifact_missing",
            "decision artifact is unavailable",
            404,
        ),
        (
            DecisionArtifactConflictError,
            "decision_artifact_conflict",
            "decision artifact identity conflict",
            409,
        ),
        (
            DecisionArtifactInvalidError,
            "decision_artifact_invalid",
            "decision artifact is invalid",
            422,
        ),
        (
            DecisionFilterError,
            "decision_filter_invalid",
            "decision filter is invalid",
            422,
        ),
        # 批次 57：研究族端点复用同一套 fail-closed 语义。
        (
            ResearchArtifactMissingError,
            "artifact_missing",
            "research artifact is unavailable",
            404,
        ),
        (
            ResearchArtifactInvalidError,
            "artifact_invalid",
            "research artifact is invalid",
            422,
        ),
        (
            ResearchFilterError,
            "research_filter_invalid",
            "research filter is invalid",
            422,
        ),
        # 批次 58：库表/工件端点复用同一套 fail-closed 语义。
        (MarketFilterError, "market_filter_invalid", "market filter is invalid", 422),
        (MarketNoDataError, "no_data", "snapshot has no data for this date", 404),
        (
            AccountFilterError,
            "account_filter_invalid",
            "account filter is invalid",
            422,
        ),
        (AccountNoDataError, "no_data", "snapshot has no data for this date", 404),
        (ReviewFilterError, "review_filter_invalid", "review filter is invalid", 422),
        (
            DbArtifactMissingError,
            "artifact_missing",
            "artifact is unavailable",
            404,
        ),
        (
            DbArtifactInvalidError,
            "artifact_invalid",
            "artifact is invalid",
            422,
        ),
    )
    for exception_type, code, message, status in mappings:

        async def handler(
            request: Request,
            exc: Exception,
            *,
            _code=code,
            _message=message,
            _status=status,
        ):
            return _error_response(request, _code, _message, _status)

        app.add_exception_handler(exception_type, handler)


def create_dashboard_app(
    config: DashboardConfig | None = None,
    *,
    service: DashboardService | None = None,
    decision_service: DecisionProjectionService | None = None,
    research_service: ResearchProjectionService | None = None,
    market_service: MarketQueryService | None = None,
    account_service: AccountQueryService | None = None,
    review_service: ReviewAggregateService | None = None,
    pool_service: PoolLifecycleService | None = None,
    calendar_service: PaperCalendarService | None = None,
    today_runs_service: TodayRunsService | None = None,
) -> FastAPI:
    active_config = config or load_dashboard_config()
    app = create_app(
        active_config,
        service=service,
        decision_service=decision_service,
        research_service=research_service,
        market_service=market_service,
        account_service=account_service,
        review_service=review_service,
        pool_service=pool_service,
        calendar_service=calendar_service,
        today_runs_service=today_runs_service,
    )
    _install_production_ui(app, active_config)
    return app


def _install_production_ui(app: FastAPI, config: DashboardConfig) -> None:
    @app.get("/api", include_in_schema=False)
    @app.get("/api/{api_path:path}", include_in_schema=False)
    def unknown_api_route(request: Request, api_path: str = "") -> JSONResponse:
        return _error_response(
            request, "api_route_not_found", "API route not found", 404
        )

    @app.get("/{frontend_path:path}", include_in_schema=False)
    def production_ui(request: Request, frontend_path: str) -> Response:
        static_root = _trusted_static_root(config)
        if static_root is None:
            return _error_response(
                request, "ui_not_built", "dashboard UI is not built", 503
            )
        if _unsafe_frontend_path(request, frontend_path):
            return _error_response(
                request, "static_path_invalid", "static path is invalid", 404
            )

        requested_file = _confined_file(static_root, frontend_path)
        if requested_file is not None:
            return FileResponse(requested_file)

        path = PurePosixPath(frontend_path)
        if frontend_path.startswith("assets/") or path.suffix:
            return _error_response(
                request, "static_asset_not_found", "static asset not found", 404
            )

        index_file = _confined_file(static_root, "index.html")
        if index_file is None:
            return _error_response(
                request, "ui_not_built", "dashboard UI is not built", 503
            )
        return FileResponse(index_file, media_type="text/html")


def _trusted_static_root(config: DashboardConfig) -> Path | None:
    try:
        project_root = config.project_root.resolve(strict=True)
        static_root = config.static_root.resolve(strict=True)
    except OSError:
        return None
    if not static_root.is_dir() or not static_root.is_relative_to(project_root):
        return None
    return static_root


def _unsafe_frontend_path(request: Request, frontend_path: str) -> bool:
    raw_path = request.scope.get("raw_path", b"")
    if isinstance(raw_path, bytes):
        raw = raw_path.decode("ascii", errors="replace")
    else:
        raw = str(raw_path)
    candidates = (frontend_path, raw)
    for candidate in candidates:
        decoded = candidate
        for _ in range(3):
            decoded = unquote(decoded)
        if "\\" in decoded or "\x00" in decoded:
            return True
        segments = decoded.split("?", 1)[0].lstrip("/").split("/")
        if any(segment in {".", ".."} for segment in segments):
            return True
    return False


def _confined_file(static_root: Path, frontend_path: str) -> Path | None:
    if not frontend_path:
        return None
    relative_path = PurePosixPath(frontend_path)
    if relative_path.is_absolute() or any(
        part in {"", ".", ".."} for part in relative_path.parts
    ):
        return None
    try:
        candidate = static_root.joinpath(*relative_path.parts).resolve(strict=True)
    except OSError:
        return None
    if not candidate.is_relative_to(static_root) or not candidate.is_file():
        return None
    return candidate
