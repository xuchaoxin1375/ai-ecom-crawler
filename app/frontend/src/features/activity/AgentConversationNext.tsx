import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Timer } from "lucide-react";
import type { BuildMessages, BuildStatus, BuildTimelineItem } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import {
  AgentActivityRows,
  AgentSourceContext,
  type AgentSourceRequest,
} from "./AgentActivityRows";
import { AgentComposerForm, type AgentComposerProps } from "./AgentComposer";
import { AgentFocusButton } from "./AgentFocusButton";
import { AgentSourceDialog } from "./AgentSourceDialog";
import { preloadAgentCode } from "./agentCode";
import { BuildVisualEvidence } from "./BuildVisualEvidence";
import { TimelineJumpButton } from "./TimelineJumpButton";
import { useAgentElapsed } from "./useAgentElapsed";
import { formatElapsedSeconds } from "../sites/buildTimelineModel";
import { timelineTime } from "../sites/build";
import { cn } from "../../lib/cn";
import type { TimelineDetailLevel } from "../sites/buildTimelineModel";

const DETAIL_LEVELS: Array<{
  value: TimelineDetailLevel;
  label: string;
  title: string;
}> = [
  { value: "compact", label: "精简", title: "只保留关键动作和工具汇总" },
  { value: "smart", label: "标准", title: "关键动作展开，过程工具按需查看" },
  { value: "all", label: "详细", title: "展开全部工具、思考和细节" },
];

interface Turn {
  id: string;
  index: number;
  prompt?: BuildTimelineItem;
  items: BuildTimelineItem[];
}

function splitTurns(timeline: BuildTimelineItem[]): Turn[] {
  const turns: Turn[] = [];
  for (const item of timeline) {
    const isInstruction = item.kind === "text" && item.role === "user";
    // Automatic repair prompts are host follow-ups inside the current turn;
    // only the initial repair build starts a turn with a repair prompt.
    const startsTurn =
      isInstruction && (item.prompt_kind !== "repair" || turns.length === 0);
    if (startsTurn) {
      turns.push({
        id: `turn-${turns.length + 1}:${item.created_at ?? ""}`,
        index: turns.length + 1,
        prompt: item,
        items: [item],
      });
      continue;
    }
    if (!turns.length) {
      turns.push({ id: "turn-0", index: 0, items: [] });
    }
    turns[turns.length - 1]!.items.push(item);
  }
  return turns;
}

function turnHasFailure(turn: Turn): boolean {
  return turn.items.some(
    (item) =>
      item.kind === "tool" && (item.status === "failed" || item.status === "error"),
  );
}

export interface AgentConversationNextProps {
  build: BuildStatus | null;
  messages: BuildMessages | null;
  live: boolean;
  connected?: boolean;
  streamError?: string;
  ended?: boolean;
  autoFollow?: boolean;
  heading?: string;
  composer?: AgentComposerProps;
  versionSwitch?: ReactNode;
  focus?: boolean;
  onToggleFocus?: () => void;
}

/**
 * Default conversation layout.
 *
 * Keeps the same build data and Trace rows as the classic timeline, but groups
 * events by instruction/turn and keeps the composer at the bottom of a
 * viewport-bounded panel. The classic implementation remains available from the
 * header switch.
 */
