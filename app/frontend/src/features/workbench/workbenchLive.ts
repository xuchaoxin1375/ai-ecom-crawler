import type {
  BulkTaskControlAction,
  WorkbenchNode,
  WorkbenchNodeBuild,
  WorkbenchProgressPayload,
  WorkbenchRecentItem,
  WorkbenchRecentPage,
  WorkbenchStateBuild,
  WorkbenchStateNode,
  WorkbenchStatePayload,
  WorkbenchStateRun,
  WorkbenchTaskDetail,
  WorkbenchTreePayload,
} from "../../lib/api";
import { taskStateLabel } from "../../lib/format";
import { LIVE_RUN_STATES } from "./workbenchPageModel";
import { controlStateChangeNeedsReadback } from "./workbenchPolling";

function changedPhase(
  current: { state: string; outcome: string | null } | null | undefined,
  live: { state: string; outcome: string | null },
) {
  return current?.state !== live.state || current?.outcome !== live.outcome;
}

function runChange(
  current: WorkbenchStateRun | null | undefined,
  live: WorkbenchStateRun | null,
) {
  if (current && live && current.updated_at > live.updated_at) return "";
  if (!live) return current ? "removed" : "";
  return current?.task_id !== live.task_id || changedPhase(current, live)
    ? JSON.stringify([live.task_id, live.state, live.outcome])
    : "";
}

function buildChange(
  current: WorkbenchNodeBuild | null | undefined,
  live: WorkbenchStateBuild | null,
) {
  if (current?.updated_at && live && current.updated_at > live.updated_at) return "";
  if (!live) return current ? "removed" : "";
  return current?.build_id !== live.build_id || changedPhase(current, live)
    ? JSON.stringify([live.build_id, live.state, live.outcome])
    : "";
}

function mergeRun<T extends WorkbenchStateRun & { can_continue?: boolean }>(
  current: T,
  live: WorkbenchStateRun | null,
): T {
  if (current.task_id !== live?.task_id || current.updated_at > live.updated_at) {
    return current;
  }
  if (!changedPhase(current, live)) return current;
  return {
    ...current,
    ...live,
    ...(current.can_continue && current.state !== live.state
      ? { can_continue: false }
      : {}),
  };
}

function changesForNode(
  current: Pick<WorkbenchNode, "current_run" | "latest_sample_run" | "build">,
  live: WorkbenchStateNode,
) {
  const currentRun = runChange(current.current_run, live.current_run);
  const sampleRun = runChange(current.latest_sample_run, live.latest_sample_run);
  return {
    runKey: currentRun || sampleRun ? JSON.stringify([currentRun, sampleRun]) : "",
    buildKey: buildChange(current.build, live.build),
  };
}

export function workbenchStateNode(
  payload: WorkbenchStatePayload | null | undefined,
  nodeId: string | null | undefined,
): WorkbenchStateNode | null {
  if (!payload || !nodeId) return null;
  return payload.nodes.find((node) => node.node_id === nodeId) ?? null;
}

