import { useQuery } from "@tanstack/react-query";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import { DashboardApiError } from "../api/client";
import type {
  AnomaliesResponse,
  EventGatesResponse,
  MfeMaeResponse,
  MlObservationResponse,
  MlReadinessResponse,
  RotationRankingResponse,
  StopBaselineReplayResponse,
  WalkForwardResponse,
} from "../api/models";
import { dashboardQueries } from "../api/queries";
import { EChartsLine } from "../components/EChartsLine";
import { SymbolCode } from "../components/SymbolCode";
import {
  displayCell,
  displayList,
  formatDate,
  labelOf,
  mlModelStatusLabel,
} from "../display";
import { fieldExplanation } from "../display/labels";
import {
  Alert,
  Card,
  HelpTip,
  Select,
  Space,
  Tabs,
  Tag,
  Typography,
} from "../ui";
import { PageFrame, ScrollableTable } from "./shared";

// 批次 59（UI 优化批次 C）：策略族研究可视化。
// 纪律：全部数值直显后端透传的冻结工件/聚合值，前端零计算、缺失显 "—"、
// 不填补、不推断（TODO:785/798）。

function fmt(value: number | null | undefined, suffix = ""): string {
  if (typeof value !== "number" || !Number.isFinite(value)) return "—";
  return `${value.toFixed(2)}${suffix}`;
}

function ErrorState({ error }: { error: unknown }) {
  const message =
    error instanceof DashboardApiError ? error.message : "请求失败";
  return (
    <Alert
      type="warning"
      showIcon
      message="暂无工件"
      description={message}
      data-testid="research-error-state"
    />
  );
}

function Loading() {
  return (
    <div className="research-loading">
      <Typography.Text type="secondary">加载中…</Typography.Text>
    </div>
  );
}

// 颜色键必须落在 ui.tsx Tag shim 的 TAG_STYLES 内（axe 对比度门槛）。
const STATUS_TAG_COLOR: Record<string, string> = {
  complete: "green",
  partial: "orange",
  insufficient: "red",
  ok: "green",
  stale: "orange",
  unknown: "grey",
  lead: "red",
  middle: "orange",
  lag: "grey",
};

function StatusTag({ value }: { value: string | null | undefined }) {
  if (!value) return <span>—</span>;
  return <Tag color={STATUS_TAG_COLOR[value] ?? "grey"}>{labelOf(value)}</Tag>;
}

// --------------------------------------------------------------------------- //
// 因子截面
// --------------------------------------------------------------------------- //

function FactorRankingPane() {
  const [sortFactor, setSortFactor] = useState<string>("momentum_20d");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("desc");
  const query = useQuery(
    dashboardQueries.researchFactorRanking({
      top: 50,
      sort: `${sortFactor}:${sortDirection}`,
    }),
  );

  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data = query.data;

  const factorNames = data.factor_names ?? [];
  const rows = (data.rows ?? []).map((row, index) => ({
    ...row,
    key: `${row.thscode}-${index}`,
  }));

  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: "代码",
      dataIndex: "thscode",
      render: (value) => (
        <SymbolCode code={typeof value === "string" ? value : ""} />
      ),
    },
    {
      title: `${labelOf(sortFactor)} 值`,
      dataIndex: ["factor_values", sortFactor],
      render: (value: number | null | undefined) => fmt(value),
    },
    {
      title: `${labelOf(sortFactor)} 百分位`,
      dataIndex: ["factor_percentiles", sortFactor],
      render: (value: number | null | undefined) => fmt(value),
    },
    {
      title: "证据状态",
      dataIndex: "evidence_status",
      render: (value: string | null | undefined) => <StatusTag value={value} />,
    },
  ];

  return (
    <Card className="terminal-card">
      <section aria-label="因子截面" data-testid="research-factor-pane">
        <Space className="research-gap-12" wrap>
          <Select
            aria-label="排序因子"
            value={sortFactor}
            className="research-select-wide"
            onChange={setSortFactor}
            options={factorNames.map((name) => ({
              value: name,
              label: labelOf(name),
            }))}
          />
          <Select
            aria-label="排序方向"
            value={sortDirection}
            className="research-select-narrow"
            onChange={(value) =>
              setSortDirection(value === "asc" ? "asc" : "desc")
            }
            options={[
              { value: "desc", label: "降序" },
              { value: "asc", label: "升序" },
            ]}
          />
        </Space>
        <Typography.Paragraph type="secondary" className="research-gap-8">
          共 {data.total_rows ?? 0} 行，返回 {data.returned_rows ?? 0} 行
          {data.truncated ? "（已截断）" : ""}
          {data.rejected_counts && Object.keys(data.rejected_counts).length > 0
            ? `；剔除：${Object.entries(data.rejected_counts)
                .map(([reason, count]) => `${labelOf(reason)} ${count}`)
                .join("、")}`
            : ""}
        </Typography.Paragraph>
        {data.fundamentals_asof_note ? (
          <Typography.Paragraph type="secondary" className="research-gap-8">
            {data.fundamentals_asof_note}
          </Typography.Paragraph>
        ) : null}
        <ScrollableTable
          size="small"
          scroll={{ x: "max-content" }}
          columns={columns}
          dataSource={rows}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
        />
      </section>
    </Card>
  );
}

