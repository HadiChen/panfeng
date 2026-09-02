import {
  Banner,
  Button,
  Card,
  Empty,
  Tag,
  Typography,
} from "@douyinfe/semi-ui";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import { EvidencePanel } from "../components/EvidencePanel";
import {
  asRecord,
  asRecords,
  ErrorState,
  isNotFound,
  LoadingState,
  PageFrame,
  stringList,
  textValue,
} from "./shared";

export function OverviewPage() {
  const query = useQuery(dashboardQueries.latest());
  if (query.isLoading) return <LoadingState label="正在读取最新日报" />;
  if (query.isError && isNotFound(query.error, "report_not_found"))
    return (
      <Empty title="暂无日报" description="本地索引中还没有可展示的日报。" />
    );
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );
  const report = query.data;
  if (!report) return <Empty title="暂无日报" />;
  const market = asRecord(report.market_state);
  const candidates = asRecords(report.opportunity_pool.candidates);
  const actions = report.final_actions ?? [];
  const gates = report.data_integrity.source_gates ?? {};
  const gateEntries = Object.values(gates);
  const executableCount = actions.filter((action) => action.executable).length;
  const conflictCount = gateEntries.filter(
    (gate) => gate.status === "conflict",
  ).length;
  const hasConflict = Object.values(gates).some(
    (gate) => gate.status === "conflict",
  );
  const marketSummary = textValue(
    market.summary ?? market.regime,
    "市场状态已固化在本地日报。",
  );
  const sessionLabel =
    { intraday: "盘中", close: "收盘", preopen: "盘前" }[report.session] ??
    report.session;
  return (
    <PageFrame
      title="概览"
      action={
        <Button type="tertiary" onClick={() => void query.refetch()}>
          重新读取
        </Button>
      }
    >
      <div className="page-stack overview-stack">
        <section className="overview-intro" aria-label="日报摘要">
          <div className="overview-intro-copy">
            <span className="eyebrow">DAILY RESEARCH BRIEF</span>
            <Typography.Title heading={1}>{marketSummary}</Typography.Title>
            <Typography.Text>
              以冻结日报为事实源，今日仅保留可审计的研究结论。
            </Typography.Text>
          </div>
          <div className="overview-intro-meta">
            <span className="meta-label">交易日</span>
            <strong>{report.trade_date}</strong>
            <span className="meta-session">{sessionLabel}</span>
            <DecisionStatusTag value={report.decision_status} />
            <span className="meta-generated">生成于 {report.generated_at}</span>
          </div>
        </section>

        <section className="overview-kpis" aria-label="日报统计">
          <div className="kpi-tile">
            <span className="kpi-label">候选标的</span>
            <strong>{candidates.length}</strong>
            <span className="kpi-note">机会池快照</span>
          </div>
          <div className="kpi-tile">
            <span className="kpi-label">可执行动作</span>
            <strong className={executableCount ? "is-positive" : ""}>
              {executableCount}
            </strong>
            <span className="kpi-note">T+1 门槛内</span>
          </div>
          <div className="kpi-tile">
            <span className="kpi-label">冲突数据门</span>
            <strong className={conflictCount ? "is-warning" : ""}>
              {conflictCount}
            </strong>
            <span className="kpi-note">需保持谨慎</span>
          </div>
        </section>

        <div className="overview-columns">
          <Card
            className="decision-card"
            title={
              <div className="card-title-row">
                <span>最终动作</span>
                <span className="card-title-note">冻结结论</span>
              </div>
            }
          >
            {actions.length ? (
              actions.map((action) => (
                <div
                  className="action-row"
                  key={`${action.rank}-${action.action_type}`}
                >
                  <span className="action-rank">
                    {String(action.rank).padStart(2, "0")}
                  </span>
                  <div className="action-main">
                    <strong>{action.action_type}</strong>
                    <span>
                      {action.summary != null
                        ? String(action.summary)
                        : "未提供动作摘要"}
                    </span>
                  </div>
                  <div className="action-meta">
                    {action.executable ? (
                      <Tag color="green">可执行</Tag>
                    ) : (
                      <Tag color="grey">不可执行</Tag>
                    )}
                  </div>
                  <div className="action-reasons">
                    {(action.reason_codes ?? []).map((code) => (
                      <Tag key={code}>{code}</Tag>
                    ))}
                  </div>
                </div>
              ))
            ) : (
              <Empty description="报告没有最终动作" />
            )}
          </Card>

          <Card
            className="candidate-card"
            title={
              <div className="card-title-row">
                <span>候选摘要</span>
                <Link to={`/reports/${encodeURIComponent(report.report_id)}`}>
                  查看完整日报
                </Link>
              </div>
            }
          >
            {candidates.length ? (
              candidates.map((candidate) => {
                const code = textValue(candidate.code, "未命名候选");
                return (
                  <div
                    className="candidate-row"
                    key={`${code}-${textValue(candidate.classification)}-${textValue(candidate.signal_stage)}`}
                  >
                    <div className="candidate-identity">
                      <Link
                        to={`/reports/${encodeURIComponent(report.report_id)}#candidate-${encodeURIComponent(code)}`}
                      >
                        {code}
                      </Link>
                      <Typography.Text type="tertiary">
                        {textValue(candidate.name, "未命名标的")}
                      </Typography.Text>
                    </div>
                    <Tag className="candidate-classification">
                      {textValue(candidate.classification)}
                    </Tag>
                    <div className="candidate-reasons">
                      {stringList(candidate.reason_codes).map((reason) => (
                        <Tag key={reason}>{reason}</Tag>
                      ))}
                    </div>
                  </div>
                );
              })
            ) : (
              <Empty description="日报没有候选" />
            )}
          </Card>
        </div>
        {hasConflict ? (
          <Banner
            className="conflict-banner"
            type="warning"
            title="冻结证据存在冲突"
            description="该状态来自这份日报生成时固化的数据门，不代表当前数据源状态。"
            closeIcon={null}
          />
        ) : null}
        <EvidencePanel gates={gates} warnings={report.warnings ?? []} />
      </div>
    </PageFrame>
  );
}
