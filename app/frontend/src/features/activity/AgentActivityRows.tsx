import { createContext, useContext, useState } from "react";
import {
  Brain,
  Check,
  CircleAlert,
  CircleSlash,
  FileText,
  Globe,
  Loader2,
  Pencil,
  Search,
  Terminal,
  Wrench,
  X,
} from "lucide-react";
import type { BuildMessages, BuildStatus, BuildTimelineItem } from "../../lib/api";
import {
  Trace,
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceDescription,
  TraceIcon,
  TraceLine,
  TraceTitle,
} from "../../components/ui/trace";
import {
  formatElapsedSeconds,
  formatTimelineDuration,
  groupBuildTimeline,
  toolSubject,
  toolVerb,
  type BuildTimelineEntry,
} from "../sites/buildTimelineModel";
import { formatTimelineValue, timelineTime } from "../sites/build";
import { stripAnsi } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { AgentMarkdown } from "./AgentMarkdown";

export interface AgentSourceRequest {
  title: string;
  code: string;
  language: "json" | "text";
}

/** Supplied by the timeline so one dialog serves every tool row. */
export const AgentSourceContext = createContext<(request: AgentSourceRequest) => void>(
  () => undefined,
);

function sourceLanguage(value: string): "json" | "text" {
  const trimmed = value.trim();
  const first = trimmed[0];
  if (first !== "{" && first !== "[") return "text";
  try {
    JSON.parse(trimmed);
    return "json";
  } catch {
    return "text";
  }
}

type ReasoningEntry = Extract<BuildTimelineEntry, { kind: "reasoning" }>;
type TextEntry = Extract<BuildTimelineEntry, { kind: "text" }>;
type ActivityEntry = Extract<BuildTimelineEntry, { kind: "activity" }>;

function toolIcon(name?: string) {
  const value = (name || "").toLowerCase();
  const props = { size: 15, strokeWidth: 1.75 } as const;
  if (value.includes("shell") || value.includes("bash") || value.includes("terminal")) {
    return <Terminal {...props} />;
  }
  if (value.includes("fetch") || value.includes("browser") || value.includes("http")) {
    return <Globe {...props} />;
  }
  if (value.includes("write") || value.includes("edit") || value.includes("patch")) {
    return <Pencil {...props} />;
  }
  if (value.includes("grep") || value.includes("glob") || value.includes("search")) {
    return <Search {...props} />;
  }
  if (value.includes("read") || value.includes("file")) return <FileText {...props} />;
  return <Wrench {...props} />;
}

function statusKind(
  status: string | undefined,
): "running" | "error" | "done" | "cancelled" {
  if (status === "running") return "running";
  if (status === "failed" || status === "error") return "error";
  if (status === "cancelled") return "cancelled";
  return "done";
}

export function AgentStatusIcon({ status }: { status: string | undefined }) {
  const kind = statusKind(status);
  if (kind === "running") {
    return <Loader2 className="animate-spin" size={14} aria-hidden="true" />;
  }
  if (kind === "error") {
    return <X size={14} aria-hidden="true" />;
  }
  if (kind === "cancelled") {
    return <CircleSlash size={14} aria-hidden="true" />;
  }
  return <Check size={14} aria-hidden="true" />;
}

function clipText(value: string, max: number): string {
  return value.length > max ? `${value.slice(0, max)}…` : value;
}

function traceStatus(
  status: string | undefined,
): "running" | "error" | "pending" | undefined {
  const kind = statusKind(status);
  if (kind === "running") return "running";
  if (kind === "error") return "error";
  if (kind === "cancelled") return "pending";
  return undefined;
}

