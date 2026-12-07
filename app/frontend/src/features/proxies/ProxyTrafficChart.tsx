import { useEffect, useRef } from "react";
import type { EChartsCoreOption } from "echarts/core";

import type { ProxyTrafficPoint } from "../../lib/api";
import { formatClock } from "../../lib/format";
import { colorForToken, readChartTheme } from "../tasks/analysis/chartTheme";
import { loadChartRuntime, type ChartInstance } from "../tasks/analysis/chartRuntime";
import { formatRate } from "./proxyFormat";

const TEST_MODE = import.meta.env.MODE === "test";

interface ProxyTrafficChartProps {
  history: ProxyTrafficPoint[];
}

function optionFor(
  history: ProxyTrafficPoint[],
  element: HTMLElement,
): EChartsCoreOption {
  const theme = readChartTheme(element);
  const labels = history.map((point) => formatClock(point.sampled_at, true));
  return {
    animation: true,
    animationDuration: 300,
    grid: { left: 8, right: 18, top: 18, bottom: 28, containLabel: true },
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: theme.surface,
      borderColor: theme.lineStrong,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: theme.ink, fontSize: 12 },
      formatter: (params: unknown) => {
        const rows = Array.isArray(params) ? params : [params];
        const first = rows[0] as { dataIndex?: number; axisValueLabel?: string };
        const index = Number(first.dataIndex ?? 0);
        const title = first.axisValueLabel ?? labels[index] ?? "";
        const down = history[index]?.download_rate;
        const up = history[index]?.upload_rate;
        return `<div style="font-size:12px"><div style="margin-bottom:4px;color:${theme.ink3}">${title}</div><div>下载 ${formatRate(
          down,
        )}</div><div>上传 ${formatRate(up)}</div></div>`;
      },
    },
    xAxis: {
      type: "category",
      data: labels,
      boundaryGap: false,
      axisLine: { lineStyle: { color: theme.lineStrong } },
      axisTick: { show: false },
      axisLabel: {
        color: theme.ink3,
        fontSize: 10,
        interval: (index: number) =>
          index === 0 || index === labels.length - 1 || index % 6 === 0,
        hideOverlap: true,
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      min: 0,
      axisLabel: {
        color: theme.ink3,
        fontSize: 10,
        formatter: (value: number) => formatRate(value),
      },
      axisLine: { show: false },
      splitLine: { lineStyle: { color: theme.line, type: "dashed", opacity: 0.7 } },
    },
    series: [
      {
        name: "下载",
        type: "line",
        data: history.map((point) => point.download_rate),
        smooth: 0.25,
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 2, color: colorForToken(theme, "var(--color-accent)") },
        itemStyle: { color: colorForToken(theme, "var(--color-accent)") },
      },
      {
        name: "上传",
        type: "line",
        data: history.map((point) => point.upload_rate),
        smooth: 0.25,
        showSymbol: false,
        connectNulls: false,
        lineStyle: { width: 2, color: colorForToken(theme, "var(--color-info)") },
        itemStyle: { color: colorForToken(theme, "var(--color-info)") },
      },
    ],
  };
}

export function ProxyTrafficChart({ history }: ProxyTrafficChartProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ChartInstance | null>(null);

  useEffect(() => {
    if (TEST_MODE) return;
    const element = containerRef.current;
    if (!element || history.length < 2) return;
    let disposed = false;
    let observer: ResizeObserver | null = null;
    loadChartRuntime()
      .then((runtime) => {
        if (disposed || !containerRef.current) return;
        const chart = runtime.init(containerRef.current, undefined, {
          renderer: "canvas",
        });
        chartRef.current = chart;
        chart.setOption(optionFor(history, containerRef.current));
        if (typeof ResizeObserver !== "undefined") {
          observer = new ResizeObserver(() => chart.resize());
          observer.observe(containerRef.current);
        }
      })
      .catch(() => {
        chartRef.current?.dispose();
        chartRef.current = null;
      });
    return () => {
      disposed = true;
      observer?.disconnect();
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, [history]);

  if (TEST_MODE) {
    return (
      <div
        data-testid="proxy-traffic-chart-placeholder"
        className="flex h-64 items-center justify-center rounded-panel border border-line bg-surface-muted text-sm text-ink-3"
      >
        流量曲线（测试环境占位）
      </div>
    );
  }

  if (history.length < 2) {
    return (
      <div className="flex h-64 items-center justify-center rounded-panel border border-line bg-surface-muted text-sm text-ink-3">
        至少两次采样后显示流量曲线
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-4 text-xs text-ink-2">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
          下载
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-2 rounded-full bg-info" aria-hidden="true" />
          上传
        </span>
      </div>
      <div
        ref={containerRef}
        className="h-64 w-full"
        role="img"
        aria-label="代理流量曲线：下载和上传速率"
      />
    </div>
  );
}
