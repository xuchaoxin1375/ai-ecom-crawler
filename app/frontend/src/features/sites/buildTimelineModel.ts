import type { BuildTimelineItem, ToolChange } from "../../lib/api";

export type TimelineExpandMode = "compact" | "smart" | "all" | "none";
export type TimelineDetailLevel = Exclude<TimelineExpandMode, "none">;

export type BuildTimelineEntry =
  | { kind: "text"; id: string; index: number; item: BuildTimelineItem }
  | { kind: "reasoning"; id: string; index: number; item: BuildTimelineItem }
  | { kind: "activity"; id: string; index: number; items: BuildTimelineItem[] };

export function groupBuildTimeline(items: BuildTimelineItem[]): BuildTimelineEntry[] {
  const entries: BuildTimelineEntry[] = [];
  let group: BuildTimelineItem[] = [];
  let groupStart = 0;

  const flush = () => {
    if (!group.length) return;
    const first = group[0];
    entries.push({
      kind: "activity",
      id: `activity:${groupStart}:${first?.created_at ?? ""}:${first?.name ?? ""}`,
      index: groupStart,
      items: group,
    });
    group = [];
  };

  items.forEach((item, index) => {
    if (item.kind === "tool") {
      if (isFileEditTool(item.name) || isImageTool(item)) {
        // File edits and image reads are high-signal rows: keep each one
        // readable instead of burying it among reads and shell calls.
        flush();
        entries.push({
          kind: "activity",
          id: `activity:${index}:${item.created_at ?? ""}:${item.name ?? ""}`,
          index,
          items: [item],
        });
        return;
      }
      if (!group.length) groupStart = index;
      group.push(item);
      return;
    }
    flush();
    entries.push({
      kind: item.kind,
      id: `${item.kind}:${index}:${item.created_at ?? ""}`,
      index,
      item,
    });
  });

  flush();
  return entries;
}

export function isFileEditTool(name: string | undefined): boolean {
  const value = (name || "").toLowerCase();
  return value.includes("edit") || value.includes("patch") || value.includes("write");
}

export function isImageTool(item: BuildTimelineItem): boolean {
  return Boolean(item.images?.length);
}

export function isEditDiffTool(name: string | undefined): boolean {
  const value = (name || "").toLowerCase();
  return value.includes("edit") || value.includes("patch");
}

export function isWriteTool(name: string | undefined): boolean {
  const value = (name || "").toLowerCase();
  return value.includes("write") && !value.includes("edit") && !value.includes("patch");
}

export function isSmallChange(change: ToolChange | undefined): boolean {
  if (!change) return false;
  return change.additions + change.deletions <= 20 && change.hunks.length <= 2;
}

export type ToolCategory =
  | "write"
  | "edit"
  | "read"
  | "shell"
  | "search"
  | "fetch"
  | "skill"
  | "task"
  | "image"
  | "other";

export function fileName(path: string): string {
  const normalized = path.replace(/\\/g, "/");
  return normalized.split("/").filter(Boolean).pop() || path;
}

/** Keep the last two path segments so a read row is readable without hiding context. */
export function displayPath(path: string): string {
  const normalized = path.replace(/\\/g, "/").trim();
  if (!normalized) return path;
  const parts = normalized.split("/").filter(Boolean);
  if (parts.length <= 2) return parts.join("/");
  return parts.slice(-2).join("/");
}

function inputRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null;
}

