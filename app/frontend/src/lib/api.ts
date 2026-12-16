export interface Health {
  status: string;
  version: string;
  tasks: number;
  worker: string | null;
  max_tasks: number | null;
  rules_configured: boolean;
}

export interface SystemAccess {
  host: string;
  port: number;
  lan_capable: boolean;
  lan_enabled: boolean;
  auth_required: boolean;
  token_configured: boolean;
  token_updated_at: string | null;
  dev_no_auth_setting: boolean;
  dev_no_auth_active: boolean;
  dev_no_auth_forced: boolean;
  session_ttl_seconds: number;
  allowed_hosts: string[];
  urls: string[];
}

export interface SystemRuntime {
  worker: string;
  max_tasks: number | null;
  max_browser_tasks: number | null;
  per_domain_rps: number | null;
  collection_slots: SystemCollectionSlots | null;
  max_builds: number | null;
  build_slots: SystemCollectionSlots | null;
  read_only: boolean;
  builds_available: boolean;
  builds_disabled: boolean;
  rules_configured: boolean;
  python: string;
  platform: string;
  threads: number;
}

export interface SystemCollectionSlots {
  next_start: number;
  source: "cli" | "settings" | "default";
}

export interface SystemWork {
  tasks_total: number;
  tasks_active: number;
  tasks_queued: number;
  tasks_paused: number;
  tasks_by_state: Record<string, number>;
  builds_active: number;
  builds_queued: number;
}

export interface SystemStorage {
  db_bytes: number;
  disk_total_bytes: number;
  disk_used_bytes: number;
  disk_free_bytes: number;
  disk_path: string | null;
}

export interface SystemPaths {
  db: string | null;
  out_root: string | null;
  rules_dir: string | null;
  log_dir: string | null;
}

export interface SystemLogs {
  dir: string | null;
  app: string | null;
  access: string | null;
  startup: string | null;
  file_logging: boolean;
}

export interface SystemResources {
  available: boolean;
  cpu_percent: number | null;
  cpu_count: number | null;
  cpu_window_ms: number | null;
  memory_used_bytes: number | null;
  memory_total_bytes: number | null;
  memory_percent: number | null;
  process_rss_bytes: number | null;
  processes?: SystemProcesses | null;
  sampled_at: string | null;
}

export interface SystemProcessSelf {
  pid: number;
  rss_bytes: number | null;
  cpu_percent: number | null;
  threads: number | null;
}

export interface SystemProcessGroup {
  key: "browser" | "opencode" | "other";
  label: string;
  count: number;
  rss_bytes: number;
  cpu_percent: number | null;
  pids: number[];
}

export interface SystemProcesses {
  available: boolean;
  sampled_at: string | null;
  pid: number;
  self: SystemProcessSelf | null;
  groups: SystemProcessGroup[];
  child_count: number;
  child_rss_bytes: number | null;
}

export interface SystemMonitorRegistryEntry {
  task_id: string;
  resource_id: string;
  kind: string;
  pid: number;
}

export interface SystemMonitorWork {
  tasks_total: number;
  tasks_active: number;
  tasks_queued: number;
  tasks_paused: number;
  tasks_by_state: Record<string, number>;
  builds_active: number;
  builds_queued: number;
  browser_slots_used: number;
  browser_slots_max: number | null;
  stale_leases: number;
  collection_slots: { next_start: number; source: string } | null;
  build_slots: { next_start: number; source: string } | null;
}

export interface SystemMonitorHint {
  key: string;
  level: "warning" | "danger" | "info";
  message: string;
  target: string;
}

export interface SystemProcessDetailRow {
  pid: number;
  group: "self" | "browser" | "opencode" | "other" | string;
  rss_bytes: number | null;
  cpu_percent: number | null;
  task_id: string | null;
  registered: boolean;
  in_tree: boolean;
}

export interface SystemMonitor {
  status: string;
  generated_at: string;
  processes: SystemProcesses | null;
  process_detail: {
    available: boolean;
    sampled_at: string | null;
    rows: SystemProcessDetailRow[];
  };
  registry: {
    total: number;
    by_kind: Record<string, number>;
    stale_registrations: SystemMonitorRegistryEntry[];
    outside_tree_registrations: SystemMonitorRegistryEntry[];
    unregistered_browser_count: number;
  };
  work: SystemMonitorWork;
  hints: SystemMonitorHint[];
}

export interface SystemStorageCategory {
  key: string;
  label: string;
  bytes: number;
  files: number;
}

export interface SystemStorageTopDir {
  kind: "run" | "build" | string;
  name: string;
  path: string;
  bytes: number;
  files: number;
  updated_at: string | null;
}

export interface SystemStorageTopFile {
  path: string;
  bytes: number;
  updated_at: string | null;
}

export interface SystemStorageScan {
  state: "never" | "scanning" | "done" | "failed";
  scanned_at: string | null;
  duration_ms: number | null;
  truncated: boolean;
  failed_files: number;
  files_scanned: number;
  total_bytes: number;
  categories: SystemStorageCategory[];
  top_dirs: SystemStorageTopDir[];
  top_files: SystemStorageTopFile[];
  error: string | null;
}

export interface OrphanProfileCandidate {
  task_id: string;
  dirname: string;
  path: string;
  bytes: number;
  files: number;
  truncated: boolean;
  modified_at: string;
}

export interface OrphanProfilePreview {
  candidates: OrphanProfileCandidate[];
  total_bytes: number;
  scanned: number;
  kept: number;
  min_age_seconds: number;
}

export interface OrphanProfileCleanupResult {
  removed: OrphanProfileCandidate[];
  failed: OrphanProfileCandidate[];
  skipped: Array<{ task_id: string; dirname: string; path: string }>;
  bytes_freed: number;
  files_removed: number;
  request_id: string;
}

export interface SystemInfo {
  status: string;
  version: string;
  started_at: string;
  uptime_seconds: number;
  server: SystemAccess;
  runtime: SystemRuntime;
  work: SystemWork;
  resources: SystemResources;
  storage: SystemStorage;
  paths: SystemPaths;
  logs: SystemLogs;
}

export interface SystemMetricPoint {
  sampled_at: string;
  cpu_percent: number | null;
  memory_percent: number | null;
  disk_percent: number | null;
  self_rss_bytes?: number | null;
  child_rss_bytes?: number | null;
  browser_rss_bytes?: number | null;
  opencode_rss_bytes?: number | null;
  other_rss_bytes?: number | null;
}

export interface SystemResourceHistory {
  window_seconds: number;
  sample_interval_seconds: number;
  disk_sample_interval_seconds: number;
  points: SystemMetricPoint[];
}

export interface SystemMetrics {
  status: string;
  started_at: string;
  uptime_seconds: number;
  resources: SystemResources;
  storage: SystemStorage;
  history: SystemResourceHistory;
}

export interface CollectionPolicy {
  formal_unlimited: boolean;
  formal_max_products: number;
  formal_max_seconds: number;
  default_per_domain_rps: number | null;
  default_concurrency: number | null;
}

export interface CollectionPolicyResponse {
  policy: CollectionPolicy;
  formal_limits: {
    max_urls: number | null;
    max_products: number | null;
    max_seconds: number | null;
  };
  default_rate: {
    per_domain_rps?: number;
    concurrency?: number;
  };
  site_policies: Array<
    {
      domain: string;
    } & Partial<SiteRatePolicy>
  >;
}

export type ImageProxyMode = "auto" | "specified" | "direct";

export interface ImageProxySettings {
  mode: ImageProxyMode;
  proxy: string | null;
  service_proxy_configured: boolean;
}

export interface PreviewSettings {
  thumbnails_enabled: boolean;
  realtime_limit: number;
  realtime_batch_size: number;
  source_link_mode: "window" | "tab";
}

export interface BuildTraceSettings {
  reasoning_limit: number;
  reasoning_total_limit: number;
}

export type PreferenceSection =
  | "model_pool"
  | "build_budget"
  | "collection_policy"
  | "preview_settings"
  | "image_proxy";

export interface PreferenceModelPool {
  refs: string[];
  default_ref: string | null;
}

export interface PreferencesSections {
  model_pool?: PreferenceModelPool;
  build_budget?: OnboardingBudget | null;
  collection_policy?: CollectionPolicy;
  preview_settings?: PreviewSettings;
  image_proxy?: Pick<ImageProxySettings, "mode" | "proxy">;
}

export interface PreferencesBundle {
  schema: "ai-ecom-crawler.preferences";
  version: 1;
  exported_at?: string | null;
  app_version?: string | null;
  sections: PreferencesSections;
}

export interface PreferenceIssue {
  section?: string;
  code: string;
  message: string;
}

export interface PreferencesValidation {
  valid: boolean;
  sections: PreferencesSections;
  warnings: PreferenceIssue[];
  errors: PreferenceIssue[];
}

export interface PreferencesImportResult {
  applied: PreferenceSection[];
  warnings: PreferenceIssue[];
  backup: string;
  settings: PreferencesBundle;
}

export interface PreferencesSnapshot {
  bundle: PreferencesBundle;
  warnings: PreferenceIssue[];
  model_available: boolean;
}

export type PagePreviewStrategy = "frame" | "source";
export type PagePreviewOrigin = "archive" | "live";
export type PagePreviewSource = "auto" | "live" | "archive";
export type PagePreviewProxyRoute = "task" | "service" | "system" | "direct";

export interface PagePreviewArchive {
  fetched_at: string | null;
  status: number;
  task_id: string | null;
}

export interface PagePreviewResult {
  url: string;
  final_url: string;
  title: string | null;
  strategy: PagePreviewStrategy;
  origin: PagePreviewOrigin;
  frame_allowed: boolean;
  frame_block_reason: "x-frame-options" | "csp-frame-ancestors" | null;
  http_status: number;
  content_type: string | null;
  proxy_route: PagePreviewProxyRoute | null;
  fetched_at: string | null;
  bytes: number;
  html: string;
  archive_available: boolean;
  archive: PagePreviewArchive | null;
}

export interface SystemAccessResponse {
  access: SystemAccess;
}

export interface SystemTokenResponse {
  token: string | null;
  generated: boolean;
  access: SystemAccess;
}

export interface LoginResponse {
  ok: boolean;
  expires_in: number;
}

export interface LogoutResponse {
  ok: boolean;
}

export interface TaskCounts {
  valid_products?: number;
  failed_products?: number;
  excluded_products?: number;
  discovered_urls?: number;
  pending?: number;
  in_flight?: number;
  [key: string]: number | undefined;
}

export interface TaskCoverage {
  status?: string;
  covered?: number | null;
  denominator?: number | null;
  [key: string]: unknown;
}

export interface TaskContentAudit {
  products_checked?: number;
  description_gaps?: number;
  samples?: Array<{ source_url: string; missing_blocks: string[] }>;
  [key: string]: unknown;
}

export interface QualityException {
  source_url?: string;
  description_status?: string;
  partial_reason?: string | null;
  missing_reasons?: Record<string, unknown> | string | null;
  [key: string]: unknown;
}

export interface StopEvidence {
  code?: string | null;
  kind?: string | null;
  url?: string | null;
  status?: number | null;
  final_url?: string | null;
  engine?: string | null;
  attempts?: number | null;
  retry_after?: number | null;
  consecutive_blocks?: number | null;
  challenge_suspected?: boolean | null;
  rate_limit_events?: number | null;
  abandoned?: boolean | null;
  detail?: string | null;
  [key: string]: unknown;
}

export interface LanguageCheck {
  status?: "matched" | "mismatch" | "unknown" | "skipped" | string | null;
  expected?: string | null;
  expected_primary?: string | null;
  actual?: string | null;
  actual_primary?: string | null;
  source?: string | null;
  url?: string | null;
  url_language?: string | null;
  multilingual?: boolean | null;
  alternates?: { hreflang: string; url: string }[];
  suggested_url?: string | null;
  reason?: string | null;
  [key: string]: unknown;
}

export interface TaskWorkbenchDefinition {
  input_url: string;
  site_key: string;
  task_type: string;
  collection_mode: string;
  rule_id: string;
  rule_version: string;
  limits: WorkbenchLimits;
}

