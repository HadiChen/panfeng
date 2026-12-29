/**
 * 设计系统 token 单点定义。
 *
 * 视觉口径（与 EChartsTimeSeries.PALETTE / app.css :root 保持同族）：
 * - 冷灰白底 + 深石板墨色正文 + 皇家钴蓝主交互色（去掉大面积绿底/绿按钮）；
 * - A 股红涨绿跌仅用于行情涨跌、盈亏数值与 K 线/量能柱，绝不用于按钮/导航/就绪状态；
 * - 本文件是 antd 组件层唯一的视觉常量来源。
 */
import type { ThemeConfig } from "antd";

export const palette = {
  brand: "#1d4ed8",
  brandHover: "#1e40af",
  brandSoft: "#eff6ff",
  siderBg: "#0f172a",
  ink: "#0f172a",
  inkSecondary: "#334155",
  muted: "#475569",
  line: "#e2e8f0",
  lineSoft: "#eef2f6",
  paper: "#f4f6f9",
  surface: "#ffffff",
  surfaceSubtle: "#f8fafc",
  tableHeader: "#f1f5f9",
  amber: "#92400e",
  amberIcon: "#b45309",
  // A 股语义：仅用于行情涨跌 / 盈亏 / K 线量能
  up: "#dc2626",
  upText: "#b91c1c",
  down: "#15803d",
  downText: "#166534",
} as const;

export const antdTheme: ThemeConfig = {
  token: {
    colorPrimary: palette.brand,
    colorPrimaryHover: palette.brandHover,
    colorInfo: palette.brand,
    colorSuccess: "#0369a1",
    colorError: palette.up,
    colorWarning: palette.amberIcon,
    colorBgLayout: palette.paper,
    colorBgContainer: palette.surface,
    colorBgElevated: palette.surface,
    colorText: palette.ink,
    colorTextSecondary: palette.muted,
    colorTextTertiary: palette.muted,
    colorTextQuaternary: palette.muted,
    colorTextDescription: palette.muted,
    colorBorder: palette.line,
    colorBorderSecondary: palette.lineSoft,
    borderRadius: 8,
    fontFamily:
      '"Inter", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", -apple-system, sans-serif',
    fontSize: 14,
  },
  components: {
    Layout: {
      siderBg: palette.siderBg,
      headerBg: palette.surface,
      bodyBg: palette.paper,
    },
    Menu: {
      darkItemBg: "transparent",
      darkItemSelectedBg: "rgba(59, 130, 246, 0.18)",
      darkItemHoverBg: "rgba(148, 163, 184, 0.10)",
      darkItemColor: "#94a3b8",
      darkItemHoverColor: "#f8fafc",
      darkItemSelectedColor: "#ffffff",
      itemBorderRadius: 6,
      itemMarginInline: 8,
    },
    Card: {
      borderRadiusLG: 10,
      headerBg: "transparent",
    },
    // 选中日历格日期使用 colorPrimary (#1d4ed8) 文字；配 #eff6ff 背景对比度达 6.6:1 (WCAG AA)。
    Calendar: { itemActiveBg: palette.brandSoft },
    Table: {
      headerBg: palette.tableHeader,
      headerColor: palette.muted,
      borderColor: palette.line,
      rowHoverBg: palette.surfaceSubtle,
    },
    Tabs: {
      inkBarColor: palette.brand,
      itemSelectedColor: palette.brand,
      itemHoverColor: palette.brandHover,
    },
  },
};