function ToolDetail({ item }: { item: BuildTimelineItem }) {
  const openSource = useContext(AgentSourceContext);
  const input = formatTimelineValue(item.input);
  const output = item.output ? stripAnsi(item.output) : "";
  const running = item.status === "running";

  if (!input && !output) {
    return (
      <p className="text-[12px] leading-5 text-ink-3">
        {running
          ? "运行中，结束后可查看完整入参和输出。"
          : "这次调用没有记录入参或输出。"}
      </p>
    );
  }

  return (
    <div className="space-y-2">
      {input ? (
        <div>
          <div className="mb-1 flex items-center justify-between gap-2">
            <p className="text-[10px] font-semibold text-ink-3">入参</p>
            <Button
              size="sm"
              variant="ghost"
              className="h-6 px-1.5 text-[10px] text-accent max-sm:h-10"
              aria-label={`查看 ${item.name || "工具"} 入参源码`}
              onClick={() =>
                openSource({
                  title: "工具入参",
                  code: input,
                  language: sourceLanguage(input),
                })
              }
            >
              查看源码
            </Button>
          </div>
          <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded bg-surface-muted p-2 font-mono text-[11px] leading-5 text-ink-2">
            {input}
          </pre>
        </div>
      ) : null}
      {output ? (
        <div>
          <div className="mb-1 flex items-center justify-between gap-2">
            <p className="text-[10px] font-semibold text-ink-3">输出</p>
            <Button
              size="sm"
              variant="ghost"
              className="h-6 px-1.5 text-[10px] text-accent max-sm:h-10"
              aria-label={`查看 ${item.name || "工具"} 输出源码`}
              onClick={() =>
                openSource({
                  title: "工具输出",
                  code: output,
                  language: sourceLanguage(output),
                })
              }
            >
              查看源码
            </Button>
          </div>
          <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded bg-surface-muted p-2 font-mono text-[11px] leading-5 text-ink-2">
            {output}
          </pre>
        </div>
      ) : running ? (
        <p className="text-[12px] leading-5 text-ink-3">
          运行中，结束后可查看完整输出。
        </p>
      ) : null}
    </div>
  );
}

