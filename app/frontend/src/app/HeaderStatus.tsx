import { Clock3, Cpu, HardDrive, MemoryStick } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { SystemMetrics } from "../lib/api";
import { cn } from "../lib/cn";
import { formatBytes, formatDuration, formatTime } from "../lib/format";
import { useSystemMetrics } from "../lib/systemMetrics";

type ResourceTone = "neutral" | "warning" | "danger";

function toneFor(value: number, warning: number, danger: number): ResourceTone {
  if (value >= danger) return "danger";
  if (value >= warning) return "warning";
  return "neutral";
}

function valueToneClass(tone: ResourceTone): string {
  if (tone === "danger") return "text-danger";
  if (tone === "warning") return "text-warning";
  return "";
}

function ResourceMetric({
  icon,
  label,
  value,
  tone,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  tone: ResourceTone;
}) {
  return (
    <span className="inline-flex items-center gap-1">
      {icon}
      <span className="hidden text-[10px] font-medium xl:inline">{label}</span>
      <span className={cn("tabular", valueToneClass(tone))}>{value}</span>
    </span>
  );
}

export function HeaderUptimeStatus() {
  const metrics = useSystemMetrics();
  const data = metrics.data;
  if (!data) return null;
  const uptime = formatDuration(data.uptime_seconds);
  const startedAt = formatTime(data.started_at, true);
  return (
    <span
      role="group"
      className="inline-flex min-w-0 items-center gap-1.5 rounded-full border border-line bg-surface-muted px-2 py-1 text-[11px] whitespace-nowrap text-ink-2"
      title={`本次服务启动于 ${startedAt}`}
      aria-label={`本次服务已运行 ${uptime}，启动于 ${startedAt}`}
    >
      <Clock3 size={12} aria-hidden="true" />
      <span className="hidden text-ink-3 sm:inline">已运行</span>
      <span className="tabular font-medium text-ink">{uptime}</span>
    </span>
  );
}

export function HeaderResourceStatus() {
  const metrics = useSystemMetrics();
  const data: SystemMetrics | undefined = metrics.data;
  const resources = data?.resources;
  const storage = data?.storage;
  if (
    !resources?.available ||
    resources.cpu_percent == null ||
    resources.memory_percent == null
  ) {
    return null;
  }
  const cpu = Math.round(resources.cpu_percent);
  const memory = Math.round(resources.memory_percent);
  const disk =
    storage && storage.disk_total_bytes > 0
      ? Math.round((storage.disk_used_bytes / storage.disk_total_bytes) * 100)
      : null;
  const cpuTone = toneFor(cpu, 70, 90);
  const memoryTone = toneFor(memory, 70, 90);
  const diskTone = disk == null ? "neutral" : toneFor(disk, 90, 95);
  const tone: ResourceTone =
    cpuTone === "danger" || memoryTone === "danger" || diskTone === "danger"
      ? "danger"
      : cpuTone === "warning" || memoryTone === "warning" || diskTone === "warning"
        ? "warning"
        : "neutral";
  const diskText = disk == null ? "—" : `${disk}%`;
  const detail = `CPU ${cpu}% · 内存 ${memory}% · 磁盘 ${diskText}${
    storage?.disk_free_bytes ? `（剩余 ${formatBytes(storage.disk_free_bytes)}）` : ""
  }`;

  return (
    <Link
      to="/settings/runtime"
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] whitespace-nowrap transition-colors sm:gap-1.5 sm:px-2.5",
        tone === "warning" &&
          "border-warning/20 bg-warning-soft text-warning hover:bg-warning-soft/80",
        tone === "danger" &&
          "border-danger/20 bg-danger-soft text-danger hover:bg-danger-soft/80",
        tone === "neutral" && "border-line bg-surface-muted text-ink-2 hover:text-ink",
      )}
      title={detail}
      aria-label={`系统资源：${detail}；打开系统设置`}
    >
      <ResourceMetric
        icon={<Cpu size={12} aria-hidden="true" />}
        label="CPU"
        value={`${cpu}%`}
        tone={cpuTone}
      />
      <span className="text-ink-3" aria-hidden="true">
        ·
      </span>
      <ResourceMetric
        icon={<MemoryStick size={12} aria-hidden="true" />}
        label="内存"
        value={`${memory}%`}
        tone={memoryTone}
      />
      <span className="text-ink-3" aria-hidden="true">
        ·
      </span>
      <ResourceMetric
        icon={<HardDrive size={12} aria-hidden="true" />}
        label="磁盘"
        value={diskText}
        tone={diskTone}
      />
    </Link>
  );
}
