import {
  displayList,
  displayText,
  formatClock,
  formatDate,
  formatDateTime,
  gateDisplayName,
  sourceIdentityLabel,
} from "../display";
import { Banner, Typography } from "../ui";
import { SourceGateBadge } from "./SourceGateBadge";

type Gate = {
  status?: string;
  reason?: unknown;
  allowed?: boolean;
  dataDate?: string;
  lastSuccessAt?: string;
  evidenceCount?: number;
  errorCount?: number;
  sources?: string[];
};

export function EvidencePanel({
  gates,
  warnings = [],
}: {
  gates: Record<string, Gate>;
  warnings?: unknown[];
}) {
  const entries = Object.entries(gates);
  const availableCount = entries.filter(
    ([, gate]) => gate.status === "available",
  ).length;
  const blockedCount = entries.length - availableCount;

  return (
    <section className="evidence-panel" aria-label="数据证据">
      <div className="evidence-heading">
        <div>
          <Typography.Title heading={3}>数据证据</Typography.Title>
          <Typography.Text type="tertiary">
            {entries.length} 个冻结数据门
          </Typography.Text>
        </div>
        <section className="evidence-summary" aria-label="数据门摘要">
          <span className="evidence-summary-item is-available">
            <strong>{availableCount}</strong> 可用
          </span>
          <span className="evidence-summary-item is-blocked">
            <strong>{blockedCount}</strong> 需关注
          </span>
        </section>
      </div>
      <div className="evidence-grid">
        {entries.map(([key, gate]) => {
          const title = gateDisplayName(key) ?? "数据质量门";
          const sourceNames = Array.from(
            new Set(
              (gate.sources ?? [])
                .map((item) => sourceIdentityLabel(item))
                .filter(Boolean),
            ),
          );
          const hasTrustMetrics = Boolean(
            gate.dataDate ||
              gate.lastSuccessAt ||
              gate.evidenceCount !== undefined ||
              gate.errorCount !== undefined ||
              sourceNames.length > 0,
          );
          return (
            <div
              className={`evidence-item evidence-item--${String(gate.status ?? "unknown")}`}
              key={key}
            >
              <div className="evidence-item-topline">
                <div className="evidence-item-title-block">
                  <span className="evidence-item-title">{title}</span>
                </div>
                <SourceGateBadge value={String(gate.status ?? "unknown")} />
              </div>
              <div className="evidence-item-state">
                {gate.allowed ? "允许继续使用" : "不允许作为动作依据"}
              </div>
              {hasTrustMetrics ? (
                <div className="evidence-trust-metrics">
                  {gate.dataDate ? (
                    <span className="evidence-trust-chip">
                      截日 {formatDate(gate.dataDate)}
                    </span>
                  ) : null}
                  {gate.lastSuccessAt ? (
                    <span
                      className="evidence-trust-chip"
                      title={`北京时间 ${formatDateTime(gate.lastSuccessAt)}`}
                    >
                      更新 {formatClock(gate.lastSuccessAt)}
                    </span>
                  ) : null}
                  {gate.evidenceCount !== undefined ? (
                    <span className="evidence-trust-chip">
                      证据 {gate.evidenceCount} 条
                    </span>
                  ) : null}
                  {gate.errorCount !== undefined ? (
                    <span
                      className={`evidence-trust-chip${gate.errorCount > 0 ? " is-warn" : ""}`}
                    >
                      {gate.errorCount > 0
                        ? `${gate.errorCount} 报错`
                        : "0 报错"}
                    </span>
                  ) : null}
                  {sourceNames.length ? (
                    <span className="evidence-trust-chip">
                      来源：{sourceNames.join(" / ")}
                    </span>
                  ) : null}
                </div>
              ) : null}
              {gate.reason ? (
                <div className="evidence-item-reason">
                  {displayText(gate.reason)}
                </div>
              ) : null}
              <details className="tech-meta-details">
                <summary>技术溯源</summary>
                <code>{key}</code>
              </details>
            </div>
          );
        })}
      </div>
      {warnings.length > 0 ? (
        <Banner
          className="evidence-warning"
          type="warning"
          description={displayList(warnings, "; ")}
        />
      ) : null}
    </section>
  );
}