export function AgentToolRow({
  item,
  compact = false,
  expandAll = true,
}: {
  item: BuildTimelineItem;
  compact?: boolean;
  expandAll?: boolean;
}) {
  const failed = statusKind(item.status) === "error";
  const hasDetail = Boolean(formatTimelineValue(item.input) || item.output);
  const [open, setOpen] = useState(expandAll || failed);
  const subject = stripAnsi(toolSubject(item));
  const title = `${toolVerb(item.name)} ${subject}`.trim();

  const line = compact ? (
    <TraceLine status={traceStatus(item.status)}>
      <TraceIcon>{toolIcon(item.name)}</TraceIcon>
      <TraceTitle>{toolVerb(item.name)}</TraceTitle>
      <TraceTitle className="flex-1 text-ink-3" title={subject}>
        {subject}
      </TraceTitle>
      <TraceDescription>
        {formatTimelineDuration(item.duration_ms) || "—"}
      </TraceDescription>
      <TraceIcon>
        <AgentStatusIcon status={item.status} />
      </TraceIcon>
    </TraceLine>
  ) : (
    <TraceLine status={traceStatus(item.status)}>
      <TraceIcon>{toolIcon(item.name)}</TraceIcon>
      <TraceTitle title={title}>{title}</TraceTitle>
      <TraceDescription>
        {formatTimelineDuration(item.duration_ms) || "—"}
      </TraceDescription>
      <TraceIcon>
        <AgentStatusIcon status={item.status} />
      </TraceIcon>
    </TraceLine>
  );

  if (compact || !hasDetail) {
    return <div className="min-w-0">{line}</div>;
  }

  return (
    <TraceCollapsible open={open} onOpenChange={setOpen}>
      <TraceCollapsibleTrigger>{line}</TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        <ToolDetail item={item} />
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

export function AgentToolGroup({
  entry,
  defaultOpen = true,
  expandAll = true,
}: {
  entry: ActivityEntry;
  defaultOpen?: boolean;
  expandAll?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const tools = entry.items;
  const running = tools.some((item) => statusKind(item.status) === "running");
  const failed = tools.some((item) => statusKind(item.status) === "error");
  const duration = tools.reduce((total, item) => total + (item.duration_ms || 0), 0);
  const names = Array.from(new Set(tools.map((item) => toolVerb(item.name))));

  return (
    <TraceCollapsible open={open} onOpenChange={setOpen}>
      <TraceCollapsibleTrigger>
        <TraceLine status={running ? "running" : failed ? "error" : undefined}>
          <TraceIcon>
            {running ? (
              <Loader2 className="animate-spin" size={15} />
            ) : (
              <Wrench size={15} />
            )}
          </TraceIcon>
          <TraceTitle>工具活动</TraceTitle>
          <TraceDescription>
            {tools.length} 次 · {formatTimelineDuration(duration) || "—"}
          </TraceDescription>
          <TraceIcon>
            <AgentStatusIcon
              status={running ? "running" : failed ? "failed" : "completed"}
            />
          </TraceIcon>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        <p className="mb-1 text-[11px] text-ink-3">{names.join(" · ")}</p>
        <Trace>
          {tools.map((item, index) => (
            <AgentToolRow
              key={`${entry.id}:${index}`}
              item={item}
              expandAll={expandAll}
            />
          ))}
        </Trace>
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

export function AgentReasoningRow({
  entry,
  live = false,
  defaultOpen = true,
  compact = false,
}: {
  entry: ReasoningEntry;
  live?: boolean;
  defaultOpen?: boolean;
  compact?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen || live);
  const text = stripAnsi(entry.item.text ?? "");
  const visibleText = compact ? clipText(text, 600) : text;

  return (
    <TraceCollapsible open={open} onOpenChange={setOpen}>
      <TraceCollapsibleTrigger>
        <TraceLine status={live ? "running" : undefined}>
          <TraceIcon>
            {live ? (
              <Loader2 className="animate-spin" size={15} />
            ) : (
              <Brain size={15} />
            )}
          </TraceIcon>
          <TraceTitle>{live ? "正在思考" : "思考"}</TraceTitle>
          <TraceDescription>
            {compact
              ? `${text.length} 字`
              : timelineTime(entry.item) || `${text.length} 字`}
          </TraceDescription>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent className="whitespace-pre-wrap text-[13px] leading-5">
        {visibleText || "正在等待第一个词…"}
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

const PROMPT_KIND_LABEL: Record<string, string> = {
  build: "构建指令",
  repair: "修复指令",
  rebuild: "重写指令",
  continue: "补充指令",
};

export function AgentPromptRow({
  entry,
  defaultOpen = true,
  compact = false,
}: {
  entry: TextEntry;
  defaultOpen?: boolean;
  compact?: boolean;
}) {
  const item = entry.item;
  const [open, setOpen] = useState(defaultOpen);
  const label = item.label || PROMPT_KIND_LABEL[item.prompt_kind ?? ""] || "指令";
  const detail = stripAnsi(item.detail ?? "");
  const text = stripAnsi(item.text ?? "");

  return (
    <article
      aria-label={`${label}${timelineTime(item) ? ` · ${timelineTime(item)}` : ""}`}
      className="my-2 min-w-0 overflow-hidden rounded-panel border border-accent/25 bg-accent-soft/35"
    >
      <header className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-accent/15 px-3 py-2">
        <span className="rounded bg-accent/10 px-1.5 py-0.5 text-[11px] font-semibold text-accent">
          {label}
        </span>
        {timelineTime(item) ? (
          <span className="text-[11px] text-ink-3">{timelineTime(item)}</span>
        ) : null}
        <span className="ml-auto text-[11px] text-ink-3">{text.length} 字</span>
      </header>
      <div className="px-3 py-2">
        {item.unavailable ? (
          <p className="text-[12px] leading-5 text-ink-3">
            历史补充指令的正文未保留；当时只记录了长度和哈希。
          </p>
        ) : text ? (
          <div className="text-[13px] leading-6 text-ink">
            <AgentMarkdown text={text} compact={compact} />
          </div>
        ) : null}
        {!compact && detail ? (
          <TraceCollapsible open={open} onOpenChange={setOpen}>
            <TraceCollapsibleTrigger>
              <TraceLine>
                <TraceIcon>
                  <FileText size={15} aria-hidden="true" />
                </TraceIcon>
                <TraceTitle>{item.detail_label || "构建简报"}</TraceTitle>
                <TraceDescription>
                  {detail.length} 字{item.detail_truncated ? " · 已截断" : ""}
                </TraceDescription>
              </TraceLine>
            </TraceCollapsibleTrigger>
            <TraceCollapsibleContent>
              <div className="agent-markdown text-[13px] leading-6 text-ink-2">
                <AgentMarkdown text={detail} />
              </div>
            </TraceCollapsibleContent>
          </TraceCollapsible>
        ) : null}
      </div>
    </article>
  );
}

export function AgentTextRow({
  entry,
  live = false,
  defaultOpen = true,
  compact = false,
}: {
  entry: TextEntry;
  live?: boolean;
  defaultOpen?: boolean;
  compact?: boolean;
}) {
  if (entry.item.role === "user") {
    return <AgentPromptRow entry={entry} defaultOpen={defaultOpen} compact={compact} />;
  }
  return (
    <div className="px-1 py-1 text-[14px] leading-6 text-ink-2">
      <AgentMarkdown text={entry.item.text ?? ""} live={live} compact={compact} />
    </div>
  );
}

export function AgentStatusLine({
  build,
  entries,
}: {
  build: BuildStatus | null;
  entries: BuildTimelineEntry[];
}) {
  const tools = entries.flatMap((entry) =>
    entry.kind === "activity" ? entry.items : [],
  );
  const runningTool = tools.find((item) => statusKind(item.status) === "running");
  const pending =
    (build?.pending_permissions?.length ?? 0) +
    (build?.pending_dependencies?.length ?? 0);
  const elapsed = formatElapsedSeconds(
    build?.turn_elapsed_seconds ?? build?.elapsed_seconds,
  );
  const finished = build?.state === "FINISHED" || build?.state === "CANCELLED";

  if (finished) {
    const smoke = build?.validation?.candidate_smoke;
    const valid = smoke?.valid_products ?? 0;
    const failed = smoke?.failed_products ?? 0;
    const validationStatus = build?.validation?.status;
    const detail =
      valid || failed
        ? `验证 ${valid}/${valid + failed}`
        : validationStatus === "PASSED"
          ? "验证通过"
          : validationStatus === "FAILED"
            ? "验证失败"
            : validationStatus === "INCOMPLETE"
              ? "证据不完整"
              : "等待验证";
    const failedBuild = build?.outcome === "failed";
    return (
      <TraceLine status={failedBuild ? "error" : undefined}>
        <TraceIcon>
          {failedBuild ? <CircleAlert size={15} /> : <Check size={15} />}
        </TraceIcon>
        <TraceTitle>
          {failedBuild ? `构建结束 · 用时 ${elapsed}` : `已完成，用时 ${elapsed}`}
        </TraceTitle>
        <TraceDescription>{detail}</TraceDescription>
      </TraceLine>
    );
  }

  if (pending > 0) {
    return (
      <TraceLine status="pending">
        <TraceIcon>
          <CircleAlert size={15} />
        </TraceIcon>
        <TraceTitle>等待审批</TraceTitle>
        <TraceDescription>{elapsed}</TraceDescription>
      </TraceLine>
    );
  }

  if (runningTool) {
    return (
      <TraceLine status="running">
        <TraceIcon>
          <Loader2 className="animate-spin" size={14} />
        </TraceIcon>
        <TraceTitle>工具执行中 · {toolVerb(runningTool.name)}</TraceTitle>
        <TraceDescription>{elapsed}</TraceDescription>
      </TraceLine>
    );
  }

  const last = entries[entries.length - 1];
  return (
    <TraceLine status="running">
      <TraceIcon>
        <Loader2 className="animate-spin" size={14} />
      </TraceIcon>
      <TraceTitle>
        {last?.kind === "reasoning" ? "模型正在思考…" : "等待模型输出…"}
      </TraceTitle>
      <TraceDescription>{elapsed}</TraceDescription>
    </TraceLine>
  );
}

export function AgentActivityRows({
  build,
  messages,
  live = false,
  compact = false,
  expandAll = true,
  showStatus = true,
  emptyNote,
}: {
  build: BuildStatus | null;
  messages: BuildMessages | null;
  live?: boolean;
  compact?: boolean;
  expandAll?: boolean;
  showStatus?: boolean;
  emptyNote?: string;
}) {
  const entries = groupBuildTimeline(messages?.timeline ?? []);

  if (!entries.length) {
    return (
      <p className="py-6 text-center text-sm text-ink-3">
        {emptyNote ?? "这次构建没有可见的模型活动。"}
      </p>
    );
  }

  return (
    <Trace>
      {entries.map((entry, index) => {
        if (entry.kind === "reasoning") {
          return (
            <AgentReasoningRow
              key={`${entry.id}:${expandAll ? "open" : "closed"}`}
              entry={entry}
              live={live && !compact}
              defaultOpen={compact ? index === entries.length - 1 : expandAll}
              compact={compact}
            />
          );
        }
        if (entry.kind === "text") {
          if (!entry.item.text?.trim() && !entry.item.detail) return null;
          return (
            <AgentTextRow
              key={`${entry.id}:${expandAll ? "open" : "closed"}`}
              entry={entry}
              live={live && !compact}
              defaultOpen={expandAll}
              compact={compact}
            />
          );
        }
        if (compact) {
          return (
            <AgentToolRow
              key={entry.id}
              item={entry.items[entry.items.length - 1]!}
              compact
            />
          );
        }
        if (entry.items.length === 1) {
          const item = entry.items[0];
          return item ? (
            <AgentToolRow
              key={`${entry.id}:${expandAll ? "open" : "closed"}`}
              item={item}
              expandAll={expandAll}
            />
          ) : null;
        }
        return (
          <AgentToolGroup
            key={`${entry.id}:${expandAll ? "open" : "closed"}`}
            entry={entry}
            defaultOpen={expandAll}
            expandAll={expandAll}
          />
        );
      })}
      {!compact && showStatus ? (
        <AgentStatusLine build={build} entries={entries} />
      ) : null}
    </Trace>
  );
}
