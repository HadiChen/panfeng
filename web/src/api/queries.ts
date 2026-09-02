import { queryOptions } from "@tanstack/react-query";
import { dashboardApi } from "./client";
import type { ReportFilters } from "./models";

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
};
