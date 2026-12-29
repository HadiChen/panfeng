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
    expect(screen.getAllByText("轮动").length).toBeGreaterThan(0);
    expect(screen.getByText("100000")).toBeInTheDocument();
    // Conflict resolutions and lifecycle scope are surfaced too. The raw DTO
    // tab also embeds them, so match all occurrences.
    expect(screen.getByText("core")).toBeInTheDocument();
    expect(screen.getAllByText(/prefer_daily/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("降级").length).toBeGreaterThan(0);
    expect(screen.getAllByText("不操作")).not.toHaveLength(0);
    expect(screen.getByText("action-600460")).toBeInTheDocument();
    expect(screen.getByText("追踪压力位，不追高")).toBeInTheDocument();
    expect(screen.getByText("等待确认")).toBeInTheDocument();
    expect(screen.getByText("跌破失效位则减仓")).toBeInTheDocument();
    expect(screen.getAllByText("600460.SH")).not.toHaveLength(0);
    expect(screen.getAllByText("缺盘中确认")).not.toHaveLength(0);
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
    expect(screen.getAllByText("数据源冲突").length).toBeGreaterThan(0);
    expect(screen.getAllByText("不可执行")).not.toHaveLength(0);
  });

  it("surfaces setup conditions, price levels, stage history, risk flags, holdings, budget decisions, per-symbol plans and behavioral reminders", async () => {
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    await screen.findByLabelText("决策状态 部分可用");

    // R-2：逐只详情已收进抽屉，先打开首只候选的详情再断言卡片字段。
    fireEvent.click(screen.getByRole("button", { name: "查看证据" }));
    await screen.findByText("冻结证据 JSON");

    // 形态条件清单（结构化，不再是 JSON dump）
    const core = screen.getByLabelText("形态条件 core_setup_confirmed");
    expect(core).toHaveTextContent("通过");
    expect(core).toHaveTextContent("必选");
    expect(screen.getByText("否决规则（触发即拦）")).toBeVisible();
    expect(screen.getByText("数据源冲突")).toBeInTheDocument();

    // 价格位（首要候选）
    const levels = screen.getAllByLabelText("价格位")[0];
    expect(levels).toHaveTextContent("24.30");
    expect(levels).toHaveTextContent("26.80");
    expect(levels).toHaveTextContent("22.70");
    expect(levels).toHaveTextContent("26.35");
    expect(levels).toHaveTextContent("24.10 – 24.50");

    // 候选阶段流水
    expect(screen.getAllByLabelText("阶段流水").length).toBeGreaterThan(0);
    expect(screen.getAllByText("启动前").length).toBeGreaterThan(0);
    expect(screen.getAllByText("阶段确认").length).toBeGreaterThan(0);

    // 风险/纪律标记
    expect(screen.getAllByText("降级").length).toBeGreaterThan(0);
    expect(screen.getAllByText("背离预警").length).toBeGreaterThan(0);

    // 板块逐板块 stage 徽章
    expect(screen.getAllByText("885430.TI").length).toBeGreaterThan(0);
    expect(screen.getAllByText("右侧确认").length).toBeGreaterThan(0);

    // pipeline 审阅阶段
    expect(screen.getAllByText("待复盘").length).toBeGreaterThan(0);

    // 持仓卡（inactive tab 的 pane 由 forceRender 渲染、CSS 隐藏，
    // 这里断言 DOM 存在，切 tab 即可见）
    expect(screen.getByLabelText("持仓明细")).toBeInTheDocument();
    expect(screen.getAllByText("交易持仓").length).toBeGreaterThan(0);
    expect(screen.getAllByText("2 批").length).toBeGreaterThan(0);

    // 预算决策卡
    expect(screen.getByLabelText("预算决策")).toBeInTheDocument();
    expect(screen.getAllByText("无预算腿").length).toBeGreaterThan(0);

    // 每标的执行计划
    expect(screen.getByLabelText("每标的执行计划")).toBeInTheDocument();
    expect(screen.getAllByText("方向").length).toBeGreaterThan(0);
    expect(screen.getAllByText("仓位比例").length).toBeGreaterThan(0);

    // 行为纪律提醒
    expect(screen.getByLabelText("行为纪律提醒")).toBeInTheDocument();
    expect(screen.getAllByText("确认偏误").length).toBeGreaterThan(0);
    expect(screen.getAllByText("证据冲突").length).toBeGreaterThan(0);
  });

  it("stays fail-closed when the candidate lacks setup evaluation and levels", async () => {
    const bare = {
      candidate_id: "bare-candidate",
      code: "000001.SZ",
      classification: "watch_only",
    };
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json({
          ...decisionDetail,
          strategy_candidates: [bare],
        }),
      ),
      // 详情端点与 latest 同源：真实链路上两者读同一份冻结工件。
      http.get("*/api/v1/decisions/:reportId/candidates/:candidateId", () =>
        HttpResponse.json({
          report_id: decisionDetail.report_id,
          candidate_id: bare.candidate_id,
          index: 0,
          candidate: bare,
          evidence_refs: [],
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
    fireEvent.click(screen.getByRole("button", { name: "查看证据" }));
    await screen.findByText("冻结证据 JSON");
    expect(screen.getAllByText("未提供").length).toBeGreaterThanOrEqual(3);
  });
});

