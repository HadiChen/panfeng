import { ArrowRightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import {
  CandidateMatrix,
  matrixCandidate,
} from "../components/decision/CandidateMatrix";
import { ConflictResolutionCard } from "../components/decision/ConflictResolutionCard";
import {
  DecisionAnswerBar,
  DecisionBlockers,
} from "../components/decision/DecisionAnswer";
import { PriceLevels } from "../components/decision/PriceLevels";
import { SetupConditionList } from "../components/decision/SetupConditionList";
import { StageTimeline } from "../components/decision/StageTimeline";
import { SourceGateBadge } from "../components/SourceGateBadge";
import { SymbolCode, useSymbolNames } from "../components/SymbolCode";
import {
  formatAmount,
  formatPrice,
  formatSignedPercent,
  resolveSymbolName,
} from "../display";
import { fieldExplanation, stageExplanation } from "../display/labels";
import {
  Banner,
  Button,
  Card,
  Descriptions,
  Empty,
  SideSheet,
  Space,
  Table,
  Tabs,
  Tag,
  Tooltip,
  Typography,
} from "../ui";
import {
  asRecord,
  displayCell,
  displayList,
  EmptyState,
  ErrorState,
  fieldLabel,
  isNotFound,
  LoadingState,
  labelOf,
  PageFrame,
  stringList,
  textValue,
} from "./shared";

function jsonText(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

// 账户字段统一由 fieldLabel 翻译；本地字典只保留 FIELD_LABELS 尚未覆盖的键，
// 避免与统一术语表重复维护（缺失键已列入交付报告）。
const ACCOUNT_LABELS: Record<string, string> = {
  cash_available: "可用现金",
  cash_reserved: "冻结现金",
};

const T1_SCENARIOS: Array<[string, string, string]> = [
  ["high_open", "高开", "T+1场景 高开"],
  ["flat_open", "平开", "T+1场景 平开"],
  ["low_open", "低开", "T+1场景 低开"],
];

function decisionHeading(decision: {
  trade_date?: string | null;
  session?: string | null;
}): string {
  // v2 的 market_state 只有 status 和 trade_date，没有 regime：标题原先读
  // `market_state.regime`，而那个字段在 v2 工件里从来不存在，所以永远显示
  // 兜底文本。改用报告身份 —— 它由 report_id 解析而来，一定有值。
  const parts = [decision.trade_date ?? "", textValue(decision.session, "")];
  const heading = parts.filter(Boolean).join(" · ");
  return heading || "决策包";
}

function asRecordLoose(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function numericValue(value: unknown): number {
  if (typeof value === "number") return value;
  if (typeof value === "string" && value.trim() !== "") return Number(value);
  return Number.NaN;
}

/** 风险覆盖的可显示文本：兼容 {overlay}（真实形状）与 {status}（旧形状）。 */
function riskOverlayText(row: Record<string, unknown>): string {
  const overlay = asRecordLoose(row.risk_overlay);
  return textValue(
    overlay.overlay ?? overlay.status ?? row.risk_overlay,
    "未提供",
  );
}

export function DecisionPage() {
  const routeReportId = useParams().reportId ?? "";
  // 代码 → 名称目录：决策包本身不一定带 name，缺了就查这张表。
  const nameOf = useSymbolNames();
  const query = useQuery(
    routeReportId
      ? dashboardQueries.decision(routeReportId)
      : dashboardQueries.latestDecision(),
  );
  const [selectedCandidate, setSelectedCandidate] = useState<string | null>(
    null,
  );
  useEffect(() => {
    if (routeReportId !== "" || query.data?.report_id) {
      setSelectedCandidate(null);
    }
  }, [query.data?.report_id, routeReportId]);
  const reportId = query.data?.report_id ?? routeReportId;
  const candidateQuery = useQuery(
    dashboardQueries.decisionCandidate(reportId, selectedCandidate ?? ""),
  );
  // 大 JSON 只依赖 decision/candidate 引用；memo 化避免每次整页重渲染
  // 都重新 stringify（SideSheet 打开期间的多次重渲染会让测试显著变慢）。
  const rawDecisionJson = useMemo(
    () => (query.data ? jsonText(query.data) : ""),
    [query.data],
  );
  const candidateJson = useMemo(
    () => (candidateQuery.data ? jsonText(candidateQuery.data.candidate) : ""),
    [candidateQuery.data],
  );
  const matrixRows = useMemo(
    () => (query.data?.strategy_candidates ?? []).map(matrixCandidate),
    [query.data?.strategy_candidates],
  );
  // R-4：市场状态词的原始数字。冻结工件只有 status+trade_date，明细由只读
  // 行情端点按 report_id 的交易日现算；取不到就是 unavailable，不冒充 weak。
  const marketContext = useQuery(dashboardQueries.decisionMarketContext(reportId));

  if (query.isLoading) return <LoadingState label="正在读取决策包" />;
  if (query.isError && isNotFound(query.error, "decision_not_found"))
    return (
      <EmptyState
        title="暂无决策包"
        description="本地还没有可展示的冻结决策包。"
      />
    );
  if (query.isError && isNotFound(query.error, "decision_artifact_missing"))
    return (
      <EmptyState
        title="决策工件不可用"
        description="索引目录存在，但冻结报告工件缺失。"
      />
    );
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );
  if (!query.data) return <Empty title="暂无决策包" />;

  const decision = query.data;
  const candidates = decision.strategy_candidates ?? [];
  const actions = decision.position_actions ?? [];
  const execution = asRecord(decision.execution_plan);
  const t1 = asRecord(decision.t1_plan);
  // The next-day detail lives in ``t1_plan``, one entry per opening, each a
  // bundle of fields.  ``execution.next_day_paths`` does not exist — no
  // backend path emits it — so reading it rendered three permanently empty
  // rows while the e2e mock and the test fixture quietly supplied the field
  // the real payload never carries.
  const integrity = asRecord(decision.data_integrity);
  const blocked = decision.status !== "ready" || execution.executable !== true;
  const market = asRecord(decision.market_state);
  const sector = asRecord(decision.sector_state);
  const sectors = asRecord(sector.sectors);
  const account = asRecord(decision.account_constraints);
  const positions = Array.isArray(account.positions) ? account.positions : [];
  const budgetDecisions = Array.isArray(account.budget_decisions)
    ? account.budget_decisions
    : [];
  const executionPlans = Array.isArray(decision.execution_plans)
    ? decision.execution_plans
    : [];
  const reminders = Array.isArray(decision.behavioral_reminders)
    ? decision.behavioral_reminders
    : [];
  const primaryCandidate = asRecord(candidates[0]);
  const primarySymbol = textValue(
    primaryCandidate.code ??
      primaryCandidate.symbol ??
      primaryCandidate.candidate_id,
    "",
  );
  const primaryName = resolveSymbolName(
    primaryCandidate.name,
    primarySymbol,
    nameOf,
  );
  const candidateStage = textValue(
    primaryCandidate.signal_stage ??
      primaryCandidate.setup_status ??
      primaryCandidate.classification,
    "未分类",
  );
  const candidateRisk = riskOverlayText(primaryCandidate);
  const candidatePrice = numericValue(primaryCandidate.current_price);
  const candidatePressure = numericValue(primaryCandidate.pressure);
  const candidateInvalidation = numericValue(
    primaryCandidate.invalidation_price ?? primaryCandidate.invalidation,
  );
  const hasCandidateLevels = [
    candidatePrice,
    candidatePressure,
    candidateInvalidation,
  ].every((value) => Number.isFinite(value) && value > 0);
  const primaryPath =
    primarySymbol && reportId
      ? `/decisions/${encodeURIComponent(reportId)}/timeseries?symbol=${encodeURIComponent(primarySymbol)}`
      : "";
  return (
    <PageFrame
      title="决策工作台"
      action={
        <div className="page-actions">
          <span className="readonly-chip">不可变 · 只读</span>
          <Button type="tertiary" onClick={() => void query.refetch()}>
            重新读取
          </Button>
        </div>
      }
    >
      <div className="page-stack decision-stack terminal-page">
        <section className="decision-hero" aria-label="决策包摘要">
          <div className="decision-hero-main">
            <span className="eyebrow">决策工作台</span>
            <div className="decision-title-row">
              <Typography.Title heading={1}>
                {decisionHeading(decision)}
              </Typography.Title>
              <DecisionStatusTag value={decision.status} />
            </div>
            <Typography.Text className="decision-report-id">
              {decision.report_id}
            </Typography.Text>
            <div className="decision-hero-actions">
              {primaryPath ? (
                <Link className="primary-action" to={primaryPath}>
                  打开行情图 <ArrowRightOutlined />
                </Link>
              ) : null}
              <span className="decision-mode">
                {decision.research_only && decision.offline
                  ? "本地离线研究"
                  : "仅研究模式"}
              </span>
            </div>
          </div>
          <div className="decision-hero-meta">
            <span className="meta-label">市场 / 板块</span>
            <strong>{textValue(market.status, "unknown")}</strong>
            <span>{textValue(sector.stage ?? sector.status, "unknown")}</span>
            <span className="meta-label">动作边界</span>
            <strong
              className={execution.executable === true ? "is-up" : "is-down"}
            >
              {execution.executable === true ? "可执行" : "不可执行"}
            </strong>
            <span>{textValue(execution.action_type, "no_action")}</span>
            {typeof decision.pipeline_stage === "string" ? (
              <>
                <span className="meta-label">审阅阶段</span>
                <span>{textValue(decision.pipeline_stage, "unknown")}</span>
              </>
            ) : null}
          </div>
        </section>

        <DecisionAnswerBar verdict={decision.verdict} />
        <DecisionBlockers
          blockers={decision.blockers}
          verdictAvailable={Boolean(decision.verdict)}
        />

        {blocked ? (
          <Banner
            type="warning"
            title="当前决策不可执行"
            description={
              displayList(execution.reason_codes, "；") ||
              "冻结证据或执行门槛未满足，页面不会升级动作状态。"
            }
            closeIcon={null}
          />
        ) : null}

        <section className="decision-candidate-brief" aria-label="首要候选摘要">
          <div className="candidate-brief-identity">
            <span className="section-kicker">首选候选</span>
            <strong>{primarySymbol || "暂无候选"}</strong>
            <span>
              {primaryName ||
                textValue(primaryCandidate.candidate_id, "候选身份未提供")}
            </span>
          </div>
          <dl className="candidate-brief-metrics">
            <div>
              <dt>阶段</dt>
              <dd>{candidateStage}</dd>
            </div>
            <div>
              <dt>风险覆盖</dt>
              <dd>{candidateRisk}</dd>
            </div>
            <div>
              <dt>当前 / 压力 / 失效</dt>
              <dd>
                {hasCandidateLevels
                  ? `${formatPrice(candidatePrice)} / ${formatPrice(candidatePressure)} / ${formatPrice(candidateInvalidation)}`
                  : "证据未提供"}
              </dd>
            </div>
            <div>
              <dt>执行边界</dt>
              <dd>{execution.executable === true ? "可执行" : "不可执行"}</dd>
            </div>
          </dl>
          {primaryPath ? (
            <Link className="brief-action" to={primaryPath}>
              进入行情 <ArrowRightOutlined />
            </Link>
          ) : null}
        </section>

        <div className="decision-facts">
          <Card title="市场与板块" className="terminal-card">
            <Descriptions>
              <Descriptions.Item itemKey="市场状态">
                <Tooltip title={textValue(market.note, "")}>
                  <span className="market-status-value">
                    {textValue(market.status, "unknown")}
                    {market.recheckable === false &&
                    !marketContext.data?.benchmarks?.length ? (
                      <span className="recheck-flag">· 不可复核</span>
                    ) : null}
                  </span>
                </Tooltip>
              </Descriptions.Item>
              <Descriptions.Item itemKey="市场交易日">
                {textValue(market.trade_date)}
              </Descriptions.Item>
              <Descriptions.Item itemKey="板块阶段">
                {textValue(sector.stage, "unknown")}
              </Descriptions.Item>
            </Descriptions>
            {marketContext.data?.benchmarks?.length ? (
              <details className="market-evidence-details">
                <summary>展开市场基准 close / MA20 / MA60</summary>
                <table className="market-evidence-table">
                  <thead>
                    <tr>
                      <th scope="col">基准</th>
                      <th scope="col">收盘</th>
                      <th scope="col">MA20</th>
                      <th scope="col">MA60</th>
                      <th scope="col">判定</th>
                    </tr>
                  </thead>
                  <tbody>
                    {marketContext.data.benchmarks.map((row) => (
                      <tr key={row.thscode}>
                        <td>{row.thscode}</td>
                        <td>{formatPrice(row.close)}</td>
                        <td>{formatPrice(row.ma20)}</td>
                        <td>{formatPrice(row.ma60)}</td>
                        <td>{row.status ? labelOf(row.status) : "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            ) : null}
            {Object.keys(sectors).length ? (
              <section
                className="decision-sector-list"
                aria-label="板块状态明细"
              >
                {Object.entries(sectors).map(([id, stage]) => {
                  const stageStr = String(stage);
                  const secName = nameOf(id) ?? "";
                  const explanation = stageExplanation(stageStr);
                  const detail = asRecordLoose(
                    asRecordLoose(sector.details)[id],
                  );
                  const dayChange = detail.day_change_pct;
                  return (
                    <span className="decision-sector-row" key={id}>
                      <code>{id}</code>
                      {secName ? (
                        <span className="decision-sector-name">{secName}</span>
                      ) : null}
                      {typeof dayChange === "number" &&
                      Number.isFinite(dayChange) ? (
                        <span className="sector-day-change">
                          {formatSignedPercent(dayChange)}
                        </span>
                      ) : null}
                      <Tooltip title={explanation}>
                        <Tag
                          color={
                            stageStr === "retreat" || stageStr === "breakdown"
                              ? "red"
                              : stageStr === "pre_launch" ||
                                  stageStr === "rotation"
                                ? "orange"
                                : "green"
                          }
                        >
                          {textValue(stage, "unknown")}
                        </Tag>
                      </Tooltip>
                    </span>
                  );
                })}
              </section>
            ) : null}
          </Card>
          <Card title="账户约束与预算" className="terminal-card">
            <Descriptions>
              {Object.entries(account).map(([key, value]) => {
                if (Array.isArray(value)) return null;
                const label = ACCOUNT_LABELS[key] ?? fieldLabel(key);
                const tip = fieldExplanation(key);
                const itemKey: ReactNode = tip ? (
                  <Tooltip title={tip}>
                    <span className="field-tip-trigger">{label}</span>
                  </Tooltip>
                ) : (
                  label
                );
                return (
                  <Descriptions.Item itemKey={itemKey} key={key}>
                    {textValue(value, "0")}
                  </Descriptions.Item>
                );
              })}
            </Descriptions>
          </Card>
        </div>

        <Card title="冲突与生命周期" className="terminal-card">
          <Descriptions>
            {Object.entries(asRecord(decision.lifecycle_scope)).map(
              ([key, value]) => (
                <Descriptions.Item itemKey={fieldLabel(key)} key={key}>
                  {textValue(value, "-")}
                </Descriptions.Item>
              ),
            )}
          </Descriptions>
          <ConflictResolutionCard resolutions={decision.conflict_resolutions} />
        </Card>

        <Tabs
          type="line"
          defaultActiveKey="candidates"
          className="terminal-tabs"
        >
          <Tabs.TabPane tab="候选" itemKey="candidates" forceRender>
            {matrixRows.length ? (
              <section
                className="decision-matrix-section"
                aria-label="候选速览"
              >
                <CandidateMatrix
                  candidates={matrixRows}
                  selectedId={selectedCandidate}
                  onSelect={setSelectedCandidate}
                />
                <Typography.Text type="tertiary">
                  点击行查看该候选的完整证据；下方为逐只详情。
                </Typography.Text>
              </section>
            ) : null}
            {candidates.length ? (
              <div className="decision-candidate-cards">
                {candidates.map((raw, index) => {
                  const row = asRecordLoose(raw);
                  const id = textValue(
                    row.candidate_id ?? row.code ?? row.symbol,
                    "",
                  );
                  const code = textValue(
                    row.code ?? row.symbol ?? row.candidate_id,
                    "",
                  );
                  const name = resolveSymbolName(row.name, code, nameOf);
                  const overlay = asRecordLoose(row.risk_overlay);
                  const snapshot = asRecordLoose(row.risk_snapshot);
                  const structure = asRecordLoose(row.structure_snapshot);
                  const evidence = Array.isArray(row.evidence)
                    ? row.evidence
                    : [];
                  const riskFlags: Array<[string, unknown]> = [
                    ["顶部结构", snapshot.top_structure ?? row.top_structure],
                    [
                      "高量滞涨",
                      snapshot.high_volume_stalling ?? row.high_volume_stalling,
                    ],
                    [
                      "顶背离",
                      snapshot.bearish_divergence ?? row.bearish_divergence,
                    ],
                    [
                      "加速风险",
                      snapshot.acceleration_risk ?? row.acceleration_risk,
                    ],
                    ["低风险入场错失", row.missed_low_risk_entry],
                  ];
                  return (
                    <Card
                      title={`${code}${name && name !== code ? ` · ${name}` : ""}`}
                      className="terminal-card decision-candidate-card"
                      key={id || index}
                      aria-label={`候选 ${code}`}
                    >
                      <Descriptions>
                        <Descriptions.Item itemKey="候选 ID">
                          {textValue(id, "未提供")}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="策略">
                          {textValue(row.strategy_id, "未提供")}
                          {typeof row.strategy_version === "string"
                            ? `@${row.strategy_version}`
                            : ""}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="角色">
                          {textValue(row.role, "未提供")}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="分类（原始）">
                          {textValue(row.classification, "未提供")}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="分类（resolved）">
                          {textValue(
                            row.resolved_classification ?? row.classification,
                            "未提供",
                          )}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="信号阶段">
                          {textValue(
                            row.signal_stage ?? row.setup_status,
                            "未提供",
                          )}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="结构">
                          {textValue(
                            structure.structure_rule ??
                              row.structure_rule ??
                              row.structure_stage,
                            "未提供",
                          )}
                          {typeof structure.structure_transition === "string"
                            ? ` · ${labelOf(structure.structure_transition)}`
                            : ""}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="板块">
                          {textValue(row.sector_id, "未提供")}
                          {typeof row.sector_stage === "string"
                            ? ` · ${labelOf(row.sector_stage)}`
                            : ""}
                        </Descriptions.Item>
                        <Descriptions.Item itemKey="市场状态">
                          {textValue(row.market_regime, "未提供")}
                        </Descriptions.Item>
                      </Descriptions>

                      <PriceLevels candidate={row} />

                      <section
                        className="decision-candidate-section"
                        // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
                        tabIndex={0}
                      >
                        <Typography.Text className="decision-section-label">
                          形态条件清单
                        </Typography.Text>
                        <SetupConditionList evaluation={row.setup_evaluation} />
                      </section>

                      <section
                        className="decision-candidate-section"
                        // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
                        tabIndex={0}
                      >
                        <Typography.Text className="decision-section-label">
                          阶段流水
                        </Typography.Text>
                        <StageTimeline history={row.transition_history} />
                      </section>

                      <section
                        className="decision-candidate-section"
                        // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
                        tabIndex={0}
                      >
                        <Typography.Text className="decision-section-label">
                          风险与纪律标记
                        </Typography.Text>
                        <div className="decision-risk-flags">
                          <span>
                            风险覆盖：
                            <Tag color="orange">
                              {textValue(
                                overlay.overlay ?? overlay.status,
                                "未提供",
                              )}
                            </Tag>
                          </span>
                          {overlay.hard_veto === true ? (
                            <Tag color="red">硬否决</Tag>
                          ) : null}
                          {typeof overlay.action_before === "string" &&
                          typeof overlay.action_after === "string" ? (
                            <span>
                              动作：{labelOf(overlay.action_before)} →{" "}
                              {labelOf(overlay.action_after)}
                            </span>
                          ) : null}
                          {stringList(overlay.reason_codes).length ? (
                            <span>{displayList(overlay.reason_codes)}</span>
                          ) : null}
                          {row.no_chase === true ? (
                            <Tag color="orange">禁追</Tag>
                          ) : null}
                          {riskFlags
                            .filter(([, value]) => value !== undefined)
                            .map(([label, value]) => (
                              <span key={label}>
                                {label}：
                                {value === true ? (
                                  <Tag color="red">是</Tag>
                                ) : value === false ? (
                                  <Tag color="grey">否</Tag>
                                ) : (
                                  textValue(value, "未提供")
                                )}
                              </span>
                            ))}
                        </div>
                      </section>

                      {evidence.length ? (
                        <section
                          className="decision-candidate-section"
                          // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
                          tabIndex={0}
                        >
                          <Typography.Text className="decision-section-label">
                            证据条目
                          </Typography.Text>
                          <Table
                            rowKey={(row2: Record<string, unknown>) =>
                              textValue(row2.evidence_id, `ev-${index}`)
                            }
                            dataSource={evidence as Record<string, unknown>[]}
                            pagination={false}
                            columns={[
                              {
                                title: "证据 ID",
                                dataIndex: "evidence_id",
                                render: (value: unknown) => displayCell(value),
                              },
                              {
                                title: "类型",
                                dataIndex: "kind",
                                render: (value: unknown) => displayCell(value),
                              },
                              {
                                title: "状态",
                                dataIndex: "status",
                                render: (value: unknown) => displayCell(value),
                              },
                              {
                                title: "置信度",
                                dataIndex: "confidence",
                                render: (value: unknown) => displayCell(value),
                              },
                              {
                                title: "硬约束",
                                dataIndex: "is_hard_constraint",
                                render: (value: unknown) => displayCell(value),
                              },
                            ]}
                          />
                        </section>
                      ) : null}

                      <Space>
                        {id ? (
                          <Button
                            type="tertiary"
                            size="small"
                            onClick={() => setSelectedCandidate(id)}
                          >
                            查看证据
                          </Button>
                        ) : null}
                        {code ? (
                          <Link
                            to={`/decisions/${encodeURIComponent(reportId)}/timeseries?symbol=${encodeURIComponent(code)}`}
                          >
                            时序
                          </Link>
                        ) : null}
                      </Space>
                    </Card>
                  );
                })}
              </div>
            ) : (
              <Empty description="没有候选" />
            )}
          </Tabs.TabPane>

          <Tabs.TabPane tab="执行与 T+1" itemKey="execution" forceRender>
            <div className="decision-columns">
              <Card title="全局执行计划" className="terminal-card">
                <Descriptions>
                  <Descriptions.Item itemKey="动作">
                    {textValue(execution.action_type)}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="规范动作">
                    {textValue(
                      execution.canonical_action ?? execution.action_type,
                    )}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="规范对象">
                    {decision.canonical_objects
                      .map((item) => textValue(item.object_id, ""))
                      .filter(Boolean)
                      .join("、") || "-"}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="入场区间">
                    {jsonText(execution.entry_band ?? null)}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="禁追">
                    {execution.no_chase === true ? "是" : "否"}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="压力位">
                    {textValue(execution.pressure)}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="失效位">
                    {textValue(execution.invalidation)}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="计划数量">
                    {textValue(execution.size, "0")} 股
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="可执行">
                    <Tag
                      color={execution.executable === true ? "green" : "grey"}
                    >
                      {execution.executable === true ? "可执行" : "不可执行"}
                    </Tag>
                  </Descriptions.Item>
                </Descriptions>
              </Card>
              <Card title="T+1 三场景" className="terminal-card">
                {T1_SCENARIOS.map(([key, label, ariaLabel]) => {
                  const value = t1[key];
                  const record = asRecordLoose(value);
                  return (
                    <section
                      className="decision-t1-scenario"
                      key={key}
                      aria-label={ariaLabel}
                    >
                      <Typography.Text strong>{label}</Typography.Text>
                      {value === undefined || value === null ? (
                        <span className="decision-missing">未提供</span>
                      ) : typeof value === "string" ? (
                        <span>{value}</span>
                      ) : (
                        <dl className="decision-t1-fields">
                          {Object.entries(record).map(([field, text]) => (
                            <div key={field}>
                              <dt>{fieldLabel(field)}</dt>
                              <dd>{textValue(text, "-")}</dd>
                            </div>
                          ))}
                        </dl>
                      )}
                    </section>
                  );
                })}
                <Descriptions>
                  <Descriptions.Item itemKey="盘中证据">
                    <SourceGateBadge
                      value={textValue(
                        execution.intraday_evidence_status,
                        "unknown",
                      )}
                    />
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="可卖数量">
                    {textValue(execution.sellable_quantity, "0")} 股
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="今日锁定">
                    {textValue(execution.locked_quantity, "0")} 股
                  </Descriptions.Item>
                </Descriptions>
              </Card>
            </div>
            <Card title="每标的执行计划" className="terminal-card">
              <section aria-label="每标的执行计划">
                {executionPlans.length ? (
                  <div className="decision-plan-list">
                    {executionPlans.map((raw, index) => {
                      const entry = asRecordLoose(raw);
                      const plan = asRecordLoose(entry.plan);
                      const conditions = asRecordLoose(
                        plan.strategy_conditions,
                      );
                      const band = asRecordLoose(plan.entry_band);
                      return (
                        <div
                          className="decision-plan-row"
                          key={textValue(entry.symbol, `plan-${index}`)}
                        >
                          <div className="decision-plan-head">
                            <code>{textValue(entry.symbol, "-")}</code>
                            <Tag
                              color={
                                plan.executable === true ? "green" : "grey"
                              }
                            >
                              {textValue(plan.action_type, "no_action")}
                            </Tag>
                            {typeof plan.order_side === "string" ? (
                              <Tag color="blue">{labelOf(plan.order_side)}</Tag>
                            ) : null}
                          </div>
                          <dl className="decision-plan-fields">
                            <div>
                              <dt>{fieldLabel("order_side")}</dt>
                              <dd>{textValue(plan.order_side, "-")}</dd>
                            </div>
                            <div>
                              <dt>{fieldLabel("size")}</dt>
                              <dd>{textValue(plan.size, "0")}</dd>
                            </div>
                            <div>
                              <dt>{fieldLabel("position_ratio")}</dt>
                              <dd>
                                {plan.position_ratio === null ||
                                plan.position_ratio === undefined
                                  ? "-"
                                  : textValue(plan.position_ratio)}
                              </dd>
                            </div>
                            <div>
                              <dt>
                                {fieldLabel("pressure")} /{" "}
                                {fieldLabel("invalidation")}
                              </dt>
                              <dd>
                                {textValue(plan.pressure, "-")} /{" "}
                                {textValue(plan.invalidation, "-")}
                              </dd>
                            </div>
                            <div>
                              <dt>{fieldLabel("trigger_price")}</dt>
                              <dd>{textValue(plan.trigger_price, "-")}</dd>
                            </div>
                            <div>
                              <dt>{fieldLabel("entry_band")}</dt>
                              <dd>
                                {band.low !== undefined
                                  ? `${textValue(band.low)} – ${textValue(band.high)}`
                                  : "-"}
                              </dd>
                            </div>
                            <div>
                              <dt>{fieldLabel("next_day_plan")}</dt>
                              <dd>{textValue(plan.next_day_plan, "-")}</dd>
                            </div>
                            <div>
                              <dt>{fieldLabel("no_chase")}</dt>
                              <dd>{plan.no_chase === true ? "是" : "否"}</dd>
                            </div>
                          </dl>
                          <p className="decision-plan-conditions">
                            必选：
                            {(Array.isArray(conditions.required)
                              ? displayList(conditions.required)
                              : "") || "-"}{" "}
                            · 辅助：
                            {(Array.isArray(conditions.supporting)
                              ? displayList(conditions.supporting)
                              : "") || "-"}{" "}
                            · 否决：
                            {(Array.isArray(conditions.veto)
                              ? displayList(conditions.veto)
                              : "") || "-"}
                          </p>
                          {stringList(plan.reason_codes).length ? (
                            <p className="decision-plan-reasons">
                              {displayList(plan.reason_codes, " · ")}
                            </p>
                          ) : null}
                        </div>
                      );
                    })}
                  </div>
                ) : (
                  <Empty description="工件没有每标的执行计划段" />
                )}
              </section>
            </Card>
          </Tabs.TabPane>

          <Tabs.TabPane tab="持仓与预算" itemKey="holdings" forceRender>
            {!positions.length ? (
              <div className="decision-empty-account">
                <Typography.Text>
                  空仓，可用现金{" "}
                  {formatAmount(Number(account.cash_available ?? 0))}
                  ，单笔风险预算{" "}
                  {formatAmount(Number(account.risk_budget ?? 0))}。
                </Typography.Text>
              </div>
            ) : null}
            <Card title="持仓明细" className="terminal-card">
              <section aria-label="持仓明细">
                {positions.length ? (
                  <Table
                    rowKey={(row: Record<string, unknown>) =>
                      textValue(row.symbol, `pos-${String(row.role ?? "")}`)
                    }
                    dataSource={positions as Record<string, unknown>[]}
                    pagination={false}
                    columns={[
                      {
                        title: "标的",
                        dataIndex: "symbol",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "角色",
                        dataIndex: "role",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "总数量",
                        dataIndex: "total_quantity",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "可卖",
                        dataIndex: "sellable_quantity",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "锁定",
                        dataIndex: "locked_quantity",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "策略",
                        dataIndex: "strategy_id",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "批次",
                        render: (_v: unknown, row: Record<string, unknown>) =>
                          Array.isArray(row.lot_ids)
                            ? `${row.lot_ids.length} 批`
                            : "-",
                      },
                    ]}
                  />
                ) : null}
              </section>
            </Card>
            <Card title="预算决策" className="terminal-card">
              <section aria-label="预算决策">
                {budgetDecisions.length ? (
                  <Table
                    rowKey={(row: Record<string, unknown>) =>
                      textValue(
                        row.symbol ?? row.decision_id,
                        `budget-${String(row.status ?? "")}`,
                      )
                    }
                    dataSource={budgetDecisions as Record<string, unknown>[]}
                    pagination={false}
                    columns={[
                      {
                        title: "标的",
                        dataIndex: "symbol",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "状态",
                        render: (_v: unknown, row: Record<string, unknown>) => (
                          <Tag
                            color={row.status === "approved" ? "green" : "red"}
                          >
                            {textValue(row.status, "unknown")}
                          </Tag>
                        ),
                      },
                      {
                        title: "申报数量",
                        dataIndex: "proposed_quantity",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "现金变动",
                        dataIndex: "cash_delta",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "敞口变动",
                        dataIndex: "exposure_delta",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "约束上限",
                        dataIndex: "binding_cap",
                        render: (value: unknown) => displayCell(value),
                      },
                      {
                        title: "理由",
                        render: (_v: unknown, row: Record<string, unknown>) =>
                          stringList(row.reason_codes).length
                            ? displayList(row.reason_codes, " · ")
                            : "-",
                      },
                    ]}
                  />
                ) : (
                  <Empty description="工件没有预算决策段" />
                )}
              </section>
            </Card>
          </Tabs.TabPane>

          <Tabs.TabPane tab="最终动作" itemKey="final-actions" forceRender>
            <Card title="持仓动作" className="terminal-card">
              {actions.length ? (
                <Table
                  rowKey={(row) => `${row?.action_type}-${row?.code ?? ""}`}
                  dataSource={actions}
                  pagination={false}
                  columns={[
                    {
                      title: "动作",
                      dataIndex: "action_type",
                      render: (value: unknown) => displayCell(value),
                    },
                    {
                      title: "标的",
                      dataIndex: "code",
                      render: (value: unknown) => (
                        <SymbolCode code={textValue(value, "")} />
                      ),
                    },
                    {
                      title: "分类",
                      dataIndex: "classification",
                      render: (value: unknown) => displayCell(value),
                    },
                    {
                      title: "可执行",
                      render: (
                        _value: unknown,
                        row: Record<string, unknown>,
                      ) => (
                        <Tag
                          color={row?.executable === true ? "green" : "grey"}
                        >
                          {row?.executable === true ? "可执行" : "不可执行"}
                        </Tag>
                      ),
                    },
                    {
                      title: "理由",
                      render: (
                        _value: unknown,
                        row: Record<string, unknown>,
                      ) =>
                        stringList(row?.reason_codes).length
                          ? displayList(row?.reason_codes, " · ")
                          : "-",
                    },
                  ]}
                />
              ) : (
                <Empty description="没有持仓动作" />
              )}
            </Card>
          </Tabs.TabPane>

          <Tabs.TabPane tab="审计" itemKey="audit" forceRender>
            <Card title="数据完整性" className="terminal-card">
              <Descriptions>
                <Descriptions.Item itemKey="状态">
                  {textValue(integrity.status, "unknown")}
                </Descriptions.Item>
                <Descriptions.Item itemKey="证据引用">
                  {decision.evidence_refs.length ? (
                    <ul className="decision-evidence-ref-list">
                      {decision.evidence_refs.map((ref) => (
                        <li key={ref}>{textValue(ref, ref)}</li>
                      ))}
                    </ul>
                  ) : (
                    "-"
                  )}
                </Descriptions.Item>
              </Descriptions>
              <div className="decision-gate-list">
                {Object.entries(asRecord(integrity.source_gates)).map(
                  ([key, rawGate]) => {
                    const gate = asRecordLoose(rawGate);
                    return (
                      <div className="decision-gate-row" key={key}>
                        <code>{fieldLabel(key)}</code>
                        <SourceGateBadge
                          value={textValue(gate.status, "unknown")}
                        />
                        <span>{gate.allowed === true ? "允许" : "阻断"}</span>
                        <span>{textValue(gate.reason)}</span>
                      </div>
                    );
                  },
                )}
              </div>
            </Card>
            <Card title="复盘钩子与迁移" className="terminal-card">
              <Descriptions>
                {Object.entries(asRecord(decision.review_hooks)).map(
                  ([key, value]) => (
                    <Descriptions.Item itemKey={fieldLabel(key)} key={key}>
                      {textValue(value, "-")}
                    </Descriptions.Item>
                  ),
                )}
              </Descriptions>
              <StageTimeline history={decision.transition_history} />
            </Card>
            <Card title="行为纪律提醒" className="terminal-card">
              <section aria-label="行为纪律提醒">
                {reminders.length ? (
                  <ul className="decision-reminder-list">
                    {reminders.map((raw, index) => {
                      const item = asRecordLoose(raw);
                      return (
                        <li
                          className="decision-reminder-row"
                          // 冻结工件行：内容即身份且永不重排，用内容摘要作 key。
                          key={JSON.stringify(raw)}
                          aria-label={`行为提醒 ${index + 1}`}
                        >
                          <div className="decision-reminder-head">
                            <Tag color="orange">
                              {textValue(item.kind, "unknown")}
                            </Tag>
                            <code>{textValue(item.trigger, "未提供")}</code>
                          </div>
                          {typeof item.counter_evidence === "string" ? (
                            <p>{item.counter_evidence}</p>
                          ) : null}
                          <p className="decision-reminder-refs">
                            {[
                              item.evidence,
                              item.invalidation_ref,
                              item.next_day_plan_ref,
                            ]
                              .filter(
                                (ref): ref is string => typeof ref === "string",
                              )
                              .join(" · ")}
                          </p>
                        </li>
                      );
                    })}
                  </ul>
                ) : (
                  <Empty description="工件没有行为纪律提醒段" />
                )}
              </section>
            </Card>
          </Tabs.TabPane>

          <Tabs.TabPane tab="原始 DTO" itemKey="raw" forceRender>
            <Card title="冻结 DTO" className="terminal-card">
              <pre
                className="decision-json"
                // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动 JSON 区域可聚焦
                tabIndex={0}
              >
                {rawDecisionJson}
              </pre>
            </Card>
          </Tabs.TabPane>
        </Tabs>
      </div>
      <SideSheet
        title={<h2>候选证据</h2>}
        aria-label="候选证据"
        visible={Boolean(selectedCandidate)}
        onCancel={() => setSelectedCandidate(null)}
        placement="right"
        width={520}
      >
        {candidateQuery.isLoading ? (
          <LoadingState label="正在读取候选证据" />
        ) : null}
        {candidateQuery.isError ? (
          <ErrorState error={candidateQuery.error} />
        ) : null}
        {candidateQuery.data ? (
          <div className="candidate-side-sheet-content">
            <Typography.Title heading={5}>
              {candidateQuery.data.candidate_id}
            </Typography.Title>
            <pre
              className="decision-json"
              // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动 JSON 区域可聚焦
              tabIndex={0}
            >
              {candidateJson}
            </pre>
            <Typography.Text type="tertiary">
              {(candidateQuery.data.evidence_refs ?? []).length ? (
                <ul className="decision-evidence-ref-list">
                  {(candidateQuery.data.evidence_refs ?? []).map((ref) => (
                    <li key={ref}>{textValue(ref, ref)}</li>
                  ))}
                </ul>
              ) : (
                "没有额外证据引用"
              )}
            </Typography.Text>
            <Link to={`/reports/${encodeURIComponent(reportId)}`}>
              查看对应日报索引
            </Link>
          </div>
        ) : null}
      </SideSheet>
    </PageFrame>
  );
}