export interface TaskWorkbenchContext {
  node_id: string;
  name: string;
  definition: TaskWorkbenchDefinition;
  active_run: { task_id: string; state: string } | null;
  can_start: boolean;
  blocked_reason: string | null;
  sample_url?: string | null;
}

export interface TaskCleanupState {
  details_cleared_at: string | null;
  results_cleared_at: string | null;
  cleared_components?: Record<string, string>;
}

export interface TaskSummary {
  task_id: string;
  task_type: string;
  plan_id: string;
  plan_version: string;
  site_key: string | null;
  domain_key: string | null;
  market: string | null;
  state: string;
  outcome: string | null;
  stop_reason: string | null;
  stop_detail?: string | null;
  stop_detail_code?: string | null;
  stop_evidence?: StopEvidence | null;
  language_check?: LanguageCheck | null;
  can_continue?: boolean;
  continue_hint?: string | null;
  cross_mode?: boolean;
  recovery_state?: TaskRecoveryState | null;
  recovered_at?: string | null;
  limits?: Record<string, unknown>;
  counts: TaskCounts;
  coverage?: TaskCoverage | null;
  quality_exceptions?: QualityException[];
  content_audit?: TaskContentAudit | null;
  rule?: {
    rule_id: string;
    rule_version: string;
    sha256: string | null;
    package_sha256?: string | null;
    active_version: string | null;
    active_sha256: string | null;
    stale: boolean | null;
  } | null;
  result_validity?:
    | "PENDING"
    | "CURRENT"
    | "STALE_RULE"
    | "PARTIAL"
    | "CANCELLED"
    | "FAILED"
    | "PURGED"
    | "UNKNOWN";
  result_validity_reason?: string;
  result_exportable?: boolean;
  feedback?: {
    open: number;
    latest_id: string | null;
    latest_status: FeedbackStatus | null;
  } | null;
  archived_at?: string | null;
  cleanup?: TaskCleanupState | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
  workbench?: TaskWorkbenchContext | null;
}

export type TaskRecoveryState =
  "WAITING_FOR_WORKER" | "EXPORT_PENDING" | "RESULT_INCOMPLETE" | "RECOVERED";

export interface AnalysisRequestCounts {
  total: number;
  retries: number;
  errors: number;
  rate_limited: number;
}

export interface AnalysisPoint {
  start: string;
  end: string;
  processed: number;
  valid: number;
  excluded: number;
  failed: number;
  cumulative_processed: number;
  cumulative_valid: number;
  cumulative_excluded: number;
  cumulative_failed: number;
  requests?: AnalysisRequestCounts;
  cumulative_requests?: AnalysisRequestCounts;
  partial?: boolean;
}

export interface AnalysisScope {
  task_type: string;
  state: string;
  started_at: string | null;
  finished_at: string | null;
  run_seconds: number;
  window_seconds: number | null;
  bucket_seconds: number;
  range_start?: string | null;
  range_end?: string | null;
  first_bucket_at: string | null;
  last_bucket_at: string | null;
  truncated: boolean;
}

export interface AnalysisSummary {
  processed: number;
  valid: number;
  excluded: number;
  failed: number;
  yield_rate: number;
  failure_rate: number;
  average_throughput_per_minute: number;
  recent_throughput_per_minute: number;
  recent_buckets?: number;
  discovered_urls: number;
  product_candidates: number;
  pending_products: number;
  coverage: {
    status: string;
    label: string;
    denominator?: number | null;
    covered?: number | null;
    denominator_source?: string | null;
    notes?: string | null;
  };
}

export interface AnalysisRequestSummary {
  available: boolean;
  reason: string | null;
  truncated: boolean;
  total?: number;
  retries?: number;
  errors?: number;
  rate_limited?: number;
  status_classes?: Record<string, number>;
  average_per_minute?: number;
  recent_per_minute?: number;
  recent_window_seconds?: number;
  last_request_at?: string | null;
}

export interface AnalysisFailureReason {
  code: string;
  label: string;
  count: number;
  share: number;
  sample_url: string | null;
}

export interface AnalysisFailurePeak {
  start: string;
  failed: number;
}

export interface AnalysisFailures {
  total: number;
  by_class: Record<string, number>;
  by_reason: AnalysisFailureReason[];
  peaks: AnalysisFailurePeak[];
}

export interface AnalysisBudget {
  max_products: number | null;
  max_seconds: number | null;
  max_urls: number | null;
  max_requests: number | null;
  used_products: number;
  used_seconds: number;
  used_urls: number;
  used_requests: number | null;
}

export interface AnalysisDiagnostic {
  code: string;
  tone: string;
  title: string;
  detail: string;
  action_view: string;
}

export interface TaskRuntime {
  proxy: string;
  proxy_configured: boolean;
  rate: {
    per_domain_rps?: number | null;
    concurrency?: number | Record<string, number> | null;
    delay_ms?: number | null;
    max_attempts?: number | null;
  };
}

export interface TaskAnalysis {
  task_id: string;
  generated_at: string;
  observed_at: string;
  runtime?: TaskRuntime | null;
  scope: AnalysisScope;
  summary: AnalysisSummary;
  series: { bucket_seconds: number; points: AnalysisPoint[] };
  requests: AnalysisRequestSummary;
  active_intervals: { start: string; end: string }[];
  failures: AnalysisFailures;
  budget: AnalysisBudget;
  data_quality: {
    level: string;
    skipped_lines: number;
    legacy_reasons: boolean;
  };
  diagnostics: AnalysisDiagnostic[];
}

export interface TaskPage {
  total: number;
  items: TaskSummary[];
}

export type BulkTaskControlAction = "pause" | "resume" | "cancel";

export interface BulkTaskControlItem {
  task_id: string;
  ok: boolean;
  state?: string;
  outcome?: string | null;
  archived_at?: string | null;
  updated_at?: string;
  code?: "NOT_FOUND" | "INVALID_STATE" | string;
  message?: string;
}

export interface BulkTaskControlResult {
  action: BulkTaskControlAction;
  items: BulkTaskControlItem[];
  succeeded: number;
  skipped: number;
  failed: number;
}

export type BulkBuildControlAction = "pause" | "resume" | "cancel" | "stop";

export interface BulkBuildControlItem {
  build_id: string;
  ok: boolean;
  state?: string;
  outcome?: string | null;
  updated_at?: string;
  code?: "NOT_FOUND" | "INVALID_STATE" | "ERROR" | string;
  message?: string;
}

export interface BulkBuildControlResult {
  action: BulkBuildControlAction;
  items: BulkBuildControlItem[];
  succeeded: number;
  skipped: number;
  failed: number;
}

export interface WorkbenchLimits {
  max_urls?: number | null;
  max_products?: number | null;
  max_seconds?: number | null;
  max_attempts?: number;
  max_navigation?: number | null;
  max_sitemaps?: number | null;
  concurrency?: number | { navigation?: number; product?: number } | null;
  per_domain_rps?: number | null;
  delay_ms?: number | null;
  fetch_delay_ms?: number;
  retry_backoff_ms?: number;
  [key: string]: unknown;
}

export interface WorkbenchDefinition {
  input_url: string;
  domain: string;
  site_key: string;
  country: string | null;
  language: string | null;
  market: string | null;
  category: string | null;
  task_type: string;
  collection_mode: string;
  browser_assist?: boolean;
  rule_id: string;
  rule_version: string;
  dataset_reset_at?: string | null;
  limits: WorkbenchLimits;
  proxy: string | null;
  note: string | null;
}

export interface WorkbenchRunBrief {
  task_id: string;
  state: string;
  outcome: string | null;
  stop_reason: string | null;
  stop_detail_code?: string | null;
  can_continue?: boolean;
  continue_hint?: string | null;
  cross_mode?: boolean;
  collection_mode?: string | null;
  recovery_state?: TaskRecoveryState | null;
  counts: Record<string, number | undefined>;
  started_at: string | null;
  updated_at: string;
  sample_url?: string | null;
  sample_baseline_task_id?: string | null;
}

export type WorkbenchDataValidity = "CURRENT" | "STALE_RULE" | "PARTIAL" | "EMPTY";

export interface WorkbenchTaskDataSummary {
  task_id: string;
  state: string;
  outcome: string | null;
  run_scope: "full" | "targeted" | "sample" | string;
  collection_mode: string | null;
  rule_version: string;
  created_at: string;
  finished_at: string | null;
  counts: Record<string, number | undefined>;
}

export interface WorkbenchTaskData {
  validity: WorkbenchDataValidity;
  current: WorkbenchTaskDataSummary | null;
  latest_run?: WorkbenchTaskDataSummary | null;
  export_run_id: string | null;
  stale_export_run_id?: string | null;
  exportable: boolean;
  reset_at: string | null;
  auxiliary: {
    trial: WorkbenchTaskDataSummary | null;
    targeted: WorkbenchTaskDataSummary | null;
    sample: WorkbenchTaskDataSummary | null;
  };
}

export interface WorkbenchNodeBuild {
  build_id: string;
  state: string;
  outcome: string | null;
  updated_at?: string;
  rule_id?: string | null;
  rule_version?: string | null;
}

export interface WorkbenchNode {
  node_id: string;
  node_type: "group" | "task";
  parent_id: string | null;
  name: string;
  sort_order: number;
  created_at: string;
  updated_at: string;
  task_count?: number;
  run_count?: number;
  running_count?: number;
  definition?: WorkbenchDefinition | null;
  current_run?: WorkbenchRunBrief | null;
  latest_sample_run?: WorkbenchRunBrief | null;
  active_rule_version?: string | null;
  needs_update?: boolean;
  result_stale?: boolean;
  data_count?: number;
  data_validity?: WorkbenchDataValidity | null;
  path?: string | null;
  site_readiness?: string | null;
  url_lock_reason?: string | null;
  build?: WorkbenchNodeBuild | null;
}

export interface WorkbenchTreePayload {
  nodes: WorkbenchNode[];
  progress_sampled_at_ms?: number;
}

export interface WorkbenchProgressPayload {
  sampled_at_ms: number;
  items: Array<
    Pick<WorkbenchStateRun, "task_id" | "state" | "updated_at"> & {
      counts: Record<string, number>;
    }
  >;
}

export interface WorkbenchStateRun {
  task_id: string;
  state: string;
  outcome: string | null;
  updated_at: string;
}

export interface WorkbenchStateBuild {
  build_id: string;
  state: string;
  outcome: string | null;
  updated_at: string;
}

export interface WorkbenchStateNode {
  node_id: string;
  parent_id: string | null;
  current_run: WorkbenchStateRun | null;
  latest_sample_run: WorkbenchStateRun | null;
  build: WorkbenchStateBuild | null;
}

export interface WorkbenchStatePayload {
  revision: string;
  nodes: WorkbenchStateNode[];
}

export type WorkbenchRunKind = "production" | "sample" | "rerun";

export interface WorkbenchTaskRun {
  task_id: string;
  node_id?: string;
  run_kind: WorkbenchRunKind;
  run_scope?: "full" | "targeted" | "sample" | string;
  state: string;
  outcome: string | null;
  stop_reason: string | null;
  stop_detail: string | null;
  counts: Record<string, number | undefined>;
  rule_id: string;
  rule_version: string;
  collection_mode: string | null;
  result_validity: string | null;
  result_validity_reason: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
  can_continue: boolean;
  continue_hint?: string | null;
  cross_mode?: boolean;
  is_delivery: boolean;
  sample_url: string | null;
  sample_baseline_task_id: string | null;
  feedback_id: string | null;
}

