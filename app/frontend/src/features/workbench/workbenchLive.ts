import type {
  WorkbenchNode,
  WorkbenchNodeBuild,
  WorkbenchProgressPayload,
  WorkbenchRecentPage,
  WorkbenchStateBuild,
  WorkbenchStateNode,
  WorkbenchStatePayload,
  WorkbenchStateRun,
  WorkbenchTaskDetail,
  WorkbenchTreePayload,
} from "../../lib/api";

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
) {
  const stateById = new Map(payload.nodes.map((node) => [node.node_id, node]));
  const runs: Array<[string, string]> = [];
  const builds: Array<[string, string]> = [];
  let runningChanged = false;
  const nodes = tree.nodes.map((node) => {
    if (node.node_type !== "task") return node;
    const live = stateById.get(node.node_id);
    if (!live) return node;
    const { runKey, buildKey } = changesForNode(node, live);
    if (runKey) runs.push([node.node_id, runKey]);
    if (buildKey) builds.push([node.node_id, buildKey]);

    const current = node.current_run;
    const sample = node.latest_sample_run;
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

export function mergeWorkbenchProgress(
  tree: WorkbenchTreePayload,
  batches: WorkbenchProgressPayload[],
) {
  const byRun = new Map(
    batches
      .filter((batch) => batch.sampled_at_ms > (tree.progress_sampled_at_ms ?? 0))
      .flatMap((batch) => batch.items.map((item) => [item.task_id, item] as const)),
  );
  if (!byRun.size) return tree;
  let changed = false;
  const nodes = tree.nodes.map((node) => {
    const run = node.current_run;
    const progress = run && byRun.get(run.task_id);
    if (
      !run ||
      !progress ||
      run.state !== progress.state ||
      run.updated_at > progress.updated_at
    ) {
      return node;
    }
    if (
      Object.entries(progress.counts).every(([key, value]) => run.counts[key] === value)
    ) {
      return node;
    }
    changed = true;
    return {
      ...node,
      current_run: { ...run, counts: { ...run.counts, ...progress.counts } },
    };
  });
  return changed ? { ...tree, nodes } : tree;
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
) {
  const byTask = new Map<string, WorkbenchStateRun>();
  for (const node of payload.nodes) {
    if (node.current_run) byTask.set(node.current_run.task_id, node.current_run);
    if (node.latest_sample_run)
      byTask.set(node.latest_sample_run.task_id, node.latest_sample_run);
  }
  const changes: string[] = [];
  const items = page.items.map((item) => {
    const merged = mergeRun(item, byTask.get(item.task_id) ?? null);
    if (merged !== item)
      changes.push(JSON.stringify([merged.task_id, merged.state, merged.outcome]));
    return merged;
  });
  return {
    page: changes.length ? { ...page, items } : page,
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
