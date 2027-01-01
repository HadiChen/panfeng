import { describe, expect, it, rstest } from "@rstest/core";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { server } from "../test/server";
import { PaperPage } from "./PaperPage";
import { renderPage, setupPageServer } from "./pageTestUtils";

setupPageServer();

const paperAccount = {
  account_id: "paper-account-001",
  starting_cash: 100000,
  cash_available: 58595.617,
  cash_reserved: 10000,
  total_equity: 101495.617,
  peak_equity: 102000,
  risk_budget: 2000,
  total_risk_budget: 3000,
  used_risk_budget: 769.343,
  snapshot_at: "2026-12-24T18:04:50.105576+08:00",
  version: 4,
  reconciliation_status: "reconciled",
};

const realAccount = {
  account_id: "real-ths-account-001",
  starting_cash: 47956.96,
  cash_available: 15471.83,
  cash_reserved: 0,
  total_equity: 37810.43,
  risk_budget: 7562.09,
  used_risk_budget: 0,
  snapshot_at: "2026-11-03T15:00:00+08:00",
  version: 1,
  reconciliation_status: "reconciled",
};

const paperOpenLot = {
  lot_id: "lot-600018",
  account_id: "paper-account-001",
  symbol: "600018.SH",
  transaction_id: "tx-600018",
  opened_at: "2026-12-17T14:57:00+08:00",
  opened_quantity: 2800,
  remaining_quantity: 2800,
  cost_basis: 5.89589,
  available_on: "2026-12-18",
  sellability: "sellable_position",
  role: "trading_position",
  holding_horizon: "swing_position",
  strategy_id: "range_pullback",
  status: "open",
};

const paperLossLot = {
  lot_id: "lot-601225",
  account_id: "paper-account-001",
  symbol: "601225.SH",
  transaction_id: "tx-601225",
  opened_at: "2026-12-18T14:58:00+08:00",
  opened_quantity: 100,
  remaining_quantity: 100,
  cost_basis: 29.2292,
  available_on: "2026-12-21",
  sellability: "sellable_position",
  role: "trading_position",
  holding_horizon: "swing_position",
  strategy_id: "range_pullback",
  status: "open",
};

const realLot = {
  ...paperOpenLot,
  lot_id: "lot-real-1",
  account_id: "real-ths-account-001",
  symbol: "600183.SH",
  transaction_id: "tx-real-1",
};

const closedLot = {
  ...paperOpenLot,
  lot_id: "lot-closed",
  symbol: "000426.SZ",
  transaction_id: "tx-closed",
  remaining_quantity: 0,
  status: "closed",
};

const paperTx = {
  transaction_id: "tx-601919",
  account_id: "paper-account-001",
  symbol: "601919.SH",
  side: "buy",
  quantity: 1100,
  price: 17.62761,
  fee: 5.04,
  executed_at: "2026-12-21T14:57:00+08:00",
  role: "trading_position",
  holding_horizon: "swing_position",
  strategy_id: "range_pullback",
  reconciliation_source: "paper_simulation",
  source_action_id: "po-1",
};

const realTx = {
  ...paperTx,
  transaction_id: "tx-real-2",
  account_id: "real-ths-account-001",
  symbol: "601899.SH",
};

const paperRoundArtifact = {
  trade_date: "2026-12-24",
  fill_batches: [
    {
      trade_date: "2026-12-17",
      fills: [
        {
          fill_id: "pf-1",
          symbol: "600018.SH",
          side: "buy",
          quantity: 2800,
          price: "5.89589",
          gross: "16508.49",
          fee: "5",
          executed_at: "2026-12-17T14:57:00+08:00",
          fill_basis: "close",
        },
      ],
      rejections: [],
    },
    {
      trade_date: "2026-12-24",
      fills: [],
      rejections: [],
    },
  ],
  reconciliation: {
    consistent: true,
    counts: {
      executed: 4,
      fills: 4,
      orders: 5,
      plans_actionable: 6,
      refused: 2,
      replayed: 0,
      violations: 0,
    },
    refused: [
      {
        symbol: "601918.SH",
        action_type: "open",
        stage: "match",
        reason_code: "price_above_entry_band",
        report_id: "2026-12-18-intraday-20261218T065104000000Z",
      },
      {
        symbol: "601816.SH",
        action_type: "open",
        stage: "order",
        reason_code: "max_positions_exceeded",
        report_id: "2026-12-17-intraday-20261217T014851000000Z",
      },
    ],
    violations: [],
  },
};

