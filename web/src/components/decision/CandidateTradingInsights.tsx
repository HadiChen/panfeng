/**
 * 从冻结候选的 auxiliary_evidence 与 execution_risk 中提取面向看盘的判断卡片。
 *
 * 纪律：
 *  - 严格只读展示，不重算、不补默认值、不猜测缺失字段；
 *  - 当辅助证据与极端风控字段均缺失时返回 null（保持 fail-closed）。
 */

import {
  displayList,
  formatCleanNumber,
  formatPrice,
  formatRatio,
  formatSignedPercent,
  labelOf,
} from "../../display";
import { Tag, Typography } from "../../ui";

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

function str(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

function strArray(value: unknown): string[] {
  return Array.isArray(value)
    ? value.filter(
        (item): item is string =>
          typeof item === "string" && item.trim() !== "",
      )
    : [];
}

function chipPositionText(position: string | null): string | null {
  if (position === "above") return "现价在筹码峰上方";
  if (position === "below") return "现价在筹码峰下方";
  if (position === "inside") return "现价位于筹码峰内";
  return position ? labelOf(position) : null;
}

function supportStateTone(state: string | null): "green" | "red" | "orange" {
  if (state === "confirmed") return "green";
  if (state === "broken") return "red";
  return "orange";
}

function supportLevelName(row: Record<string, unknown>): string {
  const name = str(row.name);
  const refLine = str(row.reference_line);
  if (name === "ma5_ma20" && refLine) {
    return `${refLine.toUpperCase()} 均线`;
  }
  return name ? labelOf(name) : "—";
}

function formatLimitPct(value: number | null): string | null {
  if (value === null) return null;
  const pct = value * 100;
  return `±${Number.isInteger(Math.round(pct * 100) / 100) && Math.abs(pct - Math.round(pct)) < 0.01 ? Math.round(pct) : pct.toFixed(1)}%`;
}

const VCP_CLUE_LABELS: Array<[string, string]> = [
  ["vcp_volume_contraction", "量能收缩"],
  ["vcp_range_contraction", "振幅收敛"],
  ["vcp_ma_convergence", "均线粘合"],
  ["vcp_bollinger_squeeze", "布林缩口"],
  ["vcp_breakout_moderate_volume", "温和放量突破"],
];

export function CandidateTradingInsights({
  candidate,
}: {
  candidate: Record<string, unknown>;
}) {
  const aux = asRecord(candidate.auxiliary_evidence);
  const risk = asRecord(candidate.execution_risk);

  // ── A. 盘中支撑与筹码位 ──
  const chipLow = num(aux.chip_dense_zone_low);
  const chipHigh = num(aux.chip_dense_zone_high);
  const chipShare = num(aux.chip_dense_zone_share);
  const chipPos = chipPositionText(str(aux.chip_price_vs_dense_zone));
  const hasChip = chipLow !== null && chipHigh !== null;

  const anchoredVwap = num(aux.anchored_vwap);
  const anchoredDate = str(aux.anchored_vwap_date);
  const anchoredKind = str(aux.anchored_vwap_kind);
  const anchoredDist = num(aux.anchored_vwap_distance_pct);
  const hasAnchored = anchoredVwap !== null;

  const intradaySupport = asRecord(aux.intraday_support);
  const supportLevels = Array.isArray(intradaySupport.levels)
    ? intradaySupport.levels
        .map(asRecord)
        .filter((row) => str(row.name) !== null || num(row.reference) !== null)
    : [];
  const hasSupportSection = hasChip || hasAnchored || supportLevels.length > 0;

  // ── B. 量价与波动形态 ──
  const bollState = str(aux.bollinger_bandwidth_state);
  const bollOutside = aux.bollinger_outside_band === true;
  const bollRideDays = num(aux.bollinger_ride_upper_days);
  const vcpCluesMet = num(aux.vcp_clues_met);
  const vcpActiveClues = VCP_CLUE_LABELS.filter(
    ([key]) => aux[key] === true,
  ).map(([, label]) => label);
  const volumePriceState = str(aux.volume_price_state);
  const minuteBars = num(aux.minute_vwap_bars);
  const minuteLastAbove =
    typeof aux.minute_vwap_last_above === "boolean"
      ? aux.minute_vwap_last_above
      : null;
  const sectorSyncStatus = str(aux.sector_sync_status);
  const sectorSyncReasons = strArray(aux.sector_sync_reason_codes);
  const hasPatternSection = Boolean(
    bollState ||
      vcpCluesMet !== null ||
      volumePriceState ||
      sectorSyncStatus ||
      minuteBars !== null,
  );

  // ── C. A 股 T+1 与极端跌停风控 ──
  const board = str(risk.board);
  const limitPct = formatLimitPct(num(risk.limit_pct));
  const t1Locked = risk.t1_locked === true;
  const worstExceeds = risk.worst_case_exceeds_plan === true;
  const plannedRisk = num(risk.planned_risk_per_share);
  const worstRisk = num(risk.worst_case_risk_per_share);
  const worstTotal = num(risk.worst_case_total_loss);
  const riskQty = num(risk.quantity);
  const limitMoves = num(risk.limit_moves_to_consume_budget);
  const riskReasons = strArray(risk.reason_codes);
  const hasRiskSection =
    Object.keys(risk).length > 0 &&
    Boolean(
      board ||
        limitPct ||
        plannedRisk !== null ||
        worstRisk !== null ||
        worstTotal !== null ||
        limitMoves !== null ||
        riskReasons.length > 0,
    );

  if (!hasSupportSection && !hasPatternSection && !hasRiskSection) {
    return null;
  }

  return (
    <div className="insight-stack">
      {hasSupportSection ? (
        <section
          className="decision-candidate-section insight-section"
          aria-label="盘中支撑与筹码位"
        >
          <Typography.Text className="decision-section-label">
            盘中支撑与筹码位
          </Typography.Text>
          {hasChip || hasAnchored ? (
            <div className="insight-chip-row">
              {hasChip ? (
                <div className="insight-pill-card">
                  <span className="insight-pill-label">筹码密集区</span>
                  <strong className="insight-pill-value">
                    {formatPrice(chipLow)} – {formatPrice(chipHigh)}
                  </strong>
                  <span className="insight-pill-note">
                    {[
                      chipShare !== null
                        ? `占比 ${formatRatio(chipShare)}`
                        : "",
                      chipPos ?? "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </div>
              ) : null}
              {hasAnchored ? (
                <div className="insight-pill-card">
                  <span className="insight-pill-label">锚定 VWAP</span>
                  <strong className="insight-pill-value">
                    {formatPrice(anchoredVwap)}
                  </strong>
                  <span className="insight-pill-note">
                    {[
                      anchoredDate ?? "",
                      anchoredKind ? labelOf(anchoredKind) : "",
                      anchoredDist !== null
                        ? `距现价 ${formatSignedPercent(anchoredDist)}`
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </div>
              ) : null}
            </div>
          ) : null}
          {supportLevels.length ? (
            <div className="table-scroll-region">
              <table className="insight-support-table">
                <thead>
                  <tr>
                    <th scope="col">参考位</th>
                    <th scope="col" className="insight-num-col">
                      参考价
                    </th>
                    <th scope="col" className="insight-num-col">
                      距现价
                    </th>
                    <th scope="col" style={{ width: 84 }}>
                      状态
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {supportLevels.map((row) => {
                    const dist = num(row.distance_pct);
                    const state = str(row.state);
                    const rowKey = [
                      str(row.name) ?? "level",
                      str(row.reference_line) ?? "",
                      String(num(row.reference) ?? ""),
                    ].join("-");
                    return (
                      <tr key={rowKey}>
                        <td>{supportLevelName(row)}</td>
                        <td className="insight-num-col">
                          {formatPrice(num(row.reference))}
                        </td>
                        <td
                          className={`insight-num-col${
                            dist !== null && dist > 0
                              ? " paper-pnl-up"
                              : dist !== null && dist < 0
                                ? " paper-pnl-down"
                                : ""
                          }`}
                        >
                          {formatSignedPercent(dist)}
                        </td>
                        <td>
                          {state ? (
                            <Tag color={supportStateTone(state)}>
                              {labelOf(state)}
                            </Tag>
                          ) : (
                            "—"
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          ) : null}
        </section>
      ) : null}

      {hasPatternSection ? (
        <section
          className="decision-candidate-section insight-section"
          aria-label="量价与波动形态"
        >
          <Typography.Text className="decision-section-label">
            量价与波动形态
          </Typography.Text>
          <div className="insight-stat-grid">
            {bollState ? (
              <div className="insight-stat-cell">
                <span>布林带</span>
                <strong>{labelOf(bollState)}</strong>
                <small>
                  {[
                    bollOutside ? "轨道外" : "",
                    bollRideDays !== null && bollRideDays > 0
                      ? `沿上轨 ${bollRideDays} 日`
                      : "",
                  ]
                    .filter(Boolean)
                    .join(" · ") || "轨内运行"}
                </small>
              </div>
            ) : null}
            {vcpCluesMet !== null ? (
              <div className="insight-stat-cell">
                <span>VCP 收缩</span>
                <strong>{vcpCluesMet} 项线索</strong>
                <small>
                  {vcpActiveClues.length
                    ? vcpActiveClues.join("、")
                    : "暂无命中"}
                </small>
              </div>
            ) : null}
            {volumePriceState || minuteBars !== null ? (
              <div className="insight-stat-cell">
                <span>量价状态</span>
                <strong>
                  {volumePriceState ? labelOf(volumePriceState) : "—"}
                </strong>
                {minuteBars !== null ? (
                  <small>
                    分时 {minuteBars} 根
                    {minuteLastAbove !== null
                      ? ` · 现价${minuteLastAbove ? "在均价上方" : "在均价下方"}`
                      : ""}
                  </small>
                ) : null}
              </div>
            ) : null}
            {sectorSyncStatus ? (
              <div className="insight-stat-cell">
                <span>板块共振</span>
                <strong>{labelOf(sectorSyncStatus)}</strong>
                {sectorSyncReasons.length ? (
                  <small>{displayList(sectorSyncReasons, "、")}</small>
                ) : null}
              </div>
            ) : null}
          </div>
        </section>
      ) : null}

      {hasRiskSection ? (
        <section
          className="decision-candidate-section insight-section insight-section--risk"
          aria-label="A 股 T+1 与极端跌停风控"
        >
          <div className="insight-risk-header">
            <Typography.Text className="decision-section-label">
              A 股 T+1 与极端跌停风控
            </Typography.Text>
            <div className="insight-risk-tags">
              {board || limitPct ? (
                <Tag color="grey">
                  {[board ? labelOf(board) : "", limitPct ?? ""]
                    .filter(Boolean)
                    .join(" ")}
                </Tag>
              ) : null}
              {t1Locked ? (
                <Tag color="orange">T+1 锁仓 · 当日无法止损</Tag>
              ) : null}
              {worstExceeds ? (
                <Tag color="red">跌停亏损超出止损计划</Tag>
              ) : null}
            </div>
          </div>
          <div className="insight-stat-grid">
            <div className="insight-stat-cell">
              <span>计划每股止损</span>
              <strong>
                {plannedRisk !== null ? `${formatPrice(plannedRisk)} 元` : "—"}
              </strong>
            </div>
            <div className="insight-stat-cell">
              <span>跌停最坏每股亏</span>
              <strong className={worstExceeds ? "paper-pnl-down" : ""}>
                {worstRisk !== null ? `${formatPrice(worstRisk)} 元` : "—"}
              </strong>
            </div>
            <div className="insight-stat-cell">
              <span>
                最坏总亏损{riskQty !== null ? `（${riskQty} 股）` : ""}
              </span>
              <strong>
                {worstTotal !== null
                  ? `${formatCleanNumber(worstTotal)} 元`
                  : "—"}
              </strong>
            </div>
            <div className="insight-stat-cell">
              <span>预算承受跌停数</span>
              <strong>
                {limitMoves !== null ? `${limitMoves.toFixed(2)} 个` : "—"}
              </strong>
            </div>
          </div>
          {riskReasons.length ? (
            <div className="insight-risk-reasons">
              {riskReasons.map((code) => (
                <Tag key={code} color="orange">
                  {labelOf(code)}
                </Tag>
              ))}
            </div>
          ) : null}
        </section>
      ) : null}
    </div>
  );
}
