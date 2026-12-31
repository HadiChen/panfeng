import { ReloadOutlined } from "@ant-design/icons";
import { Table } from "antd";
import type { TableProps } from "antd/es/table";
import { type ReactNode, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { DashboardApiError } from "../api/client";
import { displayText, formatDate as formatLocalDate } from "../display";
import { Banner, Button, Empty, Spin, Typography } from "../ui";

export function PageFrame({
  title,
  subtitle,
  children,
  action,
}: {
  title: string;
  subtitle?: ReactNode;
  children: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="dashboard-page">
      <div className="page-heading">
        <div className="page-heading-block">
          <Typography.Title heading={2} className="page-heading-title">
            {title}
          </Typography.Title>
          {subtitle ? (
            <div className="page-heading-subtitle">{subtitle}</div>
          ) : null}
        </div>
        {action}
      </div>
      {children}
    </div>
  );
}

export function V1ArchiveNotice() {
  // 历史归档页读的是停产的日报索引，内容不再增长。保留一句中性提示，
  // 避免通过旧链接进来的人把归档当成当日最新结论。
  return (
    <Banner
      type="info"
      closeIcon={null}
      description="本页为历史归档，内容已停止更新，不会有新增。最新决策请查看「决策工作台」。"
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
        <Button type="tertiary" icon={<ReloadOutlined />} onClick={onRetry}>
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

/** 原始值转字符串：不翻译、不格式化，仅供内部与调试视图使用。 */
export function rawTextValue(value: unknown, fallback = "-") {
  if (typeof value === "string" || typeof value === "number")
    return String(value);
  if (typeof value === "boolean") return value ? "是" : "否";
  return fallback;
}

/**
 * 展示层统一出口：任意值 → 中文可读文本。
 * 枚举/理由码/因子名走中文映射，ISO 时间统一 UTC+8 且精确到秒，
 * 未命中的技术标识（股票代码、gate key、MA5 等）原样返回。
 * 所有面向用户的文本都应走这里，不要在组件里直接 String(value) 上屏。
 */
export function textValue(value: unknown, fallback = "-"): string {
  return displayText(value, fallback);
}

/** 只取日期；带时区时按北京时间的日期取，避免 UTC 跨日取错天。 */
export function formatDate(value: unknown): string {
  return formatLocalDate(value);
}

export function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

export {
  displayCell,
  displayList,
  fieldLabel,
  formatClock,
  formatDateTime,
  keyOf,
  labelOf,
} from "../display";

export function ReportLink({ reportId }: { reportId: string }) {
  return (
    <Link to={`/reports/${encodeURIComponent(reportId)}`}>{reportId}</Link>
  );
}

// antd Table 的横向滚动容器（overflow-x:auto）默认不可聚焦，移动端会触发
// axe scrollable-region-focusable；挂载后给滚动容器补 tabIndex=0，键盘可滚。
export function ScrollableTable<Row extends object>(props: TableProps<Row>) {
  const hostRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    for (const scroller of host.querySelectorAll<HTMLElement>(
      ".ant-table-content, .ant-table-body",
    )) {
      scroller.tabIndex = 0;
    }
  });
  return (
    <div ref={hostRef}>
      <Table<Row> {...props} />
    </div>
  );
}
