import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { ReviewResultTag } from "../components/ReviewResultTag";
import { Button, Card, Empty, Space, Table, Tag } from "../ui";
import {
  EmptyState,
  ErrorState,
  formatDate,
  isNotFound,
  LoadingState,
  PageFrame,
  textValue,
  V1ArchiveNotice,
} from "./shared";

export function ReviewsPage() {
  const [params, setParams] = useSearchParams();
  const routeReportId = useParams().reportId ?? "";
  const explicitReportId = params.get("report_id") ?? routeReportId;
  const latestQuery = useQuery({
    ...dashboardQueries.latest(),
    enabled: !explicitReportId,
  });
  const reportId = explicitReportId || latestQuery.data?.report_id || "";
  const query = useQuery(dashboardQueries.reviews(reportId));

  useEffect(() => {
    if (!explicitReportId && latestQuery.data?.report_id) {
      const next = new URLSearchParams(params);
      next.set("report_id", latestQuery.data.report_id);
      setParams(next, { replace: true });
    }
  }, [explicitReportId, latestQuery.data?.report_id, params, setParams]);

  if (latestQuery.isLoading || query.isLoading)
    return <LoadingState label="正在读取复盘" />;
  if (latestQuery.isError)
    return (
      <ErrorState
        error={latestQuery.error}
        onRetry={() => void latestQuery.refetch()}
      />
    );
  if (query.isError && isNotFound(query.error, "report_not_found"))
    return (
      <EmptyState title="日报不存在" description="无法定位该日报的复盘。" />
    );
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );

  const reviews = query.data?.items ?? [];
  return (
    <PageFrame
      title="复盘列表"
      action={
        <Button type="tertiary" onClick={() => void query.refetch()}>
          重新读取
        </Button>
      }
    >
      <div className="page-stack">
        <V1ArchiveNotice />
        <Card>
          <Space wrap>
            <span>当前日报</span>
            <Link
              aria-label="返回日报"
              to={`/reports/${encodeURIComponent(reportId)}`}
            >
              {reportId}
            </Link>
            <Tag color="blue">只读</Tag>
          </Space>
        </Card>
        {reviews.length ? (
          <Table
            rowKey="review_id"
            dataSource={reviews}
            pagination={false}
            columns={[
              {
                title: "复盘日期",
                dataIndex: "review_date",
                render: (value: unknown) => formatDate(value),
              },
              {
                title: "评价窗口",
                dataIndex: "evaluation_horizon_trading_days",
                render: (value: number) => `${value} 个交易日`,
              },
              {
                title: "汇总",
                render: (_value: unknown, row: Record<string, unknown>) => (
                  <Space wrap>
                    {row.pending_count ? (
                      <ReviewResultTag value="pending" />
                    ) : null}
                    {row.blocked_count ? (
                      <ReviewResultTag value="review_blocked" />
                    ) : null}
                    <span>
                      已确认 {textValue(row.confirmed_count, "0")} · 遗漏{" "}
                      {textValue(row.missed_count, "0")}
                    </span>
                  </Space>
                ),
              },
              {
                title: "详情",
                dataIndex: "review_id",
                render: (value: string) => (
                  <Link
                    aria-label="查看复盘详情"
                    to={`/reviews/${encodeURIComponent(value)}`}
                  >
                    查看复盘详情
                  </Link>
                ),
              },
            ]}
          />
        ) : (
          <Empty title="暂无复盘" description="该日报尚未产生复盘工件。" />
        )}
      </div>
    </PageFrame>
  );
}
