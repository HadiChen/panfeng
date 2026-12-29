import { ArrowRightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import { EvidencePanel } from "../components/EvidencePanel";
import { useSymbolNames } from "../components/SymbolCode";
import {
  formatCleanNumber,
  formatPercent,
  sectorLabel as resolveSectorLabel,
  resolveSymbolName,
} from "../display";
import { fieldExplanation, stageExplanation } from "../display/labels";
import {
  Banner,
  Button,
  Card,
  Empty,
  HelpTip,
  Tag,
  Tooltip,
  Typography,
} from "../ui";
import {
  asRecord,
  displayList,
  ErrorState,
  formatDate,
  isNotFound,
  LoadingState,
  labelOf,
  PageFrame,
  stringList,
  textValue,
} from "./shared";
import { TodayRunsCard } from "./TodayRunsCard";

type GateView = {
  status?: string;
  reason?: unknown;
  allowed?: boolean;
  dataDate?: string;
  lastSuccessAt?: string;
  evidenceCount?: number;
  errorCount?: number;
  sources?: string[];
};
type CandidateFilter = "all" | "actionable" | "structured";

function kpiText(value: number | null | undefined, fallback = "—"): string {
  return formatCleanNumber(value, fallback);
}

const pctText = formatPercent;

function stateLabel(value: unknown, fallback: string): string {
  return textValue(value, fallback);
}

function hasStructureSignal(row: Record<string, unknown>): boolean {
  const stage =
    typeof row.structure_stage === "string" ? row.structure_stage : "";
  return Boolean(
    stage &&
      stage !== "unknown" &&
      stage !== "breakdown" &&
      stage !== "downtrend",
  );
}

function OverviewKpiStrip({
  candidateCount,
  executableCount,
  actionCount,
  conflictCount,
}: {
  candidateCount: number;
  executableCount: number;
  actionCount: number;
  conflictCount: number;
}) {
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
  const reconciliationLabel = paperArtifact?.reconciliation
    ? paperArtifact.reconciliation.consistent === true
      ? "对账一致"
      : "对账存在差异"
    : "暂无工件";

  return (
    <section
      className="overview-kpis overview-kpis--4"
      aria-label="研究族运行状态"
      data-testid="overview-research-kpis"
    >
      <div className="kpi-tile kpi-tile--signal">
        <span className="kpi-label">
          <HelpTip
            label="本轮决策概况"
            title={fieldExplanation("executable_actions")}
          />
        </span>
        <strong className={executableCount ? "is-positive" : ""}>
          {executableCount} / {candidateCount}
        </strong>
        <span className="kpi-note">
          可执行 / 候选 · {actionCount} 条持仓动作 ·{" "}
          <span className={conflictCount ? "overview-note-warn" : ""}>
            {conflictCount} 冲突门
          </span>
        </span>
      </div>
      <div className="kpi-tile kpi-tile--risk">
        <span className="kpi-label">
          <HelpTip
            label="模拟盘总权益"
            title={fieldExplanation("total_equity")}
          />
        </span>
        <strong>{kpiText(paper?.total_equity ?? null)}</strong>
        <span className="kpi-note">
          可用 {kpiText(paper?.cash_available ?? null)} · 总风险帽{" "}
          {kpiText(paper?.total_risk_budget ?? paper?.risk_budget ?? null)}
        </span>
      </div>
      <div className="kpi-tile">
        <span className="kpi-label">
          <HelpTip
            label="观察信号胜率"
            title="历史上「仅观察」信号在复盘窗口内取得正收益的样本占比，用于衡量信号质量。"
          />
        </span>
        <strong>{pctText(watchOnly?.win_rate_pct ?? null)}</strong>
        <span className="kpi-note">
          仅观察胜率 · 结果 {kpiText(watchOnly?.outcome_samples ?? null)} 样本
        </span>
      </div>
      <div className="kpi-tile kpi-tile--execute">
        <span className="kpi-label">
          <HelpTip
            label="数据源健康"
            title={fieldExplanation("source_health")}
          />
        </span>
        <strong className={sourceDegraded ? "is-warning" : ""}>
          {account.isError || sourceStatus.isError
            ? "—"
            : `${sourceOk}/${sourceCurrent.length}`}
        </strong>
        <span className="kpi-note">
          {sourceDegraded ? `${sourceDegraded} 个异常` : "全部正常"} ·{" "}
          <span>{paperRound.data?.date ?? "—"}</span> ·{" "}
          <span>{reconciliationLabel}</span>
        </span>
      </div>
    </section>
  );
}

export function OverviewPage() {
  const query = useQuery(dashboardQueries.latestDecision());
  const nameOf = useSymbolNames();
  const [filter, setFilter] = useState<CandidateFilter>("all");
  const [expanded, setExpanded] = useState(false);

  const candidates = query.data?.strategy_candidates ?? [];
  const filteredCandidates = useMemo(() => {
    if (filter === "all") return candidates;
    return candidates.filter((candidate) => {
      const row = asRecord(candidate);
      if (filter === "actionable") {
        return row.classification === "confirmed_entry";
      }
      return hasStructureSignal(row);
    });
  }, [candidates, filter]);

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
  const actions = decision.position_actions ?? [];
  const gates: Record<string, GateView> = Object.fromEntries(
    Object.entries(asRecord(integrity.source_gates)).map(([key, raw]) => {
      const gate = asRecord(raw);
      const status = typeof gate.status === "string" ? gate.status : undefined;
      return [
        key,
        {
          status,
          reason: gate.reason,
          allowed: status === "available",
          dataDate:
            typeof gate.data_date === "string" ? gate.data_date : undefined,
          lastSuccessAt:
            typeof gate.last_success_at === "string"
              ? gate.last_success_at
              : undefined,
          evidenceCount: Array.isArray(gate.evidence_refs)
            ? gate.evidence_refs.length
            : typeof gate.evidence_count === "number"
              ? gate.evidence_count
              : undefined,
          errorCount: Array.isArray(gate.error_refs)
            ? gate.error_refs.length
            : typeof gate.error_count === "number"
              ? gate.error_count
              : undefined,
          sources: Array.isArray(gate.source_identity)
            ? gate.source_identity.filter(
                (item): item is string => typeof item === "string",
              )
            : undefined,
        },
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
  const marketStatusKey =
    typeof market.status === "string" ? market.status : "";
  const marketExplain = stageExplanation(marketStatusKey);
  const marketLabel = stateLabel(market.status, "市场状态未提供");
  const sectorLabel = stateLabel(sector.status, "板块状态未提供");
  const sessionLabel = textValue(decision.session, "未标注");
  const reasonCodes = stringList(integrity.reason_codes);
  const visibleCandidates = expanded
    ? filteredCandidates
    : filteredCandidates.slice(0, 10);
  const hiddenCount = Math.max(
    0,
    filteredCandidates.length - visibleCandidates.length,
  );
  const firstSymbol = textValue(
    asRecord(candidates[0])?.code ?? asRecord(candidates[0])?.candidate_id,
    "600460.SH",
  );

  return (
    <PageFrame
      title="研究总览"
      action={
        <div className="page-actions">
          <Button type="tertiary" onClick={() => void query.refetch()}>
            重新读取
          </Button>
        </div>
      }
    >
      <div className="page-stack overview-stack terminal-page">
        <section className="overview-intro" aria-label="决策包摘要">
          <div className="overview-intro-copy">
            <div className="overview-title-row">
              <Typography.Title heading={1}>{marketLabel}</Typography.Title>
              <span className="market-badge">{sessionLabel}</span>
              <DecisionStatusTag value={decision.status} />
              <strong className="overview-trade-date">
                {formatDate(decision.trade_date)}
              </strong>
            </div>
            <p className="overview-explain">
              {marketExplain ??
                "汇总最新冻结决策的市场环境、候选标的与数据校验结果，仅作研究参考、不自动下单。"}
            </p>
          </div>
          <div className="overview-intro-right">
            <div className="overview-hero-actions">
              <Link
                className="primary-action"
                to={`/decisions/${encodeURIComponent(decision.report_id)}`}
              >
                打开决策工作台 <ArrowRightOutlined />
              </Link>
              <Link
                className="secondary-action"
                to={`/decisions/${encodeURIComponent(decision.report_id)}/timeseries?symbol=${encodeURIComponent(firstSymbol)}`}
              >
                查看候选行情
              </Link>
            </div>
            <span className="meta-generated">
              <span>决策快照</span> ·{" "}
              {textValue(decision.generated_at, "未提供")}
            </span>
          </div>
        </section>

        <OverviewKpiStrip
          candidateCount={candidates.length}
          executableCount={executableCount}
          actionCount={actions.length}
          conflictCount={conflictCount}
        />

        <div className="overview-cockpit">
          <div className="overview-cockpit-main">
            <Card
              className="terminal-card candidate-card"
              title={
                <div className="card-title-row">
                  <div className="overview-card-title-group">
                    <span>候选队列</span>
                    <span className="card-count">
                      共 {candidates.length} 只
                    </span>
                  </div>
                  <Link
                    to={`/decisions/${encodeURIComponent(decision.report_id)}`}
                  >
                    查看完整决策包
                  </Link>
                </div>
              }
            >
              {candidates.length > 5 ? (
                <fieldset
                  className="compact-filter-bar"
                  aria-label="候选快捷筛选"
                >
                  {(
                    [
                      ["all", `全部 (${candidates.length})`],
                      [
                        "structured",
                        `有结构信号 (${candidates.filter((c) => hasStructureSignal(asRecord(c))).length})`,
                      ],
                      [
                        "actionable",
                        `确认进场 (${candidates.filter((c) => asRecord(c).classification === "confirmed_entry").length})`,
                      ],
                    ] as const
                  ).map(([key, label]) => (
                    <button
                      type="button"
                      key={key}
                      className={`filter-pill${filter === key ? " is-active" : ""}`}
                      onClick={() => {
                        setFilter(key);
                        setExpanded(false);
                      }}
                    >
                      {label}
                    </button>
                  ))}
                </fieldset>
              ) : null}

              {visibleCandidates.length ? (
                <>
                  <div className="table-scroll-region">
                    <table className="overview-candidate-table">
                      <colgroup>
                        <col style={{ width: "38px" }} />
                        <col style={{ width: "168px" }} />
                        <col style={{ width: "116px" }} />
                        <col style={{ width: "86px" }} />
                        <col />
                      </colgroup>
                      <thead>
                        <tr>
                          <th scope="col">#</th>
                          <th scope="col">标的</th>
                          <th scope="col">板块</th>
                          <th scope="col">结论</th>
                          <th scope="col">主要阻断 / 理由</th>
                        </tr>
                      </thead>
                      <tbody>
                        {visibleCandidates.map((candidate, index) => {
                          const row = asRecord(candidate);
                          const code = textValue(
                            row.code ?? row.candidate_id,
                            "未命名候选",
                          );
                          const sectorText = resolveSectorLabel(row.sector_id);
                          const reasons = stringList(row.reason_codes);
                          const primaryReason = reasons.length
                            ? labelOf(reasons[0])
                            : "";
                          const extraReasons = reasons.slice(1);
                          return (
                            <tr key={textValue(row.candidate_id, code)}>
                              <td className="matrix-rank">
                                {String(index + 1).padStart(2, "0")}
                              </td>
                              <td>
                                <div className="overview-symbol-cell">
                                  <Link
                                    to={`/decisions/${encodeURIComponent(decision.report_id)}`}
                                  >
                                    {code}
                                  </Link>
                                  <span className="overview-symbol-name">
                                    {resolveSymbolName(
                                      row.name,
                                      code,
                                      nameOf,
                                    ) || "未命名标的"}
                                  </span>
                                </div>
                              </td>
                              <td>
                                <span
                                  className="candidate-sector"
                                  title={sectorText}
                                >
                                  {sectorText}
                                </span>
                              </td>
                              <td>
                                <Tag
                                  color={
                                    row.classification === "confirmed_entry"
                                      ? "blue"
                                      : "grey"
                                  }
                                >
                                  {textValue(
                                    row.classification,
                                    textValue(row.setup_status, "未分类"),
                                  )}
                                </Tag>
                              </td>
                              <td>
                                {reasons.length ? (
                                  <div className="overview-reason-cell">
                                    <Tooltip title={primaryReason}>
                                      <Tag className="overview-reason-tag">
                                        {primaryReason}
                                      </Tag>
                                    </Tooltip>
                                    {extraReasons.length ? (
                                      <Tooltip
                                        title={extraReasons
                                          .map((r) => labelOf(r))
                                          .join("；")}
                                      >
                                        <span className="reason-more-chip">
                                          +{extraReasons.length}
                                        </span>
                                      </Tooltip>
                                    ) : null}
                                  </div>
                                ) : (
                                  <span className="overview-empty-dash">—</span>
                                )}
                              </td>
                            </tr>
                          );
                        })}
                      </tbody>
                    </table>
                  </div>
                  {filteredCandidates.length > 10 ? (
                    <div className="table-expand-footer">
                      <Button
                        type="tertiary"
                        size="small"
                        onClick={() => setExpanded((prev) => !prev)}
                      >
                        {expanded
                          ? "收起至前 10 只"
                          : `展开其余 ${hiddenCount} 只候选`}
                      </Button>
                    </div>
                  ) : null}
                </>
              ) : (
                <Empty description="当前筛选条件下没有候选" />
              )}
            </Card>

            {reasonCodes.length ? (
              <Banner
                className="conflict-banner"
                type="info"
                title="完整性原因"
                description={displayList(reasonCodes, "；")}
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

          <aside className="overview-cockpit-side">
            <Card
              className="terminal-card decision-card"
              title={
                <div className="card-title-row">
                  <span>执行计划</span>
                  <span className="card-title-note">最终计划</span>
                </div>
              }
            >
              <div className="action-block">
                <div className="action-block-head">
                  <div className="action-main">
                    <span className="action-eyebrow">执行结论</span>
                    <strong className="action-title">
                      {textValue(execution.action_type, "未提供")}
                    </strong>
                  </div>
                  {execution.executable === true ? (
                    <Tag color="green">可执行</Tag>
                  ) : (
                    <Tag color="grey">不可执行</Tag>
                  )}
                </div>
                <span className="action-subtext">板块状态：{sectorLabel}</span>
                {stringList(execution.reason_codes).length ? (
                  <div className="action-reasons">
                    {stringList(execution.reason_codes).map((code) => (
                      <Tag key={code} color="orange">
                        {labelOf(code)}
                      </Tag>
                    ))}
                  </div>
                ) : null}
              </div>
              <div className="action-block">
                <span className="action-eyebrow">资金与 T+1 边界</span>
                <div className="mini-stat-grid">
                  <div>
                    <span>可用资金</span>
                    <strong>
                      {formatCleanNumber(constraints.cash_available, "未提供")}
                    </strong>
                  </div>
                  <div>
                    <span>可卖</span>
                    <strong>
                      {formatCleanNumber(constraints.sellable_quantity, "0")} 股
                    </strong>
                  </div>
                  <div>
                    <span>今日锁定</span>
                    <strong>
                      {formatCleanNumber(constraints.locked_quantity, "0")} 股
                    </strong>
                  </div>
                </div>
              </div>
            </Card>
            <TodayRunsCard />
          </aside>
        </div>
      </div>
    </PageFrame>
  );
}