// --------------------------------------------------------------------------- //
// 行业轮动
// --------------------------------------------------------------------------- //

function RotationPane() {
  const query = useQuery(
    dashboardQueries.researchRotationRanking({ top: 100 }),
  );

  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: RotationRankingResponse = query.data;
  const replay = data.replay ?? null;
  // 分层计数 = 后端 tier_counts 透传（前端零计算纪律，不自算）。
  const tierCounts: Record<string, number> = data.tier_counts ?? {};
  // 只画传入点（过滤非法形状，不算曲线）；react-query data 引用稳定，
  // EChartsLine 的 effect 不会因无关 re-render 反复重建。
  const curve = (replay?.equity_curve ?? []).filter(
    (point): point is [string, number] =>
      Array.isArray(point) &&
      typeof point[0] === "string" &&
      typeof point[1] === "number" &&
      Number.isFinite(point[1]),
  );
  const rows = (data.rows ?? []).map((row, index) => ({
    ...row,
    key: `${row.thscode}-${index}`,
  }));

  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: "排名",
      dataIndex: "rank",
      render: (value) => displayCell(value),
    },
    {
      title: "指数",
      dataIndex: "thscode",
      render: (value) => displayCell(value),
    },
    {
      title: "名称",
      dataIndex: "name",
      render: (value) => displayCell(value),
    },
    {
      title: "分层",
      dataIndex: "tier",
      render: (value: string) => <StatusTag value={value} />,
    },
  ];

  return (
    <Card className="terminal-card">
      <section aria-label="行业轮动" data-testid="research-rotation-pane">
        {data.scope_note ? (
          <Alert
            type="info"
            showIcon
            message="研究定位说明（行业指数仅作观测锚点，不可直接交易）"
            description={data.scope_note}
            className="research-gap-12"
          />
        ) : null}
        {data.composite_score === null || data.composite_score === undefined ? (
          <Typography.Paragraph type="secondary" className="research-gap-8">
            composite_score = None（设计上不合成单一总分，避免掩盖分维度差异）
          </Typography.Paragraph>
        ) : null}
        <Space className="research-gap-12" wrap>
          {Object.entries(tierCounts).map(([tier, count]) => (
            <Tag key={tier} color={STATUS_TAG_COLOR[tier] ?? "grey"}>
              {labelOf(tier)} × {count}
            </Tag>
          ))}
        </Space>
        {replay && curve.length > 1 ? (
          <>
            <Typography.Title level={5} className="research-gap-8">
              轮动回放资金曲线
            </Typography.Title>
            <div className="research-metric-strip research-gap-12">
              <div className="research-metric-item">
                <span>累计收益</span>
                <strong>
                  {fmt(
                    replay.total_return == null
                      ? null
                      : replay.total_return * 100,
                    "%",
                  )}
                </strong>
              </div>
              <div className="research-metric-item">
                <span>最大回撤</span>
                <strong>
                  {fmt(
                    replay.max_drawdown == null
                      ? null
                      : replay.max_drawdown * 100,
                    "%",
                  )}
                </strong>
              </div>
              <div className="research-metric-item">
                <span>调仓次数</span>
                <strong>{replay.rebalance_count ?? "—"} 次</strong>
              </div>
              <div className="research-metric-item">
                <span>换手</span>
                <strong>{fmt(replay.turnover)}</strong>
              </div>
              <div className="research-metric-item">
                <span>成交笔数</span>
                <strong>{replay.trade_count ?? "—"} 笔</strong>
              </div>
              {replay.equity_curve_sampled ? (
                <div className="research-metric-item">
                  <span>采样</span>
                  <strong>
                    {replay.equity_curve_total_points ?? "—"} 点 →{" "}
                    {curve.length} 点
                  </strong>
                </div>
              ) : null}
            </div>
            <EChartsLine
              points={curve}
              ariaLabel="轮动回放资金曲线（冻结回放数值透传）"
            />
          </>
        ) : null}
        <ScrollableTable
          size="small"
          className="research-gap-top-12"
          scroll={{ x: "max-content" }}
          columns={columns}
          dataSource={rows}
          pagination={{ pageSize: 20, hideOnSinglePage: true }}
        />
      </section>
    </Card>
  );
}

