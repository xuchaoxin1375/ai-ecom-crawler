import { getJson, query, sendJson } from "./apiCore";

import type {
  RuleCatalog,
  RuleSourceResponse,
  TaskRuleActivationRecord,
  TrashItem,
  TrashKind,
  TrashListResponse,
  TrashSettings,
  TrashStatus,
  TrashSummary,
  WorkbenchAttachUnassignedResult,
  WorkbenchBulkCleanupPreview,
  WorkbenchCleanupActionRequest,
  WorkbenchCleanupResult,
  WorkbenchClonePreview,
  WorkbenchCloneRequest,
  WorkbenchCloneResult,
  WorkbenchDefinition,
  WorkbenchDefinitionCleanupPreview,
  WorkbenchGroupCleanupPreview,
  WorkbenchNode,
  WorkbenchProgressPayload,
  WorkbenchRecentPage,
  WorkbenchRunAttachResponse,
  WorkbenchRunCleanupPreview,
  WorkbenchRunConfig,
  WorkbenchRunConfigResult,
  WorkbenchRunConfigUpdate,
  WorkbenchStartPreview,
  WorkbenchStartResponse,
  WorkbenchStatePayload,
  WorkbenchTaskCreateRequest,
  WorkbenchTaskDetail,
  WorkbenchTaskRulesResponse,
  WorkbenchTaskUpdateRequest,
  WorkbenchTreePayload,
} from "./apiTypes";

export function getWorkbenchTree(signal?: AbortSignal): Promise<WorkbenchTreePayload> {
  return getJson<WorkbenchTreePayload>("/api/workbench/tree", signal);
}

export function getWorkbenchState(
  signal?: AbortSignal,
  nodeId?: string,
): Promise<WorkbenchStatePayload> {
  const query = nodeId ? `?node_id=${encodeURIComponent(nodeId)}` : "";
  return getJson<WorkbenchStatePayload>(
    `/api/workbench/state${query}`,
    signal,
    "no-cache",
  );
}

export function getWorkbenchProgress(taskIds: string[], signal?: AbortSignal) {
  const batches: Array<Promise<WorkbenchProgressPayload>> = [];
  for (let offset = 0; offset < taskIds.length; offset += 100) {
    const query = new URLSearchParams();
    for (const id of taskIds.slice(offset, offset + 100)) query.append("task_id", id);
    batches.push(
      getJson<WorkbenchProgressPayload>(`/api/workbench/progress?${query}`, signal),
    );
  }
  return Promise.all(batches);
}

export function getWorkbenchTaskDetail(
  nodeId: string,
  signal?: AbortSignal,
  limit = 50,
): Promise<WorkbenchTaskDetail> {
  const query = new URLSearchParams({ limit: String(limit) });
  return getJson<WorkbenchTaskDetail>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}?${query.toString()}`,
    signal,
  );
}

export function getWorkbenchTaskRuleSource(
  nodeId: string,
  signal?: AbortSignal,
): Promise<RuleSourceResponse> {
  return getJson<RuleSourceResponse>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/rule-source`,
    signal,
  );
}

export function getRules(signal?: AbortSignal): Promise<RuleCatalog> {
  return getJson<RuleCatalog>("/api/rules", signal);
}

export function createWorkbenchGroup(body: {
  name: string;
  parent_id?: string | null;
}): Promise<{ node: WorkbenchNode }> {
  return sendJson<{ node: WorkbenchNode }>("/api/workbench/groups", "POST", body);
}

export function renameWorkbenchNode(
  nodeId: string,
  name: string,
): Promise<{ node: WorkbenchNode }> {
  return sendJson<{ node: WorkbenchNode }>(
    `/api/workbench/nodes/${encodeURIComponent(nodeId)}`,
    "PATCH",
    { name },
  );
}

export function moveWorkbenchNode(
  nodeId: string,
  body: {
    parent_id: string | null;
    after_node_id?: string | null;
    before_node_id?: string | null;
  },
): Promise<{ node: WorkbenchNode }> {
  return sendJson<{ node: WorkbenchNode }>(
    `/api/workbench/nodes/${encodeURIComponent(nodeId)}/move`,
    "POST",
    body,
  );
}

