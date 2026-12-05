import type {
  WorkbenchNode,
  WorkbenchRecentPage,
  WorkbenchStateNode,
  WorkbenchStatePayload,
  WorkbenchStateRun,
  WorkbenchTaskDetail,
  WorkbenchTaskRun,
  WorkbenchTreePayload,
} from "../../lib/api";

export interface WorkbenchTreeMerge {
  tree: WorkbenchTreePayload;
  newRunIds: string[];
  newBuildIds: string[];
}

export interface WorkbenchDetailMerge {
  detail: WorkbenchTaskDetail;
  newRunIds: string[];
  newBuildIds: string[];
}

function mergeRunState(
  run: WorkbenchStateRun | null,
  previous:
    | { task_id: string; state: string; outcome: string | null; updated_at: string }
    | null
    | undefined,
): WorkbenchStateRun | null {
  if (!run) return null;
  if (!previous || previous.task_id !== run.task_id) return run;
  return { ...previous, ...run };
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
): WorkbenchTreeMerge {
  const stateById = new Map(payload.nodes.map((node) => [node.node_id, node]));
  const newRunIds: string[] = [];
  const newBuildIds: string[] = [];
  const nodes = tree.nodes.map((node) => {
    if (node.node_type !== "task") return node;
    const state = stateById.get(node.node_id);
    if (!state) return node;
    if (state.current_run && state.current_run.task_id !== node.current_run?.task_id) {
      newRunIds.push(state.current_run.task_id);
    }
    if (
      state.latest_sample_run &&
      state.latest_sample_run.task_id !== node.latest_sample_run?.task_id
    ) {
      newRunIds.push(state.latest_sample_run.task_id);
    }
    if (state.build && state.build.build_id !== node.build?.build_id) {
      newBuildIds.push(state.build.build_id);
    }
    const current_run = state.current_run
      ? node.current_run?.task_id === state.current_run.task_id
        ? {
            ...node.current_run,
            ...mergeRunState(state.current_run, node.current_run)!,
          }
        : node.current_run
      : node.current_run
        ? null
        : null;
    const latest_sample_run = state.latest_sample_run
      ? node.latest_sample_run?.task_id === state.latest_sample_run.task_id
        ? {
            ...node.latest_sample_run,
            ...mergeRunState(state.latest_sample_run, node.latest_sample_run)!,
          }
        : node.latest_sample_run
      : null;
    const build = state.build
      ? node.build?.build_id === state.build.build_id
        ? { ...node.build, ...state.build }
        : { ...state.build }
      : node.build;
    return { ...node, current_run, latest_sample_run, build };
  });
  return {
    tree: { nodes: applyGroupRunningCounts(nodes) },
    newRunIds,
    newBuildIds,
  };
}

function applyGroupRunningCounts(nodes: WorkbenchNode[]): WorkbenchNode[] {
  const byId = new Map(nodes.map((node) => [node.node_id, node]));
  const running = new Map<string, number>();
  for (const node of nodes) {
    if (node.node_type !== "task" || node.current_run?.state !== "RUNNING") {
      continue;
    }
    let parent = node.parent_id;
    const seen = new Set<string>();
    while (parent && !seen.has(parent)) {
      seen.add(parent);
      running.set(parent, (running.get(parent) ?? 0) + 1);
      parent = byId.get(parent)?.parent_id ?? null;
    }
  }
  return nodes.map((node) =>
    node.node_type === "group"
      ? { ...node, running_count: running.get(node.node_id) ?? 0 }
      : node,
  );
}

export function mergeWorkbenchRecent(
  page: WorkbenchRecentPage,
  payload: WorkbenchStatePayload,
): WorkbenchRecentPage {
  const byTask = new Map<string, WorkbenchStateRun>();
  for (const node of payload.nodes) {
    if (node.current_run) byTask.set(node.current_run.task_id, node.current_run);
    if (node.latest_sample_run)
      byTask.set(node.latest_sample_run.task_id, node.latest_sample_run);
  }
  return {
    ...page,
    items: page.items.map((item) => {
      const state = byTask.get(item.task_id);
      return state
        ? {
            ...item,
            state: state.state,
            outcome: state.outcome,
            updated_at: state.updated_at,
          }
        : item;
    }),
  };
}

function updateTaskRun(
  run: WorkbenchTaskRun | null | undefined,
  state: WorkbenchStateRun | null,
): WorkbenchTaskRun | null {
  if (!run || !state || run.task_id !== state.task_id) return run ?? null;
  return {
    ...run,
    state: state.state,
    outcome: state.outcome,
    updated_at: state.updated_at,
  };
}

export function mergeWorkbenchTaskDetail(
  detail: WorkbenchTaskDetail,
  state: WorkbenchStateNode,
): WorkbenchDetailMerge {
  const newRunIds: string[] = [];
  const newBuildIds: string[] = [];
  const runIds = new Set(detail.runs.map((run) => run.task_id));
  if (state.current_run && !runIds.has(state.current_run.task_id)) {
    newRunIds.push(state.current_run.task_id);
  }
  if (state.latest_sample_run && !runIds.has(state.latest_sample_run.task_id)) {
    newRunIds.push(state.latest_sample_run.task_id);
  }
  if (state.build && state.build.build_id !== detail.build?.build_id) {
    newBuildIds.push(state.build.build_id);
  }
  const runs = detail.runs.map((run) => {
    if (state.current_run?.task_id === run.task_id) {
      return updateTaskRun(run, state.current_run)!;
    }
    if (state.latest_sample_run?.task_id === run.task_id) {
      return updateTaskRun(run, state.latest_sample_run)!;
    }
    return run;
  });
  return {
    detail: {
      ...detail,
      build:
        state.build && detail.build?.build_id === state.build.build_id
          ? { ...detail.build, ...state.build }
          : detail.build,
      runs,
      current_run: updateTaskRun(detail.current_run, state.current_run),
      latest_production_run: updateTaskRun(
        detail.latest_production_run,
        state.current_run,
      ),
      latest_sample_run: updateTaskRun(
        detail.latest_sample_run,
        state.latest_sample_run,
      ),
    },
    newRunIds,
    newBuildIds,
  };
}
