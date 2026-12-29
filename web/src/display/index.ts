import {
  extractReportIdFromRun,
  formatClock,
  formatDate,
  formatDateTime,
  isTimeLike,
  parseCompactUtcClock,
} from "./datetime";
import {
  fieldLabel,
  gateDisplayName,
  humanizeRequirement,
  keyOf,
  labelOf,
  mlModelStatusLabel,
  runKindLabel,
  sectorLabel,
  sourceIdentityLabel,
  sourceProviderLabel,
} from "./labels";

export { isDateOnly } from "./datetime";
export {
  formatAmount,
  formatCleanNumber,
  formatPercent,
  formatPrice,
  formatRatio,
  formatShares,
  formatSignedPercent,
  MISSING,
  shortPathLabel,
} from "./format";
export { FIELD_LABELS, VALUE_LABELS } from "./labels";
export {
  extractReportIdFromRun,
  fieldLabel,
  formatClock,
  formatDate,
  formatDateTime,
  gateDisplayName,
  humanizeRequirement,
  isTimeLike,
  keyOf,
  labelOf,
  mlModelStatusLabel,
  parseCompactUtcClock,
  runKindLabel,
  sectorLabel,
  sourceIdentityLabel,
  sourceProviderLabel,
};

/**
 * 任意单元格值 → 可读中文文本。展示层唯一出口。
 * 顺序：布尔 → 数值 → 时间（UTC+8）→ 术语映射 → 原样。
 */
export function displayText(value: unknown, fallback = "-"): string {
  if (typeof value === "boolean") return value ? "是" : "否";
  if (typeof value === "number")
    return Number.isFinite(value) ? String(value) : fallback;
  if (typeof value !== "string") return fallback;
  if (!value.trim()) return fallback;
  if (isTimeLike(value)) return formatDateTime(value);
  return labelOf(value);
}

/** 表格单元格：数组按中文顿号拼接，对象保留 JSON 形状，其余走 displayText。 */
export function displayCell(value: unknown): string {
  if (Array.isArray(value)) {
    if (value.length === 0) return "—";
    return value.map((item) => displayText(item, "—")).join("、");
  }
  if (value !== null && typeof value === "object") return JSON.stringify(value);
  return displayText(value, "—");
}

/** 理由码列表 → 中文顿号串；支持传入单值。 */
export function displayList(value: unknown, separator = "、"): string {
  const items = Array.isArray(value) ? value : [value];
  return items
    .map((item) => displayText(item, "—"))
    .filter(Boolean)
    .join(separator);
}

/**
 * 标的名称解析：后端 `signal_input._row_name` 查不到 symbols.name 时会把
 * 名称回填成代码本身（`name === code`），此时名称字段等价于「缺失」，必须
 * 让位给静态名称目录，否则界面同一只票的代码出现两遍。
 *
 * lookup 由调用方注入（`useSymbolNames()`），本函数保持纯函数：
 * 优先用非代码式的原始名称，否则查目录，查不到返回空串由调用方决定兜底。
 */
export function resolveSymbolName(
  rawName: unknown,
  code: string,
  lookup: (code: string) => string | null,
): string {
  const text = typeof rawName === "string" ? rawName.trim() : "";
  if (text && text !== code) return text;
  return lookup(code) ?? "";
}
