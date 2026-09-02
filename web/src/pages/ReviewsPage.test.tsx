import { describe, expect, it } from "@rstest/core";
import { screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { reportDetail, reportId, reviewSummary } from "./pageTestFixtures";
import { LocationProbe, renderPage, setupPageServer } from "./pageTestUtils";
import { ReviewsPage } from "./ReviewsPage";

setupPageServer();

describe("ReviewsPage", () => {
  it("loads reviews for the explicit report context and links exact ids", async () => {
    const urls: string[] = [];
    server.use(
      http.get("*/api/v1/reports/:reportId/reviews", ({ request }) => {
        const url = new URL(request.url);
        urls.push(url.pathname + url.search);
        return HttpResponse.json({ items: [reviewSummary] });
      }),
    );
    renderPage({
      route: `/reviews?report_id=${reportId}`,
      path: "/reviews",
      element: <ReviewsPage />,
    });

    expect(
      await screen.findByText(reviewSummary.review_date),
    ).toBeInTheDocument();
    expect(urls).toEqual([`/api/v1/reports/${reportId}/reviews`]);
    expect(screen.getByRole("link", { name: "查看复盘详情" })).toHaveAttribute(
      "href",
      `/reviews/${reviewSummary.review_id}`,
    );
    expect(screen.getByRole("link", { name: "返回日报" })).toHaveAttribute(
      "href",
      `/reports/${reportId}`,
    );
  });

  it("resolves missing context from latest and writes the report id into the URL", async () => {
    const urls: string[] = [];
    server.use(
      http.get("*/api/v1/reports/latest", ({ request }) => {
        urls.push(new URL(request.url).pathname);
        return HttpResponse.json(reportDetail);
      }),
      http.get("*/api/v1/reports/:reportId/reviews", ({ request }) => {
        urls.push(new URL(request.url).pathname);
        return HttpResponse.json({ items: [reviewSummary] });
      }),
    );
    renderPage({
      route: "/reviews",
      path: "/reviews",
      element: (
        <>
          <ReviewsPage />
          <LocationProbe />
        </>
      ),
    });

    expect(
      await screen.findByText(reviewSummary.review_date),
    ).toBeInTheDocument();
    expect(urls).toEqual([
      "/api/v1/reports/latest",
      `/api/v1/reports/${reportId}/reviews`,
    ]);
    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent(
        `report_id=${reportId}`,
      ),
    );
  });
});
