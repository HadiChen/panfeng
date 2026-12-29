/**
 * 批次 55：Semi → antd 6 兼容层。
 *
 * 目的：把 Semi 特有的 prop 形状（Banner/Empty 的 title、Button 的
 * tertiary、Tag 的 prefixIcon、Descriptions 的 itemKey 子组件、Tabs 的
 * TabPane、SideSheet、Space 的 vertical、DatePicker 的字符串值、Select 的
 * optionList、Typography 的 tertiary）收敛到这一处 shim，页面层只改
 * import 来源，业务逻辑零改动。
 *
 * 纪律：本层不做任何数据加工；aria-label / data-testid 原样透传。
 */
import {
  Alert as AntAlert,
  Button as AntButton,
  DatePicker as AntDatePicker,
  Descriptions as AntDescriptions,
  Drawer as AntDrawer,
  Empty as AntEmpty,
  Input as AntInput,
  Select as AntSelect,
  Space as AntSpace,
  Tabs as AntTabs,
  Tag as AntTag,
  Tooltip as AntTooltip,
  Typography as AntTypography,
} from "antd";
import dayjs from "dayjs";
import type { CSSProperties, ReactNode } from "react";
import React, { forwardRef } from "react";

// 直接兼容的组件：Semi 与 antd 的用法在该项目里一致，原样再导出。
export { Card, Spin, Table, Tooltip } from "antd";

/* ---------------- HelpTip ---------------- */

/** 带简明悬停解释的字段/指标标签；无解释文本时退化为普通文字。 */
export function HelpTip({
  label,
  title,
  className,
}: {
  label: ReactNode;
  title?: ReactNode;
  className?: string;
}) {
  if (!title) return <span className={className}>{label}</span>;
  return (
    <AntTooltip title={title}>
      <span
        className={
          className ? `field-tip-trigger ${className}` : "field-tip-trigger"
        }
      >
        {label}
      </span>
    </AntTooltip>
  );
}

/* ---------------- Banner → Alert ---------------- */

type BannerType = "info" | "warning" | "danger";

export function Banner({
  type = "info",
  title,
  description,
  children,
  className,
}: {
  type?: BannerType;
  title?: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  className?: string;
  closeIcon?: unknown;
}) {
  const body = description ?? children;
  const alertType = type === "danger" ? "error" : type;
  if (title == null) {
    return (
      <AntAlert
        className={className}
        type={alertType}
        showIcon={false}
        title={typeof body === "string" || typeof body === "number" ? body : ""}
        description={
          typeof body === "string" || typeof body === "number"
            ? undefined
            : body
        }
      />
    );
  }
  return (
    <AntAlert
      className={className}
      type={alertType}
      showIcon
      title={title}
      description={body}
    />
  );
}

/* ---------------- Button ---------------- */

type SemiButtonProps = {
  type?: "primary" | "tertiary" | "secondary" | "danger" | "warning";
  theme?: string;
  size?: "small" | "default" | "large";
  icon?: ReactNode;
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
  disabled?: boolean;
  onClick?: () => void;
  "aria-label"?: string;
  "aria-labelledby"?: string;
  "data-testid"?: string;
};

export function Button({
  type,
  theme,
  size,
  children,
  ...rest
}: SemiButtonProps) {
  void theme;
  return (
    <AntButton
      {...rest}
      size={size === "default" ? undefined : size}
      type={
        type === "tertiary"
          ? "text"
          : type === "primary"
            ? "primary"
            : type === "danger"
              ? "primary"
              : "default"
      }
      danger={type === "danger"}
    >
      {children}
    </AntButton>
  );
}

/* ---------------- Alert ---------------- */

