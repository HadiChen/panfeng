import {
  formatClock,
  formatDate,
  formatDateTime,
  isTimeLike,
} from "./datetime";
import { fieldLabel, keyOf, labelOf } from "./labels";

export { isDateOnly } from "./datetime";
export { FIELD_LABELS, VALUE_LABELS } from "./labels";
export {
  fieldLabel,
  formatClock,
  formatDate,
  formatDateTime,
  isTimeLike,
  keyOf,
  labelOf,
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
