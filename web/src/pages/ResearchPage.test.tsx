import { describe, expect, it, rstest } from "@rstest/core";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { renderPage, setupPageServer } from "./pageTestUtils";
import { ResearchPage } from "./ResearchPage";

// jsdom 无布局环境，ECharts 无法初始化；图表契约由 Playwright 真浏览器验证。
rstest.mock("../components/EChartsLine", () => ({
  EChartsLine: ({ ariaLabel }: { ariaLabel: string }) => (
    <div data-testid="research-line" role="img" aria-label={ariaLabel} />
  ),
}));

setupPageServer();

const factorPayload = {
  as_of_date: "2026-10-22",
  family: "cross_sectional_factor",
  schema_version: 1,
  status: "complete",
  blocked_reason: null,
  rejected_counts: { insufficient_history: 218 },
  factor_names: ["momentum_20d", "volatility_20d"],
  total_rows: 5362,
  returned_rows: 2,
  truncated: true,
  sort_by: "momentum_20d",
  sort_direction: "desc",
  rows: [
    {
      thscode: "600460.SH",
      factor_values: { momentum_20d: 8.0, volatility_20d: 2.0 },
      factor_percentiles: { momentum_20d: 0.8, volatility_20d: 0.2 },
      evidence_status: "complete",
    },
    {
      thscode: "601899.SH",
      factor_values: { momentum_20d: null, volatility_20d: 4.0 },
      factor_percentiles: { momentum_20d: null, volatility_20d: 0.4 },
      evidence_status: "partial",
    },
  ],
};

const rotationPayload = {
  as_of_date: "2026-10-22",
  run_id: "industry-rotation-2026-10-22",
  family: "industry_rotation",
  schema_version: 1,
  status: "complete",
  blocked_reason: null,
  research_only: true,
  offline: true,
  composite_score: null,
  composite_note: "no composite score by design (v2.1)",
  scope_note: "industry indices are a research anchor, not tradable",
  coverage: {},
  tier_counts: { lead: 1, middle: 1 },
  total_rows: 2,
  returned_rows: 2,
  rows: [
    {
      thscode: "884176.TI",
      name: "半导体",
      rank: 1,
      tier: "lead",
      dimension_values: {},
      dimension_percentiles: {},
      reason_codes: [],
      evidence_status: "partial",
    },
    {
      thscode: "881153.TI",
      name: "银行",
      rank: 2,
      tier: "middle",
      dimension_values: {},
      dimension_percentiles: {},
      reason_codes: [],
      evidence_status: "partial",
    },
  ],
  replay: {
    config: { top_n: 3 },
    equity_curve: [
      ["2024-01-02", 1000000],
      ["2024-06-03", 950000],
    ],
    equity_curve_sampled: true,
    equity_curve_total_points: 1157,
    max_drawdown: 0.626485,
    rebalance_count: 56,
    scope_note: "industry indices are a research anchor, not tradable",
    skipped: [],
    total_return: -0.473232,
    trades: [],
    turnover: 96.72,
  },
};

const mfeMaePayload = {
  window: { from: "2026-08-01", to: "2026-10-31" },
  artifact_count: 500,
  signal_count: 2630,
  skipped_counts: { missing_baseline: 0, missing_window_bars: 75 },
  review_result_dist: { review_blocked: 1416, not_missed: 1189, pending: 25 },
  groups: [
    {
      classification: "watch_only",
      signal_count: 2460,
      mfe_samples: 2460,
      mfe_mean: 0.74,
      mfe_median: 0.2,
      mae_samples: 2460,
      mae_mean: -3.81,
      mae_median: -2.5,
      outcome_samples: 1135,
      win_count: 606,
      win_rate_pct: 53.39,
      gap_samples: 2401,
      gap_mean: -1.43,
      gap_median: -1.0,
      incomplete_window_count: 10,
    },
  ],
};

const anomaliesPayload = {
  date: "2026-10-30",
  artifact: {
    report_type: "p2_7_scan",
    reports_scanned: 24,
    anomaly: { anomalies: [{ rule: "r1" }], summary: {} },
  },
};