// antd 原生形状透传（批次 59：ResearchPage 直接用 message/description）。
export function Alert({
  type = "info",
  message,
  description,
  showIcon,
  children,
  className,
  style,
  onClose,
  "data-testid": dataTestId,
}: {
  type?: "success" | "info" | "warning" | "error";
  message?: ReactNode;
  description?: ReactNode;
  showIcon?: boolean;
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
  onClose?: () => void;
  "data-testid"?: string;
}) {
  return (
    <AntAlert
      type={type}
      message={message ?? children}
      description={description}
      showIcon={showIcon}
      className={className}
      style={style}
      onClose={onClose}
      data-testid={dataTestId}
    />
  );
}

/* ---------------- Typography ---------------- */

export const Typography = {
  Title: ({
    heading,
    level,
    children,
    ...rest
  }: {
    /** Semi 形状别名；antd 原生用 level。二选一。 */
    heading?: 1 | 2 | 3 | 4 | 5 | 6;
    level?: 1 | 2 | 3 | 4 | 5;
    children?: ReactNode;
    id?: string;
    className?: string;
    style?: CSSProperties;
  }) => {
    const resolved = heading ?? level;
    return (
      <AntTypography.Title
        level={(resolved ? Math.min(resolved, 5) : 5) as 1 | 2 | 3 | 4 | 5}
        {...rest}
      >
        {children}
      </AntTypography.Title>
    );
  },
  Text: ({
    type,
    children,
    ...rest
  }: {
    type?: "primary" | "secondary" | "tertiary" | "quaternary" | "danger";
    children?: ReactNode;
    className?: string;
    strong?: boolean;
    code?: boolean;
    style?: CSSProperties;
    copyable?: boolean | { text?: string };
  }) => (
    <AntTypography.Text
      {...rest}
      type={
        type === "tertiary" || type === "quaternary"
          ? "secondary"
          : type === "primary"
            ? undefined
            : type
      }
    >
      {children}
    </AntTypography.Text>
  ),
  Paragraph: ({
    type,
    children,
    ...rest
  }: {
    type?: "secondary" | "success" | "warning" | "danger";
    children?: ReactNode;
    className?: string;
    style?: CSSProperties;
  }) => (
    <AntTypography.Paragraph
      {...rest}
      type={type === "secondary" ? "secondary" : type}
    >
      {children}
    </AntTypography.Paragraph>
  ),
};

/* ---------------- Tag ---------------- */

// 柔和浅底高对比徽章（全部满足 WCAG AA ≥ 4.5:1），运行正向状态使用清透天蓝而非大块深绿。
const TAG_STYLES: Record<string, CSSProperties | undefined> = {
  grey: { color: "#334155", background: "#f1f5f9", borderColor: "#cbd5e1" },
  green: { color: "#075985", background: "#e0f2fe", borderColor: "#7dd3fc" },
  red: { color: "#b91c1c", background: "#fef2f2", borderColor: "#fecaca" },
  blue: { color: "#1d4ed8", background: "#eff6ff", borderColor: "#bfdbfe" },
  orange: { color: "#92400e", background: "#fffbeb", borderColor: "#fde68a" },
  purple: { color: "#5b21b6", background: "#f5f3ff", borderColor: "#ddd6fe" },
  cyan: { color: "#155e75", background: "#ecfeff", borderColor: "#a5f3fc" },
};

type TagProps = {
  color?: string;
  prefixIcon?: ReactNode;
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
  "aria-label"?: string;
  "data-testid"?: string;
};

// forwardRef：让 antd Tooltip 等需要持有引用的包裹组件能定位到真实 DOM，
// 否则自定义组件不接收 ref，Tooltip 会丢参照并报警告。
export const Tag = forwardRef<HTMLSpanElement, TagProps>(
  ({ color, prefixIcon, children, ...rest }, ref) => {
    const mapped = color ? TAG_STYLES[color] : undefined;
    return (
      <AntTag
        ref={ref}
        {...rest}
        style={mapped ? { ...mapped, ...rest.style } : rest.style}
        color={mapped ? undefined : color}
        icon={prefixIcon}
      >
        {children}
      </AntTag>
    );
  },
);

/* ---------------- Empty ---------------- */