describe("DecisionPage R-4 状态取证标注", () => {
  it("marks market state unrecheckable and shows sector day change only when derived", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json({
          ...decisionDetail,
          market_state: {
            status: "weak",
            trade_date: "2026-09-04",
            recheckable: false,
            note: "冻结决策包只含市场状态词；基准指数的 close/MA20/MA60 不在包内，本页无法复核该判定。",
          },
          sector_state: {
            stage: "rotation",
            sectors: { "885430.TI": "retreat" },
            details: {
              "885430.TI": {
                stage: "retreat",
                day_change_pct: 2.83,
                volume_ratio_5: null,
                above_ma5: null,
                distance_ma5_pct: null,
                strength_available: true,
              },
            },
          },
        }),
      ),
    );
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    expect(await screen.findByText("不可复核", { exact: false })).toBeVisible();
    expect(screen.getByText("+2.83%")).toBeVisible();
  });
});

describe("DecisionPage R-4 基准数字展开", () => {
  it("expands close / MA20 / MA60 from the read-only market endpoint", async () => {
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });
    await screen.findByLabelText("决策状态 部分可用");
    const summary = await screen.findByText(/展开市场基准/);
    expect(summary).toBeVisible();
    fireEvent.click(summary);
    expect(await screen.findByText("3300.11")).toBeVisible();
    expect(screen.queryByText("不可复核", { exact: false })).toBeNull();
  });
});

describe("DecisionPage R-2 一屏可览", () => {
  it("shows only the matrix in the tab and moves per-candidate detail into the drawer", async () => {
    renderPage({
      route: "/decisions",
      path: "/decisions",
      element: <DecisionPage />,
    });

    // 首屏只有矩阵，逐只详情大卡片不再平铺。
    expect(await screen.findByLabelText("候选矩阵")).toBeInTheDocument();
    expect(screen.queryByLabelText(/^候选 /)).toBeNull();
    expect(screen.queryByText("形态条件清单")).toBeNull();

    // 打开抽屉后详情与冻结证据一起出现。
    fireEvent.click(screen.getByRole("button", { name: "查看证据" }));
    expect(await screen.findByText("冻结证据 JSON")).toBeVisible();
    expect(screen.getByText("形态条件清单")).toBeVisible();
    expect(screen.getAllByLabelText(/^候选 /).length).toBeGreaterThan(0);
  });

  it("shows action_source tag on per-symbol execution plans", async () => {
    server.use(
      http.get("*/api/v1/decisions/latest", () =>
        HttpResponse.json({
          ...decisionDetail,
          execution_plans: [
            {
              symbol: "600018.SH",
              plan: {
                action_type: "reduce",
                order_side: "sell",
                size: 200,
                executable: false,
                action_source: "position_stop_reduce",
                reason_codes: ["execution_plan_pending"],
              },
            },
            {
              symbol: "601000.SH",
              plan: {
                action_type: "reduce",
                order_side: "sell",
                size: 200,
                executable: false,
                action_source: "profit_reduce",
                reason_codes: ["execution_plan_pending"],
              },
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

    await screen.findByLabelText("决策状态 部分可用");
    fireEvent.click(screen.getByRole("tab", { name: "执行与 T+1" }));
    expect(await screen.findByText("止损状态机减仓")).toBeVisible();
    expect(await screen.findByText("高位走弱兑现减仓")).toBeVisible();
  });
});
