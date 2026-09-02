import { describe, expect, it } from "@rstest/core";
import { screen } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { reportId, reviewDetail, reviewId } from "./pageTestFixtures";
import { renderPage, setupPageServer } from "./pageTestUtils";
import { ReviewDetailPage } from "./ReviewDetailPage";

setupPageServer();

describe("ReviewDetailPage", () => {
  it("shows the evaluation window, horizon, summary and exact result semantics", async () => {
    server.use(
      http.get("*/api/v1/reviews/:reviewId", () =>
        HttpResponse.json(reviewDetail),
      ),
    );
    renderPage({
      route: `/reviews/${reviewId}`,
      path: "/reviews/:reviewId",
      element: <ReviewDetailPage />,
    });

    expect(
      await screen.findByText("2026-09-01 至 2026-09-03"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("3 个交易日").length).toBeGreaterThan(0);
    expect(
      screen.getByText("评价窗口尚未结束，待评价不代表失败。"),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("复盘结果 待评价")).toBeInTheDocument();
    expect(screen.getByLabelText("复盘结果 复盘阻断")).toBeInTheDocument();
    expect(screen.getByText("API 值：review_blocked")).toBeInTheDocument();
  });

  it("links each signal back to the exact report candidate", async () => {
    server.use(
      http.get("*/api/v1/reviews/:reviewId", () =>
        HttpResponse.json(reviewDetail),
      ),
    );
    renderPage({
      route: `/reviews/${reviewId}`,
      path: "/reviews/:reviewId",
      element: <ReviewDetailPage />,
    });

    const link = await screen.findByRole("link", {
      name: "查看日报候选 600460.SH",
    });
    expect(link).toHaveAttribute(
      "href",
      `/reports/${reportId}#candidate-600460.SH`,
    );
  });
});
