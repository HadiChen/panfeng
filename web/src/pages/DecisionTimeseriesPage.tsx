import {
  Card,
  Descriptions,
  Empty,
  Space,
  Table,
  Tag,
  Typography,
} from "@douyinfe/semi-ui";
import { useQuery } from "@tanstack/react-query";
import { useParams, useSearchParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { EChartsTimeSeries } from "../components/EChartsTimeSeries";
import { SourceGateBadge } from "../components/SourceGateBadge";
import {
  EmptyState,
  ErrorState,
  isNotFound,
  LoadingState,
  PageFrame,
} from "./shared";

// P3-3 / 784, 785: read-only time-series view. It only renders the persisted
// contract — ``points`` / ``gaps`` / ``actions`` — verbatim via ECharts.
// Indicators (vwap / ma5 / ma20) are server-computed; the browser never
// recomputes them, and a missing sample breaks the line instead of being
// interpolated.

function formatPct(pct: number | null | undefined): string {
  if (typeof pct !== "number" || !Number.isFinite(pct)) return "—";
  return `${(pct * 100).toFixed(2)}%`;
}

export function DecisionTimeseriesPage() {
  const params = useParams();
  const [searchParams] = useSearchParams();
  const reportId = params.reportId ?? "";
  // The symbol rides the query string, not a path segment: a segment like
  // "600460.SH" would make the production static handler treat the SPA route as
  // a dotted asset and return 404 instead of serving index.html.
  const thscode = searchParams.get("symbol") ?? "";
  const query = useQuery(
    dashboardQueries.decisionTimeseries(reportId, thscode),
  );

  if (query.isLoading) return <LoadingState label="正在读取时序契约" />;
  if (query.isError && isNotFound(query.error, "decision_artifact_missing"))
    return (
      <EmptyState
        title="无时序数据"
        description="该标的在当前冻结决策中没有可读的分钟序列。"
      />
    );
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );
  if (!query.data) return <Empty description="无时序数据" />;

  const series = query.data;
  const points = series.points ?? [];
  const gaps = series.gaps ?? [];
  const actions = series.actions ?? [];

  return (
    <PageFrame title={`时序 · ${series.thscode}`}>
      <Space vertical align="start" spacing="medium" style={{ width: "100%" }}>
        <Typography.Text type="tertiary">
          决策 {series.report_id}
          {series.trade_date ? ` · ${series.trade_date}` : ""}
        </Typography.Text>
        <Descriptions
          row
          data={[
            {
              key: "来源状态",
              value: <SourceGateBadge value={series.source_status} />,
            },
            {
              key: "样本数",
              value: (
                <span data-testid="timeseries-count">{points.length}</span>
              ),
            },
            {
              key: "动作",
              value:
                actions.length > 0 ? (
                  <Space wrap>
                    {actions.map((action) => (
                      <Tag
                        key={`${action.action_type}:${action.label}:${action.time ?? "series"}`}
                        color="blue"
                      >
                        {action.action_type}: {action.label}
                      </Tag>
                    ))}
                  </Space>
                ) : (
                  <span>无候选动作</span>
                ),
            },
          ]}
        />
        <Card title="日内序列（只读，逐字对应冻结数据）">
          {points.length >= 2 ? (
            <EChartsTimeSeries points={points} gaps={gaps} actions={actions} />
          ) : (
            <Empty description="该决策没有可绘图的时序样本" />
          )}
        </Card>
        <Card title="缺口">
          {gaps.length === 0 ? (
            <Empty description="无缺口标注" />
          ) : (
            <Table
              size="small"
              dataSource={gaps.map((gap) => ({
                key: `${gap.time}:${gap.gap_type}`,
                time: gap.time,
                type: gap.gap_type,
                pct: formatPct(gap.pct),
              }))}
              columns={[
                { title: "时间", dataIndex: "time" },
                { title: "类型", dataIndex: "type" },
                { title: "幅度", dataIndex: "pct" },
              ]}
            />
          )}
        </Card>
      </Space>
    </PageFrame>
  );
}
