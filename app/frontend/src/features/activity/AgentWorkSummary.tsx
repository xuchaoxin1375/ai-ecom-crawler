import { useQuery } from "@tanstack/react-query";
import { ArrowUpRight, Brain, Wrench } from "lucide-react";
import { Link } from "react-router-dom";
import { getBuild, getBuildMessages } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import {
  buildOutcomeLabel,
  buildStateLabel,
  buildTone,
  formatTime,
} from "../../lib/format";
import { buildModelLabel } from "../sites/build";
import {
  groupBuildTimeline,
  type BuildTimelineEntry,
} from "../sites/buildTimelineModel";
import { AgentReasoningRow, AgentToolRow } from "./AgentActivityRows";

const ACTIVE_BUILD_STATES = new Set([
  "QUEUED",
  "CREATED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

function clip(text: string, max = 1600): string {
  const value = text.trim();
  return value.length > max ? `${value.slice(0, max)}…` : value;
}

export function AgentWorkSummary({
  buildId,
  embedded = false,
}: {
  buildId: string | null;
  embedded?: boolean;
}) {
  const buildQuery = useQuery({
    queryKey: ["build", buildId],
    queryFn: ({ signal }) => getBuild(buildId ?? "", signal),
    enabled: Boolean(buildId),
    refetchInterval: (query) => {
      const state = query.state.data?.build.state;
      return state && ACTIVE_BUILD_STATES.has(state) ? 5000 : false;
    },
  });
  const build = buildQuery.data?.build ?? null;
  const active = Boolean(build && ACTIVE_BUILD_STATES.has(build.state));
  const messagesQuery = useQuery({
    queryKey: ["build-messages", buildId],
    queryFn: ({ signal }) => getBuildMessages(buildId ?? "", signal),
    enabled: Boolean(buildId),
    refetchInterval: active ? 5000 : false,
  });

  const reasoningEntries = groupBuildTimeline(messagesQuery.data?.timeline ?? [])
    .filter(
      (entry): entry is Extract<BuildTimelineEntry, { kind: "reasoning" }> =>
        entry.kind === "reasoning" && Boolean(entry.item.text?.trim()),
    )
    .slice(-3);
  const latestReasoning = reasoningEntries[reasoningEntries.length - 1];
  const olderReasoning = reasoningEntries.slice(0, -1);
  const tools = (messagesQuery.data?.timeline ?? [])
    .filter((item) => item.kind === "tool")
    .slice(-8);
  const conclusion = [...(messagesQuery.data?.messages ?? [])]
    .reverse()
    .find(
      (message) =>
        (message.role ?? "assistant") === "assistant" && message.text?.trim(),
    );

  if (!buildId) {
    return null;
  }

  const content = (
    <>
      {buildQuery.isPending || messagesQuery.isPending ? (
        <p className="px-4 py-4 text-xs text-ink-3" role="status">
          正在读取 Agent 活动摘要…
        </p>
      ) : buildQuery.isError || messagesQuery.isError ? (
        <p className="px-4 py-4 text-xs leading-5 text-ink-3">
          Agent 活动摘要暂时不可读；可在构建详情查看完整 Agent 活动。
        </p>
      ) : (
        <div className={embedded ? "space-y-4 py-3" : "space-y-4 px-4 py-4"}>
          {!embedded ? (
            <dl className="grid gap-x-6 gap-y-2 text-xs sm:grid-cols-2 lg:grid-cols-4">
              <div className="min-w-0">
                <dt className="text-[11px] text-ink-3">构建</dt>
                <dd className="mt-0.5 truncate font-mono text-[11px] text-ink-2">
                  {buildId}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-[11px] text-ink-3">模型</dt>
                <dd
                  className="mt-0.5 truncate text-ink-2"
                  title={buildModelLabel(build)}
                >
                  {buildModelLabel(build) || "—"}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-[11px] text-ink-3">思考记录</dt>
                <dd className="mt-0.5 text-ink-2">
                  {build && !build.reasoning_capture_enabled
                    ? reasoningEntries.length
                      ? "历史 trace 中有记录"
                      : "本次构建未开启"
                    : build?.reasoning_retained
                      ? "实时 + trace"
                      : build?.reasoning_live
                        ? "实时，不写 trace"
                        : "已开启，等待输出"}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-[11px] text-ink-3">更新</dt>
                <dd className="mt-0.5 text-ink-2">
                  {build ? formatTime(build.updated_at) : "—"}
                </dd>
              </div>
            </dl>
          ) : null}

          <div>
            <p className="text-[11px] font-medium text-ink-3">思考片段</p>
            {latestReasoning ? (
              <div className="mt-1 space-y-1">
                <AgentReasoningRow entry={latestReasoning} defaultOpen compact />
                {olderReasoning.length ? (
                  <details className="rounded-control border border-line px-3 py-2">
                    <summary className="cursor-pointer text-[11px] font-medium text-accent">
                      展开更早的 {olderReasoning.length} 段思考
                    </summary>
                    <div className="mt-2 max-h-80 space-y-1 overflow-y-auto pr-1">
                      {olderReasoning.map((entry) => (
                        <AgentReasoningRow key={entry.id} entry={entry} compact />
                      ))}
                    </div>
                  </details>
                ) : null}
              </div>
            ) : (
              <p className="mt-1 text-xs leading-5 text-ink-3">
                {build && !build.reasoning_capture_enabled
                  ? "本次构建未开启思考记录；工具调用和模型结论仍可查看。"
                  : "本次构建还没有可展示的思考片段。"}
              </p>
            )}
          </div>

          <div>
            <div className="flex items-center gap-1.5">
              <Wrench size={13} className="text-ink-3" aria-hidden="true" />
              <p className="text-[11px] font-medium text-ink-3">
                工具调用{tools.length ? `（最近 ${tools.length} 次）` : ""}
              </p>
            </div>
            {tools.length ? (
              <div className="mt-1 space-y-1">
                {tools.map((item, index) => (
                  <AgentToolRow
                    key={`tool-${item.created_at ?? index}`}
                    item={item}
                    compact
                  />
                ))}
              </div>
            ) : (
              <p className="mt-1 text-xs leading-5 text-ink-3">还没有工具调用记录。</p>
            )}
          </div>

          <div>
            <p className="text-[11px] font-medium text-ink-3">模型结论</p>
            {conclusion ? (
              <p className="mt-1 whitespace-pre-wrap break-words text-xs leading-5 text-ink-2">
                {clip(conclusion.text)}
              </p>
            ) : (
              <p className="mt-1 text-xs leading-5 text-ink-3">还没有模型结论。</p>
            )}
          </div>
        </div>
      )}
    </>
  );

  if (embedded) {
    return content;
  }

  return (
    <section className="rounded-panel border border-line bg-surface">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Brain size={15} className="text-ink-3" aria-hidden="true" />
            <h2 className="text-sm font-semibold text-ink">Agent 活动摘要</h2>
            {build ? (
              <Badge tone={buildTone(build.state, build.outcome)} dot={false}>
                {buildStateLabel(build.state)}
                {build.outcome ? ` · ${buildOutcomeLabel(build.outcome)}` : ""}
              </Badge>
            ) : null}
            {active ? (
              <span className="text-[11px] text-ink-3" role="status">
                构建进行中，自动刷新
              </span>
            ) : null}
          </div>
          <p className="mt-1 text-[11px] leading-5 text-ink-3">
            最近一次接入或修复构建的构建 Agent 活动；完整记录在构建详情。
          </p>
        </div>
        <Link
          className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-accent hover:underline"
          to={`/builds/${encodeURIComponent(buildId)}`}
        >
          打开构建详情与完整 Agent 活动
          <ArrowUpRight size={13} aria-hidden="true" />
        </Link>
      </header>
      {content}
    </section>
  );
}
