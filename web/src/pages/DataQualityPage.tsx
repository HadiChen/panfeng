import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { SourceGateBadge } from "../components/SourceGateBadge";
import { SymbolCode } from "../components/SymbolCode";
import {
  gateDisplayName,
  sourceIdentityLabel,
  sourceProviderLabel,
} from "../display";
import {
  Button,
  Card,
  Empty,
  HelpTip,
  Input,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
} from "../ui";
import {
  displayCell,
  displayList,
  EmptyState,
  ErrorState,
  formatDate,
  formatDateTime,
  isNotFound,
  LoadingState,
  PageFrame,
  rawTextValue,
  stringList,
  textValue,
} from "./shared";

/** Gate statuses are the EvidenceStatus members the pipeline can emit. */
const STATUS_OPTIONS = [
  { label: "可用", value: "available" },
  { label: "冲突", value: "conflict" },
  { label: "单源", value: "single_source" },
  { label: "过期", value: "stale" },
  { label: "不可用", value: "unavailable" },
];

type QualityFilters = {
  gate: string;
  symbol: string;
  kind: string;
  source: string;
  status: string;
};

function filtersFrom(params: URLSearchParams): QualityFilters {
  return {
    gate: params.get("gate") ?? "",
    symbol: params.get("symbol") ?? "",
    kind: params.get("data_kind") ?? "",
    source: params.get("source") ?? "",
    status: params.get("status") ?? "",
  };
}

function containsText(value: unknown, needle: string): boolean {
  if (!needle) return true;
  return rawTextValue(value, "").toLowerCase().includes(needle.toLowerCase());
}

function equalsText(value: unknown, expected: string): boolean {
  if (!expected) return true;
  return rawTextValue(value, "") === expected;
}

