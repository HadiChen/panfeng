import type { components } from "./schema";

export type ReportSummary = components["schemas"]["ReportSummary"];
export type ReportDetail = components["schemas"]["ReportDetail"];
export type ReviewSummary = components["schemas"]["ReviewSummary"];
export type ReviewDetail = components["schemas"]["ReviewDetail"];
export type DataQualityResponse = components["schemas"]["DataQualityResponse"];
export type HealthResponse = components["schemas"]["HealthResponse"];
export type MetaResponse = components["schemas"]["MetaResponse"];
export type ReportListResponse = components["schemas"]["ReportListResponse"];
export type ReviewListResponse = components["schemas"]["ReviewListResponse"];
export type DecisionSummary = components["schemas"]["DecisionSummary"];
export type DecisionDetail = components["schemas"]["DecisionDetail"];
export type DecisionListResponse =
  components["schemas"]["DecisionListResponse"];
export type CandidateDetail = components["schemas"]["CandidateDetail"];
export type DecisionEvidence = components["schemas"]["DecisionEvidence"];
export type DecisionAccountSnapshot =
  components["schemas"]["DecisionAccountSnapshot"];
export type DecisionReviewHooks = components["schemas"]["DecisionReviewHooks"];
export type DecisionDataQualityResponse =
  components["schemas"]["DecisionDataQualityResponse"];
export type DecisionTimeSeriesResponse =
  components["schemas"]["DecisionTimeSeriesResponse"];
export type TimeSeriesPoint = components["schemas"]["TimeSeriesPoint"];
export type TimeSeriesGap = components["schemas"]["TimeSeriesGap"];
export type TimeSeriesAction = components["schemas"]["TimeSeriesAction"];

export type DecisionFilters = {
  trade_date?: string;
  trade_date_from?: string;
  trade_date_to?: string;
  session?: string;
  status?: string;
};

export type ReportFilters = {
  trade_date?: string;
  trade_date_from?: string;
  trade_date_to?: string;
  session?: string;
  decision_status?: string;
  limit?: number;
  cursor?: string;
};

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function hasArrayField(value: unknown, field: string): boolean {
  return isRecord(value) && Array.isArray(value[field]);
}