// --------------------------------------------------------------------------- //
// 回放与复盘
// --------------------------------------------------------------------------- //

function StopBaselineBlock() {
  const query = useQuery(dashboardQueries.researchStopBaselineReplay());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: StopBaselineReplayResponse = query.data;
  const rows = (data.baselines ?? []).map((row) => ({ ...row, key: row.key }));
  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: "基线",
      dataIndex: "key",
      render: (value) => displayCell(value),
    },
    {
      title: "笔数",
      dataIndex: "positions",
      render: (value) => displayCell(value),
    },
    {
      title: "净收益",
      dataIndex: "net_pnl",
      render: (value: number | null | undefined) => fmt(value),
    },
    {
      title: (
        <HelpTip
          label="错误退出率"
          title={fieldExplanation("wrong_exit_fraction")}
        />
      ),
      dataIndex: "wrong_exit_fraction",
      render: (value: number | null | undefined) =>
        value === null || value === undefined ? "—" : fmt(value * 100, "%"),
    },
    {
      title: (
        <HelpTip
          label="过早卖出率"
          title={fieldExplanation("sold_too_early_fraction")}
        />
      ),
      dataIndex: "sold_too_early_fraction",
      render: (value: number | null | undefined) =>
        value === null || value === undefined ? "—" : fmt(value * 100, "%"),
    },
  ];
  return (
    <Card
      size="small"
      title={`止损五基线回放（${data.experiment_id ?? "—"}，${data.entries_replayed ?? "—"} 笔）`}
    >
      <ScrollableTable
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={false}
      />
    </Card>
  );
}

function WalkForwardBlock() {
  const query = useQuery(dashboardQueries.researchWalkForward());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: WalkForwardResponse = query.data;
  const rows = (data.segments ?? []).map((row, index) => ({
    ...row,
    key: `${row.label ?? "seg"}-${index}`,
  }));
  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: "分段",
      dataIndex: "label",
      render: (value) => displayCell(value),
    },
    {
      title: "区间",
      render: (_, row) =>
        `${row.start ? formatDate(row.start) : "—"} ~ ${row.end ? formatDate(row.end) : "—"}`,
    },
    {
      title: "成交",
      dataIndex: "trade_count",
      render: (value) => displayCell(value),
    },
    {
      title: "收益%",
      dataIndex: "total_return_pct",
      render: (value: number | null | undefined) => fmt(value),
    },
    {
      title: "最大回撤%",
      dataIndex: "max_drawdown_pct",
      render: (value: number | null | undefined) => fmt(value),
    },
    {
      title: "胜率%",
      dataIndex: "win_rate_pct",
      render: (value: number | null | undefined) => fmt(value),
    },
    {
      title: (
        <HelpTip label="盈亏比" title={fieldExplanation("profit_factor")} />
      ),
      dataIndex: "profit_factor",
      render: (value: number | null | undefined) => fmt(value),
    },
  ];
  return (
    <Card
      size="small"
      title={`Walk-forward 分段回测（${data.strategy ? labelOf(data.strategy) : "—"} ${data.strategy_version ?? ""}）`}
    >
      <ScrollableTable
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={false}
      />
    </Card>
  );
}

