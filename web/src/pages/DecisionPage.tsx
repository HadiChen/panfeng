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
import { CandidateTradingInsights } from "../components/decision/CandidateTradingInsights";
import { ConflictResolutionCard } from "../components/decision/ConflictResolutionCard";
import {
  DecisionAnswerBar,
  DecisionBlockers,
} from "../components/decision/DecisionAnswer";
import { PriceLevels } from "../components/decision/PriceLevels";
import { SetupConditionList } from "../components/decision/SetupConditionList";
import { StageTimeline } from "../components/decision/StageTimeline";
import { SourceGateBadge } from "../components/SourceGateBadge";
import {
  SymbolCode,
  SymbolName,
  useSymbolNames,
} from "../components/SymbolCode";
import {
  formatAmount,
  formatCleanNumber,
  formatPrice,
  formatRatio,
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
  Input,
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

function formatEntryBand(value: unknown): string {
  if (Array.isArray(value) && value.length >= 2) {
    const low = numericValue(value[0]);
    const high = numericValue(value[1]);
    if (Number.isFinite(low) && Number.isFinite(high)) {
      return `${formatPrice(low)} – ${formatPrice(high)}`;
    }
  }
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const band = value as Record<string, unknown>;
    const low = numericValue(band.low);
    const high = numericValue(band.high);
    if (Number.isFinite(low) && Number.isFinite(high)) {
      return `${formatPrice(low)} – ${formatPrice(high)}`;
    }
  }
  return "—";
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

/**
 * R-5 / 7.4：候选详情的**单一形状校验入口**。
 *
 * 详情端点的 ``candidate`` 是冻结 DTO 的 ``dict[str, Any]``（后端刻意保留完整
 * 字段，不逐字段重算）。这里一次性把形状收口成强类型视图；下面的渲染层只读
 * 视图字段，不再出现散落的 ``asRecordLoose`` 兜底链。缺失一律 null / 空数组，
 * 由展示工具统一降级为「未提供」——不猜、不补默认值。
 */
interface CandidateDetailView {
  id: string | null;
  code: string | null;
  name: string | null;
  strategyId: string | null;
  strategyVersion: string | null;
  role: string | null;
  classification: string | null;
  resolvedClassification: string | null;
  signalStage: string | null;
  structureRule: string | null;
  structureTransition: string | null;
  sectorId: string | null;
  sectorStage: string | null;
  marketRegime: string | null;
  setupEvaluation: unknown;
  transitionHistory: unknown;
  /** PriceLevels 自带字段校验，需要完整候选对象。 */
  raw: Record<string, unknown>;
  overlay: {
    status: string | null;
    hardVeto: boolean;
    actionBefore: string | null;
    actionAfter: string | null;
    reasonCodes: string[];
  };
  riskFlags: Array<{ label: string; value: boolean | string }>;
  evidence: unknown[];
  noChase: boolean;
}

function parseCandidateDetail(value: unknown): CandidateDetailView | null {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    return null;
  }
  const row = value as Record<string, unknown>;
  const str = (item: unknown): string | null =>
    typeof item === "string" && item.trim() !== "" ? item : null;
  const rec = (item: unknown): Record<string, unknown> =>
    typeof item === "object" && item !== null && !Array.isArray(item)
      ? (item as Record<string, unknown>)
      : {};
  const overlay = rec(row.risk_overlay);
  const snapshot = rec(row.risk_snapshot);
  const structure = rec(row.structure_snapshot);
  const id = str(row.candidate_id) ?? str(row.code) ?? str(row.symbol);
  const riskFlag = (label: string, item: unknown) => ({
    label,
    value: typeof item === "boolean" ? item : str(item),
  });
  const flags = [
    riskFlag("顶部结构", snapshot.top_structure ?? row.top_structure),
    riskFlag(
      "高量滞涨",
      snapshot.high_volume_stalling ?? row.high_volume_stalling,
    ),
    riskFlag("顶背离", snapshot.bearish_divergence ?? row.bearish_divergence),
    riskFlag("加速风险", snapshot.acceleration_risk ?? row.acceleration_risk),
    riskFlag("低风险入场错失", row.missed_low_risk_entry),
  ].filter(
    (flag): flag is { label: string; value: boolean | string } =>
      flag.value !== null,
  );
  return {
    id,
    code: str(row.code) ?? str(row.symbol) ?? id,
    name: str(row.name),
    strategyId: str(row.strategy_id),
    strategyVersion: str(row.strategy_version),
    role: str(row.role),
    classification: str(row.classification),
    resolvedClassification:
      str(row.resolved_classification) ?? str(row.classification),
    signalStage: str(row.signal_stage) ?? str(row.setup_status),
    structureRule:
      str(structure.structure_rule) ??
      str(row.structure_rule) ??
      str(row.structure_stage),
    structureTransition: str(structure.structure_transition),
    sectorId: str(row.sector_id),
    sectorStage: str(row.sector_stage),
    marketRegime: str(row.market_regime),
    setupEvaluation: row.setup_evaluation ?? null,
    transitionHistory: row.transition_history ?? null,
    raw: row,
    overlay: {
      status: str(overlay.overlay) ?? str(overlay.status),
      hardVeto: overlay.hard_veto === true,
      actionBefore: str(overlay.action_before),
      actionAfter: str(overlay.action_after),
      reasonCodes: Array.isArray(overlay.reason_codes)
        ? overlay.reason_codes.filter(
            (item): item is string => typeof item === "string",
          )
        : [],
    },
    riskFlags: flags,
    evidence: Array.isArray(row.evidence) ? row.evidence : [],
    noChase: row.no_chase === true,
  };
}

