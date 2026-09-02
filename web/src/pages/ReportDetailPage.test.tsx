import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { reportDetail, reportId } from "./pageTestFixtures";
import { renderPage, setupPageServer } from "./pageTestUtils";
import { ReportDetailPage } from "./ReportDetailPage";

setupPageServer();

describe("ReportDetailPage", () => {
  it("preserves candidate server order and reason codes", async () => {
    server.use(
      http.get("*/api/v1/reports/:reportId", () =>
        HttpResponse.json(reportDetail),
      ),
    );
    renderPage({
      route: `/reports/${reportId}`,
      path: "/reports/:reportId",
      element: <ReportDetailPage />,
    });

    const buttons = await screen.findAllByRole("button", {
      name: /查看候选/,
    });
    expect(buttons.map((button) => button.getAttribute("aria-label"))).toEqual([
      "查看候选 600460.SH",
      "查看候选 002185.SZ",
    ]);
    expect(screen.getByText("trend_breakout")).toBeInTheDocument();
    expect(
      screen.getAllByText("intraday_confirmation_missing").length,
    ).toBeGreaterThan(0);
  });

  it("opens candidate indicators, frozen gates, risk levels and T+1 plan in a SideSheet", async () => {
    server.use(
      http.get("*/api/v1/reports/:reportId", () =>
        HttpResponse.json(reportDetail),
      ),
    );
    renderPage({
      route: `/reports/${reportId}`,
      path: "/reports/:reportId",
      element: <ReportDetailPage />,
    });
    fireEvent.click(
      await screen.findByRole("button", { name: "查看候选 600460.SH" }),
    );

    const sheet = await screen.findByRole("dialog", {
      name: "候选详情：600460.SH",
    });
    expect(within(sheet).getByText("指标")).toBeInTheDocument();
    expect(within(sheet).getByText("冻结 Source Gates")).toBeInTheDocument();
    expect(within(sheet).getByText("T+1 计划")).toBeInTheDocument();
    expect(within(sheet).getByText("24.1 - 24.5")).toBeInTheDocument();
    expect(within(sheet).getByText("26.8")).toBeInTheDocument();
    expect(within(sheet).getByText("22.7")).toBeInTheDocument();
    expect(within(sheet).getByText("starter_only")).toBeInTheDocument();
    expect(within(sheet).getByText("next_trading_day")).toBeInTheDocument();
    expect(within(sheet).getByLabelText("数据门状态 单源")).toBeInTheDocument();
  });

  it("distinguishes a missing report from loading and conflict evidence", async () => {
    server.use(
      http.get("*/api/v1/reports/:reportId", () =>
        HttpResponse.json(
          {
            error: {
              code: "report_not_found",
              message: "The report does not exist.",
              request_id: "req-404",
            },
          },
          { status: 404 },
        ),
      ),
    );
    renderPage({
      route: "/reports/missing-report",
      path: "/reports/:reportId",
      element: <ReportDetailPage />,
    });
    expect(
      screen.getByRole("status", { name: "正在读取日报" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("日报不存在")).toBeInTheDocument();
    expect(screen.queryByText("冲突证据")).not.toBeInTheDocument();
  });
});
