/**
 * 数字格式统一出口（方案 6.3 节）。
 *
 * 纪律：
 *  - 只格式化，不加工、不推断、不补默认值；
 *  - 缺失一律返回 em dash「—」，不用 0 / 空串顶替（fail-closed 延续）；
 *  - 百分比有两个入口，语义不同、不可混用：
 *    · formatPercent：入参本身已是百分数（如 win_rate_pct = 62.5）；
 *    · formatRatio：入参是小数比例（如 atr_pct = 0.028），内部 ×100。
 */

export const MISSING = "—";

function finite(value: number | null | undefined): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/** 价格：2 位小数。 */
export function formatPrice(value: number | null | undefined): string {
  return finite(value) ? value.toFixed(2) : MISSING;
}

/** 金额：0 位 + 千分位。 */
export function formatAmount(value: number | null | undefined): string {
  return finite(value) ? Math.round(value).toLocaleString("en-US") : MISSING;
}

/** 数量：整数 + 股（入参已是股数）。 */
export function formatShares(value: number | null | undefined): string {
  return finite(value)
    ? `${Math.round(value).toLocaleString("en-US")} 股`
    : MISSING;
}

/** 百分比：入参本身已是百分数（62.5 → 62.50%）。 */
export function formatPercent(value: number | null | undefined): string {
  return finite(value) ? `${value.toFixed(2)}%` : MISSING;
}

/** 比例：入参是小数比例（0.028 → 2.80%）。 */
export function formatRatio(value: number | null | undefined): string {
  return finite(value) ? `${(value * 100).toFixed(2)}%` : MISSING;
}

/** 带符号的涨跌幅：2.83 → +2.83%，-2.83 → -2.83%（方案 6.3）。 */
export function formatSignedPercent(value: number | null | undefined): string {
  if (!finite(value)) return MISSING;
  return `${value > 0 ? "+" : ""}${value.toFixed(2)}%`;
}

/**
 * 整洁数值显示：整数保持原样（如 100000 / 3000），小数四舍五入至 2 位并加千分位
 * （如 "58595.617000" → "58,595.62"）。缺失返回 fallback。
 */
export function formatCleanNumber(value: unknown, fallback = MISSING): string {
  let num: number;
  if (typeof value === "number") {
    num = value;
  } else if (typeof value === "string" && value.trim() !== "") {
    num = Number(value);
  } else {
    return fallback;
  }
  if (!Number.isFinite(num)) return fallback;
  if (Number.isInteger(num)) return String(num);
  return num.toLocaleString("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

/** 长路径精简展示（保留末尾文件名或两段路径）；完整路径交给 title / 悬停提示。 */
export function shortPathLabel(value: unknown, segments = 2): string {
  if (typeof value !== "string" || !value.trim()) return MISSING;
  const parts = value.split("/").filter(Boolean);
  if (parts.length <= segments) return value;
  return `…/${parts.slice(-segments).join("/")}`;
}