export function DataQualityPage() {
  const [params, setParams] = useSearchParams();
  const routeReportId = useParams().reportId ?? "";
  const explicitReportId = params.get("report_id") ?? routeReportId;
  const latestQuery = useQuery({
    ...dashboardQueries.latestDecision(),
    enabled: !explicitReportId,
  });
  const reportId = explicitReportId || latestQuery.data?.report_id || "";
  const query = useQuery(dashboardQueries.decisionDataQuality(reportId));
  const [draft, setDraft] = useState(() => filtersFrom(params));
  const paramsKey = params.toString();
  useEffect(() => {
    setDraft(filtersFrom(new URLSearchParams(paramsKey)));
  }, [paramsKey]);
  useEffect(() => {
    if (!explicitReportId && latestQuery.data?.report_id) {
      const next = new URLSearchParams(params);
      next.set("report_id", latestQuery.data.report_id);
      setParams(next, { replace: true });
    }
  }, [explicitReportId, latestQuery.data?.report_id, params, setParams]);

  // Gate rows carry identity fields; observations (facts) carry symbol/kind/source.
  // The two are filtered independently because facts are not nested under a gate.
  const rows = useMemo(() => query.data?.rows ?? [], [query.data?.rows]);
  const observations = useMemo(
    () => query.data?.observations ?? [],
    [query.data?.observations],
  );
  const visibleRows = rows.filter(
    (row) =>
      containsText(row.gate_key, draft.gate) &&
      equalsText(row.status, draft.status),
  );
  const visibleObservations = observations.filter(
    (item) =>
      equalsText(item.source, draft.source) &&
      containsText(item.thscode, draft.symbol) &&
      containsText(item.data_kind, draft.kind),
  );
  const applyFilters = () => {
    const next = new URLSearchParams(params);
    for (const [key, value] of [
      ["gate", draft.gate],
      ["symbol", draft.symbol],
      ["data_kind", draft.kind],
      ["source", draft.source],
      ["status", draft.status],
    ] as const) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setParams(next);
  };

  if (latestQuery.isLoading || query.isLoading)
    return <LoadingState label="正在读取冻结数据质量" />;
  if (latestQuery.isError)
    return (
      <ErrorState
        error={latestQuery.error}
        onRetry={() => void latestQuery.refetch()}
      />
    );
  if (
    query.isError &&
    (isNotFound(query.error, "decision_not_found") ||
      isNotFound(query.error, "decision_artifact_missing"))
  )
    return (
      <EmptyState
        title="决策包不存在"
        description="无法读取该决策包的数据质量证据。"
      />
    );
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );

  return (
    <PageFrame
      title="数据质量"
      action={
        <Button type="tertiary" onClick={() => void query.refetch()}>
          重新读取
        </Button>
      }
    >
      <div className="page-stack">
        <Card className="terminal-card" size="small">
          <div className="dq-meta-bar">
            <Space wrap>
              <span>仅展示选中决策包的冻结证据</span>
              <Tag color="blue">只读</Tag>
              <Link to={`/decisions/${encodeURIComponent(reportId)}`}>
                {reportId}
              </Link>
            </Space>
            <span className="dq-meta-note">
              仅筛选当前决策包的冻结行，不查询可变状态。
            </span>
          </div>
          <div className="dq-filter-divider">
            <section className="dq-filter-grid" aria-label="冻结数据质量筛选">
              {(
                [
                  ["gate", "闸门键"],
                  ["symbol", "标的代码"],
                  ["kind", "数据类型"],
                  ["source", "来源"],
                ] as const
              ).map(([key, label]) => (
                <label
                  className="query-field"
                  htmlFor={`quality-filter-${key}`}
                  key={key}
                >
                  <span className="query-field-label">{label}</span>
                  <Input
                    aria-label={label}
                    className="query-control"
                    id={`quality-filter-${key}`}
                    style={{ width: "100%" }}
                    value={draft[key]}
                    onChange={(value) =>
                      setDraft((current) => ({ ...current, [key]: value }))
                    }
                  />
                </label>
              ))}
              <label className="query-field" htmlFor="quality-filter-status">
                <span
                  className="query-field-label"
                  id="quality-filter-status-label"
                >
                  闸门状态
                </span>
                <Select
                  aria-labelledby="quality-filter-status-label"
                  className="query-control"
                  id="quality-filter-status"
                  style={{ width: "100%" }}
                  value={draft.status || undefined}
                  placeholder="全部状态"
                  showClear
                  optionList={STATUS_OPTIONS}
                  onChange={(value) =>
                    setDraft((current) => ({
                      ...current,
                      status: typeof value === "string" ? value : "",
                    }))
                  }
                />
              </label>
              <div className="dq-filter-actions">
                <Button type="primary" theme="solid" onClick={applyFilters}>
                  应用筛选
                </Button>
                <Button
                  type="tertiary"
                  onClick={() => {
                    setDraft({
                      gate: "",
                      symbol: "",
                      kind: "",
                      source: "",
                      status: "",
                    });
                    const next = new URLSearchParams();
                    next.set("report_id", reportId);
                    setParams(next);
                  }}
                >
                  清除筛选
                </Button>
              </div>
            </section>
          </div>
        </Card>

        <Card title="数据门" size="small" className="terminal-card">
          {visibleRows.length ? (
            <Table
              size="small"
              rowKey="gate_key"
              dataSource={visibleRows}
              pagination={{ pageSize: 20, hideOnSinglePage: true }}
              scroll={{ x: "max-content" }}
              columns={[
                {
                  title: "闸门",
                  dataIndex: "gate_key",
                  // gate_key 是证据标识符（intraday / daily_history），保留原文供核对，旁配简明中文名。
                  render: (value: unknown) => {
                    const key = rawTextValue(value);
                    const title = gateDisplayName(key);
                    return (
                      <div className="blocker-rule-cell">
                        {title ? (
                          <span className="blocker-rule-title">{title}</span>
                        ) : null}
                        <code>{key}</code>
                      </div>
                    );
                  },
                },
                {
                  title: "状态",
                  dataIndex: "status",
                  width: 96,
                  render: (value: string) => <SourceGateBadge value={value} />,
                },
                {
                  title: "允许",
                  dataIndex: "allowed",
                  width: 96,
                  render: (value: boolean) => (
                    <Tag color={value ? "green" : "grey"}>
                      {value ? "允许" : "不允许"}
                    </Tag>
                  ),
                },
                {
                  title: "说明",
                  dataIndex: "reason",
                  width: 180,
                  render: (value: unknown) => displayCell(value),
                },
                {
                  title: "来源标识",
                  dataIndex: "source_identity",
                  width: 220,
                  render: (value: unknown) =>
                    stringList(value).length ? (
                      <div className="dq-source-tags">
                        {stringList(value).map((item) => (
                          <Tooltip key={item} title={item}>
                            <Tag color="grey">{sourceIdentityLabel(item)}</Tag>
                          </Tooltip>
                        ))}
                      </div>
                    ) : (
                      "-"
                    ),
                },
                {
                  title: "数据日期",
                  dataIndex: "data_date",
                  width: 110,
                  render: (value: unknown) => (
                    <span className="table-nowrap">{formatDate(value)}</span>
                  ),
                },
                {
                  title: "最后成功",
                  dataIndex: "last_success_at",
                  width: 170,
                  render: (value: unknown) => (
                    <span className="table-nowrap">
                      {formatDateTime(value)}
                    </span>
                  ),
                },
                {
                  title: "证据 / 错误",
                  dataIndex: "evidence_count",
                  width: 100,
                  render: (_value: unknown, row: Record<string, unknown>) =>
                    `${textValue(row.evidence_count, "0")} / ${textValue(row.error_count, "0")}`,
                },
                {
                  title: "原因",
                  dataIndex: "reason_codes",
                  width: 180,
                  render: (value: unknown) => displayList(value, " · ") || "-",
                },
              ]}
            />
          ) : (
            <Empty
              title="暂无匹配闸门"
              description="该决策包没有符合当前筛选条件的冻结闸门。"
            />
          )}
        </Card>

        <Card title="时点事实" size="small" className="terminal-card">
          {visibleObservations.length ? (
            <Table
              size="small"
              rowKey={(row) =>
                `${String(row?.fact_key ?? "")}-${String(row?.source ?? "")}`
              }
              dataSource={visibleObservations}
              pagination={{ pageSize: 20, hideOnSinglePage: true }}
              scroll={{ x: "max-content" }}
              columns={[
                {
                  title: "来源",
                  dataIndex: "source",
                  width: 96,
                  render: (value: unknown) => {
                    const raw = rawTextValue(value, "");
                    return (
                      <span className="table-nowrap" title={raw || undefined}>
                        {raw ? sourceProviderLabel(raw) : "—"}
                      </span>
                    );
                  },
                },
                {
                  title: "标的",
                  dataIndex: "thscode",
                  width: 170,
                  render: (value: unknown) => (
                    <SymbolCode code={textValue(value, "")} />
                  ),
                },
                {
                  title: "数据类型",
                  dataIndex: "data_kind",
                  width: 100,
                  render: (value: unknown) => (
                    <span className="table-nowrap">{displayCell(value)}</span>
                  ),
                },
                {
                  title: "数据日期",
                  dataIndex: "data_date",
                  width: 110,
                  render: (value: unknown) => (
                    <span className="table-nowrap">{formatDate(value)}</span>
                  ),
                },
                {
                  title: "检查时间",
                  dataIndex: "checked_at",
                  width: 170,
                  render: (value: unknown) => (
                    <span className="table-nowrap">
                      {formatDateTime(value)}
                    </span>
                  ),
                },
                {
                  title: "复权",
                  dataIndex: "adjustment",
                  width: 90,
                  render: (value: unknown) => (
                    <span className="table-nowrap">{displayCell(value)}</span>
                  ),
                },
                {
                  title: (
                    <HelpTip
                      label="溯源键"
                      title="由标的、来源、类型、日期与复权方式拼接而成的唯一审计编号，用于核对原始底稿；点开即可查看原文。"
                    />
                  ),
                  dataIndex: "fact_key",
                  // fact_key 属于底稿审计编号，默认折叠避免与前 5 列重复刷屏，展开可核对原文。
                  render: (value: unknown) => {
                    const raw = rawTextValue(value, "");
                    return raw ? (
                      <details className="tech-meta-details">
                        <summary>查看溯源键</summary>
                        <code className="fact-key-cell">{raw}</code>
                      </details>
                    ) : (
                      "—"
                    );
                  },
                },
                {
                  title: "原因",
                  dataIndex: "reason_codes",
                  width: 150,
                  render: (value: unknown) => displayList(value, " · ") || "-",
                },
              ]}
            />
          ) : (
            <Empty
              title="暂无匹配事实"
              description="该决策包没有符合当前筛选条件的时点事实。"
            />
          )}
        </Card>
      </div>
    </PageFrame>
  );
}
