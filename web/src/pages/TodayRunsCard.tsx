import { useQuery } from "@tanstack/react-query";
import dayjs from "dayjs";
import { Link } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import {
  displayCell,
  extractReportIdFromRun,
  parseCompactUtcClock,
  runKindLabel,
} from "../display";
import { Card, Tag, Typography } from "../ui";
import { ErrorState, LoadingState } from "./shared";

function runStatusColor(status: string | null | undefined): string {
  if (status === "ready" || status === "completed" || status === "ok") {
    return "green";
  }
  if (status === "partial" || status === "degraded") return "orange";
  if (status === "blocked" || status === "failed") return "red";
  return "grey";
}

export function TodayRunsCard() {
  const today = dayjs().format("YYYY-MM-DD");
  const query = useQuery(dashboardQueries.todayRuns(today));
  const runs = query.data?.runs ?? [];
  const actions = runs.reduce((sum, run) => sum + (run.final_actions ?? 0), 0);

  return (
    <Card
      className="terminal-card"
      title={
        <div className="card-title-row">
          <span>今日运行</span>
          <span className="card-title-note">{today}</span>
        </div>
      }
    >
      <section aria-label="今日运行">
        {query.isPending ? (
          <LoadingState label="正在读取今日运行" />
        ) : query.isError ? (
          <ErrorState
            error={query.error}
            onRetry={() => void query.refetch()}
          />
        ) : runs.length ? (
          <>
            <div className="run-summary-strip">
              <span className="paper-round-count">
                <span>运行轮次</span>
                <strong>{runs.length}</strong>
              </span>
              <span className="paper-round-count">
                <span>可执行动作</span>
                <strong className={actions ? "paper-pnl-up" : ""}>
                  {actions}
                </strong>
              </span>
            </div>
            <div className="run-list">
              {runs.map((run) => {
                const clock =
                  parseCompactUtcClock(run.run_id) ??
                  parseCompactUtcClock(run.artifact);
                const reportId = extractReportIdFromRun(
                  run.run_id,
                  run.artifact,
                );
                const target =
                  run.kind === "paper_round"
                    ? { to: "/paper", label: "查看模拟盘" }
                    : reportId
                      ? {
                          to: `/decisions/${encodeURIComponent(reportId)}`,
                          label: "查看快照",
                        }
                      : null;
                return (
                  <div
                    className="run-row"
                    key={run.run_id}
                    title={run.artifact ?? undefined}
                  >
                    <div className="run-row-head">
                      {clock ? (
                        <span
                          className="run-row-time"
                          title={`北京时间 ${clock}`}
                        >
                          {clock}
                        </span>
                      ) : null}
                      <span className="run-row-kind">
                        {runKindLabel(run.kind)}
                      </span>
                      <code className="run-row-code">{run.kind}</code>
                      <Tag color={runStatusColor(run.status)}>
                        {displayCell(run.status)}
                      </Tag>
                      <div className="run-row-meta">
                        {run.final_actions !== null &&
                          run.final_actions !== undefined && (
                            <span>动作 {run.final_actions}</span>
                          )}
                        {run.fills !== null && run.fills !== undefined && (
                          <span>成交 {run.fills}</span>
                        )}
                        {target ? (
                          <Link className="run-row-link" to={target.to}>
                            {target.label} →
                          </Link>
                        ) : null}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </>
        ) : (
          <Typography.Text type="secondary">今日无运行记录</Typography.Text>
        )}
      </section>
    </Card>
  );
}
