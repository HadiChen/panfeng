import { describe, expect, it } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { decisionDetail } from "../test/fixtures";
import { server } from "../test/server";
import { DecisionPage } from "./DecisionPage";
import { renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

describe("DecisionPage", () => {
  it("preserves partial status, non-executable action, T+1 facts and candidate order", async () => {
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    // 标题来自报告身份（report_id 解析出的 trade_date + session），
    // 不再读 v2 里不存在的 market_state.regime。
    expect(await screen.findByText("2026-09-04 · 收盘")).toBeInTheDocument();
    expect(screen.getByLabelText("决策状态 部分可用")).toBeInTheDocument();
    expect(screen.getAllByText("不可执行")).not.toHaveLength(0);
    expect(screen.getByText("500 股")).toBeInTheDocument();
    expect(screen.getByText("100 股")).toBeInTheDocument();
    // P3-3 / 786: market/sector and account constraints are surfaced as
    // first-class fields, not only in the raw DTO tab. "rotation" appears in
    // both the sector state and the lifecycle scope, so match all.
    expect(screen.getAllByText("rotation").length).toBeGreaterThan(0);
    expect(screen.getByText("100000")).toBeInTheDocument();
    // Conflict resolutions and lifecycle scope are surfaced too. The raw DTO
    // tab also embeds them, so match all occurrences.
    expect(screen.getByText("core")).toBeInTheDocument();
    expect(screen.getAllByText(/prefer_daily/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("downgrade").length).toBeGreaterThan(0);
    expect(screen.getAllByText("no_action")).not.toHaveLength(0);
    expect(screen.getByText("action-600460")).toBeInTheDocument();
    expect(screen.getByText("追踪压力位，不追高")).toBeInTheDocument();
    expect(screen.getByText("等待确认")).toBeInTheDocument();
    expect(screen.getByText("跌破失效位则减仓")).toBeInTheDocument();
    expect(screen.getAllByText("600460.SH")).not.toHaveLength(0);
    expect(
      screen.getAllByText("intraday_confirmation_missing"),
    ).not.toHaveLength(0);
  });

  it("loads candidate evidence with GET only and keeps the persisted payload", async () => {
    const methods: string[] = [];
    server.use(
      http.all(
        `*/api/v1/decisions/${decisionDetail.report_id}/candidates/candidate-600460`,
        ({ request }) => {
          methods.push(request.method);
          return HttpResponse.json({
            report_id: decisionDetail.report_id,
            candidate_id: "candidate-600460",
            index: 0,
            candidate: decisionDetail.strategy_candidates[0],
            evidence_refs: ["#/canonical_objects/0"],
          });
        },
      ),
    );
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    await screen.findByRole("button", { name: "查看证据" });
    fireEvent.click(screen.getByRole("button", { name: "查看证据" }));

    expect(await screen.findByText("候选证据")).toBeInTheDocument();
    expect(
      await screen.findByText("#/canonical_objects/0"),
    ).toBeInTheDocument();
    await waitFor(() => expect(methods).toEqual(["GET"]));
  });

  it("shows blocked state without inventing executable actions", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json({
          ...decisionDetail,
          status: "blocked",
          execution_plan: {
            ...decisionDetail.execution_plan,
            executable: false,
            reason_codes: ["source_conflict"],
          },
        }),
      ),
    );
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    expect(await screen.findByLabelText("决策状态 阻断")).toBeInTheDocument();
    expect(screen.getByText("source_conflict")).toBeInTheDocument();
    expect(screen.getAllByText("不可执行")).not.toHaveLength(0);
  });
});
