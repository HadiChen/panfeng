import { BarChart, LineChart } from "echarts/charts";
import {
  GridComponent,
  MarkLineComponent,
  MarkPointComponent,
  TooltipComponent,
} from "echarts/components";

// P3-3 / TODO:785, 798: ECharts 只消费后端时序契约（points / gaps / actions）。
// 浏览器不重算指标、不填补缺失点、不推断动作：
// - 指标（vwap/ma5/ma20）由服务端算好，逐字绘制；
// - null 样本在 connectNulls:false 下画成断线，绝不桥接；
// - 缺口以 markLine 显式标注，动作以 markPoint 显式标注。
// echarts 按需引入（core + 用到的图/组件），配合 rspack 的 vendor-echarts 分包。
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
import type {
  TimeSeriesAction,
  TimeSeriesGap,
  TimeSeriesPoint,
} from "../api/models";

echarts.use([
  LineChart,
  BarChart,
  GridComponent,
  TooltipComponent,
  MarkLineComponent,
  MarkPointComponent,
  SVGRenderer,
]);

const SERIES = [
  { key: "price", label: "价格", color: "#2563eb" },
  { key: "vwap", label: "VWAP", color: "#16a34a" },
  { key: "ma5", label: "MA5", color: "#f59e0b" },
  { key: "ma20", label: "MA20", color: "#a855f7" },
] as const;

function numberOrNull(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function buildOption(
  points: TimeSeriesPoint[],
  gaps: TimeSeriesGap[],
  actions: TimeSeriesAction[],
): echarts.EChartsCoreOption {
  const times = points.map((point) => point.time);
  const lineSeries = SERIES.map(({ key, label, color }) => ({
    name: label,
    type: "line" as const,
    // 断档必须显示为断档：null 值断线，禁止插值成有效证据（TODO:798）。
    connectNulls: false,
    showSymbol: false,
    symbolSize: 6,
    lineStyle: { width: 1.5, color },
    itemStyle: { color },
    encode: { x: 0, y: 1 },
    data: points.map((point) => numberOrNull(point[key])),
    markPoint:
      key === "price"
        ? {
            symbol: "pin",
            symbolSize: 42,
            label: { fontSize: 9 },
            data: actions
              .filter((action) => typeof action.time === "string")
              .map((action) => ({
                coord: [
                  action.time,
                  numberOrNull(
                    points.find((point) => point.time === action.time)?.price,
                  ),
                ],
                value: action.action_type,
                name: action.label,
              })),
          }
        : undefined,
    markLine:
      key === "price"
        ? {
            silent: true,
            symbol: "none",
            lineStyle: { color: "#dc2626", type: "dashed" as const },
            label: { formatter: "{b}" },
            data: gaps.map((gap) => ({
              xAxis: gap.time,
              name: `${((gap.pct ?? 0) * 100).toFixed(2)}%`,
            })),
          }
        : undefined,
  }));
  return {
    animation: false,
    tooltip: { trigger: "axis" },
    legend: {
      data: [...SERIES.map(({ label }) => label), "成交量"],
      bottom: 0,
    },
    grid: [
      { left: 48, right: 16, top: 12, height: "58%" },
      { left: 48, right: 16, top: "74%", height: "14%" },
    ],
    xAxis: [
      {
        type: "category",
        data: times,
        gridIndex: 0,
        axisLabel: { show: false },
      },
      {
        type: "category",
        data: times,
        gridIndex: 1,
        axisLabel: { fontSize: 9 },
      },
    ],
    yAxis: [
      { type: "value", gridIndex: 0, scale: true },
      { type: "value", gridIndex: 1, axisLabel: { fontSize: 9 } },
    ],
    series: [
      ...lineSeries,
      {
        name: "成交量",
        type: "bar",
        xAxisIndex: 1,
        yAxisIndex: 1,
        itemStyle: { color: "#94a3b8" },
        // 缺失成交量留空：不做任何填补或估算。
        data: points.map((point) => numberOrNull(point.volume)),
      },
    ],
  };
}

export function EChartsTimeSeries({
  points,
  gaps,
  actions,
}: {
  points: TimeSeriesPoint[];
  gaps: TimeSeriesGap[];
  actions: TimeSeriesAction[];
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const chartRef = useRef<echarts.ECharts | null>(null);

  useEffect(() => {
    if (!containerRef.current) return;
    const chart = echarts.init(containerRef.current, undefined, {
      renderer: "svg",
    });
    chartRef.current = chart;
    return () => {
      chart.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    chartRef.current?.setOption(buildOption(points, gaps, actions), {
      notMerge: true,
    });
  }, [points, gaps, actions]);

  return (
    <div
      ref={containerRef}
      data-testid="timeseries-chart"
      data-series={SERIES.map(({ label }) => label).join(",")}
      role="img"
      aria-label="v2 只读时序图"
      style={{ width: "100%", height: 360 }}
    />
  );
}
