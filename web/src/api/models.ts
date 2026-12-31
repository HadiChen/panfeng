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
export type DecisionMarketContextResponse =
  components["schemas"]["DecisionMarketContextResponse"];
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
// 批次 58/59：研究族与复盘端点类型（openapi 生成）。
export type FactorRankingResponse =
  components["schemas"]["FactorRankingResponse"];
export type RotationRankingResponse =
  components["schemas"]["RotationRankingResponse"];
export type StopBaselineReplayResponse =
  components["schemas"]["StopBaselineReplayResponse"];
export type WalkForwardResponse = components["schemas"]["WalkForwardResponse"];
export type MlReadinessResponse = components["schemas"]["MlReadinessResponse"];
export type MlObservationResponse =
  components["schemas"]["MlObservationResponse"];
export type EventGatesResponse = components["schemas"]["EventGatesResponse"];
export type AnomaliesResponse = components["schemas"]["AnomaliesResponse"];
export type MfeMaeResponse = components["schemas"]["MfeMaeResponse"];
export type SymbolDirectoryResponse =
  components["schemas"]["SymbolDirectoryResponse"];
export type AccountSummaryResponse =
  components["schemas"]["AccountSummaryResponse"];
export type AccountSummaryRow = components["schemas"]["AccountSummaryRow"];
export type LotRow = components["schemas"]["LotRow"];
export type LotsResponse = components["schemas"]["LotsResponse"];
export type TransactionRow = components["schemas"]["TransactionRow"];
export type TransactionsResponse =
  components["schemas"]["TransactionsResponse"];
export type PaperRoundResponse = components["schemas"]["PaperRoundResponse"];
export type StopAdjustmentRow = components["schemas"]["StopAdjustmentRow"];
export type StopAdjustmentsResponse =
  components["schemas"]["StopAdjustmentsResponse"];
export type BarsResponse = components["schemas"]["BarsResponse"];
export type SourceStatusResponse =
  components["schemas"]["SourceStatusResponse"];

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

// 批次 62.1 / 63.1 / 64.2：只读池生命周期、盈亏日历与今日运行。
export type PoolEntry = components["schemas"]["PoolEntry"];
export type PoolVersion = components["schemas"]["PoolVersion"];
export type PoolCurrentResponse = components["schemas"]["PoolCurrentResponse"];
export type PoolDiffResponse = components["schemas"]["PoolDiffResponse"];
export type PoolVersionsResponse =
  components["schemas"]["PoolVersionsResponse"];
export type PnlCalendarFill = components["schemas"]["PnlCalendarFill"];
export type PnlCalendarDay = components["schemas"]["PnlCalendarDay"];
export type PnlCalendarResponse = components["schemas"]["PnlCalendarResponse"];
export type TodayRun = components["schemas"]["TodayRun"];
export type TodayRunsResponse = components["schemas"]["TodayRunsResponse"];

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function hasArrayField(value: unknown, field: string): boolean {
  return isRecord(value) && Array.isArray(value[field]);
}
