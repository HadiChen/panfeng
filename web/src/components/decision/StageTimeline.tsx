import { formatDateTime, labelOf } from "../../display";

/**
 * 阶段流水（只读展示件）。
 *
 * 兼容两种真实工件形状：候选级 {stage, transition, rule} 与
 * 决策级 {from, to, at}。非数组或空数组渲染「未提供」。
 */

function Missing() {
  return <span className="decision-missing">未提供</span>;
}

export function StageTimeline({ history }: { history: unknown }) {
  if (!Array.isArray(history) || history.length === 0) {
    return (
      <section className="decision-timeline" aria-label="阶段流水">
        <Missing />
      </section>
    );
  }

  return (
    <ol className="decision-timeline" aria-label="阶段流水">
      {history.map((raw) => {
        const item =
          typeof raw === "object" && raw !== null
            ? (raw as Record<string, unknown>)
            : {};
        const from =
          typeof item.stage === "string"
            ? item.stage
            : typeof item.from === "string"
              ? item.from
              : null;
        const to =
          typeof item.transition === "string"
            ? item.transition
            : typeof item.to === "string"
              ? item.to
              : null;
        const at = typeof item.at === "string" ? item.at : null;
        const rule = typeof item.rule === "string" ? item.rule : null;
        return (
          // 冻结工件行：内容即身份且永不重排，用内容摘要作 key。
          <li className="decision-timeline-row" key={JSON.stringify(item)}>
            <span className="decision-timeline-stage">
              {from ? labelOf(from) : "?"}
            </span>
            <span className="decision-timeline-arrow" aria-hidden="true">
              →
            </span>
            <span className="decision-timeline-stage">
              {to ? labelOf(to) : "?"}
            </span>
            {rule ? (
              <code className="decision-timeline-rule">{labelOf(rule)}</code>
            ) : null}
            {at ? (
              <span className="decision-timeline-at">{formatDateTime(at)}</span>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}
