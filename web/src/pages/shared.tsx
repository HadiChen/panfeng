import { IconRefresh } from "@douyinfe/semi-icons";
import { Banner, Button, Empty, Spin, Typography } from "@douyinfe/semi-ui";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { DashboardApiError } from "../api/client";

export function PageFrame({
  title,
  children,
  action,
}: {
  title: string;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="dashboard-page">
      <div className="page-heading">
        <Typography.Title heading={2}>{title}</Typography.Title>
        {action}
      </div>
      {children}
    </div>
  );
}

export function V1ArchiveNotice() {
  // 这些页面读的是 v1 数据库索引，而 v1 日报已于 2026-09-18 停产：内容只会
  // 停在停产那天，永不再增长。不加这句提示，用户会把一成不变的旧数据当成
  // 最新数据 —— 而最新决策其实在「决策」页（v2 工件）。
  return (
    <Banner
      type="info"
      closeIcon={null}
      description="v1 日报已于 2026-09-18 停产，本页只展示停产前的历史归档，不会有新增。最新决策请查看「决策」页。"
    />
  );
}

export function QueryPanel({
  children,
  actions,
  ariaLabel,
}: {
  children: ReactNode;
  actions?: ReactNode;
  ariaLabel?: string;
}) {
  return (
    <section className="query-panel" aria-label={ariaLabel}>
      <div className="query-panel-grid">{children}</div>
      {actions ? <div className="query-panel-actions">{actions}</div> : null}
    </section>
  );
}

export function LoadingState({ label = "正在读取" }: { label?: string }) {
  return (
    <div className="page-state" role="status" aria-label={label}>
      <Spin size="large" />
      <Typography.Text type="tertiary">{label}</Typography.Text>
    </div>
  );
}
export function EmptyState({
  title = "暂无记录",
  description,
}: {
  title?: string;
  description?: string;
}) {
  return <Empty title={title} description={description} />;
}
export function ErrorState({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  const message =
    error instanceof DashboardApiError ? error.message : "本地工件暂时不可用";
  return (
    <Banner
      type="danger"
      title="读取失败"
      description={message}
      closeIcon={null}
    >
      {onRetry ? (
        <Button type="tertiary" icon={<IconRefresh />} onClick={onRetry}>
          重新读取
        </Button>
      ) : null}
    </Banner>
  );
}

export function isNotFound(error: unknown, code?: string) {
  return (
    error instanceof DashboardApiError &&
    error.status === 404 &&
    (!code || error.body?.code === code)
  );
}

export function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

export function asRecords(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.map(asRecord) : [];
}

export function textValue(value: unknown, fallback = "-") {
  if (typeof value === "string" || typeof value === "number")
    return String(value);
  if (typeof value === "boolean") return value ? "是" : "否";
  return fallback;
}

export function formatDate(value: unknown): string {
  const raw = textValue(value, "");
  return raw.includes("T") ? raw.slice(0, 10) : raw || "未提供";
}

export function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

export function ReportLink({ reportId }: { reportId: string }) {
  return (
    <Link to={`/reports/${encodeURIComponent(reportId)}`}>{reportId}</Link>
  );
}
