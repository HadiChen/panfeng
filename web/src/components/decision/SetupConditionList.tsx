import type { ReactNode } from "react";
import { displayList, labelOf } from "../../display";
import { Tag } from "../../ui";

/**
 * 形态条件清单（只读展示件）。
 *
 * 数据来自冻结候选的 ``setup_evaluation``。展示层绝不补值：evaluation
 * 缺失或类型不符时渲染「未提供」，条件 state 词表之外的取值原样显示、
 * 永不升级为通过。
 */

const STATE_LABELS: Record<
  string,
  { text: string; color: "green" | "red" | "orange" }
> = {
  passed: { text: "通过", color: "green" },
  failed: { text: "失败", color: "red" },
  missing: { text: "缺失", color: "orange" },
};

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function stringList(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter((item): item is string => typeof item === "string")
    : [];
}

function Missing() {
  return <span className="decision-missing">未提供</span>;
}

export function SetupConditionList({ evaluation }: { evaluation: unknown }) {
  const record = asRecord(evaluation);
  const rawConditions = record.conditions;
  if (!Array.isArray(rawConditions)) {
    return <Missing />;
  }

  const required = stringList(record.required);
  const supporting = stringList(record.supporting);
  const veto = stringList(record.veto);

  return (
    <section className="decision-setup" aria-label="形态条件清单">
      <ul className="decision-condition-list">
        {rawConditions.map((raw, index) => {
          const condition = asRecord(raw);
          const name =
            typeof condition.name === "string"
              ? condition.name
              : `条件 ${index + 1}`;
          const state =
            typeof condition.state === "string" ? condition.state : "unknown";
          const badge = STATE_LABELS[state];
          const refs = stringList(condition.evidence_refs);
          const requiredFlag = condition.required === true ? "必选" : "可选";
          const reasonCode =
            typeof condition.reason_code === "string"
              ? condition.reason_code
              : null;
          return (
            <li
              className="decision-condition-row"
              // 冻结工件行：内容即身份且永不重排，用内容摘要作 key。
              key={JSON.stringify(raw)}
              aria-label={`形态条件 ${name}`}
            >
              <span className="decision-condition-name">{labelOf(name)}</span>
              {badge ? (
                <Tag color={badge.color}>{badge.text}</Tag>
              ) : (
                <Tag color="grey">{labelOf(state)}</Tag>
              )}
              <span className="decision-condition-req">{requiredFlag}</span>
              {reasonCode ? (
                <code className="decision-condition-reason">
                  {labelOf(reasonCode)}
                </code>
              ) : null}
              {refs.length ? (
                <span className="decision-condition-refs">
                  证据 {refs.length} 条
                </span>
              ) : null}
            </li>
          );
        })}
      </ul>
      <dl className="decision-condition-groups">
        <ConditionGroup label="必选条件" items={required} />
        <ConditionGroup label="辅助条件" items={supporting} />
        <ConditionGroup label="否决项" items={veto} />
        {record.t1_required === true ? (
          <>
            <dt>T+1 必需</dt>
            <dd>是</dd>
          </>
        ) : null}
      </dl>
    </section>
  );
}

function ConditionGroup({
  label,
  items,
}: {
  label: string;
  items: string[];
}): ReactNode {
  return (
    <>
      <dt>{label}</dt>
      <dd>{items.length ? displayList(items) : "-"}</dd>
    </>
  );
}