function mockAccountEndpoints() {
  server.use(
    http.get("*/api/v2/account/summary", () =>
      HttpResponse.json({
        row_count: 2,
        accounts: [paperAccount, realAccount],
      }),
    ),
    http.get("*/api/v2/account/lots", () =>
      HttpResponse.json({
        row_count: 4,
        truncated: false,
        lots: [paperOpenLot, paperLossLot, realLot, closedLot],
      }),
    ),
    http.get("*/api/v2/account/transactions", () =>
      HttpResponse.json({
        row_count: 2,
        truncated: false,
        transactions: [paperTx, realTx],
      }),
    ),
    http.get("*/api/v2/account/paper-round", () =>
      HttpResponse.json({
        date: "2026-12-24",
        available_dates: ["2026-12-22", "2026-12-24"],
        artifact: paperRoundArtifact,
      }),
    ),
  );
}

function mockMarks() {
  server.use(
    http.get("*/api/v2/market/daily-bars/600018.SH", () =>
      HttpResponse.json({
        thscode: "600018.SH",
        table: "daily_bars",
        row_count: 1,
        truncated: false,
        bars: [
          {
            trade_date: "2026-12-24",
            open: 6.07,
            high: 6.15,
            low: 6.02,
            close: 6.13,
            volume: 67460244,
            turnover: 410985742.62,
            source: "hithink",
            adjust: "forward",
          },
        ],
      }),
    ),
    http.get("*/api/v2/market/daily-bars/601225.SH", () =>
      HttpResponse.json({
        thscode: "601225.SH",
        table: "daily_bars",
        row_count: 1,
        truncated: false,
        bars: [
          {
            trade_date: "2026-12-24",
            open: 29.1,
            high: 29.2,
            low: 28.6,
            close: 28.68,
            volume: 1000,
            turnover: 10000,
            source: "hithink",
            adjust: "forward",
          },
        ],
      }),
    ),
  );
}

function renderPaperPage() {
  return renderPage({
    route: "/paper",
    path: "/paper",
    element: <PaperPage />,
  });
}