const walkForwardPayload = {
  strategy: "ma5_pullback_right_side",
  strategy_version: "1.0.0",
  benchmark_symbol: "000001.SH",
  tradable_symbols: [],
  groups_by_symbol: {},
  selection: {},
  mode: "walk_forward",
  research_only: true,
  schema_version: 2,
  aggregate: {},
  segments: [
    {
      label: "walk_forward_1",
      start: "2024-01-02",
      end: "2024-05-31",
      trade_count: 18,
      win_rate_pct: 22.22,
      total_return_pct: 13.46,
      max_drawdown_pct: 5.02,
      net_pnl: 13461.89,
      profit_factor: 2.72,
      strategy_params: {},
      data_limitations: [],
    },
  ],
};

const stopBaselinePayload = {
  manifest: {},
  experiment_id: "stop-baseline-replay-2026-10-22",
  entries_replayed: 95,
  per_baseline_summary: {},
  per_position_results: {},
  baseline_keys: ["fixed_pct_2"],
  baselines: [
    {
      key: "fixed_pct_2",
      positions: 95,
      exit_signals: 78,
      horizon_exits: 17,
      net_pnl: 92512.7,
      wrong_exit_count: 40,
      wrong_exit_fraction: 0.5128,
      sold_too_early_count: 34,
      sold_too_early_fraction: 0.4359,
      avg_extra_loss_vs_fixed2_bps: null,
      execution_failures: 0,
    },
  ],
  positions: null,
};

const eventGatesPayload = {
  source: "hithink-capabilities.json",
  capability_count: 2,
  capabilities: [
    {
      id: "daily.bars",
      command: "daily bars",
      window: "date",
      paging: "offset",
    },
  ],
  // 照后端 EventTaskGateStatus 真实形状：单一门对象，不是 per-gate map。
  task_gate_status: {
    status: "unknown",
    tasks: [],
    missing_artifact_note:
      "事件日内族没有日更工件落盘（Task 0 硬门与 Task 1-6 时间门的状态未持久化），门状态不可知，端点恒报 unknown，不推断已开/未开。",
  },
  note: "事件日内族没有日更工件落盘，门状态不可知。",
};

// 照真实冻结工件形状编（batch-50-ml-rank-2026-10-22 / ml-readiness-20261016.json）：
// ready=true、AUC 0.563 已过 0.52 门，未过项是 top_quantile_lift。
const mlPayload = {
  as_of_date: "2026-10-16",
  run_id: "ml-readiness-20261016",
  schema_version: 1,
  research_only: true,
  offline: true,
  generated_at: "2026-10-22T00:00:00+00:00",
  ready: true,
  failed_gates: [],
  feature_mode: "rank",
  features: ["rank_ret_5d"],
  model_status: "enabled but insufficient signal: research-only",
  discrimination: {
    auc_mean: 0.563,
    auc_min: 0.52,
    aucs: [0.5646, 0.5545, 0.57],
    lift_mean: -0.000129,
    lift_min: 0,
    top_quantile_lift: [0.0002, 0.0006, -0.0012],
    permutation_verdict: "ok",
    failed_checks: ["top_quantile_lift"],
    verdict: "insufficient_signal",
    passed: false,
  },
  folds: [
    {
      fold: 1,
      train_start: "2022-01-04",
      train_end: "2023-03-07",
      test_start: "2023-03-16",
      test_end: "2024-05-27",
      n_train: 1278798,
      n_test: 1433404,
      n_train_positives: 339969,
      n_test_positives: 345748,
      purge_days: 5,
      embargo_days: 1,
    },
  ],
  label_definition: {},
  future_leakage: {},
  overfit: {},
  constraint_boundaries: {},
};

// 观察期影子账本聚合（/api/v2/research/ml-observation 真实响应形状）。
const mlObservationPayload = {
  mode: "observation",
  participates_in_decisions: false,
  available: true,
  model_version: "f62bd65bfe523f3a",
  first_trade_date: "2026-12-30",
  last_trade_date: "2026-12-31",
  trade_days: 2,
  candidate_rows: 33,
  scored_rows: 30,
  unscored_rows: 3,
  executable_rows: 5,
  blocked_rows: 25,
  pending_outcome_rows: 20,
  regimes: 2,
  thresholds: { candidate_rows: 200, trade_days: 60, regimes: 2 },
  thresholds_met: false,
};

