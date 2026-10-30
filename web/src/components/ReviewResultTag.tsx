import {
  CheckCircleOutlined,
  ClockCircleOutlined,
  InfoCircleOutlined,
  QuestionCircleOutlined,
  StopOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import type { ReactNode } from "react";
import { Tag } from "../ui";

const labels: Record<
  string,
  {
    text: string;
    color: "green" | "orange" | "red" | "blue" | "grey";
    icon: ReactNode;
  }
> = {
  confirmed: {
    text: "已确认",
    color: "green",
    icon: <CheckCircleOutlined aria-label="已确认图标" />,
  },
  missed: {
    text: "遗漏",
    color: "red",
    icon: <StopOutlined aria-label="遗漏图标" />,
  },
  not_missed: {
    text: "未遗漏",
    color: "blue",
    icon: <InfoCircleOutlined aria-label="未遗漏图标" />,
  },
  false_positive: {
    text: "误报",
    color: "orange",
    icon: <WarningOutlined aria-label="误报图标" />,
  },
  pending: {
    text: "待评价",
    color: "grey",
    icon: <ClockCircleOutlined aria-label="待评价图标" />,
  },
  ambiguous: {
    text: "有歧义",
    color: "orange",
    icon: <WarningOutlined aria-label="有歧义图标" />,
  },
  review_blocked: {
    text: "复盘阻断",
    color: "red",
    icon: <StopOutlined aria-label="复盘阻断图标" />,
  },
};

export function ReviewResultTag({ value }: { value: string }) {
  const boundedValue = value.length <= 64 ? value : `${value.slice(0, 61)}...`;
  const state = labels[value] ?? {
    text: `未知状态: ${boundedValue}`,
    color: "grey" as const,
    icon: <QuestionCircleOutlined aria-label="未知状态图标" />,
  };
  return (
    <Tag
      color={state.color}
      prefixIcon={state.icon}
      aria-label={`复盘结果 ${state.text}`}
    >
      {state.text}
    </Tag>
  );
}