function clip(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max)}…` : value;
}

export function shellCommandSummary(
  command: string | undefined,
  maxLength = 72,
): string {
  const normalized = (command || "").replace(/\r\n?/g, "\n").trim();
  if (!normalized) return "命令";
  let value = normalized.split("\n")[0]?.trim() || "";

  // PowerShell's call operator often adds the absolute interpreter path.
  value = value.replace(
    /^&\s*(['"])([^'"]+)\1\s*/,
    (_match, _quote: string, executable: string) => `${fileName(executable)} `,
  );
  value = value.replace(
    /^&\s*([^\s'"]+)\s*/,
    (_match, executable: string) => `${fileName(executable)} `,
  );
  value = value.replace(/[A-Za-z]:[\\/][^\s'"`|;]+/g, (match) => displayPath(match));
  // Quotes are only needed when the full command is executed; the summary is
  // easier to scan without them. The complete command remains in the tooltip.
  value = value.replace(/["']/g, "");
  value = value.replace(/\s+/g, " ").trim();
  value = value.replace(/^python(?:\.exe)?\b/i, "python");
  value = value.replace(/^pwsh(?:\.exe)?\b/i, "pwsh");
  value = value.replace(/^powershell(?:\.exe)?\b/i, "powershell");

  if (/^python\s+-c\b/i.test(value)) {
    value = "python -c";
  } else if (/^python\s+-\s*<</i.test(value)) {
    value = "python 内联脚本";
  }

  return clip(value || "命令", maxLength);
}

export function toolCategory(item: BuildTimelineItem): ToolCategory {
  if (isImageTool(item)) return "image";
  const value = (item.name || "").toLowerCase();
  if (value.includes("skill")) return "skill";
  if (value.includes("write")) return "write";
  if (value.includes("edit") || value.includes("patch")) return "edit";
  if (value.includes("read")) return "read";
  if (value.includes("shell") || value.includes("bash") || value.includes("terminal"))
    return "shell";
  if (value.includes("grep") || value.includes("glob") || value.includes("search"))
    return "search";
  if (value.includes("fetch") || value.includes("browser") || value.includes("http"))
    return "fetch";
  if (value.includes("task") || value.includes("agent")) return "task";
  return "other";
}

const TOOL_CATEGORY_LABELS: Record<ToolCategory, string> = {
  write: "写入",
  edit: "编辑",
  read: "读取",
  shell: "运行",
  search: "搜索",
  fetch: "抓取",
  skill: "技能",
  task: "任务",
  image: "图片",
  other: "其他",
};

export function toolAction(item: BuildTimelineItem): string {
  const category = toolCategory(item);
  if (category === "skill") return "加载技能";
  if (category === "shell") return "运行";
  if (category === "read") return "读取";
  if (category === "write") return "写入";
  if (category === "edit") return "编辑";
  if (category === "search") return "搜索";
  if (category === "fetch") return "抓取";
  if (category === "task") return "子任务";
  if (category === "image") return "查看图片";
  return toolVerb(item.name);
}

export function toolSubject(item: BuildTimelineItem): string {
  if (item.change?.path) return item.change.path;
  const name = (item.name || "").toLowerCase();
  if (name.includes("execute")) return "Code Mode";
  const input = item.input;
  if (name.includes("skill")) {
    const record = inputRecord(input);
    const id = record?.id;
    if (typeof id === "string" && id.trim()) return id.trim();
  }
  if (recordHasValue(input)) {
    const record = inputRecord(input)!;
    const preferredKeys =
      name.includes("grep") || name.includes("glob") || name.includes("search")
        ? ["pattern", "query", "glob", "path", "url"]
        : name.includes("task") || name.includes("agent")
          ? ["description", "prompt", "path", "command"]
          : name.includes("read") || name.includes("write") || name.includes("edit")
            ? ["path", "filePath", "command", "url"]
            : name.includes("fetch")
              ? ["url", "path", "command"]
              : [
                  "command",
                  "url",
                  "filePath",
                  "path",
                  "pattern",
                  "query",
                  "glob",
                  "description",
                ];
    for (const key of preferredKeys) {
      const value = record[key];
      if (typeof value === "string" && value.trim()) return value.trim();
    }
  }
  if (typeof input === "string" && input.trim()) return input.trim();
  return item.name && !item.name.startsWith("call_") ? item.name : "工具调用";
}

function recordHasValue(value: unknown): boolean {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}

export function toolDisplaySubject(item: BuildTimelineItem): string {
  const category = toolCategory(item);
  const subject = toolSubject(item);

  if (category === "shell") {
    const description = inputRecord(item.input)?.description;
    if (typeof description === "string" && description.trim()) {
      return clip(description.trim(), 84);
    }
    return shellCommandSummary(subject);
  }
  if (category === "read" || category === "write" || category === "edit") {
    return displayPath(subject);
  }
  if (category === "fetch") {
    try {
      const url = new URL(subject);
      return `${url.host}${url.pathname === "/" ? "" : url.pathname}`;
    } catch {
      return subject;
    }
  }
  if (category === "task" || category === "other") return clip(subject, 90);
  return subject;
}

export function toolGroupSummary(items: BuildTimelineItem[]): string {
  const counts = new Map<ToolCategory, number>();
  for (const item of items) {
    const category = toolCategory(item);
    counts.set(category, (counts.get(category) || 0) + 1);
  }
  const order: ToolCategory[] = [
    "shell",
    "read",
    "search",
    "fetch",
    "skill",
    "task",
    "write",
    "edit",
    "image",
    "other",
  ];
  return order
    .filter((category) => counts.has(category))
    .map((category) => `${TOOL_CATEGORY_LABELS[category]} ${counts.get(category)}`)
    .join(" · ");
}

export function toolVerb(name: string | undefined): string {
  const value = (name || "").toLowerCase();
  if (!value || value.startsWith("call_")) return "工具";
  if (value.includes("execute")) return "执行";
  if (value.includes("shell") || value.includes("bash") || value.includes("terminal"))
    return "命令";
  if (value.includes("fetch") || value.includes("browser") || value.includes("http"))
    return "抓取";
  if (value.includes("read")) return "读取";
  if (value.includes("write")) return "写入";
  if (value.includes("edit") || value.includes("patch")) return "编辑";
  if (value.includes("grep") || value.includes("glob") || value.includes("search"))
    return "搜索";
  if (value.includes("dependency")) return "依赖";
  if (value.includes("skill")) return "技能";
  if (value.includes("task") || value.includes("agent")) return "任务";
  return name || "工具";
}

export function formatTimelineDuration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined || Number.isNaN(ms)) return "";
  if (ms < 1000) return `${Math.max(0, Math.round(ms))} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

export function formatElapsedSeconds(seconds: number | null | undefined): string {
  const total = Math.max(0, Math.round(Number(seconds || 0)));
  if (total < 60) return `${total} 秒`;
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return `${minutes} 分 ${rest} 秒`;
}
