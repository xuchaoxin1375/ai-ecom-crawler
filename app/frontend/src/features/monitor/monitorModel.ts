import type {
  SystemMetricPoint,
  SystemMonitor,
  SystemProcessGroup,
  SystemStorageTopDir,
} from "../../lib/api";
import { formatBytes } from "../../lib/format";

export interface ProcessRow {
  key: string;
  label: string;
  count: number;
  cpuPercent: number | null;
  rssBytes: number | null;
  peakRssBytes: number | null;
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function percentText(value: number | null | undefined): string {
  return value == null || !Number.isFinite(value) ? "—" : `${value.toFixed(1)}%`;
}

export function bytesText(value: number | null | undefined): string {
  return value == null ? "—" : formatBytes(value);
}

export function peakOf(values: Array<number | null | undefined>): number | null {
  const present = values.filter(
    (value): value is number => value != null && Number.isFinite(value),
  );
  return present.length ? Math.max(...present) : null;
}

type ProcessHistoryPoints = Array<
  Pick<
    SystemMetricPoint,
    "self_rss_bytes" | "browser_rss_bytes" | "opencode_rss_bytes" | "other_rss_bytes"
  >
>;

const GROUP_PEAK_KEYS: Record<
  SystemProcessGroup["key"],
  keyof ProcessHistoryPoints[number]
> = {
  browser: "browser_rss_bytes",
  opencode: "opencode_rss_bytes",
  other: "other_rss_bytes",
};

export function buildProcessRows(
  monitor: SystemMonitor,
  points: ProcessHistoryPoints,
): ProcessRow[] {
  const processes = monitor.processes;
  if (!processes?.available) return [];
  const rows: ProcessRow[] = [];
  if (processes.self) {
    rows.push({
      key: "self",
      label: `服务主进程（PID ${processes.self.pid}）`,
      count: 1,
      cpuPercent: processes.self.cpu_percent,
      rssBytes: processes.self.rss_bytes,
      peakRssBytes: peakOf(points.map((point) => point.self_rss_bytes)),
    });
  }
  for (const group of processes.groups) {
    const peakKey = GROUP_PEAK_KEYS[group.key];
    rows.push({
      key: group.key,
      label: group.label,
      count: group.count,
      cpuPercent: group.cpu_percent,
      rssBytes: group.rss_bytes,
      peakRssBytes: peakKey ? peakOf(points.map((point) => point[peakKey])) : null,
    });
  }
  return rows;
}

export function topDirHref(row: SystemStorageTopDir): string | null {
  if (row.kind === "run") return `/tasks/${encodeURIComponent(row.name)}`;
  if (row.kind === "build") return `/builds/${encodeURIComponent(row.name)}`;
  return null;
}

export function orphanKey(row: { task_id: string; dirname: string }): string {
  return `${row.task_id}/${row.dirname}`;
}
