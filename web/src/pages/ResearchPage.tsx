import { useQuery } from "@tanstack/react-query";
import { Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import { DashboardApiError } from "../api/client";
import type {
  AnomaliesResponse,
  EventGatesResponse,
  MfeMaeResponse,
  MlReadinessResponse,
  RotationRankingResponse,
  StopBaselineReplayResponse,
  WalkForwardResponse,
} from "../api/models";
import { dashboardQueries } from "../api/queries";
import { EChartsLine } from "../components/EChartsLine";
import { SymbolCode } from "../components/SymbolCode";
import { displayCell, displayList, formatDate, labelOf } from "../display";
import { Alert, Card, Select, Space, Tabs, Tag, Typography } from "../ui";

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
    <div style={{ padding: "48px 0", textAlign: "center" }}>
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
  lag: "green",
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
    <section aria-label="因子截面" data-testid="research-factor-pane">
      <Space style={{ marginBottom: 12 }} wrap>
        <Select
          aria-label="排序因子"
          value={sortFactor}
          style={{ minWidth: 200 }}
          onChange={setSortFactor}
          options={factorNames.map((name) => ({
            value: name,
            label: labelOf(name),
          }))}
        />
        <Select
          aria-label="排序方向"
          value={sortDirection}
          style={{ minWidth: 100 }}
          onChange={(value) =>
            setSortDirection(value === "asc" ? "asc" : "desc")
          }
          options={[
            { value: "desc", label: "降序" },
            { value: "asc", label: "升序" },
          ]}
        />
      </Space>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
        共 {data.total_rows ?? 0} 行，返回 {data.returned_rows ?? 0} 行
        {data.truncated ? "（已截断）" : ""}
        {data.rejected_counts && Object.keys(data.rejected_counts).length > 0
          ? `；剔除：${Object.entries(data.rejected_counts)
              .map(([reason, count]) => `${labelOf(reason)} ${count}`)
              .join("、")}`
          : ""}
      </Typography.Paragraph>
      <Table
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
      />
    </section>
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
    <section aria-label="行业轮动" data-testid="research-rotation-pane">
      {data.scope_note ? (
        <Alert
          type="info"
          showIcon
          message="研究锚声明（原文）"
          description={data.scope_note}
          style={{ marginBottom: 8 }}
        />
      ) : null}
      {data.composite_score === null || data.composite_score === undefined ? (
        <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
          composite_score = None（设计上不设综合评分）
        </Typography.Paragraph>
      ) : null}
      <Space style={{ marginBottom: 12 }} wrap>
        {Object.entries(tierCounts).map(([tier, count]) => (
          <Tag key={tier} color={STATUS_TAG_COLOR[tier] ?? "default"}>
            {labelOf(tier)} × {count}
          </Tag>
        ))}
      </Space>
      {replay && curve.length > 1 ? (
        <>
          <Typography.Title level={5}>轮动回放资金曲线</Typography.Title>
          <Typography.Paragraph type="secondary">
            累计收益{" "}
            {fmt(
              replay.total_return == null ? null : replay.total_return * 100,
              "%",
            )}
            　最大回撤{" "}
            {fmt(
              replay.max_drawdown == null ? null : replay.max_drawdown * 100,
              "%",
            )}
            　调仓 {replay.rebalance_count ?? "—"} 次　换手{" "}
            {fmt(replay.turnover)}
            　成交 {replay.trade_count ?? "—"} 笔
            {replay.equity_curve_sampled
              ? `（曲线已由服务端抽样：${replay.equity_curve_total_points ?? "—"} 点 → ${curve.length} 点）`
              : ""}
          </Typography.Paragraph>
          <EChartsLine
            points={curve}
            ariaLabel="轮动回放资金曲线（冻结回放数值透传）"
          />
        </>
      ) : null}
      <Table
        size="small"
        style={{ marginTop: 12 }}
        columns={columns}
        dataSource={rows}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
      />
    </section>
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
      title: "错误退出率",
      dataIndex: "wrong_exit_fraction",
      render: (value: number | null | undefined) =>
        value === null || value === undefined ? "—" : fmt(value * 100, "%"),
    },
    {
      title: "过早卖出率",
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
      <Table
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
      title: "盈亏比",
      dataIndex: "profit_factor",
      render: (value: number | null | undefined) => fmt(value),
    },
  ];
  return (
    <Card
      size="small"
      title={`Walk-forward 分段回测（${data.strategy ? labelOf(data.strategy) : "—"} ${data.strategy_version ?? ""}）`}
    >
      <Table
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
      title: "MFE 均值",
      dataIndex: "mfe_mean",
      render: (value: number | null | undefined) => fmt(value, "%"),
    },
    {
      title: "MAE 均值",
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
      <Table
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
    <Card size="small" title={`P2-7 状态抖动扫描（${formatDate(data.date)}）`}>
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
  return (
    <section aria-label="事件日内门状态" data-testid="research-event-pane">
      <Alert
        type="warning"
        showIcon
        message="事件日内族没有日更工件落盘"
        description={data.note ?? undefined}
        style={{ marginBottom: 12 }}
      />
      <Card
        size="small"
        title="任务门状态（fail-closed：全部未判定，不推断已开/未开）"
      >
        <Typography.Paragraph style={{ marginBottom: 4 }}>
          <Tag color="grey">{labelOf(gateStatus?.status ?? "unknown")}</Tag>
          <strong>任务 0 硬门 + 任务 1-6 时间门</strong>
          {gateStatus?.missing_artifact_note
            ? `　${gateStatus.missing_artifact_note}`
            : ""}
          {gateTaskCount === null ? "" : `　已登记任务：${gateTaskCount} 条`}
        </Typography.Paragraph>
      </Card>
      <Typography.Title level={5} style={{ marginTop: 12 }}>
        数据源能力清单（{data.capability_count ?? rows.length} 条）
      </Typography.Title>
      <Table
        size="small"
        columns={columns}
        dataSource={rows}
        pagination={{ pageSize: 20, hideOnSinglePage: true }}
      />
    </section>
  );
}

