import {
  AgentActivityTimeline,
  type AgentActivityTimelineProps,
} from "../activity/AgentActivityTimeline";

export type BuildTimelineProps = AgentActivityTimelineProps;

/**
 * Backward-compatible name for the build-detail activity timeline.
 *
 * The original row/group implementation has been replaced by the shared
 * shadcn Trace-based renderer. Keep this wrapper until remaining imports
 * migrate to `AgentActivityTimeline`.
 */
export function BuildTimeline(props: BuildTimelineProps) {
  return <AgentActivityTimeline {...props} />;
}
