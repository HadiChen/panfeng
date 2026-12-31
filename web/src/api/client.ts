import type {
  AccountSummaryResponse,
  AnomaliesResponse,
  BarsResponse,
  CandidateDetail,
  DataQualityResponse,
  DecisionAccountSnapshot,
  DecisionDataQualityResponse,
  DecisionDetail,
  DecisionEvidence,
  DecisionFilters,
  DecisionListResponse,
  DecisionMarketContextResponse,
  DecisionReviewHooks,
  DecisionTimeSeriesResponse,
  EventGatesResponse,
  FactorRankingResponse,
  HealthResponse,
  LotsResponse,
  MetaResponse,
  MfeMaeResponse,
  MlObservationResponse,
  MlReadinessResponse,
  PaperRoundResponse,
  PnlCalendarResponse,
  PoolCurrentResponse,
  PoolDiffResponse,
  PoolVersionsResponse,
  ReportDetail,
  ReportFilters,
  ReportListResponse,
  ReviewDetail,
  ReviewListResponse,
  RotationRankingResponse,
  SourceStatusResponse,
  StopAdjustmentsResponse,
  StopBaselineReplayResponse,
  SymbolDirectoryResponse,
  TodayRunsResponse,
  TransactionsResponse,
  WalkForwardResponse,
} from "./models";
import { hasArrayField, isRecord } from "./models";

export type ApiErrorBody = {
  code: string;
  message: string;
  request_id: string;
};

export class DashboardApiError extends Error {
  readonly status: number;
  readonly body?: ApiErrorBody;

  constructor(status: number, message: string, body?: ApiErrorBody) {
    super(message);
    this.name = "DashboardApiError";
    this.status = status;
    this.body = body;
  }
}

const jsonHeaders = { Accept: "application/json" };

function isString(value: unknown): value is string {
  return typeof value === "string";
}

function isNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

function isBoolean(value: unknown): value is boolean {
  return typeof value === "boolean";
}

function isReportSummary(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.report_id) &&
    isString(value.trade_date) &&
    isString(value.session) &&
    isString(value.generated_at) &&
    isString(value.decision_status) &&
    isNumber(value.schema_version) &&
    isString(value.input_digest)
  );
}

function isReportDetail(value: unknown): boolean {
  return (
    isReportSummary(value) &&
    isRecord(value) &&
    isString(value.report_type) &&
    isBoolean(value.research_only) &&
    isBoolean(value.offline) &&
    isRecord(value.data_integrity) &&
    isRecord(value.opportunity_pool)
  );
}

function isReviewSummary(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.review_id) &&
    isString(value.report_id) &&
    isString(value.review_date) &&
    isNumber(value.evaluation_horizon_trading_days) &&
    isNumber(value.confirmed_count) &&
    isNumber(value.missed_count) &&
    isNumber(value.false_positive_count) &&
    isNumber(value.pending_count) &&
    isNumber(value.ambiguous_count) &&
    isNumber(value.blocked_count)
  );
}

function isReviewDetail(value: unknown): boolean {
  return (
    isReviewSummary(value) &&
    isRecord(value) &&
    isString(value.report_type) &&
    isString(value.signal_trade_date) &&
    isString(value.generated_at) &&
    isString(value.window_start) &&
    isString(value.window_end) &&
    isRecord(value.summary)
  );
}

function isDecisionSummary(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.report_id) &&
    isNumber(value.schema_version) &&
    isString(value.input_manifest_hash) &&
    isString(value.status) &&
    isBoolean(value.research_only) &&
    isBoolean(value.offline)
  );
}

function isDecisionDetail(value: unknown): boolean {
  return (
    isDecisionSummary(value) &&
    isRecord(value) &&
    isRecord(value.data_integrity) &&
    isRecord(value.market_state) &&
    isRecord(value.sector_state) &&
    Array.isArray(value.strategy_candidates) &&
    Array.isArray(value.position_actions) &&
    isRecord(value.execution_plan) &&
    isRecord(value.t1_plan) &&
    (isRecord(value.review_hooks) || Array.isArray(value.review_hooks)) &&
    Array.isArray(value.canonical_objects) &&
    isRecord(value.source_dates) &&
    isArrayOf(value.evidence_refs, isString) &&
    Array.isArray(value.transition_history) &&
    isRecord(value.account_constraints)
  );
}

function isDecisionDataQuality(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.report_id) &&
    isString(value.status) &&
    isArrayOf(
      value.rows ?? [],
      (row) =>
        isRecord(row) &&
        isString(row.gate_key) &&
        isString(row.status) &&
        isBoolean(row.allowed),
    )
  );
}

