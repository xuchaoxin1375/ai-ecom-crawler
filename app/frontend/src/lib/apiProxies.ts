import { getJson, query, sendJson } from "./apiCore";

import type {
  ProxyActionRequest,
  ProxyActionResponse,
  ProxyConnection,
  ProxyEntriesPayload,
  ProxyGroup,
  ProxyInstancePanel,
  ProxyInstanceStartResponse,
  ProxyInstanceSummary,
  ProxyManualInstanceInput,
  ProxyManualInstanceSummary,
  ProxyMetacubexdStatus,
  ProxyOverview,
  ProxySettingsView,
  ProxySnapshot,
  ProxyWebshareActivityPage,
  ProxyWebshareConfigPreview,
  ProxyWebshareConfigResult,
  ProxyWebshareConfigView,
  ProxyWebshareHealthCheck,
  ProxyWebshareNodeTest,
  ProxyWebshareNodeTestBatch,
  ProxyWebshareSettingsUpdate,
  ProxyWebshareUsage,
  ProxyWebshareView,
} from "./apiTypes";

export function startProxyInstance(
  instanceId: string,
): Promise<ProxyInstanceStartResponse> {
  return sendJson<ProxyInstanceStartResponse>(
    `/api/proxies/instances/${encodeURIComponent(instanceId)}/start`,
    "POST",
  );
}

export function getProxyOverview(signal?: AbortSignal): Promise<ProxyOverview> {
  return getJson<ProxyOverview>("/api/proxies/overview", signal);
}

export function getProxyEntries(signal?: AbortSignal): Promise<ProxyEntriesPayload> {
  return getJson<ProxyEntriesPayload>("/api/proxies/entries", signal);
}

export function getProxyInstances(
  refresh = false,
  signal?: AbortSignal,
): Promise<{ instances: ProxyInstanceSummary[] }> {
  return getJson<{ instances: ProxyInstanceSummary[] }>(
    `/api/proxies/instances${query({ refresh })}`,
    signal,
  );
}

export function getProxyInstance(
  instanceId: string,
  signal?: AbortSignal,
): Promise<ProxySnapshot> {
  return getJson<ProxySnapshot>(
    `/api/proxies/instances/${encodeURIComponent(instanceId)}`,
    signal,
  );
}

export function getProxyMetacubexdStatus(
  signal?: AbortSignal,
): Promise<ProxyMetacubexdStatus> {
  return getJson<ProxyMetacubexdStatus>("/api/proxies/metacubexd/status", signal);
}

export function installProxyMetacubexd(force = false): Promise<ProxyMetacubexdStatus> {
  return sendJson<ProxyMetacubexdStatus>("/api/proxies/metacubexd/install", "POST", {
    force,
  });
}

export function getProxyInstancePanel(
  instanceId: string,
  signal?: AbortSignal,
): Promise<ProxyInstancePanel> {
  return getJson<ProxyInstancePanel>(
    `/api/proxies/instances/${encodeURIComponent(instanceId)}/panel`,
    signal,
  );
}

export function getProxyGroup(
  instanceId: string,
  groupName: string,
  signal?: AbortSignal,
): Promise<{ instance_id: string; group: ProxyGroup }> {
  return getJson<{ instance_id: string; group: ProxyGroup }>(
    `/api/proxies/instances/${encodeURIComponent(instanceId)}/groups/${encodeURIComponent(
      groupName,
    )}`,
    signal,
  );
}

export function getProxyConnections(
  instanceId: string,
  limit = 200,
  signal?: AbortSignal,
): Promise<{
  instance_id: string;
  items: ProxyConnection[];
  active_count: number;
  collected_at: string | null;
  errors: Record<string, string>;
}> {
  return getJson(
    `/api/proxies/instances/${encodeURIComponent(
      instanceId,
    )}/connections${query({ limit })}`,
    signal,
  );
}

export function runProxyAction(
  instanceId: string,
  payload: ProxyActionRequest,
): Promise<ProxyActionResponse> {
  return sendJson<ProxyActionResponse>(
    `/api/proxies/instances/${encodeURIComponent(instanceId)}/actions`,
    "POST",
    payload,
  );
}

export function getProxyWebshare(
  refresh = false,
  signal?: AbortSignal,
): Promise<ProxyWebshareView> {
  return getJson<ProxyWebshareView>(
    `/api/proxies/webshare${query({ refresh })}`,
    signal,
  );
}

export function refreshProxyWebshare(): Promise<ProxyWebshareView> {
  return sendJson<ProxyWebshareView>(
    "/api/proxies/webshare/refresh?nodes_only=true",
    "POST",
  );
}