export interface WorkbenchTaskDetail {
  node: {
    node_id: string;
    name: string;
    parent_id: string | null;
    path: string | null;
    created_at: string;
    updated_at: string;
  };
  definition: WorkbenchDefinition;
  build: WorkbenchNodeBuild | null;
  rule: {
    rule_id: string;
    active_version: string | null;
    task_version: string | null;
    task_status: string | null;
    candidate_count: number;
    needs_update: boolean;
    result_stale: boolean;
  };
  data?: WorkbenchTaskData;
  actions: {
    can_start: boolean;
    needs_onboarding: boolean;
    blocked_reason: string | null;
    can_edit: boolean;
    export_run_id: string | null;
    export_source: "latest_production" | null;
  };
  runs: WorkbenchTaskRun[];
  run_total: number;
  production_run_total: number;
  sample_run_total: number;
  current_run?: WorkbenchTaskRun | null;
  current_result_run?: WorkbenchTaskRun | null;
  latest_production_run: WorkbenchTaskRun | null;
  latest_sample_run: WorkbenchTaskRun | null;
}

export interface WorkbenchRecentItem extends TaskSummary {
  node_id: string | null;
  path: string | null;
  definition_name: string | null;
  definition: WorkbenchDefinition | null;
  dismissed: boolean;
  can_dismiss: boolean;
  requests?: WorkbenchRequestStats;
}

export interface WorkbenchRequestStats {
  available: boolean;
  total: number;
  recent_per_minute: number | null;
  last_request_at: string | null;
  window_seconds?: number;
}

export interface WorkbenchRecentPage {
  total: number;
  items: WorkbenchRecentItem[];
  counts: {
    recent: number;
    running: number;
    queued: number;
    removed: number;
  };
  unassigned_total?: number;
}

export type WorkbenchCleanupLevel =
  | "details"
  | "results"
  | "results_only"
  | "delete_runs"
  | "remove_task"
  | "delete_task"
  | "delete_run";

export interface WorkbenchCleanupComponent {
  id: string;
  label: string;
  parent: string;
  scope: "run" | "task" | "shared" | "build";
  available: boolean;
  bytes: number;
  files: number;
  cleared_at?: string | null;
  space_class:
    | "large"
    | "medium"
    | "small"
    | "key"
    | "deliverable"
    | "keep"
    | "none"
    | "total"
    | "unknown";
  space_hint?: string;
  blocks_continue?: boolean;
  blockers: string[];
  requires: string[];
  requires_trash?: string[];
  requires_purge?: string[];
  forced_with?: string[];
  deletes?: string[];
  keeps?: string[];
}

export interface WorkbenchCleanupLevelOption {
  level: WorkbenchCleanupLevel;
  available: boolean;
  frees_bytes: number;
  frees_files: number;
  process_bytes?: number;
  process_files?: number;
  trash_bytes?: number;
  trash_files?: number;
  blockers: string[];
  requires: string[];
  requires_trash?: string[];
  requires_purge?: string[];
}

export interface WorkbenchCleanupActiveBuild {
  build_id: string;
  state: string;
}

export interface WorkbenchCleanupStats {
  bytes: number;
  files: number;
  bytes_by_category?: Record<string, number>;
  files_by_category?: Record<string, number>;
  bytes_by_component?: Record<string, number>;
  files_by_component?: Record<string, number>;
  components?: WorkbenchCleanupComponent[];
  details_blockers?: string[];
  result_blockers?: string[];
  delete_blockers?: string[];
  levels?: WorkbenchCleanupLevelOption[];
  active_builds?: WorkbenchCleanupActiveBuild[];
  can_continue?: boolean;
  current_delivery?: boolean;
  target_type?: "run" | "task" | "group" | "runs" | "tasks";
}

export interface WorkbenchRunCleanupPreview extends WorkbenchCleanupStats {
  task_id: string;
  plan_id: string;
  plan_version: string;
  state: string;
  outcome: string | null;
  archived: boolean;
  counts: Record<string, number>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  details_cleared_at: string | null;
  results_cleared_at: string | null;
  cleared_components?: Record<string, string>;
  feedback_ids: string[];
  feedback_count: number;
  can_purge: boolean;
  blockers: string[];
  cleanup?: TaskCleanupState | null;
}

export interface WorkbenchDefinitionCleanupRun {
  task_id: string;
  node_id?: string;
  node_name?: string | null;
  plan_id: string;
  plan_version: string;
  state: string;
  outcome: string | null;
  archived: boolean;
  counts: Record<string, number>;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  details_cleared_at: string | null;
  results_cleared_at: string | null;
  cleared_components?: Record<string, string>;
  feedback_count: number;
  can_continue?: boolean;
  bytes: number;
  files: number;
  bytes_by_category?: Record<string, number>;
}

export interface WorkbenchDefinitionCleanupPreview extends WorkbenchCleanupStats {
  node_id: string;
  name: string;
  task_ids: string[];
  runs: WorkbenchDefinitionCleanupRun[];
  run_count: number;
  active_count: number;
  feedback_ids: string[];
  feedback_count: number;
  can_remove_task?: boolean;
  can_delete: boolean;
  can_purge_runs: boolean;
  blockers: string[];
}

export interface WorkbenchGroupCleanupPreview extends WorkbenchDefinitionCleanupPreview {
  node_ids: string[];
  task_count: number;
}

export interface WorkbenchBulkCleanupNode {
  node_id: string;
  name: string | null;
  task_ids: string[];
  run_count: number;
  active_count: number;
  blockers: string[];
}

export type WorkbenchBulkCleanupPreview = Omit<
  WorkbenchDefinitionCleanupPreview,
  "node_id"
> & {
  node_id?: string;
  target_type: "runs" | "tasks";
  node_ids: string[];
  nodes: WorkbenchBulkCleanupNode[];
};

export interface WorkbenchCleanupActionRequest {
  level?: WorkbenchCleanupLevel;
  components?: string[];
  preset?: string;
  disposition?: "trash" | "purge";
  task_ids?: string[];
  node_ids?: string[];
  purge_feedback?: boolean;
  accept_no_continue?: boolean;
  accept_feedback_impact?: boolean;
  accept_unrecoverable?: boolean;
  accept_trash?: boolean;
  accept_summary_loss?: boolean;
  accept_rule_loss?: boolean;
  accept_build_loss?: boolean;
  confirm_name?: string;
  confirm_phrase?: string;
  request_id?: string;
}