function isDecisionTimeSeries(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.report_id) &&
    isString(value.thscode) &&
    isString(value.source_status) &&
    isArrayOf(
      value.points,
      (point) => isRecord(point) && isString(point.time),
    ) &&
    isArrayOf(value.gaps, (gap) => isRecord(gap) && isString(gap.time)) &&
    isArrayOf(
      value.actions,
      (action) => isRecord(action) && isString(action.label),
    )
  );
}

function isArrayOf(
  value: unknown,
  validator: (item: unknown) => boolean,
): boolean {
  return Array.isArray(value) && value.every(validator);
}

// --------------------------------------------------------------------------- //
// 批次 59：研究族端点校验器（fail-closed：形状不符即 malformed）
// --------------------------------------------------------------------------- //

// 后端 as_of_date 是 str | None：存在且非 null 时才要求 string，
// 缺日期属合法降级（页面显示 —），不判 malformed。
function isOptionalString(value: unknown): boolean {
  return value === undefined || value === null || isString(value);
}

function isFactorRanking(value: unknown): boolean {
  return (
    isRecord(value) &&
    isOptionalString(value.as_of_date) &&
    isArrayOf(value.rows ?? [], (row) => isRecord(row) && isString(row.thscode))
  );
}

function isRotationRanking(value: unknown): boolean {
  return (
    isRecord(value) &&
    isOptionalString(value.as_of_date) &&
    // tier 后端可空（str | None），只有 thscode 是行身份键。
    isArrayOf(value.rows ?? [], (row) => isRecord(row) && isString(row.thscode))
  );
}

function isStopBaselineReplay(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.experiment_id) &&
    isArrayOf(
      value.baselines ?? [],
      (row) => isRecord(row) && isString(row.key),
    )
  );
}

function isWalkForward(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.strategy) &&
    isArrayOf(
      value.segments ?? [],
      (row) => isRecord(row) && isString(row.label),
    )
  );
}

function isMlReadiness(value: unknown): boolean {
  return (
    isRecord(value) &&
    isOptionalString(value.as_of_date) &&
    isString(value.model_status)
  );
}

function isMlObservation(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.mode) &&
    isBoolean(value.participates_in_decisions) &&
    isBoolean(value.available) &&
    typeof value.candidate_rows === "number" &&
    typeof value.trade_days === "number" &&
    isRecord(value.thresholds) &&
    typeof value.thresholds.candidate_rows === "number" &&
    typeof value.thresholds.trade_days === "number" &&
    typeof value.thresholds.regimes === "number"
  );
}

function isEventGates(value: unknown): boolean {
  return (
    isRecord(value) &&
    isString(value.source) &&
    isArrayOf(
      value.capabilities ?? [],
      (row) => isRecord(row) && isString(row.id),
    )
  );
}

function isAnomalies(value: unknown): boolean {
  return isRecord(value) && isString(value.date) && isRecord(value.artifact);
}

function isMfeMae(value: unknown): boolean {
  return (
    isRecord(value) &&
    isNumber(value.signal_count) &&
    isArrayOf(
      value.groups ?? [],
      (row) => isRecord(row) && isString(row.classification),
    )
  );
}

async function getJson<T>(
  url: string,
  signal?: AbortSignal,
  validate?: (value: unknown) => boolean,
): Promise<T> {
  const response = await fetch(url, {
    method: "GET",
    headers: jsonHeaders,
    signal,
  });
  const body: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const error =
      isRecord(body) && isRecord(body.error) ? body.error : undefined;
    const errorBody =
      error &&
      typeof error.code === "string" &&
      typeof error.message === "string" &&
      typeof error.request_id === "string"
        ? (error as unknown as ApiErrorBody)
        : undefined;
    throw new DashboardApiError(
      response.status,
      errorBody?.message ?? "dashboard request failed",
      errorBody,
    );
  }
  if (validate && !validate(body))
    throw new DashboardApiError(
      response.status,
      "malformed dashboard response",
    );
  return body as T;
}

