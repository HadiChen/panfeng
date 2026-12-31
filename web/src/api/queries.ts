import { queryOptions } from "@tanstack/react-query";
import { dashboardApi } from "./client";
import type { DecisionFilters, ReportFilters } from "./models";

const manualRefreshOptions = {
  refetchInterval: false as const,
  refetchOnWindowFocus: false,
};

export const dashboardQueries = {
  latest: () =>
    queryOptions({
      queryKey: ["dashboard", "reports", "latest"],
      queryFn: ({ signal }) => dashboardApi.latestReport(signal),
      ...manualRefreshOptions,
    }),
  reports: (filters: ReportFilters) =>
    queryOptions({
      queryKey: ["dashboard", "reports", filters],
      queryFn: ({ signal }) => dashboardApi.reports(filters, signal),
      ...manualRefreshOptions,
    }),
  report: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "report", reportId],
      queryFn: ({ signal }) => dashboardApi.report(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  reviews: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "report-reviews", reportId],
      queryFn: ({ signal }) => dashboardApi.reportReviews(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  review: (reviewId: string) =>
    queryOptions({
      queryKey: ["dashboard", "review", reviewId],
      queryFn: ({ signal }) => dashboardApi.review(reviewId, signal),
      enabled: Boolean(reviewId),
      ...manualRefreshOptions,
    }),
  dataQuality: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "data-quality", reportId],
      queryFn: ({ signal }) => dashboardApi.dataQuality(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisions: (filters: DecisionFilters = {}) =>
    queryOptions({
      queryKey: ["dashboard", "decisions", filters],
      queryFn: ({ signal }) => dashboardApi.decisions(filters, signal),
      ...manualRefreshOptions,
    }),
  latestDecision: () =>
    queryOptions({
      queryKey: ["dashboard", "decisions", "latest"],
      queryFn: ({ signal }) => dashboardApi.latestDecision(signal),
      ...manualRefreshOptions,
    }),
  decision: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision", reportId],
      queryFn: ({ signal }) => dashboardApi.decision(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisionMarketContext: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-market-context", reportId],
      queryFn: ({ signal }) =>
        dashboardApi.decisionMarketContext(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisionCandidate: (reportId: string, candidateId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-candidate", reportId, candidateId],
      queryFn: ({ signal }) =>
        dashboardApi.decisionCandidate(reportId, candidateId, signal),
      enabled: Boolean(reportId && candidateId),
      ...manualRefreshOptions,
    }),
  decisionEvidence: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-evidence", reportId],
      queryFn: ({ signal }) => dashboardApi.decisionEvidence(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisionAccount: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-account", reportId],
      queryFn: ({ signal }) => dashboardApi.decisionAccount(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisionReview: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-review", reportId],
      queryFn: ({ signal }) => dashboardApi.decisionReview(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisionDataQuality: (reportId: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-data-quality", reportId],
      queryFn: ({ signal }) =>
        dashboardApi.decisionDataQuality(reportId, signal),
      enabled: Boolean(reportId),
      ...manualRefreshOptions,
    }),
  decisionTimeseries: (reportId: string, thscode: string) =>
    queryOptions({
      queryKey: ["dashboard", "decision-timeseries", reportId, thscode],
      queryFn: ({ signal }) =>
        dashboardApi.decisionTimeseries(reportId, thscode, signal),
      enabled: Boolean(reportId && thscode),
      ...manualRefreshOptions,
    }),
  // 批次 59：策略族研究端点（只读，无自动刷新）。
  researchFactorRanking: (params: { top?: number; sort?: string } = {}) =>
    queryOptions({
      queryKey: ["dashboard", "research-factor-ranking", params],
      queryFn: ({ signal }) => dashboardApi.factorRanking(params, signal),
      ...manualRefreshOptions,
    }),
  researchRotationRanking: (params: { top?: number; tier?: string } = {}) =>
    queryOptions({
      queryKey: ["dashboard", "research-rotation-ranking", params],
      queryFn: ({ signal }) => dashboardApi.rotationRanking(params, signal),
      ...manualRefreshOptions,
    }),
  researchStopBaselineReplay: () =>
    queryOptions({
      queryKey: ["dashboard", "research-stop-baseline-replay"],
      queryFn: ({ signal }) => dashboardApi.stopBaselineReplay(signal),
      ...manualRefreshOptions,
    }),
  researchWalkForward: () =>
    queryOptions({
      queryKey: ["dashboard", "research-walk-forward"],
      queryFn: ({ signal }) => dashboardApi.walkForward(signal),
      ...manualRefreshOptions,
    }),
  researchMlReadiness: () =>
    queryOptions({
      queryKey: ["dashboard", "research-ml-readiness"],
      queryFn: ({ signal }) => dashboardApi.mlReadiness(signal),
      ...manualRefreshOptions,
    }),
  researchMlObservation: () =>
    queryOptions({
      queryKey: ["dashboard", "research-ml-observation"],
      queryFn: ({ signal }) => dashboardApi.mlObservation(signal),
      ...manualRefreshOptions,
    }),
  researchEventGates: () =>
    queryOptions({
      queryKey: ["dashboard", "research-event-gates"],
      queryFn: ({ signal }) => dashboardApi.eventGates(signal),
      ...manualRefreshOptions,
    }),
  reviewAnomalies: () =>
    queryOptions({
      queryKey: ["dashboard", "review-anomalies"],
      queryFn: ({ signal }) => dashboardApi.reviewAnomalies(signal),
      ...manualRefreshOptions,
    }),
  reviewMfeMae: () =>
    queryOptions({
      queryKey: ["dashboard", "review-mfe-mae"],
      queryFn: ({ signal }) => dashboardApi.mfeMae(signal),
      ...manualRefreshOptions,
    }),
  // 批次 D：Overview 研究族 KPI。
  accountSummary: () =>
    queryOptions({
      queryKey: ["dashboard", "account-summary"],
      queryFn: ({ signal }) => dashboardApi.accountSummary(signal),
      ...manualRefreshOptions,
    }),
  opsSourceStatus: () =>
    queryOptions({
      queryKey: ["dashboard", "ops-source-status"],
      queryFn: ({ signal }) => dashboardApi.opsSourceStatus(signal),
      ...manualRefreshOptions,
    }),
  accountPaperRound: () =>
    queryOptions({
      queryKey: ["dashboard", "account-paper-round"],
      queryFn: ({ signal }) => dashboardApi.accountPaperRound(signal),
      ...manualRefreshOptions,
    }),
  accountLots: () =>
    queryOptions({
      queryKey: ["dashboard", "account-lots"],
      queryFn: ({ signal }) => dashboardApi.accountLots(signal),
      ...manualRefreshOptions,
    }),
  accountTransactions: () =>
    queryOptions({
      queryKey: ["dashboard", "account-transactions"],
      queryFn: ({ signal }) => dashboardApi.accountTransactions(signal),
      ...manualRefreshOptions,
    }),
  accountStopAdjustments: (
    params: { account_id?: string; symbol?: string; limit?: number } = {},
  ) =>
    queryOptions({
      queryKey: ["dashboard", "account-stop-adjustments", params],
      queryFn: ({ signal }) =>
        dashboardApi.accountStopAdjustments(params, signal),
      ...manualRefreshOptions,
    }),
  dailyBars: (thscode: string) =>
    queryOptions({
      queryKey: ["dashboard", "daily-bars", thscode],
      queryFn: ({ signal }) => dashboardApi.dailyBars(thscode, signal),
      enabled: Boolean(thscode),
      ...manualRefreshOptions,
    }),
  // 代码 → 名称目录：一次取回、页面内复用。名称来自库里的静态快照，
  // 不是行情，5 分钟内不重复拉取即可。
  symbolDirectory: () =>
    queryOptions({
      queryKey: ["dashboard", "symbol-directory"],
      queryFn: ({ signal }) => dashboardApi.symbolDirectory(signal),
      staleTime: 5 * 60 * 1000,
      ...manualRefreshOptions,
    }),
  poolCurrent: () =>
    queryOptions({
      queryKey: ["dashboard", "pool-current"],
      queryFn: ({ signal }) => dashboardApi.poolCurrent(signal),
      ...manualRefreshOptions,
    }),
  poolDiff: () =>
    queryOptions({
      queryKey: ["dashboard", "pool-diff"],
      queryFn: ({ signal }) => dashboardApi.poolDiff(signal),
      ...manualRefreshOptions,
    }),
  poolVersions: () =>
    queryOptions({
      queryKey: ["dashboard", "pool-versions"],
      queryFn: ({ signal }) => dashboardApi.poolVersions(signal),
      ...manualRefreshOptions,
    }),
  pnlCalendar: (month: string) =>
    queryOptions({
      queryKey: ["dashboard", "pnl-calendar", month],
      queryFn: ({ signal }) => dashboardApi.pnlCalendar(month, signal),
      enabled: /^\d{4}-\d{2}$/.test(month),
      ...manualRefreshOptions,
    }),
  todayRuns: (date: string) =>
    queryOptions({
      queryKey: ["dashboard", "today-runs", date],
      queryFn: ({ signal }) => dashboardApi.todayRuns(date, signal),
      enabled: /^\d{4}-\d{2}-\d{2}$/.test(date),
      ...manualRefreshOptions,
    }),
};
