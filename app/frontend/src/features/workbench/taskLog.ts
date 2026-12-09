import { formatClock, formatTime } from "../../lib/format";
import type { TaskEventItem } from "../../lib/api";

export type TaskLogLevel = "error" | "warn" | "ok" | "info";
export type TaskLogLevelFilter = "all" | "problem" | TaskLogLevel;

export const TASK_LOG_LEVEL_LABELS: Record<TaskLogLevel, string> = {
  error: "ERR",
  warn: "WARN",
  ok: "OK",
  info: "INFO",
};

export const TASK_LOG_LEVEL_CLASSES: Record<TaskLogLevel, string> = {
  error: "text-danger",
  warn: "text-warning",
  ok: "text-success",
  info: "text-ink-3",
};

export function eventLevel(event: Record<string, unknown>): TaskLogLevel {
  const name = String(event.event || "");
  const state = String(event.state || "").toUpperCase();
  const outcome = String(event.outcome || "").toUpperCase();
  const failure = String(event.failure_class || "").toLowerCase();

  if (name === "task_finished") {
    if (outcome === "FAILED") return "error";
    if (outcome === "PARTIAL" || outcome === "CANCELLED") return "warn";
    if (outcome === "COMPLETED") return "ok";
    return "info";
  }
  if (name === "item_finished") {
    if (state === "DONE") return "ok";
    if (state === "FAILED") {
      return failure === "transient" || failure === "blocked" ? "warn" : "error";
    }
    if (state === "EXCLUDED") return "warn";
    return "info";
  }
  if (name === "robots_probe_failed") return "warn";
  if (name === "robots_sitemaps_probed") return "info";
  if (event.error || event.error_class) return "error";
  return "info";
}

export function eventLevelMatches(
  level: TaskLogLevel,
  filter: TaskLogLevelFilter,
): boolean {
  if (filter === "all") return true;
  if (filter === "problem") return level === "error" || level === "warn";
  return level === filter;
}

export function eventType(event: Record<string, unknown>): string {
  return String(event.event || "event");
}

export function eventTypeOptions(events: TaskEventItem[]): string[] {
  return [...new Set(events.map((event) => eventType(event)))].sort();
}

export function eventTime(event: Record<string, unknown>, showDate: boolean): string {
  const raw = String(event.ts || "");
  return showDate ? formatTime(raw, true) : formatClock(raw, true);
}

export function eventTitle(event: Record<string, unknown>): string {
  const time = formatTime(String(event.ts || ""), true);
  return `${time} · ${eventType(event)}`;
}