function MfeMaeBlock() {
  const query = useQuery(dashboardQueries.reviewMfeMae());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: MfeMaeResponse = query.data;
  const rows = data.groups.map((row) => ({ ...row, key: row.classification }));
  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: "信号分类",
      dataIndex: "classification",
      render: (value) => displayCell(value),
    },
    {
      title: "信号数",
      dataIndex: "signal_count",
      render: (value) => displayCell(value),
    },
    {
      title: <HelpTip label="MFE 均值" title={fieldExplanation("mfe_mean")} />,
      dataIndex: "mfe_mean",
      render: (value: number | null | undefined) => fmt(value, "%"),
    },
    {
      title: <HelpTip label="MAE 均值" title={fieldExplanation("mae_mean")} />,
      dataIndex: "mae_mean",
      render: (value: number | null | undefined) => fmt(value, "%"),
    },
    {
      title: "结果样本",
      dataIndex: "outcome_samples",
      render: (value) => displayCell(value),
    },
    {
      title: "胜率",
      dataIndex: "win_rate_pct",
      render: (value: number | null | undefined) => fmt(value, "%"),
    },
    {
      title: "次日开盘跳空均值",
      dataIndex: "gap_mean",
      render: (value: number | null | undefined) => fmt(value, "%"),
    },
    {
      title: "不完整窗口",
      dataIndex: "incomplete_window_count",
      render: (value) => displayCell(value),
    },
  ];
  return (
    <Card
      size="small"
      title={`复盘聚合 MFE/MAE（${data.artifact_count} 工件 / ${data.signal_count} 信号）`}
    >
      <Typography.Paragraph type="secondary">
        跳过：
        {Object.entries(data.skipped_counts)
          .map(([reason, count]) => `${labelOf(reason)} ${count}`)
          .join("、") || "无"}
        　判定分布：
        {Object.entries(data.review_result_dist)
          .map(([result, count]) => `${labelOf(result)} ${count}`)
          .join("、") || "无"}
      </Typography.Paragraph>
      <ScrollableTable
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={false}
      />
    </Card>
  );
}

function AnomaliesBlock() {
  const query = useQuery(dashboardQueries.reviewAnomalies());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: AnomaliesResponse = query.data;
  const artifact = data.artifact as {
    anomaly?: { anomalies?: unknown[]; summary?: Record<string, unknown> };
    reports_scanned?: number;
  };
  const anomalyCount = artifact?.anomaly?.anomalies?.length ?? 0;
  return (
    <Card
      className="terminal-card"
      size="small"
      title={`状态异常波动扫描（P2-7，${formatDate(data.date)}）`}
    >
      <Typography.Paragraph type="secondary">
        扫描报告 {artifact?.reports_scanned ?? "—"} 份，异常 {anomalyCount} 条
      </Typography.Paragraph>
    </Card>
  );
}

function ReplayPane() {
  return (
    <section
      aria-label="回放与复盘"
      data-testid="research-replay-pane"
      className="page-stack"
    >
      <MfeMaeBlock />
      <StopBaselineBlock />
      <WalkForwardBlock />
      <AnomaliesBlock />
    </section>
  );
}

// --------------------------------------------------------------------------- //
// 事件日内
// --------------------------------------------------------------------------- //

function boardDistributionText(distribution?: Record<string, number>): string {
  const entries = Object.entries(distribution ?? {}).sort(([left], [right]) => {
    if (left === "unknown") return 1;
    if (right === "unknown") return -1;
    return Number(left) - Number(right);
  });
  if (!entries.length) return "—";
  return entries
    .map(
      ([board, count]) =>
        `${board === "unknown" ? "未知板" : `${board}板`} × ${count}`,
    )
    .join(" · ");
}