function mockAllResearchEndpoints() {
  server.use(
    http.get("*/api/v2/research/factor-ranking", () =>
      HttpResponse.json(factorPayload),
    ),
    http.get("*/api/v2/research/rotation-ranking", () =>
      HttpResponse.json(rotationPayload),
    ),
    http.get("*/api/v2/reviews/mfe-mae", () =>
      HttpResponse.json(mfeMaePayload),
    ),
    http.get("*/api/v2/research/stop-baseline-replay", () =>
      HttpResponse.json(stopBaselinePayload),
    ),
    http.get("*/api/v2/research/walk-forward", () =>
      HttpResponse.json(walkForwardPayload),
    ),
    http.get("*/api/v2/reviews/anomalies", () =>
      HttpResponse.json(anomaliesPayload),
    ),
    http.get("*/api/v2/research/event-gates", () =>
      HttpResponse.json(eventGatesPayload),
    ),
    http.get("*/api/v2/research/ml-readiness", () =>
      HttpResponse.json(mlPayload),
    ),
    http.get("*/api/v2/research/ml-observation", () =>
      HttpResponse.json(mlObservationPayload),
    ),
  );
}

async function activateTab(label: string) {
  const tab = await screen.findByRole("tab", { name: label });
  fireEvent.click(tab);
  await waitFor(() => expect(tab).toHaveAttribute("aria-selected", "true"));
}

