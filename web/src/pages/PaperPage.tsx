import { useQueries, useQuery } from "@tanstack/react-query";
import { Table } from "antd";
import type { ColumnsType, TableProps } from "antd/es/table";
import { useEffect, useMemo, useRef } from "react";
import type {
  AccountSummaryRow,
  LotRow,
  StopAdjustmentRow,
  TransactionRow,
} from "../api/models";
import { dashboardQueries } from "../api/queries";
import { SymbolCode } from "../components/SymbolCode";
import {
  displayCell,
  formatAmount,
  formatPrice,
  formatShares,
  formatSignedPercent,
  labelOf,
  MISSING,
} from "../display";
import { fieldExplanation } from "../display/labels";
import { Button, Card, Empty, HelpTip, Tag, Typography } from "../ui";
import { PaperCalendar } from "./PaperCalendar";
import {
  asRecord,
  asRecords,
  ErrorState,
  isNotFound,
  LoadingState,
  PageFrame,
} from "./shared";

// 模拟盘页（/paper）：账户快照 + 持仓 + 成交 + 最近一轮撮合。
// 数值全来自已有只读端点（account summary / lots / transactions / paper-round
// 与 daily-bars），前端只做展示层派生（盈亏 = 最新收盘 − 成本、权益 − 起始资金）。

const PAPER_ACCOUNT_ID = "paper-account-001";

// antd Table 的横向滚动容器（overflow-x:auto）默认不可聚焦，移动端会触发
// axe scrollable-region-focusable；挂载后给滚动容器补 tabIndex=0，键盘可滚。
function ScrollableTable<Row extends object>(props: TableProps<Row>) {
  const hostRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    for (const scroller of host.querySelectorAll<HTMLElement>(
      ".ant-table-content, .ant-table-body",
    )) {
      scroller.tabIndex = 0;
    }
  });
  return (
    <div ref={hostRef}>
      <Table<Row> {...props} />
    </div>
  );
}

const STAGE_LABELS: Record<string, string> = {
  order: "委托",
  match: "撮合",
};

function finiteNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function signedAmountText(value: number | null): string {
  if (value === null) return MISSING;
  const rounded = Math.round(value);
  if (rounded === 0) return "0";
  const digits = Math.abs(rounded).toLocaleString("en-US");
  return rounded > 0 ? `+${digits}` : `-${digits}`;
}

function pnlClass(value: number | null): string {
  if (value === null) return "";
  const rounded = Math.round(value);
  if (rounded === 0) return "";
  return rounded > 0 ? "paper-pnl-up" : "paper-pnl-down";
}

function kpiPnlClass(value: number | null): string {
  if (value === null) return "";
  const rounded = Math.round(value);
  if (rounded === 0) return "";
  return rounded > 0 ? "is-positive" : "is-negative";
}

function countText(value: unknown): string {
  return typeof value === "number" && Number.isFinite(value)
    ? String(value)
    : MISSING;
}

type PositionRow = {
  key: string;
  symbol: string;
  quantity: number | null;
  cost: number | null;
  openedAt: string | null;
  availableOn: string | null;
  strategyId: string | null;
  close: number | null;
  marketValue: number | null;
  pnl: number | null;
  pnlPct: number | null;
};

function toPositionRow(lot: LotRow, close: number | null): PositionRow {
  const cost = finiteNumber(lot.cost_basis);
  const quantity = finiteNumber(lot.remaining_quantity);
  return {
    key: lot.lot_id,
    symbol: lot.symbol,
    quantity,
    cost,
    openedAt: lot.opened_at,
    availableOn: lot.available_on,
    strategyId: lot.strategy_id,
    close,
    marketValue: close !== null && quantity !== null ? close * quantity : null,
    pnl:
      close !== null && cost !== null && quantity !== null
        ? (close - cost) * quantity
        : null,
    pnlPct:
      close !== null && cost !== null && cost > 0
        ? ((close - cost) / cost) * 100
        : null,
  };
}

