import {
  Bot,
  Clock3,
  Cpu,
  FlaskConical,
  Hammer,
  HardDrive,
  MemoryStick,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import type { SystemMetrics, SystemWork } from "../lib/api";
import { cn } from "../lib/cn";
import { formatBytes, formatDuration, formatTime } from "../lib/format";
import { useSystemInfo } from "../lib/systemInfo";
import { useSystemMetrics } from "../lib/systemMetrics";

export type StatusTone = "neutral" | "warning" | "danger" | "info";

function toneFor(value: number, warning: number, danger: number): StatusTone {
  if (value >= danger) return "danger";
  if (value >= warning) return "warning";
  return "neutral";
}

function toneClass(tone: StatusTone): string {
  if (tone === "danger")
    return "border-danger/20 bg-danger-soft text-danger hover:bg-danger-soft/80";
  if (tone === "warning")
    return "border-warning/20 bg-warning-soft text-warning hover:bg-warning-soft/80";
  if (tone === "info")
    return "border-info/20 bg-info-soft text-info hover:bg-info-soft/80";
  return "border-line bg-surface-muted text-ink-2 hover:text-ink";
}

const PILL =
  "inline-flex items-center gap-1 rounded-full border px-2 py-1 text-[11px] whitespace-nowrap transition-colors";

export interface UptimeSummary {
  uptime: string;
  startedAt: string;
  startedAtDetail: string;
}

export function describeUptime(data: SystemMetrics): UptimeSummary {
  return {
    uptime: formatDuration(data.uptime_seconds),
    startedAt: formatTime(data.started_at),
    startedAtDetail: formatTime(data.started_at, true),
  };
}

export interface AgentStatusSummary {
  stateText: string;
  detail: string;
  target: string;
  tone: "info" | "warning" | "neutral";
}

export function describeAgentStatus(work: SystemWork): AgentStatusSummary {
  const { tasks_active: active, tasks_queued: queued, tasks_paused: paused } = work;
  return {
    stateText:
      active > 0
        ? `运行中 ${active}`
        : queued > 0
          ? `排队 ${queued}`
          : paused > 0
            ? `暂停 ${paused}`
            : "空闲",
    detail: [
      active > 0 ? `运行中 ${active}` : "",
      queued > 0 ? `排队 ${queued}` : "",
      paused > 0 ? `暂停 ${paused}` : "",
    ]
      .filter(Boolean)
      .join("，"),
    tone: active > 0 ? "info" : queued > 0 || paused > 0 ? "warning" : "neutral",
    target:
      active > 0
        ? "/tasks?state=RUNNING"
        : queued > 0
          ? "/tasks?state=QUEUED"
          : paused > 0
            ? "/tasks?state=PAUSED"
            : "/tasks",
  };
}

export interface ResourceSummary {
  cpu: number;
  memory: number;
  diskText: string;
  detail: string;
  cpuTone: StatusTone;
  memoryTone: StatusTone;
  diskTone: StatusTone;
}

export function describeResources(
  data: SystemMetrics | undefined,
): ResourceSummary | null {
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
  const diskText = disk == null ? "—" : `${disk}%`;
  return {
    cpu,
    memory,
    diskText,
    detail: `CPU ${cpu}% · 内存 ${memory}% · 磁盘 ${diskText}${
      storage?.disk_free_bytes ? `（剩余 ${formatBytes(storage.disk_free_bytes)}）` : ""
    }`,
    cpuTone: toneFor(cpu, 70, 90),
    memoryTone: toneFor(memory, 70, 90),
    diskTone: disk == null ? "neutral" : toneFor(disk, 90, 95),
  };
}

/**
 * `measure` 表示页眉里的隐藏测量行：保留同样的文字与盒子尺寸，去掉跳转、
 * 可访问名和可聚焦性，避免同一状态被读屏重复朗读或被键盘 Tab 到。
 */
interface StatusProps {
  measure?: boolean;
}

function UptimeBody() {
  const data = useSystemMetrics().data;
  if (!data) return null;
  const { uptime, startedAt, startedAtDetail } = describeUptime(data);
  return (
    <span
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

export function HeaderUptimeStatus({ measure }: StatusProps) {
  if (!useSystemMetrics().data) return null;
  if (measure) {
    return (
      <span data-header-measure="uptime" className="inline-flex">
        <UptimeBody />
      </span>
    );
  }
  return (
    <span data-header-item="uptime" className="inline-flex">
      <UptimeBody />
    </span>
  );
}

export interface BuildHeaderSummary {
  stateText: string;
  detail: string;
  target: string;
  tone: StatusTone;
}

/** 页眉“构建”状态；没有活动或排队构建时返回 null，不占位。 */
export function describeBuildStatus(work: SystemWork): BuildHeaderSummary | null {
  const active = work.builds_active;
  const queued = work.builds_queued;
  if (active === 0 && queued === 0) return null;
  return {
    stateText: active > 0 ? `活动 ${active}` : `排队 ${queued}`,
    detail: [active > 0 ? `活动 ${active}` : "", queued > 0 ? `排队 ${queued}` : ""]
      .filter(Boolean)
      .join("，"),
    tone: active > 0 ? "info" : "warning",
    target: active > 0 ? "/builds?state=active" : "/builds?state=QUEUED",
  };
}

export function HeaderBuildStatus({ measure }: StatusProps) {
  const work = useSystemInfo().data?.work;
  if (!work) return null;
  const summary = describeBuildStatus(work);
  if (!summary) return null;
  const label = `构建 Agent ${summary.detail}；打开构建记录`;
  const body = (
    <>
      <Hammer size={12} aria-hidden="true" />
      <span>构建</span>
      <span className="tabular font-medium">{summary.stateText}</span>
      {work.builds_active > 0 && work.builds_queued > 0 ? (
        <span className="hidden 2xl:inline">· 排队 {work.builds_queued}</span>
      ) : null}
    </>
  );
  if (measure) {
    return (
      <span data-header-measure="build" className={cn(PILL, toneClass(summary.tone))}>
        {body}
      </span>
    );
  }
  return (
    <Link
      to={summary.target}
      data-header-item="build"
      className={cn(PILL, toneClass(summary.tone))}
      title={label}
      aria-label={label}
    >
      {body}
    </Link>
  );
}

export function HeaderAgentStatus({ measure }: StatusProps) {
  const work = useSystemInfo().data?.work;
  if (!work) return null;
  const { stateText, detail, target, tone } = describeAgentStatus(work);
  const label = `Agent ${detail || "空闲"}；打开 Agent 运行记录`;
  const body = (
    <>
      <Bot size={12} aria-hidden="true" />
      <span>Agent</span>
      <span className="tabular font-medium">{stateText}</span>
      {work.tasks_active > 0 && work.tasks_queued > 0 ? (
        <span className="hidden 2xl:inline">· 排队 {work.tasks_queued}</span>
      ) : null}
    </>
  );
  if (measure) {
    return (
      <span data-header-measure="agent" className={cn(PILL, toneClass(tone))}>
        {body}
      </span>
    );
  }
  return (
    <Link
      to={target}
      data-header-item="agent"
      className={cn(PILL, toneClass(tone))}
      title={label}
      aria-label={label}
    >
      {body}
    </Link>
  );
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
  tone: StatusTone;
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

export function HeaderResourceStatus({ measure }: StatusProps) {
  const resources = describeResources(useSystemMetrics().data);
  if (!resources) return null;
  const className =
    "inline-flex items-center gap-0.5 text-[11px] whitespace-nowrap sm:gap-1";
  const body = (
    <>
      <ResourceMetric
        icon={<Cpu size={12} aria-hidden="true" />}
        label="CPU"
        value={`${resources.cpu}%`}
        tone={resources.cpuTone}
      />
      <ResourceMetric
        icon={<MemoryStick size={12} aria-hidden="true" />}
        label="内存"
        value={`${resources.memory}%`}
        tone={resources.memoryTone}
      />
      <ResourceMetric
        icon={<HardDrive size={12} aria-hidden="true" />}
        label="磁盘"
        value={resources.diskText}
        tone={resources.diskTone}
      />
    </>
  );
  if (measure) {
    return (
      <span data-header-measure="resources" className={className}>
        {body}
      </span>
    );
  }
  return (
    <Link
      to="/settings/runtime"
      data-header-item="resources"
      className={className}
      title={resources.detail}
      aria-label={`系统资源：${resources.detail}；打开系统设置`}
    >
      {body}
    </Link>
  );
}

export function HeaderDevModeStatus({ measure }: StatusProps) {
  const server = useSystemInfo().data?.server;
  if (!server?.dev_no_auth_active || !server.auth_required) return null;
  const className = cn(
    PILL,
    "gap-1.5 border-warning/20 bg-warning-soft text-warning hover:bg-warning-soft/80",
  );
  const body = (
    <>
      <FlaskConical size={12} aria-hidden="true" />
      <span>开发免登录</span>
    </>
  );
  if (measure) {
    return (
      <span data-header-measure="dev" className={className}>
        {body}
      </span>
    );
  }
  return (
    <Link
      to="/settings/access"
      data-header-item="dev"
      className={className}
      title="本机请求跳过访问密钥；局域网仍需登录。点击打开系统设置。"
      aria-label="开发免登录：本机请求跳过访问密钥，局域网仍需登录；打开系统设置"
    >
      {body}
    </Link>
  );
}
