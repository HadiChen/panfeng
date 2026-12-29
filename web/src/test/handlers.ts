import { HttpResponse, http } from "msw";
import {
  blockedReport,
  dataQualityResponse,
  decisionAccount,
  decisionCandidate,
  decisionDataQuality,
  decisionDetail,
  decisionEvidence,
  decisionListResponse,
  decisionReview,
  decisionTimeseries,
  healthResponse,
  metaResponse,
  missingReportError,
  readyReport,
  reportListResponse,
  reviewDetail,
  reviewListResponse,
  sanitizedServerError,
  symbolDirectoryResponse,
  unsupportedArtifactError,
} from "./fixtures";

export const handlers = [
  http.get("*/api/v1/decisions", () => HttpResponse.json(decisionListResponse)),
  http.get("*/api/v1/decisions/latest", () =>
    HttpResponse.json(decisionDetail),
  ),
  http.get("*/api/v2/decisions/:reportId/market-context", () =>
    HttpResponse.json({
      report_id: "2026-11-13-close-20261113T093134000000Z",
      trade_date: "2026-11-13",
      benchmarks: [
        {
          thscode: "000001.SH",
          trade_date: "2026-11-13",
          close: 3300.11,
          ma20: 3310.22,
          ma60: 3320.33,
          status: "weak",
          bar_count: 60,
        },
      ],
    }),
  ),
  http.get("*/api/v1/decisions/:reportId/candidates/:candidateId", () =>
    HttpResponse.json(decisionCandidate),
  ),
  http.get("*/api/v1/decisions/:reportId/evidence", () =>
    HttpResponse.json(decisionEvidence),
  ),
  http.get("*/api/v1/decisions/:reportId/account", () =>
    HttpResponse.json(decisionAccount),
  ),
  http.get("*/api/v1/decisions/:reportId/review", () =>
    HttpResponse.json(decisionReview),
  ),
  http.get("*/api/v1/decisions/:reportId/data-quality", () =>
    HttpResponse.json(decisionDataQuality),
  ),
  http.get("*/api/v1/decisions/:reportId/timeseries/:thscode", ({ params }) => {
    if (params.thscode !== decisionTimeseries.thscode) {
      return HttpResponse.json(
        {
          error: {
            code: "decision_artifact_missing",
            message: "no time-series for symbol",
            request_id: "request-timeseries-missing",
          },
        },
        { status: 404 },
      );
    }
    return HttpResponse.json(decisionTimeseries);
  }),
  http.get("*/api/v1/decisions/:reportId", () =>
    HttpResponse.json(decisionDetail),
  ),
  http.get("*/api/v1/health", () => HttpResponse.json(healthResponse)),
  http.get("*/api/v1/meta", () => HttpResponse.json(metaResponse)),
  http.get("*/api/v1/reports", () => HttpResponse.json(reportListResponse)),
  http.get("*/api/v1/reports/latest", () => HttpResponse.json(readyReport)),
  http.get("*/api/v1/reports/:reportId/reviews", ({ params }) => {
    if (params.reportId === "missing-report")
      return HttpResponse.json(missingReportError, { status: 404 });
    return HttpResponse.json(reviewListResponse);
  }),
  http.get("*/api/v1/reports/:reportId/data-quality", ({ params }) => {
    if (params.reportId === "missing-report")
      return HttpResponse.json(missingReportError, { status: 404 });
    return HttpResponse.json(dataQualityResponse);
  }),
  http.get("*/api/v1/reports/:reportId", ({ params }) => {
    switch (params.reportId) {
      case readyReport.report_id:
        return HttpResponse.json(readyReport);
      case blockedReport.report_id:
        return HttpResponse.json(blockedReport);
      case "unsupported-report":
        return HttpResponse.json(unsupportedArtifactError, { status: 422 });
      case "server-error-report":
        return HttpResponse.json(sanitizedServerError, { status: 500 });
      case "malformed-report":
        return HttpResponse.json({ report_id: "malformed-report" });
      default:
        return HttpResponse.json(missingReportError, { status: 404 });
    }
  }),
  http.get("*/api/v1/reviews/:reviewId", ({ params }) => {
    if (params.reviewId === reviewDetail.review_id)
      return HttpResponse.json(reviewDetail);
    return HttpResponse.json(
      {
        error: {
          code: "review_not_found",
          message: "review not found",
          request_id: "request-review-missing",
        },
      },
      { status: 404 },
    );
  }),
  // 批次 D：Overview 研究族 KPI 默认 handler（fail-closed 空态形状）。
  http.get("*/api/v2/account/summary", () =>
    HttpResponse.json({ row_count: 0, accounts: [] }),
  ),
  http.get("*/api/v2/ops/source-status", () =>
    HttpResponse.json({
      window_days: 7,
      current_row_count: 0,
      current: [],
      history_daily: [],
    }),
  ),
  http.get("*/api/v2/account/paper-round", () =>
    HttpResponse.json(
      {
        error: {
          code: "artifact_missing",
          message: "paper round artifact not found",
          request_id: "request-paper-missing",
        },
      },
      { status: 404 },
    ),
  ),
  http.get("*/api/v2/account/lots", () =>
    HttpResponse.json({ row_count: 0, truncated: false, lots: [] }),
  ),
  http.get("*/api/v2/account/transactions", () =>
    HttpResponse.json({ row_count: 0, truncated: false, transactions: [] }),
  ),
  http.get("*/api/v2/account/stop-adjustments", () =>
    HttpResponse.json({ row_count: 0, truncated: false, adjustments: [] }),
  ),
  http.get("*/api/v2/market/daily-bars/*", () =>
    HttpResponse.json({
      thscode: "",
      table: "daily_bars",
      row_count: 0,
      truncated: false,
      bars: [],
    }),
  ),
  http.get("*/api/v2/reviews/mfe-mae", () =>
    HttpResponse.json({
      window: { from: null, to: null },
      artifact_count: 0,
      signal_count: 0,
      skipped_counts: { missing_baseline: 0, missing_window_bars: 0 },
      review_result_dist: {},
      groups: [],
    }),
  ),
  http.get("*/api/v2/market/symbols", () =>
    HttpResponse.json(symbolDirectoryResponse),
  ),
];
