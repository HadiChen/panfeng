import {
  afterAll,
  afterEach,
  beforeAll,
  describe,
  expect,
  it,
} from "@rstest/core";
import { delay, HttpResponse, http } from "msw";
import {
  cursorReportListResponse,
  dataQualityResponse,
  decisionDataQuality,
  decisionDetail,
  decisionListResponse,
  healthResponse,
  metaResponse,
  readyReport,
  reportListResponse,
  reviewDetail,
  reviewListResponse,
} from "../test/fixtures";
import { server } from "../test/server";
import { DashboardApiError, dashboardApi } from "./client";
import { dashboardQueries } from "./queries";

beforeAll(() => server.listen({ onUnhandledRequest: "error" }));
afterEach(() => {
  server.resetHandlers();
});
afterAll(() => server.close());

describe("dashboardApi", () => {
  it("decodes each successful DTO without changing the payload", async () => {
    await expect(dashboardApi.health()).resolves.toEqual(healthResponse);
    await expect(dashboardApi.meta()).resolves.toEqual(metaResponse);
    await expect(dashboardApi.reports()).resolves.toEqual(reportListResponse);
    await expect(dashboardApi.latestReport()).resolves.toEqual(readyReport);
    await expect(dashboardApi.report(readyReport.report_id)).resolves.toEqual(
      readyReport,
    );
    await expect(
      dashboardApi.reportReviews(readyReport.report_id),
    ).resolves.toEqual(reviewListResponse);
    await expect(
      dashboardApi.dataQuality(readyReport.report_id),
    ).resolves.toEqual(dataQualityResponse);
    await expect(dashboardApi.review(reviewDetail.review_id)).resolves.toEqual(
      reviewDetail,
    );
    await expect(dashboardApi.decisions()).resolves.toEqual(
      decisionListResponse,
    );
    await expect(
      dashboardApi.decisionDataQuality(decisionDetail.report_id),
    ).resolves.toEqual(decisionDataQuality);
  });

  it("sends v2 decision filters as query parameters and drops empty values", async () => {
    let requestUrl: URL | undefined;
    server.use(
      http.get("*/api/v1/decisions", ({ request }) => {
        requestUrl = new URL(request.url);
        return HttpResponse.json(decisionListResponse);
      }),
    );
    await dashboardApi.decisions({
      trade_date: "2026-09-14",
      session: "close",
      status: "",
    });
    expect(requestUrl?.pathname).toBe("/api/v1/decisions");
    expect(requestUrl?.searchParams.get("trade_date")).toBe("2026-09-14");
    expect(requestUrl?.searchParams.get("session")).toBe("close");
    expect(requestUrl?.searchParams.has("status")).toBe(false);
  });

  it.each([
    ["missing-report", 404, "report_not_found", "request-missing"],
    [
      "unsupported-report",
      422,
      "unsupported_artifact_schema",
      "request-unsupported",
    ],
    ["server-error-report", 500, "internal_error", "request-server-error"],
  ])(
    "decodes the stable error envelope for %s",
    async (reportId, status, code, requestId) => {
      const request = dashboardApi.report(reportId);
      await expect(request).rejects.toMatchObject({
        name: "DashboardApiError",
        status,
        body: { code, request_id: requestId },
      });
      await expect(request).rejects.not.toThrow(/Users|RAW_PROVIDER_RESPONSE/);
    },
  );

  it("uses a generic error when an error response has no valid envelope", async () => {
    server.use(
      http.get("*/api/v1/reports/latest", () =>
        HttpResponse.json(
          { detail: "not the stable envelope" },
          { status: 503 },
        ),
      ),
    );

    await expect(dashboardApi.latestReport()).rejects.toEqual(
      new DashboardApiError(503, "dashboard request failed"),
    );
  });

  it("forwards every serializable report filter, including the cursor", async () => {
    let requestUrl: URL | undefined;
    server.use(
      http.get("*/api/v1/reports", ({ request }) => {
        requestUrl = new URL(request.url);
        return HttpResponse.json(cursorReportListResponse);
      }),
    );

    await expect(
      dashboardApi.reports({
        trade_date: "2026-08-31",
        trade_date_from: "2026-08-01",
        trade_date_to: "2026-08-31",
        session: "close",
        decision_status: "ready",
        limit: 25,
        cursor: "cursor:page-2/+",
      }),
    ).resolves.toEqual(cursorReportListResponse);

    expect(requestUrl?.pathname).toBe("/api/v1/reports");
    expect(Object.fromEntries(requestUrl?.searchParams ?? [])).toEqual({
      trade_date: "2026-08-31",
      trade_date_from: "2026-08-01",
      trade_date_to: "2026-08-31",
      session: "close",
      decision_status: "ready",
      limit: "25",
      cursor: "cursor:page-2/+",
    });
  });

  it("propagates AbortSignal cancellation without wrapping it as an API error", async () => {
    server.use(
      http.get("*/api/v1/reports/latest", async () => {
        await delay("infinite");
        return HttpResponse.json(readyReport);
      }),
    );
    const controller = new AbortController();
    const request = dashboardApi.latestReport(controller.signal);
    controller.abort();

    await expect(request).rejects.toMatchObject({ name: "AbortError" });
  });

  it("passes unknown enum strings through to fail-closed UI wrappers", async () => {
    server.use(
      http.get("*/api/v1/reports/latest", () =>
        HttpResponse.json({
          ...readyReport,
          decision_status: "future_decision_status",
        }),
      ),
      http.get("*/api/v1/reports/:reportId/data-quality", () =>
        HttpResponse.json({
          ...dataQualityResponse,
          rows: [
            {
              ...dataQualityResponse.rows[0],
              status: "future_source_gate_status",
            },
          ],
        }),
      ),
      http.get("*/api/v1/reviews/:reviewId", () =>
        HttpResponse.json({
          ...reviewDetail,
          reviewed_signals: [
            {
              ...reviewDetail.reviewed_signals?.[0],
              review_result: "future_review_result",
            },
          ],
        }),
      ),
    );

    await expect(dashboardApi.latestReport()).resolves.toMatchObject({
      decision_status: "future_decision_status",
    });
    await expect(
      dashboardApi.dataQuality(readyReport.report_id),
    ).resolves.toMatchObject({
      rows: [{ status: "future_source_gate_status" }],
    });
    await expect(
      dashboardApi.review(reviewDetail.review_id),
    ).resolves.toMatchObject({
      reviewed_signals: [{ review_result: "future_review_result" }],
    });
  });

  it.each([
    ["report list", "/api/v1/reports", () => dashboardApi.reports()],
    [
      "report detail",
      "/api/v1/reports/latest",
      () => dashboardApi.latestReport(),
    ],
  ])("rejects a malformed successful %s body", async (_name, path, request) => {
    server.use(
      http.get(`*${path}`, () => HttpResponse.json({ unexpected: true })),
    );

    await expect(request()).rejects.toEqual(
      new DashboardApiError(200, "malformed dashboard response"),
    );
  });
});