/** 候选逐只详情：只在抽屉里渲染选中候选，tab 首页保持矩阵一屏可览。 */
function CandidateDetailPanel({
  view,
  nameOf,
  reportId,
}: {
  view: CandidateDetailView;
  nameOf: (thscode: string) => string | null;
  reportId: string;
}) {
  const code = view.code ?? "";
  const name = resolveSymbolName(view.name, code, nameOf);
  return (
    <Card
      title={`${code}${name && name !== code ? ` · ${name}` : ""}`}
      className="terminal-card decision-candidate-card"
      aria-label={`候选 ${code}`}
    >
      <Descriptions>
        <Descriptions.Item itemKey="候选 ID">
          {textValue(view.id, "未提供")}
        </Descriptions.Item>
        <Descriptions.Item itemKey="策略">
          {textValue(view.strategyId, "未提供")}
          {view.strategyVersion ? `@${view.strategyVersion}` : ""}
        </Descriptions.Item>
        <Descriptions.Item itemKey="角色">
          {textValue(view.role, "未提供")}
        </Descriptions.Item>
        <Descriptions.Item itemKey="原始分类">
          {textValue(view.classification, "未提供")}
        </Descriptions.Item>
        <Descriptions.Item itemKey="最终分类">
          {textValue(view.resolvedClassification, "未提供")}
        </Descriptions.Item>
        <Descriptions.Item itemKey="信号阶段">
          {textValue(view.signalStage, "未提供")}
        </Descriptions.Item>
        <Descriptions.Item itemKey="结构">
          {textValue(view.structureRule, "未提供")}
          {view.structureTransition
            ? ` · ${labelOf(view.structureTransition)}`
            : ""}
        </Descriptions.Item>
        <Descriptions.Item itemKey="板块">
          {textValue(view.sectorId, "未提供")}
          {view.sectorStage ? ` · ${labelOf(view.sectorStage)}` : ""}
        </Descriptions.Item>
        <Descriptions.Item itemKey="市场状态">
          {textValue(view.marketRegime, "未提供")}
        </Descriptions.Item>
      </Descriptions>

      <PriceLevels candidate={view.raw} />

      <CandidateTradingInsights candidate={view.raw} />

      <section
        className="decision-candidate-section"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
        tabIndex={0}
      >
        <Typography.Text className="decision-section-label">
          形态条件清单
        </Typography.Text>
        <SetupConditionList evaluation={view.setupEvaluation} />
      </section>

      <section
        className="decision-candidate-section"
        // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
        tabIndex={0}
      >
        <Typography.Text className="decision-section-label">
          阶段流水
        </Typography.Text>
        <StageTimeline history={view.transitionHistory} />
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
            <Tag color="orange">{textValue(view.overlay.status, "未提供")}</Tag>
          </span>
          {view.overlay.hardVeto ? <Tag color="red">硬否决</Tag> : null}
          {view.overlay.actionBefore && view.overlay.actionAfter ? (
            <span>
              动作：{labelOf(view.overlay.actionBefore)} →{" "}
              {labelOf(view.overlay.actionAfter)}
            </span>
          ) : null}
          {view.overlay.reasonCodes.length ? (
            <span>{displayList(view.overlay.reasonCodes)}</span>
          ) : null}
          {view.noChase ? <Tag color="orange">禁追</Tag> : null}
          {view.riskFlags.map((flag) => (
            <span key={flag.label}>
              {flag.label}：
              {flag.value === true ? (
                <Tag color="red">是</Tag>
              ) : flag.value === false ? (
                <Tag color="grey">否</Tag>
              ) : (
                flag.value
              )}
            </span>
          ))}
        </div>
      </section>

      {view.evidence.length ? (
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
              textValue(row2.evidence_id, "ev-0")
            }
            dataSource={view.evidence as Record<string, unknown>[]}
            pagination={false}
            size="small"
            columns={[
              {
                title: "证据维度",
                dataIndex: "kind",
                render: (_value: unknown, row2: Record<string, unknown>) => {
                  const id = textValue(row2.evidence_id, "");
                  const kind = textValue(row2.kind, "");
                  const date = textValue(row2.data_date, "");
                  return (
                    <div className="evidence-dim-cell" title={id || undefined}>
                      <strong>{kind ? labelOf(kind) : "未分类"}</strong>
                      {date ? (
                        <span className="evidence-dim-date">{date}</span>
                      ) : null}
                    </div>
                  );
                },
              },
              {
                title: "来源",
                dataIndex: "source",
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
                render: (value: unknown) =>
                  typeof value === "number"
                    ? formatRatio(value)
                    : displayCell(value),
              },
              {
                title: "约束",
                dataIndex: "is_hard_constraint",
                render: (value: unknown) => (
                  <Tag color={value === true ? "orange" : "grey"}>
                    {value === true ? "硬约束" : "参考"}
                  </Tag>
                ),
              },
            ]}
          />
        </section>
      ) : null}

      {code ? (
        <Space>
          <Link
            to={`/decisions/${encodeURIComponent(reportId)}/timeseries?symbol=${encodeURIComponent(code)}`}
          >
            时序
          </Link>
        </Space>
      ) : null}
    </Card>
  );
}