export function getProxyWebshareNodes(
  signal?: AbortSignal,
): Promise<ProxyWebshareView> {
  return getJson<ProxyWebshareView>("/api/proxies/webshare?nodes_only=true", signal);
}

export function getProxyWebshareUsage(
  refresh = false,
  signal?: AbortSignal,
): Promise<ProxyWebshareUsage> {
  return getJson<ProxyWebshareUsage>(
    `/api/proxies/webshare/usage${query({ refresh })}`,
    signal,
  );
}

export function getProxyWebshareActivity(
  params: {
    minutes?: number;
    failedOnly?: boolean;
    limit?: number;
    startingAfter?: string;
    until?: string;
    outbound?: string;
  } = {},
  signal?: AbortSignal,
): Promise<ProxyWebshareActivityPage> {
  const search = new URLSearchParams();
  search.set("minutes", String(params.minutes ?? 30));
  search.set("limit", String(params.limit ?? 50));
  if (params.failedOnly) search.set("failed_only", "true");
  if (params.startingAfter) search.set("starting_after", params.startingAfter);
  if (params.until) search.set("until", params.until);
  if (params.outbound) search.set("outbound", params.outbound);
  return getJson<ProxyWebshareActivityPage>(
    `/api/proxies/webshare/activity?${search.toString()}`,
    signal,
  );
}

export function checkProxyWebshareHealth(): Promise<ProxyWebshareHealthCheck> {
  return sendJson<ProxyWebshareHealthCheck>(
    "/api/proxies/webshare/healthcheck",
    "POST",
  );
}

export function getProxyWebshareConfig(
  signal?: AbortSignal,
): Promise<ProxyWebshareConfigView> {
  return getJson<ProxyWebshareConfigView>("/api/proxies/webshare/config", signal);
}

export function previewProxyWebshareConfig(): Promise<ProxyWebshareConfigPreview> {
  return sendJson<ProxyWebshareConfigPreview>(
    "/api/proxies/webshare/groups/preview",
    "POST",
  );
}

export function applyProxyWebshareConfig(): Promise<ProxyWebshareConfigResult> {
  return sendJson<ProxyWebshareConfigResult>(
    "/api/proxies/webshare/groups/apply",
    "POST",
    { confirmation: true },
  );
}

export function rollbackProxyWebshareConfig(): Promise<ProxyWebshareConfigResult> {
  return sendJson<ProxyWebshareConfigResult>(
    "/api/proxies/webshare/groups/rollback",
    "POST",
    { confirmation: true },
  );
}

export function refreshProxyWebshareProvider(): Promise<ProxyWebshareConfigResult> {
  return sendJson<ProxyWebshareConfigResult>(
    "/api/proxies/webshare/provider/refresh",
    "POST",
  );
}

export function testProxyWebshareNode(
  proxyId: string,
): Promise<{ test: ProxyWebshareNodeTest }> {
  return sendJson<{ test: ProxyWebshareNodeTest }>(
    `/api/proxies/webshare/nodes/${encodeURIComponent(proxyId)}/test`,
    "POST",
  );
}

export function testProxyWebshareNodes(
  proxyIds: string[],
): Promise<ProxyWebshareNodeTestBatch> {
  return sendJson<ProxyWebshareNodeTestBatch>(
    "/api/proxies/webshare/nodes/test",
    "POST",
    { proxy_ids: proxyIds },
  );
}

export function getProxyWebshareSettings(
  signal?: AbortSignal,
): Promise<ProxySettingsView> {
  return getJson<ProxySettingsView>("/api/proxies/webshare/settings", signal);
}

export function updateProxyWebshareSettings(
  payload: ProxyWebshareSettingsUpdate,
): Promise<ProxySettingsView> {
  return sendJson<ProxySettingsView>("/api/proxies/webshare/settings", "PUT", payload);
}

export function testProxyWebshare(): Promise<{ test: Record<string, unknown> }> {
  return sendJson<{ test: Record<string, unknown> }>(
    "/api/proxies/webshare/test",
    "POST",
  );
}

export function getProxyManualInstances(
  signal?: AbortSignal,
): Promise<{ instances: ProxyManualInstanceSummary[] }> {
  return getJson<{ instances: ProxyManualInstanceSummary[] }>(
    "/api/proxies/manual-instances",
    signal,
  );
}

export function updateProxyManualInstances(
  instances: ProxyManualInstanceInput[],
): Promise<{ instances: ProxyManualInstanceSummary[] }> {
  return sendJson<{ instances: ProxyManualInstanceSummary[] }>(
    "/api/proxies/manual-instances",
    "PUT",
    { instances },
  );
}
