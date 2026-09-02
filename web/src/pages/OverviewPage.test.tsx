import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { OverviewPage } from "./OverviewPage";
import { reportDetail } from "./pageTestFixtures";
import { renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

describe("OverviewPage", () => {
  it("shows the latest frozen decision, market state, final action and non-executable text", async () => {
    server.use(
      http.get("*/api/v1/reports/latest", () =>
        HttpResponse.json(reportDetail),
      ),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });

    expect(await screen.findByText("指数趋势延续")).toBeInTheDocument();
    expect(screen.getByLabelText("决策状态 部分可用")).toBeInTheDocument();
    expect(screen.getByText("等待盘中确认")).toBeInTheDocument();
    expect(screen.getByText("不可执行")).toBeInTheDocument();
    expect(
      screen.getAllByText("intraday_confirmation_missing").length,
    ).toBeGreaterThan(0);
  });

  it("refreshes the immutable report using GET only", async () => {
    const methods: string[] = [];
    server.use(
      http.all("*/api/v1/reports/latest", ({ request }) => {
        methods.push(request.method);
        return HttpResponse.json(reportDetail);
      }),
    );
    renderPage({ route: "/", path: "/", element: <OverviewPage /> });
    await screen.findByText("指数趋势延续");

    fireEvent.click(screen.getByRole("button", { name: "重新读取" }));
    await waitFor(() => expect(methods).toHaveLength(2));
    expect(methods).toEqual(["GET", "GET"]);
  });
});