export function Empty({
  title,
  description,
}: {
  title?: ReactNode;
  description?: ReactNode;
}) {
  return (
    <AntEmpty
      description={
        <>
          {title ? <strong>{title}</strong> : null}
          {description ? <div>{description}</div> : null}
        </>
      }
    />
  );
}

/* ---------------- Descriptions ---------------- */

function DescriptionsShim({
  data,
  children,
  row,
  column,
  className,
}: {
  data?: Array<{ key: ReactNode; value: ReactNode }>;
  children?: ReactNode;
  row?: boolean;
  column?: React.ComponentProps<typeof AntDescriptions>["column"];
  className?: string;
}) {
  void row;
  const items = data
    ? data.map((entry, index) => ({
        key: `${index}`,
        label: entry.key,
        children: entry.value,
      }))
    : React.Children.toArray(children)
        .filter(
          (
            child,
          ): child is React.ReactElement<{
            itemKey?: ReactNode;
            children?: ReactNode;
          }> => React.isValidElement(child) && "props" in child,
        )
        .map((child, index) => ({
          key: `${index}`,
          label: child.props.itemKey,
          children: child.props.children,
        }));
  return (
    <AntDescriptions className={className} column={column ?? 1} items={items} />
  );
}

export function Descriptions(
  props: React.ComponentProps<typeof DescriptionsShim>,
) {
  return <DescriptionsShim {...props} />;
}

function DescriptionsItem(_props: {
  itemKey?: ReactNode;
  children?: ReactNode;
}) {
  // 被 DescriptionsShim 以 children 解析方式消费，从不直接渲染。
  return null;
}
Descriptions.Item = DescriptionsItem;

/* ---------------- Tabs ---------------- */

type TabsItemsProp = React.ComponentProps<typeof AntTabs>["items"];

function TabsShim({
  children,
  className,
  type,
  defaultActiveKey,
  activeKey,
  onChange,
  items,
  destroyOnHidden,
}: {
  children?: ReactNode;
  className?: string;
  type?: string;
  defaultActiveKey?: string;
  /** antd 原生 items 模式：提供 items 时整体透传，不走 TabPane 解析。 */
  items?: TabsItemsProp;
  activeKey?: string;
  onChange?: (key: string) => void;
  destroyOnHidden?: boolean;
}) {
  void type;
  if (items) {
    return (
      <AntTabs
        className={className}
        defaultActiveKey={defaultActiveKey}
        activeKey={activeKey}
        onChange={onChange}
        items={items}
        destroyOnHidden={destroyOnHidden}
      />
    );
  }
  const parsedItems = React.Children.toArray(children)
    .filter(
      (
        child,
      ): child is React.ReactElement<{
        itemKey?: string;
        tab?: ReactNode;
        children?: ReactNode;
        forceRender?: boolean;
      }> => React.isValidElement(child) && "props" in child,
    )
    .map((child) => ({
      key: String(child.props.itemKey ?? ""),
      label: child.props.tab,
      children: child.props.children,
      // 审计/回归依赖所有 pane 的 DOM 同时存在（testing-library 断言
      // 不区分激活 tab）；默认按 TabPane 声明透传。
      forceRender: child.props.forceRender ?? false,
    }));
  return (
    <AntTabs
      className={className}
      defaultActiveKey={defaultActiveKey}
      items={parsedItems}
    />
  );
}

export function Tabs(props: React.ComponentProps<typeof TabsShim>) {
  return <TabsShim {...props} />;
}

function TabPane(_props: {
  tab?: ReactNode;
  itemKey?: string;
  children?: ReactNode;
  forceRender?: boolean;
}) {
  // 被 TabsShim 以 children 解析方式消费，从不直接渲染。
  return null;
}
Tabs.TabPane = TabPane;

/* ---------------- SideSheet → Drawer ---------------- */