const POSITION_COLUMNS: ColumnsType<PositionRow> = [
  {
    title: "标的",
    dataIndex: "symbol",
    render: (value: unknown) => <SymbolCode code={String(value ?? "")} />,
  },
  {
    title: "数量",
    dataIndex: "quantity",
    align: "right",
    render: (value: unknown) => (
      <span className="num-cell">
        {formatShares(typeof value === "number" ? value : null)}
      </span>
    ),
  },
  {
    title: "成本价",
    dataIndex: "cost",
    align: "right",
    render: (value: unknown) => (
      <span className="num-cell">{displayCell(value)}</span>
    ),
  },
  {
    title: "最新收盘",
    dataIndex: "close",
    align: "right",
    render: (value: unknown) => (
      <span className="num-cell">
        {formatPrice(typeof value === "number" ? value : null)}
      </span>
    ),
  },
  {
    title: "市值",
    dataIndex: "marketValue",
    align: "right",
    render: (value: unknown) => (
      <span className="num-cell">
        {formatAmount(typeof value === "number" ? value : null)}
      </span>
    ),
  },
  {
    title: "浮盈",
    dataIndex: "pnl",
    align: "right",
    render: (value: unknown) => {
      const pnl = finiteNumber(value);
      return (
        <span className={`num-cell ${pnlClass(pnl)}`}>
          {signedAmountText(pnl)}
        </span>
      );
    },
  },
  {
    title: "收益率",
    dataIndex: "pnlPct",
    align: "right",
    render: (value: unknown) => {
      const pct = finiteNumber(value);
      return (
        <span className={`num-cell ${pnlClass(pct)}`}>
          {pct === null ? MISSING : formatSignedPercent(pct)}
        </span>
      );
    },
  },
  {
    title: "建仓时间",
    dataIndex: "openedAt",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "可卖日",
    dataIndex: "availableOn",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "策略",
    dataIndex: "strategyId",
    render: (value: unknown) => displayCell(value),
  },
];

const STOP_ADJUSTMENT_COLUMNS: ColumnsType<StopAdjustmentRow> = [
  {
    title: "调整时间",
    dataIndex: "adjusted_at",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "标的",
    dataIndex: "symbol",
    render: (value: unknown) => <SymbolCode code={String(value ?? "")} />,
  },
  {
    title: "风险线",
    dataIndex: "field",
    render: (value: unknown) => {
      const key = typeof value === "string" ? value : "";
      const color =
        key === "structural_stop"
          ? "orange"
          : key === "disaster_stop"
            ? "red"
            : "blue";
      return key ? <Tag color={color}>{labelOf(key)}</Tag> : MISSING;
    },
  },
  {
    title: "调整前",
    dataIndex: "previous_value",
    align: "right",
    render: (value: unknown) => (
      <span className="num-cell">
        {formatPrice(typeof value === "number" ? value : null)}
      </span>
    ),
  },
  {
    title: "调整后",
    dataIndex: "new_value",
    align: "right",
    render: (value: unknown, record: StopAdjustmentRow) => {
      const prev = finiteNumber(record.previous_value);
      const next = finiteNumber(value);
      const raised = prev !== null && next !== null && next > prev;
      return (
        <span className={`num-cell ${raised ? "paper-pnl-up" : ""}`}>
          {formatPrice(next)}
        </span>
      );
    },
  },
  {
    title: "角色",
    dataIndex: "position_role",
    render: (value: unknown) =>
      typeof value === "string" ? labelOf(value) : displayCell(value),
  },
  {
    title: "原因",
    dataIndex: "reason",
    render: (value: unknown) =>
      typeof value === "string" ? labelOf(value) : displayCell(value),
  },
];

const TRANSACTION_COLUMNS: ColumnsType<TransactionRow> = [
  {
    title: "成交时间",
    dataIndex: "executed_at",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "标的",
    dataIndex: "symbol",
    render: (value: unknown) => <SymbolCode code={String(value ?? "")} />,
  },
  {
    title: "方向",
    dataIndex: "side",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "数量",
    dataIndex: "quantity",
    render: (value: unknown) =>
      formatShares(typeof value === "number" ? value : null),
  },
  {
    title: "成交价",
    dataIndex: "price",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "手续费",
    dataIndex: "fee",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "策略",
    dataIndex: "strategy_id",
    render: (value: unknown) => displayCell(value),
  },
];