describe("dashboardQueries", () => {
  it("uses serializable keys and explicit manual-refresh behavior", () => {
    const filters = { session: "close", cursor: "cursor:page-2" };
    const reports = dashboardQueries.reports(filters);
    const detail = dashboardQueries.report(readyReport.report_id);

    expect(reports.queryKey).toEqual(["dashboard", "reports", filters]);
    expect(detail.queryKey).toEqual([
      "dashboard",
      "report",
      readyReport.report_id,
    ]);
    expect(reports.refetchInterval).toBe(false);
    expect(reports.refetchOnWindowFocus).toBe(false);
    expect(detail.refetchInterval).toBe(false);
    expect(detail.refetchOnWindowFocus).toBe(false);
    expect(dashboardQueries.report("").enabled).toBe(false);
    const decisions = dashboardQueries.decisions({ trade_date: "2026-09-14" });
    expect(decisions.queryKey).toEqual([
      "dashboard",
      "decisions",
      { trade_date: "2026-09-14" },
    ]);
    expect(dashboardQueries.decisionDataQuality("").enabled).toBe(false);
  });
});

// P3-3 / TODO:789, 794: UI 不提供任何写入口 —— 客户端源码层守卫：
// 不允许出现非 GET 的 HTTP 方法（下单/撤单/账户写入在客户端就不可能发生）。
describe("read-only client guard", () => {
  it("never issues non-GET http methods", async () => {
    const fs = await import("node:fs");
    const path = await import("node:path");
    const source = fs.readFileSync(
      path.resolve(__dirname, "client.ts"),
      "utf-8",
    );
    for (const method of ["POST", "PUT", "PATCH", "DELETE"]) {
      expect(
        source.includes(`method: "${method}"`),
        `client.ts must not issue ${method}`,
      ).toBe(false);
    }
    expect(source.includes('method: "GET"')).toBe(true);
  });
});

describe("decision market context (R-4)", () => {
  it("GETs the read-only benchmark endpoint and decodes all numbers", async () => {
    const calls: string[] = [];
    server.use(
      http.get("*/api/v2/decisions/:reportId/market-context", ({ request }) => {
        calls.push(request.url);
        return HttpResponse.json({
          report_id: "2026-09-04-close-x",
          trade_date: "2026-09-04",
          benchmarks: [
            {
              thscode: "000001.SH",
              trade_date: "2026-09-04",
              close: 3476.88,
              ma20: 3500.12,
              ma60: 3550.44,
              status: "weak",
              bar_count: 60,
            },
          ],
        });
      }),
    );
    const result = await dashboardApi.decisionMarketContext("report/a");
    expect(calls).toHaveLength(1);
    expect(calls[0]).toContain("/api/v2/decisions/report%2Fa/market-context");
    expect(result.benchmarks?.[0]?.close).toBe(3476.88);
    expect(result.benchmarks?.[0]?.status).toBe("weak");
  });

  it("rejects a malformed benchmark row instead of rendering half a state", async () => {
    server.use(
      http.get("*/api/v2/decisions/:reportId/market-context", () =>
        HttpResponse.json({ report_id: "r", benchmarks: [{ thscode: 1 }] }),
      ),
    );
    await expect(dashboardApi.decisionMarketContext("r")).rejects.toThrow();
  });
});
