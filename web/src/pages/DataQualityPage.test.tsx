import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { DataQualityPage } from "./DataQualityPage";
import {
  decisionDetail,
  decisionId,
  decisionQuality,
} from "./pageTestFixtures";
import { LocationProbe, renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

describe("DataQualityPage", () => {
  it("binds the page to an explicit decision bundle and labels evidence as frozen", async () => {
    const urls: string[] = [];
    server.use(
      http.get("*/api/v1/decisions/:reportId/data-quality", ({ request }) => {
        urls.push(new URL(request.url).pathname);
        return HttpResponse.json(decisionQuality);
      }),
    );
    renderPage({
      route: `/data-quality?report_id=${decisionId}`,
      path: "/data-quality",
      element: <DataQualityPage />,
    });

    expect(
      await screen.findByText("仅展示选中决策包的冻结证据"),
    ).toBeInTheDocument();
    expect(screen.getByText(decisionId)).toBeInTheDocument();
    expect(urls).toEqual([`/api/v1/decisions/${decisionId}/data-quality`]);
    expect(screen.getByText("2026-09-04 09:47:34")).toBeInTheDocument();
    expect(screen.getByText("同花顺（前复权）")).toBeInTheDocument();
    expect(screen.getByText("同花顺（不复权）")).toBeInTheDocument();
    expect(screen.getByText("同花顺")).toBeInTheDocument();
    expect(screen.getByText("腾讯行情")).toBeInTheDocument();
    expect(screen.getAllByText("查看溯源键").length).toBeGreaterThanOrEqual(2);
    expect(
      screen.getByText("600460.SH:hithink:daily_history:2026-09-04:forward"),
    ).toBeInTheDocument();
  });

  it("resolves latest decision context and preserves it in the URL", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json(decisionDetail),
      ),
      http.get("*/api/v1/decisions/:reportId/data-quality", () =>
        HttpResponse.json(decisionQuality),
      ),
    );
    renderPage({
      route: "/data-quality",
      path: "/data-quality",
      element: (
        <>
          <DataQualityPage />
          <LocationProbe />
        </>
      ),
    });

    await screen.findByText("仅展示选中决策包的冻结证据");
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(
        `report_id=${decisionId}`,
      ),
    );
  });

  it("filters gate rows by gate key and status", async () => {
    server.use(
      http.get("*/api/v1/decisions/:reportId/data-quality", () =>
        HttpResponse.json(decisionQuality),
      ),
    );
    renderPage({
      route: `/data-quality?report_id=${decisionId}`,
      path: "/data-quality",
      element: <DataQualityPage />,
    });
    await screen.findByText("v2-point-in-time-source:2026-09-04:close");

    expect(
      screen.getByText("v2-point-in-time-source:2026-09-03:close"),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("闸门键"), {
      target: { value: "2026-09-03" },
    });
    fireEvent.click(screen.getByRole("button", { name: "应用筛选" }));

    expect(
      screen.queryByText("v2-point-in-time-source:2026-09-04:close"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("v2-point-in-time-source:2026-09-03:close"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("仅筛选当前决策包的冻结行，不查询可变状态。"),
    ).toBeInTheDocument();
  });

  it("filters point-in-time facts by symbol, kind and source", async () => {
    server.use(
      http.get("*/api/v1/decisions/:reportId/data-quality", () =>
        HttpResponse.json(decisionQuality),
      ),
    );
    renderPage({
      route: `/data-quality?report_id=${decisionId}`,
      path: "/data-quality",
      element: <DataQualityPage />,
    });
    await screen.findByText(
      "600460.SH:hithink:daily_history:2026-09-04:forward",
    );

    fireEvent.change(screen.getByLabelText("标的代码"), {
      target: { value: "000001.SH" },
    });
    fireEvent.click(screen.getByRole("button", { name: "应用筛选" }));

    expect(
      screen.queryByText("600460.SH:hithink:daily_history:2026-09-04:forward"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("000001.SH:tencent:quote:2026-09-04:none"),
    ).toBeInTheDocument();
  });
});