const FILL_COLUMNS: ColumnsType<Record<string, unknown>> = [
  {
    title: "成交时间",
    dataIndex: "executed_at",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "标的",
    dataIndex: "symbol",
    render: (value: unknown) => <SymbolCode code={String(value ?? "")} />,
  },
  {
    title: "方向",
    dataIndex: "side",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "数量",
    dataIndex: "quantity",
    render: (value: unknown) =>
      formatShares(typeof value === "number" ? value : null),
  },
  {
    title: "成交价",
    dataIndex: "price",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "成交金额",
    dataIndex: "gross",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "手续费",
    dataIndex: "fee",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "成交依据",
    dataIndex: "fill_basis",
    render: (value: unknown) => displayCell(value),
  },
];

const REFUSAL_COLUMNS: ColumnsType<Record<string, unknown>> = [
  {
    title: "标的",
    dataIndex: "symbol",
    render: (value: unknown) => <SymbolCode code={String(value ?? "")} />,
  },
  {
    title: "动作",
    dataIndex: "action_type",
    render: (value: unknown) => displayCell(value),
  },
  {
    title: "阶段",
    dataIndex: "stage",
    render: (value: unknown) => {
      const stage = typeof value === "string" ? value : "";
      return STAGE_LABELS[stage] ?? displayCell(value);
    },
  },
  {
    title: "原因",
    dataIndex: "reason_code",
    render: (value: unknown) =>
      typeof value === "string" ? labelOf(value) : displayCell(value),
  },
];

function AccountSection({ account }: { account: AccountSummaryRow }) {
  const equity = finiteNumber(account.total_equity);
  const starting = finiteNumber(account.starting_cash);
  const peak = finiteNumber(account.peak_equity);
  const pnl = equity !== null && starting !== null ? equity - starting : null;
  const pnlPct =
    pnl !== null && starting !== null && starting > 0
      ? (pnl / starting) * 100
      : null;
  const drawdownPct =
    equity !== null && peak !== null && peak > 0
      ? ((peak - equity) / peak) * 100
      : null;
  const singleBudget = finiteNumber(account.risk_budget);
  const totalBudget = finiteNumber(account.total_risk_budget);
  return (
    <section className="overview-kpis paper-kpis" aria-label="模拟盘账户">
      <div className="kpi-tile kpi-tile--risk">
        <span className="kpi-label">
          <HelpTip label="总权益" title={fieldExplanation("total_equity")} />
        </span>
        <strong>{formatAmount(equity)}</strong>
        <span className="kpi-note">
          起始资金 {formatAmount(starting)} · 峰值 {formatAmount(peak)}
        </span>
      </div>
      <div className="kpi-tile kpi-tile--signal">
        <span className="kpi-label">
          <HelpTip
            label="累计盈亏"
            title="当前总权益减去起始资金的累计收益，以及相对于历史最高峰值的回撤。"
          />
        </span>
        <strong className={kpiPnlClass(pnl)}>{signedAmountText(pnl)}</strong>
        <span className="kpi-note">
          {pnlPct === null ? MISSING : formatSignedPercent(pnlPct)} · 回撤{" "}
          {drawdownPct === null ? MISSING : `${drawdownPct.toFixed(2)}%`}
        </span>
      </div>
      <div className="kpi-tile kpi-tile--execute">
        <span className="kpi-label">
          <HelpTip
            label="可用现金"
            title={fieldExplanation("cash_available")}
          />
        </span>
        <strong>{formatAmount(finiteNumber(account.cash_available))}</strong>
        <span className="kpi-note">
          冻结 {formatAmount(finiteNumber(account.cash_reserved))}
        </span>
      </div>
      <div className="kpi-tile">
        <span className="kpi-label">
          <HelpTip
            label="风险预算"
            title={fieldExplanation("total_risk_budget")}
          />
        </span>
        <strong>
          {formatAmount(finiteNumber(account.used_risk_budget))} /{" "}
          {formatAmount(totalBudget)}
        </strong>
        <span className="kpi-note">
          已占用 / 总风险帽 · 单笔上限 {formatAmount(singleBudget)}
        </span>
      </div>
    </section>
  );
}

