import { ArrowRightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import { EvidencePanel } from "../components/EvidencePanel";
import { Banner, Button, Card, Empty, Tag, Typography } from "../ui";
import {
  asRecord,
  ErrorState,
  formatDate,
  isNotFound,
  LoadingState,
  PageFrame,
  stringList,
  textValue,
} from "./shared";

// 批次 D：研究族 KPI 区块。数字全部来自端点透传（前端零计算），
// 端点失败时区块级降级，不阻塞 Overview 主内容。

const SESSION_LABELS: Record<string, string> = {
  intraday: "盘中",
  close: "收盘",
  preopen: "盘前",
};

function kpiText(value: number | null | undefined, fallback = "—"): string {
  return typeof value === "number" && Number.isFinite(value)
    ? String(value)
    : fallback;
}

function pctText(value: number | null | undefined): string {
  return typeof value === "number" && Number.isFinite(value)
    ? `${value.toFixed(2)}%`
    : "—";
}

function ResearchKpiSection() {
  const account = useQuery(dashboardQueries.accountSummary());
  const mfeMae = useQuery(dashboardQueries.reviewMfeMae());
  const sourceStatus = useQuery(dashboardQueries.opsSourceStatus());
  const paperRound = useQuery(dashboardQueries.accountPaperRound());

  const paper = (account.data?.accounts ?? []).find(
    (row) => row.account_id === "paper-account-001",
  );
  const watchOnly = (mfeMae.data?.groups ?? []).find(
    (group) => group.classification === "watch_only",
  );
  const sourceCurrent = sourceStatus.data?.current ?? [];
  const sourceOk = sourceCurrent.filter((row) => row.status === "ok").length;
  const sourceDegraded = sourceCurrent.length - sourceOk;
  const paperArtifact = paperRound.data?.artifact as
    | { reconciliation?: { consistent?: boolean }; trade_date?: string }
    | undefined;

  return (
    <section
      className="overview-kpis"
      aria-label="研究族运行状态"
      data-testid="overview-research-kpis"
    >
      <div className="kpi-tile kpi-tile--risk">
        <span className="kpi-label">Paper 账户权益</span>
        <strong>{kpiText(paper?.total_equity ?? null)}</strong>
        <span className="kpi-note">
          可用 {kpiText(paper?.cash_available ?? null)} · 风险预算{" "}
          {kpiText(paper?.risk_budget ?? null)}
        </span>
      </div>
      <div className="kpi-tile kpi-tile--signal">
        <span className="kpi-label">复盘可证伪统计</span>
        <strong>{pctText(watchOnly?.win_rate_pct ?? null)}</strong>
        <span className="kpi-note">
          watch_only 胜率 · outcome{" "}
          {kpiText(watchOnly?.outcome_samples ?? null)} 样本
        </span>
      </div>
      <div className="kpi-tile kpi-tile--execute">
        <span className="kpi-label">数据源健康</span>
        <strong className={sourceDegraded ? "is-warning" : ""}>
          {account.isError || sourceStatus.isError
            ? "—"
            : `${sourceOk}/${sourceCurrent.length}`}
        </strong>
        <span className="kpi-note">
          {sourceDegraded ? `${sourceDegraded} 个非 ok` : "全部 ok"}
        </span>
      </div>
      <div className="kpi-tile">
        <span className="kpi-label">Paper 轮</span>
        <strong>{paperRound.data?.date ?? "—"}</strong>
        <span className="kpi-note">
          {paperArtifact?.reconciliation
            ? paperArtifact.reconciliation.consistent === true
              ? "对账一致"
              : "对账存在差异"
            : "暂无工件"}
        </span>
      </div>
    </section>
  );
}

type GateView = { status?: string; reason?: unknown; allowed?: boolean };

const STATE_LABELS: Record<string, string> = {
  unknown: "未判定",
  risk_on: "风险偏好",
  risk_off: "风险规避",
  neutral: "中性",
};

function stateLabel(value: unknown, fallback: string): string {
  const raw = textValue(value, "");
  if (!raw) return fallback;
  return STATE_LABELS[raw] ?? raw;
}

export function OverviewPage() {
  const query = useQuery(dashboardQueries.latestDecision());
  if (query.isLoading) return <LoadingState label="正在读取最新决策包" />;
  if (
    query.isError &&
    (isNotFound(query.error, "decision_not_found") ||
      isNotFound(query.error, "decision_artifact_missing"))
  )
    return (
      <Empty
        title="暂无决策包"
        description="本地索引中还没有可展示的冻结决策包。"
      />
    );
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );
  const decision = query.data;
  if (!decision) return <Empty title="暂无决策包" />;

  const market = asRecord(decision.market_state);
  const sector = asRecord(decision.sector_state);
  const integrity = asRecord(decision.data_integrity);
  const execution = asRecord(decision.execution_plan);
  const constraints = asRecord(decision.account_constraints);
  const candidates = decision.strategy_candidates ?? [];
  const actions = decision.position_actions ?? [];
  // v2 gates carry no ``allowed`` flag; the pipeline blocks the whole decision
  // whenever a gate is not ``available``, so the same rule decides it here.
  const gates: Record<string, GateView> = Object.fromEntries(
    Object.entries(asRecord(integrity.source_gates)).map(([key, raw]) => {
      const gate = asRecord(raw);
      const status = typeof gate.status === "string" ? gate.status : undefined;
      return [
        key,
        { status, reason: gate.reason, allowed: status === "available" },
      ];
    }),
  );
  const executableCount = actions.filter(
    (action) => action.executable === true,
  ).length;
  const conflictCount = Object.values(gates).filter(
    (gate) => gate.status === "conflict",
  ).length;
  const hasConflict = conflictCount > 0;
  const marketLabel = stateLabel(market.status, "市场状态未提供");
  const sectorLabel = stateLabel(sector.status, "板块状态未提供");
  const sessionLabel =
    SESSION_LABELS[textValue(decision.session, "")] ??
    textValue(decision.session, "未标注");
  const reasonCodes = stringList(integrity.reason_codes);

  return (
    <PageFrame
      title="研究总览"
      action={
        <div className="page-actions">
          <span className="readonly-chip">READ ONLY · LOCAL</span>
          <Button type="tertiary" onClick={() => void query.refetch()}>
            重新读取
          </Button>
        </div>
      }
    >
      <div className="page-stack overview-stack terminal-page">
        <section className="overview-intro" aria-label="决策包摘要">
          <div className="overview-intro-copy">
            <span className="eyebrow">PANFENG / DAILY RESEARCH TERMINAL</span>
            <div className="overview-title-row">
              <Typography.Title heading={1}>{marketLabel}</Typography.Title>
              <span className="market-badge">{sessionLabel}</span>
            </div>
            <Typography.Text>
              从市场状态到个股动作，只呈现冻结证据与可审计结论。
            </Typography.Text>
            <div className="overview-hero-actions">
              <Link
                className="primary-action"
                to={`/decisions/${encodeURIComponent(decision.report_id)}`}
              >
                打开决策工作台 <ArrowRightOutlined />
              </Link>
              <Link
                className="secondary-action"
                to={`/decisions/${encodeURIComponent(decision.report_id)}/timeseries?symbol=${encodeURIComponent(
                  textValue(
                    asRecord(candidates[0])?.code ??
                      asRecord(candidates[0])?.candidate_id,
                    "600460.SH",
                  ),
                )}`}
              >
                查看候选行情
              </Link>
            </div>
          </div>
          <div className="overview-intro-meta">
            <div className="intro-meta-top">
              <span className="meta-label">决策快照</span>
              <DecisionStatusTag value={decision.status} />
            </div>
            <strong>{formatDate(decision.trade_date)}</strong>
            <span className="meta-session">{sessionLabel} CONTEXT</span>
            <span className="meta-generated">
              {textValue(decision.generated_at, "未提供")}
            </span>
          </div>
        </section>

        <section className="overview-kpis" aria-label="决策包统计">
          <div className="kpi-tile kpi-tile--signal">
            <span className="kpi-label">策略候选</span>
            <strong>{candidates.length}</strong>
            <span className="kpi-note">候选池快照</span>
          </div>
          <div className="kpi-tile kpi-tile--execute">
            <span className="kpi-label">可执行动作</span>
            <strong className={executableCount ? "is-positive" : ""}>
              {executableCount}
            </strong>
            <span className="kpi-note">共 {actions.length} 条持仓动作</span>
          </div>
          <div className="kpi-tile kpi-tile--risk">
            <span className="kpi-label">冲突数据门</span>
            <strong className={conflictCount ? "is-warning" : ""}>
              {conflictCount}
            </strong>
            <span className="kpi-note">需保持谨慎</span>
          </div>
        </section>

        <ResearchKpiSection />

        <div className="overview-columns">
          <Card
            className="terminal-card decision-card"
            title={
              <div className="card-title-row">
                <span>执行计划</span>
                <span className="card-title-note">FINAL PLAN</span>
              </div>
            }
          >
            <div className="action-row">
              <div className="action-main">
                <span className="action-eyebrow">执行结论</span>
                <strong className="action-title">
                  {textValue(execution.action_type, "未提供")}
                </strong>
                <span>板块状态：{sectorLabel}</span>
              </div>
              <div className="action-meta">
                {execution.executable === true ? (
                  <Tag color="green">可执行</Tag>
                ) : (
                  <Tag color="grey">不可执行</Tag>
                )}
              </div>
              <div className="action-reasons">
                {stringList(execution.reason_codes).map((code) => (
                  <Tag key={code}>{code}</Tag>
                ))}
              </div>
            </div>
            <div className="action-row account-row">
              <div className="action-main">
                <span className="action-eyebrow">账户约束</span>
                <strong>资金与 T+1 边界</strong>
                <span>
                  可用资金 {textValue(constraints.cash_available, "未提供")} ·
                  可卖 {textValue(constraints.sellable_quantity, "0")} 股 ·
                  今日锁定 {textValue(constraints.locked_quantity, "0")} 股
                </span>
              </div>
            </div>
          </Card>

          <Card
            className="terminal-card candidate-card"
            title={
              <div className="card-title-row">
                <span>候选队列</span>
                <Link
                  to={`/decisions/${encodeURIComponent(decision.report_id)}`}
                >
                  查看完整决策包
                </Link>
              </div>
            }
          >
            {candidates.length ? (
              candidates.map((candidate, index) => {
                const row = asRecord(candidate);
                const code = textValue(
                  row.code ?? row.candidate_id,
                  "未命名候选",
                );
                return (
                  <div
                    className="candidate-row"
                    key={textValue(row.candidate_id, code)}
                  >
                    <div className="candidate-rank">0{index + 1}</div>
                    <div className="candidate-identity">
                      <Link
                        to={`/decisions/${encodeURIComponent(decision.report_id)}`}
                      >
                        {code}
                      </Link>
                      <Typography.Text type="tertiary">
                        {textValue(row.name, "未命名标的")}
                      </Typography.Text>
                    </div>
                    <Tag className="candidate-classification">
                      {textValue(
                        row.classification,
                        textValue(row.setup_status, "未分类"),
                      )}
                    </Tag>
                    <div className="candidate-signal">
                      <span className="candidate-arrow">↗</span>
                      <span>观察窗口</span>
                    </div>
                    <div className="candidate-reasons">
                      {stringList(row.reason_codes).map((reason) => (
                        <Tag key={reason}>{reason}</Tag>
                      ))}
                    </div>
                  </div>
                );
              })
            ) : (
              <Empty description="决策包没有策略候选" />
            )}
          </Card>
        </div>

        {reasonCodes.length ? (
          <Banner
            className="conflict-banner"
            type="info"
            title="完整性原因"
            description={reasonCodes.join("；")}
            closeIcon={null}
          />
        ) : null}
        {hasConflict ? (
          <Banner
            className="conflict-banner"
            type="warning"
            title="冻结证据存在冲突"
            description="该状态来自这份决策包生成时固化的数据门，不代表当前数据源状态。"
            closeIcon={null}
          />
        ) : null}
        <EvidencePanel gates={gates} />
      </div>
    </PageFrame>
  );
}
