"""Request and response models for the local web API.

Route helpers and constants that previously sat between these models stay in
``app.py``; this module only owns the Pydantic shapes.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt

from ..builds import DEFAULT_BUILD_SECONDS
from ..preferences import PORTABLE_SECTIONS
from ..rate_policy import (
    RATE_LIMIT_MAX_CONCURRENCY,
    RATE_LIMIT_MAX_DELAY_MS,
    RATE_LIMIT_MAX_RPS,
    RATE_LIMIT_MIN_RPS,
)


class Limits(BaseModel):
    # Formal collection is unlimited unless the operator fills a value.  Trial
    # defaults are applied only by the sample-specific entry points.
    max_urls: int | None = Field(default=None, ge=1, le=100000)
    max_products: int | None = Field(default=None, ge=1, le=100000)
    max_seconds: int | None = Field(default=None, ge=1, le=86400)
    max_attempts: int = Field(default=2, ge=1, le=10)
    max_navigation: int | None = Field(default=None, ge=1, le=10000)
    max_sitemaps: int | None = Field(default=None, ge=1, le=1000)
    concurrency: int | None = Field(
        default=None, ge=1, le=RATE_LIMIT_MAX_CONCURRENCY
    )
    per_domain_rps: float | None = Field(
        default=None, ge=RATE_LIMIT_MIN_RPS, le=RATE_LIMIT_MAX_RPS
    )
    delay_ms: int | None = Field(
        default=None, ge=0, le=RATE_LIMIT_MAX_DELAY_MS
    )


class TrialLimits(Limits):
    """Legacy direct-task defaults; the workbench flow chooses by mode."""

    max_urls: int | None = Field(default=100, ge=1, le=100000)
    max_products: int | None = Field(default=20, ge=1, le=100000)
    max_seconds: int | None = Field(default=180, ge=1, le=86400)


class CreateTaskRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    rule_id: str
    rule_version: str
    task_type: Literal["product", "discovery"] = "product"
    limits: TrialLimits = Field(default_factory=TrialLimits)
    proxy: str | None = Field(default=None, max_length=500)


class TaskRuleTestRequest(BaseModel):
    url: str = Field(min_length=1, max_length=2048)
    fetched_at: str = Field(min_length=1, max_length=64)
    archive_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    show_values: bool = False
    scope: Literal["product", "rows"] = "product"


class WorkbenchGroupCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    parent_id: str | None = Field(default=None, max_length=40)
    after_node_id: str | None = Field(default=None, max_length=40)


class WorkbenchNodeRenameRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class WorkbenchNodeMoveRequest(BaseModel):
    parent_id: str | None = Field(default=None, max_length=40)
    after_node_id: str | None = Field(default=None, max_length=40)
    before_node_id: str | None = Field(default=None, max_length=40)


class WorkbenchTaskCreateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    input_url: str = Field(min_length=1, max_length=1000)
    parent_id: str | None = Field(default=None, max_length=40)
    allow_duplicate: bool = False
    rule_id: str | None = Field(default=None, max_length=200)
    rule_version: str | None = Field(default=None, max_length=120)
    task_type: Literal["product", "discovery"] = "product"
    collection_mode: Literal["sample", "formal"] = "sample"
    browser_assist: bool = False
    country: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, max_length=80)
    market: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=120)
    limits: Limits = Field(default_factory=Limits)
    proxy: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)


class WorkbenchTaskUpdateRequest(BaseModel):
    rule_id: str | None = Field(default=None, min_length=1, max_length=200)
    rule_version: str | None = Field(default=None, min_length=1, max_length=120)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    input_url: str | None = Field(default=None, min_length=1, max_length=1000)
    parent_id: str | None = Field(default=None, max_length=40)
    task_type: Literal["product", "discovery"] | None = None
    collection_mode: Literal["sample", "formal"] | None = None
    browser_assist: bool | None = None
    country: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, max_length=80)
    market: str | None = Field(default=None, max_length=80)
    category: str | None = Field(default=None, max_length=120)
    limits: Limits | None = None
    proxy: str | None = Field(default=None, max_length=500)
    note: str | None = Field(default=None, max_length=2000)


class WorkbenchTaskCloneRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    parent_id: str | None = Field(default=None, max_length=40)
    copy_rule: bool = False
    copy_data: bool = False
    copy_run_id: str | None = Field(default=None, max_length=100)


class WorkbenchRunAttachRequest(BaseModel):
    parent_id: str | None = Field(default=None, max_length=40)
    name: str | None = Field(default=None, min_length=1, max_length=80)


class WorkbenchStartRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=200)
    sample_url: str | None = Field(default=None, max_length=2048)
    seed_urls: list[str] | None = Field(default=None, max_length=100)
    rule_version: str | None = Field(default=None, min_length=1, max_length=120)
    acknowledge_stale: bool = False
    acknowledge_historical: bool = False
    acknowledge_unlimited: bool = False


class WorkbenchRunLimitsUpdate(BaseModel):
    max_urls: int | None = Field(default=None, ge=1, le=100000)
    max_products: int | None = Field(default=None, ge=1, le=100000)
    max_seconds: int | None = Field(default=None, ge=1, le=86400)
    max_attempts: int | None = Field(default=None, ge=1, le=10)
    max_navigation: int | None = Field(default=None, ge=1, le=10000)
    max_sitemaps: int | None = Field(default=None, ge=1, le=1000)


class WorkbenchRunRateUpdate(BaseModel):
    concurrency: int | None = Field(
        default=None, ge=1, le=RATE_LIMIT_MAX_CONCURRENCY
    )
    per_domain_rps: float | None = Field(
        default=None, ge=RATE_LIMIT_MIN_RPS, le=RATE_LIMIT_MAX_RPS
    )
    delay_ms: int | None = Field(
        default=None, ge=0, le=RATE_LIMIT_MAX_DELAY_MS
    )


class WorkbenchRunConfigUpdate(BaseModel):
    limits: WorkbenchRunLimitsUpdate | None = None
    rate: WorkbenchRunRateUpdate | None = None
    proxy: str | None = Field(default=None, max_length=500)
    sync_definition: bool = True
    action: Literal["save", "continue"] = "save"
    reset_discovery: bool = False


class WorkbenchRecentDismissRequest(BaseModel):
    task_ids: list[str] = Field(min_length=1, max_length=200)


class BulkTaskControlRequest(BaseModel):
    action: Literal["pause", "resume", "cancel"]
    task_ids: list[str] = Field(min_length=1, max_length=200)


class BulkBuildControlRequest(BaseModel):
    action: Literal["pause", "resume", "cancel", "stop"]
    build_ids: list[str] = Field(min_length=1, max_length=100)


class WorkbenchCleanupRequest(BaseModel):
    purge_runs: bool = False
    purge_feedback: bool = False
    level: Literal[
        "details",
        "results",
        "results_only",
        "delete_runs",
        "remove_task",
        "delete_task",
        "delete_run",
    ] | None = None
    components: list[str] | None = Field(default=None, max_length=80)
    preset: str | None = Field(default=None, max_length=80)
    disposition: Literal["trash", "purge"] | None = None
    accept_no_continue: bool = False
    accept_feedback_impact: bool = False
    accept_unrecoverable: bool = False
    accept_trash: bool = False
    accept_summary_loss: bool = False
    accept_rule_loss: bool = False
    accept_build_loss: bool = False
    confirm_name: str | None = Field(default=None, max_length=120)
    confirm_phrase: str | None = Field(default=None, max_length=40)
    task_ids: list[str] | None = Field(default=None, max_length=500)
    node_ids: list[str] | None = Field(default=None, max_length=500)
    request_id: str | None = Field(default=None, max_length=120)


FeedbackCategory = Literal[
    "DISCOVERY",
    "IDENTITY",
    "PRICE_CURRENCY_UNIT",
    "DESCRIPTION",
    "BASIC_FIELDS",
    "ACCESS_RUNTIME",
    "BUSINESS_EXPECTATION",
    "OTHER",
]
FeedbackStatus = Literal[
    "OPEN",
    "TRIAGED",
    "REPAIRING",
    "AWAITING_ACTIVATION",
    "AWAITING_RERUN",
    "RERUN_PENDING",
    "RESOLVED",
    "WONTFIX",
]
FeedbackTriage = Literal["RULE_REPAIR", "RUNTIME", "BUSINESS", "DUPLICATE"]
FeedbackResolution = Literal["RESOLVED", "WONTFIX", "DUPLICATE"]


class FeedbackCreateRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    category: FeedbackCategory
    samples: list[str] = Field(default_factory=list, max_length=50)
    expectation: str = Field(min_length=1, max_length=2000)
    note: str | None = Field(default=None, max_length=2000)
    scope: str | None = Field(default=None, max_length=500)
    created_by: str | None = Field(default=None, max_length=120)


class FeedbackTriageRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=200)
    triage: FeedbackTriage
    note: str | None = Field(default=None, max_length=2000)
    duplicate_of: str | None = Field(default=None, max_length=200)
    actor: str | None = Field(default=None, max_length=120)


class FeedbackRuleRef(BaseModel):
    rule_id: str
    rule_version: str | None = None
    sha256: str | None = None


class FeedbackRecord(BaseModel):
    feedback_id: str
    task_id: str
    site_key: str | None = None
    category: FeedbackCategory
    samples: list[str]
    expectation: str
    note: str | None = None
    scope: str
    applies_to: Literal["CURRENT_RUN", "NEXT_RUN"] = "CURRENT_RUN"
    status: FeedbackStatus
    triage: FeedbackTriage | None = None
    triage_note: str | None = None
    triage_source: str | None = None
    duplicate_of: str | None = None
    repair_build_id: str | None = None
    rerun_task_id: str | None = None
    resolution: FeedbackResolution | None = None
    resolution_note: str | None = None
    created_by: str
    resolved_by: str | None = None
    created_at: str
    updated_at: str
    closed_at: str | None = None
    rule: FeedbackRuleRef | None = None
    active_repair_build_id: str | None = None


class FeedbackCreateResponse(BaseModel):
    created: bool
    feedback: FeedbackRecord


class FeedbackListResponse(BaseModel):
    total: int
    items: list[FeedbackRecord]


class FeedbackTriageResponse(BaseModel):
    feedback: FeedbackRecord


class FeedbackRepairRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    feedback_ids: list[str] = Field(default_factory=list, max_length=50)
    model_ref: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    max_products: int = Field(default=6, ge=1, le=50)
    max_seconds: int = Field(default=DEFAULT_BUILD_SECONDS, ge=60, le=3600)
    max_total_seconds: int | None = Field(
        default=DEFAULT_BUILD_SECONDS, ge=60, le=7200
    )
    max_input_tokens: int | None = Field(default=None, ge=1000, le=100_000_000)
    max_output_tokens: int | None = Field(default=None, ge=1000, le=10_000_000)
    repair_rounds: int | None = Field(default=None, ge=0, le=10)
    archive_mode: Literal["off", "sample", "full"] = "off"
    archive_sample_limit: int = Field(default=20, ge=1, le=1000)
    archive_root: str | None = Field(default=None, max_length=1000)
    archive_max_bytes: int | None = Field(default=None, ge=0)
    capture_reasoning: bool | None = Field(default=None)


class FeedbackBundleRequest(BaseModel):
    feedback_ids: list[str] = Field(min_length=1, max_length=50)


class FeedbackBundleBlocker(BaseModel):
    feedback_id: str
    reason: str


class FeedbackBundleResponse(BaseModel):
    can_repair: bool
    site_key: str | None = None
    rule: FeedbackRuleRef | None = None
    items: list[FeedbackRecord]
    blockers: list[FeedbackBundleBlocker]


class FeedbackRerunRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    limits: Limits = Field(default_factory=lambda: Limits())
    archive_mode: Literal["off", "sample", "full"] = "off"


class FeedbackResolveRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    resolution: Literal["RESOLVED", "WONTFIX"]
    note: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class RuleVersionRecord(BaseModel):
    rule_id: str
    rule_version: str
    sha256: str
    package_sha256: str | None = None
    parent_version: str | None = None
    status: Literal["candidate", "active", "superseded", "rejected", "retired"]
    source_build_id: str | None = None
    source_feedback_id: str | None = None
    path: str
    created_at: str
    activated_at: str | None = None
    activated_by: str | None = None
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    notes: str | None = None
    change_summary: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None


class RuleVersionListResponse(BaseModel):
    total: int
    items: list[RuleVersionRecord]


class SiteRuleActive(BaseModel):
    rule_version: str
    sha256: str
    path: str
    activated_at: str | None = None


class SiteRuleCandidate(BaseModel):
    rule_version: str
    sha256: str
    build_id: str | None = None
    validation_status: str | None = None
    change_summary: dict[str, Any] | None = None
    validation: dict[str, Any] | None = None
    created_at: str


class SiteRuleResponse(BaseModel):
    site_key: str
    rule_id: str | None = None
    active: SiteRuleActive | None = None
    candidates: list[SiteRuleCandidate] = Field(default_factory=list)
    stale_tasks: int = 0
    open_feedback: int = 0
    retired_at: str | None = None
    retired_by: str | None = None


class RuleActivateRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    rule_id: str | None = Field(default=None, max_length=200)
    rule_version: str = Field(min_length=1, max_length=120)
    expected_active_version: str | None = Field(default=None, max_length=120)
    expected_active_sha256: str | None = Field(default=None, max_length=64)
    feedback_id: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class TaskRuleActivateRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    rule_version: str = Field(min_length=1, max_length=120)
    expected_current_version: str | None = Field(default=None, max_length=120)
    expected_current_sha256: str | None = Field(default=None, max_length=64)
    feedback_id: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class TaskRuleRestoreRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    expected_current_version: str | None = Field(default=None, max_length=120)
    expected_current_sha256: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class TaskRuleSwitchRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    rule_version: str = Field(min_length=1, max_length=120)
    expected_current_version: str | None = Field(default=None, max_length=120)
    expected_current_sha256: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class TaskDataClearRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class RuleRollbackRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    to_version: str | None = Field(default=None, max_length=120)
    expected_active_version: str | None = Field(default=None, max_length=120)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class RuleRejectRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    feedback_id: str | None = Field(default=None, max_length=200)
    retry: bool = False
    actor: str | None = Field(default=None, max_length=120)


class RuleRetireRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    expected_active_version: str | None = Field(default=None, max_length=120)
    expected_active_sha256: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class RuleRestoreRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    expected_active_version: str | None = Field(default=None, max_length=120)
    expected_active_sha256: str | None = Field(default=None, max_length=64)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)


class RuleCleanupRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)
    disposition: Literal["trash", "purge"] = "purge"
    accept_trash: bool = False
    purge_associated_runs: bool = False
    accept_run_purge: bool = False


class TrashSettingsRequest(BaseModel):
    retention_days: int = Field(ge=1, le=90)
    quota_bytes: int = Field(ge=0)


class TrashEmptyRequest(BaseModel):
    confirm: str = Field(min_length=1, max_length=40)


class RuleCleanupReferences(BaseModel):
    tasks: int = 0
    builds: int = 0
    builds_active: int = 0
    feedback: int = 0
    site_rules: int = 0
    workbench_defs: int = 0
    activations: int = 0
    child_versions: int = 0
    samples: dict[str, list[dict[str, Any]]] = Field(default_factory=dict)


class RuleVersionCleanupPreview(BaseModel):
    rule_id: str
    rule_version: str
    sha256: str
    status: str
    path: str
    file_exists: bool
    bytes: int
    references: RuleCleanupReferences
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    can_purge: bool
    can_trash: bool = False


class RuleCleanupResult(BaseModel):
    purged: bool
    moved_to_trash: bool = False
    cleanup_id: str
    rule_id: str
    rule_version: str
    sha256: str
    path: str
    bytes: int
    file_removed: bool
    residual_path: str | None = None
    disposition: str | None = None
    trash_id: str | None = None
    references: RuleCleanupReferences
    run_cleanup: dict[str, Any] | None = None


class RuleVersionBatchCleanupPreviewRequest(BaseModel):
    versions: list[str] = Field(min_length=1, max_length=200)
    purge_associated_runs: bool = False


class RuleVersionBatchCleanupPreview(BaseModel):
    rule_id: str
    versions: list[str]
    items: list[RuleVersionCleanupPreview]
    blockers: dict[str, list[str]] = Field(default_factory=dict)
    warnings: dict[str, list[str]] = Field(default_factory=dict)
    deletable_versions: list[str] = Field(default_factory=list)
    can_proceed: bool
    total_bytes: int


class RuleVersionRunsPreviewRequest(BaseModel):
    versions: list[str] = Field(min_length=1, max_length=200)


class RuleVersionRunPreview(BaseModel):
    task_id: str
    state: str
    outcome: str | None = None
    created_at: str | None = None
    finished_at: str | None = None
    bytes: int = 0
    files: int = 0
    feedback_count: int = 0
    active_builds: list[dict[str, Any]] = Field(default_factory=list)
    can_purge: bool
    blockers: list[str] = Field(default_factory=list)


class RuleVersionRunsPreview(BaseModel):
    rule_id: str
    versions: list[str]
    run_ids: list[str]
    run_count: int
    total_bytes: int
    can_proceed: bool
    items: list[RuleVersionRunPreview] = Field(default_factory=list)


class RuleVersionBatchCleanupRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    versions: list[str] = Field(min_length=1, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    actor: str | None = Field(default=None, max_length=120)
    disposition: Literal["trash", "purge"] = "trash"
    accept_trash: bool = False
    purge_associated_runs: bool = False
    accept_run_purge: bool = False


class RuleVersionBatchCleanupResult(BaseModel):
    cleanup_id: str
    rule_id: str
    versions: list[str]
    disposition: str
    status: str
    total_bytes: int
    moved_to_trash: bool = False
    trash_ids: list[str] = Field(default_factory=list)
    residual_paths: list[str] = Field(default_factory=list)
    results: list[RuleCleanupResult] = Field(default_factory=list)
    run_cleanup: dict[str, Any] | None = None


class CollectionPolicyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formal_unlimited: bool = True
    formal_max_products: int | None = Field(default=None, ge=1, le=100000)
    formal_max_seconds: int | None = Field(default=None, ge=60, le=86400)
    default_per_domain_rps: float | None = Field(default=None, ge=0.1, le=10)
    default_concurrency: int | None = Field(default=None, ge=1, le=8)


class ImageProxyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mode: Literal["auto", "specified", "direct"] = "auto"
    proxy: str | None = Field(default=None, max_length=500)


class PreviewSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    thumbnails_enabled: StrictBool = True
    realtime_limit: StrictInt = 5
    realtime_batch_size: StrictInt = 50
    source_link_mode: Literal["window", "tab"] = "tab"


class BuildTraceSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reasoning_limit: StrictInt = 12000
    reasoning_total_limit: StrictInt = 100000


class ManualSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manual_collector_enabled: StrictBool


class ManualDraftCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ManualDraftUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: dict[str, Any]
    revision: StrictInt = Field(ge=1)


class ManualPublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=2000)


class ManualSampleCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str | None = Field(default=None, max_length=8192)
    engine: str | None = Field(default=None, max_length=32)


class ManualSelectorCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sample_id: str = Field(min_length=1, max_length=80)
    scope: Literal["row", "field"]
    selector: str | dict[str, Any]
    selector_type: Literal["css", "xpath"] | None = None
    row_selector: str | dict[str, Any] | None = None
    attr: str | None = Field(default=None, max_length=100)


class ManualTrialCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: StrictInt = Field(ge=1)
    sample_id: str = Field(min_length=1, max_length=80)
    verify_advance: StrictBool = False


class SubscriptionAccountCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=40)
    label: str = Field(min_length=1, max_length=60)
    api_key: str = Field(min_length=8, max_length=500)


class SubscriptionAccountUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=60)
    api_key: str | None = Field(default=None, min_length=8, max_length=500)


class SubscriptionRefreshRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str | None = Field(default=None, min_length=1, max_length=64)


class SubscriptionModelCheckRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(min_length=1, max_length=200)
    variant: str = Field(default="", max_length=40)


class SubscriptionOpenCodeApplyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activate: bool = False


class SubscriptionOpenCodeImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    credential_ids: list[str] | None = Field(default=None, max_length=20)


class PreferencesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bundle: dict[str, Any]
    sections: list[str] = Field(min_length=1, max_length=len(PORTABLE_SECTIONS))


class BuildStartRequest(BaseModel):
    mode: Literal["build", "repair", "rebuild"] = "build"
    model_ref: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    max_products: int = Field(default=6, ge=1, le=50)
    max_seconds: int = Field(default=DEFAULT_BUILD_SECONDS, ge=60, le=3600)
    max_total_seconds: int | None = Field(
        default=DEFAULT_BUILD_SECONDS, ge=60, le=7200
    )
    max_input_tokens: int | None = Field(default=None, ge=1000, le=100_000_000)
    max_output_tokens: int | None = Field(default=None, ge=1000, le=10_000_000)
    proxy: str | None = Field(default=None, max_length=500)
    capture_reasoning: bool | None = Field(default=None)
    repair_rounds: int | None = Field(default=None, ge=0, le=10)
    archive_mode: Literal["off", "sample", "full"] = "off"
    archive_root: str | None = Field(default=None, max_length=1000)
    archive_sample_limit: int = Field(default=20, ge=1, le=1000)
    archive_max_bytes: int | None = Field(default=None, ge=0)
    catalog_scope: Literal["sample", "target", "full"] = "sample"
    catalog_products: int | None = Field(default=None, ge=1, le=10000)
    feedback_id: str | None = Field(default=None, max_length=200)
    origin_task_id: str | None = Field(default=None, max_length=40)
    request_id: str | None = Field(default=None, max_length=200)


class BuildDeletePreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    build_ids: list[Annotated[str, Field(max_length=200)]] = Field(max_length=100)


class BuildDeleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    build_ids: list[Annotated[str, Field(max_length=200)]] = Field(max_length=100)
    request_id: str = Field(min_length=1, max_length=200)
    accept_delete: bool = False


class BuildRebuildRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=200)
    max_seconds: int | None = Field(default=None, ge=60, le=3600)
    max_total_seconds: int | None = Field(default=None, ge=60, le=7200)


class BuildRewriteRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=200)
    market: str | None = Field(default=None, max_length=20)
    currency: str | None = Field(default=None, max_length=10)
    max_seconds: int | None = Field(default=None, ge=60, le=3600)
    max_total_seconds: int | None = Field(default=None, ge=60, le=7200)
    catalog_scope: Literal["sample", "target", "full"] | None = None
    catalog_products: int | None = Field(default=None, ge=1, le=1000000)


class BuildRepairCandidateRequest(BaseModel):
    request_id: str | None = Field(default=None, max_length=200)
    reason: str | None = Field(default=None, max_length=2000)
    context_mode: Literal["none", "replay", "fork"] = "replay"


class BuildModelCheckRequest(BaseModel):
    model_ref: str = Field(min_length=1, max_length=200)


class BuildModelPoolRequest(BaseModel):
    refs: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(
        default_factory=list, max_length=16
    )
    default_ref: str | None = Field(default=None, max_length=200)


class OnboardingBudgetRequest(BaseModel):
    max_seconds: int = Field(ge=60, le=7200, strict=True)
    max_input_tokens: int = Field(ge=1000, le=100_000_000, strict=True)
    max_output_tokens: int = Field(ge=1000, le=10_000_000, strict=True)


class BuildPermissionRequest(BaseModel):
    decision: Literal["once", "always", "reject"] = "once"
    message: str | None = Field(default=None, max_length=2000)


class BuildContinueRequest(BaseModel):
    request_id: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=4000)


class BuildInterjectRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)


class BuildDependencyRequest(BaseModel):
    decision: Literal["once", "reject"] = "once"
    message: str | None = Field(default=None, max_length=2000)


class SystemAccessRequest(BaseModel):
    lan_enabled: bool


class SystemDevNoAuthRequest(BaseModel):
    enabled: bool


class SystemCollectionSlotsRequest(BaseModel):
    # The settings page must be able to round-trip every saved integer.
    max_tasks: int | None = Field(ge=1, le=2**53 - 1, strict=True)


class SystemTokenRequest(BaseModel):
    token: str | None = None


class LoginRequest(BaseModel):
    key: str
