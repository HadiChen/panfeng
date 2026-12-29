import { useState } from "react";
import { displayList, labelOf } from "../../display";
import { Button, Tag } from "../../ui";

/**
 * 冲突处置结构化卡（只读展示件）。
 *
 * 兼容两种真实工件形状：
 * - pipeline 形状：{symbol, resolution_rule, winner{...}, reconfirmation_conditions, suppressed}
 * - 旧形状：{conflict, resolution, reason}
 * 展示层绝不补值：空列表渲染「未提供」。
 */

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

export function ConflictResolutionCard({
  resolutions,
}: {
  resolutions: unknown;
}) {
  const [expanded, setExpanded] = useState(false);

  if (!Array.isArray(resolutions) || resolutions.length === 0) {
    return (
      <section className="decision-conflicts" aria-label="冲突处置">
        <Missing />
      </section>
    );
  }

  const visible = expanded ? resolutions : resolutions.slice(0, 6);
  const hiddenCount = Math.max(0, resolutions.length - visible.length);

  return (
    <section className="decision-conflicts-wrap" aria-label="冲突处置">
      <ul className="decision-conflicts">
        {visible.map((raw, index) => {
          const item = asRecord(raw);
          const symbol =
            typeof item.symbol === "string"
              ? item.symbol
              : typeof item.conflict === "string"
                ? item.conflict
                : `处置 ${index + 1}`;
          return (
            <li
              className="decision-conflict-row"
              key={JSON.stringify(item)}
              aria-label={`冲突处置 ${symbol}`}
            >
              <div className="decision-conflict-head">
                <code>{symbol}</code>
                {typeof item.resolution_rule === "string" ? (
                  <Tag color="blue">{labelOf(item.resolution_rule)}</Tag>
                ) : null}
                {typeof item.resolution === "string" ? (
                  <Tag color="blue">{labelOf(item.resolution)}</Tag>
                ) : null}
              </div>
              {(() => {
                const winner = asRecord(item.winner);
                const parts: string[] = [];
                if (typeof winner.action_type === "string")
                  parts.push(labelOf(winner.action_type));
                if (typeof winner.classification === "string")
                  parts.push(labelOf(winner.classification));
                const reasons = stringList(winner.reason_codes);
                if (parts.length || reasons.length) {
                  return (
                    <p className="decision-conflict-winner">
                      采纳：{parts.join(" / ")}
                      {reasons.length
                        ? `（${displayList(reasons, "、")}）`
                        : ""}
                    </p>
                  );
                }
                return null;
              })()}
              {typeof item.reason === "string" ? (
                <p className="decision-conflict-winner">
                  理由：{labelOf(item.reason)}
                </p>
              ) : null}
              {(() => {
                const reconfirm = stringList(item.reconfirmation_conditions);
                if (!reconfirm.length) return null;
                return (
                  <p className="decision-conflict-reconfirm">
                    重新确认条件：{displayList(reconfirm, "、")}
                  </p>
                );
              })()}
              {Array.isArray(item.suppressed) && item.suppressed.length ? (
                <p className="decision-conflict-suppressed">
                  压制 {item.suppressed.length} 条
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
      {resolutions.length > 6 ? (
        <div className="table-expand-footer">
          <Button
            type="tertiary"
            size="small"
            onClick={() => setExpanded((prev) => !prev)}
          >
            {expanded
              ? "收起冲突处置记录"
              : `展开其余 ${hiddenCount} 条冲突处置`}
          </Button>
        </div>
      ) : null}
    </section>
  );
}
