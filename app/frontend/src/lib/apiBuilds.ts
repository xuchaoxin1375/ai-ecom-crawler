import { getJson, sendJson } from "./apiCore";

import type {
  AvailableBuildModelsResponse,
  BuildConfig,
  BuildDeletePreview,
  BuildDeleteResult,
  BuildEfficiency,
  BuildListItem,
  BuildListResponse,
  BuildMessages,
  BuildModelHealth,
  BuildResponse,
  BulkBuildControlAction,
  BulkBuildControlResult,
  OnboardingBudget,
  SessionLink,
} from "./apiTypes";

export const DEFAULT_BUILD_SECONDS = 1200;

export function rebuildBuild(
  buildId: string,
  requestId?: string,
  maxSeconds = DEFAULT_BUILD_SECONDS,
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/rebuild`,
    "POST",
    {
      ...(requestId ? { request_id: requestId } : {}),
      max_seconds: maxSeconds,
      max_total_seconds: maxSeconds,
    },
  );
}

export function rewriteBuild(
  buildId: string,
  requestId?: string,
  maxSeconds = DEFAULT_BUILD_SECONDS,
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/rewrite`,
    "POST",
    {
      ...(requestId ? { request_id: requestId } : {}),
      max_seconds: maxSeconds,
      max_total_seconds: maxSeconds,
    },
  );
}

export function repairCandidateBuild(
  buildId: string,
  requestId?: string,
  contextMode: "none" | "replay" | "fork" = "replay",
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/repair-candidate`,
    "POST",
    {
      ...(requestId ? { request_id: requestId } : {}),
      context_mode: contextMode,
    },
  );
}

export function getBuild(
  buildId: string,
  signal?: AbortSignal,
): Promise<BuildResponse> {
  return getJson<BuildResponse>(`/api/builds/${encodeURIComponent(buildId)}`, signal);
}

export function getBuildEfficiency(
  buildId: string,
  signal?: AbortSignal,
): Promise<BuildEfficiency> {
  return getJson<BuildEfficiency>(
    `/api/builds/${encodeURIComponent(buildId)}/efficiency`,
    signal,
  );
}

export function getBuildSessionLink(
  buildId: string,
  signal?: AbortSignal,
): Promise<SessionLink> {
  return getJson<SessionLink>(
    `/api/builds/${encodeURIComponent(buildId)}/session-link`,
    signal,
  );
}

export function getBuilds(
  params: {
    siteKey?: string;
    originTaskId?: string;
    state?: string;
    limit?: number;
  } = {},
  signal?: AbortSignal,
): Promise<BuildListResponse> {
  const search = new URLSearchParams();
  if (params.siteKey) search.set("site_key", params.siteKey);
  if (params.originTaskId) search.set("origin_task_id", params.originTaskId);
  if (params.state) search.set("state", params.state);
  if (params.limit) search.set("limit", String(params.limit));
  const query = search.toString();
  return getJson<BuildListResponse>(`/api/builds${query ? `?${query}` : ""}`, signal);
}

export function getBuildsSummary(
  params: {
    siteKey?: string;
    originTaskId?: string;
    state?: string;
    limit?: number;
  } = {},
  signal?: AbortSignal,
): Promise<{ builds: BuildListItem[] }> {
  const search = new URLSearchParams({ view: "summary" });
  if (params.siteKey) search.set("site_key", params.siteKey);
  if (params.originTaskId) search.set("origin_task_id", params.originTaskId);
  if (params.state) search.set("state", params.state);
  if (params.limit) search.set("limit", String(params.limit));
  return getJson<{ builds: BuildListItem[] }>(
    `/api/builds?${search.toString()}`,
    signal,
  );
}

export function previewBuildDelete(buildIds: string[]): Promise<BuildDeletePreview> {
  return sendJson<BuildDeletePreview>("/api/builds/delete-preview", "POST", {
    build_ids: buildIds,
  });
}

export function batchDeleteBuilds(
  buildIds: string[],
  requestId: string,
): Promise<BuildDeleteResult> {
  return sendJson<BuildDeleteResult>("/api/builds/batch-delete", "POST", {
    build_ids: buildIds,
    request_id: requestId,
    accept_delete: true,
  });
}

export function getBuildMessages(
  buildId: string,
  signal?: AbortSignal,
): Promise<BuildMessages> {
  return getJson<BuildMessages>(
    `/api/builds/${encodeURIComponent(buildId)}/messages`,
    signal,
  );
}

export function buildEventsUrl(buildId: string): string {
  return `/api/builds/${encodeURIComponent(buildId)}/events`;
}

export function getBuildConfig(signal?: AbortSignal): Promise<BuildConfig> {
  return getJson<BuildConfig>("/api/builds/config", signal);
}

export function saveOnboardingBudget(budget?: OnboardingBudget): Promise<BuildConfig> {
  return sendJson<BuildConfig>(
    "/api/builds/config/onboarding-budget",
    budget ? "PUT" : "DELETE",
    budget,
  );
}

export function checkBuildModel(modelRef: string): Promise<BuildModelHealth> {
  return sendJson<BuildModelHealth>("/api/builds/models/check", "POST", {
    model_ref: modelRef,
  });
}

export function getAvailableBuildModels(
  refresh = false,
): Promise<AvailableBuildModelsResponse> {
  return getJson<AvailableBuildModelsResponse>(
    `/api/builds/models/available${refresh ? "?refresh=1" : ""}`,
  );
}

export function updateBuildModels(
  refs: string[],
  defaultRef: string | null = null,
): Promise<BuildConfig> {
  return sendJson<BuildConfig>("/api/builds/config/models", "PUT", {
    refs,
    default_ref: defaultRef,
  });
}

export function resetBuildModels(): Promise<BuildConfig> {
  return sendJson<BuildConfig>("/api/builds/config/models", "DELETE");
}

export function pauseBuild(buildId: string): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/pause`,
    "POST",
  );
}

export function resumeBuild(buildId: string): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/resume`,
    "POST",
  );
}

export function cancelBuild(buildId: string): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/cancel`,
    "POST",
  );
}

export function bulkControlBuilds(
  action: BulkBuildControlAction,
  buildIds: string[],
): Promise<BulkBuildControlResult> {
  return sendJson<BulkBuildControlResult>("/api/builds/bulk/control", "POST", {
    action,
    build_ids: buildIds,
  });
}

export function stopBuild(buildId: string): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/stop`,
    "POST",
  );
}

export function continueBuild(
  buildId: string,
  body: { request_id: string; message: string },
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/continue`,
    "POST",
    body,
  );
}

export function interjectBuild(
  buildId: string,
  body: { message: string },
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/interject`,
    "POST",
    body,
  );
}

export function replyBuildDependency(
  buildId: string,
  requestId: string,
  decision: "once" | "reject",
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/dependencies/${encodeURIComponent(
      requestId,
    )}`,
    "POST",
    { decision },
  );
}

export function replyBuildPermission(
  buildId: string,
  requestId: string,
  decision: "once" | "always" | "reject",
): Promise<BuildResponse> {
  return sendJson<BuildResponse>(
    `/api/builds/${encodeURIComponent(buildId)}/permissions/${encodeURIComponent(
      requestId,
    )}`,
    "POST",
    { decision },
  );
}

export function buildTraceUrl(buildId: string, format: "json" | "md" = "md"): string {
  return `/api/builds/${encodeURIComponent(buildId)}/trace?format=${format}`;
}

export function buildHarnessLogUrl(buildId: string): string {
  return `/api/builds/${encodeURIComponent(buildId)}/harness-log`;
}
