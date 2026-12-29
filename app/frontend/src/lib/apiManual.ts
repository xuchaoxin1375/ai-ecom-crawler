import { getJson, sendJson } from "./apiCore";

export type ManualFieldType = "text" | "number" | "date" | "url" | "html";
export type ManualSelectorValue = string | { xpath: string };

export interface ManualSource {
  type: string;
  selector?: ManualSelectorValue;
  xpath?: string;
  attr?: string;
  absolute?: boolean;
  exclude_selectors?: ManualSelectorValue[];
  value?: string;
}

export interface ManualTransform {
  op: string;
  [key: string]: unknown;
}

export interface ManualField {
  label: string;
  type: ManualFieldType;
  required: boolean;
  output: string;
  sources: ManualSource[];
  transforms: ManualTransform[];
}

export interface ManualAdvance {
  type: "none" | "next_link" | "page_param";
  selector?: ManualSelectorValue;
  rel?: string;
  param?: string;
  start?: number;
}

export interface ManualDocument {
  schema_version: "manual-v1";
  kind: "manual-experiment";
  rule_id?: string;
  fetch: { engine: "static" | "browser" };
  record: {
    mode: "rows";
    selector?: ManualSelectorValue;
    key_fields?: string[];
  };
  fields: Record<string, ManualField>;
  advance: ManualAdvance;
  output: { format: "csv" | "json" };
}

export interface ManualSettings {
  enabled: boolean;
}

export interface ManualSample {
  sample_id: string;
  draft_id: string;
  node_id: string;
  requested_url: string;
  final_url: string;
  status: number;
  engine: string;
  content_type: string;
  byte_size: number;
  sha256: string;
  target_fingerprint: string;
  fetched_at: string;
  created_at: string;
  stale: boolean;
}

export interface ManualSamplePreview {
  sample: ManualSample;
  preview_html: string;
  preview_title: string;
  preview: {
    base_url: string;
    viewport_width: number;
  };
}

export interface ManualDraftSummary {
  draft_id: string;
  node_id: string;
  rule_id: string;
  base_version: string | null;
  revision: number;
  created_at: string;
  updated_at: string;
  schema_version?: string | null;
  legacy?: boolean;
  read_only?: boolean;
}

export interface ManualDraft extends ManualDraftSummary {
  document: ManualDocument;
  samples?: ManualSample[];
  latest_trial?: ManualTrial | null;
}

export interface ManualSelectorIssue {
  code: string;
  message: string;
  severity?: string;
  path?: string;
  details?: Record<string, unknown>;
}

export interface ManualSelectorRow {
  row_index: number;
  matched: number;
  matches: number;
  value: string | null;
  issue_codes: string[];
  status: string;
}

export interface ManualSelectorCheckResult {
  scope: "row" | "field";
  selector: ManualSelectorValue;
  row_selector?: ManualSelectorValue | null;
  attr: string | null;
  valid: boolean;
  matched: number;
  match_count: number;
  row_count: number;
  matched_rows: number;
  rows: ManualSelectorRow[];
  rows_truncated: boolean;
  truncated: boolean;
  issues: ManualSelectorIssue[];
  sample_id: string;
  sample_stale: boolean;
}

export interface ManualTrialField {
  key: string;
  label: string;
  type: string;
  required: boolean;
  output: string;
}

export interface ManualTrialCell {
  field: string;
  value: unknown;
  raw_value: string | null;
  status: string;
  source_index: number | null;
  source_type: string | null;
  matches: number | null;
  issue_codes: string[];
}

export interface ManualTrialRow {
  row_index: number;
  page_index: number;
  page_url: string;
  values: Record<string, unknown>;
  cells: Record<string, ManualTrialCell>;
  key: Record<string, unknown>;
  key_complete: boolean;
  issue_codes: string[];
}

export interface ManualTrialIssue {
  path: string;
  code: string;
  message: string;
  severity: "blocker" | "warning";
  field?: string | null;
  row_index?: number | null;
  source_index?: number | null;
  raw_value?: string | null;
  matches?: number | null;
  details?: Record<string, unknown>;
  page_index?: number;
}

export interface ManualTrialPage {
  page_index: number;
  url: string;
  matched: number;
  evaluated_rows: number;
  added: number;
  duplicates: number;
  conflicts: number;
  truncated: boolean;
  issues_count: number;
  next_url: string | null;
  next_reason: string | null;
}

export interface ManualAdvanceTransition {
  from_page_index: number;
  from_url: string;
  to_page_index: number;
  to_url: string;
  added: number;
  duplicates: number;
  conflicts: number;
}