export function mergeWorkbenchTree(
  tree: WorkbenchTreePayload,
  payload: WorkbenchStatePayload,
  controlEntries: Record<string, WorkbenchControlEntry> = {},
) {
  const stateById = new Map(payload.nodes.map((node) => [node.node_id, node]));
  const runs: Array<[string, string]> = [];
  const builds: Array<[string, string]> = [];
  let runningChanged = false;
  const nodes = tree.nodes.map((node) => {
    if (node.node_type !== "task") return node;
    const live = stateById.get(node.node_id);
    if (!live) return node;
    const current = node.current_run;
    const sample = node.latest_sample_run;
    const runChangeForState = (
      run: NonNullable<WorkbenchNode["current_run"]> | null | undefined,
      liveRun: WorkbenchStateRun | null,
    ) => {
      const change = runChange(run, liveRun);
      if (!change || !run || !liveRun || run.task_id !== liveRun.task_id) {
        return change;
      }
      const entry = controlEntries[run.task_id];
      if (
        entry?.phase === "accepted" &&
        entry.receiptState &&
        !controlStateChangeNeedsReadback(
          entry.action,
          entry.receiptState,
          liveRun.state,
        )
      ) {
        return "";
      }
      return change;
    };
    const currentKey = runChangeForState(current, live.current_run);
    const sampleKey = runChangeForState(sample, live.latest_sample_run);
    const runKey =
      currentKey || sampleKey ? JSON.stringify([currentKey, sampleKey]) : "";
    const buildKey = buildChange(node.build, live.build);
    if (runKey) runs.push([node.node_id, runKey]);
    if (buildKey) builds.push([node.node_id, buildKey]);

    const current_run = current ? mergeRun(current, live.current_run) : current;
    const latest_sample_run = sample
      ? mergeRun(sample, live.latest_sample_run)
      : sample;
    const build =
      buildKey &&
      live.build &&
      (!node.build || node.build.build_id === live.build.build_id)
        ? { ...node.build, ...live.build }
        : node.build;
    runningChanged ||=
      (current?.state === "RUNNING") !== (current_run?.state === "RUNNING");
    if (
      current_run === current &&
      latest_sample_run === sample &&
      build === node.build
    ) {
      return node;
    }
    return { ...node, current_run, latest_sample_run, build };
  });
  return {
    tree:
      runs.length || builds.length
        ? { ...tree, nodes: runningChanged ? applyGroupRunningCounts(nodes) : nodes }
        : tree,
    runKey: runs.length ? JSON.stringify(runs) : "",
    buildKey: builds.length ? JSON.stringify(builds) : "",
  };
}

export interface WorkbenchProgressEntry {
  task_id: string;
  state: string;
  updated_at: string;
  counts: Record<string, number>;
  source: "progress" | "recent" | "tree";
  sampled_at_ms: number | null;
  request_seq: number;
}

export type WorkbenchProgressEntries = Record<string, WorkbenchProgressEntry>;

export interface WorkbenchProgressMergeResult {
  entries: WorkbenchProgressEntries;
  conflicts: string[];
}

export interface WorkbenchProgressApplyResult<T> {
  value: T;
  applied: string[];
  conflicts: string[];
}

export interface WorkbenchProgressDemandInput {
  nodes: WorkbenchNode[];
  treePanelHidden: boolean;
  collapsed: ReadonlySet<string>;
  visibleNodeIds: ReadonlySet<string> | null;
  recentItems: ReadonlyArray<Pick<WorkbenchRecentItem, "task_id" | "state">>;
  selectedTaskId: string | null;
  selectedState: string | null;
}

function progressCountsEqual(
  current: Record<string, number | undefined>,
  next: Record<string, number>,
): boolean {
  return Object.entries(next).every(([key, value]) => current[key] === value);
}

function sameProgressItem(left: WorkbenchProgressEntry, right: WorkbenchProgressEntry) {
  return (
    left.task_id === right.task_id &&
    left.state === right.state &&
    left.updated_at === right.updated_at &&
    progressCountsEqual(left.counts, right.counts)
  );
}