export function eventUrl(event: Record<string, unknown>): string {
  for (const key of ["url", "input_url", "source_url", "href"]) {
    const value = event[key];
    if (typeof value === "string" && /^https?:\/\//i.test(value)) return value;
  }
  return "";
}

export function shortenUrl(value: string, maxLength = 88): string {
  const text = value.trim();
  if (!text) return "";
  try {
    const parsed = new URL(text);
    const segments = parsed.pathname.split("/").filter(Boolean);
    const tail = segments.at(-1) || "";
    const short = tail ? `${parsed.host} /…/${tail}` : parsed.host;
    return short.length > maxLength ? `${short.slice(0, maxLength - 1)}…` : short;
  } catch {
    return text.length > maxLength ? `${text.slice(0, maxLength - 1)}…` : text;
  }
}

export function eventTarget(event: Record<string, unknown>): string {
  const url = eventUrl(event);
  const name = eventType(event);
  if (name === "item_finished") {
    const itemType = String(event.item_type || "item");
    return url ? `${itemType} · ${shortenUrl(url)}` : itemType;
  }
  if (name === "robots_probe_failed" || name === "robots_sitemaps_probed") {
    return url ? shortenUrl(url) : "robots.txt";
  }
  if (url) return shortenUrl(url);
  const site = event.site_key || event.plan_id || event.domain;
  if (site) return String(site);
  const taskType = event.task_type;
  if (taskType) return String(taskType);
  return eventFallback(event);
}

export function eventResult(event: Record<string, unknown>): string {
  const name = eventType(event);
  const state = event.state;
  const failure = event.failure_class;
  if (name === "item_finished") {
    const parts: string[] = [state ? String(state) : "—"];
    if (failure) parts.push(String(failure));
    if (event.engine) parts.push(String(event.engine));
    const duration = eventDurationLabel(event.duration_ms);
    if (duration) parts.push(duration);
    return parts.join(" · ");
  }
  if (name === "task_finished") {
    const outcome = event.outcome ? String(event.outcome) : "—";
    return event.stop_reason ? `${outcome} · ${String(event.stop_reason)}` : outcome;
  }
  if (name === "robots_sitemaps_probed") {
    const count = event.sitemaps;
    return count == null ? "sitemap" : `sitemap ${String(count)}`;
  }
  if (name === "robots_probe_failed") {
    return event.status == null ? "探测失败" : `HTTP ${String(event.status)}`;
  }
  if (state) return String(state);
  const status = event.status;
  if (status != null) return String(status);
  return "—";
}

export function eventRequestStatusLabel(event: Record<string, unknown>): string {
  if (event.event !== "item_finished") return "—";
  if (event.http_status == null || event.http_status === "") return "未知";
  const status = Number(event.http_status);
  if (!Number.isFinite(status)) return "未知";
  return status === 0 ? "失败" : String(status);
}

export function eventRequestStatusTone(
  event: Record<string, unknown>,
): "ok" | "warn" | "error" | "neutral" {
  if (event.event !== "item_finished") return "neutral";
  return eventHttpStatusTone(event.http_status);
}

export function eventRequestStatusTitle(event: Record<string, unknown>): string {
  if (event.event !== "item_finished") return "非请求事件";
  if (event.http_status == null || event.http_status === "") {
    return "没有匹配的请求记录";
  }
  const status = Number(event.http_status);
  if (!Number.isFinite(status)) return "没有匹配的请求记录";
  return status === 0 ? "传输失败" : `HTTP ${status}`;
}

export function eventProxyLabel(event: Record<string, unknown>): string {
  if (event.event !== "item_finished") return "—";
  const proxy = event.proxy;
  if (typeof proxy !== "string" || proxy === "") return "未知";
  if (proxy === "direct") return "直连";
  if (proxy === "invalid") return "无效代理";
  return proxy;
}

export function eventProxyTitle(event: Record<string, unknown>): string {
  if (event.event !== "item_finished") return "非请求事件";
  const proxy = event.proxy;
  if (typeof proxy !== "string" || proxy === "") {
    return "没有匹配的请求记录或旧记录缺少代理出口";
  }
  if (proxy === "direct") return "直连（未使用代理）";
  if (proxy === "invalid") return "代理配置无效";
  return proxy;
}

export function eventHttpStatusLabel(value: unknown): string {
  if (value == null || value === "") return "";
  const status = Number(value);
  if (!Number.isFinite(status)) return "";
  return status === 0 ? "传输失败" : `HTTP ${status}`;
}

export function eventHttpStatusTone(
  value: unknown,
): "ok" | "warn" | "error" | "neutral" {
  if (value == null || value === "") return "neutral";
  const status = Number(value);
  if (!Number.isFinite(status)) return "neutral";
  if (status === 0 || status >= 500) return "error";
  if (status >= 400) return "warn";
  if (status >= 200 && status < 400) return "ok";
  return "neutral";
}

export function eventDurationLabel(value: unknown): string {
  if (value == null || value === "") return "";
  const duration = Number(value);
  if (!Number.isFinite(duration)) return "";
  return `${duration.toFixed(1)} ms`;
}

export function eventFallback(event: Record<string, unknown>): string {
  return Object.entries(event)
    .filter(([key]) => !["ts", "event", "seq"].includes(key))
    .slice(0, 4)
    .map(([key, value]) => {
      const text =
        typeof value === "object" && value !== null
          ? JSON.stringify(value)
          : String(value ?? "");
      return `${key}=${text.length > 60 ? `${text.slice(0, 60)}…` : text}`;
    })
    .join(" ");
}

export function eventMatchesQuery(
  event: Record<string, unknown>,
  query: string,
): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return JSON.stringify(event).toLowerCase().includes(needle);
}

export function rawEventJson(event: TaskEventItem): string {
  return JSON.stringify(eventPayload(event));
}

export function prettyEventJson(event: TaskEventItem): string {
  return JSON.stringify(eventPayload(event), null, 2);
}

function eventPayload(event: TaskEventItem): Record<string, unknown> {
  return Object.fromEntries(Object.entries(event).filter(([key]) => key !== "seq"));
}
