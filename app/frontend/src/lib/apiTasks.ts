import { getJson, query, sendJson } from "./apiCore";

import type {
  BulkTaskControlAction,
  BulkTaskControlResult,
  TaskAnalysis,
  TaskCsvPage,
  TaskCsvQuery,
  TaskDataDirectory,
  TaskDiscovery,
  TaskDownloadKind,
  TaskItemPage,
  TaskListParams,
  TaskPage,
  TaskRequestFilter,
  TaskRequestLevel,
  TaskRequestPage,
  TaskSummary,
  TaskUrlStatus,
} from "./apiTypes";

export function getTasks(
  params: TaskListParams = {},
  signal?: AbortSignal,
): Promise<TaskPage> {
  return getJson<TaskPage>(
    `/api/tasks${query({
      state: params.state,
      task_type: params.taskType,
      site_key: params.siteKey,
      q: params.q,
      include_archived: params.includeArchived,
      limit: params.limit ?? 50,
      offset: params.offset,
      sort: params.sort,
      order: params.order,
    })}`,
    signal,
  );
}

export function getTask(taskId: string, signal?: AbortSignal): Promise<TaskSummary> {
  return getJson<TaskSummary>(`/api/tasks/${encodeURIComponent(taskId)}`, signal);
}

export function getTaskAnalysis(
  taskId: string,
  params: {
    windowSeconds?: number | null;
    bucketSeconds?: number | null;
    start?: string | null;
    end?: string | null;
  } = {},
  signal?: AbortSignal,
): Promise<TaskAnalysis> {
  return getJson<TaskAnalysis>(
    `/api/tasks/${encodeURIComponent(taskId)}/analysis${query({
      window_seconds: params.windowSeconds ?? undefined,
      bucket_seconds: params.bucketSeconds ?? undefined,
      start: params.start ?? undefined,
      end: params.end ?? undefined,
    })}`,
    signal,
  );
}

export function getTaskItems(
  taskId: string,
  kind: "url" | "product",
  limit = 50,
  offset = 0,
  state?: string,
  order: "asc" | "desc" = "asc",
  signal?: AbortSignal,
  includeDescription = false,
  sourceUrl?: string,
  source?: string,
): Promise<TaskItemPage> {
  return getJson<TaskItemPage>(
    `/api/tasks/${encodeURIComponent(taskId)}/items${query({
      kind,
      limit,
      offset,
      state,
      order,
      include_description: includeDescription,
      source_url: sourceUrl,
      source,
    })}`,
    signal,
  );
}

export function getTaskDiscovery(
  taskId: string,
  signal?: AbortSignal,
): Promise<TaskDiscovery> {
  return getJson<TaskDiscovery>(
    `/api/tasks/${encodeURIComponent(taskId)}/discovery`,
    signal,
  );
}

export function getTaskCsv(
  taskId: string,
  params: TaskCsvQuery = {},
  signal?: AbortSignal,
): Promise<TaskCsvPage> {
  const missing = params.missing?.length ? params.missing.join(",") : undefined;
  return getJson<TaskCsvPage>(
    `/api/tasks/${encodeURIComponent(taskId)}/csv${query({
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
      q: params.q?.trim() || undefined,
      field: params.field && params.field !== "all" ? params.field : undefined,
      missing,
      sort: params.sort && params.sort !== "source" ? params.sort : undefined,
      order: params.order && params.order !== "asc" ? params.order : undefined,
    })}`,
    signal,
  );
}

export function getTaskUrlStatus(
  taskId: string,
  url: string,
  signal?: AbortSignal,
): Promise<TaskUrlStatus> {
  return getJson<TaskUrlStatus>(
    `/api/tasks/${encodeURIComponent(taskId)}/url-status${query({ url })}`,
    signal,
  );
}

export function getTaskRequests(
  taskId: string,
  params: {
    limit?: number;
    offset?: number;
    level?: TaskRequestLevel;
    q?: string;
    filters?: TaskRequestFilter[];
    match?: "all" | "any";
    order?: "asc" | "desc";
  } = {},
  signal?: AbortSignal,
): Promise<TaskRequestPage> {
  const level = params.level && params.level !== "all" ? params.level : undefined;
  const filters = params.filters?.length ? JSON.stringify(params.filters) : undefined;
  return getJson<TaskRequestPage>(
    `/api/tasks/${encodeURIComponent(taskId)}/requests${query({
      limit: params.limit ?? 50,
      offset: params.offset ?? 0,
      level,
      q: params.q?.trim() || undefined,
      filter: filters,
      match: filters ? (params.match ?? "all") : undefined,
      order: params.order && params.order !== "desc" ? params.order : undefined,
    })}`,
    signal,
  );
}

async function controlTask(
  taskId: string,
  action: "start" | "pause" | "resume" | "cancel" | "archive" | "restore",
): Promise<TaskSummary> {
  await sendJson<{ accepted?: boolean; state?: string }>(
    `/api/tasks/${encodeURIComponent(taskId)}/${action}`,
    "POST",
  );
  // Control endpoints return an acknowledgement, not the task summary. Read
  // the task back so callers can keep using the full counts/rule payload.
  return getTask(taskId);
}

export function startTask(taskId: string): Promise<TaskSummary> {
  return controlTask(taskId, "start");
}

export function pauseTask(taskId: string): Promise<TaskSummary> {
  return controlTask(taskId, "pause");
}

export function resumeTask(taskId: string): Promise<TaskSummary> {
  return controlTask(taskId, "resume");
}

export function cancelTask(taskId: string): Promise<TaskSummary> {
  return controlTask(taskId, "cancel");
}

export function archiveTask(taskId: string): Promise<TaskSummary> {
  return controlTask(taskId, "archive");
}

export function restoreTask(taskId: string): Promise<TaskSummary> {
  return controlTask(taskId, "restore");
}

export function bulkControlTasks(
  action: BulkTaskControlAction,
  taskIds: string[],
): Promise<BulkTaskControlResult> {
  return sendJson<BulkTaskControlResult>("/api/tasks/bulk/control", "POST", {
    action,
    task_ids: taskIds,
  });
}

export function taskEventsUrl(taskId: string, after?: number | null): string {
  const suffix = after != null ? `?after=${after}` : "";
  return `/api/tasks/${encodeURIComponent(taskId)}/events${suffix}`;
}

export function taskExportUrl(taskId: string, partial = true): string {
  return `/api/tasks/${encodeURIComponent(taskId)}/export${
    partial ? "?partial=true" : ""
  }`;
}

export function taskDownloadUrl(taskId: string, kind: TaskDownloadKind): string {
  return `/api/tasks/${encodeURIComponent(taskId)}/download/${kind}`;
}

export function getTaskDataDirectory(
  taskId: string,
  signal?: AbortSignal,
): Promise<TaskDataDirectory> {
  return getJson<TaskDataDirectory>(
    `/api/tasks/${encodeURIComponent(taskId)}/data-directory`,
    signal,
  );
}

export function openTaskDataDirectory(
  taskId: string,
): Promise<{ opened: boolean; path: string }> {
  return sendJson<{ opened: boolean; path: string }>(
    `/api/tasks/${encodeURIComponent(taskId)}/open-directory`,
    "POST",
  );
}

export function workbenchTaskExportUrl(
  nodeId: string,
  partial = false,
  runId?: string | null,
): string {
  const params = new URLSearchParams();
  if (partial) params.set("partial", "true");
  if (runId) params.set("run_id", runId);
  const query = params.toString();
  return `/api/workbench/tasks/${encodeURIComponent(nodeId)}/export${
    query ? `?${query}` : ""
  }`;
}
