import { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import {
  Brain,
  Check,
  ChevronDown,
  CircleAlert,
  CircleSlash,
  Code2,
  Copy,
  FileText,
  Globe,
  Loader2,
  Pencil,
  Search,
  Sparkles,
  Terminal,
  Wrench,
  X,
} from "lucide-react";
import type {
  BuildMessages,
  BuildStatus,
  BuildTimelineItem,
  ToolChange,
  ToolWrite,
} from "../../lib/api";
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
  fileName,
  formatElapsedSeconds,
  formatTimelineDuration,
  groupBuildTimeline,
  isEditDiffTool,
  isImageTool,
  isSmallChange,
  isWriteTool,
  toolAction,
  toolCategory,
  toolDisplaySubject,
  toolGroupSummary,
  toolSubject,
  toolVerb,
  type BuildTimelineEntry,
  type TimelineExpandMode,
} from "../sites/buildTimelineModel";
import { formatTimelineValue, timelineTime } from "../sites/build";
import { stripAnsi } from "../../lib/format";
import { cn } from "../../lib/cn";
import { Button } from "../../components/ui/Button";
import { AgentMarkdown } from "./AgentMarkdown";
import { AgentCodeBlock } from "./AgentCodeBlock";
import { AgentImageRow } from "./AgentImageRow";
import { BuildVisualEvidence } from "./BuildVisualEvidence";
import {
  CodeTokens,
  languageFromPath,
  useHighlightedCode,
  type CodeHighlight,
} from "./agentCode";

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
  if (value.includes("skill")) {
    return <Sparkles {...props} />;
  }
  if (value.includes("execute")) {
    return <Code2 {...props} />;
  }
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

function summaryLine(value: string, max = 90): string {
  const line = value
    .split(/\r?\n/)
    .map((part) => part.trim())
    .find(Boolean);
  return clipText(line || "", max);
}

const HOVER_PEEK_DELAY_MS = 160;

/**
 * Opens a collapsed row while the pointer is over it, then restores the user's
 * pinned state on leave. A short delay prevents accidental previews while the
 * pointer crosses the timeline; a click during the preview pins it open.
 */