function EventGatesPane() {
  const query = useQuery(dashboardQueries.researchEventGates());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: EventGatesResponse = query.data;
  // task_gate_status 是单一门对象（status/missing_artifact_note/tasks），
  // 不是 per-gate map——按后端 EventTaskGateStatus 形状渲染。
  const gateStatus = data.task_gate_status ?? null;
  const gateTaskCount = Array.isArray(gateStatus?.tasks)
    ? gateStatus.tasks.length
    : null;
  const artifact = data.gate_status ?? null;
  const auction = artifact?.auction_progress ?? null;
  const limitUp = artifact?.limit_up_observation ?? null;
  const rows = (data.capabilities ?? []).map((row, index) => ({
    ...row,
    key: `${row.id}-${index}`,
  }));
  const columns: ColumnsType<(typeof rows)[number]> = [
    {
      title: "能力 ID",
      dataIndex: "id",
      render: (value) => displayCell(value),
    },
    {
      title: "命令",
      dataIndex: "command",
      render: (value) => displayCell(value),
    },
    {
      title: "窗口",
      dataIndex: "window",
      render: (value) => displayCell(value),
    },
    {
      title: "分页",
      dataIndex: "paging",
      render: (value) => displayCell(value),
    },
  ];
  const capabilityTitle = `数据源能力清单（${data.capability_count ?? rows.length} 条）`;
  const capabilityTable = (
    <ScrollableTable
      size="small"
      scroll={{ x: "max-content" }}
      columns={columns}
      dataSource={rows}
      pagination={{ pageSize: 20, hideOnSinglePage: true }}
    />
  );
  return (
    <Card className="terminal-card" size="small">
      <section aria-label="事件日内门状态" data-testid="research-event-pane">
        {artifact ? (
          <>
            <div className="research-metric-strip research-gap-12">
              <div className="research-metric-item">
                <span>工件日期</span>
                <strong>{formatDate(artifact.as_of_date)}</strong>
              </div>
              <div className="research-metric-item">
                <span>任务门状态</span>
                <Tag color="grey">
                  {labelOf(gateStatus?.status ?? "unknown")}
                </Tag>
              </div>
              <div className="research-metric-item">
                <span>Task 0 判定</span>
                <Tag color="blue">
                  {artifact.task0?.decision
                    ? labelOf(artifact.task0.decision)
                    : "—"}
                </Tag>
              </div>
              <div className="research-metric-item">
                <span>竞价攒样</span>
                <strong>
                  {auction
                    ? `${auction.accumulated_days} / ${auction.required_days ?? "—"} 交易日`
                    : "—"}
                </strong>
              </div>
            </div>
            {auction ? (
              <div className="research-metric-strip research-gap-12">
                <div className="research-metric-item">
                  <span>已攒日期</span>
                  <strong>
                    {auction.first_date ? formatDate(auction.first_date) : "—"}{" "}
                    ~ {auction.last_date ? formatDate(auction.last_date) : "—"}
                  </strong>
                </div>
                <div className="research-metric-item">
                  <span>距时间门</span>
                  <strong>
                    {auction.remaining_days == null
                      ? "—"
                      : `${auction.remaining_days} 个交易日`}
                  </strong>
                </div>
                <div className="research-metric-item">
                  <span>当日覆盖率</span>
                  <strong>
                    {fmt(
                      auction.coverage_ratio == null
                        ? null
                        : auction.coverage_ratio * 100,
                      "%",
                    )}
                  </strong>
                </div>
                <div className="research-metric-item">
                  <span>竞价价空值率</span>
                  <strong>
                    {fmt(
                      auction.null_rates?.auction_price == null
                        ? null
                        : auction.null_rates.auction_price * 100,
                      "%",
                    )}
                  </strong>
                </div>
              </div>
            ) : null}
            {limitUp ? (
              <>
                <Typography.Title level={5} className="research-gap-8">
                  当日涨停观测
                </Typography.Title>
                <div className="research-metric-strip research-gap-12">
                  <div className="research-metric-item">
                    <span>涨停家数</span>
                    <strong>{limitUp.limit_up_count} 家</strong>
                  </div>
                  <div className="research-metric-item">
                    <span>连板分布</span>
                    <strong>
                      {boardDistributionText(
                        limitUp.consecutive_board_distribution,
                      )}
                    </strong>
                  </div>
                </div>
              </>
            ) : null}
            <details className="tech-meta-details research-gap-12">
              <summary>{capabilityTitle}</summary>
              {capabilityTable}
            </details>
          </>
        ) : (
          <>
            <Alert
              type="warning"
              showIcon
              message="事件日内族没有日更工件落盘"
              description={data.note ?? undefined}
              className="research-gap-12"
            />
            <div className="research-metric-strip research-gap-12">
              <div className="research-metric-item">
                <span>任务门状态</span>
                <Tag color="grey">
                  {labelOf(gateStatus?.status ?? "unknown")}
                </Tag>
              </div>
              <div className="research-metric-item">
                <span>门控范围</span>
                <strong>任务 0 硬门 + 任务 1-6 时间门</strong>
              </div>
              {gateTaskCount !== null ? (
                <div className="research-metric-item">
                  <span>已登记任务</span>
                  <strong>{gateTaskCount} 条</strong>
                </div>
              ) : null}
            </div>
            {gateStatus?.missing_artifact_note ? (
              <Typography.Paragraph
                type="secondary"
                className="research-gap-12"
              >
                {gateStatus.missing_artifact_note}
              </Typography.Paragraph>
            ) : null}
            <Typography.Title level={5} className="research-gap-8">
              {capabilityTitle}
            </Typography.Title>
            {capabilityTable}
          </>
        )}
      </section>
    </Card>
  );
}

// --------------------------------------------------------------------------- //
// ML 观察期
// --------------------------------------------------------------------------- //