export interface WorkbenchCleanupAudit {
  cleanup_id: string;
  request_id: string;
  target_type: "run" | "task" | "group";
  target_id: string;
  level: WorkbenchCleanupLevel;
  task_ids: string[];
  feedback_ids: string[];
  bytes: number;
  files: number;
  status: "RUNNING" | "DONE" | "PARTIAL" | "FAILED";
  residual_paths: string[];
  disposition?: "trash" | "purge" | "restore" | null;
  trash_ids?: string[];
  error: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface WorkbenchCleanupResult {
  cleaned?: boolean;
  deleted?: boolean;
  purged?: boolean | unknown[];
  duplicate?: boolean;
  disposition?: "trash" | "purge";
  level?: WorkbenchCleanupLevel;
  components?: string[];
  node_id?: string;
  node_ids?: string[];
  task_count?: number;
  task_id?: string;
  task_ids?: string[];
  feedback_count?: number;
  deleted_directories?: number;
  trash_id?: string;
  trash_ids?: string[];
  trash_bytes?: number;
  residual_paths?: string[];
  results?: Array<{
    task_id?: string;
    node_id?: string;
    status: "DONE" | "PARTIAL" | "FAILED";
    error?: string;
    residual_paths?: string[];
    trash_id?: string;
    trash_ids?: string[];
  }>;
  bytes: number;
  files: number;
  cleanup?: WorkbenchCleanupAudit | null;
}

export type TrashKind = "run" | "task" | "task_config" | "rule_version";
export type TrashStatus = "READY" | "FAILED" | "RESTORED" | "PURGED";

export interface TrashItem {
  trash_id: string;
  kind: TrashKind;
  label: string;
  status: TrashStatus;
  bytes: number;
  process_bytes: number;
  created_at: string;
  expires_at: string;
  restored_at: string | null;
  purged_at: string | null;
  error: string | null;
  summary: {
    node_id?: string | null;
    task_id?: string | null;
    runs?: number;
    purge_runs?: boolean;
    rule_id?: string | null;
    rule_version?: string | null;
    sha256?: string | null;
  };
}

export interface TrashSettings {
  retention_days: number;
  quota_bytes: number;
}

export interface TrashSummary {
  items: number;
  bytes: number;
  failed_items: number;
  failed_bytes: number;
  next_expires_at: string | null;
  settings: TrashSettings;
  quota_exceeded: boolean;
  by_status?: Record<string, { items: number; bytes: number; process_bytes: number }>;
}

export interface TrashListResponse {
  items: TrashItem[];
  bytes: number;
  failed_items: number;
  failed_bytes: number;
  next_expires_at: string | null;
  settings: TrashSettings;
  quota_exceeded: boolean;
}

export interface WorkbenchCloneRule {
  rule_id: string;
  rule_version: string;
  path: string;
  status: string;
  sha256?: string;
}

export interface WorkbenchCloneRun {
  task_id: string;
  state: string;
  outcome: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  bytes: number;
  files: number;
}

export interface WorkbenchClonePreview {
  node_id: string;
  name: string;
  parent_id: string | null;
  definition: WorkbenchDefinition;
  source_rule: WorkbenchCloneRule | null;
  source_run: WorkbenchCloneRun | null;
  default_name: string;
  can_copy_rule: boolean;
  can_copy_data: boolean;
  rule_blockers: string[];
  data_blockers: string[];
}

export interface WorkbenchCloneRequest {
  name?: string;
  parent_id?: string | null;
  copy_rule?: boolean;
  copy_data?: boolean;
  copy_run_id?: string;
}

export interface WorkbenchCloneResult {
  node: {
    node_id: string;
    node_type: "task";
    parent_id: string | null;
    name: string;
    sort_order: number;
  };
  definition: WorkbenchDefinition;
  rule: WorkbenchCloneRule | null;
  run: {
    task_id: string;
    source_task_id: string | null;
    state: string;
    outcome: string | null;
    bytes: number;
    files: number;
  } | null;
}

export interface WorkbenchRunLimits {
  max_urls: number | null;
  max_products: number | null;
  max_seconds: number | null;
  max_attempts: number;
  max_navigation: number | null;
  max_sitemaps: number | null;
  concurrency: number | null;
  per_domain_rps: number | null;
  delay_ms: number | null;
}

export interface WorkbenchRateDefaults {
  concurrency: number;
  per_domain_rps: number;
  delay_ms: number;
}

export interface WorkbenchRunConfig {
  task_id: string;
  task_type: string;
  collection_mode: string | null;
  state: string;
  outcome: string | null;
  stop_reason: string | null;
  stop_detail: string | null;
  stop_detail_code?: string | null;
  stop_evidence?: StopEvidence | null;
  language_check?: LanguageCheck | null;
  counts: TaskCounts;
  limits: WorkbenchRunLimits;
  proxy: string | null;
  definition: {
    node_id: string;
    name: string;
    collection_mode: string;
    limits: WorkbenchLimits;
  } | null;
  rule_limits: {
    max_navigation?: number;
    max_sitemaps?: number;
  } | null;
  site_rate_policy: Record<string, number> | null;
  rate_defaults?: WorkbenchRateDefaults;
  can_continue: boolean;
  continue_hint: string | null;
  cross_mode?: boolean;
  reset_discovery: boolean;
  pending_products: number;
  pending_navigation: number;
  discovery_truncated: boolean;
}

export interface WorkbenchRunConfigUpdate {
  limits?: {
    max_urls?: number | null;
    max_products?: number | null;
    max_seconds?: number | null;
    max_attempts?: number;
    max_navigation?: number | null;
    max_sitemaps?: number | null;
  };
  rate?: {
    concurrency?: number;
    per_domain_rps?: number;
    delay_ms?: number;
  };
  proxy?: string | null;
  sync_definition?: boolean;
  action?: "save" | "continue";
  reset_discovery?: boolean;
}

export interface WorkbenchRunConfigResult {
  task: TaskSummary;
  applied: {
    run: boolean;
    definition: boolean;
    continued: boolean;
    resume_required: boolean;
  };
  warnings: string[];
}

export interface WorkbenchAttachUnassignedResult {
  default_group: {
    node_id: string;
    name: string;
    created: boolean;
  } | null;
  processed: number;
  attached: Array<{
    task_id: string;
    node_id: string;
    created: boolean;
    attached: boolean;
    site_key: string | null;
  }>;
  skipped: Array<{
    task_id: string;
    site_key: string | null;
    code: string;
    reason: string;
  }>;
}

export interface RuleCatalogEntry {
  path: string;
  rule_id: string | null;
  rule_version: string | null;
  sha256: string;
  task_types: string[];
  site: string | null;
  domains: string[];
  status: string | null;
  market: string | null;
  locale: string | null;
  currency: string | null;
  valid: boolean;
  errors: string[];
}

export interface RuleCatalog {
  configured: boolean;
  items: RuleCatalogEntry[];
}

export interface WorkbenchTaskCreateRequest {
  name?: string | null;
  input_url: string;
  parent_id?: string | null;
  task_type?: "product" | "discovery";
  collection_mode?: "sample" | "formal";
  browser_assist?: boolean;
  country?: string | null;
  language?: string | null;
  market?: string | null;
  category?: string | null;
  limits?: WorkbenchLimits;
  proxy?: string | null;
  note?: string | null;
}

export interface WorkbenchTaskUpdateRequest {
  name?: string | null;
  input_url?: string | null;
  parent_id?: string | null;
  task_type?: "product" | "discovery";
  collection_mode?: "sample" | "formal";
  browser_assist?: boolean;
  country?: string | null;
  language?: string | null;
  market?: string | null;
  category?: string | null;
  limits?: WorkbenchLimits;
  proxy?: string | null;
  note?: string | null;
}

export interface WorkbenchRunAttachResponse {
  task_id: string;
  node_id: string;
  created: boolean;
  attached: boolean;
}

export interface TaskListParams {
  state?: string;
  taskType?: string;
  siteKey?: string;
  q?: string;
  includeArchived?: boolean;
  limit?: number;
  offset?: number;
  sort?: string;
  order?: "asc" | "desc";
}

export type FeedbackCategory =
  | "DISCOVERY"
  | "IDENTITY"
  | "PRICE_CURRENCY_UNIT"
  | "DESCRIPTION"
  | "BASIC_FIELDS"
  | "ACCESS_RUNTIME"
  | "BUSINESS_EXPECTATION"
  | "OTHER";

export type FeedbackStatus =
  | "OPEN"
  | "TRIAGED"
  | "REPAIRING"
  | "AWAITING_ACTIVATION"
  | "AWAITING_RERUN"
  | "RERUN_PENDING"
  | "RESOLVED"
  | "WONTFIX";

export type FeedbackTriage = "RULE_REPAIR" | "RUNTIME" | "BUSINESS" | "DUPLICATE";
export type FeedbackResolution = "RESOLVED" | "WONTFIX" | "DUPLICATE";

export interface FeedbackRecord {
  feedback_id: string;
  task_id: string;
  site_key: string | null;
  category: FeedbackCategory;
  samples: string[];
  expectation: string;
  note: string | null;
  scope: string;
  applies_to: "CURRENT_RUN" | "NEXT_RUN";
  status: FeedbackStatus;
  triage: FeedbackTriage | null;
  triage_note: string | null;
  triage_source: string | null;
  duplicate_of: string | null;
  repair_build_id: string | null;
  rerun_task_id: string | null;
  resolution: FeedbackResolution | null;
  resolution_note: string | null;
  created_by: string;
  resolved_by: string | null;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
  rule: { rule_id: string; rule_version: string | null; sha256: string | null } | null;
  active_repair_build_id: string | null;
}

export interface FeedbackListResponse {
  total: number;
  items: FeedbackRecord[];
}

export interface FeedbackCreateRequest {
  request_id: string;
  category: FeedbackCategory;
  samples?: string[];
  expectation: string;
  note?: string | null;
  scope?: string | null;
  created_by?: string | null;
}

export interface FeedbackCreateResponse {
  created: boolean;
  feedback: FeedbackRecord;
}

export interface FeedbackTriageRequest {
  request_id?: string | null;
  triage: FeedbackTriage;
  note?: string | null;
  duplicate_of?: string | null;
  actor?: string | null;
}

export interface FeedbackTriageResponse {
  feedback: FeedbackRecord;
}

export interface TaskItem {
  item_id: string;
  item_type: string;
  url: string;
  state: string;
  occurred_at: string;
  attempts: number;
  failure_class: string | null;
  discovered_from?: string | null;
  parent_url?: string | null;
  result: Record<string, unknown>;
}

export interface TaskItemSourceCount {
  source: string | null;
  count: number;
}

export interface TaskItemPage {
  total: number;
  sources?: TaskItemSourceCount[];
  items: TaskItem[];
}

export interface TaskDiscoverySource {
  source: string | null;
  navigation_items: number;
  product_urls: number;
  states: Record<string, number>;
  variants?: Record<string, number>;
  declared_variants?: Record<string, number>;
  pages?: number;
  links?: number;
  added?: number;
  direct?: number;
  fallback?: number;
  skipped?: number;
}

export interface TaskDiscoverySitemap {
  url: string;
  state: string;
  type: string | null;
  compressed: boolean | null;
  compression: string | null;
  origin: string | null;
  content_encoding: string | null;
  locations: number | null;
  children: number | null;
  matched: number | null;
  product_candidates: number | null;
  added: number | null;
  excluded: number | null;
  skipped: number | null;
}

export interface TaskDiscoverySample {
  url: string;
  source: string | null;
  parent_url: string | null;
  item_type: string;
  state: string;
}

export interface TaskDiscoveryDeclared {
  entry_url: string;
  rule_id: string;
  rule_version: string;
  sources: Record<string, unknown>[];
  notes: string | null;
}

export interface TaskDiscovery {
  task_id: string;
  task_type: string;
  available: boolean;
  declared: TaskDiscoveryDeclared | null;
  observed: {
    sources: TaskDiscoverySource[];
    totals: {
      navigation_items: number;
      product_urls: number;
      processed: number;
      valid: number;
      excluded: number;
      failed: number;
      pending: number;
    };
    sitemaps: TaskDiscoverySitemap[];
    samples: TaskDiscoverySample[];
  } | null;
  evidence: {
    items_file: boolean;
    requests_file: boolean;
    missing: string[];
    reason?: string;
    message?: string;
  };
}

export type TaskRequestLevel = "all" | "errors" | "retry" | "429";

export type TaskRequestFilterField =
  | "url"
  | "proxy"
  | "status"
  | "engine"
  | "item_type"
  | "attempt"
  | "duration_ms"
  | "bytes"
  | "error";

export type TaskRequestFilterOperator =
  | "eq"
  | "neq"
  | "contains"
  | "not_contains"
  | "starts_with"
  | "ends_with"
  | "gt"
  | "gte"
  | "lt"
  | "lte"
  | "exists"
  | "not_exists"
  | "is_error";

export interface TaskRequestFilter {
  field: TaskRequestFilterField;
  operator: TaskRequestFilterOperator;
  value?: string | number | null;
}

export interface TaskRequestRecord {
  seq: number;
  ts: string;
  attempt: number;
  engine: string;
  /** Sanitized proxy entry label; "direct"/"invalid" tokens, null for legacy records. */
  proxy: string | null;
  item_type: string | null;
  url: string;
  status: number;
  duration_ms: number;
  bytes: number;
  error: string | null;
  retry_after: number | null;
}

export interface TaskRequestPage {
  task_id: string;
  state: string;
  live: boolean;
  available: boolean;
  reason: "legacy" | "empty" | "not_started" | null;
  truncated: boolean;
  truncated_reason: "records" | "bytes" | null;
  skipped_lines: number;
  quick_counts: {
    errors: number;
    retry: number;
    rate_limited: number;
  } | null;
  total: number;
  offset: number;
  limit: number;
  order?: "asc" | "desc";
  items: TaskRequestRecord[];
}

export type TaskCsvField =
  | "all"
  | "name"
  | "source_url"
  | "brand"
  | "category"
  | "description_html"
  | "attributes";

export type TaskCsvSort = "source" | "name" | "price_amount" | "brand" | "category";

export interface TaskCsvFacets {
  missing_image: number;
  missing_price: number;
  missing_description: number;
}

export interface TaskCsvQuery {
  limit?: number;
  offset?: number;
  q?: string;
  field?: TaskCsvField;
  missing?: string[];
  sort?: TaskCsvSort;
  order?: "asc" | "desc";
}

export interface TaskCsvPage {
  task_id: string;
  state: string;
  live: boolean;
  columns: string[];
  rows: Array<Record<string, unknown>>;
  total: number;
  matched_total: number;
  facets: TaskCsvFacets;
  source: string | null;
}

export type TaskUrlStatusValue =
  | "collected"
  | "failed"
  | "excluded"
  | "pending"
  | "done_without_row"
  | "not_found"
  | "unknown"
  | "unavailable";

export interface TaskUrlStatusCsvMatch {
  index: number;
  name: string;
  price_amount: string;
  price_currency: string;
  brand: string;
  category: string;
  source_url: string;
  primary_image_url: string;
}

export interface TaskUrlStatusItemMatch {
  item_id: string;
  item_type: string;
  url: string;
  state: string;
  attempts: number;
  failure_class: string | null;
  discovered_from: string | null;
  parent_url: string | null;
  updated_at: string;
  reason: string | null;
  reasons: string[];
  name: string | null;
  price_amount: string | number | null;
  price_currency: string | null;
  status: string | null;
  links: number | null;
  added: number | null;
  error: string | null;
}

export interface TaskUrlStatus {
  task_id: string;
  state: string;
  live: boolean;
  url: string;
  normalized_url: string;
  status: TaskUrlStatusValue;
  notes: string[];
  csv: {
    available: boolean;
    source: string | null;
    match_total: number;
    matches: TaskUrlStatusCsvMatch[];
  };
  items: {
    available: boolean;
    match_total: number;
    matches: TaskUrlStatusItemMatch[];
  };
}

export interface RuleRef {
  rule_id: string;
  rule_version: string;
  path: string;
}

export interface RuleChangeSummary {
  rule_id: string;
  rule_version: string;
  parent_version: string | null;
  changed_fields: string[];
  changed_selectors?: string[];
  discovery_changed: boolean;
  scope_changed: boolean;
  market_changed: boolean;
  currency_changed: boolean;
  notes?: string;
}

export interface RuleIssueCheck {
  sample: string;
  expected: string;
  passed: boolean;
  observed?: string;
  detail?: string;
}

export interface RuleRegression {
  field: string;
  sample: string;
  before?: unknown;
  after?: unknown;
  reason?: string;
}

export interface RuleValidation {
  status: "PASSED" | "FAILED" | "INCOMPLETE";
  status_reasons?: string[];
  candidate_smoke?: {
    executed: boolean;
    valid_products: number;
    failed_products: number;
    excluded_products: number;
    currencies: Record<string, number>;
    product_samples?: unknown[];
  };
  issue_checks: RuleIssueCheck[];
  regression: {
    checked: number;
    regressions: RuleRegression[];
    executed?: boolean;
    required?: boolean;
    required_checked?: number;
    reason?: string;
    source_rule_version?: string | null;
  };
  content_audit: {
    products_checked: number;
    description_gaps: number;
    samples?: unknown[];
  };
  diff: {
    changed_fields: string[];
    discovery_changed: boolean;
    market_changed?: boolean;
    currency_changed?: boolean;
  };
  evidence_sha256: string;
  valid_products?: number;
  failed_products?: number;
  currencies?: Record<string, number>;
  stop_reason?: string | null;
}

export interface RuleVersionRecord {
  rule_id: string;
  rule_version: string;
  sha256: string;
  package_sha256?: string | null;
  parent_version: string | null;
  status: "candidate" | "active" | "superseded" | "rejected" | "retired";
  source_build_id: string | null;
  source_feedback_id: string | null;
  path: string;
  created_at: string;
  activated_at: string | null;
  activated_by: string | null;
  reviewed_by: string | null;
  reviewed_at: string | null;
  notes: string | null;
  change_summary?: RuleChangeSummary | null;
  validation?: RuleValidation | null;
}

export interface RuleVersionListResponse {
  total: number;
  items: RuleVersionRecord[];
}

export interface RuleSourceResponse {
  rule_id: string;
  rule_version: string;
  sha256: string | null;
  actual_sha256: string | null;
  sha256_matches: boolean | null;
  status: string | null;
  path: string | null;
  content: string;
  format: "yaml";
  kind: "current" | "candidate" | "template";
  empty: boolean;
}

export interface WorkbenchTaskRuleRecord extends RuleVersionRecord {
  origin_task_id?: string | null;
  is_current: boolean;
  validation_status: string | null;
}

export interface TaskRuleActivationRecord {
  activation_id: string;
  request_id: string;
  node_id: string;
  rule_id: string;
  action: "activate" | "rollback" | "restore";
  from_version: string | null;
  from_sha256: string | null;
  to_version: string;
  to_sha256: string;
  reason: string | null;
  actor: string;
  created_at: string;
}

export interface WorkbenchTaskRulePrevious {
  rule_version: string;
  sha256: string | null;
  source_build_id?: string | null;
  activated_at?: string | null;
}

export interface WorkbenchTaskRulesResponse {
  node_id: string;
  rule_id: string;
  current: {
    rule_id: string;
    rule_version: string;
    sha256: string | null;
    path: string;
    activated_at?: string | null;
    created_at?: string | null;
    source_build_id?: string | null;
  } | null;
  pending_update?: WorkbenchTaskRuleRecord | null;
  latest_candidate?: WorkbenchTaskRuleRecord | null;
  previous?: WorkbenchTaskRulePrevious | null;
  can_restore?: boolean;
  versions: WorkbenchTaskRuleRecord[];
  version_total: number;
  candidates: WorkbenchTaskRuleRecord[];
  activations: TaskRuleActivationRecord[];
  needs_update: boolean;
  result_stale: boolean;
}

export interface SiteRuleCandidate {
  rule_version: string;
  sha256: string;
  build_id: string | null;
  validation_status: string | null;
  change_summary?: RuleChangeSummary | null;
  validation?: RuleValidation | null;
  created_at: string;
}

export interface SiteRuleResponse {
  site_key: string;
  rule_id: string | null;
  active: {
    rule_version: string;
    sha256: string;
    path: string;
    activated_at: string | null;
  } | null;
  candidates: SiteRuleCandidate[];
  stale_tasks: number;
  open_feedback: number;
  retired_at: string | null;
  retired_by: string | null;
}

export interface RuleCleanupReferences {
  tasks: number;
  builds: number;
  builds_active: number;
  feedback: number;
  site_rules: number;
  workbench_defs: number;
  activations: number;
  child_versions: number;
  samples: Record<string, Array<Record<string, unknown>>>;
}

export interface RuleVersionCleanupPreview {
  rule_id: string;
  rule_version: string;
  sha256: string;
  status: RuleVersionRecord["status"];
  path: string;
  file_exists: boolean;
  bytes: number;
  references: RuleCleanupReferences;
  blockers: string[];
  warnings: string[];
  can_purge: boolean;
  can_trash?: boolean;
}

export interface RuleRunCleanupItem {
  task_id: string;
  status: string;
  error?: string;
  residual_paths?: string[];
}

export interface RuleRunCleanupResult {
  cleanup_id: string;
  run_ids: string[];
  status: string;
  bytes: number;
  files?: number;
  residual_paths?: string[];
  errors?: string[];
  results: RuleRunCleanupItem[];
  duplicate?: boolean;
  audit?: Record<string, unknown>;
}

export interface RuleCleanupResult {
  purged: boolean;
  moved_to_trash?: boolean;
  cleanup_id: string;
  rule_id: string;
  rule_version: string;
  sha256: string;
  path: string;
  bytes: number;
  file_removed: boolean;
  residual_path: string | null;
  disposition?: "trash" | "purge" | null;
  trash_id?: string | null;
  references: RuleCleanupReferences;
  run_cleanup?: RuleRunCleanupResult | null;
}

export interface RuleVersionRunPreview {
  task_id: string;
  state: string;
  outcome: string | null;
  created_at: string | null;
  finished_at: string | null;
  bytes: number;
  files: number;
  feedback_count: number;
  active_builds: Array<Record<string, unknown>>;
  can_purge: boolean;
  blockers: string[];
}

export interface RuleVersionRunsPreview {
  rule_id: string;
  versions: string[];
  run_ids: string[];
  run_count: number;
  total_bytes: number;
  can_proceed: boolean;
  items: RuleVersionRunPreview[];
}

export interface RuleVersionBatchCleanupPreview {
  rule_id: string;
  versions: string[];
  items: RuleVersionCleanupPreview[];
  blockers: Record<string, string[]>;
  warnings: Record<string, string[]>;
  deletable_versions: string[];
  can_proceed: boolean;
  total_bytes: number;
}

export interface RuleVersionBatchCleanupResult {
  cleanup_id: string;
  rule_id: string;
  versions: string[];
  disposition: string;
  status: string;
  total_bytes: number;
  moved_to_trash: boolean;
  trash_ids: string[];
  residual_paths: string[];
  results: RuleCleanupResult[];
  run_cleanup?: RuleRunCleanupResult | null;
}

export interface RuleActivationResponse {
  activated?: boolean;
  rolled_back?: boolean;
  site: {
    site_key: string;
    active?: { rule_version: string; sha256: string; path?: string };
  };
  previous: { rule_version: string | null; sha256: string | null };
  feedback?: FeedbackRecord | null;
}

export interface BuildSummary {
  build_id: string;
  state: string;
  outcome: string | null;
  queue_position?: number | null;
  proxy: string | null;
  error: string | null;
  approval_required?: boolean;
  cancellable_onboarding?: boolean;
  rule: RuleRef | null;
  updated_at: string;
}

/** List-friendly build fields from ``GET /api/builds?view=summary``. */
export interface BuildListItem {
  build_id: string;
  site_key: string;
  origin_task_id?: string | null;
  origin_task?: { node_id: string; name: string } | null;
  state: string;
  outcome: string | null;
  queue_position?: number | null;
  mode: "build" | "repair" | "rebuild";
  session_id?: string | null;
  workspace?: string | null;
  reasoning_capture_enabled?: boolean;
  error: string | null;
  rule: {
    rule_id: string;
    rule_version: string;
    path?: string | null;
  } | null;
  source_rule?: {
    rule_version: string | null;
    sha256: string | null;
  } | null;
  candidate_rule?: {
    rule_version: string | null;
    sha256: string | null;
  } | null;
  validation?: { status?: string | null } | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface BuildDeleteRuleReference {
  rule_id: string;
  rule_version: string;
}

export interface BuildDeleteFeedbackReference {
  feedback_id: string;
  task_id: string;
  status: string;
}

export interface BuildDeleteBlocker {
  build_id: string;
  code: string;
  message: string;
}

export interface BuildDeletePreviewItem {
  build_id: string;
  site_key: string;
  state: string;
  outcome: string | null;
  workspace_exists: boolean;
  bytes: number;
  files: number;
  continuations: number;
  rule_references: BuildDeleteRuleReference[];
  feedback_references: BuildDeleteFeedbackReference[];
  blockers: BuildDeleteBlocker[];
  can_delete: boolean;
}

export interface BuildDeletePreview {
  requested: number;
  items: BuildDeletePreviewItem[];
  missing: string[];
  deletable_build_ids: string[];
  blocked_build_ids: string[];
  blockers: BuildDeleteBlocker[];
  can_delete: boolean;
  total_bytes: number;
  total_files: number;
}

export interface BuildDeleteResult {
  duplicate?: boolean;
  deleted: number;
  build_ids: string[];
  bytes: number;
  files: number;
  cleanup?: Record<string, unknown>;
}

export interface BuildEvent {
  type: string;
  source_type: string;
  session_id: string | null;
  data: Record<string, unknown>;
  created_at: string;
}

export interface BuildRepair {
  round: number;
  error: string;
  resolved?: boolean;
  started_at?: string | null;
  finished_at?: string | null;
  [key: string]: unknown;
}

export interface BuildContinuation {
  request_id: string;
  state: "ACCEPTED" | "FAILED";
  message_chars: number;
  error: string | null;
  created_at: string;
}

export interface BuildArchiveConfig {
  mode?: string;
  root?: string | null;
  sample_limit?: number;
  max_bytes?: number | null;
  [key: string]: unknown;
}

export interface BuildArchiveStats {
  pages: number;
  bytes: number;
  [key: string]: unknown;
}

export interface BuildDependencyRequest {
  request_id: string;
  package: string;
  version: string | null;
  manager: string | null;
  scope: string | null;
  reason: string | null;
  source: string | null;
  fallback: string | null;
}

export interface HarnessCapabilities {
  pause_mode: "tool_boundary" | "abort_only" | "none";
  permissions: "native_ask" | "host_policy" | "none";
  dependency_requests: boolean;
  continue_session: boolean;
  fork_session: boolean;
  adopt_session: boolean;
  model_discovery: boolean;
  model_probe: boolean;
  session_link: boolean;
  usage: boolean;
}

export interface HarnessInfo {
  id: string;
  label: string;
  version: string | null;
}

export interface BuildStatus {
  build_id: string;
  site_key: string;
  origin_task_id?: string | null;
  origin_task?: { node_id: string; name: string } | null;
  state: string;
  outcome: string | null;
  queue_position?: number | null;
  mode: "build" | "repair" | "rebuild";
  harness?: HarnessInfo;
  capabilities?: HarnessCapabilities;
  workspace: string | null;
  session_id: string | null;
  recoverable?: boolean;
  model: Record<string, unknown> | null;
  proxy: string | null;
  proxy_configured: boolean;
  build_assist?: boolean;
  context_mode?: string | null;
  context_source_build_id?: string | null;
  context_source_session_id?: string | null;
  error: string | null;
  rule: RuleRef | null;
  feedback_id?: string | null;
  feedback_ids?: string[];
  parent_build_id?: string | null;
  feedbacks?: Array<{
    feedback_id: string;
    task_id: string;
    status: FeedbackStatus;
    category: FeedbackCategory;
    expectation: string;
    applies_to: "CURRENT_RUN" | "NEXT_RUN";
    rerun_task_id: string | null;
    resolution: FeedbackResolution | null;
    rule_id: string | null;
    rule_version: string | null;
  }>;
  source_rule?: { rule_version: string | null; sha256: string | null } | null;
  candidate_rule?: { rule_version: string | null; sha256: string | null } | null;
  error_class?: string | null;
  change_summary?: RuleChangeSummary | null;
  validation?: RuleValidation | null;
  created_at: string;
  updated_at: string;
  started_at: string | null;
  finished_at: string | null;
  elapsed_seconds: number | null;
  turn_started_at?: string | null;
  turn_elapsed_seconds?: number | null;
  events: BuildEvent[];
  pending_permissions: Array<Record<string, unknown>>;
  pending_dependencies: string[];
  pending_dependency_requests?: BuildDependencyRequest[];
  dependency_installer_configured?: boolean;
  trace_available: boolean;
  harness_log_available?: boolean;
  reasoning_capture_enabled: boolean;
  reasoning_live: boolean;
  reasoning_retained: boolean;
  repair_limit: number;
  repair_round: number;
  repairs: BuildRepair[];
  continuations: BuildContinuation[];
  archive: BuildArchiveConfig | null;
  archive_stats: BuildArchiveStats | null;
  catalog: { catalog_scope?: string; catalog_products?: number } | null;
  onboarding_budget?: Partial<OnboardingBudget> | null;
  token_usage?: { input?: number; output?: number; reasoning?: number } | null;
}

export interface BuildResponse {
  accepted?: boolean;
  build: BuildStatus;
}

export interface BuildEfficiencySignal {
  code: string;
  severity: "info" | "review" | "high";
  summary: string;
  evidence?: Record<string, unknown>;
}

export interface BuildEfficiency {
  schema_version: number;
  build_id: string;
  available: boolean;
  reason?: string | null;
  generated_at?: string;
  generated_by?: string;
  llm_calls?: number;
  engine_capabilities?: {
    version?: string | null;
    sha256?: string | null;
    injected?: boolean;
  };
  skills?: {
    recorded: boolean;
    scrapling_official_available: boolean;
    count?: number;
  };
  model?: Record<string, unknown> | null;
  tools?: {
    total: number;
    failed: number;
    nonzero_exit?: number;
    failure_rate: number | null;
    by_tool: Record<string, number>;
    slowest: Array<{
      tool: string;
      duration_ms: number | null;
      trace_index: number;
    }>;
  };
  messages?: number;
  phases?: number;
  timing?: {
    time_to_rule_ms: number | null;
    duration_ms: number | null;
  };
  repairs?: { rounds: number; limit: number };
  validation?: { status: string | null; reasons: string[] };
  budget?: {
    max_seconds: number | null;
    used_seconds: number | null;
    used_ratio: number | null;
    exhausted: boolean;
  };
  tokens?: Record<string, number> | null;
  cost?: number | null;
  signals?: BuildEfficiencySignal[];
  limitations?: string[];
}

export interface BuildListResponse {
  builds: BuildStatus[];
}

export interface SessionLink {
  session_id: string | null;
  url: string | null;
  available: boolean;
  reason: "NO_SESSION" | "SESSION_DELETED" | "WEB_UNAVAILABLE" | "UNSUPPORTED" | null;
}

export type BuildModelPoolSource = "settings" | "env" | "none";

export interface BuildModelCatalogEntry {
  id: string;
  label: string;
  variants: string[];
  probe_supported: boolean;
}

export interface BuildConfig {
  available: boolean;
  unavailable_reason?: "read_only" | "disabled" | "unconfigured" | null;
  reasoning_capture_enabled: boolean;
  max_repair_rounds: number;
  models?: BuildModelOption[];
  default_model?: string | null;
  model_pool_source?: BuildModelPoolSource;
  model_pool_editable?: boolean;
  model_pool_override?: boolean;
  model_catalog?: BuildModelCatalogEntry[];
  onboarding_budget?: OnboardingBudget;
  onboarding_budget_override?: boolean;
}

export interface OnboardingBudget {
  max_seconds: number;
  max_input_tokens: number;
  max_output_tokens: number;
}

export interface BuildModelCapabilities {
  tools: boolean;
  input: string[];
  output: string[];
}

export interface AvailableBuildModel {
  id: string;
  provider: string;
  model: string;
  label: string;
  variants: string[];
  probe_supported: boolean;
  known: boolean;
  context_window?: number | null;
  max_output_tokens?: number | null;
  capabilities?: BuildModelCapabilities | null;
  status?: string | null;
  enabled?: boolean | null;
  max_tokens_field?: string;
}

export interface AvailableBuildModelsResponse {
  models: AvailableBuildModel[];
  error: string | null;
}

export type SubscriptionProviderID = "opencode-go" | "commandcode-goat";

export interface SubscriptionProviderWindow {
  key: string;
  label: string;
}

export interface SubscriptionProvider {
  id: string;
  label: string;
  description: string;
  docs_url: string;
  windows: SubscriptionProviderWindow[];
}

export interface SubscriptionWindow {
  key: string;
  label: string;
  used_percent: number | null;
  resets_at: string | null;
  status: string;
  used?: number | null;
  limit?: number | null;
  unit?: string | null;
}

export interface SubscriptionCredits {
  monthly_remaining: number;
  monthly_granted: number | null;
  purchased: number;
  premium: number;
  opensource: number;
  unit?: string | null;
}

export interface SubscriptionPlan {
  id: string;
  label: string;
  status: string | null;
  monthly_grant: number | null;
  renews_at?: string | null;
  payment_method?: string | null;
  workspace?: string | null;
  cancel_at_period_end?: boolean | null;
}

export interface SubscriptionWallet {
  balance: number | null;
  available: number | null;
  currency: string;
}

export interface SubscriptionUsageModel {
  id: string;
  name: string;
  limit_usd: number | null;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cost_usd: number;
}

export interface SubscriptionUsageDay {
  day: string;
  model_id: string;
  name: string;
  limit_usd: number | null;
  requests: number;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cost_usd: number;
}

export interface SubscriptionUsageSummary {
  plan_id: string;
  period_start: string | null;
  period_end: string | null;
  range_start: string;
  range_end: string;
  available_start?: string | null;
  available_end?: string | null;
  models: SubscriptionUsageModel[];
  daily?: SubscriptionUsageDay[];
  total_cost_usd: number;
}

export interface SubscriptionSnapshot {
  captured_at: string;
  provider: string;
  windows: SubscriptionWindow[];
  credits: SubscriptionCredits | null;
  plan: SubscriptionPlan | null;
  billing_period_end: string | null;
  wallet?: SubscriptionWallet | null;
  usage?: SubscriptionUsageSummary | null;
}

export interface SubscriptionAccountError {
  kind: string;
  message: string;
  status_code?: number | null;
  retry_after?: number | null;
  at?: string;
}

export interface SubscriptionAccount {
  id: string;
  provider: string;
  label: string;
  key_hint: string;
  key_set: boolean;
  created_at: string;
  updated_at: string;
  snapshot: SubscriptionSnapshot | null;
  error: SubscriptionAccountError | null;
  opencode: {
    credential_id: string | null;
    integration: string | null;
    synced_at: string | null;
    origin: string | null;
  };
}

export interface SubscriptionOpenCodeConnection {
  provider: SubscriptionProviderID;
  integration_id: string;
  credential_id: string;
  label: string;
  active: boolean;
  key_hint: string;
  linked_account_id: string | null;
  matching_account_id: string | null;
  key_matches: boolean;
}

export interface SubscriptionOpenCodeStatus {
  available: boolean;
  error: string | null;
  connections: SubscriptionOpenCodeConnection[];
  checked_at: string;
}

export interface SubscriptionOpenCodeImportResponse extends SubscriptionOverview {
  imported: SubscriptionAccount[];
  linked: SubscriptionAccount[];
  skipped: unknown[];
  opencode: SubscriptionOpenCodeStatus;
}

export interface SubscriptionOverview {
  providers: SubscriptionProvider[];
  accounts: SubscriptionAccount[];
  updated_at: string;
  refreshed_at?: string;
  account?: SubscriptionAccount;
}

export interface SubscriptionHistorySample {
  captured_at: string;
  provider: string;
  windows: Array<{ key: string; used_percent: number | null }>;
}

export interface SubscriptionHistoryResponse {
  account_id: string;
  hours: number;
  samples: SubscriptionHistorySample[];
}

export interface SubscriptionModel {
  id: string;
  name: string;
  context: number | null;
  output: number | null;
  variants: string[];
  description: string;
  monthly_usage: Record<string, number>;
  supported_endpoints: string[];
  kind?: string;
  testable?: boolean;
  test_protocol?: string | null;
  test_reason?: string | null;
  subscription_enabled?: boolean | null;
  health?: Record<string, BuildModelHealth>;
}

export interface SubscriptionModelsResponse {
  account_id: string;
  provider: string;
  models: SubscriptionModel[];
  fetched_at: string;
}

export interface ModelProbeAttempt {
  protocol?: string;
  max_tokens_field?: string | null;
  variant?: string;
  variant_style?: string;
  status: "ok" | "failed";
  code: string | null;
  http_status?: number | null;
  request_id?: string | null;
  provider_error?: {
    type?: string;
    code?: string;
    message?: string;
  } | null;
  latency_ms?: number;
  output_tokens?: number;
  reasoning_tokens?: number;
}

export interface BuildModelHealth {
  status: "ok" | "failed";
  code: string | null;
  checked_at: string;
  latency_ms: number;
  protocol?: string;
  http_status?: number | null;
  request_id?: string | null;
  provider_error?: {
    type?: string;
    code?: string;
    message?: string;
  } | null;
  attempts?: ModelProbeAttempt[];
  usage?: {
    input_tokens?: number | null;
    output_tokens?: number | null;
    reasoning_tokens?: number | null;
  } | null;
  output_text?: string;
  finish_reason?: string | null;
  variant?: string;
  variant_style?: string;
  variant_applied?: boolean;
  variant_note?: string | null;
  catalog_ms?: number;
  retry_after?: number | null;
  error?: string | null;
}

export interface SubscriptionModelCheckResponse {
  account_id: string;
  provider: string;
  model_id: string;
  variant: string;
  result: BuildModelHealth;
}

export interface BuildModelOption {
  id: string;
  label: string;
  variant: string;
  variants: string[];
  probe_supported: boolean;
  known?: boolean;
  health: Record<string, BuildModelHealth | undefined>;
  context_window?: number | null;
  max_output_tokens?: number | null;
  capabilities?: BuildModelCapabilities | null;
}

export interface BuildMessage {
  created_at: string;
  text: string;
  role?: string;
}

export type DiffLineType = "context" | "add" | "remove";

export interface DiffLine {
  type: DiffLineType;
  old_line: number | null;
  new_line: number | null;
  text: string;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface ToolChange {
  path: string;
  additions: number;
  deletions: number;
  hunks: DiffHunk[];
  truncated: boolean;
}

export interface ToolWrite {
  path: string;
  content: string;
  line_count: number;
  truncated: boolean;
  omitted?: boolean;
}

export interface BuildTimelineItem {
  kind: "text" | "reasoning" | "tool";
  created_at: string | null;
  role?: string;
  text?: string;
  prompt_kind?: "build" | "repair" | "rebuild" | "continue" | string;
  label?: string;
  detail?: string | null;
  detail_label?: string | null;
  detail_truncated?: boolean;
  unavailable?: boolean;
  name?: string;
  status?: string;
  input?: unknown;
  output?: string | null;
  duration_ms?: number | null;
  change?: ToolChange;
  write?: ToolWrite;
  images?: BuildVisualItem[];
}

export interface BuildVisualItem {
  kind: "screenshot" | "product_image" | "image";
  name: string;
  url: string;
  bytes: number;
  content_type: string;
  modified_at?: string | null;
}

export interface BuildVisualEvidence {
  available: boolean;
  status: "complete" | "missing" | "blocked" | "unavailable" | string;
  items: BuildVisualItem[];
  missing?: string[];
  blocker?: string | null;
  review_status?: string;
  vision_supported?: string;
  baseline?: {
    product_url?: string | null;
    viewport?: { width?: number | null; height?: number | null };
    expected?: {
      name?: string | null;
      price_amount?: number | null;
      price_currency?: string | null;
    };
  } | null;
}

export interface BuildAttributeGroup {
  label: string;
  kind: string;
  selector?: string;
  values: string[];
  extracted_values: string[];
  status: string;
  note?: string;
}

export interface BuildAttributeAudit {
  available: boolean;
  status: "complete" | "partial" | "missing" | "unavailable" | string;
  groups: BuildAttributeGroup[];
  category_profile?: {
    key?: string;
    expected?: string[];
    missing?: string[];
  } | null;
  summary?: {
    option_groups?: number;
    option_values?: number;
    tables?: number;
    key_value_blocks?: number;
  };
  missing?: string[];
  notes?: string;
}

export interface BuildMessages {
  build_id: string;
  state: string;
  live: boolean;
  messages: BuildMessage[];
  reasoning: BuildMessage[];
  reasoning_retained: boolean;
  timeline: BuildTimelineItem[];
  timeline_truncated: boolean;
  visual_evidence?: BuildVisualEvidence | null;
  attribute_audit?: BuildAttributeAudit | null;
  truncated: boolean;
}

export interface SiteRatePolicy {
  per_domain_rps: number | null;
  concurrency: number | null;
  delay_ms: number | null;
  max_attempts: number | null;
  backoff_ms: number | null;
}

export const PROXY_UNHEALTHY_EVENT = "ecom:proxy-unhealthy";

export interface ProxyHealthInstance {
  id: string;
  label: string;
  status: string;
  startable: boolean;
  start_blocked_reason: string;
}

export interface ProxyHealthInfo {
  ok: boolean;
  url: string;
  host: string;
  port: number | null;
  error: string;
  latency_ms: number | null;
  instance: ProxyHealthInstance | null;
}

export class ApiError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    options: { code?: string; details?: Record<string, unknown> } = {},
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = options.code ?? "";
    this.details = options.details ?? {};
  }
}

function query(params: Record<string, string | number | boolean | undefined>): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "" || value === false) continue;
    search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