export function dissolveWorkbenchGroup(
  nodeId: string,
): Promise<{ node_id: string; dissolved: boolean; moved: number }> {
  return sendJson<{ node_id: string; dissolved: boolean; moved: number }>(
    `/api/workbench/groups/${encodeURIComponent(nodeId)}`,
    "DELETE",
  );
}

export function createWorkbenchTask(
  body: WorkbenchTaskCreateRequest,
): Promise<{ node: WorkbenchNode; definition: WorkbenchDefinition }> {
  return sendJson<{ node: WorkbenchNode; definition: WorkbenchDefinition }>(
    "/api/workbench/tasks",
    "POST",
    body,
  );
}

export function updateWorkbenchTask(
  nodeId: string,
  body: WorkbenchTaskUpdateRequest,
): Promise<{
  definition: WorkbenchDefinition;
  node: WorkbenchNode;
  url_changed: boolean;
}> {
  return sendJson<{
    definition: WorkbenchDefinition;
    node: WorkbenchNode;
    url_changed: boolean;
  }>(`/api/workbench/tasks/${encodeURIComponent(nodeId)}`, "PATCH", body);
}

export function getWorkbenchTaskRules(
  nodeId: string,
  signal?: AbortSignal,
): Promise<WorkbenchTaskRulesResponse> {
  return getJson<WorkbenchTaskRulesResponse>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/rules`,
    signal,
  );
}

export function activateWorkbenchTaskRule(
  nodeId: string,
  body: {
    request_id: string;
    rule_version: string;
    expected_current_version?: string | null;
    expected_current_sha256?: string | null;
    feedback_id?: string | null;
    reason?: string | null;
    actor?: string | null;
  },
): Promise<{
  activated: boolean;
  task: WorkbenchTaskRulesResponse;
  activation: TaskRuleActivationRecord;
}> {
  return sendJson<{
    activated: boolean;
    task: WorkbenchTaskRulesResponse;
    activation: TaskRuleActivationRecord;
  }>(`/api/workbench/tasks/${encodeURIComponent(nodeId)}/rule/activate`, "POST", body);
}

export function switchWorkbenchTaskRule(
  nodeId: string,
  body: {
    request_id: string;
    rule_version: string;
    expected_current_version?: string | null;
    expected_current_sha256?: string | null;
    reason?: string | null;
    actor?: string | null;
  },
): Promise<{
  switched: boolean;
  task: WorkbenchTaskRulesResponse;
  activation: TaskRuleActivationRecord;
}> {
  return sendJson<{
    switched: boolean;
    task: WorkbenchTaskRulesResponse;
    activation: TaskRuleActivationRecord;
  }>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/rule/switch-current`,
    "POST",
    body,
  );
}

export function restoreWorkbenchTaskRule(
  nodeId: string,
  body: {
    request_id: string;
    expected_current_version?: string | null;
    expected_current_sha256?: string | null;
    reason?: string | null;
    actor?: string | null;
  },
): Promise<{
  restored: boolean;
  task: WorkbenchTaskRulesResponse;
  activation: TaskRuleActivationRecord;
}> {
  return sendJson<{
    restored: boolean;
    task: WorkbenchTaskRulesResponse;
    activation: TaskRuleActivationRecord;
  }>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/rule/restore-previous`,
    "POST",
    body,
  );
}

export function clearWorkbenchTaskData(
  nodeId: string,
  body: {
    request_id: string;
    reason?: string | null;
    actor?: string | null;
  },
): Promise<{
  cleared: boolean;
  dataset_reset_at: string | null;
  cleanup: Record<string, unknown>;
}> {
  return sendJson<{
    cleared: boolean;
    dataset_reset_at: string | null;
    cleanup: Record<string, unknown>;
  }>(`/api/workbench/tasks/${encodeURIComponent(nodeId)}/data/clear`, "POST", body);
}

export function getWorkbenchClonePreview(
  nodeId: string,
  signal?: AbortSignal,
): Promise<WorkbenchClonePreview> {
  return getJson<WorkbenchClonePreview>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/clone-preview`,
    signal,
  );
}

