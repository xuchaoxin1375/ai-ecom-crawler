import { useEffect, useRef, useState } from "react";
import type { EChartsCoreOption } from "echarts/core";

import type { SystemResourceHistory } from "../../lib/api";
import { formatClock } from "../../lib/format";
import {
  colorForToken,
  readChartTheme,
  type ChartTheme,
} from "../tasks/analysis/chartTheme";
import { loadChartRuntime, type ChartInstance } from "../tasks/analysis/chartRuntime";
import {
  RESOURCE_SERIES,
  latestValue,
  percent,
  type ResourceChartSettings,
} from "./resourceChart";

const TEST_MODE = import.meta.env.MODE === "test";

interface ResourceHistoryCanvasProps {
  history: SystemResourceHistory;
  settings: ResourceChartSettings;
  zoom: [number, number];
  animationToken: string;
  onZoomChange: (start: number, end: number) => void;
}

function xAxisInterval(
  points: SystemResourceHistory["points"],
): (index: number) => boolean {
  const count = points.length;
  const target = typeof window !== "undefined" && window.innerWidth <= 768 ? 4 : 6;
  const step = Math.max(1, Math.ceil(count / target));
  return (index: number) => index === 0 || index === count - 1 || index % step === 0;
}

function isNarrowViewport(): boolean {
  return typeof window !== "undefined" && window.innerWidth <= 768;
}

function tooltipFormatter(
  history: SystemResourceHistory,
  settings: ResourceChartSettings,
  theme: ChartTheme,
) {
  const labels = history.points.map((point) => formatClock(point.sampled_at, true));
  return (params: unknown) => {
    const rows = Array.isArray(params) ? params : [params];
    if (!rows.length) return "";
    const first = rows[0] as { dataIndex?: number; axisValueLabel?: string };
    const index = Number(first.dataIndex ?? 0);
    const title = first.axisValueLabel ?? labels[index] ?? "";
    const lines = RESOURCE_SERIES.filter((series) => settings.visible[series.key])
      .map((series) => {
        const value = history.points[index]?.[series.key];
        const color = colorForToken(theme, series.color);
        return `<div style="display:flex;align-items:center;gap:8px;justify-content:space-between;min-width:150px;line-height:20px"><span><span style="display:inline-block;width:7px;height:7px;border-radius:9999px;background:${color};margin-right:6px"></span>${series.label}</span><strong>${percent(value)}</strong></div>`;
      })
      .join("");
    return `<div style="font-size:12px"><div style="margin-bottom:4px;color:${theme.ink3}">${title}</div>${lines}</div>`;
  };
}

function optionFor(
  history: SystemResourceHistory,
  settings: ResourceChartSettings,
  theme: ChartTheme,
  zoom: [number, number],
): EChartsCoreOption {
  const points = history.points;
  const labels = points.map((point) => formatClock(point.sampled_at, true));
  const narrow = isNarrowViewport();
  const series = RESOURCE_SERIES.filter(
    (resource) => settings.visible[resource.key],
  ).map((resource) => {
    const color = colorForToken(theme, resource.color);
    return {
      name: resource.label,
      type: "line" as const,
      data: points.map((point) => point[resource.key]),
      smooth: settings.smooth ? 0.35 : false,
      showSymbol: settings.showSymbols,
      symbol: "circle" as const,
      symbolSize: settings.showSymbols ? 4 : 0,
      connectNulls: false,
      lineStyle: {
        width: settings.lineWidth,
        color,
        type: resource.lineType,
      },
      itemStyle: { color },
      emphasis: { focus: "series" as const },
    };
  });

  return {
    animation: settings.animation,
    animationDuration: 700,
    animationDurationUpdate: 160,
    animationEasing: "cubicOut",
    animationEasingUpdate: "cubicOut",
    grid: {
      left: 8,
      right: 18,
      top: 24,
      bottom: narrow ? 92 : 70,
      containLabel: true,
    },
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: theme.surface,
      borderColor: theme.lineStrong,
      borderWidth: 1,
      padding: [8, 10],
      textStyle: { color: theme.ink, fontSize: 12 },
      axisPointer: {
        type: "line",
        lineStyle: { color: theme.lineStrong, type: "dashed" },
      },
      formatter: tooltipFormatter(history, settings, theme),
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
        interval: xAxisInterval(points),
        rotate: narrow ? 45 : 0,
        hideOverlap: true,
      },
      splitLine: { show: false },
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
      axisLabel: {
        color: theme.ink3,
        fontSize: 10,
        formatter: "{value}%",
      },
      axisLine: { show: false },
      splitLine: {
        lineStyle: { color: theme.line, type: "dashed", opacity: 0.78 },
      },
    },
    dataZoom: [
      {
        type: "slider",
        start: zoom[0],
        end: zoom[1],
        height: 22,
        bottom: 4,
        showDetail: false,
        brushSelect: false,
        borderColor: "transparent",
        backgroundColor: theme.surfaceMuted,
        fillerColor: `${theme.accent}22`,
        handleStyle: { color: theme.accent, borderColor: theme.surface },
        textStyle: { color: theme.ink3, fontSize: 9 },
      },
    ],
    series,
  };
}