export function mergeWorkbenchProgressBatches(
  current: WorkbenchProgressEntries,
  batches: WorkbenchProgressPayload[],
  requestSeq = 0,
): WorkbenchProgressMergeResult {
  let next = current;
  const conflicts = new Set<string>();
  for (const batch of batches) {
    const sampledAt = Number(batch.sampled_at_ms);
    if (!Number.isFinite(sampledAt) || sampledAt <= 0) continue;
    for (const item of batch.items) {
      if (!item?.task_id) continue;
      const entry: WorkbenchProgressEntry = {
        task_id: item.task_id,
        state: item.state,
        updated_at: item.updated_at,
        counts: { ...item.counts },
        source: "progress",
        sampled_at_ms: sampledAt,
        request_seq: requestSeq,
      };
      const existing = (next === current ? current : next)[entry.task_id] ?? undefined;
      if (existing) {
        if (existing.source !== "recent") {
          if (existing.sampled_at_ms !== null && entry.sampled_at_ms !== null) {
            if (entry.sampled_at_ms < existing.sampled_at_ms) continue;
            if (entry.sampled_at_ms === existing.sampled_at_ms) {
              if (sameProgressItem(existing, entry)) continue;
              conflicts.add(entry.task_id);
              continue;
            }
          } else {
            if (existing.request_seq > entry.request_seq) continue;
            if (existing.request_seq === entry.request_seq) {
              if (sameProgressItem(existing, entry)) continue;
              conflicts.add(entry.task_id);
              continue;
            }
          }
        } else {
          if (existing.request_seq > entry.request_seq) continue;
          if (existing.request_seq === entry.request_seq) {
            if (sameProgressItem(existing, entry)) continue;
            conflicts.add(entry.task_id);
            continue;
          }
        }
      }
      if (next === current) next = { ...current };
      next[entry.task_id] = entry;
    }
  }
  return {
    entries: next,
    conflicts: [...conflicts].sort(),
  };
}

export function observeTreeProgress(
  current: WorkbenchProgressEntries,
  tree: WorkbenchTreePayload,
  requestSeq: number,
): { entries: WorkbenchProgressEntries; conflicts: string[] } {
  if (!Number.isFinite(requestSeq) || requestSeq <= 0) {
    return { entries: current, conflicts: [] };
  }
  const rawSample = Number(tree.progress_sampled_at_ms ?? 0);
  const sampledAt = Number.isFinite(rawSample) && rawSample > 0 ? rawSample : null;
  let next = current;
  const conflicts = new Set<string>();
  const observed = new Map<string, WorkbenchProgressEntry>();
  for (const node of tree.nodes) {
    if (node.node_type !== "task") continue;
    for (const run of [node.current_run, node.latest_sample_run]) {
      if (!run?.task_id) continue;
      const counts: Record<string, number> = {};
      for (const [key, value] of Object.entries(run.counts ?? {})) {
        if (typeof value === "number") counts[key] = value;
      }
      observed.set(run.task_id, {
        task_id: run.task_id,
        state: run.state,
        updated_at: run.updated_at,
        counts,
        source: "tree",
        sampled_at_ms: sampledAt,
        request_seq: requestSeq,
      });
    }
  }
  for (const entry of observed.values()) {
    const existing = (next === current ? current : next)[entry.task_id] ?? undefined;
    if (existing) {
      if (existing.source === "tree" && existing.request_seq === requestSeq) {
        if (sameProgressItem(existing, entry)) continue;
        if (next === current) next = { ...current };
        next[entry.task_id] = entry;
        continue;
      }
      if (existing.source !== "recent") {
        if (existing.sampled_at_ms !== null && entry.sampled_at_ms !== null) {
          if (entry.sampled_at_ms < existing.sampled_at_ms) continue;
          if (entry.sampled_at_ms === existing.sampled_at_ms) {
            if (sameProgressItem(existing, entry)) continue;
            conflicts.add(entry.task_id);
            continue;
          }
        } else {
          if (existing.request_seq > entry.request_seq) continue;
          if (existing.request_seq === entry.request_seq) {
            if (sameProgressItem(existing, entry)) continue;
            conflicts.add(entry.task_id);
            continue;
          }
        }
      } else {
        if (existing.request_seq > entry.request_seq) continue;
        if (existing.request_seq === entry.request_seq) {
          if (sameProgressItem(existing, entry)) continue;
          conflicts.add(entry.task_id);
          continue;
        }
      }
    }
    if (next === current) next = { ...current };
    next[entry.task_id] = entry;
  }
  return { entries: next, conflicts: [...conflicts].sort() };
}