function numericValue(value: unknown): number {
  if (typeof value === "number") return value;
  if (typeof value === "string" && value.trim() !== "") return Number(value);
  return Number.NaN;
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
  const [candidateSearch, setCandidateSearch] = useState("");
  const [candidateFilter, setCandidateFilter] = useState<
    "all" | "confirmed_entry" | "watch_only"
  >("all");
  const [showAllPlans, setShowAllPlans] = useState(false);
  const [showZeroPositions, setShowZeroPositions] = useState(false);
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
  const detailView = useMemo(
    () => parseCandidateDetail(candidateQuery.data?.candidate),
    [candidateQuery.data?.candidate],
  );
  const matrixRows = useMemo(
    () => (query.data?.strategy_candidates ?? []).map(matrixCandidate),
    [query.data?.strategy_candidates],
  );
  const filteredMatrixRows = useMemo(() => {
    const needle = candidateSearch.trim().toLowerCase();
    return matrixRows.filter((row) => {
      if (candidateFilter !== "all" && row.classification !== candidateFilter) {
        return false;
      }
      if (!needle) return true;
      const name = (nameOf(row.code) ?? "").toLowerCase();
      return row.code.toLowerCase().includes(needle) || name.includes(needle);
    });
  }, [matrixRows, candidateFilter, candidateSearch, nameOf]);
  // R-4：市场状态词的原始数字。冻结工件只有 status+trade_date，明细由只读
  // 行情端点按 report_id 的交易日现算；取不到就是 unavailable，不冒充 weak。
  const marketContext = useQuery(
    dashboardQueries.decisionMarketContext(reportId),
  );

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
  const primaryPath =
    primarySymbol && reportId
      ? `/decisions/${encodeURIComponent(reportId)}/timeseries?symbol=${encodeURIComponent(primarySymbol)}`
      : "";
  const activePositions = positions.filter(
    (pos) => Number(asRecordLoose(pos).total_quantity ?? 0) > 0,
  );
  const zeroPositions = positions.filter(
    (pos) => Number(asRecordLoose(pos).total_quantity ?? 0) <= 0,
  );
  const visiblePositions = showZeroPositions ? positions : activePositions;
  const canonicalIds = decision.canonical_objects
    .map((item) => textValue(item.object_id, ""))
    .filter(Boolean);
  const nonEmptyPlans = executionPlans.filter((raw) => {
    const plan = asRecordLoose(asRecordLoose(raw).plan);
    return plan.executable === true || plan.action_type !== "no_action";
  });
  const visibleExecutionPlans =
    showAllPlans || executionPlans.length <= 8
      ? executionPlans
      : nonEmptyPlans.length > 0
        ? nonEmptyPlans
        : executionPlans.slice(0, 8);
  return (
    <PageFrame
      title="决策工作台"
      action={
        <div className="page-actions">
          <Button type="tertiary" onClick={() => void query.refetch()}>
            重新读取
          </Button>
        </div>
      }
    >
      <div className="page-stack decision-stack terminal-page">
        <section className="decision-summary-card" aria-label="决策包摘要">
          <div className="decision-summary-top">
            <div className="decision-summary-identity">
              <div className="decision-title-row">
                <Typography.Title heading={1}>
                  {decisionHeading(decision)}
                </Typography.Title>
                <DecisionStatusTag value={decision.status} />
                <span className="decision-mode">
                  {decision.research_only && decision.offline
                    ? "本地离线研究"
                    : "仅研究模式"}
                </span>
              </div>
              <details className="tech-meta-details tech-meta-inline">
                <summary>报告编号</summary>
                <code>{decision.report_id}</code>
              </details>
            </div>
            <div className="decision-summary-actions">
              {primaryPath ? (
                <Link className="primary-action" to={primaryPath}>
                  打开行情图 <ArrowRightOutlined />
                </Link>
              ) : null}
            </div>
          </div>
          <div className="decision-summary-body">
            <DecisionAnswerBar verdict={decision.verdict} embedded />
            <div className="decision-hero-meta">
              <div className="hero-meta-item">
                <span className="meta-label">市场 / 板块</span>
                <strong>{textValue(market.status, "unknown")}</strong>
                <span className="hero-meta-sub">
                  {textValue(sector.stage ?? sector.status, "unknown")}
                </span>
              </div>
              <div className="hero-meta-item">
                <span className="meta-label">动作边界</span>
                <strong
                  className={
                    execution.executable === true
                      ? "is-actionable"
                      : "is-neutral"
                  }
                >
                  {execution.executable === true ? "可执行" : "不可执行"}
                </strong>
                <span className="hero-meta-sub">
                  {textValue(execution.action_type, "no_action")}
                </span>
              </div>
              {typeof decision.pipeline_stage === "string" ? (
                <div className="hero-meta-item">
                  <span className="meta-label">审阅阶段</span>
                  <strong>
                    {textValue(decision.pipeline_stage, "unknown")}
                  </strong>
                </div>
              ) : null}
            </div>
          </div>
        </section>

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

        <div className="decision-context-grid">
          <Card title="市场与板块" size="small" className="terminal-card">
            <Descriptions column={{ xs: 1, sm: 3 }}>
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
                <summary>展开市场基准明细（收盘 / MA20 / MA60）</summary>
                <div className="table-scroll-region">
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
                </div>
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
                  const changeClass =
                    typeof dayChange === "number" && Number.isFinite(dayChange)
                      ? dayChange > 0
                        ? "sector-day-change paper-pnl-up"
                        : dayChange < 0
                          ? "sector-day-change paper-pnl-down"
                          : "sector-day-change"
                      : "sector-day-change";
                  return (
                    <span className="decision-sector-row" key={id}>
                      <code>{id}</code>
                      {secName ? (
                        <span className="decision-sector-name">{secName}</span>
                      ) : null}
                      {typeof dayChange === "number" &&
                      Number.isFinite(dayChange) ? (
                        <span className={changeClass}>
                          {formatSignedPercent(dayChange)}
                        </span>
                      ) : null}
                      <Tooltip title={explanation}>
                        <Tag
                          color={
                            stageStr === "retreat" ||
                            stageStr === "breakdown" ||
                            stageStr === "acceleration_climax"
                              ? "red"
                              : stageStr === "pre_launch" ||
                                  stageStr === "repair_watch" ||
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
          <Card title="账户约束与预算" size="small" className="terminal-card">
            <Descriptions column={{ xs: 1, sm: 2 }}>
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
                    <span className="num-cell">
                      {formatCleanNumber(value, textValue(value, "0"))}
                    </span>
                  </Descriptions.Item>
                );
              })}
            </Descriptions>
          </Card>
        </div>

        <DecisionBlockers
          blockers={decision.blockers}
          verdictAvailable={Boolean(decision.verdict)}
        />

        <Tabs
          type="line"
          defaultActiveKey="candidates"
          className="terminal-tabs"
        >
          <Tabs.TabPane
            tab={`候选（${matrixRows.length}）`}
            itemKey="candidates"
            forceRender
          >
            {matrixRows.length ? (
              <section
                className="decision-matrix-section"
                aria-label="候选速览"
              >
                <div className="decision-toolbar">
                  <div className="compact-filter-bar" style={{ margin: 0 }}>
                    {(
                      [
                        ["all", `全部 (${matrixRows.length})`],
                        [
                          "confirmed_entry",
                          `确认进场 (${matrixRows.filter((r) => r.classification === "confirmed_entry").length})`,
                        ],
                        [
                          "watch_only",
                          `仅观察 (${matrixRows.filter((r) => r.classification === "watch_only").length})`,
                        ],
                      ] as const
                    ).map(([key, label]) => (
                      <button
                        type="button"
                        key={key}
                        className={`filter-pill${candidateFilter === key ? " is-active" : ""}`}
                        onClick={() => setCandidateFilter(key)}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  <div className="decision-toolbar-right">
                    {matrixRows.length > 3 ? (
                      <Input
                        aria-label="搜索候选标的"
                        className="decision-search-input"
                        value={candidateSearch}
                        onChange={setCandidateSearch}
                      />
                    ) : null}
                    <Button
                      type="tertiary"
                      size="small"
                      onClick={() =>
                        setSelectedCandidate(
                          selectedCandidate ??
                            filteredMatrixRows[0]?.id ??
                            matrixRows[0]?.id ??
                            "",
                        )
                      }
                    >
                      查看证据
                    </Button>
                  </div>
                </div>
                {filteredMatrixRows.length ? (
                  <CandidateMatrix
                    candidates={filteredMatrixRows}
                    selectedId={selectedCandidate}
                    onSelect={setSelectedCandidate}
                  />
                ) : (
                  <Empty description="没有符合筛选条件的候选" />
                )}
                <Typography.Text type="tertiary">
                  点击表格行在右侧抽屉查看逐只详情与冻结证据。
                </Typography.Text>
              </section>
            ) : (
              <Empty description="没有候选" />
            )}
          </Tabs.TabPane>

          <Tabs.TabPane tab="执行与 T+1" itemKey="execution" forceRender>
            <div className="tab-pane-stack">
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
                      {canonicalIds.length === 0 ? (
                        "-"
                      ) : canonicalIds.length <= 3 ? (
                        canonicalIds.join("、")
                      ) : (
                        <details className="market-evidence-details">
                          <summary>
                            {canonicalIds.slice(0, 2).join("、")} 等共{" "}
                            {canonicalIds.length} 项（点击展开）
                          </summary>
                          <div className="canonical-id-list">
                            {canonicalIds.map((id) => (
                              <code key={id}>{id}</code>
                            ))}
                          </div>
                        </details>
                      )}
                    </Descriptions.Item>
                    <Descriptions.Item itemKey="入场区间">
                      {formatEntryBand(execution.entry_band)}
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
                          <span>{labelOf(value)}</span>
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
              <Card
                title={
                  <div className="card-title-row">
                    <span>每标的执行计划</span>
                    {executionPlans.length > 8 ? (
                      <Button
                        type="tertiary"
                        size="small"
                        onClick={() => setShowAllPlans((prev) => !prev)}
                      >
                        {showAllPlans
                          ? "收起列表"
                          : `展开全部 ${executionPlans.length} 只`}
                      </Button>
                    ) : null}
                  </div>
                }
                className="terminal-card"
              >
                <section aria-label="每标的执行计划">
                  {visibleExecutionPlans.length ? (
                    <div className="decision-plan-list">
                      {visibleExecutionPlans.map((raw, index) => {
                        const entry = asRecordLoose(raw);
                        const plan = asRecordLoose(entry.plan);
                        const conditions = asRecordLoose(
                          plan.strategy_conditions,
                        );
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
                                <Tag color="blue">
                                  {labelOf(plan.order_side)}
                                </Tag>
                              ) : null}
                              {typeof plan.action_source === "string" &&
                              plan.action_source ? (
                                <Tag color="orange">
                                  {labelOf(plan.action_source)}
                                </Tag>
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
                                <dd>{formatEntryBand(plan.entry_band)}</dd>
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
            </div>
          </Tabs.TabPane>

          <Tabs.TabPane tab="持仓与预算" itemKey="holdings" forceRender>
            <div className="tab-pane-stack">
              {!activePositions.length ? (
                <div className="decision-empty-account">
                  <Typography.Text>
                    {zeroPositions.length
                      ? `当前无实际持仓（另有 ${zeroPositions.length} 条空仓策略占位），可用现金 `
                      : "空仓，可用现金 "}
                    {formatAmount(Number(account.cash_available ?? 0))}
                    ，单笔风险预算{" "}
                    {formatAmount(Number(account.risk_budget ?? 0))}。
                  </Typography.Text>
                </div>
              ) : null}
              <Card
                title={
                  <div className="card-title-row">
                    <span>持仓明细</span>
                    {zeroPositions.length > 0 ? (
                      <Button
                        type="tertiary"
                        size="small"
                        onClick={() => setShowZeroPositions((prev) => !prev)}
                      >
                        {showZeroPositions
                          ? "隐藏空仓占位"
                          : `显示 ${zeroPositions.length} 条空仓占位`}
                      </Button>
                    ) : null}
                  </div>
                }
                className="terminal-card"
              >
                <section aria-label="持仓明细">
                  {visiblePositions.length ? (
                    <Table
                      size="small"
                      scroll={{ x: "max-content" }}
                      rowKey={(row: Record<string, unknown>) =>
                        textValue(row.symbol, `pos-${String(row.role ?? "")}`)
                      }
                      dataSource={visiblePositions as Record<string, unknown>[]}
                      pagination={{ pageSize: 15, hideOnSinglePage: true }}
                      columns={[
                        {
                          title: "标的",
                          render: (
                            _v: unknown,
                            row: Record<string, unknown>,
                          ) => {
                            const code = textValue(row.symbol, "");
                            return (
                              <SymbolName code={code} name={nameOf(code)} />
                            );
                          },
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
                          render: (
                            _v: unknown,
                            row: Record<string, unknown>,
                          ) =>
                            Array.isArray(row.lot_ids)
                              ? `${row.lot_ids.length} 批`
                              : "-",
                        },
                      ]}
                    />
                  ) : (
                    <Empty description="当前无持仓" />
                  )}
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
                      pagination={{ pageSize: 15, hideOnSinglePage: true }}
                      scroll={{ x: "max-content" }}
                      size="small"
                      columns={[
                        {
                          title: "标的",
                          render: (
                            _v: unknown,
                            row: Record<string, unknown>,
                          ) => {
                            const code = textValue(
                              row.symbol ?? row.decision_id,
                              "",
                            );
                            return (
                              <SymbolName code={code} name={nameOf(code)} />
                            );
                          },
                        },
                        {
                          title: "状态",
                          render: (
                            _v: unknown,
                            row: Record<string, unknown>,
                          ) => (
                            <Tag
                              color={
                                row.status === "approved" ? "green" : "red"
                              }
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
                          render: (
                            _v: unknown,
                            row: Record<string, unknown>,
                          ) =>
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
            </div>
          </Tabs.TabPane>

          <Tabs.TabPane tab="最终动作" itemKey="final-actions" forceRender>
            <Card title="持仓动作" className="terminal-card">
              {actions.length ? (
                <Table
                  size="small"
                  scroll={{ x: "max-content" }}
                  rowKey={(row) => `${row?.action_type}-${row?.code ?? ""}`}
                  dataSource={actions}
                  pagination={{ pageSize: 15, hideOnSinglePage: true }}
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
            <div className="tab-pane-stack">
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
                <ConflictResolutionCard
                  resolutions={decision.conflict_resolutions}
                />
              </Card>
              <Card title="数据完整性" className="terminal-card">
                <Descriptions>
                  <Descriptions.Item itemKey="状态">
                    {textValue(integrity.status, "unknown")}
                  </Descriptions.Item>
                  <Descriptions.Item itemKey="证据引用">
                    {decision.evidence_refs.length ? (
                      <details className="market-evidence-details">
                        <summary>
                          展开 {decision.evidence_refs.length} 条证据引用
                        </summary>
                        <ul className="decision-evidence-ref-list">
                          {decision.evidence_refs.map((ref) => (
                            <li key={ref}>{textValue(ref, ref)}</li>
                          ))}
                        </ul>
                      </details>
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
                              <p>{labelOf(item.counter_evidence)}</p>
                            ) : null}
                            {(() => {
                              const refs = [
                                item.evidence,
                                item.invalidation_ref,
                                item.next_day_plan_ref,
                              ].filter(
                                (ref): ref is string => typeof ref === "string",
                              );
                              return refs.length ? (
                                <details className="tech-meta-details">
                                  <summary>定位引用</summary>
                                  <p className="decision-reminder-refs">
                                    {refs.join(" · ")}
                                  </p>
                                </details>
                              ) : null;
                            })()}
                          </li>
                        );
                      })}
                    </ul>
                  ) : (
                    <Empty description="工件没有行为纪律提醒段" />
                  )}
                </section>
              </Card>
            </div>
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
        width={760}
      >
        {candidateQuery.isLoading ? (
          <LoadingState label="正在读取候选详情" />
        ) : null}
        {candidateQuery.isError ? (
          <ErrorState error={candidateQuery.error} />
        ) : null}
        {candidateQuery.data ? (
          <div className="candidate-side-sheet-content">
            {detailView ? (
              <CandidateDetailPanel
                view={detailView}
                nameOf={nameOf}
                reportId={reportId}
              />
            ) : (
              <Empty description="候选详情形状未通过校验" />
            )}
            <section
              className="decision-candidate-section"
              // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动区域可聚焦
              tabIndex={0}
            >
              <details className="tech-json-details">
                <summary className="decision-section-label">
                  冻结证据 JSON
                </summary>
                <pre
                  className="decision-json"
                  // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动 JSON 区域可聚焦
                  tabIndex={0}
                >
                  {candidateJson}
                </pre>
              </details>
            </section>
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
