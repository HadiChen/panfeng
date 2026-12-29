/**
 * 时间展示统一出口：一律按 UTC+8（北京时间）展示，精确到秒，不带小数秒。
 *
 * 后端时间形状混杂（panfeng/dashboard/*、reports/artifacts.py、工件 JSON）：
 *  - 带 Z / ±HH:MM：绝对时刻，换算到 Asia/Shanghai 后展示。
 *  - 无时区：DuckDB report_runs.generated_at、分钟 bar timestamp 等本地墙钟；
 *    不猜时区、不做偏移，只统一格式与秒精度（避免凭空 +8 造成 8 小时错位）。
 *  - 纯日期 YYYY-MM-DD：原样返回，不补 00:00:00。
 *  - 其余字符串（report_id、gate key、枚举值、代码）：原样返回，绝不误伤。
 *
 * 不依赖 dayjs 插件：用 Intl.DateTimeFormat 固定时区，避免隐式使用宿主机时区。
 */

const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;
const DATE_TIME =
  /^(\d{4}-\d{2}-\d{2})[T ](\d{2}):(\d{2})(?::(\d{2}))?(?:\.(\d+))?(Z|[+-]\d{2}:?\d{2})?$/i;

const BEIJING = "Asia/Shanghai";

export function isTimeLike(value: unknown): value is string {
  return typeof value === "string" && DATE_TIME.test(value.trim());
}

export function isDateOnly(value: unknown): value is string {
  return typeof value === "string" && DATE_ONLY.test(value.trim());
}

function offsetToken(zone: string): string {
  if (zone.toUpperCase() === "Z") return "Z";
  const digits = zone.replace(":", "");
  return `${digits.slice(0, 3)}:${digits.slice(3)}`;
}

function partsInBeijing(instant: Date): string | null {
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat("en-US", {
      timeZone: BEIJING,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
      hourCycle: "h23",
    }).formatToParts(instant);
  } catch {
    return null;
  }
  const get = (type: string) =>
    parts.find((part) => part.type === type)?.value ?? "";
  const year = get("year");
  const month = get("month");
  const day = get("day");
  const hour = get("hour");
  const minute = get("minute");
  const second = get("second");
  if (!year || !month || !day || !hour || !minute || !second) return null;
  return `${year}-${month}-${day} ${hour}:${minute}:${second}`;
}

/** ISO/日期字符串 → `YYYY-MM-DD HH:mm:ss`（UTC+8）；非时间字符串原样返回。 */
export function formatDateTime(value: unknown): string {
  const raw = typeof value === "string" ? value.trim() : "";
  if (typeof value !== "string") return "";
  if (!raw) return value;
  if (DATE_ONLY.test(raw)) return raw;
  const matched = DATE_TIME.exec(raw);
  if (!matched) return value;

  const [, date, hour, minute, second, fraction, zone] = matched;
  const seconds = second ?? "00";
  // 无时区 = 已经是本地墙钟：只归一格式，不做偏移。
  if (!zone) return `${date} ${hour}:${minute}:${seconds}`;

  const normalized = `${date}T${hour}:${minute}:${seconds}${
    fraction ? `.${fraction.slice(0, 3).padEnd(3, "0")}` : ""
  }${offsetToken(zone)}`;
  const instant = new Date(normalized);
  if (Number.isNaN(instant.getTime())) return value;
  return partsInBeijing(instant) ?? value;
}

/** 只取日期部分。带时区时按北京时间的日期取，避免 UTC 跨日取错天。 */
export function formatDate(value: unknown): string {
  const raw = typeof value === "string" ? value.trim() : "";
  if (!raw) return "未提供";
  if (DATE_ONLY.test(raw)) return raw;
  if (!DATE_TIME.test(raw)) return raw;
  return formatDateTime(raw).slice(0, 10);
}

/** 图表时间轴用：UTC+8 的 HH:mm。 */
export function formatClock(value: unknown): string {
  const formatted = formatDateTime(value);
  return /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(formatted)
    ? formatted.slice(11, 16)
    : typeof value === "string"
      ? value
      : "";
}

const COMPACT_UTC_STAMP =
  /(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})(?:\d+)?Z/i;

/** 从紧凑 UTC 时间戳（如 `2026-12-29-intraday-20261229T064822000000Z`）提取北京时间 HH:mm。 */
export function parseCompactUtcClock(value: unknown): string | null {
  if (typeof value !== "string" || !value.trim()) return null;
  const matched = COMPACT_UTC_STAMP.exec(value);
  if (!matched) return null;
  const [, year, month, day, hour, minute, second] = matched;
  const clock = formatClock(
    `${year}-${month}-${day}T${hour}:${minute}:${second}Z`,
  );
  return /^\d{2}:\d{2}$/.test(clock) ? clock : null;
}

/** 从运行记录的 run_id 或 artifact 路径提取可跳转的决策包 report_id。 */
export function extractReportIdFromRun(
  runId: string,
  artifact?: string | null,
): string | null {
  if (typeof artifact === "string" && artifact.trim()) {
    const matched = /(?:^|\/)([^/]+)\/report\.json$/.exec(artifact.trim());
    if (matched) return matched[1];
  }
  if (/^\d{4}-\d{2}-\d{2}-(preopen|intraday|close)/.test(runId)) {
    return runId;
  }
  return null;
}
