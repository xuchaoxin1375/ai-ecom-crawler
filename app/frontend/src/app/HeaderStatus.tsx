import { Bot, Clock3, Cpu, HardDrive, MemoryStick } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { SystemMetrics } from "../lib/api";
import { cn } from "../lib/cn";
import { formatBytes, formatDuration, formatTime } from "../lib/format";
import { useSystemInfo } from "../lib/systemInfo";
import { useSystemMetrics } from "../lib/systemMetrics";

type ResourceTone = "neutral" | "warning" | "danger";

function toneFor(value: number, warning: number, danger: number): ResourceTone {
  if (value >= danger) return "danger";
  if (value >= warning) return "warning";
  return "neutral";
}

function toneClass(tone: ResourceTone): string {
  if (tone === "danger")
    return "border-danger/20 bg-danger-soft text-danger hover:bg-danger-soft/80";
  if (tone === "warning")
    return "border-warning/20 bg-warning-soft text-warning hover:bg-warning-soft/80";
  return "border-line bg-surface-muted text-ink-2 hover:text-ink";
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
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border px-1.5 py-1 text-[11px] whitespace-nowrap transition-colors sm:px-2",
        toneClass(tone),
      )}
    >
      {icon}
      <span className="hidden text-[10px] font-medium xl:inline">{label}</span>
      <span className="tabular font-medium">{value}</span>
    </span>
  );
}

export function HeaderUptimeStatus() {
  const metrics = useSystemMetrics();
  const data = metrics.data;
  if (!data) return null;
  const uptime = formatDuration(data.uptime_seconds);
  const startedAt = formatTime(data.started_at);
  const startedAtDetail = formatTime(data.started_at, true);
  return (
    <span
      role="group"
      className="inline-flex min-w-0 items-center gap-1.5 rounded-full border border-line bg-surface-muted px-2 py-1 text-[11px] whitespace-nowrap text-ink-2"
      title={`本次服务启动于 ${startedAtDetail}`}
      aria-label={`本次服务已运行 ${uptime}，启动于 ${startedAtDetail}`}
    >
      <Clock3 size={12} aria-hidden="true" />
      <span className="hidden text-ink-3 sm:inline">已运行</span>
      <span className="tabular font-medium text-ink">{uptime}</span>
      <span className="hidden text-ink-3 min-[1440px]:inline">
        · 启动于 <span className="tabular text-ink-2">{startedAt}</span>
      </span>
    </span>
  );
}

export function HeaderAgentStatus() {
  const system = useSystemInfo();
  const work = system.data?.work;
  if (!work) return null;
  const active = work.tasks_active;
  const queued = work.tasks_queued;
  const paused = work.tasks_paused;
  const stateText =
    active > 0
      ? `运行中 ${active}`
      : queued > 0
        ? `排队 ${queued}`
        : paused > 0
          ? `暂停 ${paused}`
          : "空闲";
  const detail = [
    active > 0 ? `运行中 ${active}` : "",
    queued > 0 ? `排队 ${queued}` : "",
    paused > 0 ? `暂停 ${paused}` : "",
  ]
    .filter(Boolean)
    .join("，");
  const tone = active > 0 ? "info" : queued > 0 || paused > 0 ? "warning" : "neutral";
  const target =
    active > 0
      ? "/tasks?state=RUNNING"
      : queued > 0
        ? "/tasks?state=QUEUED"
        : paused > 0
          ? "/tasks?state=PAUSED"
          : "/tasks";

  return (
    <Link
      to={target}
      className={cn(
        "hidden items-center gap-1 rounded-full border px-2 py-1 text-[11px] whitespace-nowrap transition-colors xl:inline-flex",
        tone === "info" &&
          "border-info/20 bg-info-soft text-info hover:bg-info-soft/80",
        tone === "warning" &&
          "border-warning/20 bg-warning-soft text-warning hover:bg-warning-soft/80",
        tone === "neutral" && "border-line bg-surface-muted text-ink-2 hover:text-ink",
      )}
      title={`Agent ${detail || "空闲"}；打开 Agent 运行记录`}
      aria-label={`Agent ${detail || "空闲"}；打开 Agent 运行记录`}
    >
      <Bot size={12} aria-hidden="true" />
      <span>Agent</span>
      <span className="tabular font-medium">{stateText}</span>
      {active > 0 && queued > 0 ? (
        <span className="hidden 2xl:inline">· 排队 {queued}</span>
      ) : null}
    </Link>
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
  const diskText = disk == null ? "—" : `${disk}%`;
  const detail = `CPU ${cpu}% · 内存 ${memory}% · 磁盘 ${diskText}${
    storage?.disk_free_bytes ? `（剩余 ${formatBytes(storage.disk_free_bytes)}）` : ""
  }`;

  return (
    <Link
      to="/settings/runtime"
      className="inline-flex items-center gap-0.5 text-[11px] whitespace-nowrap sm:gap-1"
      title={detail}
      aria-label={`系统资源：${detail}；打开系统设置`}
    >
      <ResourceMetric
        icon={<Cpu size={12} aria-hidden="true" />}
        label="CPU"
        value={`${cpu}%`}
        tone={cpuTone}
      />
      <ResourceMetric
        icon={<MemoryStick size={12} aria-hidden="true" />}
        label="内存"
        value={`${memory}%`}
        tone={memoryTone}
      />
      <ResourceMetric
        icon={<HardDrive size={12} aria-hidden="true" />}
        label="磁盘"
        value={diskText}
        tone={diskTone}
      />
    </Link>
  );
}
