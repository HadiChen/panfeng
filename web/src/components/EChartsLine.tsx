import { LineChart } from "echarts/charts";
import { GridComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { SVGRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";
import { formatDate } from "../display";

// 批次 59：通用轻量折线。只画调用方传入的 (label, value) 点——
// 不插值、不填补缺失、不重算任何指标（TODO:785/798 纪律）。
echarts.use([LineChart, GridComponent, TooltipComponent, SVGRenderer]);

export type EChartsLinePoint = [string, number];

export function EChartsLine({
  points,
  height = 260,
  ariaLabel,
}: {
  points: EChartsLinePoint[];
  height?: number;
  ariaLabel: string;
}) {
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const chart = echarts.init(element, undefined, { renderer: "svg" });
    chart.setOption({
      animation: false,
      grid: { left: 56, right: 16, top: 16, bottom: 40 },
      tooltip: {
        trigger: "axis",
        backgroundColor: "rgba(15, 23, 42, 0.96)",
        borderWidth: 0,
        textStyle: { color: "#f8fafc", fontSize: 12 },
        valueFormatter: (value: unknown) =>
          typeof value === "number" ? value.toFixed(2) : "—",
      },
      xAxis: {
        type: "category",
        data: points.map(([label]) => formatDate(label)),
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        axisLabel: { color: "#475569", fontSize: 10 },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { color: "#475569", fontSize: 10 },
        splitLine: { lineStyle: { color: "#edf2f7" } },
      },
      series: [
        {
          type: "line",
          showSymbol: false,
          data: points.map(([, value]) => value),
          lineStyle: { width: 2, color: "#1d4ed8" },
          itemStyle: { color: "#1d4ed8" },
          areaStyle: { color: "rgba(29, 78, 216, 0.08)" },
        },
      ],
    });
    const handleResize = () => chart.resize();
    window.addEventListener("resize", handleResize);
    return () => {
      window.removeEventListener("resize", handleResize);
      chart.dispose();
    };
  }, [points]);

  return (
    <div
      ref={containerRef}
      role="img"
      aria-label={ariaLabel}
      style={{ width: "100%", height }}
    />
  );
}