export function AgentConversationNext({
  build,
  messages,
  live,
  connected = false,
  streamError = "",
  ended = false,
  autoFollow = false,
  heading = "Agent 对话",
  composer,
  versionSwitch,
  focus = false,
  onToggleFocus,
}: AgentConversationNextProps) {
  const sectionRef = useRef<HTMLElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [follow, setFollow] = useState(autoFollow);
  const [detailLevel, setDetailLevel] = useState<TimelineDetailLevel>("smart");
  const [source, setSource] = useState<AgentSourceRequest | null>(null);
  const elapsed = useAgentElapsed(build);
  const finished = ended || build?.state === "FINISHED" || build?.state === "CANCELLED";
  const turns = useMemo(
    () => splitTurns(messages?.timeline ?? []),
    [messages?.timeline],
  );

  useEffect(() => {
    const element = scrollRef.current;
    if (!element || !follow) return;
    element.scrollTop = element.scrollHeight;
  }, [messages?.timeline, follow]);

  useEffect(() => {
    if (!focus) return;
    const element = sectionRef.current;
    if (element && typeof element.scrollIntoView === "function") {
      element.scrollIntoView({ block: "start", behavior: "auto" });
    }
  }, [focus]);

  useEffect(() => {
    if (!live || finished) return;
    const timer = window.setTimeout(() => preloadAgentCode(), 0);
    return () => window.clearTimeout(timer);
  }, [live, finished]);

  function handleScroll() {
    const element = scrollRef.current;
    if (!element) return;
    setFollow(element.scrollHeight - element.scrollTop - element.clientHeight < 48);
  }

  function scrollToLatest() {
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
    setFollow(true);
  }

  return (
    <section
      ref={sectionRef}
      className={cn(
        "flex min-w-0 flex-col rounded-panel border border-line bg-surface",
        focus
          ? "h-[calc(100dvh-3.5rem)] min-h-[320px] scroll-mt-14 -mb-6 lg:-mb-8"
          : "h-[calc(100dvh-2rem)] min-h-[520px]",
      )}
    >
      <div className="sticky top-14 z-20 flex flex-wrap items-start justify-between gap-3 rounded-t-panel border-b border-line bg-surface px-4 py-3 sm:px-5 sm:py-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[17px] font-semibold leading-6 text-ink">{heading}</h2>
            {focus && build?.site_key ? (
              <span
                className="hidden max-w-[240px] truncate font-mono text-[11px] text-ink-3 sm:inline"
                title={build.site_key}
              >
                {build.site_key}
              </span>
            ) : null}
            {live ? (
              <Badge tone={connected ? "info" : "warning"} dot>
                {connected ? "实时" : ended ? "已结束" : "轮询回退"}
              </Badge>
            ) : (
              <Badge tone="neutral" dot={false}>
                {build?.state === "CANCELLED" ? "已取消" : "已结束"}
              </Badge>
            )}
            {elapsed !== null ? (
              <span
                className="inline-flex items-center gap-1 text-xs tabular-nums text-ink-3"
                title="从构建开始累计的 Agent 工作时间"
              >
                <Timer size={13} aria-hidden="true" />
                累计 {formatElapsedSeconds(elapsed)}
              </span>
            ) : null}
          </div>
          <p
            className={cn(
              "mt-0.5 text-xs leading-5 text-ink-3",
              focus && "hidden sm:block",
            )}
          >
            {focus
              ? "专注模式：时间线按视口高度展开，按 Esc 或右侧按钮退出。"
              : "按轮次分组，可切换精简／标准／详细显示；输入框固定在底部。切换到经典版不会丢失构建数据。"}
          </p>
        </div>
        <div className="flex shrink-0 flex-wrap items-center justify-end gap-1">
          {versionSwitch}
          {onToggleFocus ? (
            <AgentFocusButton focus={focus} onToggle={onToggleFocus} />
          ) : null}
          <div
            role="group"
            aria-label="时间线详细等级"
            className="inline-flex h-10 items-center rounded-control border border-line-strong bg-surface p-0.5 lg:h-8"
          >
            {DETAIL_LEVELS.map((option) => {
              const active = detailLevel === option.value;
              return (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={active}
                  title={option.title}
                  onClick={() => setDetailLevel(option.value)}
                  className={cn(
                    "h-full rounded-[3px] px-2.5 text-xs font-medium transition-colors",
                    active
                      ? "bg-accent-soft text-accent"
                      : "text-ink-3 hover:bg-surface-muted hover:text-ink",
                  )}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div className="relative min-h-0 flex-1">
        <div
          ref={scrollRef}
          className="absolute inset-0 overflow-y-auto"
          role="log"
          aria-label="Agent 对话"
          onScroll={handleScroll}
        >
          <div className={cn(focus && "mx-auto w-full max-w-[1200px]")}>
            {!turns.length ? (
              <p className="px-4 py-10 text-center text-sm text-ink-3">
                {build?.state === "QUEUED"
                  ? "排队中的构建尚未创建会话；开始后会显示第一轮指令和模型活动。"
                  : "这次构建还没有可见对话。"}
              </p>
            ) : null}
            {turns.map((turn, turnIndex) => {
              const current = live && turnIndex === turns.length - 1;
              const failed = turnHasFailure(turn);
              const status = current
                ? "进行中"
                : build?.state === "CANCELLED"
                  ? "已取消"
                  : failed
                    ? "有失败"
                    : "已结束";
              const turnMessages: BuildMessages | null = messages
                ? {
                    ...messages,
                    timeline: turn.items,
                    timeline_truncated: false,
                    visual_evidence: null,
                  }
                : null;
              return (
                <section
                  key={turn.id}
                  aria-label={`第 ${turn.index} 轮${
                    turn.prompt?.label ? ` · ${turn.prompt.label}` : ""
                  }`}
                  className="border-b border-line last:border-b-0"
                >
                  <header className="sticky top-0 z-10 flex flex-wrap items-center gap-2 border-b border-line bg-surface/95 px-4 py-2 backdrop-blur sm:px-5">
                    <span className="font-mono text-[11px] text-ink-3">
                      #{turn.index}
                    </span>
                    <span className="text-[13px] font-semibold text-ink">
                      {turn.prompt?.label || "过程"}
                    </span>
                    {turn.prompt ? (
                      <span className="text-[11px] text-ink-3">
                        {timelineTime(turn.prompt)}
                      </span>
                    ) : null}
                    <Badge
                      tone={
                        current
                          ? "info"
                          : failed && build?.state !== "CANCELLED"
                            ? "danger"
                            : "neutral"
                      }
                      dot={current}
                    >
                      {status}
                    </Badge>
                  </header>
                  <div className="px-4 py-3 sm:px-5">
                    <AgentSourceContext.Provider
                      value={(request) => setSource(request)}
                    >
                      <AgentActivityRows
                        build={build}
                        messages={turnMessages}
                        live={current && !finished}
                        expandMode={detailLevel}
                        showStatus={false}
                      />
                    </AgentSourceContext.Provider>
                  </div>
                </section>
              );
            })}
            {messages?.visual_evidence ? (
              <div className="px-4 py-3 sm:px-5">
                <BuildVisualEvidence evidence={messages.visual_evidence} />
              </div>
            ) : null}
            {messages?.timeline_truncated ? (
              <p className="border-t border-line px-4 py-2 text-xs text-ink-3 sm:px-5">
                时间线只显示最近 200 条记录；完整内容请下载 trace。
              </p>
            ) : null}
          </div>
        </div>
        <TimelineJumpButton visible={!follow} onClick={scrollToLatest} />
      </div>

      {streamError ? (
        <p
          className="border-t border-warning/25 bg-warning-soft px-4 py-2 text-xs text-warning sm:px-5"
          role="status"
        >
          {streamError}
        </p>
      ) : null}

      {composer ? <AgentComposerForm {...composer} /> : null}

      <AgentSourceDialog source={source} onClose={() => setSource(null)} />
    </section>
  );
}
