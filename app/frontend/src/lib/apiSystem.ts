import { apiError, getJson, query, redirectToLogin, sendJson } from "./apiCore";

import type {
  BuildTraceSettings,
  CollectionPolicy,
  CollectionPolicyResponse,
  Health,
  ImageProxySettings,
  LoginResponse,
  LogoutResponse,
  OrphanProfileCleanupResult,
  OrphanProfilePreview,
  PagePreviewResult,
  PagePreviewSource,
  PreferencesBundle,
  PreferenceSection,
  PreferencesImportResult,
  PreferencesSnapshot,
  PreferencesValidation,
  PreviewSettings,
  RuleTrialResult,
  RuleTrialScope,
  SystemAccessResponse,
  SystemCollectionSlots,
  SystemInfo,
  SystemMetrics,
  SystemMonitor,
  SystemStorageScan,
  SystemTokenResponse,
} from "./apiTypes";

export function getHealth(signal?: AbortSignal): Promise<Health> {
  return getJson<Health>("/api/health", signal);
}

export function getSystemInfo(signal?: AbortSignal): Promise<SystemInfo> {
  return getJson<SystemInfo>("/api/system", signal);
}

export function getSystemMetrics(signal?: AbortSignal): Promise<SystemMetrics> {
  return getJson<SystemMetrics>("/api/system/metrics", signal);
}

export function getSystemMonitor(signal?: AbortSignal): Promise<SystemMonitor> {
  return getJson<SystemMonitor>("/api/system/monitor", signal);
}

export function getSystemStorageScan(signal?: AbortSignal): Promise<SystemStorageScan> {
  return getJson<SystemStorageScan>("/api/system/monitor/storage", signal);
}

export function startSystemStorageScan(): Promise<SystemStorageScan> {
  return sendJson<SystemStorageScan>("/api/system/monitor/storage-scan", "POST");
}

export function getOrphanProfilePreview(
  signal?: AbortSignal,
): Promise<OrphanProfilePreview> {
  return getJson<OrphanProfilePreview>("/api/system/monitor/orphan-profiles", signal);
}

export function cleanupOrphanProfiles(
  targets: Array<{ task_id: string; dirname: string }>,
): Promise<OrphanProfileCleanupResult> {
  return sendJson<OrphanProfileCleanupResult>(
    "/api/system/monitor/orphan-profiles/cleanup",
    "POST",
    { confirm: true, targets },
  );
}

export function getCollectionPolicy(
  signal?: AbortSignal,
): Promise<CollectionPolicyResponse> {
  return getJson<CollectionPolicyResponse>("/api/system/collection-policy", signal);
}

export function setCollectionPolicy(
  policy: CollectionPolicy,
): Promise<CollectionPolicyResponse> {
  return sendJson<CollectionPolicyResponse>(
    "/api/system/collection-policy",
    "PUT",
    policy,
  );
}

export function getImageProxy(signal?: AbortSignal): Promise<ImageProxySettings> {
  return getJson<ImageProxySettings>("/api/system/image-proxy", signal);
}

export function getPagePreview(
  input: { url: string; taskId?: string | null; source?: PagePreviewSource },
  signal?: AbortSignal,
): Promise<PagePreviewResult> {
  return getJson<PagePreviewResult>(
    `/api/page-preview${query({
      url: input.url,
      task_id: input.taskId ?? undefined,
      source: input.source ?? "auto",
    })}`,
    signal,
  );
}

export function testTaskRule(input: {
  taskId: string;
  url: string;
  fetchedAt: string;
  archiveSha256: string;
  showValues: boolean;
  scope?: RuleTrialScope;
}): Promise<RuleTrialResult> {
  return sendJson<RuleTrialResult>(
    `/api/tasks/${encodeURIComponent(input.taskId)}/rule-test`,
    "POST",
    {
      url: input.url,
      fetched_at: input.fetchedAt,
      archive_sha256: input.archiveSha256,
      show_values: input.showValues,
      scope: input.scope ?? "product",
    },
  );
}

export function setImageProxy(
  settings: Pick<ImageProxySettings, "mode" | "proxy">,
): Promise<ImageProxySettings> {
  return sendJson<ImageProxySettings>("/api/system/image-proxy", "PUT", settings);
}

export function getPreviewSettings(signal?: AbortSignal): Promise<PreviewSettings> {
  return getJson<PreviewSettings>("/api/system/preview-settings", signal);
}

