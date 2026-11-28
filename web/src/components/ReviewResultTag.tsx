import {
  CheckCircleOutlined,
  ClockCircleOutlined,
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
  confirmed: {
    color: "green",
    icon: <CheckCircleOutlined aria-label="已确认图标" />,
  },
  missed: {
    color: "red",
    icon: <StopOutlined aria-label="遗漏图标" />,
  },
  not_missed: {
    color: "blue",
    icon: <InfoCircleOutlined aria-label="未遗漏图标" />,
  },
  false_positive: {
    color: "orange",
    icon: <WarningOutlined aria-label="误报图标" />,
  },
  pending: {
    color: "grey",
    icon: <ClockCircleOutlined aria-label="待评价图标" />,
  },
  ambiguous: {
    color: "orange",
    icon: <WarningOutlined aria-label="有歧义图标" />,
  },
  review_blocked: {
    color: "red",
    icon: <StopOutlined aria-label="复盘阻断图标" />,
  },
};

const unknownStyle: State = {
  color: "grey",
  icon: <QuestionCircleOutlined aria-label="未知状态图标" />,
};

export function ReviewResultTag({ value }: { value: string }) {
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
      aria-label={`复盘结果 ${text}`}
    >
      {text}
    </Tag>
  );
}
