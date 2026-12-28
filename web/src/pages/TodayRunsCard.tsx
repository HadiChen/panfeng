import { useQuery } from "@tanstack/react-query";
import dayjs from "dayjs";
import { dashboardQueries } from "../api/queries";
import { displayCell, MISSING } from "../display";
import { Card, Typography } from "../ui";
import { ErrorState, LoadingState } from "./shared";

export function TodayRunsCard() {
  const today = dayjs().format("YYYY-MM-DD");
  const query = useQuery(dashboardQueries.todayRuns(today));
  const runs = query.data?.runs ?? [];
  const actions = runs.reduce((sum, run) => sum + (run.final_actions ?? 0), 0);

  return (
    <Card className="terminal-card" title="今日运行">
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
            <div className="paper-round-head">
              <strong>{today}</strong>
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
            <div className="pool-diff-list">
              {runs.map((run) => (
                <div className="pool-diff-row" key={run.run_id}>
                  <strong>{run.kind}</strong>
                  <span>{displayCell(run.status)}</span>
                  {run.final_actions !== null &&
                    run.final_actions !== undefined && (
                      <span>动作 {run.final_actions}</span>
                    )}
                  {run.fills !== null && run.fills !== undefined && (
                    <span>成交 {run.fills}</span>
                  )}
                  <Typography.Text code>
                    {displayCell(run.artifact ?? MISSING)}
                  </Typography.Text>
                </div>
              ))}
            </div>
          </>
        ) : (
          <Typography.Text type="secondary">今日无运行记录</Typography.Text>
        )}
      </section>
    </Card>
  );
}
