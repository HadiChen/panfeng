import { BarChart, CandlestickChart, LineChart } from "echarts/charts";
import {
  AxisPointerComponent,
  DataZoomComponent,
  GridComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
import type {
  TimeSeriesAction,
  TimeSeriesGap,
  TimeSeriesPoint,
} from "../api/models";
import { formatClock, labelOf } from "../display";

// P3-3 / TODO:785, 798: ECharts consumes the server-frozen time-series
// contract verbatim. It never fills gaps, recomputes indicators, or infers
// actions. OHLC is rendered only when every field in a sample is present;
// otherwise the chart explicitly falls back to the close-price line.
echarts.use([
  LineChart,
  BarChart,
  CandlestickChart,
  GridComponent,
  TooltipComponent,
  AxisPointerComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkPointComponent,
  SVGRenderer,
]);

export type TimeSeriesView = "candlestick" | "intraday";

const SERIES = [
  { key: "price", label: "收盘", color: "#dc2626" },
  { key: "vwap", label: "VWAP", color: "#d97706" },
  { key: "ma5", label: "MA5", color: "#2563eb" },
  { key: "ma20", label: "MA20", color: "#7c3aed" },
] as const;

const PALETTE = {
  up: "#dc2626",
  upText: "#b91c1c",
  down: "#15803d",
  ink: "#0f172a",
  muted: "#475569",
  line: "#cbd5e1",
  grid: "#edf2f7",
  brand: "#1d4ed8",
};

function numberOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function compactTime(value: string): string {
  return formatClock(value);
}

function canRenderCandles(points: TimeSeriesPoint[]): boolean {
  return points.some(
    (point) =>
      numberOrNull(point.open) !== null &&
      numberOrNull(point.high) !== null &&
      numberOrNull(point.low) !== null &&
      numberOrNull(point.close ?? point.price) !== null,
  );
}

function markPointData(points: TimeSeriesPoint[], actions: TimeSeriesAction[]) {
  return actions
    .filter((action) => typeof action.time === "string")
    .map((action) => ({
      coord: [
        action.time,
        numberOrNull(points.find((point) => point.time === action.time)?.price),
      ],
      value: labelOf(action.action_type),
      name: action.label,
    }));
}

function buildOption(
  points: TimeSeriesPoint[],
  gaps: TimeSeriesGap[],
  actions: TimeSeriesAction[],
  view: TimeSeriesView,
): echarts.EChartsCoreOption {
  const times = points.map((point) => point.time);
  const showCandles = view === "candlestick" && canRenderCandles(points);
  const candleData = points.map((point) => {
    const open = numberOrNull(point.open);
    const close = numberOrNull(point.close ?? point.price);
    const low = numberOrNull(point.low);
    const high = numberOrNull(point.high);
    return open !== null && close !== null && low !== null && high !== null
      ? [open, close, low, high]
      : [null, null, null, null];
  });
  const lines = SERIES.map(({ key, label, color }) => ({
    name: label,
    type: "line" as const,
    connectNulls: false,
    showSymbol: false,
    smooth: false,
    lineStyle: { width: key === "price" ? 1.5 : 1, color },
    itemStyle: { color },
    data: points.map((point) => numberOrNull(point[key])),
    markPoint:
      key === "price"
        ? {
            symbol: "pin",
            symbolSize: 40,
            label: { color: "#fff", fontSize: 9 },
            itemStyle: { color: PALETTE.ink },
            data: markPointData(points, actions),
          }
        : undefined,
    markLine:
      key === "price"
        ? {
            silent: true,
            symbol: "none",
            lineStyle: { color: "#64748b", type: "dashed" as const },
            label: {
              color: PALETTE.upText,
              backgroundColor: "#f8fafc",
              padding: [2, 4],
              formatter: "{b}",
            },
            data: gaps.map((gap) => ({
              xAxis: gap.time,
              name: `${labelOf(gap.gap_type)} ${((gap.pct ?? 0) * 100).toFixed(2)}%`,
            })),
          }
        : undefined,
  }));

  const volumeColors = points.map((point) => {
    const open = numberOrNull(point.open);
    const close = numberOrNull(point.close ?? point.price);
    return open !== null && close !== null && close < open
      ? PALETTE.down
      : PALETTE.up;
  });

  const priceSeries = showCandles
    ? [
        {
          name: "K线",
          type: "candlestick" as const,
          data: candleData,
          itemStyle: {
            color: PALETTE.up,
            color0: PALETTE.down,
            borderColor: PALETTE.up,
            borderColor0: PALETTE.down,
          },
        },
        ...lines.filter(({ name }) => name !== "收盘"),
      ]
    : lines;

  return {
    animation: false,
    backgroundColor: "transparent",
    axisPointer: { link: [{ xAxisIndex: "all" }] },
    tooltip: {
      trigger: "axis",
      axisPointer: { type: "cross" },
      backgroundColor: "rgba(15, 23, 42, 0.96)",
      borderWidth: 0,
      textStyle: { color: "#f8fafc", fontSize: 11 },
      formatter: (params: unknown) => {
        const items = Array.isArray(params) ? params : [params];
        const first = items[0] as { dataIndex?: number } | undefined;
        const index = first?.dataIndex;
        if (typeof index !== "number") return "";
        const point = points[index];
        if (!point) return "";
        const rows = [
          `<strong>${compactTime(point.time)}</strong>`,
          point.open != null ? `开 ${point.open.toFixed(2)}` : "",
          point.high != null ? `高 ${point.high.toFixed(2)}` : "",
          point.low != null ? `低 ${point.low.toFixed(2)}` : "",
          point.price != null ? `收 ${point.price.toFixed(2)}` : "",
          point.vwap != null ? `VWAP ${point.vwap.toFixed(2)}` : "",
          point.volume != null
            ? `量 ${point.volume.toLocaleString("zh-CN")}`
            : "",
        ].filter(Boolean);
        return rows.join("&nbsp;&nbsp;");
      },
    },
    legend: {
      top: 0,
      right: 4,
      icon: "roundRect",
      itemWidth: 14,
      itemHeight: 2,
      textStyle: { color: PALETTE.muted, fontSize: 10 },
      data: showCandles
        ? ["K线", "VWAP", "MA5", "MA20", "成交量"]
        : ["收盘", "VWAP", "MA5", "MA20", "成交量"],
    },
    grid: [
      { left: 54, right: 16, top: 40, height: "60%" },
      { left: 54, right: 16, top: "76%", height: "14%" },
    ],
    xAxis: [
      {
        type: "category",
        data: times,
        gridIndex: 0,
        boundaryGap: true,
        axisLine: { lineStyle: { color: PALETTE.line } },
        axisTick: { show: false },
        axisLabel: { show: false },
        splitLine: { show: false },
      },
      {
        type: "category",
        data: times,
        gridIndex: 1,
        boundaryGap: true,
        axisLine: { lineStyle: { color: PALETTE.line } },
        axisTick: { show: false },
        axisLabel: {
          color: PALETTE.muted,
          fontSize: 9,
          formatter: compactTime,
        },
        splitLine: { show: false },
      },
    ],
    yAxis: [
      {
        type: "value",
        gridIndex: 0,
        scale: true,
        position: "right",
        axisLabel: { color: PALETTE.muted, fontSize: 9 },
        splitLine: { lineStyle: { color: PALETTE.grid } },
      },
      {
        type: "value",
        gridIndex: 1,
        position: "right",
        axisLabel: { color: PALETTE.muted, fontSize: 9 },
        splitLine: { show: false },
      },
    ],
    dataZoom: [
      { type: "inside", xAxisIndex: [0, 1], start: 0, end: 100 },
      {
        type: "slider",
        xAxisIndex: [0, 1],
        bottom: 0,
        height: 14,
        borderColor: "transparent",
        backgroundColor: "#f1f5f9",
        fillerColor: "rgba(29, 78, 216, 0.12)",
        handleStyle: { color: PALETTE.brand },
        textStyle: { fontSize: 8, color: PALETTE.muted },
      },
    ],
    series: [
      ...priceSeries,
      {
        name: "成交量",
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        barMaxWidth: 8,
        itemStyle: {
          color: (params: { dataIndex: number }) =>
            volumeColors[params.dataIndex],
        },
        data: points.map((point) => numberOrNull(point.volume)),
      },
    ],
  };
}

export function EChartsTimeSeries({
  points,
  gaps,
  actions,
  view = "candlestick",
}: {
  points: TimeSeriesPoint[];
  gaps: TimeSeriesGap[];
  actions: TimeSeriesAction[];
  view?: TimeSeriesView;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, {
      renderer: "svg",
    });
    chartRef.current = chart;
    const observer = new ResizeObserver(() => chart.resize());
    observer.observe(containerRef.current);
    return () => {
      observer.disconnect();
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption(buildOption(points, gaps, actions, view), {
      notMerge: true,
    });
  }, [points, gaps, actions, view]);

  const chartMode =
    view === "candlestick" && canRenderCandles(points) ? "candlestick" : "line";
  return (
    <div
      ref={containerRef}
      data-testid="timeseries-chart"
      data-chart-mode={chartMode}
      data-series="K线,VWAP,MA5,MA20,成交量"
      role="img"
      aria-label="冻结分钟行情图，包含价格、VWAP、均线与成交量"
      className="terminal-chart"
    />
  );
}