describe("ResearchPage", () => {
  it("renders factor ranking rows and declared truncation verbatim", async () => {
    mockAllResearchEndpoints();
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });

    expect(await screen.findByText("600460.SH")).toBeInTheDocument();
    expect(screen.getByText("8.00")).toBeInTheDocument();
    // 缺失就是 "—"，不填 0
    expect(screen.getAllByText("—").length).toBeGreaterThan(0);
    expect(screen.getByText(/剔除：历史数据不足 218/)).toBeInTheDocument();
    expect(screen.getByText(/共 5362 行/)).toBeInTheDocument();
  });

  it("shows rotation scope note verbatim, tier tags and replay curve", async () => {
    mockAllResearchEndpoints();
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("行业轮动");

    expect(
      await screen.findByText(
        "industry indices are a research anchor, not tradable",
      ),
    ).toBeInTheDocument();
    expect(screen.getByText(/composite_score = None/)).toBeInTheDocument();
    expect(screen.getByText("领涨 × 1")).toBeInTheDocument();
    expect(screen.getByText("半导体")).toBeInTheDocument();
    expect(
      screen.getByLabelText("轮动回放资金曲线（冻结回放数值透传）"),
    ).toBeInTheDocument();
    expect(screen.getByText(/1157 点 → 2 点/)).toBeInTheDocument();
  });

  it("renders mfe-mae backend aggregates without recomputation", async () => {
    mockAllResearchEndpoints();
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("回放与复盘");

    expect(await screen.findByText("仅观察")).toBeInTheDocument();
    expect(screen.getByText("0.74%")).toBeInTheDocument();
    expect(screen.getByText("53.39%")).toBeInTheDocument();
    expect(screen.getByText(/缺窗口 K 线 75/)).toBeInTheDocument();
    expect(screen.getByText(/复盘阻断 1416/)).toBeInTheDocument();
    // 五基线 / walk-forward / anomalies 同 tab 渲染
    expect(screen.getByText("fixed_pct_2")).toBeInTheDocument();
    expect(screen.getByText("walk_forward_1")).toBeInTheDocument();
    expect(screen.getByText(/扫描报告 24 份/)).toBeInTheDocument();
  });

  it("keeps event gates explicitly unknown with the frozen note", async () => {
    mockAllResearchEndpoints();
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("事件日内");

    expect(
      await screen.findByText("事件日内族没有日更工件落盘"),
    ).toBeInTheDocument();
    // 门状态 = 单一对象透传：status Tag + missing_artifact_note 原文
    // （note 与 Tag/strong 同处一个元素，用正则子串匹配）。
    expect(screen.getAllByText("未判定").length).toBeGreaterThan(0);
    expect(
      screen.getByText(/端点恒报 unknown，不推断已开\/未开/),
    ).toBeInTheDocument();
    expect(screen.getByText("daily.bars")).toBeInTheDocument();
  });

  it("projects verified event gate-status progress without declaring the gate open", async () => {
    mockAllResearchEndpoints();
    server.use(
      http.get("*/api/v2/research/event-gates", () =>
        HttpResponse.json({
          ...eventGatesPayload,
          task_gate_status: {
            status: "unknown",
            tasks: [
              {
                task: "task_0",
                label: "Task 0 数据源可行性硬门",
                status: "forward_sample_accumulation",
                required_data: [
                  "auction_snapshot",
                  "limit_up_pool",
                  "minute_bars",
                ],
              },
            ],
            missing_artifact_note: "",
          },
          gate_status: {
            as_of_date: "2026-12-31",
            research_only: true,
            offline: true,
            task0: {
              decision: "forward_sample_accumulation",
              decided_on: "2026-10-22",
            },
            auction_progress: {
              accumulated_days: 3,
              required_days: 20,
              remaining_days: 17,
              first_date: "2026-12-25",
              last_date: "2026-12-31",
              coverage_ratio: 1,
              null_rates: { auction_price: 0.0091 },
            },
            limit_up_observation: {
              trade_date: "2026-12-31",
              limit_up_count: 37,
              consecutive_board_distribution: { "1": 30, "2": 5, "3": 2 },
            },
            execution_binding: "observation_only",
          },
        }),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("事件日内");

    expect(await screen.findByText("3 / 20 交易日")).toBeInTheDocument();
    expect(screen.queryByText("事件日内族没有日更工件落盘")).toBeNull();
    expect(screen.getByText("前向样本积累")).toBeInTheDocument();
    expect(screen.getByText("未判定")).toBeInTheDocument();
    expect(screen.getByText("37 家")).toBeInTheDocument();
    expect(
      screen.getByText("1板 × 30 · 2板 × 5 · 3板 × 2"),
    ).toBeInTheDocument();
    // 能力清单折叠为二级参考信息，内容仍可查。
    expect(screen.getByText("daily.bars")).toBeInTheDocument();
  });

  it("states the ML observation period with frozen discrimination facts", async () => {
    mockAllResearchEndpoints();
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const alert = await screen.findByTestId("research-ml-alert");
    expect(alert.textContent).toContain("ML 观察期 · 不参与任何决策");
    expect(alert.textContent).toContain(
      "v2 决策链不读取账本，不参与选股、仓位与执行",
    );
    expect(alert.textContent).toContain("判别力审查未过（未过项：头部分位提升");
    expect(alert.textContent).toContain("AUC 均值 0.563（门限 0.52）");
    expect(alert.textContent).toContain("判定 信号不足");
    expect(
      screen.queryByText("模型未过 OOS 门，research-only 永不 eligible"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("enabled but insufficient signal: research-only"),
    ).toBeInTheDocument();
    expect(screen.getByText("观察期 · 信号不足")).toBeInTheDocument();
    expect(screen.getByLabelText("判别力研究结论")).toHaveTextContent(
      "只做观察与样本记录，不参与任何决策",
    );
    expect(screen.getByText("未达正超额")).toBeInTheDocument();
    expect(screen.getByText("AUC 门限")).toBeInTheDocument();
  });

  it("shows observation progress from the shadow ledger and threshold state", async () => {
    mockAllResearchEndpoints();
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const progress = await screen.findByTestId("research-ml-observation");
    expect(progress.textContent).toContain("观察期进度");
    expect(progress.textContent).toContain("33 / 200");
    expect(progress.textContent).toContain("2 / 60");
    expect(progress.textContent).toContain("2 / 2");
    expect(progress.textContent).toContain("已打分30");
    expect(progress.textContent).toContain("待回填20");
    expect(progress.textContent).toContain("5 / 25");
    expect(progress.textContent).toContain("f62bd65bfe523f3a");
    expect(progress.textContent).toContain("样本累积中");
    expect(progress.textContent).toContain("达门槛不自动转拦截");
  });

  it("shows threshold-reached as pending re-evaluation rather than promotion", async () => {
    mockAllResearchEndpoints();
    server.use(
      http.get("*/api/v2/research/ml-observation", () =>
        HttpResponse.json({
          ...mlObservationPayload,
          candidate_rows: 240,
          trade_days: 60,
          thresholds_met: true,
        }),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const progress = await screen.findByTestId("research-ml-observation");
    expect(progress.textContent).toContain("240 / 200");
    expect(progress.textContent).toContain("样本门槛已达 · 待重新评估");
  });

  it("shows explicit empty observation state before the first ledger write", async () => {
    mockAllResearchEndpoints();
    server.use(
      http.get("*/api/v2/research/ml-observation", () =>
        HttpResponse.json({
          ...mlObservationPayload,
          available: false,
          candidate_rows: 0,
          scored_rows: 0,
          unscored_rows: 0,
          executable_rows: 0,
          blocked_rows: 0,
          pending_outcome_rows: 0,
          trade_days: 0,
          regimes: 0,
          model_version: null,
          first_trade_date: null,
          last_trade_date: null,
        }),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const progress = await screen.findByTestId("research-ml-observation");
    expect(progress.textContent).toContain("尚无观察记录");
    expect(progress.textContent).toContain("首个 close 轮（17:30）后开始写入");
  });

  it("never calls a passed gate eligible (registry lifecycle is authoritative)", async () => {
    mockAllResearchEndpoints();
    server.use(
      http.get("*/api/v2/research/ml-readiness", () =>
        HttpResponse.json({
          ...mlPayload,
          model_status: "enabled: sufficient signal",
          discrimination: {
            ...mlPayload.discrimination,
            failed_checks: [],
            passed: true,
            verdict: "sufficient_signal",
          },
        }),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const alert = await screen.findByTestId("research-ml-alert");
    expect(alert.textContent).toContain("ML 观察期 · 不参与任何决策");
    expect(alert.textContent).toContain("判别力审查已过，仍维持观察期");
    expect(alert.textContent).toContain("是否放行由策略注册表生命周期决定");
    expect(alert.textContent).not.toContain("永不 eligible");
    expect(screen.getByText("观察期 · 信号达标")).toBeInTheDocument();
  });

  it("fails closed when discrimination fields are missing", async () => {
    mockAllResearchEndpoints();
    server.use(
      http.get("*/api/v2/research/ml-readiness", () =>
        HttpResponse.json({ ...mlPayload, discrimination: null }),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const alert = await screen.findByTestId("research-ml-alert");
    expect(alert.textContent).toContain("ML 观察期 · 不参与任何决策");
    expect(alert.textContent).toContain("判别力审查状态未知（工件缺字段）");
    expect(screen.getByLabelText("判别力研究结论")).toHaveTextContent(
      "按保守口径维持观察期",
    );
  });

  it("shows failed readiness gates as facts inside the observation banner", async () => {
    mockAllResearchEndpoints();
    server.use(
      http.get("*/api/v2/research/ml-readiness", () =>
        HttpResponse.json({
          ...mlPayload,
          ready: false,
          failed_gates: ["feature_stability"],
        }),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });
    await activateTab("ML 观察期");

    const alert = await screen.findByTestId("research-ml-alert");
    expect(alert.textContent).toContain("ML 观察期 · 不参与任何决策");
    expect(alert.textContent).toContain("启用门未过项：特征稳定性");
  });

  it("renders explicit empty state when artifacts are missing (404)", async () => {
    server.use(
      http.get("*/api/v2/research/factor-ranking", () =>
        HttpResponse.json(
          {
            error: {
              code: "artifact_missing",
              message: "not found",
              request_id: "r",
            },
          },
          { status: 404 },
        ),
      ),
    );
    renderPage({
      route: "/research",
      path: "/research",
      element: <ResearchPage />,
    });

    expect(await screen.findByText("暂无工件")).toBeInTheDocument();
  });
});