// 置顶声明由观察期定位 + 冻结工件的判别力事实共同驱动：模型处于观察期、
// 不参与任何决策；判别力审查结论只作为研究事实陈列，不再渲染成系统报错。
// 工件会换（批次 41 → 50 时 ready / AUC / 失败项都变过），缺字段一律
// fail-closed 走 unknown，不推断「可用 / 不可用」。

// 数值原样直显（不加 toFixed：lift 量级 1e-4 会被压成 -0.00 而失真）。
function shown(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value)
    ? String(value)
    : "—";
}

function mlObservationDescription(data: MlReadinessResponse): string {
  const discrimination = data.discrimination ?? null;
  const parts = [
    "模型每个交易日收盘后给策略候选打分并写入影子账本、逐日回填 T+1/3/5/10 前向收益；v2 决策链不读取账本，不参与选股、仓位与执行。",
  ];
  if (data.ready !== true) {
    parts.push(
      `启用门未过项：${(data.failed_gates ?? []).map(labelOf).join("、") || "—"}。`,
    );
  }
  if (!discrimination || discrimination.passed == null) {
    parts.push("判别力审查状态未知（工件缺字段）。");
  } else if (discrimination.passed === false) {
    parts.push(
      `判别力审查未过（未过项：${(discrimination.failed_checks ?? []).map(labelOf).join("、") || "—"}；` +
        `AUC 均值 ${shown(discrimination.auc_mean)}（门限 ${shown(discrimination.auc_min)}）；` +
        `头部分位提升均值 ${shown(discrimination.lift_mean)}（门限 > ${shown(discrimination.lift_min)}）；` +
        `判定 ${discrimination.verdict ? labelOf(discrimination.verdict) : "—"}）。这是把它定位于观察期的研究结论。`,
    );
  } else {
    parts.push(
      "判别力审查已过，仍维持观察期；是否放行由策略注册表生命周期决定，本页不作推断。",
    );
  }
  return parts.join("");
}

function MlObservationProgress() {
  const query = useQuery(dashboardQueries.researchMlObservation());
  if (query.isPending) return <Loading />;
  if (query.isError) {
    return (
      <Alert
        type="warning"
        showIcon
        message="观察账本不可读"
        description={
          query.error instanceof DashboardApiError
            ? query.error.message
            : "请求失败"
        }
        data-testid="research-ml-observation-error"
      />
    );
  }
  const data: MlObservationResponse = query.data;
  if (!data.available || data.candidate_rows === 0) {
    return (
      <section aria-label="观察期进度" data-testid="research-ml-observation">
        <Typography.Title level={5} className="research-gap-8">
          观察期进度
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          尚无观察记录：首个 close 轮（17:30）后开始写入当日候选、打分与 T+N
          前向收益。
        </Typography.Paragraph>
      </section>
    );
  }
  const thresholdLabel = data.thresholds_met
    ? "样本门槛已达 · 待重新评估"
    : "样本累积中";
  return (
    <section
      aria-label="观察期进度"
      data-testid="research-ml-observation"
      className="research-gap-12"
    >
      <div className="ml-observation-head">
        <Typography.Title level={5} className="research-gap-8">
          观察期进度
        </Typography.Title>
        <Tag color={data.thresholds_met ? "blue" : "grey"}>
          {thresholdLabel}
        </Tag>
      </div>
      <div className="research-metric-strip research-gap-12">
        <div className="research-metric-item">
          <span>候选样本</span>
          <strong>
            {data.candidate_rows} / {data.thresholds.candidate_rows}
          </strong>
        </div>
        <div className="research-metric-item">
          <span>覆盖交易日</span>
          <strong>
            {data.trade_days} / {data.thresholds.trade_days}
          </strong>
        </div>
        <div className="research-metric-item">
          <span>覆盖市场状态</span>
          <strong>
            {data.regimes} / {data.thresholds.regimes}
          </strong>
        </div>
        <div className="research-metric-item">
          <span>已打分</span>
          <strong>{data.scored_rows}</strong>
        </div>
        <div className="research-metric-item">
          <span>待回填</span>
          <strong>{data.pending_outcome_rows}</strong>
        </div>
        <div className="research-metric-item">
          <span>可执行 / 被拦</span>
          <strong>
            {data.executable_rows} / {data.blocked_rows}
          </strong>
        </div>
        <div className="research-metric-item">
          <span>观察区间</span>
          <strong>
            {data.first_trade_date ? formatDate(data.first_trade_date) : "—"} ~{" "}
            {data.last_trade_date ? formatDate(data.last_trade_date) : "—"}
          </strong>
        </div>
        <div className="research-metric-item">
          <span>模型版本</span>
          <strong>{data.model_version ?? "—"}</strong>
        </div>
      </div>
      <Typography.Paragraph type="secondary">
        达门槛不自动转拦截：需重新评估通过后才可能进入影子拦截；观察期模型没有决策权。
      </Typography.Paragraph>
    </section>
  );
}

