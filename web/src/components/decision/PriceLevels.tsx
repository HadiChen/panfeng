/**
 * 候选价格位与技术上下文（只读展示件）。
 *
 * 所有数值来自冻结候选字段，原样格式化两位小数；缺失字段不渲染，
 * 全部缺失时渲染「未提供」。绝不重算或推断价位。
 */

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

function fmt(value: number): string {
  return value.toFixed(2);
}

function pct(value: number): string {
  return `${(value * 100).toFixed(2)}%`;
}

function Entry({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <div className="decision-level-entry">
      <span className="decision-level-label">{label}</span>
      <strong className="decision-level-value">{children}</strong>
    </div>
  );
}

export function PriceLevels({
  candidate,
}: {
  candidate: Record<string, unknown>;
}) {
  const entryBand = asRecord(candidate.entry_band);
  const bandLow = num(entryBand.low);
  const bandHigh = num(entryBand.high);

  const levels: Array<[string, string] | null> = [
    num(candidate.current_price) !== null
      ? ["现价", fmt(num(candidate.current_price) as number)]
      : null,
    num(candidate.pressure) !== null
      ? ["压力", fmt(num(candidate.pressure) as number)]
      : null,
    (num(candidate.invalidation_price) ?? num(candidate.invalidation)) !== null
      ? [
          "失效",
          fmt(
            (num(candidate.invalidation_price) ??
              num(candidate.invalidation)) as number,
          ),
        ]
      : null,
    num(candidate.trigger_price) !== null
      ? ["触发", fmt(num(candidate.trigger_price) as number)]
      : null,
    num(candidate.chase_forbidden_above) !== null
      ? ["禁追上限", fmt(num(candidate.chase_forbidden_above) as number)]
      : null,
    bandLow !== null && bandHigh !== null
      ? ["入场区间", `${fmt(bandLow)} – ${fmt(bandHigh)}`]
      : null,
  ];

  const context: Array<[string, string] | null> = [
    num(candidate.ma5) !== null
      ? ["MA5", fmt(num(candidate.ma5) as number)]
      : null,
    num(candidate.atr) !== null
      ? ["ATR", fmt(num(candidate.atr) as number)]
      : null,
    num(candidate.atr_pct) !== null
      ? ["ATR%", pct(num(candidate.atr_pct) as number)]
      : null,
    num(candidate.volume_ma5) !== null
      ? ["量能 MA5", String(num(candidate.volume_ma5))]
      : null,
  ];

  const shownLevels = levels.filter((item) => item !== null) as Array<
    [string, string]
  >;
  const shownContext = context.filter((item) => item !== null) as Array<
    [string, string]
  >;

  if (!shownLevels.length && !shownContext.length) {
    return (
      <section className="decision-levels" aria-label="价格位">
        <span className="decision-missing">未提供</span>
      </section>
    );
  }

  return (
    <section className="decision-levels" aria-label="价格位">
      <div className="decision-level-grid">
        {shownLevels.map(([label, value]) => (
          <Entry key={label} label={label}>
            {value}
          </Entry>
        ))}
      </div>
      {shownContext.length ? (
        <div className="decision-level-grid decision-level-context">
          {shownContext.map(([label, value]) => (
            <Entry key={label} label={label}>
              {value}
            </Entry>
          ))}
        </div>
      ) : null}
    </section>
  );
}
