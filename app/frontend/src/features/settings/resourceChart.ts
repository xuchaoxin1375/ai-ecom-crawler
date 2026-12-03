import type { SystemMetricPoint, SystemResourceHistory } from "../../lib/api";

export type MetricKey = "cpu_percent" | "memory_percent" | "disk_percent";

export interface ResourceSeries {
  key: MetricKey;
  label: string;
  color: string;
  lineType: "solid" | "dashed" | "dotted";
  legendDash?: string;
}

export const RESOURCE_SERIES: ResourceSeries[] = [
  {
    key: "cpu_percent",
    label: "CPU",
    color: "var(--color-accent)",
    lineType: "solid",
  },
  {
    key: "memory_percent",
    label: "内存",
    color: "var(--color-info)",
    lineType: "dashed",
    legendDash: "5 3",
  },
  {
    key: "disk_percent",
    label: "磁盘",
    color: "var(--color-warning)",
    lineType: "dotted",
    legendDash: "0 3",
  },
];

export type SeriesVisibility = Record<MetricKey, boolean>;

export interface ResourceChartSettings {
  smooth: boolean;
  showSymbols: boolean;
  lineWidth: number;
  animation: boolean;
  visible: SeriesVisibility;
}

export const DEFAULT_SETTINGS: ResourceChartSettings = {
  smooth: true,
  showSymbols: false,
  lineWidth: 2,
  animation: true,
  visible: {
    cpu_percent: true,
    memory_percent: true,
    disk_percent: true,
  },
};

const SETTINGS_KEY = "ecom.resourceChart.settings.v1";

export function readSettings(): ResourceChartSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return DEFAULT_SETTINGS;
    const parsed = JSON.parse(raw) as Partial<ResourceChartSettings>;
    return {
      smooth: typeof parsed.smooth === "boolean" ? parsed.smooth : true,
      showSymbols: typeof parsed.showSymbols === "boolean" ? parsed.showSymbols : false,
      lineWidth:
        typeof parsed.lineWidth === "number" &&
        parsed.lineWidth >= 1 &&
        parsed.lineWidth <= 3
          ? parsed.lineWidth
          : 2,
      animation: typeof parsed.animation === "boolean" ? parsed.animation : true,
      visible: {
        cpu_percent: parsed.visible?.cpu_percent !== false,
        memory_percent: parsed.visible?.memory_percent !== false,
        disk_percent: parsed.visible?.disk_percent !== false,
      },
    };
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export function persistSettings(settings: ResourceChartSettings): void {
  try {
    localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
  } catch {
    // Preferences are optional; private mode may reject localStorage.
  }
}

export function percent(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? "—" : `${Math.round(value)}%`;
}

export function timeWindowLabel(seconds: number): string {
  if (seconds % 60 === 0) return `${seconds / 60} 分钟`;
  return `${Math.round(seconds)} 秒`;
}

export function latestValue(
  points: SystemMetricPoint[],
  key: MetricKey,
): number | null {
  for (let index = points.length - 1; index >= 0; index -= 1) {
    const value = points[index][key];
    if (value != null && Number.isFinite(value)) return value;
  }
  return null;
}

export function rangeIndexes(
  history: SystemResourceHistory | undefined,
  startPercent: number,
  endPercent: number,
): { start: number; end: number; count: number } {
  const length = history?.points.length ?? 0;
  if (!length) return { start: 0, end: 0, count: 0 };
  const start = Math.max(
    0,
    Math.min(length - 1, Math.round((startPercent / 100) * (length - 1))),
  );
  const end = Math.max(
    start,
    Math.min(length - 1, Math.round((endPercent / 100) * (length - 1))),
  );
  return { start, end, count: end - start + 1 };
}
