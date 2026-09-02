import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { DataQualityPage } from "./DataQualityPage";
import { dataQualityRows, reportDetail, reportId } from "./pageTestFixtures";
import { LocationProbe, renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

describe("DataQualityPage", () => {
  it("binds the page to an explicit report and labels evidence as frozen", async () => {
    const urls: string[] = [];
    server.use(
      http.get("*/api/v1/reports/:reportId/data-quality", ({ request }) => {
        urls.push(new URL(request.url).pathname);
        return HttpResponse.json({
          report_id: reportId,
          rows: dataQualityRows,
        });
      }),
    );
    renderPage({
      route: `/data-quality?report_id=${reportId}`,
      path: "/data-quality",
      element: <DataQualityPage />,
    });

    expect(
      await screen.findByText("仅展示选中日报的冻结证据"),
    ).toBeInTheDocument();
    expect(screen.getByText(reportId)).toBeInTheDocument();
    expect(urls).toEqual([`/api/v1/reports/${reportId}/data-quality`]);
    expect(screen.queryByText(/当前数据源状态/)).not.toBeInTheDocument();
    expect(screen.getByText("2026-08-31T15:05:02+08:00")).toBeInTheDocument();
    expect(screen.getByText("controlled mismatch")).toBeInTheDocument();
  });

  it("resolves latest report context and preserves it in the URL", async () => {
    server.use(
      http.get("*/api/v1/reports/latest", () =>
        HttpResponse.json(reportDetail),
      ),
      http.get("*/api/v1/reports/:reportId/data-quality", () =>
        HttpResponse.json({ report_id: reportId, rows: dataQualityRows }),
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

    await screen.findByText("仅展示选中日报的冻结证据");
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(
        `report_id=${reportId}`,
      ),
    );
  });

  it("filters only the selected report's frozen rows by gate, symbol, kind, source and status", async () => {
    server.use(
      http.get("*/api/v1/reports/:reportId/data-quality", () =>
        HttpResponse.json({ report_id: reportId, rows: dataQualityRows }),
      ),
    );
    renderPage({
      route: `/data-quality?report_id=${reportId}`,
      path: "/data-quality",
      element: <DataQualityPage />,
    });
    await screen.findByText("market:000001.SH:daily");

    fireEvent.change(screen.getByLabelText("标的代码"), {
      target: { value: "600460.SH" },
    });
    fireEvent.click(screen.getByRole("button", { name: "应用筛选" }));

    expect(
      screen.queryByText("market:000001.SH:daily"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("watchlist:600460.SH:daily")).toBeInTheDocument();
    expect(
      screen.getByText("仅筛选当前报告的冻结行，不查询可变状态。"),
    ).toBeInTheDocument();
  });
});
