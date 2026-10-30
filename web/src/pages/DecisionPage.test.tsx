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
    expect(screen.getAllByText("source_conflict").length).toBeGreaterThan(0);
    expect(screen.getAllByText("不可执行")).not.toHaveLength(0);
  });

  it("surfaces setup conditions, price levels, stage history, risk flags, holdings, budget decisions, per-symbol plans and behavioral reminders", async () => {
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    await screen.findByLabelText("决策状态 部分可用");

    // setup 条件清单（结构化，不再是 JSON dump）
    const core = screen.getByLabelText("setup条件 core_setup_confirmed");
    expect(core).toHaveTextContent("通过");
    expect(core).toHaveTextContent("必选");
    expect(screen.getByText("否决项")).toBeVisible();
    expect(screen.getByText("source_conflict")).toBeInTheDocument();

    // 价格位（首要候选）
    const levels = screen.getAllByLabelText("价格位")[0];
    expect(levels).toHaveTextContent("24.30");
    expect(levels).toHaveTextContent("26.80");
    expect(levels).toHaveTextContent("22.70");
    expect(levels).toHaveTextContent("26.35");
    expect(levels).toHaveTextContent("24.10 – 24.50");

    // 候选阶段流水
    expect(screen.getAllByLabelText("阶段流水").length).toBeGreaterThan(0);
    expect(screen.getAllByText("pre_launch").length).toBeGreaterThan(0);
    expect(screen.getAllByText("stage_confirmed").length).toBeGreaterThan(0);

    // 风险/纪律标记
    expect(screen.getAllByText("downgrade").length).toBeGreaterThan(0);
    expect(screen.getAllByText("divergence_warning").length).toBeGreaterThan(0);

    // 板块逐板块 stage 徽章
    expect(screen.getAllByText("885430.TI").length).toBeGreaterThan(0);
    expect(screen.getAllByText("right_side_confirmed").length).toBeGreaterThan(
      0,
    );

    // pipeline 审阅阶段
    expect(screen.getAllByText("review_pending").length).toBeGreaterThan(0);

    // 持仓卡（inactive tab 的 pane 由 forceRender 渲染、CSS 隐藏，
    // 这里断言 DOM 存在，切 tab 即可见）
    expect(screen.getByLabelText("持仓明细")).toBeInTheDocument();
    expect(screen.getAllByText("trading_position").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2 批").length).toBeGreaterThan(0);

    // 预算决策卡
    expect(screen.getByLabelText("预算决策")).toBeInTheDocument();
    expect(screen.getAllByText("no_budget_leg").length).toBeGreaterThan(0);

    // 每标的执行计划
    expect(screen.getByLabelText("每标的执行计划")).toBeInTheDocument();
    expect(screen.getAllByText("order_side").length).toBeGreaterThan(0);
    expect(screen.getAllByText("position_ratio").length).toBeGreaterThan(0);

    // 行为纪律提醒
    expect(screen.getByLabelText("行为纪律提醒")).toBeInTheDocument();
    expect(screen.getAllByText("confirmation_bias").length).toBeGreaterThan(0);
    expect(
      screen.getAllByText("conflicting_evidence_present").length,
    ).toBeGreaterThan(0);
  });

  it("stays fail-closed when the candidate lacks setup evaluation and levels", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json({
          ...decisionDetail,
          strategy_candidates: [
            {
              candidate_id: "bare-candidate",
              code: "000001.SZ",
              classification: "watch_only",
            },
          ],
        }),
      ),
    );
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    expect(
      await screen.findByLabelText("决策状态 部分可用"),
    ).toBeInTheDocument();
    expect(screen.getAllByText("未提供").length).toBeGreaterThanOrEqual(3);
  });
});