export function observeRecentProgress(
  current: WorkbenchProgressEntries,
  page: WorkbenchRecentPage,
  requestSeq: number,
): { entries: WorkbenchProgressEntries; conflicts: string[] } {
  if (!Number.isFinite(requestSeq) || requestSeq <= 0) {
    return { entries: current, conflicts: [] };
  }
  let next = current;
  const conflicts = new Set<string>();
  for (const item of page.items) {
    if (!item?.task_id) continue;
    const counts: Record<string, number> = {};
    for (const [key, value] of Object.entries(item.counts ?? {})) {
      if (typeof value === "number") counts[key] = value;
    }
    const entry: WorkbenchProgressEntry = {
      task_id: item.task_id,
      state: item.state,
      updated_at: item.updated_at,
      counts,
      source: "recent",
      sampled_at_ms: null,
      request_seq: requestSeq,
    };
    const existing = (next === current ? current : next)[entry.task_id] ?? undefined;
    if (existing) {
      if (existing.request_seq > entry.request_seq) continue;
      if (existing.request_seq === entry.request_seq) {
        if (sameProgressItem(existing, entry)) continue;
        if (existing.source === "recent") {
          if (next === current) next = { ...current };
          next[entry.task_id] = entry;
          continue;
        }
        conflicts.add(entry.task_id);
        continue;
      }
    }
    if (next === current) next = { ...current };
    next[entry.task_id] = entry;
  }
  return { entries: next, conflicts: [...conflicts].sort() };
}

function compareTreeProgressOrder(
  entry: WorkbenchProgressEntry,
  treeSampledAt: number,
  sourceSeq: number,
): number {
  if (entry.source !== "recent" && entry.sampled_at_ms !== null) {
    if (treeSampledAt > 0 && entry.sampled_at_ms !== treeSampledAt) {
      return entry.sampled_at_ms > treeSampledAt ? 1 : -1;
    }
  }
  if (entry.request_seq !== sourceSeq) {
    return entry.request_seq > sourceSeq ? 1 : -1;
  }
  return 0;
}

function compareRecentProgressOrder(
  entry: WorkbenchProgressEntry,
  sourceSeq: number,
  run: { updated_at: string },
): number {
  if (entry.request_seq !== sourceSeq) {
    return entry.request_seq > sourceSeq ? 1 : -1;
  }
  if (entry.updated_at !== run.updated_at) {
    return entry.updated_at > run.updated_at ? 1 : -1;
  }
  return 0;
}

function overlayProgressOnRun<
  T extends {
    task_id: string;
    state: string;
    updated_at: string;
    counts: Record<string, number | undefined>;
  },
>(
  run: T,
  entry: WorkbenchProgressEntry,
  order: number,
): { run: T; applied: boolean; conflict: boolean } {
  if (order < 0) return { run, applied: false, conflict: false };
  if (order === 0) {
    if (progressCountsEqual(run.counts, entry.counts)) {
      return { run, applied: false, conflict: false };
    }
    return { run, applied: false, conflict: true };
  }
  if (run.updated_at > entry.updated_at) {
    return { run, applied: false, conflict: false };
  }
  if (run.state !== entry.state) {
    // A newer state is handled by the state channel and its full readback;
    // keep counts unchanged until the structural read catches up.
    return { run, applied: false, conflict: false };
  }
  if (progressCountsEqual(run.counts, entry.counts)) {
    return { run, applied: false, conflict: false };
  }
  return {
    run: { ...run, counts: { ...run.counts, ...entry.counts } },
    applied: true,
    conflict: false,
  };
}