function raisedSeries(option: EChartsCoreOption) {
  const series = (option.series as Array<Record<string, unknown>> | undefined) ?? [];
  return series.map((item) => {
    const data = (item.data as Array<number | null> | undefined) ?? [];
    const values = data.filter(
      (value): value is number => value != null && Number.isFinite(value),
    );
    const top = values.length ? Math.max(...values) : 0;
    return {
      ...item,
      data: data.map(() => top),
      animationDuration: 0,
    };
  });
}

export function ResourceHistoryCanvas({
  history,
  settings,
  zoom,
  animationToken,
  onZoomChange,
}: ResourceHistoryCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const chartRef = useRef<ChartInstance | null>(null);
  const programmaticZoom = useRef(false);
  const animatedToken = useRef<string | null>(null);
  const animationTimer = useRef<number | null>(null);
  const onZoomChangeRef = useRef(onZoomChange);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);

  useEffect(() => {
    onZoomChangeRef.current = onZoomChange;
  }, [onZoomChange]);

  useEffect(() => {
    if (TEST_MODE) return;
    let cancelled = false;
    let observer: ResizeObserver | null = null;
    void (async () => {
      try {
        const runtime = await loadChartRuntime();
        if (cancelled || !containerRef.current) return;
        const chart = runtime.init(containerRef.current, undefined, {
          renderer: "canvas",
        });
        chartRef.current = chart;
        chart.on("datazoom", () => {
          if (programmaticZoom.current) return;
          const option = chart.getOption() as {
            dataZoom?: Array<{ start?: number; end?: number }>;
          };
          const start = Number(option.dataZoom?.[0]?.start ?? 0);
          const end = Number(option.dataZoom?.[0]?.end ?? 100);
          onZoomChangeRef.current(start, end);
        });
        observer = new ResizeObserver(() => {
          if (containerRef.current?.clientWidth && containerRef.current.clientHeight) {
            chart.resize();
          }
        });
        observer.observe(containerRef.current);
        setReady(true);
      } catch {
        if (!cancelled) setError(true);
      }
    })();
    return () => {
      cancelled = true;
      observer?.disconnect();
      if (animationTimer.current !== null) {
        window.clearTimeout(animationTimer.current);
      }
      chartRef.current?.dispose();
      chartRef.current = null;
    };
  }, []);

  useEffect(() => {
    const chart = chartRef.current;
    if (!ready || !chart) return;
    const theme = readChartTheme(containerRef.current ?? document.documentElement);
    const option = optionFor(history, settings, theme, zoom);
    const reduceMotion =
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const shouldAnimate =
      settings.animation && !reduceMotion && animatedToken.current !== animationToken;

    if (animationTimer.current !== null) {
      window.clearTimeout(animationTimer.current);
      animationTimer.current = null;
    }
    programmaticZoom.current = true;
    if (shouldAnimate) {
      const topOption = {
        ...option,
        animation: false,
        series: raisedSeries(option),
      };
      chart.setOption(topOption, { notMerge: true });
      animationTimer.current = window.setTimeout(() => {
        chart.setOption(
          {
            ...option,
            animationDurationUpdate: 700,
            animationEasingUpdate: "cubicOut",
          },
          { notMerge: false },
        );
        animatedToken.current = animationToken;
        animationTimer.current = null;
      }, 50);
    } else {
      chart.setOption({ ...option, animation: false }, { notMerge: true });
      animatedToken.current = animationToken;
    }
    window.setTimeout(() => {
      programmaticZoom.current = false;
    }, 0);
  }, [animationToken, history, ready, settings, zoom]);

  if (TEST_MODE) {
    return (
      <div
        className="flex h-[260px] items-center justify-center rounded-control border border-dashed border-line bg-surface-muted text-xs text-ink-3"
        data-testid="resource-chart-placeholder"
        role="img"
        aria-label={`最近 ${history.window_seconds} 秒资源负载；图表在浏览器中渲染`}
      >
        图表在浏览器中渲染；图例和设置仍可操作。
      </div>
    );
  }

  return (
    <div className="relative">
      <div
        ref={containerRef}
        className="h-[280px] w-full sm:h-[300px]"
        role="img"
        aria-label={`最近 ${history.window_seconds} 秒资源负载：CPU ${percent(
          latestValue(history.points, "cpu_percent"),
        )}，内存 ${percent(latestValue(history.points, "memory_percent"))}，磁盘 ${percent(
          latestValue(history.points, "disk_percent"),
        )}`}
      />
      {error ? (
        <p className="mt-2 text-xs text-danger" role="alert">
          图表加载失败；刷新页面或稍后重试。
        </p>
      ) : null}
    </div>
  );
}
