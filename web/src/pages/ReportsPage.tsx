import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import type { ReportFilters } from "../api/models";
import { dashboardQueries } from "../api/queries";
import { DecisionStatusTag } from "../components/DecisionStatusTag";
import { Button, DatePicker, Empty, Select, Space, Table, Tag } from "../ui";
import {
  displayCell,
  ErrorState,
  formatDateTime,
  LoadingState,
  labelOf,
  PageFrame,
  QueryPanel,
  ReportLink,
  V1ArchiveNotice,
} from "./shared";

const cursorHistoryKey = "_cursor_history";

type DraftFilters = {
  tradeDateFrom: string;
  tradeDateTo: string;
  session: string;
  decisionStatus: string;
};

function filtersFromParams(params: URLSearchParams): ReportFilters {
  const result: ReportFilters = {};
  for (const key of [
    "trade_date_from",
    "trade_date_to",
    "session",
    "decision_status",
    "cursor",
  ] as const) {
    const value = params.get(key);
    if (value) result[key] = value;
  }
  return result;
}

function draftFromParams(params: URLSearchParams): DraftFilters {
  return {
    tradeDateFrom: params.get("trade_date_from") ?? "",
    tradeDateTo: params.get("trade_date_to") ?? "",
    session: params.get("session") ?? "",
    decisionStatus: params.get("decision_status") ?? "",
  };
}

function dateString(value: unknown) {
  if (typeof value === "string") return value;
  if (Array.isArray(value) && typeof value[0] === "string") return value[0];
  return "";
}

function readCursorHistory(params: URLSearchParams): string[] {
  const raw = params.get(cursorHistoryKey);
  if (!raw) return [];
  try {
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) &&
      parsed.every((item) => typeof item === "string")
      ? parsed
      : [];
  } catch {
    return [];
  }
}