export interface ManualAdvanceEvidence {
  type: string;
  verify_requested: boolean;
  verified: boolean;
  natural_end: boolean;
  limited: boolean;
  stop_reason: string;
  stop_detail: Record<string, unknown> | null;
  pages_scanned: number;
  page_limit: number;
  row_limit: number;
  time_limit_seconds: number;
  elapsed_ms: number;
  transitions: ManualAdvanceTransition[];
}

export interface ManualTrial {
  trial_id: string;
  draft_id: string;
  node_id: string;
  rule_id: string;
  revision: number;
  document_sha256: string;
  compiler_version: string;
  target_fingerprint: string;
  sample_id: string;
  sample_sha256: string;
  engine: string;
  verify_advance: boolean;
  passed: boolean;
  created_at: string;
  published_rule_version?: string | null;
  published_rule_sha256?: string | null;
  stale?: boolean;
  stale_reasons?: Array<{ code: string; message: string }>;
  columns: string[];
  fields: ManualTrialField[];
  key_fields: string[];
  rows: ManualTrialRow[];
  row_count: number;
  matched: number;
  duplicates: number;
  conflicts: number;
  rows_truncated: boolean;
  row_limit: number;
  pages: ManualTrialPage[];
  advance: ManualAdvanceEvidence;
  issues: ManualTrialIssue[];
  blockers: ManualTrialIssue[];
  warnings: ManualTrialIssue[];
  checks: {
    blockers: ManualTrialIssue[];
    warnings: ManualTrialIssue[];
    passed: boolean;
    matched: number;
    row_count: number;
  };
}

export interface ManualPublishResult {
  rule_version: string;
  sha256: string;
  deduped: boolean;
  warnings: ManualTrialIssue[];
  trial_id: string;
}

export function getManualSettings(signal?: AbortSignal): Promise<ManualSettings> {
  return getJson<ManualSettings>("/api/system/manual-settings", signal);
}

export function setManualSettings(enabled: boolean): Promise<ManualSettings> {
  return sendJson<ManualSettings>("/api/system/manual-settings", "PUT", {
    manual_collector_enabled: enabled,
  });
}

export function listManualDrafts(
  nodeId: string,
  signal?: AbortSignal,
): Promise<{ items: ManualDraftSummary[] }> {
  return getJson<{ items: ManualDraftSummary[] }>(
    `/api/tasks/${encodeURIComponent(nodeId)}/manual-drafts`,
    signal,
  );
}

export function createManualDraft(nodeId: string): Promise<ManualDraft> {
  return sendJson<ManualDraft>(
    `/api/tasks/${encodeURIComponent(nodeId)}/manual-drafts`,
    "POST",
    {},
  );
}

export function getManualDraft(
  draftId: string,
  signal?: AbortSignal,
): Promise<ManualDraft> {
  return getJson<ManualDraft>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}`,
    signal,
  );
}

export function updateManualDraft(
  draftId: string,
  body: { document: ManualDocument; revision: number },
): Promise<ManualDraft> {
  return sendJson<ManualDraft>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}`,
    "PUT",
    body,
  );
}

export function deleteManualDraft(draftId: string): Promise<{ deleted: boolean }> {
  return sendJson<{ deleted: boolean }>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}`,
    "DELETE",
  );
}

export function listManualSamples(
  draftId: string,
  signal?: AbortSignal,
): Promise<{ items: ManualSample[] }> {
  return getJson<{ items: ManualSample[] }>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}/samples`,
    signal,
  );
}

export function createManualSample(
  draftId: string,
  body: { url?: string; engine?: string } = {},
): Promise<ManualSamplePreview> {
  return sendJson<ManualSamplePreview>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}/samples`,
    "POST",
    body,
  );
}

export function getManualSample(
  draftId: string,
  sampleId: string,
  signal?: AbortSignal,
): Promise<ManualSamplePreview> {
  return getJson<ManualSamplePreview>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}/samples/${encodeURIComponent(sampleId)}`,
    signal,
  );
}

export function checkManualSelector(
  draftId: string,
  body: {
    sample_id: string;
    scope: "row" | "field";
    selector: ManualSelectorValue;
    selector_type?: "css" | "xpath";
    row_selector?: ManualSelectorValue;
    attr?: string;
  },
): Promise<ManualSelectorCheckResult> {
  return sendJson<ManualSelectorCheckResult>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}/selector-check`,
    "POST",
    body,
  );
}

export function createManualTrial(
  draftId: string,
  body: { revision: number; sample_id: string; verify_advance?: boolean },
): Promise<ManualTrial> {
  return sendJson<ManualTrial>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}/trials`,
    "POST",
    body,
  );
}

export function publishManualDraft(
  draftId: string,
  note: string,
): Promise<ManualPublishResult> {
  return sendJson<ManualPublishResult>(
    `/api/manual-drafts/${encodeURIComponent(draftId)}/publish`,
    "POST",
    { note },
  );
}
