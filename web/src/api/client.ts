import type {
  DataQualityResponse,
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
};
