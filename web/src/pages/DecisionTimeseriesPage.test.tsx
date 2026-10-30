import { describe, expect, it, rstest } from "@rstest/core";
import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { decisionTimeseries } from "../test/fixtures";
import { server } from "../test/server";
import { DecisionTimeseriesPage } from "./DecisionTimeseriesPage";
import { renderPage, setupPageServer } from "./pageTestUtils";

// jsdom 没有真实的布局/Canvas 环境，ECharts 无法初始化；单测只验证页面层
// 契约消费（来源状态/样本数/缺口/动作逐字渲染），真实图表由 Playwright
// 真浏览器验证（web/e2e/decision-timeseries.spec.ts）。
rstest.mock("../components/EChartsTimeSeries", () => ({
  EChartsTimeSeries: () => (
    <div data-testid="timeseries-chart" role="img" aria-label="v2 只读时序图" />
  ),
}));

setupPageServer();

const route = `/decisions/${decisionTimeseries.report_id}/timeseries?symbol=${decisionTimeseries.thscode}`;
const path = "/decisions/:reportId/timeseries";

describe("DecisionTimeseriesPage", () => {
  it("renders the persisted time-series contract verbatim", async () => {
    renderPage({ route, path, element: <DecisionTimeseriesPage /> });

    // Source status is taken from the bundle, not re-derived.
    expect(await screen.findByLabelText("数据门状态 可用")).toBeInTheDocument();
    // The sample count equals the contract's points, no fabrication.
    expect(screen.getByTestId("timeseries-count")).toHaveTextContent("3");
    expect(screen.getByTestId("timeseries-chart")).toBeInTheDocument();
    // The overnight gap is shown as an explicit annotation, never interpolated.
    expect(screen.getByText("5.00%")).toBeInTheDocument();
    expect(screen.getByText("行情工作台")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "K 线" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    // Action annotation surfaced from the bundle candidate.
    expect(screen.getAllByText(/tomorrow_confirm/).length).toBeGreaterThan(0);
  });

  it("reads the series with GET only", async () => {
    const methods: string[] = [];
    server.use(
      http.all(
        "*/api/v1/decisions/:reportId/timeseries/:thscode",
        ({ request }) => {
          methods.push(request.method);
          return HttpResponse.json(decisionTimeseries);
        },
      ),
    );
    renderPage({ route, path, element: <DecisionTimeseriesPage /> });

    await screen.findByTestId("timeseries-chart");
    await waitFor(() => expect(methods.length).toBeGreaterThan(0));
    expect(methods.every((method) => method === "GET")).toBe(true);
  });
});