export function cloneWorkbenchTask(
  nodeId: string,
  body: WorkbenchCloneRequest,
): Promise<WorkbenchCloneResult> {
  return sendJson<WorkbenchCloneResult>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/clone`,
    "POST",
    body,
  );
}

export function attachWorkbenchRun(
  taskId: string,
  body: { parent_id?: string | null; name?: string | null },
): Promise<WorkbenchRunAttachResponse> {
  return sendJson<WorkbenchRunAttachResponse>(
    `/api/workbench/runs/${encodeURIComponent(taskId)}/attach`,
    "POST",
    body,
  );
}

export function getWorkbenchRunConfig(
  taskId: string,
  signal?: AbortSignal,
): Promise<WorkbenchRunConfig> {
  return getJson<WorkbenchRunConfig>(
    `/api/workbench/runs/${encodeURIComponent(taskId)}/config`,
    signal,
  );
}

export function updateWorkbenchRunConfig(
  taskId: string,
  body: WorkbenchRunConfigUpdate,
): Promise<WorkbenchRunConfigResult> {
  return sendJson<WorkbenchRunConfigResult>(
    `/api/workbench/runs/${encodeURIComponent(taskId)}/config`,
    "PATCH",
    body,
  );
}

export function attachUnassignedWorkbenchRuns(): Promise<WorkbenchAttachUnassignedResult> {
  return sendJson<WorkbenchAttachUnassignedResult>(
    "/api/workbench/defaults/attach-unassigned",
    "POST",
    {},
  );
}

export function getWorkbenchStartPreview(
  nodeId: string,
  options: { sample_url?: string; rule_version?: string } = {},
  signal?: AbortSignal,
): Promise<WorkbenchStartPreview> {
  return getJson<WorkbenchStartPreview>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/start-preview${query({
      sample_url: options.sample_url,
      rule_version: options.rule_version,
    })}`,
    signal,
  );
}

export function startWorkbenchTask(
  nodeId: string,
  body?: {
    request_id?: string;
    sample_url?: string;
    seed_urls?: string[];
    rule_version?: string;
    acknowledge_stale?: boolean;
    acknowledge_historical?: boolean;
    acknowledge_unlimited?: boolean;
  },
): Promise<WorkbenchStartResponse> {
  return sendJson<WorkbenchStartResponse>(
    `/api/workbench/tasks/${encodeURIComponent(nodeId)}/start`,
    "POST",
    body ?? {},
  );
}

