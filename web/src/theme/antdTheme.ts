/**
 * 批次 55：antd 6 设计系统 token 单点定义。
 *
 * 视觉口径（与 EChartsTimeSeries.PALETTE 保持同族）：
 * - A 股约定：红涨绿跌 —— up #d95842 系、down #2d7568 系；
 * - 纸白底 + 墨色正文，等宽数字；
 * - 本文件是唯一的视觉常量来源，页面禁止散落样式。
 */
import type { ThemeConfig } from "antd";

export const palette = {
  up: "#d95842",
  upText: "#b93f2c",
  down: "#2d7568",
  ink: "#1f2d2b",
  muted: "#566059",
  line: "#e3e0d6",
  paper: "#f6f4ee",
  surface: "#ffffff",
  amber: "#9c611c",
} as const;

export const antdTheme: ThemeConfig = {
  token: {
    colorPrimary: palette.down,
    colorInfo: palette.down,
    colorSuccess: palette.down,
    colorError: palette.up,
    colorWarning: palette.amber,
    colorBgLayout: palette.paper,
    colorBgContainer: palette.surface,
    colorText: palette.ink,
    colorTextSecondary: palette.muted,
    colorTextTertiary: palette.muted,
    colorTextQuaternary: palette.muted,
    colorTextDescription: palette.muted,
    colorBorder: palette.line,
    colorBorderSecondary: palette.line,
    borderRadius: 2,
    fontFamily: '"Avenir Next", "PingFang SC", "Hiragino Sans GB", sans-serif',
    fontSize: 14,
  },
  components: {
    Layout: {
      siderBg: "#17332f",
      headerBg: palette.surface,
      bodyBg: palette.paper,
    },
    Menu: {
      darkItemBg: "transparent",
      darkItemSelectedBg: "rgba(255,255,255,0.08)",
      darkItemColor: "#9cb3ad",
      darkItemHoverColor: "#f8f3e9",
      darkItemSelectedColor: "#f8f3e9",
    },
    Card: { borderRadiusLG: 2 },
    // 选中日历格日期使用 colorPrimary 文字；默认 itemActiveBg 对比度仅 2.58，
    // 调浅至 #e6f0ed 后对 #2d7568 达 4.68:1（WCAG AA）。
    Calendar: { itemActiveBg: "#e6f0ed" },
    Table: { headerBg: "#f0efe8" },
  },
};
