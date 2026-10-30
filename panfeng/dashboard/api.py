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

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import ValidationError

from panfeng.dashboard.config import DashboardConfig, load_dashboard_config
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
    DecisionNotFoundError,
    DecisionProjectionService,
    DecisionReviewHooks,
    DecisionTimeSeriesResponse,
)
from panfeng.dashboard.repository import ReadOnlyReportRepository, ReportFilters
from panfeng.dashboard.research_api import (
    DEFAULT_FACTOR_TOP,
    DEFAULT_ROTATION_TOP,
    AttributionResponse,
    EventGatesResponse,
    FactorRankingResponse,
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
        evidence_root = active_config.evidence_root
        if factor_root is None or rotation_root is None or evidence_root is None:
            raise RuntimeError("research artifact roots are not configured")
        yield ResearchProjectionService(
            ResearchArtifactStore(
                factor_root=factor_root,
                rotation_root=rotation_root,
                evidence_root=evidence_root,
            )
        )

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
    # v2 路由与 v1 共享同一 fail-closed 投影服务与强类型响应模型（模型本身就是
    # v2 契约，v1 不得用自有字段覆盖）；命名空间独立，写方法显式拒绝。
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
) -> FastAPI:
    active_config = config or load_dashboard_config()
    app = create_app(
        active_config,
        service=service,
        decision_service=decision_service,
        research_service=research_service,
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
