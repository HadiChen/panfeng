/**
 * 候选矩阵：把 N 只候选压成一张紧凑表，一屏看全关键列。
 *
 * 数据全部来自决策包冻结候选，列值只做展示层翻译（labelOf）与数字格式
 * （display/format），不重算、不推断、不补默认值。缺字段一律「—」。
 * 点击行由调用方决定是否打开详情；本组件只负责发事件，不持有业务状态。
 */

import { formatPrice } from "../../display/format";
import { labelOf } from "../../display/labels";
import { Tag, Tooltip } from "../../ui";
import { SymbolCode } from "../SymbolCode";

function asRecord(value: unknown): Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function num(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim() !== "") {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return null;
}

function text(value: unknown): string {
  return typeof value === "string" && value.trim() ? value : "";
}

export interface MatrixCandidate {
  id: string;
  code: string;
  structure: string;
  setup: string;
  classification: string;
  risk: string;
  price: number | null;
  trigger: number | null;
  invalidation: number | null;
  blockers: string[];
}

export function matrixCandidate(raw: unknown): MatrixCandidate {
  const row = asRecord(raw);
  const setupEval = asRecord(row.setup_evaluation);
  const overlay = asRecord(row.risk_overlay);
  const id = text(row.candidate_id) || text(row.code) || text(row.symbol);
  const code = text(row.code) || text(row.symbol) || id;
  const reasons = Array.isArray(row.reason_codes)
    ? row.reason_codes.filter(
        (item): item is string =>
          typeof item === "string" &&
          (item.startsWith("veto:") || item.startsWith("condition_failed:")),
      )
    : [];
  const riskRaw =
    text(overlay.overlay) ||
    text(overlay.status) ||
    (typeof row.risk_overlay === "string" ? text(row.risk_overlay) : "");
  return {
    id,
    code,
    structure: text(row.structure_stage),
    setup: text(setupEval.setup_type) || text(row.setup_type),
    classification: text(row.classification),
    risk: riskRaw,
    price: num(row.current_price),
    trigger: num(setupEval.trigger_price ?? row.trigger_price),
    invalidation: num(setupEval.invalidation_price ?? row.invalidation_price),
    blockers: reasons,
  };
}

/** classification → 柔和蓝/中性灰，绝不用红绿表示好坏。 */
function classTone(classification: string): "blue" | "grey" {
  return classification === "confirmed_entry" ? "blue" : "grey";
}

export function CandidateMatrix({
  candidates,
  selectedId,
  onSelect,
}: {
  candidates: MatrixCandidate[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  if (!candidates.length) return null;
  return (
    <div className="table-scroll-region">
      <table className="candidate-matrix" aria-label="候选矩阵">
        <colgroup>
          <col style={{ width: "40px" }} />
          <col style={{ width: "164px" }} />
          <col style={{ width: "92px" }} />
          <col style={{ width: "110px" }} />
          <col style={{ width: "86px" }} />
          <col style={{ width: "78px" }} />
          <col style={{ width: "72px" }} />
          <col style={{ width: "72px" }} />
          <col style={{ width: "72px" }} />
          <col />
        </colgroup>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">标的</th>
            <th scope="col">结构</th>
            <th scope="col">形态</th>
            <th scope="col">结论</th>
            <th scope="col">风险</th>
            <th scope="col" className="matrix-num-col">
              现价
            </th>
            <th scope="col" className="matrix-num-col">
              触发
            </th>
            <th scope="col" className="matrix-num-col">
              失效
            </th>
            <th scope="col">卡点</th>
          </tr>
        </thead>
        <tbody>
          {candidates.map((row, index) => {
            const blockerText = row.blockers.length
              ? row.blockers.map((code) => labelOf(code)).join("、")
              : "—";
            return (
              <tr
                key={row.id || `row-${index}`}
                className={selectedId === row.id ? "is-selected" : undefined}
                onClick={() => row.id && onSelect(row.id)}
                onKeyDown={(event) => {
                  if ((event.key === "Enter" || event.key === " ") && row.id) {
                    event.preventDefault();
                    onSelect(row.id);
                  }
                }}
                tabIndex={row.id ? 0 : undefined}
                aria-label={`候选矩阵 第 ${index + 1} 行`}
              >
                <td className="matrix-rank">
                  {String(index + 1).padStart(2, "0")}
                </td>
                <td>
                  <SymbolCode code={row.code} />
                </td>
                <td>{row.structure ? labelOf(row.structure) : "—"}</td>
                <td>{row.setup ? labelOf(row.setup) : "—"}</td>
                <td>
                  <Tag color={classTone(row.classification)}>
                    {row.classification ? labelOf(row.classification) : "—"}
                  </Tag>
                </td>
                <td>
                  {row.risk ? (
                    <Tag color="orange">{labelOf(row.risk)}</Tag>
                  ) : (
                    "—"
                  )}
                </td>
                <td className="matrix-num">{formatPrice(row.price)}</td>
                <td className="matrix-num">{formatPrice(row.trigger)}</td>
                <td className="matrix-num">{formatPrice(row.invalidation)}</td>
                <td className="matrix-blockers">
                  {row.blockers.length > 1 ? (
                    <Tooltip title={blockerText}>
                      <span className="matrix-blocker-compact">
                        {labelOf(row.blockers[0])}{" "}
                        <span className="reason-more-chip">
                          +{row.blockers.length - 1}
                        </span>
                      </span>
                    </Tooltip>
                  ) : (
                    blockerText
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
