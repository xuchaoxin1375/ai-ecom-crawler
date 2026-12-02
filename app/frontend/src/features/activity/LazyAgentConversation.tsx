import { lazy, Suspense } from "react";
import type { AgentActivityTimelineProps } from "./AgentActivityTimeline";

const AgentConversation = lazy(() =>
  import("./AgentConversation").then(({ AgentConversation: Component }) => ({
    default: Component,
  })),
);

/**
 * Defers the Markdown and timeline runtime until a detail page opens the
 * conversation panel. The placeholder keeps the panel's footprint stable while
 * the chunk loads, so switching tabs does not shift the surrounding layout.
 */
export function LazyAgentConversation(props: AgentActivityTimelineProps) {
  return (
    <Suspense
      fallback={
        <section
          className="flex min-h-[420px] items-center justify-center rounded-panel border border-line bg-surface px-4 py-10 text-sm text-ink-3"
          role="status"
        >
          正在加载 Agent 对话…
        </section>
      }
    >
      <AgentConversation {...props} />
    </Suspense>
  );
}
