/**
 * R-3 屏1「结论带」+ 屏2「阻断清单」。
 *
 * 数据全部来自后端投影层派生的 verdict / blockers：前端只渲染，不拼结论句、
 * 不重算 affected、不改规则优先级（方案 7.1 明确禁止前端重算）。
 *
 * fail-closed：verdict 缺失（派生失败）= 未取证，绝不显示「无阻断」；
 * blockers 为空且 verdict 存在 = 真的没有阻断项，两者必须区分。
 */

import { labelOf } from "../../display/labels";
import { Tooltip } from "../../ui";

interface VerdictView {
  headline?: string;
  counts?: {
    confirmed_entry?: number;
    watch_only?: number;
    rejected?: number;
  };
  primary_blocker?: string | null;
}

interface BlockerView {
  layer: string;
  rule: string;
  current: string;
  required: string;
  scope?: string;
  affected: number;
  derived?: boolean;
  [key: string]: unknown;
}

const LAYER_TITLES: Record<string, string> = {
  data: "数据门",
  market: "市场",
  sector: "板块",
  structure: "结构",
  setup: "形态",
};

function asVerdict(value: unknown): VerdictView | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  if (typeof record.headline !== "string") return null;
  return record as unknown as VerdictView;
}

function asBlockers(value: unknown): BlockerView[] | null {
  if (!Array.isArray(value)) return null;
  return value.filter(
    (item): item is BlockerView =>
      !!item &&
      typeof item === "object" &&
      typeof (item as BlockerView).rule === "string" &&
      typeof (item as BlockerView).affected === "number" &&
      typeof (item as BlockerView).layer === "string",
  );
}

export function DecisionAnswerBar({ verdict }: { verdict: unknown }) {
  const parsed = asVerdict(verdict);
  if (!parsed) {
    return (
      <section
        className="decision-answer decision-answer-unknown"
        aria-label="结论带"
      >
        <span className="decision-answer-kicker">今日结论</span>
        <strong>未取证</strong>
        <span className="decision-answer-note">
          后端未能派生结论；原始判据请查看「审计」与「原始 DTO」，此处不猜测。
        </span>
      </section>
    );
  }
  const counts = parsed.counts ?? {};
  return (
    <section className="decision-answer" aria-label="结论带">
      <span className="decision-answer-kicker">今日结论</span>
      <strong className="decision-answer-headline">{parsed.headline}</strong>
      <div className="decision-answer-counts">
        <span>确认进场 {counts.confirmed_entry ?? 0}</span>
        <span>仅观察 {counts.watch_only ?? 0}</span>
        <span>剔除 {counts.rejected ?? 0}</span>
      </div>
    </section>
  );
}

export function DecisionBlockers({
  blockers,
  verdictAvailable,
}: {
  blockers: unknown;
  verdictAvailable: boolean;
}) {
  const parsed = asBlockers(blockers);
  if (!parsed || !verdictAvailable) {
    return (
      <section className="decision-blockers" aria-label="阻断清单">
        <h3>阻断清单</h3>
        <p className="decision-blockers-unknown">
          未取证：无法确认是否存在阻断项。
        </p>
      </section>
    );
  }
  if (!parsed.length) {
    return (
      <section className="decision-blockers" aria-label="阻断清单">
        <h3>阻断清单</h3>
        <p>无阻断项。</p>
      </section>
    );
  }
  return (
    <section className="decision-blockers" aria-label="阻断清单">
      <h3>阻断清单</h3>
      <table className="decision-blocker-table">
        <thead>
          <tr>
            <th scope="col">层</th>
            <th scope="col">规则</th>
            <th scope="col">当前</th>
            <th scope="col">需要</th>
            <th scope="col">影响</th>
          </tr>
        </thead>
        <tbody>
          {parsed.map((item) => (
            <tr key={item.rule}>
              <td>{LAYER_TITLES[item.layer] ?? item.layer}</td>
              <td>
                <code>{item.rule}</code>
                {item.derived ? (
                  <Tooltip title="该规则未匹配人工分层表，按原文归入形态层展示；未丢失。">
                    <span className="blocker-derived">· 未分层</span>
                  </Tooltip>
                ) : null}
              </td>
              <td>{labelOf(item.current)}</td>
              <td>{item.required}</td>
              <td className="blocker-affected">{item.affected} 只</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
