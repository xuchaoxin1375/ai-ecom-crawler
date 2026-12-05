import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ChevronsDownUp, ChevronsUpDown, Timer } from "lucide-react";
import type { BuildMessages, BuildStatus } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import {
  AgentActivityRows,
  AgentSourceContext,
  type AgentSourceRequest,
} from "./AgentActivityRows";
import { AgentComposerForm, type AgentComposerProps } from "./AgentComposer";
import { AgentFocusButton } from "./AgentFocusButton";
import { AgentSessionMeta } from "./AgentSessionMeta";
import { AgentSourceDialog } from "./AgentSourceDialog";
import { preloadAgentCode } from "./agentCode";
import { TimelineJumpButton } from "./TimelineJumpButton";
import { useAgentElapsed } from "./useAgentElapsed";
import { formatElapsedSeconds } from "../sites/buildTimelineModel";
import { formatTime } from "../../lib/format";
import { cn } from "../../lib/cn";

export type { AgentComposerProps } from "./AgentComposer";

export interface AgentActivityTimelineProps {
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

export function AgentActivityTimeline({
  build,
  messages,
  live,
  connected = false,
  streamError = "",
  ended = false,
  autoFollow = true,
  heading = "Agent 对话",
  composer,
  versionSwitch,
  focus = false,
  onToggleFocus,
}: AgentActivityTimelineProps) {
  const sectionRef = useRef<HTMLElement | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [follow, setFollow] = useState(autoFollow);
  const [expandAll, setExpandAll] = useState(true);
  const [source, setSource] = useState<AgentSourceRequest | null>(null);
  const elapsed = useAgentElapsed(build);
  const queued = build?.state === "QUEUED";
  const finished = ended || build?.state === "FINISHED" || build?.state === "CANCELLED";
  const reasoningEnabled = Boolean(build?.reasoning_capture_enabled);
  const hasReasoning = useMemo(
    () =>
      (messages?.timeline ?? []).some(
        (item) => item.kind === "reasoning" && Boolean(item.text?.trim()),
      ),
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

  function scrollToLatest() {
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
    setFollow(true);
  }

  function handleScroll() {
    const element = scrollRef.current;
    if (!element) return;
    const atBottom =
      element.scrollHeight - element.scrollTop - element.clientHeight < 48;
    setFollow(atBottom);
  }

  const reasoningNote = queued
    ? "排队中，尚未创建模型会话；开始后再显示思考和工具输出。"
    : !reasoningEnabled
      ? "服务端未开启实时思考。设置 ECOM_BUILD_CAPTURE_REASONING=1 后重启服务。"
      : build?.reasoning_retained
        ? "思考已写入本次 trace；trace 可能包含页面或提示内容，按证据文件管理。"
        : hasReasoning
          ? "思考仅实时展示，不写入 trace。"
          : "实时思考已开启，等待模型返回思考内容。";

  return (
    <section
      ref={sectionRef}
      className={cn(
        "flex min-w-0 flex-col rounded-panel border border-line bg-surface",
        focus && "h-[calc(100dvh-3.5rem)] min-h-[320px] scroll-mt-14 -mb-6 lg:-mb-8",
      )}
    >
      <div className="sticky top-14 z-20 flex flex-wrap items-start justify-between gap-3 rounded-t-panel border-b border-line bg-surface px-4 py-3 sm:px-5 sm:py-4">
        <div className="min-w-0 flex-1 basis-full sm:basis-auto">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">{heading}</h2>
            {focus && build?.site_key ? (
              <span
                className="hidden max-w-[240px] truncate font-mono text-[11px] text-ink-3 sm:inline"
                title={build.site_key}
              >
                {build.site_key}
              </span>
            ) : null}
            {queued ? (
              <Badge tone="warning" dot={false}>
                排队中
              </Badge>
            ) : live ? (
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
              : queued
                ? "排队中的构建尚未创建模型会话。"
                : live
                  ? connected
                    ? "实时接收构建事件"
                    : "正在轮询构建输出"
                  : "构建已结束，按 trace 复盘"}
          </p>
          <AgentSessionMeta build={build} />
        </div>
        <div className="flex w-full shrink-0 flex-wrap items-center justify-start gap-1 sm:w-auto sm:justify-end">
          {versionSwitch}
          {onToggleFocus ? (
            <AgentFocusButton focus={focus} onToggle={onToggleFocus} />
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            onClick={() => setExpandAll((value) => !value)}
            aria-label={expandAll ? "收起全部活动" : "展开全部活动"}
          >
            {expandAll ? (
              <ChevronsDownUp size={13} aria-hidden="true" />
            ) : (
              <ChevronsUpDown size={13} aria-hidden="true" />
            )}
            {expandAll ? "收起全部" : "展开全部"}
          </Button>
        </div>
      </div>

      <div className={cn("relative", focus && "min-h-0 flex-1")}>
        <div
          ref={scrollRef}
          className={cn(
            "overflow-y-auto px-4 py-3 sm:px-5 sm:py-4",
            focus ? "absolute inset-0" : "max-h-[calc(100dvh-14rem)] min-h-[420px]",
          )}
          role="log"
          aria-label="Agent 活动时间线"
          onScroll={handleScroll}
        >
          <div
            className={cn("mx-auto w-full", focus ? "max-w-[1100px]" : "max-w-[900px]")}
          >
            <AgentSourceContext.Provider value={(request) => setSource(request)}>
              <AgentActivityRows
                build={build}
                messages={messages}
                live={live && !finished}
                expandAll={expandAll}
                emptyNote={
                  queued
                    ? "排队中的构建尚未创建会话；开始后会在这里显示模型输出和工具调用。"
                    : live
                      ? "等待模型输出…"
                      : "这次构建没有可见输出；可下载 trace 查看工具调用和错误。"
                }
              />
            </AgentSourceContext.Provider>
          </div>
        </div>
        <TimelineJumpButton visible={!follow} onClick={scrollToLatest} />
      </div>

      {messages?.timeline_truncated ? (
        <p className="border-t border-line px-4 py-2 text-xs text-ink-3 sm:px-5">
          时间线只显示最近 200 条记录；完整内容请下载 trace。
        </p>
      ) : null}

      {streamError ? (
        <p
          className="border-t border-warning/25 bg-warning-soft px-4 py-2 text-xs text-warning sm:px-5"
          role="status"
        >
          {streamError}
        </p>
      ) : null}

      {composer ? <AgentComposerForm {...composer} /> : null}

      <p
        className={cn(
          "border-t border-line px-4 py-3 text-xs leading-5 text-ink-3 sm:px-5",
          focus && "hidden sm:block",
        )}
      >
        {reasoningNote}
        {build?.reasoning_retained ? (
          <span className="ml-1 text-ink-3">
            （trace 更新于 {formatTime(build.updated_at)}）
          </span>
        ) : null}
      </p>

      <AgentSourceDialog source={source} onClose={() => setSource(null)} />
    </section>
  );
}