export function setPreviewSettings(
  settings: PreviewSettings,
): Promise<PreviewSettings> {
  return sendJson<PreviewSettings>("/api/system/preview-settings", "PUT", settings);
}

export function getBuildTraceSettings(
  signal?: AbortSignal,
): Promise<BuildTraceSettings> {
  return getJson<BuildTraceSettings>("/api/system/build-trace-settings", signal);
}

export function setBuildTraceSettings(
  settings: BuildTraceSettings,
): Promise<BuildTraceSettings> {
  return sendJson<BuildTraceSettings>(
    "/api/system/build-trace-settings",
    "PUT",
    settings,
  );
}

export function getPreferences(signal?: AbortSignal): Promise<PreferencesSnapshot> {
  return getJson<PreferencesSnapshot>("/api/system/preferences", signal);
}

export async function exportPreferences(
  sections: PreferenceSection[],
): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(
    `/api/system/preferences/export${query({ include: sections.join(",") })}`,
    {
      credentials: "same-origin",
      cache: "no-store",
      headers: {
        Accept: "application/json",
        "X-Requested-With": "XMLHttpRequest",
      },
    },
  );
  if (!response.ok) {
    if (response.status === 401) redirectToLogin();
    throw await apiError(response);
  }
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? "ai-ecom-crawler-preferences.json",
  };
}

export function validatePreferences(
  bundle: PreferencesBundle,
  sections: PreferenceSection[],
): Promise<PreferencesValidation> {
  return sendJson<PreferencesValidation>("/api/system/preferences/validate", "POST", {
    bundle,
    sections,
  });
}

export function importPreferences(
  bundle: PreferencesBundle,
  sections: PreferenceSection[],
): Promise<PreferencesImportResult> {
  return sendJson<PreferencesImportResult>("/api/system/preferences/import", "POST", {
    bundle,
    sections,
  });
}

export function setSystemCollectionSlots(
  maxTasks: number | null,
): Promise<SystemCollectionSlots> {
  return sendJson<SystemCollectionSlots>("/api/system/collection-slots", "PUT", {
    max_tasks: maxTasks,
  });
}

export function setSystemBuildSlots(
  maxTasks: number | null,
): Promise<SystemCollectionSlots> {
  return sendJson<SystemCollectionSlots>("/api/system/build-slots", "PUT", {
    max_tasks: maxTasks,
  });
}

export function setSystemAccess(lanEnabled: boolean): Promise<SystemAccessResponse> {
  return sendJson<SystemAccessResponse>("/api/system/access", "PUT", {
    lan_enabled: lanEnabled,
  });
}

export function setSystemDevNoAuth(enabled: boolean): Promise<SystemAccessResponse> {
  return sendJson<SystemAccessResponse>("/api/system/access/dev-no-auth", "PUT", {
    enabled,
  });
}

export function rotateSystemToken(): Promise<SystemTokenResponse> {
  return sendJson<SystemTokenResponse>("/api/system/access/token", "POST");
}

export function setSystemToken(token: string): Promise<SystemTokenResponse> {
  return sendJson<SystemTokenResponse>("/api/system/access/token", "POST", {
    token,
  });
}

export function loginWithKey(key: string): Promise<LoginResponse> {
  return sendJson<LoginResponse>("/api/auth/login", "POST", { key });
}

export function logout(): Promise<LogoutResponse> {
  return sendJson<LogoutResponse>("/api/auth/logout", "POST");
}

export function diagnosticsUrl(
  params: { taskId?: string; buildId?: string } = {},
): string {
  return `/api/system/diagnostics${query({
    task_id: params.taskId,
    build_id: params.buildId,
  })}`;
}

export async function downloadDiagnostics(
  params: { taskId?: string; buildId?: string } = {},
): Promise<{ blob: Blob; filename: string }> {
  const response = await fetch(diagnosticsUrl(params), {
    credentials: "same-origin",
    cache: "no-store",
    headers: {
      Accept: "application/zip",
      "X-Requested-With": "XMLHttpRequest",
    },
  });
  if (!response.ok) {
    if (response.status === 401) redirectToLogin();
    throw await apiError(response);
  }
  const disposition = response.headers.get("content-disposition") ?? "";
  const match = /filename="([^"]+)"/.exec(disposition);
  return {
    blob: await response.blob(),
    filename: match?.[1] ?? "ai-ecom-crawler-diagnostics.zip",
  };
}
