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
    expect(screen.getByText("no_action")).toBeInTheDocument();
    expect(screen.getByText("不可执行")).toBeInTheDocument();
    expect(
      screen.getAllByText("intraday_confirmation_missing").length,
    ).toBeGreaterThan(0);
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
    // The v2 gate carries no ``allowed`` field; a non-available gate must not
    // be advertised as usable evidence.
    expect(screen.getByText("不允许作为动作依据")).toBeInTheDocument();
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
});
