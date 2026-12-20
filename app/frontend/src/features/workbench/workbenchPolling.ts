export const WORKBENCH_POLL = {
  fastConfirmMs: 4_000,
  fastIntervalMs: 400,
  stateIdleMs: 2_000,
  progressSelectedMs: 1_000,
  progressVisibleMs: 2_500,
  recentActiveMs: 5_000,
  recentIdleMs: 30_000,
  treeCalibrationMs: 30_000,
  detailCalibrationMs: 30_000,
  runtimeActiveMs: 5_000,
} as const;

export const WORKBENCH_FAILURE_DELAYS_MS = [5_000, 10_000, 30_000] as const;

export function failureBackoffMs(failures: number): number | null {
  if (failures <= 0) return null;
  return WORKBENCH_FAILURE_DELAYS_MS[
    Math.min(failures, WORKBENCH_FAILURE_DELAYS_MS.length) - 1
  ];
}

export function workbenchStatePollMs(options: {
  failures: number;
  fastConfirmUntil?: number;
  now?: number;
}): number {
  const backoff = failureBackoffMs(options.failures);
  if (backoff !== null) return backoff;
  const now = options.now ?? Date.now();
  if ((options.fastConfirmUntil ?? 0) > now) return WORKBENCH_POLL.fastIntervalMs;
  return WORKBENCH_POLL.stateIdleMs;
}

export function workbenchProgressPollMs(options: {
  failures: number;
  tier: "selected" | "visible";
}): number {
  const backoff = failureBackoffMs(options.failures);
  if (backoff !== null) return backoff;
  return options.tier === "selected"
    ? WORKBENCH_POLL.progressSelectedMs
    : WORKBENCH_POLL.progressVisibleMs;
}

export function workbenchRecentPollMs(options: {
  failures: number;
  hasActive: boolean;
}): number {
  const backoff = failureBackoffMs(options.failures);
  if (backoff !== null) return backoff;
  return options.hasActive
    ? WORKBENCH_POLL.recentActiveMs
    : WORKBENCH_POLL.recentIdleMs;
}

export function workbenchRuntimePollMs(options: {
  failures: number;
  active: boolean;
}): number | false {
  if (!options.active) return false;
  const backoff = failureBackoffMs(options.failures);
  if (backoff !== null) return backoff;
  return WORKBENCH_POLL.runtimeActiveMs;
}

export type WorkbenchControlAction = "pause" | "resume" | "cancel";

export function controlTargetReached(
  action: WorkbenchControlAction | null | undefined,
  state: string | null | undefined,
): boolean {
  if (!action || !state) return false;
  if (state === "FINISHED" || state === "CANCELLED") return true;
  if (action === "pause") return state === "PAUSED";
  if (action === "resume") return state === "RUNNING";
  if (action === "cancel") return state === "CANCELLED";
  return false;
}

export function controlStateChangeNeedsReadback(
  action: WorkbenchControlAction | null | undefined,
  receiptState: string | null | undefined,
  liveState: string | null | undefined,
): boolean {
  if (!liveState) return false;
  if (action && controlTargetReached(action, liveState)) return true;
  if (!action || !receiptState) return true;
  // Intermediate phases are already shown from the receipt; wait for the
  // target or a terminal state before reading the full tree/list again.
  return false;
}

export interface WorkbenchFastConfirmEntry {
  action: WorkbenchControlAction | null;
  phase: "submitting" | "accepted" | "unconfirmed" | "rejected";
  receiptState: string | null;
  fastConfirmUntil?: number;
}

export function extendFastConfirmDeadline(now: number, existingUntil = 0): number {
  return Math.max(existingUntil, now + WORKBENCH_POLL.fastConfirmMs);
}

export function activeFastConfirmUntil(
  entries: Record<string, WorkbenchFastConfirmEntry>,
  now = Date.now(),
): number {
  let until = 0;
  for (const entry of Object.values(entries)) {
    if (!entry.action || !entry.fastConfirmUntil) continue;
    if (entry.phase === "submitting" || entry.phase === "rejected") continue;
    if (controlTargetReached(entry.action, entry.receiptState)) continue;
    if (entry.fastConfirmUntil > now) {
      until = Math.max(until, entry.fastConfirmUntil);
    }
  }
  return until;
}