export const dashboardApi = {
  health: (signal?: AbortSignal) =>
    getJson<HealthResponse>("/api/v1/health", signal, (body) =>
      Boolean(
        isRecord(body) &&
          isString(body.status) &&
          isBoolean(body.database_readable) &&
          isBoolean(body.reports_readable),
      ),
    ),
  meta: (signal?: AbortSignal) =>
    getJson<MetaResponse>("/api/v1/meta", signal, (body) =>
      Boolean(
        isRecord(body) &&
          isString(body.api_version) &&
          isArrayOf(body.supported_report_schemas, isNumber) &&
          isArrayOf(body.supported_review_schemas, isNumber),
      ),
    ),
  reports: (filters: ReportFilters = {}, signal?: AbortSignal) => {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters))
      if (value !== undefined && value !== "") params.set(key, String(value));
    const query = params.toString();
    return getJson<ReportListResponse>(
      `/api/v1/reports${query ? `?${query}` : ""}`,
      signal,
      (body) =>
        hasArrayField(body, "items") &&
        isRecord(body) &&
        isArrayOf(body.items, isReportSummary),
    );
  },
  latestReport: (signal?: AbortSignal) =>
    getJson<ReportDetail>("/api/v1/reports/latest", signal, isReportDetail),
  report: (reportId: string, signal?: AbortSignal) =>
    getJson<ReportDetail>(
      `/api/v1/reports/${encodeURIComponent(reportId)}`,
      signal,
      isReportDetail,
    ),
  reportReviews: (reportId: string, signal?: AbortSignal) =>
    getJson<ReviewListResponse>(
      `/api/v1/reports/${encodeURIComponent(reportId)}/reviews`,
      signal,
      (body) =>
        hasArrayField(body, "items") &&
        isRecord(body) &&
        isArrayOf(body.items, isReviewSummary),
    ),
  dataQuality: (reportId: string, signal?: AbortSignal) =>
    getJson<DataQualityResponse>(
      `/api/v1/reports/${encodeURIComponent(reportId)}/data-quality`,
      signal,
      (body) =>
        hasArrayField(body, "rows") &&
        isRecord(body) &&
        isString(body.report_id) &&
        isArrayOf(
          body.rows,
          (row) =>
            isRecord(row) &&
            isString(row.gate_key) &&
            isString(row.status) &&
            isBoolean(row.allowed),
        ),
    ),
  review: (reviewId: string, signal?: AbortSignal) =>
    getJson<ReviewDetail>(
      `/api/v1/reviews/${encodeURIComponent(reviewId)}`,
      signal,
      isReviewDetail,
    ),
  decisions: (filters: DecisionFilters = {}, signal?: AbortSignal) => {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(filters))
      if (value !== undefined && value !== "") params.set(key, String(value));
    const query = params.toString();
    return getJson<DecisionListResponse>(
      `/api/v1/decisions${query ? `?${query}` : ""}`,
      signal,
      (body) =>
        isRecord(body) &&
        hasArrayField(body, "items") &&
        isArrayOf(body.items, isDecisionSummary),
    );
  },
  latestDecision: (signal?: AbortSignal) =>
    getJson<DecisionDetail>(
      "/api/v1/decisions/latest",
      signal,
      isDecisionDetail,
    ),
  decision: (reportId: string, signal?: AbortSignal) =>
    getJson<DecisionDetail>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}`,
      signal,
      isDecisionDetail,
    ),
  decisionMarketContext: (reportId: string, signal?: AbortSignal) =>
    getJson<DecisionMarketContextResponse>(
      `/api/v2/decisions/${encodeURIComponent(reportId)}/market-context`,
      signal,
      (body) =>
        isRecord(body) &&
        isString(body.report_id) &&
        Array.isArray(body.benchmarks) &&
        body.benchmarks.every(
          (row) =>
            isRecord(row) && isString(row.thscode) && isString(row.status),
        ),
    ),
  decisionCandidate: (
    reportId: string,
    candidateId: string,
    signal?: AbortSignal,
  ) =>
    getJson<CandidateDetail>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}/candidates/${encodeURIComponent(candidateId)}`,
      signal,
      (body) =>
        isRecord(body) &&
        isString(body.report_id) &&
        isString(body.candidate_id) &&
        isNumber(body.index) &&
        isRecord(body.candidate),
    ),
  decisionEvidence: (reportId: string, signal?: AbortSignal) =>
    getJson<DecisionEvidence>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}/evidence`,
      signal,
      (body) =>
        isRecord(body) &&
        isString(body.report_id) &&
        isRecord(body.data_integrity) &&
        isRecord(body.source_dates) &&
        isArrayOf(body.evidence_refs, isString),
    ),
  decisionAccount: (reportId: string, signal?: AbortSignal) =>
    getJson<DecisionAccountSnapshot>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}/account`,
      signal,
      (body) =>
        isRecord(body) &&
        isString(body.report_id) &&
        isRecord(body.account_constraints) &&
        Array.isArray(body.position_actions) &&
        isRecord(body.t1_plan),
    ),
  decisionDataQuality: (reportId: string, signal?: AbortSignal) =>
    getJson<DecisionDataQualityResponse>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}/data-quality`,
      signal,
      isDecisionDataQuality,
    ),
  decisionReview: (reportId: string, signal?: AbortSignal) =>
    getJson<DecisionReviewHooks>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}/review`,
      signal,
      (body) =>
        isRecord(body) &&
        isString(body.report_id) &&
        (isRecord(body.review_hooks) || Array.isArray(body.review_hooks)) &&
        Array.isArray(body.transition_history),
    ),
  decisionTimeseries: (
    reportId: string,
    thscode: string,
    signal?: AbortSignal,
  ) =>
    getJson<DecisionTimeSeriesResponse>(
      `/api/v1/decisions/${encodeURIComponent(reportId)}/timeseries/${encodeURIComponent(thscode)}`,
      signal,
      isDecisionTimeSeries,
    ),
  // --------------------------------------------------------------------- //
  // 批次 57/58：研究族 + 复盘只读端点（全部 GET）
  // --------------------------------------------------------------------- //
  factorRanking: (
    params: { top?: number; sort?: string } = {},
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params.top !== undefined) search.set("top", String(params.top));
    if (params.sort) search.set("sort", params.sort);
    const query = search.toString();
    return getJson<FactorRankingResponse>(
      `/api/v2/research/factor-ranking${query ? `?${query}` : ""}`,
      signal,
      isFactorRanking,
    );
  },
  rotationRanking: (
    params: { top?: number; tier?: string } = {},
    signal?: AbortSignal,
  ) => {
    const search = new URLSearchParams();
    if (params.top !== undefined) search.set("top", String(params.top));
    if (params.tier) search.set("tier", params.tier);
    const query = search.toString();
    return getJson<RotationRankingResponse>(
      `/api/v2/research/rotation-ranking${query ? `?${query}` : ""}`,
      signal,
      isRotationRanking,
    );
  },
  stopBaselineReplay: (signal?: AbortSignal) =>
    getJson<StopBaselineReplayResponse>(
      "/api/v2/research/stop-baseline-replay",
      signal,
      isStopBaselineReplay,
    ),
  walkForward: (signal?: AbortSignal) =>
    getJson<WalkForwardResponse>(
      "/api/v2/research/walk-forward",
      signal,
      isWalkForward,
    ),
  mlReadiness: (signal?: AbortSignal) =>
    getJson<MlReadinessResponse>(
      "/api/v2/research/ml-readiness",
      signal,
      isMlReadiness,
    ),
  mlObservation: (signal?: AbortSignal) =>
    getJson<MlObservationResponse>(
      "/api/v2/research/ml-observation",
      signal,
      isMlObservation,
    ),
  eventGates: (signal?: AbortSignal) =>
    getJson<EventGatesResponse>(
      "/api/v2/research/event-gates",
      signal,
      isEventGates,
    ),
  reviewAnomalies: (signal?: AbortSignal) =>
    getJson<AnomaliesResponse>(
      "/api/v2/reviews/anomalies",
      signal,
      isAnomalies,
    ),
  mfeMae: (signal?: AbortSignal) =>
    getJson<MfeMaeResponse>("/api/v2/reviews/mfe-mae", signal, isMfeMae),
  symbolDirectory: (signal?: AbortSignal) =>
    getJson<SymbolDirectoryResponse>(
      "/api/v2/market/symbols",
      signal,
      (body) =>
        hasArrayField(body, "items") &&
        isRecord(body) &&
        isArrayOf(
          body.items,
          (row) => isRecord(row) && isString(row.thscode) && isString(row.name),
        ),
    ),
  // 批次 D：Overview 研究族 KPI 消费的三个端点。
  accountSummary: (signal?: AbortSignal) =>
    getJson<AccountSummaryResponse>(
      "/api/v2/account/summary",
      signal,
      (body) =>
        isRecord(body) &&
        isArrayOf(
          body.accounts ?? [],
          (row) => isRecord(row) && isString(row.account_id),
        ),
    ),
  opsSourceStatus: (signal?: AbortSignal) =>
    getJson<SourceStatusResponse>(
      "/api/v2/ops/source-status?window_days=7",
      signal,
      (body) =>
        isRecord(body) &&
        isNumber(body.current_row_count) &&
        isArrayOf(
          body.current ?? [],
          (row) => isRecord(row) && isString(row.status),
        ),
    ),
  accountPaperRound: (signal?: AbortSignal) =>
    getJson<PaperRoundResponse>(
      "/api/v2/account/paper-round",
      signal,
      (body) =>
        isRecord(body) && isString(body.date) && isRecord(body.artifact),
    ),
  accountLots: (signal?: AbortSignal) =>
    getJson<LotsResponse>("/api/v2/account/lots", signal, (body) =>
      Boolean(
        isRecord(body) &&
          isArrayOf(body.lots, (row) => isRecord(row) && isString(row.symbol)),
      ),
    ),
  accountTransactions: (signal?: AbortSignal) =>
    getJson<TransactionsResponse>(
      "/api/v2/account/transactions",
      signal,
      (body) =>
        Boolean(
          isRecord(body) &&
            isArrayOf(
              body.transactions,
              (row) => isRecord(row) && isString(row.symbol),
            ),
        ),
    ),
  accountStopAdjustments: (
    params: { account_id?: string; symbol?: string; limit?: number } = {},
    signal?: AbortSignal,
  ) => {
    const query = new URLSearchParams();
    if (params.account_id) query.set("account_id", params.account_id);
    if (params.symbol) query.set("symbol", params.symbol);
    if (params.limit !== undefined) query.set("limit", String(params.limit));
    const suffix = query.toString() ? `?${query.toString()}` : "";
    return getJson<StopAdjustmentsResponse>(
      `/api/v2/account/stop-adjustments${suffix}`,
      signal,
      (body) =>
        Boolean(
          isRecord(body) &&
            isNumber(body.row_count) &&
            isBoolean(body.truncated) &&
            isArrayOf(
              body.adjustments,
              (row) =>
                isRecord(row) &&
                isString(row.adjustment_id) &&
                isString(row.symbol) &&
                isString(row.field),
            ),
        ),
    );
  },
  // Paper 持仓的逐标的估值用：只取最近一根已冻结日线（收盘价）。
  dailyBars: (thscode: string, signal?: AbortSignal) =>
    getJson<BarsResponse>(
      `/api/v2/market/daily-bars/${encodeURIComponent(thscode)}?limit=1`,
      signal,
      (body) =>
        isRecord(body) &&
        isString(body.thscode) &&
        isArrayOf(
          body.bars,
          (row) => isRecord(row) && isString(row.trade_date),
        ),
    ),
  poolCurrent: (signal?: AbortSignal) =>
    getJson<PoolCurrentResponse>("/api/v2/pool/current", signal, (body) =>
      Boolean(
        isRecord(body) &&
          isRecord(body.groups) &&
          isArrayOf(
            body.entries,
            (row) =>
              isRecord(row) && isString(row.symbol) && isString(row.group),
          ) &&
          isRecord(body.sector_by_symbol) &&
          isArrayOf(body.unlabelled_symbols, isString),
      ),
    ),
  poolDiff: (signal?: AbortSignal) =>
    getJson<PoolDiffResponse>("/api/v2/pool/diff", signal, (body) =>
      Boolean(
        isRecord(body) &&
          isString(body.status) &&
          isArrayOf(body.entries_in, isRecord) &&
          isArrayOf(body.entries_out, isRecord) &&
          isArrayOf(body.entries_kept, isRecord) &&
          isArrayOf(body.entries_held_locked, isRecord),
      ),
    ),
  poolVersions: (signal?: AbortSignal) =>
    getJson<PoolVersionsResponse>("/api/v2/pool/versions", signal, (body) =>
      Boolean(
        isRecord(body) &&
          isArrayOf(
            body.versions,
            (row) => isRecord(row) && isNumber(row.version),
          ),
      ),
    ),
  pnlCalendar: (month: string, signal?: AbortSignal) =>
    getJson<PnlCalendarResponse>(
      `/api/v2/account/pnl-calendar?month=${encodeURIComponent(month)}`,
      signal,
      (body) =>
        Boolean(
          isRecord(body) &&
            isString(body.month) &&
            isArrayOf(body.days, (row) => isRecord(row) && isString(row.date)),
        ),
    ),
  todayRuns: (date: string, signal?: AbortSignal) =>
    getJson<TodayRunsResponse>(
      `/api/v2/ops/today-runs?date=${encodeURIComponent(date)}`,
      signal,
      (body) =>
        Boolean(
          isRecord(body) &&
            isString(body.date) &&
            isArrayOf(
              body.runs,
              (row) =>
                isRecord(row) &&
                isString(row.run_id) &&
                isString(row.kind) &&
                isString(row.status),
            ),
        ),
    ),
};
