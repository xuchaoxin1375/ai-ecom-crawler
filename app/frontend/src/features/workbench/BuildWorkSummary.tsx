import { AgentWorkSummary } from "../activity/AgentWorkSummary";

/**
 * Backward-compatible name for the compact build summary.
 *
 * The task detail and rule drawer now use `AgentWorkSummary` directly.
 */
export function BuildWorkSummary({ buildId }: { buildId: string | null }) {
  return <AgentWorkSummary buildId={buildId} />;
}
