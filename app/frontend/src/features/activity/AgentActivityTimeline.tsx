import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown } from "lucide-react";
import type { BuildMessages, BuildStatus } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { AgentActivityRows } from "./AgentActivityRows";
import { formatTime } from "../../lib/format";

export interface AgentActivityTimelineProps {
  build: BuildStatus | null;
  messages: BuildMessages | null;
  live: boolean;
  connected?: boolean;
  streamError?: string;
  ended?: boolean;
  autoFollow?: boolean;
  heading?: string;
}

export function AgentActivityTimeline({
  build,
  messages,
  live,
  connected = false,
  streamError = "",
  ended = false,
  autoFollow = true,
  heading = "Agent 活动时间线",
}: AgentActivityTimelineProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const [follow, setFollow] = useState(autoFollow);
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
    if (!autoFollow) return;
    const element = scrollRef.current;
    if (!element || !follow) return;
    element.scrollTop = element.scrollHeight;
  }, [messages?.timeline, follow, autoFollow]);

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
    <section className="min-w-0 rounded-panel border border-line bg-surface">
      <div className="flex items-start justify-between gap-4 border-b border-line px-4 py-3 sm:px-5 sm:py-4">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">{heading}</h2>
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
                已结束
              </Badge>
            )}
          </div>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            {queued
              ? "排队中的构建尚未创建模型会话。"
              : live
                ? connected
                  ? "实时接收构建事件"
                  : "正在轮询构建输出"
                : "构建已结束，按 trace 复盘"}
          </p>
        </div>
        {!follow && autoFollow ? (
          <Button
            size="sm"
            variant="ghost"
            onClick={scrollToLatest}
            className="shrink-0"
          >
            <ArrowDown size={13} aria-hidden="true" />
            回到最新
          </Button>
        ) : null}
      </div>

      <div
        ref={scrollRef}
        className="max-h-[560px] min-h-[180px] overflow-y-auto px-4 py-3 sm:px-5 sm:py-4"
        role="log"
        aria-label="Agent 活动时间线"
        onScroll={handleScroll}
      >
        <div className="mx-auto w-full max-w-[900px]">
          <AgentActivityRows
            build={build}
            messages={messages}
            live={live && !finished}
            emptyNote={
              queued
                ? "排队中的构建尚未创建会话；开始后会在这里显示模型输出和工具调用。"
                : live
                  ? "等待模型输出…"
                  : "这次构建没有可见输出；可下载 trace 查看工具调用和错误。"
            }
          />
        </div>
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

      <p className="border-t border-line px-4 py-3 text-xs leading-5 text-ink-3 sm:px-5">
        {reasoningNote}
        {build?.reasoning_retained ? (
          <span className="ml-1 text-ink-3">
            （trace 更新于 {formatTime(build.updated_at)}）
          </span>
        ) : null}
      </p>
    </section>
  );
}
