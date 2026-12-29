import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { OverviewPage } from "./OverviewPage";
import { decisionDetail } from "./pageTestFixtures";
import { renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

describe("OverviewPage", () => {
  it("shows the latest frozen decision bundle, market state and execution plan", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json(decisionDetail),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    expect(await screen.findByText("风险偏好")).toBeInTheDocument();
    expect(screen.getByLabelText("决策状态 部分可用")).toBeInTheDocument();
    expect(screen.getByText("2026-09-04")).toBeInTheDocument();
    expect(screen.getByText("不操作")).toBeInTheDocument();
    expect(screen.getByText("不可执行")).toBeInTheDocument();
    expect(screen.getAllByText("缺盘中确认").length).toBeGreaterThan(0);
  });

  it("renders frozen gates with an available-only allowed flag", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json(decisionDetail),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    expect(await screen.findByText("风险偏好")).toBeInTheDocument();
    expect(
      screen.getByText("v2-point-in-time-source:2026-09-04:close"),
    ).toBeInTheDocument();
    // 该数据门不带 ``allowed`` 字段；非 available 的门不能被当作可用证据。
    expect(screen.getByText("不允许作为动作依据")).toBeInTheDocument();
  });

  it("renders research-family kpis from backend passthrough values", async () => {
    server.use(
      http.get("*/api/v2/account/summary", () =>
        HttpResponse.json({
          row_count: 1,
          accounts: [
            {
              account_id: "paper-account-001",
              starting_cash: 100000,
              cash_available: 90000,
              cash_reserved: 10000,
              total_equity: 100500,
              risk_budget: 2000,
              total_risk_budget: 3000,
              used_risk_budget: 0,
              snapshot_at: null,
              version: 2,
              reconciliation_status: "reconciled",
            },
          ],
        }),
      ),
      http.get("*/api/v2/reviews/mfe-mae", () =>
        HttpResponse.json({
          window: { from: "2026-08-01", to: "2026-10-31" },
          artifact_count: 500,
          signal_count: 2630,
          skipped_counts: { missing_baseline: 0, missing_window_bars: 75 },
          review_result_dist: {},
          groups: [
            {
              classification: "watch_only",
              signal_count: 2460,
              mfe_samples: 2460,
              mfe_mean: 0.74,
              mfe_median: 0.2,
              mae_samples: 2460,
              mae_mean: -3.81,
              mae_median: -2.5,
              outcome_samples: 1135,
              win_count: 606,
              win_rate_pct: 53.39,
              gap_samples: 2401,
              gap_mean: -1.43,
              gap_median: -1,
              incomplete_window_count: 10,
            },
          ],
        }),
      ),
      http.get("*/api/v2/ops/source-status", () =>
        HttpResponse.json({
          window_days: 7,
          current_row_count: 2,
          current: [
            { thscode: "a", status: "ok" },
            { thscode: "b", status: "stale" },
          ],
          history_daily: [],
        }),
      ),
      http.get("*/api/v2/account/paper-round", () =>
        HttpResponse.json({
          date: "2026-10-30",
          available_dates: ["2026-10-30"],
          artifact: {
            reconciliation: { consistent: true },
            trade_date: "2026-10-30",
          },
        }),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    const section = await screen.findByLabelText("研究族运行状态");
    expect(section).toBeInTheDocument();
    expect(await screen.findByText("100500")).toBeInTheDocument();
    expect(screen.getByText(/总风险帽 3000/)).toBeInTheDocument();
    expect(screen.getByText("53.39%")).toBeInTheDocument();
    expect(screen.getByText("1/2")).toBeInTheDocument();
    expect(screen.getByText("对账一致")).toBeInTheDocument();
  });

  it("degrades the research kpi section without blocking the page", async () => {
    server.use(
      http.get("*/api/v2/account/summary", () =>
        HttpResponse.json(
          {
            error: {
              code: "invalid_request",
              message: "db unavailable",
              request_id: "r",
            },
          },
          { status: 500 },
        ),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    // 主内容不受影响（默认 fixture 的决策快照照常渲染）
    expect(await screen.findByText("决策快照")).toBeInTheDocument();
    // KPI 区块存在且显示占位，不抛白屏
    expect(await screen.findByLabelText("研究族运行状态")).toBeInTheDocument();
  });

  it("refreshes the immutable bundle using GET only", async () => {
    const methods: string[] = [];
    server.use(
      http.all("*/api/v1/decisions/latest", ({ request }) => {
        methods.push(request.method);
        return HttpResponse.json(decisionDetail);
      }),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });
    await screen.findByText("风险偏好");

    fireEvent.click(screen.getByRole("button", { name: "重新读取" }));
    await waitFor(() => expect(methods).toHaveLength(2));
    expect(methods).toEqual(["GET", "GET"]);
  });

  it("shows today's run status and candidate sector", async () => {
    server.use(
      http.get("*/api/v2/ops/today-runs", () =>
        HttpResponse.json({
          date: "2026-12-28",
          runs: [
            {
              run_id: "2026-12-28-preopen",
              kind: "preopen",
              status: "ready",
              final_actions: 1,
              artifact: "data/reports/v2/2026-12-28-preopen/report.json",
            },
            {
              run_id: "2026-12-28-paper",
              kind: "paper_round",
              status: "completed",
              fills: 0,
              artifact: "data/reports/v2/2026-12-28-paper/paper_round.json",
            },
          ],
        }),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    expect(await screen.findByText("今日运行")).toBeInTheDocument();
    expect(await screen.findByText("运行轮次")).toBeInTheDocument();
    expect(screen.getByText("preopen")).toBeInTheDocument();
    expect(screen.getByText("885430.TI")).toBeInTheDocument();
    expect(screen.getByText("查看快照 →")).toBeInTheDocument();
    expect(screen.getByText("查看模拟盘 →")).toBeInTheDocument();
    expect(
      screen.queryByText("…/2026-12-28-paper/paper_round.json"),
    ).toBeNull();
  });

  it("shows Beijing run clock and gate trustworthiness metrics", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json({
          ...decisionDetail,
          data_integrity: {
            source_gates: {
              "v2-point-in-time-source:2026-12-29:intraday": {
                status: "available",
                allowed: true,
                data_date: "2026-12-29",
                last_success_at: "2026-12-29T06:46:05.290666+00:00",
                evidence_refs: ["ev-1", "ev-2"],
                error_refs: [],
                source_identity: [
                  "hithink:hithink-finance:forward",
                  "hithink:hithink-finance:none",
                ],
                reason:
                  "point-in-time source observations and facts are available",
              },
            },
          },
        }),
      ),
      http.get("*/api/v2/ops/today-runs", () =>
        HttpResponse.json({
          date: "2026-12-29",
          runs: [
            {
              run_id: "2026-12-29-intraday-20261229T064822000000Z",
              kind: "intraday",
              status: "ready",
              final_actions: 0,
              artifact:
                "data/reports/v2/2026-12-29-intraday-20261229T064822000000Z/report.json",
            },
          ],
        }),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    expect(await screen.findByText("截日 2026-12-29")).toBeInTheDocument();
    expect(screen.getByText("更新 14:46")).toBeInTheDocument();
    expect(screen.getByText("证据 2 条")).toBeInTheDocument();
    expect(screen.getByText("0 报错")).toBeInTheDocument();
    expect(
      screen.getByText("来源：同花顺（前复权） / 同花顺（不复权）"),
    ).toBeInTheDocument();
    expect(await screen.findByText("14:48")).toBeInTheDocument();
    expect(screen.getByText("查看快照 →")).toBeInTheDocument();
    expect(
      screen.getByText("时点数据源与行情事实校验通过"),
    ).toBeInTheDocument();
  });
});
