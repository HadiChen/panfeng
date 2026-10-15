import type {
  CandidateDetail,
  DataQualityResponse,
  DecisionAccountSnapshot,
  DecisionDataQualityResponse,
  DecisionDetail,
  DecisionEvidence,
  DecisionFilters,
  DecisionListResponse,
  DecisionReviewHooks,
  DecisionTimeSeriesResponse,
  HealthResponse,
  MetaResponse,
  ReportDetail,
  ReportFilters,
  ReportListResponse,
  ReviewDetail,
  ReviewListResponse,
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
};