export function getWorkbenchRecent(
  params: {
    scope?: "recent" | "running" | "removed";
    q?: string;
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal,
): Promise<WorkbenchRecentPage> {
  return getJson<WorkbenchRecentPage>(
    `/api/workbench/recent${query({
      scope: params.scope,
      q: params.q,
      limit: params.limit ?? 100,
      offset: params.offset ?? 0,
    })}`,
    signal,
  );
}

export function dismissWorkbenchRecent(
  taskId: string,
): Promise<{ task_id: string; dismissed: boolean }> {
  return sendJson<{ task_id: string; dismissed: boolean }>(
    `/api/workbench/recent/${encodeURIComponent(taskId)}/dismiss`,
    "POST",
  );
}

export function dismissWorkbenchRecentBulk(
  taskIds: string[],
): Promise<{ task_ids: string[]; dismissed: boolean }> {
  return sendJson<{ task_ids: string[]; dismissed: boolean }>(
    "/api/workbench/recent/dismiss",
    "POST",
    { task_ids: taskIds },
  );
}

export function restoreWorkbenchRecent(
  taskId: string,
): Promise<{ task_id: string; dismissed: boolean }> {
  return sendJson<{ task_id: string; dismissed: boolean }>(
    `/api/workbench/recent/${encodeURIComponent(taskId)}/restore`,
    "POST",
  );
}

export function getWorkbenchNodeCleanup(
  nodeId: string,
  signal?: AbortSignal,
): Promise<WorkbenchDefinitionCleanupPreview | WorkbenchGroupCleanupPreview> {
  return getJson<WorkbenchDefinitionCleanupPreview | WorkbenchGroupCleanupPreview>(
    `/api/workbench/nodes/${encodeURIComponent(nodeId)}/cleanup-preview`,
    signal,
  );
}

export function deleteWorkbenchNode(
  nodeId: string,
  body: { purge_runs: boolean; purge_feedback?: boolean },
): Promise<WorkbenchCleanupResult> {
  return sendJson<WorkbenchCleanupResult>(
    `/api/workbench/nodes/${encodeURIComponent(nodeId)}/delete`,
    "POST",
    body,
  );
}

export function getTaskCleanup(
  taskId: string,
  signal?: AbortSignal,
): Promise<WorkbenchRunCleanupPreview> {
  return getJson<WorkbenchRunCleanupPreview>(
    `/api/tasks/${encodeURIComponent(taskId)}/cleanup-preview`,
    signal,
  );
}

export function purgeTask(
  taskId: string,
  body: { purge_feedback?: boolean } = {},
): Promise<WorkbenchCleanupResult> {
  return sendJson<WorkbenchCleanupResult>(
    `/api/tasks/${encodeURIComponent(taskId)}/purge`,
    "POST",
    body,
  );
}

export function cleanupWorkbenchNode(
  nodeId: string,
  body: WorkbenchCleanupActionRequest,
): Promise<WorkbenchCleanupResult> {
  return sendJson<WorkbenchCleanupResult>(
    `/api/workbench/nodes/${encodeURIComponent(nodeId)}/cleanup`,
    "POST",
    body,
  );
}

export function cleanupTask(
  taskId: string,
  body: WorkbenchCleanupActionRequest,
): Promise<WorkbenchCleanupResult> {
  return sendJson<WorkbenchCleanupResult>(
    `/api/tasks/${encodeURIComponent(taskId)}/cleanup`,
    "POST",
    body,
  );
}

export function getBulkRunCleanupPreview(
  taskIds: string[],
): Promise<WorkbenchBulkCleanupPreview> {
  return sendJson<WorkbenchBulkCleanupPreview>(
    "/api/tasks/bulk/cleanup-preview",
    "POST",
    { task_ids: taskIds },
  );
}

export function cleanupBulkRuns(
  taskIds: string[],
  body: WorkbenchCleanupActionRequest,
): Promise<WorkbenchCleanupResult> {
  return sendJson<WorkbenchCleanupResult>("/api/tasks/bulk/cleanup", "POST", {
    ...body,
    task_ids: taskIds,
  });
}

export function getBulkTaskCleanupPreview(
  nodeIds: string[],
): Promise<WorkbenchBulkCleanupPreview> {
  return sendJson<WorkbenchBulkCleanupPreview>(
    "/api/workbench/bulk/cleanup-preview",
    "POST",
    { node_ids: nodeIds },
  );
}

export function cleanupBulkTasks(
  nodeIds: string[],
  body: WorkbenchCleanupActionRequest,
): Promise<WorkbenchCleanupResult> {
  return sendJson<WorkbenchCleanupResult>("/api/workbench/bulk/cleanup", "POST", {
    ...body,
    node_ids: nodeIds,
  });
}

export function getTrash(
  options: { kind?: TrashKind; status?: TrashStatus } = {},
  signal?: AbortSignal,
): Promise<TrashListResponse> {
  const params = new URLSearchParams();
  if (options.kind) params.set("kind", options.kind);
  if (options.status) params.set("status", options.status);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return getJson<TrashListResponse>(`/api/trash${suffix}`, signal);
}

export function getTrashSummary(signal?: AbortSignal): Promise<TrashSummary> {
  return getJson<TrashSummary>("/api/trash/summary", signal);
}

export function saveTrashSettings(body: TrashSettings): Promise<TrashSummary> {
  return sendJson<TrashSummary>("/api/trash/settings", "PUT", body);
}

export function restoreTrashItem(
  trashId: string,
): Promise<{ restored: boolean; item: TrashItem | null; warnings: string[] }> {
  return sendJson<{ restored: boolean; item: TrashItem | null; warnings: string[] }>(
    `/api/trash/${encodeURIComponent(trashId)}/restore`,
    "POST",
    {},
  );
}

export function purgeTrashItem(
  trashId: string,
): Promise<{ purged: boolean; item: TrashItem | null }> {
  return sendJson<{ purged: boolean; item: TrashItem | null }>(
    `/api/trash/${encodeURIComponent(trashId)}/purge`,
    "POST",
    {},
  );
}

export function emptyTrash(
  confirm: string,
): Promise<{ purged: number; bytes: number; errors: string[] }> {
  return sendJson<{ purged: number; bytes: number; errors: string[] }>(
    "/api/trash/empty",
    "POST",
    { confirm },
  );
}
