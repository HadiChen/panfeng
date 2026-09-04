import {
  Button,
  Card,
  Empty,
  Input,
  Select,
  Space,
  Table,
  Tag,
} from "@douyinfe/semi-ui";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { SourceGateBadge } from "../components/SourceGateBadge";
import {
  asRecords,
  EmptyState,
  ErrorState,
  isNotFound,
  LoadingState,
  PageFrame,
  QueryPanel,
  textValue,
} from "./shared";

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

function matches(row: Record<string, unknown>, filters: QualityFilters) {
  const gateKey = textValue(row.gate_key, "");
  const observations = asRecords(row.observations);
  const lower = (value: string) => value.toLowerCase();
  if (filters.gate && !lower(gateKey).includes(lower(filters.gate)))
    return false;
  if (filters.symbol && !lower(gateKey).includes(lower(filters.symbol)))
    return false;
  if (filters.kind && !lower(gateKey).includes(lower(filters.kind)))
    return false;
  if (
    filters.source &&
    !observations.some((item) => textValue(item.source, "") === filters.source)
  )
    return false;
  if (filters.status && textValue(row.status, "") !== filters.status)
    return false;
  return true;
}

export function DataQualityPage() {
  const [params, setParams] = useSearchParams();
  const routeReportId = useParams().reportId ?? "";
  const explicitReportId = params.get("report_id") ?? routeReportId;
  const latestQuery = useQuery({
    ...dashboardQueries.latest(),
    enabled: !explicitReportId,
  });
  const reportId = explicitReportId || latestQuery.data?.report_id || "";
  const query = useQuery(dashboardQueries.dataQuality(reportId));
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

  const rows = useMemo(
    () =>
      (query.data?.rows ?? []).map(
        (row) => row as unknown as Record<string, unknown>,
      ),
    [query.data?.rows],
  );
  const visibleRows = rows.filter((row) => matches(row, draft));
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
  if (query.isError && isNotFound(query.error, "report_not_found"))
    return (
      <EmptyState
        title="日报不存在"
        description="无法读取该日报的数据质量证据。"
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
      <Card>
        <Space wrap>
          <span>仅展示选中日报的冻结证据</span>
          <Tag color="blue">只读</Tag>
          <Link to={`/reports/${encodeURIComponent(reportId)}`}>
            {reportId}
          </Link>
        </Space>
        <p>仅筛选当前报告的冻结行，不查询可变状态。</p>
      </Card>
      <QueryPanel
        ariaLabel="冻结数据质量筛选"
        actions={
          <>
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
          </>
        }
      >
        {(
          [
            ["gate", "Gate Key"],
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
          <span className="query-field-label" id="quality-filter-status-label">
            状态
          </span>
          <Select
            aria-labelledby="quality-filter-status-label"
            className="query-control"
            id="quality-filter-status"
            style={{ width: "100%" }}
            value={draft.status || undefined}
            placeholder="全部状态"
            showClear
            optionList={[
              { label: "可用", value: "available" },
              { label: "不可用", value: "unavailable" },
              { label: "过期", value: "stale" },
              { label: "冲突", value: "conflict" },
              { label: "单源", value: "single_source" },
            ]}
            onChange={(value) =>
              setDraft((current) => ({
                ...current,
                status: typeof value === "string" ? value : "",
              }))
            }
          />
        </label>
      </QueryPanel>
      {visibleRows.length ? (
        <Table
          rowKey="gate_key"
          dataSource={visibleRows}
          pagination={false}
          columns={[
            { title: "Gate", dataIndex: "gate_key" },
            {
              title: "状态",
              dataIndex: "status",
              render: (value: string) => <SourceGateBadge value={value} />,
            },
            {
              title: "允许",
              dataIndex: "allowed",
              render: (value: boolean) => (
                <Tag color={value ? "green" : "grey"}>
                  {value ? "允许" : "不允许"}
                </Tag>
              ),
            },
            { title: "说明", dataIndex: "reason" },
            {
              title: "观察与冻结时间",
              dataIndex: "observations",
              render: (value: unknown) =>
                asRecords(value).length ? (
                  <Space vertical align="start">
                    {asRecords(value).map((item) => (
                      <div
                        key={`${textValue(item.source)}-${textValue(item.status)}-${textValue(item.checked_at)}`}
                      >
                        <div>
                          {textValue(item.source)}:{textValue(item.status)}
                        </div>
                        {item.checked_at ? (
                          <div>{textValue(item.checked_at)}</div>
                        ) : null}
                        {item.error ? <div>{textValue(item.error)}</div> : null}
                      </div>
                    ))}
                  </Space>
                ) : (
                  "-"
                ),
            },
          ]}
        />
      ) : (
        <Empty
          title="暂无匹配证据"
          description="该日报没有符合当前筛选条件的冻结行。"
        />
      )}
    </PageFrame>
  );
}
