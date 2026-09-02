import { Banner, Typography } from "@douyinfe/semi-ui";
import { SourceGateBadge } from "./SourceGateBadge";

type Gate = { status?: string; reason?: unknown; allowed?: boolean };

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
          <Typography.Title heading={5}>数据证据</Typography.Title>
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
        {entries.map(([key, gate]) => (
          <div
            className={`evidence-item evidence-item--${String(gate.status ?? "unknown")}`}
            key={key}
          >
            <div className="evidence-item-topline">
              <code>{key}</code>
              <SourceGateBadge value={String(gate.status ?? "unknown")} />
            </div>
            <div className="evidence-item-state">
              {gate.allowed ? "允许继续使用" : "不允许作为动作依据"}
            </div>
            {gate.reason ? (
              <div className="evidence-item-reason">{String(gate.reason)}</div>
            ) : null}
          </div>
        ))}
      </div>
      {warnings.length > 0 ? (
        <Banner
          className="evidence-warning"
          type="warning"
          description={warnings.map(String).join("; ")}
        />
      ) : null}
    </section>
  );
}