export function PaperPage() {
  const summaryQuery = useQuery(dashboardQueries.accountSummary());
  const lotsQuery = useQuery(dashboardQueries.accountLots());
  const transactionsQuery = useQuery(dashboardQueries.accountTransactions());
  const stopAdjustmentsQuery = useQuery(
    dashboardQueries.accountStopAdjustments({ account_id: PAPER_ACCOUNT_ID }),
  );
  const roundQuery = useQuery(dashboardQueries.accountPaperRound());

  const allLots = lotsQuery.data?.lots;
  const paperOpenLots = useMemo(
    () =>
      (allLots ?? []).filter(
        (lot) => lot.account_id === PAPER_ACCOUNT_ID && lot.status === "open",
      ),
    [allLots],
  );
  const symbols = useMemo(
    () => Array.from(new Set(paperOpenLots.map((lot) => lot.symbol))),
    [paperOpenLots],
  );
  const markQueries = useQueries({
    queries: symbols.map((symbol) => dashboardQueries.dailyBars(symbol)),
  });

  const refetchAll = () => {
    void summaryQuery.refetch();
    void lotsQuery.refetch();
    void transactionsQuery.refetch();
    void stopAdjustmentsQuery.refetch();
    void roundQuery.refetch();
    for (const mark of markQueries) void mark.refetch();
  };

  if (summaryQuery.isPending) {
    return <LoadingState label="正在读取模拟盘账户" />;
  }
  if (summaryQuery.isError) {
    return (
      <ErrorState
        error={summaryQuery.error}
        onRetry={() => void summaryQuery.refetch()}
      />
    );
  }
  const account = (summaryQuery.data?.accounts ?? []).find(
    (row) => row.account_id === PAPER_ACCOUNT_ID,
  );
  if (!account) return <Empty title="暂无模拟盘账户" />;

  const markBySymbol = new Map<string, number | null>();
  symbols.forEach((symbol, index) => {
    const bars = markQueries[index]?.data?.bars ?? [];
    const latest = bars[bars.length - 1];
    markBySymbol.set(symbol, finiteNumber(latest?.close));
  });
  const positionRows = paperOpenLots.map((lot) =>
    toPositionRow(lot, markBySymbol.get(lot.symbol) ?? null),
  );

  const paperTransactions = (transactionsQuery.data?.transactions ?? []).filter(
    (row) => row.account_id === PAPER_ACCOUNT_ID,
  );

  const artifact = asRecord(roundQuery.data?.artifact);
  const reconciliation = asRecord(artifact.reconciliation);
  const counts = asRecord(reconciliation.counts);
  const consistent = reconciliation.consistent === true;
  const fillRows: Record<string, unknown>[] = asRecords(artifact.fill_batches)
    .flatMap((batch) => asRecords(batch.fills))
    .map(
      (row, index): Record<string, unknown> => ({
        ...row,
        key: String(row.fill_id ?? row.order_id ?? `fill-${index}`),
      }),
    )
    .sort((a, b) =>
      String(b.executed_at ?? "").localeCompare(String(a.executed_at ?? "")),
    );
  const refusalRows = asRecords(reconciliation.refused).map((row, index) => ({
    ...row,
    key: String(row.order_id ?? `${String(row.symbol ?? "")}-${index}`),
  }));
  const roundCounts: Array<{ label: string; value: unknown }> = [
    { label: "可执行计划", value: counts.plans_actionable },
    { label: "委托", value: counts.orders },
    { label: "成交", value: counts.fills },
    { label: "拒绝", value: counts.refused },
    { label: "违规", value: counts.violations },
  ];

  return (
    <PageFrame
      title="模拟盘"
      subtitle={`快照 ${displayCell(account.snapshot_at)} · 版本 v${account.version ?? MISSING} · 对账 ${displayCell(account.reconciliation_status)}`}
      action={
        <div className="page-actions">
          <Button type="tertiary" onClick={refetchAll}>
            重新读取
          </Button>
        </div>
      }
    >
      <div className="page-stack terminal-page">
        <AccountSection account={account} />

        <Card
          className="terminal-card"
          size="small"
          title={
            <div className="card-title-row">
              <span>当前持仓</span>
              <span className="card-count">{positionRows.length}</span>
            </div>
          }
        >
          <section aria-label="当前持仓">
            {lotsQuery.isError ? (
              <ErrorState
                error={lotsQuery.error}
                onRetry={() => void lotsQuery.refetch()}
              />
            ) : positionRows.length ? (
              <ScrollableTable
                size="small"
                rowKey="key"
                dataSource={positionRows}
                pagination={{ pageSize: 10, hideOnSinglePage: true }}
                loading={lotsQuery.isPending}
                scroll={{ x: "max-content" }}
                columns={POSITION_COLUMNS}
              />
            ) : (
              <Empty description="当前无持仓" />
            )}
          </section>
        </Card>

        <div className="paper-mid-grid">
          <PaperCalendar />

          <Card className="terminal-card" size="small" title="最近一轮撮合">
            <section aria-label="最近一轮撮合">
              {roundQuery.isPending ? (
                <Typography.Text type="tertiary">加载中…</Typography.Text>
              ) : roundQuery.isError ? (
                isNotFound(roundQuery.error) ? (
                  <Empty description="暂无撮合记录" />
                ) : (
                  <ErrorState
                    error={roundQuery.error}
                    onRetry={() => void roundQuery.refetch()}
                  />
                )
              ) : (
                <>
                  <div className="paper-round-head">
                    <strong>{roundQuery.data?.date ?? MISSING}</strong>
                    <Tag color={consistent ? "green" : "red"}>
                      {consistent ? "对账一致" : "对账存在差异"}
                    </Tag>
                    {roundCounts.map((item) => (
                      <span className="paper-round-count" key={item.label}>
                        <span>{item.label}</span>
                        <strong>{countText(item.value)}</strong>
                      </span>
                    ))}
                  </div>
                  <section aria-label="本轮成交">
                    <span className="paper-round-subhead">本轮成交</span>
                    {fillRows.length ? (
                      <ScrollableTable
                        size="small"
                        rowKey="key"
                        dataSource={fillRows}
                        pagination={{ pageSize: 6, hideOnSinglePage: true }}
                        scroll={{ x: "max-content" }}
                        columns={FILL_COLUMNS}
                      />
                    ) : (
                      <Empty description="本轮无成交" />
                    )}
                  </section>
                  <section aria-label="被拒委托">
                    <span className="paper-round-subhead">被拒委托</span>
                    {refusalRows.length ? (
                      <ScrollableTable
                        size="small"
                        rowKey="key"
                        dataSource={refusalRows}
                        pagination={{ pageSize: 6, hideOnSinglePage: true }}
                        scroll={{ x: "max-content" }}
                        columns={REFUSAL_COLUMNS}
                      />
                    ) : (
                      <Empty description="本轮无被拒委托" />
                    )}
                  </section>
                </>
              )}
            </section>
          </Card>
        </div>

        <div className="paper-lower-grid">
          <Card className="terminal-card" size="small" title="成交记录">
            <section aria-label="成交记录">
              {transactionsQuery.isError ? (
                <ErrorState
                  error={transactionsQuery.error}
                  onRetry={() => void transactionsQuery.refetch()}
                />
              ) : paperTransactions.length ? (
                <ScrollableTable
                  size="small"
                  rowKey="transaction_id"
                  dataSource={paperTransactions}
                  pagination={{ pageSize: 8, hideOnSinglePage: true }}
                  loading={transactionsQuery.isPending}
                  scroll={{ x: "max-content" }}
                  columns={TRANSACTION_COLUMNS}
                />
              ) : (
                <Empty description="暂无成交记录" />
              )}
            </section>
          </Card>

          <Card className="terminal-card" size="small" title="止损线轨迹">
            <section aria-label="止损线轨迹">
              {stopAdjustmentsQuery.isError ? (
                <ErrorState
                  error={stopAdjustmentsQuery.error}
                  onRetry={() => void stopAdjustmentsQuery.refetch()}
                />
              ) : (stopAdjustmentsQuery.data?.adjustments ?? []).length ? (
                <ScrollableTable
                  size="small"
                  rowKey="adjustment_id"
                  dataSource={stopAdjustmentsQuery.data?.adjustments ?? []}
                  pagination={{ pageSize: 8, hideOnSinglePage: true }}
                  loading={stopAdjustmentsQuery.isPending}
                  scroll={{ x: "max-content" }}
                  columns={STOP_ADJUSTMENT_COLUMNS}
                />
              ) : (
                <Empty description="暂无止损线调整记录" />
              )}
            </section>
          </Card>
        </div>
      </div>
    </PageFrame>
  );
}