function describeMlTarget(
  labelDef: Record<string, unknown> | undefined,
): string | null {
  if (!labelDef) return null;
  const horizon =
    typeof labelDef.horizon_days === "number" ? labelDef.horizon_days : null;
  const threshold =
    typeof labelDef.threshold === "number" ? labelDef.threshold : null;
  if (horizon !== null && threshold !== null) {
    return `预测股票未来 ${horizon} 个交易日涨幅能否超过 ${(threshold * 100).toFixed(2)}%`;
  }
  if (typeof labelDef.target === "string" && labelDef.target.trim()) {
    return labelDef.target.trim();
  }
  return null;
}

function formatSignedRaw(value: number): string {
  if (!Number.isFinite(value)) return "—";
  return value > 0 ? `+${value}` : String(value);
}

function MlReadinessPane() {
  const query = useQuery(dashboardQueries.researchMlReadiness());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: MlReadinessResponse = query.data;
  const discrimination = data.discrimination ?? null;
  const failedChecks = new Set(discrimination?.failed_checks ?? []);
  const targetText = describeMlTarget(data.label_definition);
  const aucPassed =
    discrimination?.auc_mean != null &&
    !failedChecks.has("auc_mean") &&
    !failedChecks.has("auc");
  const liftPassed =
    discrimination?.lift_mean != null && !failedChecks.has("top_quantile_lift");
  const headline =
    data.ready !== true || discrimination?.passed === false
      ? "模型排序能力未达可扣费正超额，只做观察与样本记录，不参与任何决策。"
      : discrimination?.passed === true
        ? "离线判别力审查已过，但仍处于观察期：只记录打分与样本，不参与任何决策。"
        : "判别力审查字段缺失，按保守口径维持观察期：只记录打分与样本，不参与任何决策。";
  const folds = (data.folds ?? []).map((row, index) => ({
    ...row,
    key: `fold-${row.fold ?? index}`,
  }));
  const foldColumns: ColumnsType<(typeof folds)[number]> = [
    { title: "折", dataIndex: "fold", render: (value) => displayCell(value) },
    {
      title: "训练区间",
      render: (_, row) =>
        `${row.train_start ? formatDate(row.train_start) : "—"} ~ ${row.train_end ? formatDate(row.train_end) : "—"}`,
    },
    {
      title: "测试区间",
      render: (_, row) =>
        `${row.test_start ? formatDate(row.test_start) : "—"} ~ ${row.test_end ? formatDate(row.test_end) : "—"}`,
    },
    {
      title: "训练样本",
      dataIndex: "n_train",
      render: (value) => displayCell(value),
    },
    {
      title: "测试样本",
      dataIndex: "n_test",
      render: (value) => displayCell(value),
    },
  ];
  return (
    <Card className="terminal-card" size="small">
      <section aria-label="ML 观察期" data-testid="research-ml-pane">
        <Alert
          type="info"
          showIcon
          message="ML 观察期 · 不参与任何决策"
          description={mlObservationDescription(data)}
          data-testid="research-ml-alert"
          className="research-gap-12"
        />
        <div className="research-gap-12">
          <MlObservationProgress />
        </div>
        <section
          className="ml-plain-summary research-gap-12"
          aria-label="判别力研究结论"
        >
          <div className="ml-plain-summary-head">
            <strong>判别力研究结论</strong>
            {targetText ? (
              <span className="ml-plain-target">实验目标：{targetText}</span>
            ) : null}
          </div>
          <p className="ml-plain-lead">{headline}</p>
          {discrimination ? (
            <div className="ml-check-grid">
              <div className="ml-check-card">
                <div className="ml-check-card-head">
                  <span>整体排序能力（AUC 均值）</span>
                  <Tag color={aucPassed ? "green" : "grey"}>
                    {aucPassed ? "已过门" : "未过门"}
                  </Tag>
                </div>
                <div className="ml-check-card-value">
                  <strong>{shown(discrimination.auc_mean)}</strong>
                  <span>
                    门限 ≥ {shown(discrimination.auc_min)}（0.50 为随机猜）
                  </span>
                </div>
                {discrimination.aucs?.length ? (
                  <small>
                    各测试期：{discrimination.aucs.map(String).join(" / ")}
                  </small>
                ) : null}
              </div>
              <div className="ml-check-card">
                <div className="ml-check-card-head">
                  <span>头部分位超额收益（尖子生提升）</span>
                  <Tag color={liftPassed ? "green" : "grey"}>
                    {liftPassed ? "已过门" : "未达正超额"}
                  </Tag>
                </div>
                <div className="ml-check-card-value">
                  <strong>{shown(discrimination.lift_mean)}</strong>
                  <span>门限 &gt; {shown(discrimination.lift_min)}</span>
                </div>
                <small>
                  {discrimination.top_quantile_lift?.length
                    ? `各测试期：${discrimination.top_quantile_lift.map(formatSignedRaw).join(" / ")} · `
                    : ""}
                  {liftPassed
                    ? "打分最高的前排标的整体跑赢平均水平。"
                    : "打分最高的前排标的未能稳定跑赢市场均值，这是把模型定位于观察期的依据。"}
                </small>
              </div>
            </div>
          ) : null}
        </section>
        <div className="research-metric-strip research-gap-12">
          <div className="research-metric-item">
            <span>评估截至</span>
            <strong>
              {data.as_of_date ? formatDate(data.as_of_date) : "—"}
            </strong>
          </div>
          <div className="research-metric-item">
            <span>模型状态</span>
            <div className="ml-status-stack">
              <Tag color="blue">
                {data.model_status
                  ? mlModelStatusLabel(data.model_status)
                  : "—"}
              </Tag>
              {data.model_status ? (
                <details className="tech-meta-details tech-meta-inline">
                  <summary>原文</summary>
                  <code>{data.model_status}</code>
                </details>
              ) : null}
            </div>
          </div>
          <div className="research-metric-item">
            <span>就绪</span>
            <strong>{displayCell(data.ready)}</strong>
          </div>
          <div className="research-metric-item">
            <span>
              <HelpTip label="AUC 均值" title={fieldExplanation("auc_mean")} />
            </span>
            <strong>{fmt(discrimination?.auc_mean ?? null)}</strong>
          </div>
          <div className="research-metric-item">
            <span>
              <HelpTip
                label="AUC 门限"
                title="判别力考核要求达到的最低 AUC 线；0.50 相当于随机抛硬币。"
              />
            </span>
            <strong>{fmt(discrimination?.auc_min ?? null)}</strong>
          </div>
          <div className="research-metric-item">
            <span>
              <HelpTip
                label="头部分位提升"
                title={fieldExplanation("top_quantile_lift")}
              />
            </span>
            <strong>{shown(discrimination?.lift_mean)}</strong>
          </div>
          <div className="research-metric-item">
            <span>判定</span>
            <strong>
              {discrimination?.verdict ? labelOf(discrimination.verdict) : "—"}
            </strong>
          </div>
        </div>
        {data.failed_gates && data.failed_gates.length > 0 ? (
          <Typography.Paragraph type="secondary" className="research-gap-12">
            未过门：{displayList(data.failed_gates)}
          </Typography.Paragraph>
        ) : null}
        <Typography.Title level={5} className="research-gap-8">
          交叉验证时间窗口（隔离防泄露）
        </Typography.Title>
        <ScrollableTable
          size="small"
          scroll={{ x: "max-content" }}
          columns={foldColumns}
          dataSource={folds}
          pagination={false}
        />
      </section>
    </Card>
  );
}

// --------------------------------------------------------------------------- //

export function ResearchPage() {
  const [activeKey, setActiveKey] = useState("factors");
  return (
    <PageFrame
      title="策略族研究"
      subtitle="展示因子截面、行业轮动、回放复盘与模型评估的历史冻结结果；数据缺失时如实留空，不做插值或重算。"
    >
      <Tabs
        activeKey={activeKey}
        onChange={setActiveKey}
        items={[
          {
            key: "factors",
            label: "因子截面",
            children: <FactorRankingPane />,
          },
          {
            key: "rotation",
            label: "行业轮动",
            children: <RotationPane />,
          },
          { key: "replay", label: "回放与复盘", children: <ReplayPane /> },
          { key: "events", label: "事件日内", children: <EventGatesPane /> },
          { key: "ml", label: "ML 观察期", children: <MlReadinessPane /> },
        ]}
        destroyOnHidden
      />
    </PageFrame>
  );
}
