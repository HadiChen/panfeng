import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { reportSummaries } from "./pageTestFixtures";
import { LocationProbe, renderPage, setupPageServer } from "./pageTestUtils";
import { ReportsPage } from "./ReportsPage";

setupPageServer();

describe("ReportsPage", () => {
  it("round-trips filters through the URL and sends only supported API parameters", async () => {
    let requestedUrl: URL | undefined;
    server.use(
      http.get("*/api/v1/reports", ({ request }) => {
        requestedUrl = new URL(request.url);
        return HttpResponse.json({ items: reportSummaries, next_cursor: null });
      }),
    );
    renderPage({
      route:
        "/reports?trade_date_from=2026-08-01&trade_date_to=2026-08-31&session=close&decision_status=partial",
      path: "/reports",
      element: (
        <>
          <ReportsPage />
          <LocationProbe />
        </>
      ),
    });

    expect(
      await screen.findByText("report-2026-08-31-close-a"),
    ).toBeInTheDocument();
    expect(requestedUrl?.searchParams.get("trade_date_from")).toBe(
      "2026-08-01",
    );
    expect(requestedUrl?.searchParams.get("trade_date_to")).toBe("2026-08-31");
    expect(requestedUrl?.searchParams.get("session")).toBe("close");
    expect(requestedUrl?.searchParams.get("decision_status")).toBe("partial");
    expect(screen.getByPlaceholderText("开始日期")).toHaveValue("2026-08-01");
    expect(screen.getByPlaceholderText("结束日期")).toHaveValue("2026-08-31");
  });

  it("moves between opaque cursor pages without displaying an invented total", async () => {
    server.use(
      http.get("*/api/v1/reports", ({ request }) => {
        const url = new URL(request.url);
        return HttpResponse.json({
          items: reportSummaries.slice(0, 1),
          next_cursor: url.searchParams.has("cursor") ? null : "opaque-next",
        });
      }),
    );
    renderPage({
      route: "/reports",
      path: "/reports",
      element: (
        <>
          <ReportsPage />
          <LocationProbe />
        </>
      ),
    });
    await screen.findByText("report-2026-08-31-close-a");
    expect(screen.queryByText(/共\s*\d+/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(
        "cursor=opaque-next",
      ),
    );
    fireEvent.click(await screen.findByRole("button", { name: "上一页" }));
    await waitFor(() =>
      expect(screen.getByTestId("location")).not.toHaveTextContent("cursor="),
    );
  });
});
