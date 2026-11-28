import {
  CheckCircleOutlined,
  InfoCircleOutlined,
  QuestionCircleOutlined,
  StopOutlined,
  WarningOutlined,
} from "@ant-design/icons";
import type { ReactNode } from "react";
import { keyOf, labelOf } from "../display";
import { Tag } from "../ui";

type State = {
  color: "green" | "orange" | "red" | "blue" | "grey";
  icon: ReactNode;
};

const styles: Record<string, State> = {
  available: {
    color: "green",
    icon: <CheckCircleOutlined aria-label="可用图标" />,
  },
  unavailable: {
    color: "red",
    icon: <StopOutlined aria-label="不可用图标" />,
  },
  stale: {
    color: "orange",
    icon: <WarningOutlined aria-label="过期图标" />,
  },
  conflict: {
    color: "red",
    icon: <WarningOutlined aria-label="冲突图标" />,
  },
  single_source: {
    color: "blue",
    icon: <InfoCircleOutlined aria-label="单源图标" />,
  },
  partial: {
    color: "orange",
    icon: <WarningOutlined aria-label="部分可用图标" />,
  },
  unknown: {
    color: "grey",
    icon: <QuestionCircleOutlined aria-label="未判定图标" />,
  },
};

const unknownStyle: State = {
  color: "grey",
  icon: <QuestionCircleOutlined aria-label="未知状态图标" />,
};

export function SourceGateBadge({ value }: { value: string }) {
  const boundedValue = value.length <= 64 ? value : `${value.slice(0, 61)}...`;
  const translated = labelOf(boundedValue);
  // 命中统一字典即直接显示中文；未命中才保留「未知状态」兜底（全角冒号）。
  // 上游可能已经过统一展示层（值为中文），反查回英文 key 才能命中样式表。
  const state = styles[keyOf(value)] ?? unknownStyle;
  const known = state !== unknownStyle || translated !== boundedValue;
  const text = known ? translated : `未知状态：${translated}`;
  return (
    <Tag
      color={state.color}
      prefixIcon={state.icon}
      aria-label={`数据门状态 ${text}`}
    >
      {text}
    </Tag>
  );
}
