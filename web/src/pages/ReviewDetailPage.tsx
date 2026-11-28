import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { dashboardQueries } from "../api/queries";
import { ReviewResultTag } from "../components/ReviewResultTag";
import {
  Banner,
  Button,
  Card,
  Empty,
  Space,
  Table,
  Tag,
  Typography,
} from "../ui";
import {
  asRecord,
  displayCell,
  EmptyState,
  ErrorState,
  formatDate,
  isNotFound,
  LoadingState,
  labelOf,
  PageFrame,
  stringList,
  V1ArchiveNotice,
} from "./shared";

export function ReviewDetailPage() {
  const { reviewId = "" } = useParams();
  const query = useQuery(dashboardQueries.review(reviewId));
  if (query.isLoading) return <LoadingState label="正在读取复盘详情" />;
  if (query.isError && isNotFound(query.error, "review_not_found"))
    return <EmptyState title="复盘不存在" description="索引中没有这份复盘。" />;
  if (query.isError)
    return (
      <ErrorState error={query.error} onRetry={() => void query.refetch()} />
    );
  const review = query.data;
  if (!review) return <EmptyState title="复盘不存在" />;
  const summary = asRecord(review.summary);

  return (
    <PageFrame
      title="复盘详情"
      action={
        <Button type="tertiary" onClick={() => void query.refetch()}>
          重新读取
        </Button>
      }
    >
      <Space vertical align="start" spacing="medium" className="page-stack">
        <V1ArchiveNotice />
        <Card
          title={`${formatDate(review.window_start)} 至 ${formatDate(review.window_end)}`}
        >
          <Space wrap>
            <Typography.Text>
              <span>评价窗口：</span>
              <span>{review.evaluation_horizon_trading_days} 个交易日</span>
            </Typography.Text>
            <Tag>复盘日期：{formatDate(review.review_date)}</Tag>
            <Link to={`/reports/${encodeURIComponent(review.report_id)}`}>
              返回日报
            </Link>
          </Space>
          {review.pending_count > 0 ? (
            <Banner
              type="warning"
              title="评价窗口尚未结束"
              description="评价窗口尚未结束，待评价不代表失败。"
              closeIcon={null}
            />
          ) : null}
          {review.blocked_count > 0 ? (
            <Banner
              type="danger"
              title="复盘阻断"
              description="部分样本缺少可审计的冻结证据，以下为归档证据，仅作只读展示。"
              closeIcon={null}
            />
          ) : null}
        </Card>

        <Card title="结果汇总">
          <Space wrap>
            {[
              ["总数", summary.total_count],
              ["已确认", summary.confirmed_count],
              ["未遗漏", summary.not_missed_count],
              ["遗漏", summary.missed_count],
              ["误报", summary.false_positive_count],
              ["待评价", summary.pending_count],
              ["有歧义", summary.ambiguous_count],
              ["复盘阻断", summary.blocked_count],
            ].map(([label, value]) => (
              <div key={String(label)}>
                <Typography.Text type="tertiary">
                  {String(label)}
                </Typography.Text>
                <Typography.Title heading={5}>
                  {Number(value ?? 0)}
                </Typography.Title>
              </div>
            ))}
          </Space>
        </Card>

        {(review.reviewed_signals ?? []).length ? (
          <Table
            rowKey="code"
            dataSource={review.reviewed_signals ?? []}
            pagination={false}
            columns={[
              {
                title: "标的",
                dataIndex: "code",
                render: (value: string) => (
                  <Link
                    to={`/reports/${encodeURIComponent(review.report_id)}#candidate-${encodeURIComponent(value)}`}
                    aria-label={`查看日报候选 ${value}`}
                  >
                    {value}
                  </Link>
                ),
              },
              {
                title: "名称",
                dataIndex: "name",
                render: (value: unknown) => displayCell(value),
              },
              {
                title: "结果",
                dataIndex: "review_result",
                render: (value: string) => (
                  <Space wrap>
                    <ReviewResultTag value={value} />
                    {value === "review_blocked" ? (
                      <Tag>复盘结果：复盘阻断</Tag>
                    ) : null}
                  </Space>
                ),
              },
              {
                title: "理由",
                dataIndex: "review_reason_codes",
                render: (value: unknown) => (
                  <Space wrap>
                    {stringList(value).map((reason) => (
                      <Tag key={reason}>{labelOf(reason)}</Tag>
                    ))}
                  </Space>
                ),
              },
            ]}
          />
        ) : (
          <Empty description="没有复盘样本" />
        )}
      </Space>
    </PageFrame>
  );
}