export function applyWorkbenchProgressToTree(
  tree: WorkbenchTreePayload,
  entries: WorkbenchProgressEntries,
  sourceSeq = 0,
): WorkbenchProgressApplyResult<WorkbenchTreePayload> {
  if (!Object.keys(entries).length) {
    return { value: tree, applied: [], conflicts: [] };
  }
  const treeSampledAt = Number(tree.progress_sampled_at_ms ?? 0);
  const applied = new Set<string>();
  const conflicts = new Set<string>();
  let changed = false;
  const nodes = tree.nodes.map((node) => {
    if (node.node_type !== "task") return node;
    const overlayRun = <
      T extends {
        task_id: string;
        state: string;
        updated_at: string;
        counts: Record<string, number | undefined>;
      },
    >(
      run: T | null | undefined,
    ): T | null | undefined => {
      if (!run) return run;
      const entry = entries[run.task_id];
      if (!entry) return run;
      const order = compareTreeProgressOrder(entry, treeSampledAt, sourceSeq);
      const result = overlayProgressOnRun(run, entry, order);
      if (result.conflict) conflicts.add(run.task_id);
      if (result.applied) applied.add(run.task_id);
      return result.run;
    };
    const currentRun = overlayRun(node.current_run);
    const sampleRun = overlayRun(node.latest_sample_run);
    if (currentRun === node.current_run && sampleRun === node.latest_sample_run) {
      return node;
    }
    changed = true;
    return {
      ...node,
      current_run: currentRun as typeof node.current_run,
      latest_sample_run: sampleRun as typeof node.latest_sample_run,
    };
  });
  return {
    value: changed ? { ...tree, nodes } : tree,
    applied: [...applied].sort(),
    conflicts: [...conflicts].sort(),
  };
}

export function applyWorkbenchProgressToRecent(
  page: WorkbenchRecentPage,
  entries: WorkbenchProgressEntries,
  sourceSeq = 0,
): WorkbenchProgressApplyResult<WorkbenchRecentPage> {
  if (!Object.keys(entries).length) {
    return { value: page, applied: [], conflicts: [] };
  }
  const applied = new Set<string>();
  const conflicts = new Set<string>();
  const items = page.items.map((item) => {
    const entry = entries[item.task_id];
    if (!entry) return item;
    const order = compareRecentProgressOrder(entry, sourceSeq, item);
    const result = overlayProgressOnRun(item, entry, order);
    if (result.conflict) conflicts.add(item.task_id);
    if (result.applied) applied.add(item.task_id);
    return result.run as WorkbenchRecentItem;
  });
  return {
    value: items.some((item, index) => item !== page.items[index])
      ? { ...page, items }
      : page,
    applied: [...applied].sort(),
    conflicts: [...conflicts].sort(),
  };
}

export function mergeWorkbenchProgress(
  tree: WorkbenchTreePayload,
  batches: WorkbenchProgressPayload[],
) {
  const merged = mergeWorkbenchProgressBatches({}, batches, 0);
  return applyWorkbenchProgressToTree(tree, merged.entries, 0).value;
}

export function workbenchProgressTaskIds(
  input: WorkbenchProgressDemandInput,
): string[] {
  const ids = new Set<string>();
  if (!input.treePanelHidden) {
    const byId = new Map(input.nodes.map((node) => [node.node_id, node]));
    for (const node of input.nodes) {
      if (node.node_type !== "task") continue;
      const run = node.current_run;
      if (!run || !LIVE_RUN_STATES.has(run.state)) continue;
      if (input.visibleNodeIds) {
        if (!input.visibleNodeIds.has(node.node_id)) continue;
      } else {
        let parentId = node.parent_id;
        const seen = new Set<string>();
        let hidden = false;
        while (parentId && !seen.has(parentId)) {
          seen.add(parentId);
          if (input.collapsed.has(parentId)) {
            hidden = true;
            break;
          }
          parentId = byId.get(parentId)?.parent_id ?? null;
        }
        if (hidden) continue;
      }
      ids.add(run.task_id);
    }
  }
  for (const item of input.recentItems) {
    if (LIVE_RUN_STATES.has(item.state)) ids.add(item.task_id);
  }
  if (
    input.selectedTaskId &&
    input.selectedState &&
    LIVE_RUN_STATES.has(input.selectedState)
  ) {
    ids.add(input.selectedTaskId);
  }
  return [...ids].sort();
}

