import { getJson, sendJson } from "./apiCore";

import type {
  SubscriptionHistoryResponse,
  SubscriptionModelCheckResponse,
  SubscriptionModelsResponse,
  SubscriptionOpenCodeImportResponse,
  SubscriptionOpenCodeStatus,
  SubscriptionOverview,
  SubscriptionProviderID,
} from "./apiTypes";

export function getSubscriptions(signal?: AbortSignal): Promise<SubscriptionOverview> {
  return getJson<SubscriptionOverview>("/api/subscriptions", signal);
}

export function createSubscriptionAccount(payload: {
  provider: SubscriptionProviderID;
  label: string;
  api_key: string;
}): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>("/api/subscriptions/accounts", "POST", payload);
}

export function updateSubscriptionAccount(
  accountId: string,
  payload: { label?: string; api_key?: string },
): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}`,
    "PATCH",
    payload,
  );
}

export function deleteSubscriptionAccount(
  accountId: string,
): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}`,
    "DELETE",
  );
}

export function refreshSubscriptions(
  accountId?: string,
): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>("/api/subscriptions/refresh", "POST", {
    account_id: accountId ?? null,
  });
}

export function getSubscriptionOpenCode(
  signal?: AbortSignal,
  refresh = false,
): Promise<SubscriptionOpenCodeStatus> {
  return getJson<SubscriptionOpenCodeStatus>(
    `/api/subscriptions/opencode${refresh ? "?refresh=true" : ""}`,
    signal,
  );
}

export function importSubscriptionOpenCode(
  credentialIds?: string[],
): Promise<SubscriptionOpenCodeImportResponse> {
  return sendJson<SubscriptionOpenCodeImportResponse>(
    "/api/subscriptions/opencode/import",
    "POST",
    credentialIds ? { credential_ids: credentialIds } : {},
  );
}

export function applySubscriptionOpenCode(
  accountId: string,
  activate = false,
): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}/opencode/apply`,
    "POST",
    { activate },
  );
}

export function activateSubscriptionOpenCode(
  accountId: string,
): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}/opencode/activate`,
    "POST",
  );
}

export function unlinkSubscriptionOpenCode(
  accountId: string,
): Promise<SubscriptionOverview> {
  return sendJson<SubscriptionOverview>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}/opencode`,
    "DELETE",
  );
}

export function getSubscriptionHistory(
  accountId: string,
  hours = 24,
  signal?: AbortSignal,
): Promise<SubscriptionHistoryResponse> {
  return getJson<SubscriptionHistoryResponse>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}/history?hours=${hours}`,
    signal,
  );
}

export function getSubscriptionModels(
  accountId: string,
  signal?: AbortSignal,
): Promise<SubscriptionModelsResponse> {
  return getJson<SubscriptionModelsResponse>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}/models`,
    signal,
  );
}

export function checkSubscriptionModel(
  accountId: string,
  modelId: string,
  variant = "",
): Promise<SubscriptionModelCheckResponse> {
  return sendJson<SubscriptionModelCheckResponse>(
    `/api/subscriptions/accounts/${encodeURIComponent(accountId)}/models/check`,
    "POST",
    { model_id: modelId, variant },
  );
}
