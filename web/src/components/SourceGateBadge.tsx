import {
  IconAlertTriangle,
  IconHelpCircle,
  IconInfoCircle,
  IconStop,
  IconTickCircle,
} from "@douyinfe/semi-icons";
import { Tag } from "@douyinfe/semi-ui";
import type { ReactNode } from "react";

const labels: Record<
  string,
  {
    text: string;
    color: "green" | "orange" | "red" | "blue" | "grey";
    icon: ReactNode;
  }
> = {
  available: {
    text: "可用",
    color: "green",
    icon: <IconTickCircle aria-label="可用图标" />,
  },
  unavailable: {
    text: "不可用",
    color: "red",
    icon: <IconStop aria-label="不可用图标" />,
  },
  stale: {
    text: "过期",
    color: "orange",
    icon: <IconAlertTriangle aria-label="过期图标" />,
  },
  conflict: {
    text: "冲突",
    color: "red",
    icon: <IconAlertTriangle aria-label="冲突图标" />,
  },
  single_source: {
    text: "单源",
    color: "blue",
    icon: <IconInfoCircle aria-label="单源图标" />,
  },
  partial: {
    text: "部分可用",
    color: "orange",
    icon: <IconAlertTriangle aria-label="部分可用图标" />,
  },
  unknown: {
    text: "未判定",
    color: "grey",
    icon: <IconHelpCircle aria-label="未判定图标" />,
  },
};

export function SourceGateBadge({ value }: { value: string }) {
  const boundedValue = value.length <= 64 ? value : `${value.slice(0, 61)}...`;
  const state = labels[value] ?? {
    text: `未知状态: ${boundedValue}`,
    color: "grey" as const,
    icon: <IconHelpCircle aria-label="未知状态图标" />,
  };
  return (
    <Tag
      color={state.color}
      prefixIcon={state.icon}
      aria-label={`数据门状态 ${state.text}`}
    >
      {state.text}
    </Tag>
  );
}