function applyGroupRunningCounts(nodes: WorkbenchNode[]): WorkbenchNode[] {
  const byId = new Map(nodes.map((node) => [node.node_id, node]));
  const running = new Map<string, number>();
  for (const node of nodes) {
    if (node.node_type !== "task" || node.current_run?.state !== "RUNNING") continue;
    let parent = node.parent_id;
    const seen = new Set<string>();
    while (parent && !seen.has(parent)) {
      seen.add(parent);
      running.set(parent, (running.get(parent) ?? 0) + 1);
      parent = byId.get(parent)?.parent_id ?? null;
    }
  }
  return nodes.map((node) => {
    const count = running.get(node.node_id) ?? 0;
    return node.node_type === "group" && node.running_count !== count
      ? { ...node, running_count: count }
      : node;
  });
}

export function mergeWorkbenchRecent(
  page: WorkbenchRecentPage,
  payload: WorkbenchStatePayload,
  controlEntries: Record<string, WorkbenchControlEntry> = {},
) {
  const byTask = new Map<string, WorkbenchStateRun>();
  for (const node of payload.nodes) {
    if (node.current_run) byTask.set(node.current_run.task_id, node.current_run);
    if (node.latest_sample_run)
      byTask.set(node.latest_sample_run.task_id, node.latest_sample_run);
  }
  const changes: string[] = [];
  let changed = false;
  const items = page.items.map((item) => {
    const live = byTask.get(item.task_id) ?? null;
    const entry = controlEntries[item.task_id];
    const merged = mergeRun(item, live);
    if (merged !== item) {
      changed = true;
      const suppressed = Boolean(
        entry?.phase === "accepted" &&
        entry.receiptState &&
        !controlStateChangeNeedsReadback(entry.action, entry.receiptState, live?.state),
      );
      if (!suppressed) {
        changes.push(
          JSON.stringify([item.task_id, live?.state ?? null, live?.outcome ?? null]),
        );
      }
    }
    return merged;
  });
  return {
    page: changed ? { ...page, items } : page,
    runKey: changes.length ? JSON.stringify(changes) : "",
  };
}

export function mergeWorkbenchTaskDetail(
  detail: WorkbenchTaskDetail,
  live: WorkbenchStateNode,
) {
  const { runKey, buildKey } = changesForNode(
    { ...detail, current_run: detail.current_run ?? detail.latest_production_run },
    live,
  );
  if (!runKey && !buildKey) return { detail, runKey, buildKey };

  function withLiveRun<T extends WorkbenchStateRun & { can_continue?: boolean }>(
    run: T,
  ): T {
    const state =
      run.task_id === live.current_run?.task_id
        ? live.current_run
        : live.latest_sample_run;
    return mergeRun(run, state);
  }

  return {
    detail: {
      ...detail,
      build:
        buildKey && live.build && detail.build?.build_id === live.build.build_id
          ? { ...detail.build, ...live.build }
          : detail.build,
      runs: detail.runs.map(withLiveRun),
      current_run: detail.current_run && withLiveRun(detail.current_run),
      latest_production_run:
        detail.latest_production_run && withLiveRun(detail.latest_production_run),
      latest_sample_run:
        detail.latest_sample_run && withLiveRun(detail.latest_sample_run),
    },
    runKey,
    buildKey,
  };
}

export type WorkbenchTaskControlAction = BulkTaskControlAction;

export interface WorkbenchControlNotice {
  tone: "info" | "warning" | "danger";
  text: string;
  dismissible?: boolean;
}

export interface WorkbenchControlEntry {
  taskId: string;
  action: WorkbenchTaskControlAction | null;
  opSeq: number;
  phase: "submitting" | "accepted" | "unconfirmed" | "rejected";
  /** Latest authoritative state from a receipt or a fresh post-operation read. */
  receiptState: string | null;
  notice: WorkbenchControlNotice | null;
  /** Ordering token of the latest state-bearing source. */
  stateSeq: number;
  /** Reads started after this token may clear a pending/confirmation notice. */
  noticeSeq: number;
  /** Live-state query timestamp observed when the operation started. */
  stateBaselineUpdatedAt: number;
  /** Shared fast-confirmation deadline in epoch milliseconds; 0 means idle. */
  fastConfirmUntil?: number;
}

