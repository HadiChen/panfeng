import {
  CheckCircleOutlined,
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
    color: "green" | "orange" | "red" | "grey";
    icon: ReactNode;
  }
> = {
  ready: {
    text: "就绪",
    color: "green",
    icon: <CheckCircleOutlined aria-label="就绪图标" />,
  },
  partial: {
    text: "部分可用",
    color: "orange",
    icon: <WarningOutlined aria-label="部分可用图标" />,
  },
  blocked: {
    text: "阻断",
    color: "red",
    icon: <StopOutlined aria-label="阻断图标" />,
  },
};

export function DecisionStatusTag({ value }: { value: string }): ReactNode {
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
      aria-label={`决策状态 ${state.text}`}
    >
      {state.text}
    </Tag>
  );
}