function notifyProxyUnhealthy(details: Record<string, unknown>): void {
  if (typeof window === "undefined") return;
  const proxy = details.proxy;
  if (typeof proxy !== "object" || proxy === null) return;
  window.dispatchEvent(
    new CustomEvent<ProxyHealthInfo>(PROXY_UNHEALTHY_EVENT, {
      detail: proxy as ProxyHealthInfo,
    }),
  );
}

async function apiError(response: Response): Promise<ApiError> {
  let message = `请求失败 (${response.status})`;
  let code = "";
  let details: Record<string, unknown> = {};
  try {
    const body = (await response.json()) as {
      detail?: unknown;
      error?: { code?: unknown; message?: unknown; details?: unknown };
    };
    if (typeof body.error?.message === "string") {
      message = body.error.message;
    } else if (typeof body.detail === "string") {
      message = body.detail;
    } else if (Array.isArray(body.detail)) {
      message = body.detail
        .map((item) =>
          typeof item === "object" && item && "msg" in item
            ? String((item as { msg: unknown }).msg)
            : JSON.stringify(item),
        )
        .join("；");
    } else if (typeof body.detail === "object" && body.detail !== null) {
      const detail = body.detail as {
        code?: unknown;
        message?: unknown;
        details?: unknown;
      };
      if (typeof detail.message === "string") message = detail.message;
      if (typeof detail.code === "string") code = detail.code;
      if (typeof detail.details === "object" && detail.details !== null) {
        details = detail.details as Record<string, unknown>;
      }
    }
    if (typeof body.error?.code === "string") code = body.error.code;
    if (typeof body.error?.details === "object" && body.error.details !== null) {
      details = body.error.details as Record<string, unknown>;
    }
  } catch {
    // Fall through to the status text.
  }
  if (code === "PROXY_UNHEALTHY") notifyProxyUnhealthy(details);
  return new ApiError(message, response.status, { code, details });
}