const TERMINAL_STATES = new Set(["FINISHED", "CANCELLED"]);

export function isTerminalTaskState(state: string | null | undefined): boolean {
  return Boolean(state && TERMINAL_STATES.has(state));
}

export function controlActionLabel(
  action: WorkbenchTaskControlAction | null | undefined,
): string {
  if (action === "pause") return "暂停";
  if (action === "resume") return "继续";
  if (action === "cancel") return "取消";
  return "操作";
}

export function controlAcknowledgementMessage(
  action: WorkbenchTaskControlAction,
  state: string,
): string {
  if (action === "pause") {
    if (state === "PAUSING") return "已受理暂停：暂停中，等待在途工作结清。";
    if (state === "PAUSED") return "已受理暂停：已暂停。";
  }
  if (action === "resume") {
    if (state === "QUEUED") return "已受理继续：已排队，等待执行。";
    if (state === "RUNNING") return "已受理继续：运行中。";
  }
  if (action === "cancel") {
    if (state === "CANCELLING") return "已受理取消：取消中。";
    if (state === "CANCELLED") return "已受理取消：已取消。";
  }
  return `已受理${controlActionLabel(action)}：${taskStateLabel(state)}。`;
}

export function controlHintForEntry(entry: WorkbenchControlEntry): string {
  if (entry.phase === "submitting" && entry.action) {
    return `正在提交${controlActionLabel(entry.action)}…`;
  }
  if (entry.phase !== "accepted") return "";
  if (entry.action === "resume" && entry.receiptState === "QUEUED") {
    return "已排队，等待执行";
  }
  if (entry.action === "pause" && entry.receiptState === "PAUSING") {
    return "暂停中，等待在途工作结清";
  }
  if (entry.action === "cancel" && entry.receiptState === "CANCELLING") {
    return "取消中，等待在途工作结束";
  }
  return "";
}

function controlledState(
  taskId: string,
  currentState: string,
  entries: Record<string, WorkbenchControlEntry>,
): string {
  const next = entries[taskId]?.receiptState;
  return next && next !== currentState ? next : currentState;
}

export function applyWorkbenchControlToTree(
  tree: WorkbenchTreePayload,
  entries: Record<string, WorkbenchControlEntry>,
): WorkbenchTreePayload {
  if (!Object.values(entries).some((entry) => entry.receiptState)) return tree;
  let changed = false;
  const nodes = tree.nodes.map((node) => {
    if (node.node_type !== "task") return node;
    const current = node.current_run;
    const sample = node.latest_sample_run;
    const currentState = current
      ? controlledState(current.task_id, current.state, entries)
      : null;
    const sampleState = sample
      ? controlledState(sample.task_id, sample.state, entries)
      : null;
    const nextCurrent =
      current && currentState !== current.state
        ? { ...current, state: currentState ?? current.state }
        : current;
    const nextSample =
      sample && sampleState !== sample.state
        ? { ...sample, state: sampleState ?? sample.state }
        : sample;
    if (nextCurrent === current && nextSample === sample) return node;
    changed = true;
    return { ...node, current_run: nextCurrent, latest_sample_run: nextSample };
  });
  if (!changed) return tree;
  return { ...tree, nodes: applyGroupRunningCounts(nodes) };
}

export function applyWorkbenchControlToRecent(
  page: WorkbenchRecentPage,
  entries: Record<string, WorkbenchControlEntry>,
): WorkbenchRecentPage {
  if (!Object.values(entries).some((entry) => entry.receiptState)) return page;
  let changed = false;
  const items = page.items.map((item) => {
    const nextState = controlledState(item.task_id, item.state, entries);
    if (nextState === item.state) return item;
    changed = true;
    return { ...item, state: nextState };
  });
  return changed ? { ...page, items } : page;
}