function useHoverPeek(
  open: boolean,
  setOpen: (value: boolean) => void,
  enabled: boolean,
) {
  const [peek, setPeek] = useState(false);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const expanded = open || (enabled && peek);

  function clearTimer() {
    if (timerRef.current !== null) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
  }

  useEffect(
    () => () => {
      if (timerRef.current !== null) clearTimeout(timerRef.current);
    },
    [],
  );

  function onOpenChange(next: boolean) {
    clearTimer();
    if (!enabled) {
      setOpen(next);
      return;
    }
    if (next) {
      setOpen(true);
      return;
    }
    if (open) {
      setOpen(false);
      setPeek(false);
      return;
    }
    // The click landed while the pointer preview was open; turn it into a
    // pinned expansion instead of closing the transient preview.
    setOpen(true);
  }

  function onMouseEnter() {
    if (!enabled || open || timerRef.current !== null) return;
    timerRef.current = setTimeout(() => {
      timerRef.current = null;
      setPeek(true);
    }, HOVER_PEEK_DELAY_MS);
  }

  function onMouseLeave() {
    clearTimer();
    setPeek(false);
  }

  return {
    expanded,
    onOpenChange,
    hoverProps: enabled
      ? {
          onMouseEnter,
          onMouseLeave,
        }
      : undefined,
  };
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

function shellCommandLanguage(command: string): string {
  return /\bpython(?:\.exe)?\b[\s\S]*?(?:\s-c\b|\s-\s*<<)/i.test(command)
    ? "python"
    : "shellscript";
}

function shellCommandLabel(command: string): string {
  return shellCommandLanguage(command) === "python" ? "python 脚本" : "命令";
}

function ToolDetail({ item }: { item: BuildTimelineItem }) {
  const openSource = useContext(AgentSourceContext);
  const input = formatTimelineValue(item.input);
  const output = item.output ? stripAnsi(item.output) : "";
  const running = item.status === "running";
  const shell = toolCategory(item) === "shell";
  const command = shell ? stripAnsi(toolSubject(item)) : "";
  const commandLabel = command ? shellCommandLabel(command) : "";
  const commandLanguage = command ? shellCommandLanguage(command) : null;

  if (!command && !input && !output) {
    return (
      <p className="text-[12px] leading-5 text-ink-3">
        {running
          ? "运行中，结束后可查看完整命令和输出。"
          : "这次调用没有记录命令或输出。"}
      </p>
    );
  }

  return (
    <div className="space-y-2">
      {command ? (
        <AgentCodeBlock
          code={command}
          language={commandLanguage}
          fileName={commandLabel}
          ariaLabel={`${commandLabel}，共 ${command.split("\n").length} 行`}
        />
      ) : input ? (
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

function diffLineTokens(
  hunk: ToolChange["hunks"][number],
  oldHighlight: CodeHighlight | null,
  newHighlight: CodeHighlight | null,
) {
  let oldIndex = 0;
  let newIndex = 0;
  return hunk.lines.map((line) => {
    const tokens =
      line.type === "remove"
        ? oldHighlight?.tokens[oldIndex]
        : newHighlight?.tokens[newIndex];
    if (line.type !== "add") oldIndex += 1;
    if (line.type !== "remove") newIndex += 1;
    return tokens;
  });
}

function AgentDiffHunk({
  hunk,
  language,
}: {
  hunk: ToolChange["hunks"][number];
  language: string | null;
}) {
  const oldLines = hunk.lines.filter((line) => line.type !== "add");
  const newLines = hunk.lines.filter((line) => line.type !== "remove");
  const oldHighlight = useHighlightedCode(
    language ? oldLines.map((line) => line.text).join("\n") : "",
    language,
  );
  const newHighlight = useHighlightedCode(
    language ? newLines.map((line) => line.text).join("\n") : "",
    language,
  );
  const lineTokens = diffLineTokens(hunk, oldHighlight, newHighlight);

  return (
    <div className="min-w-max">
      <div className="border-b border-line bg-surface px-2 py-0.5 text-[10px] text-ink-3">
        {hunk.header}
      </div>
      {hunk.lines.map((line, lineIndex) => {
        const prefix = line.type === "add" ? "+" : line.type === "remove" ? "−" : " ";
        const tone =
          line.type === "add"
            ? "bg-success-soft/70"
            : line.type === "remove"
              ? "bg-danger-soft/70"
              : "";
        const tokens = lineTokens[lineIndex];
        return (
          <div
            key={`${line.old_line}:${line.new_line}:${lineIndex}`}
            className={`grid grid-cols-[minmax(1.5rem,max-content)_1.25rem_auto] items-start ${tone}`}
          >
            <span
              aria-hidden="true"
              className="select-none pl-1 pr-1 text-right text-[10px] text-ink-3/70"
            >
              {line.type === "remove" ? line.old_line : line.new_line}
            </span>
            <span aria-hidden="true" className="select-none text-center text-ink-3">
              {prefix}
            </span>
            <span className="whitespace-pre pr-2">
              <span className="sr-only">
                {line.type === "add"
                  ? "新增行："
                  : line.type === "remove"
                    ? "删除行："
                    : "上下文："}
              </span>
              <CodeTokens tokens={tokens} fallback={line.text} />
            </span>
          </div>
        );
      })}
    </div>
  );
}

export function AgentDiff({ change }: { change: ToolChange }) {
  const name = fileName(change.path);
  const language = languageFromPath(change.path);

  return (
    <div
      role="group"
      aria-label={`${name} 的变更，新增 ${change.additions} 行，删除 ${change.deletions} 行`}
      className="min-w-0 overflow-hidden rounded-control border border-line bg-surface-muted/50"
    >
      <div className="flex min-w-0 items-center justify-between gap-2 border-b border-line px-2 py-1">
        <span
          className="min-w-0 truncate font-mono text-[10px] text-ink-3"
          title={change.path}
        >
          {change.path}
        </span>
        <div className="flex shrink-0 items-center gap-2">
          {language ? (
            <span className="rounded bg-surface px-1.5 py-0.5 text-[9px] uppercase tracking-wide text-ink-3">
              {language}
            </span>
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            className="h-6 shrink-0 px-1.5 text-[10px] text-accent max-sm:h-10"
            aria-label={`复制 ${name} 的完整路径`}
            onClick={() => void navigator.clipboard.writeText(change.path)}
          >
            <Copy size={12} aria-hidden="true" />
            复制路径
          </Button>
        </div>
      </div>

      <div className="max-h-80 overflow-auto font-mono text-[11px] leading-5">
        {change.hunks.length ? (
          change.hunks.map((hunk, hunkIndex) => (
            <AgentDiffHunk
              key={`${hunk.header}:${hunkIndex}`}
              hunk={hunk}
              language={language}
            />
          ))
        ) : (
          <p className="px-2 py-2 text-[12px] text-ink-3">
            {change.truncated
              ? "diff 已截断，仅保留新增和删除计数。"
              : "这次编辑没有行级变更。"}
          </p>
        )}
      </div>

      {change.truncated && change.hunks.length ? (
        <p className="border-t border-line px-2 py-1 text-[10px] text-ink-3">
          diff 已截断，仅显示前 {change.hunks.length} 个
          hunk；新增和删除计数仍为完整值。
        </p>
      ) : null}
    </div>
  );
}

export function AgentChangeRow({
  item,
  defaultOpen = true,
}: {
  item: BuildTimelineItem;
  defaultOpen?: boolean;
}) {
  const change = item.change;
  const failed = statusKind(item.status) === "error";
  const [open, setOpen] = useState(defaultOpen || failed);
  const subject = stripAnsi(change?.path || toolSubject(item));
  const name = fileName(subject);
  const verb = isEditDiffTool(item.name) ? "编辑" : toolVerb(item.name);

  return (
    <TraceCollapsible open={open} onOpenChange={setOpen}>
      <TraceCollapsibleTrigger>
        <TraceLine status={traceStatus(item.status)}>
          <TraceIcon>{toolIcon(item.name)}</TraceIcon>
          <TraceTitle className="shrink-0">{verb}</TraceTitle>
          <TraceTitle className="flex-1 text-ink-3" title={subject}>
            {name}
          </TraceTitle>
          {change ? (
            <TraceDescription className="flex items-center gap-1">
              <span className="text-success">+{change.additions}</span>
              <span className="text-danger">−{change.deletions}</span>
            </TraceDescription>
          ) : (
            <TraceDescription>未记录</TraceDescription>
          )}
          <TraceDescription>
            {formatTimelineDuration(item.duration_ms) || "—"}
          </TraceDescription>
          <TraceIcon>
            <AgentStatusIcon status={item.status} />
          </TraceIcon>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        {change ? (
          <AgentDiff change={change} />
        ) : (
          <div className="space-y-2">
            <p className="text-[12px] leading-5 text-ink-3">
              历史构建未记录编辑内容，仅保留字符数和工具输出。
            </p>
            <ToolDetail item={item} />
          </div>
        )}
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

export function AgentWriteView({ write }: { write: ToolWrite }) {
  return (
    <AgentCodeBlock
      code={write.content}
      language={languageFromPath(write.path)}
      fileName={write.path}
      lineCount={write.line_count}
      additions={write.line_count}
      deletions={0}
      truncated={write.truncated}
      ariaLabel={`${fileName(write.path)} 写入代码，共 ${write.line_count} 行`}
    />
  );
}

export function AgentWriteRow({
  item,
  defaultOpen = false,
}: {
  item: BuildTimelineItem;
  defaultOpen?: boolean;
}) {
  const write = item.write;
  const failed = statusKind(item.status) === "error";
  const [open, setOpen] = useState(defaultOpen || failed);
  const subject = stripAnsi(write?.path || toolSubject(item));
  const name = fileName(subject);

  return (
    <TraceCollapsible open={open} onOpenChange={setOpen}>
      <TraceCollapsibleTrigger>
        <TraceLine status={traceStatus(item.status)}>
          <TraceIcon>{toolIcon(item.name)}</TraceIcon>
          <TraceTitle className="shrink-0">写入</TraceTitle>
          <TraceTitle className="flex-1 text-ink-3" title={subject}>
            {name}
          </TraceTitle>
          <TraceDescription>
            {write ? (write.omitted ? "已省略" : `${write.line_count} 行`) : "未记录"}
          </TraceDescription>
          <TraceDescription>
            {formatTimelineDuration(item.duration_ms) || "—"}
          </TraceDescription>
          <TraceIcon>
            <AgentStatusIcon status={item.status} />
          </TraceIcon>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        {write && !write.omitted ? (
          <AgentWriteView write={write} />
        ) : (
          <div className="space-y-2">
            <p className="text-[12px] leading-5 text-ink-3">
              {write?.omitted
                ? "写入内容已省略（时间线预算）；工具输出和字符数仍保留。"
                : "写入内容未记录，仅保留字符数和工具输出。"}
            </p>
            <ToolDetail item={item} />
          </div>
        )}
      </TraceCollapsibleContent>
    </TraceCollapsible>
  );
}

export function AgentToolRow({
  item,
  compact = false,
  defaultOpen = true,
  hoverPeek = false,
}: {
  item: BuildTimelineItem;
  compact?: boolean;
  defaultOpen?: boolean;
  hoverPeek?: boolean;
}) {
  const failed = statusKind(item.status) === "error";
  const hasDetail = Boolean(formatTimelineValue(item.input) || item.output);
  const [open, setOpen] = useState(defaultOpen || failed);
  const peek = useHoverPeek(open, setOpen, hoverPeek && hasDetail && !compact);
  const action = toolAction(item);
  const subject = stripAnsi(toolDisplaySubject(item));
  const fullSubject = stripAnsi(toolSubject(item));

  const line = (
    <TraceLine status={traceStatus(item.status)}>
      <TraceIcon>{toolIcon(item.name)}</TraceIcon>
      <TraceTitle className="shrink-0">{action}</TraceTitle>
      <TraceTitle className="flex-1 text-ink-3" title={fullSubject || subject}>
        {subject}
      </TraceTitle>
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
    <TraceCollapsible
      open={peek.expanded}
      onOpenChange={peek.onOpenChange}
      {...peek.hoverProps}
    >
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
  childDefaultOpen = true,
  rowLimit,
  hoverPeek = false,
  rowHoverPeek = false,
}: {
  entry: ActivityEntry;
  defaultOpen?: boolean;
  childDefaultOpen?: boolean;
  rowLimit?: number;
  hoverPeek?: boolean;
  rowHoverPeek?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const [showAllRows, setShowAllRows] = useState(false);
  const peek = useHoverPeek(open, setOpen, hoverPeek);
  const tools = entry.items;
  const running = tools.some((item) => statusKind(item.status) === "running");
  const failed = tools.some((item) => statusKind(item.status) === "error");
  const duration = tools.reduce((total, item) => total + (item.duration_ms || 0), 0);
  const summary = toolGroupSummary(tools) || "工具调用";
  const names = Array.from(new Set(tools.map((item) => toolAction(item))));
  const limit = rowLimit && rowLimit > 0 ? rowLimit : tools.length;
  const visibleTools = tools
    .map((item, index) => ({ item, index }))
    .filter(({ item, index }) => {
      if (showAllRows || !rowLimit) return true;
      if (index < limit) return true;
      return (
        statusKind(item.status) === "running" || statusKind(item.status) === "error"
      );
    });
  const hiddenCount = tools.length - visibleTools.length;

  return (
    <TraceCollapsible
      open={peek.expanded}
      onOpenChange={peek.onOpenChange}
      {...peek.hoverProps}
    >
      <TraceCollapsibleTrigger>
        <TraceLine status={running ? "running" : failed ? "error" : undefined}>
          <TraceIcon>
            {running ? (
              <Loader2 className="animate-spin" size={15} />
            ) : (
              <Wrench size={15} />
            )}
          </TraceIcon>
          <TraceTitle className="shrink-0">工具活动</TraceTitle>
          <TraceTitle className="flex-1 text-ink-3" title={names.join(" · ")}>
            {summary}
          </TraceTitle>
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
        <Trace>
          {visibleTools.map(({ item, index }) => (
            <AgentToolRow
              key={`${entry.id}:${index}`}
              item={item}
              defaultOpen={childDefaultOpen}
              hoverPeek={rowHoverPeek}
            />
          ))}
          {hiddenCount > 0 ? (
            <Button
              size="sm"
              variant="ghost"
              className="h-7 w-fit px-2 text-[11px] text-accent"
              onClick={() => setShowAllRows(true)}
            >
              显示其余 {hiddenCount} 次调用
            </Button>
          ) : null}
          {showAllRows && tools.length > limit ? (
            <Button
              size="sm"
              variant="ghost"
              className="h-7 w-fit px-2 text-[11px] text-ink-3"
              onClick={() => setShowAllRows(false)}
            >
              收起其余调用
            </Button>
          ) : null}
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
  hoverPeek = false,
}: {
  entry: ReasoningEntry;
  live?: boolean;
  defaultOpen?: boolean;
  compact?: boolean;
  hoverPeek?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const text = stripAnsi(entry.item.text ?? "");
  const visibleText = compact ? clipText(text, 600) : text;
  const preview = summaryLine(text);
  const peek = useHoverPeek(open, setOpen, hoverPeek && Boolean(text));

  return (
    <TraceCollapsible
      open={peek.expanded}
      onOpenChange={peek.onOpenChange}
      {...peek.hoverProps}
    >
      <TraceCollapsibleTrigger>
        <TraceLine status={live ? "running" : undefined}>
          <TraceIcon>
            {live ? (
              <Loader2 className="animate-spin" size={15} />
            ) : (
              <Brain size={15} />
            )}
          </TraceIcon>
          <TraceTitle className="shrink-0">{live ? "正在思考" : "思考"}</TraceTitle>
          {!peek.expanded ? (
            <TraceTitle className="flex-1 text-ink-3" title={clipText(text, 500)}>
              {preview || "等待第一个词…"}
            </TraceTitle>
          ) : null}
          <TraceDescription>
            {compact
              ? `${text.length} 字`
              : timelineTime(entry.item) || `${text.length} 字`}
          </TraceDescription>
        </TraceLine>
      </TraceCollapsibleTrigger>
      <TraceCollapsibleContent>
        {visibleText ? (
          <div className="agent-markdown max-h-[360px] overflow-auto text-[13px] leading-5 text-ink-3">
            <AgentMarkdown text={visibleText} live={live} />
          </div>
        ) : (
          <p className="text-[13px] leading-5 text-ink-3">正在等待第一个词…</p>
        )}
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
  const contentId = useId();
  const [open, setOpen] = useState(false);
  const [detailOpen, setDetailOpen] = useState(false);
  const previousDefaultOpen = useRef(defaultOpen);
  const label = item.label || PROMPT_KIND_LABEL[item.prompt_kind ?? ""] || "指令";
  const detail = stripAnsi(item.detail ?? "");
  const text = stripAnsi(item.text ?? "");

  useEffect(() => {
    if (previousDefaultOpen.current === defaultOpen) return;
    previousDefaultOpen.current = defaultOpen;
    setOpen(defaultOpen);
    setDetailOpen(defaultOpen);
  }, [defaultOpen]);

  if (compact) {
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
              <AgentMarkdown text={text} compact />
            </div>
          ) : null}
        </div>
      </article>
    );
  }

  return (
    <article
      aria-label={`${label}${timelineTime(item) ? ` · ${timelineTime(item)}` : ""}`}
      className="my-2 min-w-0 overflow-hidden rounded-panel border border-accent/25 bg-accent-soft/35"
    >
      <button
        type="button"
        className={cn(
          "flex w-full flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 text-left transition-colors hover:bg-accent/5 focus-visible:ring-2 focus-visible:ring-focus/40 focus-visible:outline-none",
          open && "border-b border-accent/15",
        )}
        aria-expanded={open}
        aria-controls={contentId}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="rounded bg-accent/10 px-1.5 py-0.5 text-[11px] font-semibold text-accent">
          {label}
        </span>
        {timelineTime(item) ? (
          <span className="text-[11px] text-ink-3">{timelineTime(item)}</span>
        ) : null}
        <span className="ml-auto text-[11px] text-ink-3">{text.length} 字</span>
        <ChevronDown
          className={cn(
            "shrink-0 text-ink-3 transition-transform",
            open && "rotate-180",
          )}
          size={14}
          aria-hidden="true"
        />
      </button>
      {open ? (
        <div id={contentId} className="px-3 py-2">
          {item.unavailable ? (
            <p className="text-[12px] leading-5 text-ink-3">
              历史补充指令的正文未保留；当时只记录了长度和哈希。
            </p>
          ) : text ? (
            <div className="text-[13px] leading-6 text-ink">
              <AgentMarkdown text={text} />
            </div>
          ) : null}
          {detail ? (
            <TraceCollapsible open={detailOpen} onOpenChange={setDetailOpen}>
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
      ) : (
        <div id={contentId} hidden />
      )}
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
        <TraceTitle>工具执行中 · {toolAction(runningTool)}</TraceTitle>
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
  expandMode,
  showStatus = true,
  emptyNote,
}: {
  build: BuildStatus | null;
  messages: BuildMessages | null;
  live?: boolean;
  compact?: boolean;
  expandAll?: boolean;
  expandMode?: TimelineExpandMode;
  showStatus?: boolean;
  emptyNote?: string;
}) {
  const mode: TimelineExpandMode = expandMode ?? (expandAll ? "all" : "none");
  const entries = groupBuildTimeline(messages?.timeline ?? []);
  let lastReasoningIndex = -1;
  entries.forEach((entry, index) => {
    if (entry.kind === "reasoning") lastReasoningIndex = index;
  });

  function defaultOpenFor(entry: BuildTimelineEntry, index: number): boolean {
    if (mode === "all") return true;
    if (mode === "none") return false;
    if (mode === "compact") {
      if (entry.kind === "reasoning" || entry.kind === "text") return false;
      const running = entry.items.some((item) => statusKind(item.status) === "running");
      const failed = entry.items.some((item) => statusKind(item.status) === "error");
      if (running || failed) return true;
      return Boolean(entry.items.length === 1 && isImageTool(entry.items[0]!));
    }
    if (entry.kind === "reasoning") return index === lastReasoningIndex;
    if (entry.kind === "text") {
      if (entry.item.role !== "user") return true;
      return false;
    }
    const running = entry.items.some((item) => statusKind(item.status) === "running");
    const failed = entry.items.some((item) => statusKind(item.status) === "error");
    if (running || failed) return true;
    if (entry.items.length === 1) {
      const item = entry.items[0];
      if (item && isImageTool(item)) return true;
      if (item && isWriteTool(item.name)) {
        return Boolean(
          item.write &&
          !item.write.truncated &&
          !item.write.omitted &&
          item.write.content.length <= 1200,
        );
      }
      return Boolean(item && isEditDiffTool(item.name) && isSmallChange(item.change));
    }
    return false;
  }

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
              key={`${entry.id}:${mode}`}
              entry={entry}
              live={live && !compact && index === lastReasoningIndex}
              defaultOpen={
                compact ? index === entries.length - 1 : defaultOpenFor(entry, index)
              }
              compact={compact}
              hoverPeek={!compact && (mode === "smart" || mode === "compact")}
            />
          );
        }
        if (entry.kind === "text") {
          if (!entry.item.text?.trim() && !entry.item.detail) return null;
          return (
            <AgentTextRow
              key={entry.item.role === "user" ? entry.id : `${entry.id}:${mode}`}
              entry={entry}
              live={live && !compact}
              defaultOpen={defaultOpenFor(entry, index)}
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
        const running = entry.items.some(
          (item) => statusKind(item.status) === "running",
        );
        const failed = entry.items.some((item) => statusKind(item.status) === "error");
        if (entry.items.length === 1) {
          const item = entry.items[0];
          if (!item) return null;
          if (isImageTool(item)) {
            return (
              <AgentImageRow
                key={`${entry.id}:${mode}`}
                item={item}
                defaultOpen={defaultOpenFor(entry, index)}
              />
            );
          }
          if (isWriteTool(item.name)) {
            return (
              <AgentWriteRow
                key={`${entry.id}:${mode}`}
                item={item}
                defaultOpen={defaultOpenFor(entry, index)}
              />
            );
          }
          if (isEditDiffTool(item.name)) {
            return (
              <AgentChangeRow
                key={`${entry.id}:${mode}`}
                item={item}
                defaultOpen={defaultOpenFor(entry, index)}
              />
            );
          }
          return (
            <AgentToolRow
              key={`${entry.id}:${mode}`}
              item={item}
              defaultOpen={defaultOpenFor(entry, index)}
              hoverPeek={
                (mode === "smart" || mode === "compact") && !running && !failed
              }
            />
          );
        }
        return (
          <AgentToolGroup
            key={`${entry.id}:${mode}`}
            entry={entry}
            defaultOpen={defaultOpenFor(entry, index)}
            childDefaultOpen={mode === "all"}
            rowLimit={mode === "smart" || mode === "compact" ? 8 : undefined}
            hoverPeek={mode === "smart" || mode === "compact"}
            rowHoverPeek={mode === "smart" || mode === "compact"}
          />
        );
      })}
      {!compact && messages?.visual_evidence ? (
        <BuildVisualEvidence evidence={messages.visual_evidence} />
      ) : null}
      {!compact && showStatus ? (
        <AgentStatusLine build={build} entries={entries} />
      ) : null}
    </Trace>
  );
}