export function SideSheet({
  visible,
  onCancel,
  title,
  footer,
  children,
  width,
  closable,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
}: {
  visible: boolean;
  onCancel?: () => void;
  title?: ReactNode;
  footer?: ReactNode;
  children?: ReactNode;
  width?: number;
  size?: string;
  placement?: string;
  closable?: boolean;
  closeOnEsc?: boolean;
  maskClosable?: boolean;
  "aria-label"?: string;
  "aria-labelledby"?: string;
}) {
  void closable;
  return (
    <AntDrawer
      open={visible}
      onClose={onCancel}
      title={title}
      footer={footer}
      size={width ?? 520}
      aria-label={ariaLabel}
      aria-labelledby={ariaLabelledBy}
      destroyOnHidden
    >
      {children}
    </AntDrawer>
  );
}

/* ---------------- Space ---------------- */

export function Space({
  vertical,
  spacing,
  align,
  children,
  className,
  style,
  "aria-label": ariaLabel,
  wrap,
}: {
  vertical?: boolean;
  spacing?: "small" | "medium" | "large" | "spacing";
  align?: "start" | "end" | "center" | "baseline";
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
  "aria-label"?: string;
  wrap?: boolean;
}) {
  return (
    <AntSpace
      className={className}
      style={style}
      orientation={vertical ? "vertical" : "horizontal"}
      align={align}
      size={
        spacing === "medium"
          ? "middle"
          : spacing === "spacing"
            ? undefined
            : spacing
      }
      aria-label={ariaLabel}
      wrap={wrap ?? true}
    >
      {children}
    </AntSpace>
  );
}

/* ---------------- DatePicker ---------------- */

export function DatePicker({
  value,
  onChange,
  format,
  placeholder,
  className,
  style,
  "aria-labelledby": ariaLabelledBy,
}: {
  value?: string;
  onChange?: (date: unknown, value: string | string[]) => void;
  format?: string;
  placeholder?: string;
  className?: string;
  style?: CSSProperties;
  type?: string;
  inputReadOnly?: boolean;
  "aria-labelledby"?: string;
}) {
  void format;
  return (
    <AntDatePicker
      className={className}
      style={style}
      value={value ? dayjs(value) : null}
      placeholder={placeholder}
      aria-labelledby={ariaLabelledBy}
      format="YYYY-MM-DD"
      onChange={(_date, dateString) => {
        const text =
          typeof dateString === "string" ? dateString : (dateString?.[0] ?? "");
        onChange?.(null, text);
      }}
    />
  );
}

/* ---------------- Select ---------------- */

export function Select({
  optionList,
  options,
  showClear,
  onChange,
  value,
  placeholder,
  className,
  style,
  id,
  "aria-label": ariaLabel,
  "aria-labelledby": ariaLabelledBy,
  "data-testid": dataTestId,
}: {
  optionList?: Array<{ label: ReactNode; value: string }>;
  /** antd 原生别名，与 optionList 等价（批次 59）。 */
  options?: Array<{ label: ReactNode; value: string }>;
  showClear?: boolean;
  onChange?: (value: string) => void;
  value?: string;
  placeholder?: string;
  className?: string;
  style?: CSSProperties;
  id?: string;
  "aria-label"?: string;
  "aria-labelledby"?: string;
  "data-testid"?: string;
}) {
  return (
    <AntSelect
      className={className}
      style={style}
      id={id}
      aria-label={ariaLabel}
      aria-labelledby={ariaLabelledBy}
      data-testid={dataTestId}
      value={value ?? null}
      placeholder={placeholder}
      allowClear={showClear}
      options={optionList ?? options}
      onChange={(next) => onChange?.(typeof next === "string" ? next : "")}
    />
  );
}

/* ---------------- Input ---------------- */

export function Input({
  onChange,
  value,
  className,
  style,
  id,
  "aria-label": ariaLabel,
}: {
  onChange?: (value: string) => void;
  value?: string;
  className?: string;
  style?: CSSProperties;
  id?: string;
  "aria-label"?: string;
}) {
  return (
    <AntInput
      className={className}
      style={style}
      id={id}
      aria-label={ariaLabel}
      value={value}
      onChange={(event) => onChange?.(event.target.value)}
    />
  );
}