export function ReportsPage() {
  const [params, setParams] = useSearchParams();
  const paramsKey = params.toString();
  const filters = useMemo(
    () => filtersFromParams(new URLSearchParams(paramsKey)),
    [paramsKey],
  );
  const [draft, setDraft] = useState(() => draftFromParams(params));
  const draftRef = useRef(draft);
  const updateDraft = (
    updater: DraftFilters | ((current: DraftFilters) => DraftFilters),
  ) => {
    const next =
      typeof updater === "function" ? updater(draftRef.current) : updater;
    draftRef.current = next;
    setDraft(next);
  };
  useEffect(() => {
    const next = draftFromParams(new URLSearchParams(paramsKey));
    draftRef.current = next;
    setDraft(next);
  }, [paramsKey]);
  const query = useQuery(dashboardQueries.reports(filters));

  const applyFilters = () => {
    const currentDraft = draftRef.current;
    const next = new URLSearchParams();
    if (currentDraft.tradeDateFrom)
      next.set("trade_date_from", currentDraft.tradeDateFrom);
    if (currentDraft.tradeDateTo)
      next.set("trade_date_to", currentDraft.tradeDateTo);
    if (currentDraft.session) next.set("session", currentDraft.session);
    if (currentDraft.decisionStatus)
      next.set("decision_status", currentDraft.decisionStatus);
    setParams(next);
  };

  const moveNext = (cursor: string) => {
    const next = new URLSearchParams(params);
    const history = readCursorHistory(params);
    history.push(params.get("cursor") ?? "");
    next.set(cursorHistoryKey, JSON.stringify(history));
    next.set("cursor", cursor);
    setParams(next);
  };

  const movePrevious = () => {
    const next = new URLSearchParams(params);
    const history = readCursorHistory(params);
    const previous = history.pop() ?? "";
    if (previous) next.set("cursor", previous);
    else next.delete("cursor");
    if (history.length) next.set(cursorHistoryKey, JSON.stringify(history));
    else next.delete(cursorHistoryKey);
    setParams(next);
  };

  return (
    <PageFrame
      title="历史日报"
      action={
        <Button type="tertiary" onClick={() => void query.refetch()}>
          重新读取
        </Button>
      }
    >
      <div className="page-stack">
        <V1ArchiveNotice />
        <QueryPanel
          ariaLabel="日报筛选"
          actions={
            <>
              <Button type="primary" theme="solid" onClick={applyFilters}>
                应用筛选
              </Button>
              <Button
                type="tertiary"
                onClick={() => {
                  updateDraft({
                    tradeDateFrom: "",
                    tradeDateTo: "",
                    session: "",
                    decisionStatus: "",
                  });
                  setParams(new URLSearchParams());
                }}
              >
                清除筛选
              </Button>
            </>
          }
        >
          <div className="query-field">
            <span
              className="query-field-label"
              id="reports-trade-date-from-label"
            >
              开始日期
            </span>
            <DatePicker
              aria-labelledby="reports-trade-date-from-label"
              className="query-control"
              inputReadOnly={false}
              style={{ width: "100%" }}
              type="date"
              format="yyyy-MM-dd"
              value={draft.tradeDateFrom || undefined}
              placeholder="开始日期"
              onChange={(_date, value) =>
                updateDraft((current) => ({
                  ...current,
                  tradeDateFrom: dateString(value),
                }))
              }
            />
          </div>
          <div className="query-field">
            <span
              className="query-field-label"
              id="reports-trade-date-to-label"
            >
              结束日期
            </span>
            <DatePicker
              aria-labelledby="reports-trade-date-to-label"
              className="query-control"
              inputReadOnly={false}
              style={{ width: "100%" }}
              type="date"
              format="yyyy-MM-dd"
              value={draft.tradeDateTo || undefined}
              placeholder="结束日期"
              onChange={(_date, value) =>
                updateDraft((current) => ({
                  ...current,
                  tradeDateTo: dateString(value),
                }))
              }
            />
          </div>
          <label className="query-field" htmlFor="reports-session-filter">
            <span
              className="query-field-label"
              id="reports-session-filter-label"
            >
              时段
            </span>
            <Select
              aria-labelledby="reports-session-filter-label"
              className="query-control"
              data-testid="reports-session-filter"
              id="reports-session-filter"
              value={draft.session || undefined}
              placeholder="全部时段"
              showClear
              optionList={[
                { label: "盘前", value: "preopen" },
                { label: "收盘", value: "close" },
              ]}
              onChange={(value) =>
                updateDraft((current) => ({
                  ...current,
                  session: typeof value === "string" ? value : "",
                }))
              }
            />
          </label>
          <label
            className="query-field"
            htmlFor="reports-decision-status-filter"
          >
            <span
              className="query-field-label"
              id="reports-decision-status-filter-label"
            >
              决策状态
            </span>
            <Select
              aria-labelledby="reports-decision-status-filter-label"
              className="query-control"
              data-testid="reports-decision-status-filter"
              id="reports-decision-status-filter"
              value={draft.decisionStatus || undefined}
              placeholder="全部状态"
              showClear
              optionList={[
                { label: "就绪", value: "ready" },
                { label: "部分可用", value: "partial" },
                { label: "阻断", value: "blocked" },
              ]}
              onChange={(value) =>
                updateDraft((current) => ({
                  ...current,
                  decisionStatus: typeof value === "string" ? value : "",
                }))
              }
            />
          </label>
        </QueryPanel>

        {query.isLoading ? (
          <LoadingState label="正在读取日报列表" />
        ) : query.isError ? (
          <ErrorState
            error={query.error}
            onRetry={() => void query.refetch()}
          />
        ) : (query.data?.items ?? []).length === 0 ? (
          <Empty title="没有匹配的日报" description="调整筛选条件后重试。" />
        ) : (
          <Table
            rowKey="report_id"
            dataSource={query.data?.items ?? []}
            columns={[
              {
                title: "交易日",
                dataIndex: "trade_date",
                render: (value: string) => displayCell(value),
              },
              {
                title: "时段",
                dataIndex: "session",
                render: (value: string) => <Tag>{labelOf(value)}</Tag>,
              },
              {
                title: "状态",
                dataIndex: "decision_status",
                render: (value: string) => <DecisionStatusTag value={value} />,
              },
              {
                title: "生成时间",
                dataIndex: "generated_at",
                render: (value: string) => formatDateTime(value),
              },
              {
                title: "日报",
                dataIndex: "report_id",
                render: (value: string) => <ReportLink reportId={value} />,
              },
            ]}
            pagination={false}
          />
        )}

        <Space aria-label="游标分页">
          {params.has("cursor") ? (
            <Button type="tertiary" onClick={movePrevious}>
              上一页
            </Button>
          ) : null}
          {typeof query.data?.next_cursor === "string" &&
          query.data.next_cursor ? (
            <Button
              type="tertiary"
              onClick={() => moveNext(String(query.data?.next_cursor))}
            >
              下一页
            </Button>
          ) : null}
        </Space>
      </div>
    </PageFrame>
  );
}
