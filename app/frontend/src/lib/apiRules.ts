import { getJson, sendJson } from "./apiCore";

import type {
  RuleActivationResponse,
  RuleCleanupResult,
  RuleSourceResponse,
  RuleVersionBatchCleanupPreview,
  RuleVersionBatchCleanupResult,
  RuleVersionCleanupPreview,
  RuleVersionListResponse,
  RuleVersionRecord,
  RuleVersionRunsPreview,
  SiteRuleResponse,
} from "./apiTypes";

export function getSiteRule(
  siteKey: string,
  signal?: AbortSignal,
): Promise<SiteRuleResponse> {
  return getJson<SiteRuleResponse>(
    `/api/sites/${encodeURIComponent(siteKey)}/rule`,
    signal,
  );
}

export function getRuleVersions(
  ruleId: string,
  limit = 50,
  signal?: AbortSignal,
): Promise<RuleVersionListResponse> {
  return getJson<RuleVersionListResponse>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions?limit=${limit}`,
    signal,
  );
}

export function getRuleVersion(
  ruleId: string,
  ruleVersion: string,
  signal?: AbortSignal,
): Promise<RuleVersionRecord> {
  return getJson<RuleVersionRecord>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/${encodeURIComponent(
      ruleVersion,
    )}`,
    signal,
  );
}

export function getRuleVersionSource(
  ruleId: string,
  ruleVersion: string,
  signal?: AbortSignal,
): Promise<RuleSourceResponse> {
  return getJson<RuleSourceResponse>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/${encodeURIComponent(
      ruleVersion,
    )}/source`,
    signal,
  );
}

export function activateSiteRule(
  siteKey: string,
  body: {
    request_id: string;
    rule_id?: string | null;
    rule_version: string;
    expected_active_version?: string | null;
    expected_active_sha256?: string | null;
    feedback_id?: string | null;
    reason?: string | null;
  },
): Promise<RuleActivationResponse> {
  return sendJson<RuleActivationResponse>(
    `/api/sites/${encodeURIComponent(siteKey)}/rule/activate`,
    "POST",
    body,
  );
}

export function rollbackSiteRule(
  siteKey: string,
  body: {
    request_id: string;
    to_version?: string | null;
    expected_active_version?: string | null;
    reason?: string | null;
  },
): Promise<RuleActivationResponse> {
  return sendJson<RuleActivationResponse>(
    `/api/sites/${encodeURIComponent(siteKey)}/rule/rollback`,
    "POST",
    body,
  );
}

export function rejectRuleVersion(
  ruleId: string,
  ruleVersion: string,
  body: { reason?: string | null; feedback_id?: string | null; retry?: boolean },
): Promise<RuleVersionRecord> {
  return sendJson<RuleVersionRecord>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/${encodeURIComponent(
      ruleVersion,
    )}/reject`,
    "POST",
    body,
  );
}

export function retireSiteRule(
  siteKey: string,
  body: {
    request_id: string;
    expected_active_version?: string | null;
    expected_active_sha256?: string | null;
    reason?: string | null;
  },
): Promise<{
  retired: boolean;
  site: SiteRuleResponse;
  previous: { rule_version: string | null; sha256: string | null };
}> {
  return sendJson(
    `/api/sites/${encodeURIComponent(siteKey)}/rule/retire`,
    "POST",
    body,
  );
}

export function restoreSiteRule(
  siteKey: string,
  body: {
    request_id: string;
    expected_active_version?: string | null;
    expected_active_sha256?: string | null;
    reason?: string | null;
  },
): Promise<{
  restored: boolean;
  site: SiteRuleResponse;
  previous: { rule_version: string | null; sha256: string | null };
}> {
  return sendJson(
    `/api/sites/${encodeURIComponent(siteKey)}/rule/restore`,
    "POST",
    body,
  );
}

export function getRuleVersionCleanup(
  ruleId: string,
  ruleVersion: string,
  options?: { purgeAssociatedRuns?: boolean; signal?: AbortSignal },
): Promise<RuleVersionCleanupPreview> {
  const query = options?.purgeAssociatedRuns ? "?purge_associated_runs=true" : "";
  return getJson<RuleVersionCleanupPreview>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/${encodeURIComponent(
      ruleVersion,
    )}/cleanup-preview${query}`,
    options?.signal,
  );
}

export function purgeRuleVersion(
  ruleId: string,
  ruleVersion: string,
  body: {
    request_id: string;
    reason?: string | null;
    disposition?: "trash" | "purge";
    accept_trash?: boolean;
    purge_associated_runs?: boolean;
    accept_run_purge?: boolean;
  },
): Promise<RuleCleanupResult> {
  return sendJson<RuleCleanupResult>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/${encodeURIComponent(
      ruleVersion,
    )}/cleanup`,
    "POST",
    body,
  );
}

export function getRuleVersionRunsPreview(
  ruleId: string,
  versions: string[],
): Promise<RuleVersionRunsPreview> {
  return sendJson<RuleVersionRunsPreview>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/runs-preview`,
    "POST",
    { versions },
  );
}

export function getRuleVersionsBatchCleanupPreview(
  ruleId: string,
  versions: string[],
  options?: { purgeAssociatedRuns?: boolean },
): Promise<RuleVersionBatchCleanupPreview> {
  return sendJson<RuleVersionBatchCleanupPreview>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/batch-cleanup-preview`,
    "POST",
    {
      versions,
      purge_associated_runs: Boolean(options?.purgeAssociatedRuns),
    },
  );
}

export function batchCleanupRuleVersions(
  ruleId: string,
  body: {
    request_id: string;
    versions: string[];
    reason?: string | null;
    actor?: string | null;
    disposition: "trash" | "purge";
    accept_trash?: boolean;
    purge_associated_runs?: boolean;
    accept_run_purge?: boolean;
  },
): Promise<RuleVersionBatchCleanupResult> {
  return sendJson<RuleVersionBatchCleanupResult>(
    `/api/rules/${encodeURIComponent(ruleId)}/versions/batch-cleanup`,
    "POST",
    body,
  );
}