// --------------------------------------------------------------------------- //
// ML 就绪
// --------------------------------------------------------------------------- //

// 置顶声明必须由冻结工件的字段驱动：工件会换（批次 41 → 50 时 ready / AUC /
// 失败项都变过），硬编码一句「未过 OOS 门」会把旧运行的事实当成永久事实。
// 缺字段一律 fail-closed 走 unknown，不推断「可用 / 不可用」。
type MlAlertState = {
  type: "error" | "warning" | "info";
  message: string;
  description: string;
};

// 数值原样直显（不加 toFixed：lift 量级 1e-4 会被压成 -0.00 而失真）。
function shown(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value)
    ? String(value)
    : "—";
}

function mlReadinessAlert(data: MlReadinessResponse): MlAlertState {
  const frozen = "以下为就绪度评估的冻结事实，不代表模型可用。";
  const discrimination = data.discrimination ?? null;
  if (data.ready !== true) {
    return {
      type: "error",
      message: "就绪度启用门未过，仅研究模式不进决策链",
      description: `未过门项：${(data.failed_gates ?? []).map(labelOf).join("、") || "—"}。${frozen}`,
    };
  }
  if (!discrimination || discrimination.passed == null) {
    return {
      type: "warning",
      message: "判别力审查状态未知（工件缺字段），仅研究模式不进决策链",
      description: `端点只直显冻结工件，缺失即缺失，不推断模型是否可用。${frozen}`,
    };
  }
  if (discrimination.passed === false) {
    return {
      type: "error",
      message: "判别力审查未过，仅研究模式不进决策链",
      description:
        `未过项：${(discrimination.failed_checks ?? []).map(labelOf).join("、") || "—"}；` +
        `AUC 均值 ${shown(discrimination.auc_mean)}（门限 ${shown(discrimination.auc_min)}）；` +
        `顶部分位提升均值 ${shown(discrimination.lift_mean)}（门限 ${shown(discrimination.lift_min)}）；` +
        `判定 ${discrimination.verdict ? labelOf(discrimination.verdict) : "—"}。${frozen}`,
    };
  }
  // 过门 ≠ 可放行：策略是否进决策链由注册表生命周期决定，本页不推断。
  return {
    type: "info",
    message: "判别力审查已过，仍为仅研究模式",
    description: `工件不会自动启用模型；是否放行由策略注册表生命周期决定，本页不作推断。${frozen}`,
  };
}

function MlReadinessPane() {
  const query = useQuery(dashboardQueries.researchMlReadiness());
  if (query.isPending) return <Loading />;
  if (query.isError) return <ErrorState error={query.error} />;
  const data: MlReadinessResponse = query.data;
  const alert = mlReadinessAlert(data);
  const discrimination = data.discrimination ?? null;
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
    <section aria-label="ML 就绪度" data-testid="research-ml-pane">
      <Alert
        type={alert.type}
        showIcon
        message={alert.message}
        description={alert.description}
        data-testid="research-ml-alert"
        style={{ marginBottom: 12 }}
      />
      <Card
        size="small"
        title={`就绪度评估（${data.as_of_date ? formatDate(data.as_of_date) : "—"}）`}
      >
        <Typography.Paragraph>
          模型状态：
          <Tag color="grey">
            {data.model_status ? labelOf(data.model_status) : "—"}
          </Tag>
          　就绪：<strong>{displayCell(data.ready)}</strong>
          {data.failed_gates && data.failed_gates.length > 0
            ? `　未过门：${displayList(data.failed_gates)}`
            : ""}
        </Typography.Paragraph>
        <Typography.Paragraph>
          AUC 均值 {fmt(discrimination?.auc_mean ?? null)}　AUC 最小{" "}
          {fmt(discrimination?.auc_min ?? null)}　判定{" "}
          {discrimination?.verdict ? labelOf(discrimination.verdict) : "—"}
        </Typography.Paragraph>
      </Card>
      <Typography.Title level={5} style={{ marginTop: 12 }}>
        时间折叠（purge/embargo）
      </Typography.Title>
      <Table
        size="small"
        columns={foldColumns}
        dataSource={folds}
        pagination={false}
      />
    </section>
  );
}

// --------------------------------------------------------------------------- //

export function ResearchPage() {
  const [activeKey, setActiveKey] = useState("factors");
  return (
    <div className="page-stack" style={{ padding: 16 }}>
      <Typography.Title level={3} style={{ margin: 0 }}>
        策略族研究
      </Typography.Title>
      <Typography.Text type="secondary">
        全部数值来自冻结工件/只读端点，缺失即缺失，不预测、不插值、不重算。
      </Typography.Text>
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
          { key: "ml", label: "ML 就绪", children: <MlReadinessPane /> },
        ]}
        destroyOnHidden
      />
    </div>
  );
}