describe("PaperPage", () => {
  it("renders the paper account kpis from the account summary", async () => {
    mockAccountEndpoints();
    renderPaperPage();

    expect(await screen.findByText("101,496")).toBeInTheDocument();
    expect(screen.getByText("+1,496")).toBeInTheDocument();
    expect(screen.getByText(/\+1\.50%/)).toBeInTheDocument();
    expect(screen.getByText("58,596")).toBeInTheDocument();
    expect(screen.getByText("冻结 10,000")).toBeInTheDocument();
    expect(
      screen.getByText("起始资金 100,000 · 峰值 102,000"),
    ).toBeInTheDocument();
    expect(screen.getByText(/回撤 0\.49%/)).toBeInTheDocument();
    expect(screen.getByText("769 / 3,000")).toBeInTheDocument();
    expect(
      screen.getByText("已占用 / 总风险帽 · 单笔上限 2,000"),
    ).toBeInTheDocument();
    expect(screen.getByText(/已对账/)).toBeInTheDocument();
    expect(screen.getByText(/2026-12-24 18:04:50/)).toBeInTheDocument();
  });

  it("lists only the paper account's open lots with cost, mark value and pnl", async () => {
    mockAccountEndpoints();
    mockMarks();
    renderPaperPage();

    const positions = await screen.findByLabelText("当前持仓");
    expect(within(positions).getByText("600018.SH")).toBeInTheDocument();
    expect(within(positions).getByText("601225.SH")).toBeInTheDocument();
    expect(within(positions).getByText("2,800 股")).toBeInTheDocument();
    expect(within(positions).getByText("5.89589")).toBeInTheDocument();
    expect(within(positions).getAllByText("区间回踩").length).toBe(2);
    expect(
      within(positions).getByText("2026-12-17 14:57:00"),
    ).toBeInTheDocument();
    expect(within(positions).getByText("2026-12-18")).toBeInTheDocument();
    // 最新收盘 × 数量 = 17,164；浮盈按最新收盘 − 成本计算。
    expect(await within(positions).findByText("6.13")).toBeInTheDocument();
    expect(within(positions).getByText("17,164")).toBeInTheDocument();
    expect(within(positions).getByText("+656")).toBeInTheDocument();
    expect(within(positions).getByText("+3.97%")).toBeInTheDocument();
    expect(within(positions).getByText("-55")).toBeInTheDocument();
    expect(within(positions).getByText("-1.88%")).toBeInTheDocument();
    // 实盘账户 / 已平仓批次不得出现。
    expect(within(positions).queryByText("600183.SH")).toBeNull();
    expect(within(positions).queryByText("000426.SZ")).toBeNull();
  });

  it("lists only the paper account's transactions", async () => {
    mockAccountEndpoints();
    renderPaperPage();

    const transactions = await screen.findByLabelText("成交记录");
    expect(within(transactions).getByText("601919.SH")).toBeInTheDocument();
    expect(within(transactions).getByText("1,100 股")).toBeInTheDocument();
    expect(within(transactions).getByText("买入")).toBeInTheDocument();
    expect(within(transactions).getByText("17.62761")).toBeInTheDocument();
    expect(within(transactions).getByText("5.04")).toBeInTheDocument();
    expect(
      within(transactions).getByText("2026-12-21 14:57:00"),
    ).toBeInTheDocument();
    expect(within(transactions).queryByText("601899.SH")).toBeNull();
  });

  it("summarizes the latest paper round with fills and refusals", async () => {
    mockAccountEndpoints();
    renderPaperPage();

    const round = await screen.findByLabelText("最近一轮撮合");
    expect(within(round).getByText("2026-12-24")).toBeInTheDocument();
    expect(within(round).getByText("对账一致")).toBeInTheDocument();
    const countValue = (label: string) =>
      within(round).getByText(label, {
        selector: ".paper-round-count > span",
      }).parentElement;
    expect(countValue("可执行计划")).toHaveTextContent("6");
    expect(countValue("委托")).toHaveTextContent("5");
    expect(countValue("成交")).toHaveTextContent("4");
    expect(countValue("拒绝")).toHaveTextContent("2");
    expect(countValue("违规")).toHaveTextContent("0");

    const fills = within(round).getByLabelText("本轮成交");
    expect(within(fills).getByText("600018.SH")).toBeInTheDocument();
    expect(within(fills).getByText("16508.49")).toBeInTheDocument();
    expect(within(fills).getByText("收盘")).toBeInTheDocument();

    const refusals = within(round).getByLabelText("被拒委托");
    expect(within(refusals).getByText("601918.SH")).toBeInTheDocument();
    expect(within(refusals).getByText("601816.SH")).toBeInTheDocument();
    expect(within(refusals).getByText("价格高于进场带")).toBeInTheDocument();
    expect(within(refusals).getByText("超过最大持仓数")).toBeInTheDocument();
    expect(within(refusals).getAllByText("开仓").length).toBe(2);
  });

  it("degrades gracefully when the paper round artifact is missing", async () => {
    mockAccountEndpoints();
    server.use(
      http.get("*/api/v2/account/paper-round", () =>
        HttpResponse.json(
          {
            error: {
              code: "artifact_missing",
              message: "paper round artifact not found",
              request_id: "request-paper-missing",
            },
          },
          { status: 404 },
        ),
      ),
    );
    renderPaperPage();

    expect(await screen.findByText("暂无撮合记录")).toBeInTheDocument();
    // 其余区块照常渲染。
    expect(screen.getByText("101,496")).toBeInTheDocument();
    expect(screen.getByLabelText("当前持仓")).toBeInTheDocument();
  });

  it("shows an error state when the account summary fails", async () => {
    server.use(
      http.get("*/api/v2/account/summary", () =>
        HttpResponse.json(
          {
            error: {
              code: "internal_error",
              message: "database unavailable",
              request_id: "request-summary-error",
            },
          },
          { status: 500 },
        ),
      ),
    );
    renderPaperPage();

    expect(await screen.findByText("读取失败")).toBeInTheDocument();
    expect(screen.getByText("database unavailable")).toBeInTheDocument();
  });

  it("refetches every section through GET only", async () => {
    mockAccountEndpoints();
    const methods: string[] = [];
    server.use(
      http.all("*/api/v2/account/summary", ({ request }) => {
        methods.push(request.method);
        return HttpResponse.json({
          row_count: 2,
          accounts: [paperAccount, realAccount],
        });
      }),
    );
    renderPaperPage();

    await screen.findByText("101,496");
    const button = await screen.findByRole("button", { name: "重新读取" });
    methods.length = 0;
    fireEvent.click(button);
    await waitFor(() => expect(methods.length).toBeGreaterThan(0));
    expect(methods.every((method) => method === "GET")).toBe(true);
  });

  it("shows daily pnl calendar with gap days and detail drawer", async () => {
    // 日历默认渲染「当前月」，mock 数据钉在 2026-12：固定系统时钟，防止
    // 跨月/跨年后默认月漂移导致断言失效（2027-01-01 跨年当天踩中）。
    rstest.setSystemTime(new Date("2026-12-15T10:00:00+08:00"));
    try {
      await runCalendarTest();
    } finally {
      rstest.setSystemTime();
    }
  });

  async function runCalendarTest() {
    mockAccountEndpoints();
    server.use(
      http.get("*/api/v2/account/pnl-calendar", () =>
        HttpResponse.json({
          month: "2026-12",
          account_id: "paper-account-001",
          calendar_available: true,
          days: [
            {
              date: "2026-12-24",
              trading_day: true,
              equity: 101495.617,
              pnl: null,
              gap: true,
              has_snapshot: true,
              fills: 1,
              realized_pnl: 0,
              daily_realized_pnl: null,
              daily_unrealized_pnl: null,
              fees: 5,
              fill_items: [
                {
                  symbol: "600018.SH",
                  side: "buy",
                  quantity: 2800,
                  price: 5.89589,
                  fee: 5,
                  fill_basis: "close",
                  executed_at: "2026-12-24T14:57:00+08:00",
                },
              ],
              violations: [],
              artifact: "data/reports/v2/2026-12-24-paper/paper_round.json",
              markdown_artifact:
                "data/reports/v2/2026-12-24-paper/paper_round.md",
            },
            {
              date: "2026-12-25",
              trading_day: true,
              equity: 101804.617,
              pnl: 309,
              gap: false,
              has_snapshot: true,
              fills: 0,
              realized_pnl: 0,
              daily_realized_pnl: 0,
              daily_unrealized_pnl: 309,
              fees: 0,
              fill_items: [],
              violations: ["v1"],
              artifact: "data/reports/v2/2026-12-25-paper/paper_round.json",
              markdown_artifact: null,
            },
          ],
          non_trading_days: ["2026-12-26"],
          month_total: 309,
          max_drawdown: 0,
          gap_days: 1,
        }),
      ),
    );
    renderPaperPage();

    expect(await screen.findByText("每日盈亏日历")).toBeInTheDocument();
    expect((await screen.findAllByText("+309")).length).toBeGreaterThanOrEqual(
      2,
    );
    expect(screen.getByText("缺口日")).toBeInTheDocument();
    expect(
      screen.getByTestId("pnl-calendar-nontrading-2026-12-26"),
    ).toHaveTextContent("休市");
    fireEvent.click(screen.getByTestId("pnl-calendar-day-2026-12-24"));
    expect(await screen.findByText("权益缺口")).toBeInTheDocument();
    expect(screen.getByText("当日成交明细")).toBeInTheDocument();
    expect(screen.getByText("今日收盘")).toBeInTheDocument();
    expect(
      screen.getByText("data/reports/v2/2026-12-24-paper/paper_round.json"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("data/reports/v2/2026-12-24-paper/paper_round.md"),
    ).toBeInTheDocument();
  }

  it("renders stop-line trajectory rows with Chinese labels and empty state", async () => {
    mockAccountEndpoints();
    server.use(
      http.get("*/api/v2/account/stop-adjustments", () =>
        HttpResponse.json({
          row_count: 1,
          truncated: false,
          adjustments: [
            {
              adjustment_id: "adj-1",
              account_id: "paper-account-001",
              symbol: "600018.SH",
              position_role: "trading_position",
              stop_policy_id: "heartbeat:2026-12-28:600018.SH",
              field: "structural_stop",
              previous_value: 5.85,
              new_value: 5.9815,
              reason: "trailing_stop_raise:ma20 (trade_date=2026-12-28)",
              adjusted_at: "2026-12-28T15:00:00+08:00",
            },
          ],
        }),
      ),
    );
    renderPaperPage();

    const section = await screen.findByRole("region", { name: "止损线轨迹" });
    expect(within(section).getByText("结构失效线")).toBeInTheDocument();
    expect(within(section).getByText("5.85")).toBeInTheDocument();
    expect(within(section).getByText("5.98")).toBeInTheDocument();
    expect(
      within(section).getByText(
        "移动止损上移（MA20）（trade_date=2026-12-28）",
      ),
    ).toBeInTheDocument();
    expect(within(section).getByText("交易持仓")).toBeInTheDocument();
  });
});