function redirectToLogin(): void {
  if (typeof window === "undefined") return;
  const current = `${window.location.pathname}${window.location.search}`;
  if (current.startsWith("/login")) return;
  window.location.assign(`/login?next=${encodeURIComponent(current)}`);
}

async function getJson<T>(
  url: string,
  signal?: AbortSignal,
  cache: RequestCache = "no-store",
): Promise<T> {
  const response = await fetch(url, {
    credentials: "same-origin",
    cache,
    headers: { Accept: "application/json" },
    signal,
  });
  if (!response.ok) {
    if (response.status === 401 && !url.startsWith("/api/auth/")) {
      redirectToLogin();
    }
    throw await apiError(response);
  }
  return (await response.json()) as T;
}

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

async function sendJson<T>(
  url: string,
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  body?: unknown,
): Promise<T> {
  const response = await fetch(url, {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-Requested-With": "XMLHttpRequest",
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!response.ok) {
    if (response.status === 401 && !url.startsWith("/api/auth/")) {
      redirectToLogin();
    }
    throw await apiError(response);
  }
  return (await response.json()) as T;
}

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

export interface WorkbenchStartResponse {
  created?: boolean;
  task: TaskSummary | null;
  node_id?: string;
  onboarding?: { site_key: string; build_id: string }[];
  build?: {
    build_id: string;
    state: string;
    outcome: string | null;
    error?: string | null;
    rule?: unknown;
  } | null;
}

export interface WorkbenchStartWarning {
  code: string;
  message: string;
  requires_ack: boolean;
}

export interface WorkbenchStartBlocker {
  code: string;
  message: string;
}

export interface WorkbenchStartBrowser {
  required: boolean;
  engines: string[];
  headless: boolean | null;
  assist_allowed?: boolean;
  rule_headless?: boolean;
}

export interface WorkbenchStartPreview {
  node_id: string;
  name: string;
  kind: "onboarding" | "sample" | "production";
  definition: WorkbenchDefinition;
  rule: {
    task_version: string | null;
    current_version: string | null;
    active_version: string | null;
    is_current: boolean;
    historical: boolean;
    status: string | null;
    validation_status: string | null;
    needs_update: boolean;
    task_status: string | null;
  };
  market: string | null;
  language: string | null;
  task_type: string;
  collection_mode: string;
  browser_assist?: boolean;
  browser: WorkbenchStartBrowser | null;
  limits: {
    max_urls: number | null;
    max_products: number | null;
    max_seconds: number | null;
    max_attempts: number;
  };
  limits_source: Record<string, "task" | "default" | "sample">;
  scope: {
    entry_url: string;
    target_entry: string | null;
    max_urls: number | null;
    max_products: number | null;
    max_seconds: number | null;
  };
  warnings: WorkbenchStartWarning[];
  blockers: WorkbenchStartBlocker[];
  proxy?: ProxyHealthInfo | null;
  can_start: boolean;
  requires_confirmation: boolean;
  requires_historical_ack?: boolean;
  acknowledge: {
    stale_rule: boolean;
    historical_rule?: boolean;
    unlimited_limits: boolean;
  };
  onboarding: { max_products: number } | null;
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

export interface TaskEventItem extends Record<string, unknown> {
  seq: number;
}

export interface TaskEventHistoryPage {
  items: TaskEventItem[];
  total: number;
  has_more: boolean;
  oldest_seq: number | null;
  newest_seq: number | null;
}

export interface TaskEventHistoryOptions {
  limit?: number;
  before?: number;
  after?: number;
  tail?: number;
  signal?: AbortSignal;
}

export function getTaskEventsHistory(
  taskId: string,
  options: TaskEventHistoryOptions = {},
): Promise<TaskEventHistoryPage> {
  return getJson<TaskEventHistoryPage>(
    `/api/tasks/${encodeURIComponent(taskId)}/events/history${query({
      limit: options.limit,
      before: options.before,
      after: options.after,
      tail: options.tail,
    })}`,
    options.signal,
  );
}

export function getTaskFeedback(
  taskId: string,
  status?: string,
  signal?: AbortSignal,
): Promise<FeedbackListResponse> {
  return getJson<FeedbackListResponse>(
    `/api/tasks/${encodeURIComponent(taskId)}/feedback${query({ status })}`,
    signal,
  );
}

export function getFeedbackList(
  filters: {
    task_id?: string;
    site_key?: string;
    status?: string;
    limit?: number;
    offset?: number;
  },
  signal?: AbortSignal,
): Promise<FeedbackListResponse> {
  return getJson<FeedbackListResponse>(`/api/feedback${query(filters)}`, signal);
}

export function createTaskFeedback(
  taskId: string,
  body: FeedbackCreateRequest,
): Promise<FeedbackCreateResponse> {
  return sendJson<FeedbackCreateResponse>(
    `/api/tasks/${encodeURIComponent(taskId)}/feedback`,
    "POST",
    body,
  );
}

export function triageFeedback(
  feedbackId: string,
  body: FeedbackTriageRequest,
): Promise<FeedbackTriageResponse> {
  return sendJson<FeedbackTriageResponse>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/triage`,
    "POST",
    body,
  );
}

export interface FeedbackRepairRequest {
  request_id: string;
  feedback_ids?: string[];
  reason?: string | null;
  max_products?: number;
  max_seconds?: number;
  repair_rounds?: number | null;
  capture_reasoning?: boolean;
}

export interface FeedbackRepairResponse {
  accepted: boolean;
  build: BuildStatus;
  feedback: FeedbackRecord;
  feedbacks?: FeedbackRecord[];
}

export function repairFeedback(
  feedbackId: string,
  body: FeedbackRepairRequest,
): Promise<FeedbackRepairResponse> {
  return sendJson<FeedbackRepairResponse>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/repair`,
    "POST",
    body,
  );
}

export interface FeedbackBundleResponse {
  can_repair: boolean;
  site_key: string | null;
  rule: { rule_id: string; rule_version: string | null; sha256: string | null } | null;
  items: FeedbackRecord[];
  blockers: { feedback_id: string; reason: string }[];
}

export function getFeedbackBundle(
  feedbackIds: string[],
): Promise<FeedbackBundleResponse> {
  return sendJson<FeedbackBundleResponse>("/api/feedback/bundle", "POST", {
    feedback_ids: feedbackIds,
  });
}

export interface FeedbackRerunRequest {
  request_id: string;
  limits?: {
    max_products?: number | null;
    max_urls?: number | null;
    max_seconds?: number | null;
    max_attempts?: number;
  };
}

export interface FeedbackRerunResponse {
  accepted: boolean;
  created: boolean;
  task: TaskSummary;
  feedback: FeedbackRecord;
  feedbacks?: FeedbackRecord[];
}

export function rerunFeedback(
  feedbackId: string,
  body: FeedbackRerunRequest,
): Promise<FeedbackRerunResponse> {
  return sendJson<FeedbackRerunResponse>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/rerun`,
    "POST",
    body,
  );
}

export function resolveFeedback(
  feedbackId: string,
  body: { request_id: string; resolution: "RESOLVED" | "WONTFIX"; note?: string },
): Promise<{ feedback: FeedbackRecord }> {
  return sendJson<{ feedback: FeedbackRecord }>(
    `/api/feedback/${encodeURIComponent(feedbackId)}/resolve`,
    "POST",
    body,
  );
}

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

export function taskEventsUrl(taskId: string, after?: number | null): string {
  const suffix = after != null ? `?after=${after}` : "";
  return `/api/tasks/${encodeURIComponent(taskId)}/events${suffix}`;
}

export function taskExportUrl(taskId: string, partial = true): string {
  return `/api/tasks/${encodeURIComponent(taskId)}/export${
    partial ? "?partial=true" : ""
  }`;
}

export type TaskDownloadKind = "csv" | "jsonl" | "summary";

export function taskDownloadUrl(taskId: string, kind: TaskDownloadKind): string {
  return `/api/tasks/${encodeURIComponent(taskId)}/download/${kind}`;
}

export interface TaskDataDirectory {
  task_id: string;
  path: string;
  exists: boolean;
  openable: boolean;
  reason: string | null;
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

export type ProxyInstanceStatus = "online" | "degraded" | "offline" | "unknown";
export type ProxyNodeHealth = "alive" | "failed" | "untested" | "disabled";
export type ProxyListenerMapping = "bound" | "rule" | "rules" | "unknown";
export type ProxyFreshness = "fresh" | "stale" | "error" | "unknown";
export type ProxyWebshareStatus =
  "active" | "bandwidth_limit" | "auth_error" | "rate_limited" | "timeout" | "unknown";

export interface ProxyInstanceSummary {
  id: string;
  label: string;
  controller: string;
  status: ProxyInstanceStatus;
  kind: string;
  client: string;
  pid: number | null;
  mixed_port: number | null;
  version: string;
  meta: boolean;
  listener_count: number;
  source: string;
  config_path?: string;
  home?: string;
  startable?: boolean;
  start_blocked_reason?: string;
  last_seen: string | null;
  last_error: string;
  secret_set: boolean;
}

export interface ProxyListener {
  name: string;
  port: number;
  protocol: string;
  listen: string;
  udp: boolean;
  country: string;
  bound_group: string | null;
  mapping: ProxyListenerMapping;
  active_connections: number;
}

export interface ProxyGroupMember {
  name: string;
  health: ProxyNodeHealth;
  delay: number | null;
}

export interface ProxyGroup {
  name: string;
  type: string;
  now: string | null;
  member_count: number;
  alive_count: number;
  untested_count: number;
  failed_count: number;
  disabled_count: number;
  test_url: string;
  interval: number | null;
  strategy: string | null;
  hash_key: string | null;
  members: ProxyGroupMember[];
  members_truncated: boolean;
}

export interface ProxySubscription {
  upload?: number | null;
  download?: number | null;
  total?: number | null;
  expire?: string | null;
}

export interface ProxyProvider {
  name: string;
  vehicle_type: string;
  type: string;
  node_count: number;
  updated_at: string | null;
  subscription: ProxySubscription | null;
  freshness: ProxyFreshness;
  test_url: string;
  interval: number | null;
}

export interface ProxyTraffic {
  download_total: number;
  upload_total: number;
  download_rate: number | null;
  upload_rate: number | null;
  sampled_at: string | null;
  active_connections?: number;
}

export interface ProxyTrafficPoint {
  sampled_at: string | null;
  download_rate: number | null;
  upload_rate: number | null;
  download_total: number | null;
  upload_total: number | null;
  active_connections: number | null;
}

export interface ProxyConnection {
  id: string;
  host: string;
  network: string;
  type: string;
  chains: string[];
  rule: string;
  rule_payload: string;
  download: number;
  upload: number;
  start: string;
  inbound_name: string;
  inbound_port: number | null;
}

export interface ProxySnapshot {
  instance: ProxyInstanceSummary;
  config: {
    mode: string;
    allow_lan: boolean;
    tun_enabled: boolean;
  };
  listeners: ProxyListener[];
  groups: ProxyGroup[];
  providers: ProxyProvider[];
  traffic: ProxyTraffic;
  traffic_history: ProxyTrafficPoint[];
  connections: ProxyConnection[];
  errors: Record<string, string>;
  collected_at: string;
}

export interface ProxyMetacubexdVersion {
  version: string;
  directory: string;
  installed_at: string;
  current: boolean;
}

export interface ProxyMetacubexdInstance {
  id: string;
  label: string;
  status: ProxyInstanceStatus;
  controller: string;
  managed: boolean;
  panel_url: string;
  external_ui: string;
  available: boolean;
  reason: string;
  http_status: number | null;
  elapsed_ms: number;
}

export interface ProxyMetacubexdStatus {
  installed: boolean;
  version: string;
  available_version: string;
  update_available: boolean;
  sha256: string;
  source_url: string;
  installed_at: string;
  file_count: number;
  directory: string;
  shared_dir: string;
  external_ui_reference: string;
  license_present: boolean;
  versions: ProxyMetacubexdVersion[];
  instances?: ProxyMetacubexdInstance[];
  already_installed?: boolean;
  installed_now?: boolean;
}

export interface ProxyInstancePanel {
  instance: ProxyInstanceSummary;
  metacubexd: ProxyMetacubexdStatus;
  managed: boolean;
  external_ui: string;
  panel_url: string;
  available: boolean;
  reason: string;
  http_status: number | null;
  elapsed_ms: number;
}

export interface ProxyOverviewInstance extends ProxyInstanceSummary {
  download_rate: number | null;
  upload_rate: number | null;
  active_connections: number;
}

export interface ProxyOverview {
  instances: ProxyOverviewInstance[];
  totals: {
    instances: number;
    online: number;
    active_connections: number;
    download_rate: number;
    upload_rate: number;
  };
  webshare: ProxyWebshareSummary | null;
  errors: Record<string, string>;
  discovered_at: string;
}

export interface ProxyEntry {
  url: string;
  port: number;
  instance_id: string;
  instance_label: string;
  kind: "mixed" | "listener";
  name: string;
  country: string | null;
  group: string | null;
  alive: number | null;
  total: number | null;
  protocol: string;
}

export interface ProxyEntriesPayload {
  entries: ProxyEntry[];
  errors: Record<string, string>;
  collected_at: string;
}

export interface ProxyWebshareGroup {
  key: string;
  label: string;
  countries: string[];
  total: number;
  valid: number;
  share: number;
  last_verification: string | null;
  cities: Record<string, number>;
  asn_count: number;
}

export interface ProxyWebshareProxy {
  id: string;
  address: string;
  port: number;
  country: string;
  city: string;
  asn: string;
  asn_number: number | null;
  valid: boolean;
  last_verification: string | null;
}

export interface ProxyWebshareNodeTestRequestDetails {
  method: string;
  url: string;
  user_agent: string;
  timeout_ms: number;
  connect_timeout_ms: number;
  status_code: number | null;
}

export interface ProxyWebshareNodeTest {
  proxy_id: string;
  ok: boolean;
  latency_ms: number;
  exit_ip: string;
  tested_at: string;
  error?: { code: string; message: string } | null;
  request?: ProxyWebshareNodeTestRequestDetails | null;
}

export interface ProxyWebshareNodeTestBatch {
  summary: {
    requested: number;
    ok: number;
    failed: number;
    duration_ms: number;
    tested_at: string;
    concurrency: number;
  };
  results: ProxyWebshareNodeTest[];
}

export interface ProxyWebshareStats {
  bandwidth_total: number;
  bandwidth_limit_bytes: number;
  used_ratio: number | null;
  requests_total: number;
  requests_successful: number;
  requests_failed: number;
  last_request_sent_at: string | null;
  bandwidth_warning: boolean;
}

export interface ProxyWebsharePool {
  plan_id: string;
  source: string;
  fetched_at: string;
  total: number;
  valid: number;
  groups: ProxyWebshareGroup[];
  plan: {
    id: number | null;
    status: string | null;
    bandwidth_limit_gb: number | null;
    proxy_count: number | null;
    proxy_type: string | null;
  };
  subscription: {
    plan: number | null;
    term: string | null;
    will_renew: boolean;
    start_date: string | null;
    end_date: string | null;
  };
  stats: ProxyWebshareStats;
  list_status: {
    state: string | null;
    is_proxy_used: boolean;
  };
  status: ProxyWebshareStatus;
  proxies: ProxyWebshareProxy[];
}

export interface ProxyWebshareSummary {
  configured: boolean;
  total: number;
  valid: number;
  groups: ProxyWebshareGroup[];
  status: string | null;
  fetched_at: string;
  error: { code: string; message: string } | null;
}

export interface ProxyWebshareSettings {
  configured: boolean;
  api_key_masked: string;
  download_url_masked: string;
  outbound_proxy_masked: string;
  outbound_proxies: string[];
  outbound_active_masked?: string;
  refresh_interval: number;
  health_check_interval: number;
  health_check_url: string;
  health_expected_status: number;
  health_failure_threshold: number;
  block_trackers: boolean;
  enabled: boolean;
  source: "env" | "private" | "none";
}

export interface ProxyManualInstanceSummary {
  label: string;
  controller: string;
  config_path: string;
  home?: string;
  binary_path?: string;
  secret_set: boolean;
}

export interface ProxySettingsView {
  webshare: ProxyWebshareSettings;
  instances: ProxyManualInstanceSummary[];
}

export interface ProxyWebshareView {
  configured: boolean;
  settings: ProxyWebshareSettings;
  pool: ProxyWebsharePool | null;
  error: { code: string; message: string } | null;
  can_test_nodes?: boolean;
}

export interface ProxyWebshareUsage {
  mode: "api" | "download" | "none";
  bandwidth: {
    used_bytes: number | null;
    limit_bytes: number | null;
    remaining_bytes: number | null;
  } | null;
  subscription: ProxyWebsharePool["subscription"] | null;
  requests: {
    total: number;
    successful: number;
    failed: number;
    last_request_sent_at: string | null;
  } | null;
  fetched_at: string;
  error: { code: string; message: string } | null;
}

export interface ProxyWebshareActivityItem {
  timestamp: string;
  protocol: string;
  domain: string;
  hostname: string;
  port: number | null;
  bytes: number;
  request_duration: number | null;
  error_reason: string;
  success: boolean;
  proxy_address: string;
}

export interface ProxyWebshareActivityPage {
  mode: "api";
  items: ProxyWebshareActivityItem[];
  count: number;
  has_more: boolean;
  next_starting_after: string;
  minutes: number;
  failed_only: boolean;
  window_start?: string;
  window_end?: string;
  outbound_masked?: string;
  fetched_at: string;
}

export interface ProxyWebshareConfigGroup {
  key: string;
  name: string;
  label: string;
  port: number;
  countries: string[];
  filter: string;
  nodes: number;
}

export interface ProxyWebshareConfigListener {
  name: string;
  type: string;
  port: number;
  listen: string;
  udp: boolean;
  proxy: string;
}

export interface ProxyWebshareConfigValidation {
  ok: boolean | null;
  skipped: boolean;
  output: string;
}

export interface ProxyWebshareConfigTarget {
  id: string;
  label: string;
  controller: string;
  status: string;
  config_path: string;
  mixed_port: number | null;
  pid: number | null;
  listener_count: number;
}

export interface ProxyWebshareConfigSummary {
  provider_nodes: number;
  by_country: Record<string, number>;
  groups: ProxyWebshareConfigGroup[];
  listeners: ProxyWebshareConfigListener[];
  mixed_port: number;
  controller: string;
  provider_path: string;
  config_hash: string;
  provider_hash: string;
  warnings: string[];
  skipped: Array<{ id: string; country: string; reason: string }>;
}

export interface ProxyWebshareConfigBackup {
  name: string;
  created_at: string | null;
  reason: string;
  provider_nodes: number;
  groups: string[];
  ports: number[];
  has_live_config: boolean;
  has_provider: boolean;
  rollback_eligible: boolean;
}

export interface ProxyWebshareConfigState extends ProxyWebshareConfigSummary {
  version: number;
  applied_at: string;
  provider_refreshed_at: string;
  instance_id: string;
  label: string;
  live_config_path: string;
  runtime_config_path: string;
  rolled_back_at?: string;
  rollback_backup?: string;
}

export interface ProxyWebshareConfigView {
  target: ProxyWebshareConfigTarget | null;
  generated: boolean;
  applied: boolean;
  rolled_back: boolean;
  provider_nodes: number;
  provider_path: string;
  config_path: string;
  runtime_config_path: string;
  live_config_path: string;
  state: ProxyWebshareConfigState | null;
  backups: ProxyWebshareConfigBackup[];
  pool_fetched_at: string;
  provider_refreshed_at: string;
  provider_stale: boolean;
  warnings: string[];
}

export interface ProxyWebshareConfigPreview {
  target: ProxyWebshareConfigTarget;
  summary: ProxyWebshareConfigSummary;
  conflicts: Array<{ port: number; pid: number | null }>;
  validation: ProxyWebshareConfigValidation;
  provider_path: string;
  config_path: string;
  runtime_config_path: string;
  live_config_path: string;
}

export interface ProxyWebshareConfigResult {
  ok: boolean;
  target?: ProxyWebshareConfigTarget;
  summary?: ProxyWebshareConfigSummary;
  validation?: ProxyWebshareConfigValidation;
  backup?: string;
  state?: ProxyWebshareConfigState;
  provider_nodes?: number;
}

export interface ProxyActionRequest {
  action:
    | "select"
    | "delay"
    | "refresh_provider"
    | "close_connection"
    | "close_all_connections"
    | "set_mode"
    | "apply_config";
  group?: string;
  target?: string;
  connection_id?: string;
  mode?: "rule" | "global" | "direct";
  url?: string;
  timeout_ms?: number;
  confirmation?: boolean;
  reason?: string;
}

export interface ProxyActionResponse {
  ok: boolean;
  action: string;
  result: Record<string, unknown>;
}

export interface ProxyInstanceStartResponse {
  started: boolean;
  instance: ProxyInstanceSummary;
  pid: number | null;
  log_path: string;
}

export function startProxyInstance(
  instanceId: string,
): Promise<ProxyInstanceStartResponse> {
  return sendJson<ProxyInstanceStartResponse>(
    `/api/proxies/instances/${encodeURIComponent(instanceId)}/start`,
    "POST",
  );
}

export interface ProxyWebshareSettingsUpdate {
  api_key?: string;
  download_url?: string;
  outbound_proxy?: string;
  outbound_proxies?: string[];
  refresh_interval?: number;
  health_check_interval?: number;
  health_check_url?: string;
  health_expected_status?: number;
  health_failure_threshold?: number;
  block_trackers?: boolean;
  enabled?: boolean;
}

export interface ProxyManualInstanceInput {
  label: string;
  controller: string;
  config_path: string;
  home?: string;
  binary_path?: string;
  secret: string;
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

export interface ProxyWebshareHealthCheck {
  group: string;
  checked: number;
  alive: number;
  failed: number;
  duration_ms: number;
  checked_at: string;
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
