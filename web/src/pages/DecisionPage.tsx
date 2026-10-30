import { ArrowRightOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import { SourceGateBadge } from "../components/SourceGateBadge";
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
  Typography,
} from "../ui";
import {
  asRecord,
  EmptyState,
  ErrorState,
  isNotFound,
  LoadingState,
  PageFrame,
  stringList,
  textValue,
} from "./shared";

function jsonText(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

function statusLabel(value: string): string {
  return (
    { ready: "就绪", partial: "部分可用", blocked: "阻断" }[value] ??
    `未知状态: ${value}`
  );
}

function sessionLabel(value: string | null | undefined): string {
  if (!value) return "";
  return { preopen: "盘前", intraday: "盘中", close: "收盘" }[value] ?? value;
}

// P3-3 / 786: account-constraint field labels for the read-only account view.
const ACCOUNT_LABELS: Record<string, string> = {
  cash_available: "可用现金",
  cash_reserved: "冻结现金",
  budget_used: "已用预算",
  budget_total: "预算总额",
  sellable_quantity: "可卖数量",
  locked_quantity: "锁定数量",
};

function decisionHeading(decision: {
  trade_date?: string | null;
  session?: string | null;
}): string {
  // v2 的 market_state 只有 status 和 trade_date，没有 regime：标题原先读
  // `market_state.regime`，而那个字段在 v2 工件里从来不存在，所以永远显示
  // 兜底文本。改用报告身份 —— 它由 report_id 解析而来，一定有值。
  const parts = [decision.trade_date ?? "", sessionLabel(decision.session)];
  const heading = parts.filter(Boolean).join(" · ");
  return heading || "决策包";
}

export function DecisionPage() {
  const routeReportId = useParams().reportId ?? "";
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
  const conflictJson = useMemo(
    () => jsonText(query.data?.conflict_resolutions ?? null),
    [query.data],
  );
  const reviewHooksJson = useMemo(
    () => jsonText(query.data?.review_hooks ?? null),
    [query.data],
  );
  const transitionJson = useMemo(
    () => jsonText(query.data?.transition_history ?? null),
    [query.data],
  );
  const candidateJson = useMemo(
    () => (candidateQuery.data ? jsonText(candidateQuery.data.candidate) : ""),
    [candidateQuery.data],
  );

  if (query.isLoading) return <LoadingState label="正在读取 v2 决策包" />;
  if (query.isError && isNotFound(query.error, "decision_not_found"))
    return (
      <EmptyState
        title="暂无 v2 决策包"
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
  if (!query.data) return <Empty title="暂无 v2 决策包" />;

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
  const nextDayPaths = asRecord(decision.t1_plan);
  const integrity = asRecord(decision.data_integrity);
  const gates = asRecord(integrity.source_gates);
  const blocked = decision.status !== "ready" || execution.executable !== true;
  const market = asRecord(decision.market_state);
  const sector = asRecord(decision.sector_state);
  const account = asRecord(decision.account_constraints);
  const primaryCandidate = asRecord(candidates[0]);
  const primarySymbol = textValue(
    primaryCandidate.code ??
      primaryCandidate.symbol ??
      primaryCandidate.candidate_id,
    "",
  );
  const primaryName = textValue(primaryCandidate.name, "");
  const candidateStage = textValue(
    primaryCandidate.signal_stage ??
      primaryCandidate.setup_status ??
      primaryCandidate.classification,
    "未分类",
  );
  const candidateRisk = textValue(
    asRecord(primaryCandidate.risk_overlay).status ??
      primaryCandidate.risk_overlay,
    "未提供",
  );
  const numericValue = (value: unknown): number => {
    if (typeof value === "number") return value;
    if (typeof value === "string" && value.trim() !== "") return Number(value);
    return Number.NaN;
  };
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
          <span className="readonly-chip">IMMUTABLE · READ ONLY</span>
          <Button type="tertiary" onClick={() => void query.refetch()}>
            重新读取
          </Button>
        </div>
      }
    >
      <div className="page-stack decision-stack terminal-page">
        <section className="decision-hero" aria-label="决策包摘要">
          <div className="decision-hero-main">
            <span className="eyebrow">PANFENG / DECISION WORKBENCH</span>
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
                  ? "LOCAL OFFLINE RESEARCH"
                  : "RESEARCH MODE OFF"}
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
          </div>
        </section>

        {blocked ? (
          <Banner
            type="warning"
            title="当前决策不可执行"
            description={
              stringList(execution.reason_codes).join("；") ||
              "冻结证据或执行门槛未满足，页面不会升级动作状态。"
            }
            closeIcon={null}
          />
        ) : null}

        <section className="decision-candidate-brief" aria-label="首要候选摘要">
          <div className="candidate-brief-identity">
            <span className="section-kicker">LEAD CANDIDATE</span>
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
                  ? `${candidatePrice.toFixed(2)} / ${candidatePressure.toFixed(2)} / ${candidateInvalidation.toFixed(2)}`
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
                {textValue(market.status, "unknown")}
              </Descriptions.Item>
              <Descriptions.Item itemKey="市场交易日">
                {textValue(market.trade_date)}
              </Descriptions.Item>
              <Descriptions.Item itemKey="板块阶段">
                {textValue(sector.stage, "unknown")}
              </Descriptions.Item>
            </Descriptions>
          </Card>
          <Card title="账户约束与预算" className="terminal-card">
            <Descriptions>
              {Object.entries(account).map(([key, value]) => (
                <Descriptions.Item
                  itemKey={ACCOUNT_LABELS[key] ?? key}
                  key={key}
                >
                  {textValue(value, "0")}
                </Descriptions.Item>
              ))}
            </Descriptions>
          </Card>
        </div>

        <Card title="冲突与生命周期" className="terminal-card">
          <Descriptions>
            {Object.entries(asRecord(decision.lifecycle_scope)).map(
              ([key, value]) => (
                <Descriptions.Item itemKey={key} key={key}>
                  {textValue(value, "-")}
                </Descriptions.Item>
              ),
            )}
          </Descriptions>
          {(decision.conflict_resolutions ?? []).length ? (
            <pre
              className="decision-json"
              // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动 JSON 区域可聚焦
              tabIndex={0}
            >
              {conflictJson}
            </pre>
          ) : (
            <Empty description="无冲突处置记录" />
          )}
        </Card>

        <Tabs type="line" defaultActiveKey="actions" className="terminal-tabs">
          <Tabs.TabPane tab="动作与候选" itemKey="actions">
            <div className="decision-columns">
              <Card title="执行计划" className="terminal-card">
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
              <Card title="T+1 与账户约束" className="terminal-card">
                <Descriptions>
                  <Descriptions.Item itemKey="次日计划">
                    {textValue(execution.next_day_plan)}
                  </Descriptions.Item>
                  {(["high_open", "flat_open", "low_open"] as const).map(
                    (path) => (
                      <Descriptions.Item itemKey={path} key={path}>
                        {textValue(asRecord(nextDayPaths[path]).trigger)}
                      </Descriptions.Item>
                    ),
                  )}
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
                  {Object.entries(t1).map(([key, value]) => (
                    <Descriptions.Item itemKey={key} key={key}>
                      {textValue(value)}
                    </Descriptions.Item>
                  ))}
                </Descriptions>
              </Card>
            </div>
            <Card
              title="策略候选"
              className="terminal-card decision-candidate-card"
            >
              {candidates.length ? (
                <Table
                  rowKey={(row) =>
                    String(row?.candidate_id ?? row?.code ?? row?.symbol)
                  }
                  dataSource={candidates}
                  pagination={false}
                  columns={[
                    {
                      title: "标的",
                      render: (_value: unknown, row: Record<string, unknown>) =>
                        textValue(
                          row?.code ?? row?.symbol ?? row?.candidate_id,
                        ),
                    },
                    {
                      title: "策略",
                      render: (_value: unknown, row: Record<string, unknown>) =>
                        textValue(row?.strategy_id ?? row?.strategy),
                    },
                    {
                      title: "阶段",
                      render: (_value: unknown, row: Record<string, unknown>) =>
                        textValue(row?.signal_stage ?? row?.classification),
                    },
                    {
                      title: "风险覆盖",
                      render: (
                        _value: unknown,
                        row: Record<string, unknown>,
                      ) => {
                        const overlay = asRecord(row?.risk_overlay);
                        return textValue(
                          overlay.status ?? row?.risk_overlay,
                          "未提供",
                        );
                      },
                    },
                    {
                      title: "理由",
                      render: (_value: unknown, row: Record<string, unknown>) =>
                        stringList(row?.reason_codes).join(" · ") || "-",
                    },
                    {
                      title: "证据",
                      render: (
                        _value: unknown,
                        row: Record<string, unknown>,
                      ) => {
                        const id = textValue(
                          row?.candidate_id ?? row?.code ?? row?.symbol,
                          "",
                        );
                        const code = textValue(
                          row?.code ?? row?.symbol ?? row?.candidate_id,
                          "",
                        );
                        return (
                          <Space>
                            <Button
                              type="tertiary"
                              size="small"
                              onClick={() => setSelectedCandidate(id)}
                            >
                              查看证据
                            </Button>
                            {code ? (
                              <Link
                                to={`/decisions/${encodeURIComponent(reportId)}/timeseries?symbol=${encodeURIComponent(code)}`}
                              >
                                时序
                              </Link>
                            ) : null}
                          </Space>
                        );
                      },
                    },
                  ]}
                />
              ) : (
                <Empty description="没有候选" />
              )}
            </Card>
          </Tabs.TabPane>
          <Tabs.TabPane tab="最终动作" itemKey="final-actions">
            <Card title="持仓动作" className="terminal-card">
              {actions.length ? (
                <Table
                  rowKey={(row) => `${row?.action_type}-${row?.code ?? ""}`}
                  dataSource={actions}
                  pagination={false}
                  columns={[
                    { title: "动作", dataIndex: "action_type" },
                    { title: "标的", dataIndex: "code" },
                    { title: "分类", dataIndex: "classification" },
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
                      render: (_value: unknown, row: Record<string, unknown>) =>
                        stringList(row?.reason_codes).join(" · ") || "-",
                    },
                  ]}
                />
              ) : (
                <Empty description="没有持仓动作" />
              )}
            </Card>
          </Tabs.TabPane>
          <Tabs.TabPane tab="证据与复盘" itemKey="evidence">
            <Card title="数据完整性" className="terminal-card">
              <Descriptions>
                <Descriptions.Item itemKey="状态">
                  {statusLabel(textValue(integrity.status, "unknown"))}
                </Descriptions.Item>
                <Descriptions.Item itemKey="证据引用">
                  {decision.evidence_refs.join("\n") || "-"}
                </Descriptions.Item>
              </Descriptions>
              <div className="decision-gate-list">
                {Object.entries(gates).map(([key, rawGate]) => {
                  const gate = asRecord(rawGate);
                  return (
                    <div className="decision-gate-row" key={key}>
                      <code>{key}</code>
                      <SourceGateBadge
                        value={textValue(gate.status, "unknown")}
                      />
                      <span>{gate.allowed === true ? "允许" : "阻断"}</span>
                      <span>{textValue(gate.reason)}</span>
                    </div>
                  );
                })}
              </div>
            </Card>
            <Card title="复盘钩子与迁移" className="terminal-card">
              <pre
                className="decision-json"
                // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动 JSON 区域可聚焦
                tabIndex={0}
              >
                {reviewHooksJson}
              </pre>
              <pre
                className="decision-json"
                // biome-ignore lint/a11y/noNoninteractiveTabindex: axe scrollable-region-focusable 要求可滚动 JSON 区域可聚焦
                tabIndex={0}
              >
                {transitionJson}
              </pre>
            </Card>
          </Tabs.TabPane>
          <Tabs.TabPane tab="原始 DTO" itemKey="raw">
            <Card title="冻结 v2 DTO" className="terminal-card">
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
              {(candidateQuery.data.evidence_refs ?? []).join("\n") ||
                "没有额外证据引用"}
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
