import { ArrowLeftOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import {
  EChartsTimeSeries,
  type TimeSeriesView,
} from "../components/EChartsTimeSeries";
import { SourceGateBadge } from "../components/SourceGateBadge";
import { SymbolCode } from "../components/SymbolCode";
import { Empty, Table, Tag, Typography } from "../ui";
import {
  displayCell,
  EmptyState,
  ErrorState,
  formatDate,
  formatDateTime,
  isNotFound,
  LoadingState,
  labelOf,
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
  const [view, setView] = useState<TimeSeriesView>("candlestick");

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
  const latest = points.at(-1);
  const first = points[0];
  const priceChange =
    latest?.price != null && first?.open != null && first.open !== 0
      ? (latest.price - first.open) / first.open
      : null;
  const turnover = points.reduce(
    (total, point) => total + (point.turnover ?? 0),
    0,
  );
  const latestAction = actions[0];

  return (
    <PageFrame
      title="行情工作台"
      action={
        <div className="symbol-identity">
          <SymbolCode code={series.thscode} />
          <span>
            {series.trade_date ? formatDate(series.trade_date) : "交易日未标注"}
          </span>
        </div>
      }
    >
      <div className="market-workspace">
        {reportId ? (
          <div>
            <Link
              className="page-back-link"
              to={`/decisions/${encodeURIComponent(reportId)}`}
            >
              <ArrowLeftOutlined /> 返回决策工作台
            </Link>
          </div>
        ) : null}
        <section className="market-tape" aria-label="行情摘要">
          <div className="tape-lead">
            <span className="eyebrow">冻结分钟证据</span>
            <div className="tape-price-row">
              <strong>{latest?.price?.toFixed(2) ?? "—"}</strong>
              <span
                className={
                  priceChange == null
                    ? "tape-change"
                    : priceChange >= 0
                      ? "tape-change is-up"
                      : "tape-change is-down"
                }
              >
                {priceChange == null
                  ? "变化未知"
                  : `${priceChange >= 0 ? "+" : ""}${(priceChange * 100).toFixed(2)}%`}
              </span>
            </div>
            <span className="tape-caption">收盘价 · 相对本段首根开盘价</span>
          </div>
          <dl className="tape-metrics">
            <div>
              <dt>VWAP</dt>
              <dd>{latest?.vwap?.toFixed(2) ?? "—"}</dd>
            </div>
            <div>
              <dt>MA5 / MA20</dt>
              <dd>
                {latest?.ma5?.toFixed(2) ?? "—"} /{" "}
                {latest?.ma20?.toFixed(2) ?? "—"}
              </dd>
            </div>
            <div>
              <dt>成交额</dt>
              <dd>{turnover ? turnover.toLocaleString("zh-CN") : "—"}</dd>
            </div>
            <div>
              <dt>样本 / 缺口</dt>
              <dd>
                <span data-testid="timeseries-count">{points.length}</span> /{" "}
                {gaps.length}
              </dd>
            </div>
          </dl>
          <div className="tape-gate">
            <span>数据门</span>
            <SourceGateBadge value={series.source_status} />
          </div>
        </section>

        <section className="chart-terminal" aria-label="价格与成交量图">
          <header className="chart-toolbar">
            <div>
              <span className="section-kicker">价格行为</span>
              <h2>价格 · 量能 · 均线</h2>
            </div>
            <fieldset className="segmented-control" aria-label="图表模式">
              <button
                type="button"
                className={view === "candlestick" ? "is-selected" : ""}
                aria-pressed={view === "candlestick"}
                onClick={() => setView("candlestick")}
              >
                K 线
              </button>
              <button
                type="button"
                className={view === "intraday" ? "is-selected" : ""}
                aria-pressed={view === "intraday"}
                onClick={() => setView("intraday")}
              >
                分时
              </button>
            </fieldset>
          </header>
          {points.length >= 2 ? (
            <EChartsTimeSeries
              points={points}
              gaps={gaps}
              actions={actions}
              view={view}
            />
          ) : (
            <Empty description="该决策没有可绘图的时序样本" />
          )}
          <footer className="chart-footnote">
            <span>OHLC / VWAP / MA 均由服务端从冻结分钟数据计算</span>
            <span>滚轮缩放 · 拖拽平移</span>
          </footer>
        </section>

        <div className="market-lower">
          <section className="terminal-card">
            <header className="card-heading">
              <div>
                <span className="section-kicker">决策标记</span>
                <h2>冻结动作</h2>
              </div>
              <Tag color="blue">只读</Tag>
            </header>
            {actions.length ? (
              <div className="signal-list">
                {actions.map((action) => (
                  <div
                    className="signal-row"
                    key={`${action.action_type}:${action.label}:${action.time ?? "series"}`}
                  >
                    <span className="signal-code">
                      {labelOf(action.action_type)}
                    </span>
                    <strong>{labelOf(action.label)}</strong>
                    <span>
                      {action.time
                        ? formatDateTime(action.time)
                        : "覆盖整段序列"}
                    </span>
                  </div>
                ))}
              </div>
            ) : (
              <Empty description="无候选动作" />
            )}
            <div className="research-note">
              <span>本次查询</span>
              <code>{series.report_id}</code>
              {latestAction ? (
                <span className="research-note-action">
                  {labelOf(latestAction.action_type)}
                </span>
              ) : null}
            </div>
          </section>

          <section className="terminal-card">
            <header className="card-heading">
              <div>
                <span className="section-kicker">跳空与断层</span>
                <h2>缺口台账</h2>
              </div>
              <span className="card-count">{gaps.length}</span>
            </header>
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
                  {
                    title: "时间",
                    dataIndex: "time",
                    render: (value: unknown) => formatDateTime(value),
                  },
                  {
                    title: "类型",
                    dataIndex: "type",
                    render: (value: unknown) => displayCell(value),
                  },
                  {
                    title: "幅度",
                    dataIndex: "pct",
                    render: (value: unknown) => displayCell(value),
                  },
                ]}
              />
            )}
          </section>
        </div>
        <Typography.Text type="tertiary" className="workspace-footnote">
          决策 {series.report_id} · 该页面只读取冻结工件，不连接实时行情。
        </Typography.Text>
      </div>
    </PageFrame>
  );
}
