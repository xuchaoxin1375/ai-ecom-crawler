"""Local FastAPI surface for the D08 read-only and control slices."""

from __future__ import annotations

import asyncio
import base64
import binascii
import csv
import hashlib
import html
import io
import ipaddress
import json
import logging
import math
import os
import platform
import re
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
import traceback
import unicodedata
import uuid
import zipfile
from collections import Counter
from collections.abc import Iterable
from contextlib import asynccontextmanager, suppress
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit, urlunsplit

import yaml
from fastapi import FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    RedirectResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, ValidationError
from starlette.middleware.gzip import GZipMiddleware

from .. import __version__
from ..bridge import normalize_quality_exception_statuses
from ..build_models import ModelPoolError, discover_models, known_models
from ..build_trace_settings import (
    BUILD_TRACE_SETTINGS_SETTING,
    BuildTraceSettingsError,
    dump_build_trace_settings,
    load_build_trace_settings,
    validate_build_trace_settings,
)
from ..builds import (
    ACTIVE_BUILD_STATES,
    DEFAULT_BUILD_SECONDS,
    MARKET_CURRENCY,
    TERMINAL_BUILD_STATES,
    BuildError,
    BuildManager,
)
from ..collection_policy import (
    COLLECTION_POLICY_SETTING,
    CollectionPolicyError,
    default_rate_overrides,
    dump_collection_policy,
    formal_collection_limits,
    load_collection_policy,
    validate_collection_policy,
)
from ..execution import build_task, new_web_task_id
from ..executor.normalize import csv_safe, format_price
from ..executor.runner import CSV_COLUMNS
from ..harness.adapter import HarnessStateError
from ..harness.dependencies import DependencyPolicy
from ..harness.trace import sanitize_visible_text
from ..image_proxy import (
    IMAGE_PROXY_SETTING,
    ImageProxyConfigError,
    ImageProxyError,
    ImageProxyUrlError,
    dump_image_proxy,
    fetch_image_with_attempts,
    image_proxy_attempts,
    load_image_proxy,
    validate_image_proxy,
    validate_proxy_url,
)
from ..manual.service import (
    ENABLED_SETTING_KEY as MANUAL_ENABLED_SETTING_KEY,
)
from ..manual.service import (
    ManualDraftService,
    ManualNotFound,
    ManualPublishBlocked,
    ManualRevisionConflict,
    ManualRulesUnavailable,
    ManualValidationError,
    issues_payload,
    manual_enabled,
)
from ..model import ContractError
from ..page_preview import (
    PagePreviewError,
    PagePreviewTooLargeError,
    PagePreviewTypeError,
    PagePreviewUrlError,
    archive_payload,
    fetch_page_with_attempts,
    frame_block_reason,
    load_archived_page,
    preview_timestamp,
    read_archive_meta,
    resolve_archive_root,
    sanitize_page_html,
    validate_page_url,
)
from ..preferences import (
    DEFAULT_EXPORT_SECTIONS,
    MAX_PREFERENCES_BYTES,
    PORTABLE_SECTIONS,
    PreferencesError,
    PreferencesValidationError,
    export_bundle,
    import_preferences,
    validate_bundle,
)
from ..preview_settings import (
    PREVIEW_SETTINGS_SETTING,
    PreviewSettingsError,
    dump_preview_settings,
    load_preview_settings,
    validate_preview_settings,
)
from ..proxy.models import ProxyError
from ..proxy.panel import (
    PANEL_CONFIG_FILENAME,
    PANEL_INDEX_FILENAME,
    panel_asset_path,
    panel_config_js,
    panel_headers,
    panel_media_type,
    panel_path,
    proxy_http,
    proxy_websocket,
    raw_suffix,
)
from ..proxy.schemas import (
    ProxyActionRequest,
    ProxyManualInstancesUpdate,
    ProxyMetacubexdInstallRequest,
    ProxyWebshareConfigRequest,
    ProxyWebshareNodeTestRequest,
    ProxyWebshareSettingsUpdate,
)
from ..proxy.service import ProxyMonitor
from ..rate_policy import (
    RATE_LIMIT_MAX_CONCURRENCY,
    RATE_LIMIT_MAX_DELAY_MS,
    RATE_LIMIT_MAX_RPS,
    RATE_LIMIT_MIN_RPS,
    effective_policy,
    load_policies,
    normalize_domain,
)
from ..runtime.analysis import (
    analysis_etag,
    analysis_fingerprint,
    build_analysis_cached,
)
from ..runtime.cleanup import (
    COMPONENT_ORDER,
    COMPONENTS,
    RUN_FILE_COMPONENTS,
    level_components,
    remove_task_components,
    remove_task_files,
    scan_task_components,
)
from ..runtime.discovery import build_discovery_payload
from ..runtime.identity import code_fingerprint, frontend_info, git_info
from ..runtime.models import (
    SAMPLE_COLLECTION_LIMITS,
    TERMINAL_TASK_STATES,
    BuildContinuation,
    BuildRecord,
    BuildTarget,
    QualityFeedback,
    RuleVersion,
    SiteRule,
    Task,
    TaskRuleActivation,
    WorkbenchNode,
    WorkbenchTaskDef,
    WorkItem,
    is_legacy_sample_limits,
    utc_now,
)
from ..runtime.process_metrics import ProcessTreeSampler
from ..runtime.request_log import (
    MAX_FILTER_BYTES,
    RequestFilterError,
    enrich_event_items,
    parse_request_filters,
    read_request_page,
    request_log_etag,
    request_log_fingerprint,
    request_log_stats,
)
from ..runtime.rule import RuleError, RulePackage, load_rule
from ..runtime.storage_scan import StorageScanService, sqlite_bytes
from ..runtime.store import (
    BuildContinuationConflictError,
    BuildDeleteError,
    CleanupError,
    FeedbackNotFoundError,
    FeedbackRequestConflictError,
    FeedbackTransitionError,
    RequestConflictError,
    RuleActivationConflictError,
    RuleVersionError,
    TaskNotFoundError,
    TaskStore,
    TaskTransitionError,
    TrashConflictError,
    TrashError,
)
from ..runtime.system_metrics import SystemMetricsSampler
from ..runtime.target import (
    normalize_site,
    rule_domains,
    target_entry,
    target_entry_mode,
)
from ..runtime.trash import (
    find_orphan_trash_dirs,
    move_rule_file_to_trash,
    move_run_dirs_to_trash,
    purge_rule_trash,
    purge_trash_files,
    restore_rule_file,
    restore_run_dirs_from_trash,
    trash_relative,
)
from ..runtime.worker import Worker
from ..subscriptions import SubscriptionError, SubscriptionMonitor
from .access import (
    LOOPBACK_HOSTS,
    SESSION_COOKIE_NAME,
    SESSION_TTL_SECONDS,
    SETTING_DEV_NO_AUTH,
    SETTING_LAN_ENABLED,
    SETTING_TOKEN,
    LoginRateLimiter,
    create_session,
    hash_token,
    is_loopback_bind,
    is_loopback_host,
    new_token,
    normalize_host_name,
    parse_token_setting,
    token_setting,
    validate_access_token,
    verify_session,
    verify_token,
)
from .monitor import MonitorService, load_work_summary, register_monitor_routes

logger = logging.getLogger(__name__)

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"
DEV_IDENTITY_PATH = "/api/dev/identity"
EXPORT_FILES = (
    "products.csv",
    "task-result.json",
    "records.jsonl",
    "diagnostics/excluded.jsonl",
    "diagnostics/failed.jsonl",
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

    preset: Literal["custom", "article", "product"] = "custom"


class ManualDraftUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document: dict[str, Any]
    revision: StrictInt = Field(ge=1)


class ManualPublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str = Field(default="", max_length=2000)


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


PREFERENCES_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": PreferencesRequest.model_json_schema(),
            }
        },
    }
}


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


COLLECTION_SLOTS_SETTING = "worker_max_tasks"
DEFAULT_COLLECTION_SLOTS = 1


BUILD_SLOTS_SETTING = "max_concurrent_builds"

TRASH_RETENTION_SETTING = "trash_retention_days"
TRASH_QUOTA_SETTING = "trash_quota_bytes"
DEFAULT_TRASH_RETENTION_DAYS = 7
DEFAULT_TRASH_QUOTA_BYTES = 20 * 1024**3


def _trash_settings(store: TaskStore) -> dict[str, int]:
    retention = DEFAULT_TRASH_RETENTION_DAYS
    quota = DEFAULT_TRASH_QUOTA_BYTES
    raw_retention = store.get_setting(TRASH_RETENTION_SETTING)
    if raw_retention is not None:
        try:
            retention = max(1, min(90, int(raw_retention)))
        except ValueError:
            logger.warning("Invalid saved trash retention, using default")
    raw_quota = store.get_setting(TRASH_QUOTA_SETTING)
    if raw_quota is not None:
        try:
            quota = max(0, int(raw_quota))
        except ValueError:
            logger.warning("Invalid saved trash quota, using default")
    return {"retention_days": retention, "quota_bytes": quota}


def _trash_expires_at(retention_days: int) -> str:
    return (datetime.now(UTC) + timedelta(days=max(1, retention_days))).isoformat(
        timespec="seconds"
    )


def _trash_public(item: dict[str, Any]) -> dict[str, Any]:
    payload = item.get("payload") or {}
    summary: dict[str, Any] = {}
    if item["kind"] == "task":
        summary = {
            "node_id": (payload.get("node") or {}).get("node_id"),
            "runs": len(payload.get("tasks") or []),
            "purge_runs": bool(payload.get("purge_runs")),
        }
    elif item["kind"] == "run":
        summary = {"task_id": (payload.get("task") or {}).get("task_id")}
    elif item["kind"] == "task_config":
        summary = {
            "node_id": (payload.get("node") or {}).get("node_id"),
            "runs": len(payload.get("run_links") or []),
        }
    elif item["kind"] == "rule_version":
        version = payload.get("version") or {}
        summary = {
            "rule_id": version.get("rule_id"),
            "rule_version": version.get("rule_version"),
            "sha256": version.get("sha256"),
        }
    return {
        "trash_id": item["trash_id"],
        "kind": item["kind"],
        "label": item["label"],
        "status": item["status"],
        "bytes": item["bytes"],
        "process_bytes": item["process_bytes"],
        "created_at": item["created_at"],
        "expires_at": item["expires_at"],
        "restored_at": item["restored_at"],
        "purged_at": item["purged_at"],
        "error": item["error"],
        "summary": summary,
    }


def _saved_slots(store: TaskStore, setting: str) -> int | None:
    raw = store.get_setting(setting)
    if raw is None:
        return None
    try:
        return SystemCollectionSlotsRequest.model_validate_json(raw).max_tasks
    except ValidationError:
        logger.warning("Invalid saved value for %s, using application default", setting)
        return None


class SystemTokenRequest(BaseModel):
    token: str | None = None


class LoginRequest(BaseModel):
    key: str


def _mask_proxy(value: str | None) -> str | None:
    if not value:
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return "configured"
    if parsed.username or parsed.password:
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://***@{host}{port}"
    return value


def _valid_http_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _rule_sha256(rules_dir: Path | None, rule_path: str | None) -> str | None:
    if rules_dir is None or not rule_path:
        return None
    root = rules_dir.resolve()
    path = (rules_dir / rule_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _feedback_payload(
    feedback: QualityFeedback, *, active_repair_build_id: str | None = None
) -> FeedbackRecord:
    return FeedbackRecord(
        feedback_id=feedback.feedback_id,
        task_id=feedback.task_id,
        site_key=feedback.site_key,
        category=feedback.category,
        samples=list(feedback.samples),
        expectation=feedback.expectation,
        note=feedback.note,
        scope=feedback.scope,
        applies_to=feedback.applies_to,
        status=feedback.status,
        triage=feedback.triage,
        triage_note=feedback.triage_note,
        triage_source=feedback.triage_source,
        duplicate_of=feedback.duplicate_of,
        repair_build_id=feedback.repair_build_id,
        rerun_task_id=feedback.rerun_task_id,
        resolution=feedback.resolution,
        resolution_note=feedback.resolution_note,
        created_by=feedback.created_by,
        resolved_by=feedback.resolved_by,
        created_at=feedback.created_at,
        updated_at=feedback.updated_at,
        closed_at=feedback.closed_at,
        rule=(
            FeedbackRuleRef(
                rule_id=feedback.rule_id,
                rule_version=feedback.rule_version,
                sha256=feedback.rule_sha256,
            )
            if feedback.rule_id
            else None
        ),
        active_repair_build_id=active_repair_build_id,
    )


def _feedback_payloads(
    store: TaskStore, items: list[QualityFeedback]
) -> list[FeedbackRecord]:
    active_by_site: dict[str | None, str | None] = {}
    payloads = []
    for item in items:
        if item.site_key not in active_by_site:
            active_by_site[item.site_key] = store.find_active_repair_build(item.site_key)
        payloads.append(
            _feedback_payload(
                item,
                active_repair_build_id=active_by_site[item.site_key],
            )
        )
    return payloads


def _feedback_bundle(
    store: TaskStore, feedback_ids: list[str]
) -> dict[str, Any]:
    """Validate a merge request and return eligible records plus blockers."""
    items: list[QualityFeedback] = []
    blockers: list[dict[str, str]] = []
    seen: set[str] = set()
    reference: QualityFeedback | None = None
    for feedback_id in feedback_ids:
        if feedback_id in seen:
            continue
        seen.add(feedback_id)
        feedback = store.get_feedback(feedback_id)
        if feedback is None:
            blockers.append({"feedback_id": feedback_id, "reason": "反馈不存在"})
            continue
        if feedback.status not in {"OPEN", "TRIAGED"}:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": f"状态为 {feedback.status}，只有未启动的反馈可以合并修复",
                }
            )
            continue
        if feedback.triage not in {None, "RULE_REPAIR"}:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": f"分诊结论为 {feedback.triage}，不能进入规则修复",
                }
            )
            continue
        if feedback.category in {"ACCESS_RUNTIME", "BUSINESS_EXPECTATION"}:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": "访问运行或业务预期类反馈不走规则修复",
                }
            )
            continue
        if not feedback.site_key:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": "反馈没有站点，无法发起修复构建",
                }
            )
            continue
        if reference is None:
            reference = feedback
        else:
            if feedback.site_key != reference.site_key:
                blockers.append(
                    {
                        "feedback_id": feedback_id,
                        "reason": f"属于其他站点：{feedback.site_key}",
                    }
                )
                continue
            if (feedback.rule_id, feedback.rule_version) != (
                reference.rule_id,
                reference.rule_version,
            ):
                blockers.append(
                    {
                        "feedback_id": feedback_id,
                        "reason": "规则版本与本次合并的基准反馈不同",
                    }
                )
                continue
        items.append(feedback)
    site_key = reference.site_key if reference else None
    rule = (
        FeedbackRuleRef(
            rule_id=reference.rule_id,
            rule_version=reference.rule_version,
            sha256=reference.rule_sha256,
        )
        if reference and reference.rule_id
        else None
    )
    return {
        "can_repair": bool(items) and not blockers,
        "site_key": site_key,
        "rule": rule,
        "items": items,
        "blockers": blockers,
    }


def _feedback_target(store: TaskStore, feedback: QualityFeedback) -> BuildTarget:
    """Rebuild the build target for a feedback record from its task."""

    run = store.get_workbench_run(feedback.task_id)
    if run is not None:
        definition = store.get_workbench_task_def(run.node_id)
        if definition is not None and definition.site_key == feedback.site_key:
            node = store.get_workbench_node(definition.node_id)
            return BuildTarget.from_workbench_definition(
                definition, name=node.name if node else None
            )
    source = store.get_task(feedback.task_id)
    site_key = (feedback.site_key or "").strip()
    input_url = ""
    if source is not None:
        input_url = str(
            source.input.get("input_url")
            or source.input.get("target_entry")
            or source.input.get("sample_url")
            or ""
        ).strip()
    if not input_url and site_key:
        input_url = f"https://{site_key.removeprefix('www.')}/"
    parsed = normalize_site(input_url)
    domain = parsed.domain or (site_key or parsed.site_key or "")
    if not input_url or not site_key or not domain:
        raise ValueError("feedback has no site target")
    return BuildTarget(
        name=site_key,
        input_url=input_url,
        site_key=site_key,
        domain=domain,
        country=str(source.input.get("country") or "").strip() or None if source else None,
        language=str(source.input.get("language") or "").strip() or None if source else None,
        market=source.market if source is not None else None,
        category=str(source.input.get("category") or "").strip() or None if source else None,
        proxy=str(source.input.get("proxy") or "").strip() or None if source else None,
        note=None,
        readiness="ready",
    )


_RESULT_VIEW_KEYS = (
    "counts",
    "coverage",
    "quality_exceptions",
    "content_audit",
    "recovery",
    "stop_detail",
    "stop_detail_code",
    "stop_evidence",
    "language_check",
)


@lru_cache(maxsize=256)
def _cached_task_result(
    path_text: str, _mtime_ns: int, _size: int
) -> dict[str, Any]:
    """Cache only the result fields the web layer reads.

    ``task-result.json`` can be large (pricing rows are much bigger than the
    list counters), so keeping the whole parsed payload would retain hundreds
    of MB. The cache key carries mtime and size, matching the product index
    pattern, so a replaced result file is re-read on the next request.
    """

    path = Path(path_text)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(payload, dict):
        return {}
    return {key: payload[key] for key in _RESULT_VIEW_KEYS if key in payload}


def _load_result(out_root: Path, task_id: str) -> dict[str, Any]:
    path = out_root / task_id / "task-result.json"
    try:
        stat = path.stat()
    except OSError:
        return {}
    if not path.is_file():
        return {}
    return _cached_task_result(str(path), stat.st_mtime_ns, stat.st_size)


def _task_output_dir(out_root: Path, task_id: str) -> Path:
    root = out_root.resolve()
    candidate = (root / task_id).resolve()
    if candidate.parent != root or candidate.name != task_id:
        raise ValueError(f"invalid task output directory: {task_id}")
    return candidate


def _directory_stats(path: Path) -> dict[str, int]:
    if not path.exists():
        return {"bytes": 0, "files": 0}
    total_bytes = 0
    file_count = 0
    for directory, _, filenames in os.walk(path):
        for filename in filenames:
            try:
                total_bytes += (Path(directory) / filename).stat().st_size
                file_count += 1
            except OSError:
                continue
    return {"bytes": total_bytes, "files": file_count}


def _reconcile_trash(
    store: TaskStore, out_root: Path, rules_dir: Path | None
) -> None:
    for item in store.list_trash_items(statuses=["PREPARING"], limit=100):
        try:
            payload = item.get("payload") or {}
            kind = item["kind"]
            task_ids: list[str] = []
            exists = False
            if kind == "run":
                task_id = str((payload.get("task") or {}).get("task_id") or "")
                task_ids = [task_id] if task_id else []
                exists = bool(task_id) and store.get_task(task_id) is not None
            elif kind in {"task", "task_config"}:
                node_id = str((payload.get("node") or {}).get("node_id") or "")
                exists = bool(node_id) and store.get_workbench_node(node_id) is not None
                task_ids = [
                    str(task.get("task_id"))
                    for task in payload.get("tasks") or []
                    if task.get("task_id")
                ]
            elif kind == "rule_version":
                version = payload.get("version") or {}
                exists = (
                    store.get_rule_version(
                        str(version.get("rule_id") or ""),
                        str(version.get("rule_version") or ""),
                    )
                    is not None
                )
            if exists:
                if kind in {"run", "task", "task_config"} and task_ids:
                    result = restore_run_dirs_from_trash(
                        out_root, item["trash_id"], task_ids
                    )
                    if result["conflicts"]:
                        raise TrashError("恢复目标已存在")
                elif kind == "rule_version" and rules_dir is not None:
                    version = payload.get("version") or {}
                    result = restore_rule_file(
                        rules_dir, item["trash_id"], str(version.get("path") or "")
                    )
                    if result.get("conflict"):
                        raise TrashError("规则文件目标已存在")
                store.mark_trash_purged(item["trash_id"])
            else:
                store.update_trash_item(item["trash_id"], status="READY")
        except Exception:
            logger.exception("failed to reconcile trash item %s", item["trash_id"])
            store.mark_trash_failed(item["trash_id"], "启动恢复失败")
    known = {
        item["trash_id"]
        for item in store.list_trash_items(statuses=None, limit=5000)
    }
    for root in (out_root, rules_dir):
        if root is None:
            continue
        for name in find_orphan_trash_dirs(Path(root), known):
            source = Path(root) / "_trash" / name
            destination = Path(root) / "_trash" / "_orphan" / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(source, destination)
            except OSError:
                logger.exception("failed to quarantine orphan trash dir %s", source)


def _purge_trash_item(
    store: TaskStore,
    out_root: Path,
    rules_dir: Path | None,
    item: dict[str, Any],
    *,
    actor: str = "local-user",
) -> dict[str, Any]:
    if item["status"] not in {"READY", "FAILED"}:
        raise TrashError(f"回收站条目状态为 {item['status']}，不能彻底删除")
    if item["kind"] == "rule_version" and rules_dir is None:
        raise TrashError("规则目录未配置，不能清除规则版本")
    file_result = (
        purge_rule_trash(rules_dir, item["trash_id"])
        if item["kind"] == "rule_version"
        else purge_trash_files(out_root, item["trash_id"])
    )
    request_id = f"trash-purge-{uuid.uuid4().hex[:12]}"
    store.start_data_cleanup(
        request_id=request_id,
        target_type="trash",
        target_id=item["trash_id"],
        level="purge",
        task_ids=list((item.get("payload") or {}).get("task_ids") or []),
        feedback_ids=[],
        summary={"kind": item["kind"], "label": item["label"], "actor": actor},
        disposition="purge",
        trash_ids=[item["trash_id"]],
    )
    if file_result["residual_paths"]:
        store.finish_data_cleanup(
            request_id,
            status="PARTIAL",
            bytes=file_result["bytes"],
            files=file_result["files"],
            residual_paths=file_result["residual_paths"],
            error="; ".join(file_result["errors"]) or "partial purge",
        )
        store.mark_trash_failed(
            item["trash_id"],
            "; ".join(file_result["errors"]) or "文件未能全部删除",
        )
        raise TrashError("回收站文件未能全部删除")
    purged = store.mark_trash_purged(item["trash_id"])
    store.finish_data_cleanup(
        request_id,
        status="DONE",
        bytes=file_result["bytes"],
        files=file_result["files"],
    )
    return purged


def _purge_expired_trash(
    store: TaskStore,
    out_root: Path,
    rules_dir: Path | None,
    *,
    limit: int = 3,
) -> list[dict[str, Any]]:
    purged: list[dict[str, Any]] = []
    for item in store.list_expired_trash(limit=limit):
        try:
            purged.append(
                _purge_trash_item(
                    store, out_root, rules_dir, item, actor="trash-retention"
                )
            )
        except Exception:
            logger.exception("failed to purge expired trash item %s", item["trash_id"])
    return purged


def _trash_janitor(
    store: TaskStore,
    out_root: Path,
    rules_dir: Path | None,
    stop: threading.Event,
) -> None:
    while not stop.is_set():
        try:
            _purge_expired_trash(store, out_root, rules_dir, limit=3)
        except Exception:
            logger.exception("trash janitor failed")
        stop.wait(3600)


def _with_cleanup_stats(out_root: Path, preview: dict[str, Any]) -> dict[str, Any]:
    byte_categories: dict[str, int] = {}
    file_categories: dict[str, int] = {}
    component_bytes: dict[str, int] = {
        component: 0 for component in RUN_FILE_COMPONENTS
    }
    component_files: dict[str, int] = {
        component: 0 for component in RUN_FILE_COMPONENTS
    }

    def add_stats(stats: dict[str, Any], target: dict[str, Any] | None = None) -> None:
        if target is not None:
            target["bytes"] = int(stats["bytes"])
            target["files"] = int(stats["files"])
            target["bytes_by_category"] = {
                category: int(values["bytes"])
                for category, values in stats["categories"].items()
            }
            target["files_by_category"] = {
                category: int(values["files"])
                for category, values in stats["categories"].items()
            }
            target["bytes_by_component"] = {
                component: int(values["bytes"])
                for component, values in stats.get("components", {}).items()
            }
            target["files_by_component"] = {
                component: int(values["files"])
                for component, values in stats.get("components", {}).items()
            }
        for category, values in stats["categories"].items():
            byte_categories[category] = byte_categories.get(category, 0) + int(
                values["bytes"]
            )
            file_categories[category] = file_categories.get(category, 0) + int(
                values["files"]
            )
        for component, values in stats.get("components", {}).items():
            component_bytes[component] = component_bytes.get(component, 0) + int(
                values["bytes"]
            )
            component_files[component] = component_files.get(component, 0) + int(
                values["files"]
            )

    total_bytes = 0
    total_files = 0
    if "runs" in preview:
        for run in preview["runs"]:
            try:
                stats = scan_task_components(_task_output_dir(out_root, run["task_id"]))
            except ValueError:
                stats = {
                    "bytes": 0,
                    "files": 0,
                    "categories": {},
                    "components": {},
                }
            add_stats(stats, run)
            total_bytes += int(stats["bytes"])
            total_files += int(stats["files"])
    else:
        stats = scan_task_components(_task_output_dir(out_root, preview["task_id"]))
        add_stats(stats)
        total_bytes = int(stats["bytes"])
        total_files = int(stats["files"])
    preview["bytes"] = total_bytes
    preview["files"] = total_files
    preview["bytes_by_category"] = byte_categories
    preview["files_by_category"] = file_categories
    preview["bytes_by_component"] = component_bytes
    preview["files_by_component"] = component_files
    return preview


def _cleanup_level_requires(
    preview: dict[str, Any],
    level: str,
    *,
    target_type: str,
    disposition: str = "purge",
) -> list[str]:
    can_continue = bool(preview.get("can_continue"))
    feedback_count = int(preview.get("feedback_count") or 0)
    requires: list[str] = []
    if can_continue and level in {"details", "results", "results_only"}:
        requires.append("accept_no_continue")
    if level in {"results", "results_only"}:
        if feedback_count:
            requires.append("accept_feedback_impact")
        requires.append("accept_unrecoverable")
    if level in {"delete_run", "delete_task", "delete_runs"}:
        if disposition == "trash":
            requires.append("accept_trash")
        else:
            if feedback_count:
                requires.append("purge_feedback")
            requires.append("accept_unrecoverable")
    if level == "remove_task":
        if disposition == "trash":
            requires.append("accept_trash")
        else:
            requires.append("confirm_name")
    if level == "delete_task" and disposition != "trash":
        requires.append("confirm_name")
    return requires


def _cleanup_levels(
    preview: dict[str, Any], *, target_type: str
) -> list[dict[str, Any]]:
    blockers = list(preview.get("blockers") or [])
    details_blockers = list(preview.get("details_blockers") or blockers)
    result_blockers = list(preview.get("result_blockers") or blockers)
    delete_blockers = list(preview.get("delete_blockers") or blockers)
    byte_categories = preview.get("bytes_by_category") or {}
    file_categories = preview.get("files_by_category") or {}
    process_bytes = int(byte_categories.get("process") or 0)
    result_bytes = int(byte_categories.get("results") or 0)
    process_files = int(file_categories.get("process") or 0)
    result_files = int(file_categories.get("results") or 0)
    total_bytes = int(preview.get("bytes") or 0)
    total_files = int(preview.get("files") or 0)

    def delete_level(level: str, *, frees: int, files: int) -> dict[str, Any]:
        return {
            "level": level,
            "available": not delete_blockers,
            "frees_bytes": frees,
            "frees_files": files,
            "process_bytes": process_bytes,
            "process_files": process_files,
            "trash_bytes": max(0, frees - process_bytes),
            "trash_files": max(0, files - process_files),
            "requires": _cleanup_level_requires(
                preview, level, target_type=target_type, disposition="purge"
            ),
            "requires_trash": _cleanup_level_requires(
                preview, level, target_type=target_type, disposition="trash"
            ),
            "requires_purge": _cleanup_level_requires(
                preview, level, target_type=target_type, disposition="purge"
            ),
            "blockers": delete_blockers,
        }

    levels = [
        {
            "level": "details",
            "available": process_bytes > 0 and not details_blockers,
            "frees_bytes": process_bytes,
            "frees_files": process_files,
            "process_bytes": process_bytes,
            "process_files": process_files,
            "trash_bytes": 0,
            "trash_files": 0,
            "blockers": details_blockers,
            "requires": _cleanup_level_requires(
                preview, "details", target_type=target_type
            ),
        },
        {
            "level": "results",
            "available": (process_bytes + result_bytes) > 0
            and not result_blockers,
            "frees_bytes": process_bytes + result_bytes,
            "frees_files": process_files + result_files,
            "process_bytes": process_bytes,
            "process_files": process_files,
            "trash_bytes": 0,
            "trash_files": 0,
            "blockers": result_blockers,
            "requires": _cleanup_level_requires(
                preview, "results", target_type=target_type
            ),
        },
        {
            "level": "results_only",
            "available": result_bytes > 0 and not result_blockers,
            "frees_bytes": result_bytes,
            "frees_files": result_files,
            "process_bytes": 0,
            "process_files": 0,
            "trash_bytes": 0,
            "trash_files": 0,
            "blockers": result_blockers,
            "requires": _cleanup_level_requires(
                preview, "results_only", target_type=target_type
            ),
        },
    ]
    if target_type == "run":
        levels.append(
            delete_level("delete_run", frees=total_bytes, files=total_files)
        )
    else:
        levels.extend(
            [
                delete_level("delete_runs", frees=total_bytes, files=total_files),
                {
                    "level": "remove_task",
                    "available": not details_blockers,
                    "frees_bytes": 0,
                    "frees_files": 0,
                    "process_bytes": 0,
                    "process_files": 0,
                    "trash_bytes": 0,
                    "trash_files": 0,
                    "requires": _cleanup_level_requires(
                        preview,
                        "remove_task",
                        target_type=target_type,
                        disposition="purge",
                    ),
                    "requires_trash": _cleanup_level_requires(
                        preview,
                        "remove_task",
                        target_type=target_type,
                        disposition="trash",
                    ),
                    "requires_purge": _cleanup_level_requires(
                        preview,
                        "remove_task",
                        target_type=target_type,
                        disposition="purge",
                    ),
                    "blockers": details_blockers,
                },
                delete_level(
                    "delete_task", frees=total_bytes, files=total_files
                ),
            ]
        )
    return levels


def _cleanup_audit_components(
    preview: dict[str, Any], level: str
) -> list[str]:
    if level in {"details", "results", "results_only"}:
        return list(level_components(level))
    if level == "remove_task":
        return ["task_config"]
    components: list[str] = []
    if level in {"delete_run", "delete_runs", "delete_task"}:
        components.append("run_record")
        components.extend(RUN_FILE_COMPONENTS)
        if int(preview.get("feedback_count") or 0):
            components.append("feedback")
    if level == "delete_task":
        components.append("task_config")
    return list(dict.fromkeys(components))


def _cleanup_components(
    preview: dict[str, Any], *, target_type: str
) -> list[dict[str, Any]]:
    """Build the component-level preview used by the cleanup dialog."""

    bytes_by_component = preview.get("bytes_by_component") or {}
    files_by_component = preview.get("files_by_component") or {}
    cleared = preview.get("cleared_components") or {}
    global_blockers = list(preview.get("blockers") or [])
    details_blockers = list(preview.get("details_blockers") or global_blockers)
    result_blockers = list(preview.get("result_blockers") or global_blockers)
    delete_blockers = list(preview.get("delete_blockers") or global_blockers)
    active_builds = list(preview.get("active_builds") or [])
    feedback_count = int(preview.get("feedback_count") or 0)
    can_continue = bool(preview.get("can_continue"))
    rule_cleanup = preview.get("rule_cleanup") or {}
    build_workspaces = list(preview.get("build_workspaces") or [])

    components: list[dict[str, Any]] = []
    for component_id in COMPONENT_ORDER:
        meta = COMPONENTS[component_id]
        size = int(bytes_by_component.get(component_id) or 0)
        files = int(files_by_component.get(component_id) or 0)
        blockers: list[str] = []
        requires: list[str] = []
        requires_trash: list[str] = []
        requires_purge: list[str] = []
        available = False
        forced_with: list[str] = []
        scope = str(meta.get("scope") or "run")

        if component_id.startswith("process."):
            blockers = list(details_blockers)
            available = size > 0 and not blockers
            if can_continue and meta.get("blocks_continue"):
                requires.append("accept_no_continue")
        elif component_id.startswith("results."):
            blockers = list(result_blockers)
            available = size > 0 and not blockers
            if can_continue and meta.get("blocks_continue"):
                requires.append("accept_no_continue")
            if feedback_count:
                requires.append("accept_feedback_impact")
            requires.append("accept_unrecoverable")
        elif component_id.startswith("summary."):
            blockers = list(details_blockers)
            available = size > 0 and not blockers
            if component_id == "summary.current":
                requires.append("accept_summary_loss")
        elif component_id == "other":
            blockers = list(details_blockers)
            available = size > 0 and not blockers
            requires.append("accept_unrecoverable")
        elif component_id == "feedback":
            blockers = list(global_blockers)
            if active_builds:
                blockers.append(
                    "有进行中的构建引用关联验收反馈: "
                    + ", ".join(str(item.get("build_id")) for item in active_builds)
                )
            available = feedback_count > 0 and not blockers
            requires.append("accept_unrecoverable")
        elif component_id == "run_record":
            blockers = list(delete_blockers)
            available = not blockers
            level = "delete_run" if target_type in {"run", "runs"} else "delete_task"
            requires_trash = _cleanup_level_requires(
                preview, level, target_type=target_type, disposition="trash"
            )
            requires_purge = _cleanup_level_requires(
                preview, level, target_type=target_type, disposition="purge"
            )
            requires = list(requires_trash)
            forced_with = list(RUN_FILE_COMPONENTS)
        elif component_id == "task_config":
            if target_type not in {"task", "group", "tasks"}:
                blockers = ["仅任务或目录目标可用"]
            else:
                blockers = list(details_blockers)
                available = not blockers
                requires_trash = ["accept_trash"]
                requires_purge = ["confirm_name"]
                requires = list(requires_trash)
        elif component_id == "rule_files":
            if target_type not in {"task", "group"}:
                blockers = ["仅任务或目录目标可用"]
            elif not rule_cleanup:
                blockers = ["规则文件清理只支持单任务目标"]
            else:
                blockers = list(rule_cleanup.get("blockers") or [])
                available = bool(rule_cleanup.get("can_purge"))
                size = int(rule_cleanup.get("bytes") or 0)
                requires = ["accept_rule_loss"]
        elif component_id == "build_workspace":
            if target_type not in {"task", "group"}:
                blockers = ["仅任务或目录目标可用"]
            else:
                active = [
                    item for item in build_workspaces if item.get("active")
                ]
                finished = [
                    item for item in build_workspaces if not item.get("active")
                ]
                if active:
                    blockers = [
                        "有进行中的构建，构建工作区暂不可清理: "
                        + ", ".join(str(item["build_id"]) for item in active)
                    ]
                elif not finished:
                    blockers = ["没有可清理的已结束构建工作区"]
                else:
                    size = sum(int(item.get("bytes") or 0) for item in finished)
                    files = sum(int(item.get("files") or 0) for item in finished)
                    available = target_type == "task"
                    requires = ["accept_build_loss"]

        if not blockers:
            blockers = []
        if not requires_trash:
            requires_trash = list(requires)
        if not requires_purge:
            requires_purge = list(requires)
        component = {
            "id": component_id,
            "label": meta.get("label") or component_id,
            "parent": meta.get("parent") or "",
            "scope": scope,
            "available": available and not blockers,
            "bytes": size,
            "files": files,
            "cleared_at": cleared.get(component_id),
            "space_class": meta.get("space_class") or "unknown",
            "space_hint": meta.get("space_hint") or "",
            "blocks_continue": bool(meta.get("blocks_continue")),
            "blockers": list(dict.fromkeys(blockers)),
            "requires": list(dict.fromkeys(requires)),
            "requires_trash": list(dict.fromkeys(requires_trash)),
            "requires_purge": list(dict.fromkeys(requires_purge)),
            "forced_with": forced_with,
            "deletes": list(meta.get("deletes") or []),
            "keeps": list(meta.get("keeps") or []),
        }
        components.append(component)
    return components


def _enrich_cleanup_preview(
    store: TaskStore,
    out_root: Path,
    preview: dict[str, Any],
    *,
    target_type: str,
) -> dict[str, Any]:
    preview["target_type"] = target_type
    if target_type == "run":
        task = store.get_task(preview["task_id"])
        if task is not None:
            result = _current_task_result(task, out_root)
            continuation = _workbench_run_can_continue(store, task, result)
            preview["can_continue"] = continuation["can_continue"]
        preview["cleanup"] = {
            "details_cleared_at": preview.get("details_cleared_at"),
            "results_cleared_at": preview.get("results_cleared_at"),
            "cleared_components": preview.get("cleared_components") or {},
        }
    else:
        runs = preview.get("runs") or []
        for run in runs:
            task = store.get_task(run["task_id"])
            if task is None:
                continue
            result = _current_task_result(task, out_root)
            continuation = _workbench_run_can_continue(store, task, result)
            run["can_continue"] = continuation["can_continue"]
        preview["can_continue"] = any(
            bool(run.get("can_continue")) for run in runs
        )
    preview["levels"] = _cleanup_levels(preview, target_type=target_type)
    preview["components"] = _cleanup_components(
        preview, target_type=target_type
    )
    return preview


def _bulk_cleanup_preview(
    store: TaskStore,
    out_root: Path,
    *,
    task_ids: list[str] | None = None,
    node_ids: list[str] | None = None,
) -> dict[str, Any]:
    run_ids = list(dict.fromkeys(str(item) for item in (task_ids or []) if item))
    node_ids = list(dict.fromkeys(str(item) for item in (node_ids or []) if item))
    if bool(run_ids) == bool(node_ids):
        raise _error(
            "INVALID_CLEANUP_TARGET",
            "批量清理需要且只能指定 task_ids 或 node_ids",
            400,
        )
    entries: list[tuple[str, dict[str, Any]]] = []
    runs: list[dict[str, Any]] = []
    nodes: list[dict[str, Any]] = []
    if run_ids:
        links = {
            run.task_id: run.node_id for run in store.list_workbench_task_runs()
        }
        node_names = {
            node.node_id: node.name for node in store.list_workbench_nodes()
        }
        for task_id in run_ids:
            preview = store.cleanup_run_preview(task_id)
            preview = _with_cleanup_stats(out_root, preview)
            preview = _enrich_cleanup_preview(
                store, out_root, preview, target_type="run"
            )
            label = node_names.get(links.get(task_id, ""), task_id)
            entries.append((label, preview))
            runs.append(
                {
                    "task_id": task_id,
                    "node_id": links.get(task_id),
                    "node_name": label,
                    "plan_id": preview.get("plan_id"),
                    "plan_version": preview.get("plan_version"),
                    "state": preview.get("state"),
                    "outcome": preview.get("outcome"),
                    "created_at": preview.get("created_at"),
                    "started_at": preview.get("started_at"),
                    "finished_at": preview.get("finished_at"),
                    "details_cleared_at": preview.get("details_cleared_at"),
                    "results_cleared_at": preview.get("results_cleared_at"),
                    "counts": preview.get("counts") or {},
                    "feedback_count": preview.get("feedback_count", 0),
                    "can_continue": preview.get("can_continue"),
                    "bytes": preview.get("bytes", 0),
                    "files": preview.get("files", 0),
                    "bytes_by_category": preview.get("bytes_by_category") or {},
                }
            )
    else:
        for node_id in node_ids:
            preview = store.cleanup_definition_preview(node_id)
            preview = _with_cleanup_stats(out_root, preview)
            preview = _enrich_cleanup_preview(
                store, out_root, preview, target_type="task"
            )
            entries.append((str(preview.get("name") or node_id), preview))
            nodes.append(
                {
                    "node_id": node_id,
                    "name": preview.get("name"),
                    "task_ids": preview.get("task_ids") or [],
                    "run_count": preview.get("run_count", 0),
                    "active_count": preview.get("active_count", 0),
                    "blockers": preview.get("blockers") or [],
                }
            )
            for run in preview.get("runs") or []:
                runs.append(
                    {
                        **run,
                        "node_id": run.get("node_id") or node_id,
                        "node_name": run.get("node_name")
                        or preview.get("name")
                        or node_id,
                    }
                )

    level_order = [
        "details",
        "results_only",
        "results",
        "remove_task",
        "delete_task",
        "delete_run",
    ]
    levels_by: dict[str, dict[str, Any]] = {}
    for label, preview in entries:
        for option in preview.get("levels") or []:
            level = str(option.get("level"))
            entry = levels_by.setdefault(
                level,
                {
                    "level": level,
                    "available": True,
                    "frees_bytes": 0,
                    "frees_files": 0,
                    "process_bytes": 0,
                    "process_files": 0,
                    "trash_bytes": 0,
                    "trash_files": 0,
                    "blockers": [],
                    "requires": [],
                    "requires_trash": [],
                    "requires_purge": [],
                },
            )
            entry["available"] = entry["available"] and bool(option.get("available"))
            for field in (
                "frees_bytes",
                "frees_files",
                "process_bytes",
                "process_files",
                "trash_bytes",
                "trash_files",
            ):
                entry[field] += int(option.get(field) or 0)
            for blocker in option.get("blockers") or []:
                entry["blockers"].append(f"{label}：{blocker}")
            for field in ("requires", "requires_trash", "requires_purge"):
                for requirement in option.get(field) or []:
                    if requirement not in entry[field]:
                        entry[field].append(requirement)
    for entry in levels_by.values():
        for field in ("requires", "requires_trash", "requires_purge"):
            if "confirm_name" in entry[field]:
                entry[field].remove("confirm_name")
                if field != "requires_trash":
                    entry[field].append("confirm_phrase")
        entry["blockers"] = list(dict.fromkeys(entry["blockers"]))
    levels = [
        levels_by[level] for level in level_order if level in levels_by
    ]

    def total(field: str) -> int:
        return sum(int(preview.get(field) or 0) for _, preview in entries)

    categories_bytes: dict[str, int] = {}
    categories_files: dict[str, int] = {}
    components_by: dict[str, dict[str, Any]] = {}
    for label, preview in entries:
        for key, value in (preview.get("bytes_by_category") or {}).items():
            categories_bytes[key] = categories_bytes.get(key, 0) + int(value)
        for key, value in (preview.get("files_by_category") or {}).items():
            categories_files[key] = categories_files.get(key, 0) + int(value)
        for component in preview.get("components") or []:
            component_id = str(component.get("id"))
            entry = components_by.setdefault(
                component_id,
                {
                    **component,
                    "available": True,
                    "bytes": 0,
                    "files": 0,
                    "blockers": [],
                    "requires": [],
                    "requires_trash": [],
                    "requires_purge": [],
                    "cleared_at": None,
                },
            )
            entry["available"] = entry["available"] and bool(
                component.get("available")
            )
            entry["bytes"] += int(component.get("bytes") or 0)
            entry["files"] += int(component.get("files") or 0)
            if component.get("cleared_at") and not entry.get("cleared_at"):
                entry["cleared_at"] = component.get("cleared_at")
            for blocker in component.get("blockers") or []:
                entry["blockers"].append(f"{label}：{blocker}")
            for field in ("requires", "requires_trash", "requires_purge"):
                for requirement in component.get(field) or []:
                    if requirement not in entry[field]:
                        entry[field].append(requirement)
    for entry in components_by.values():
        entry["blockers"] = list(dict.fromkeys(entry["blockers"]))
    feedback_ids: list[str] = []
    for _, preview in entries:
        for feedback_id in preview.get("feedback_ids") or []:
            if feedback_id not in feedback_ids:
                feedback_ids.append(feedback_id)
    blockers: list[str] = []
    for label, preview in entries:
        for blocker in preview.get("blockers") or []:
            blockers.append(f"{label}：{blocker}")
    return {
        "target_type": "runs" if run_ids else "tasks",
        "name": f"{len(entries)} 个运行" if run_ids else f"{len(entries)} 个任务",
        "task_ids": run_ids if run_ids else [
            task_id
            for _, preview in entries
            for task_id in preview.get("task_ids") or []
        ],
        "node_ids": node_ids if node_ids else [],
        "runs": runs,
        "nodes": nodes,
        "run_count": len(runs),
        "active_count": sum(
            1 for run in runs if run.get("state") not in TERMINAL_TASK_STATES
        ),
        "feedback_ids": feedback_ids,
        "feedback_count": len(feedback_ids),
        "bytes": total("bytes"),
        "files": total("files"),
        "bytes_by_category": categories_bytes,
        "files_by_category": categories_files,
        "blockers": list(dict.fromkeys(blockers)),
        "levels": levels,
        "components": list(components_by.values()),
        "targets": [
            {"label": label, "blockers": preview.get("blockers") or []}
            for label, preview in entries
        ],
        "can_continue": any(
            bool(preview.get("can_continue")) for _, preview in entries
        ),
    }


def _bulk_cleanup_validate(
    preview: dict[str, Any],
    request: WorkbenchCleanupRequest,
    *,
    level: str,
    disposition: str,
) -> dict[str, Any]:
    entry = next(
        (item for item in preview.get("levels") or [] if item.get("level") == level),
        None,
    )
    if entry is None:
        raise _error(
            "INVALID_CLEANUP_LEVEL",
            f"unsupported cleanup level for this target: {level}",
            400,
        )
    if not entry.get("available"):
        raise _error(
            "CLEANUP_BLOCKED",
            "所选对象中有不可清理或不可删除的运行",
            409,
            {"level": level, "blockers": entry.get("blockers") or []},
        )
    requires = list(entry.get("requires") or [])
    if level in {"delete_run", "delete_task", "remove_task"}:
        requires = list(
            entry.get(
                "requires_trash" if disposition == "trash" else "requires_purge",
                requires,
            )
            or []
        )
    missing: list[str] = []
    for requirement in requires:
        if requirement == "confirm_phrase":
            if (request.confirm_phrase or "").strip() != "彻底删除":
                missing.append(requirement)
        elif requirement == "accept_trash":
            if not request.accept_trash:
                missing.append(requirement)
        elif not bool(getattr(request, requirement, False)):
            missing.append(requirement)
    if missing:
        raise _error(
            "CLEANUP_CONFIRMATION_REQUIRED",
            "清理影响尚未确认",
            409,
            {"level": level, "disposition": disposition, "requires": missing},
        )
    return entry


def _workbench_terminal_runs(store: TaskStore, node_id: str) -> list[tuple[Any, Task]]:
    pairs: list[tuple[Any, Task]] = []
    for run in store.list_workbench_task_runs():
        if run.node_id != node_id:
            continue
        task = store.get_task(run.task_id)
        if task is not None and task.state in TERMINAL_TASK_STATES:
            pairs.append((run, task))
    pairs.sort(key=lambda item: item[0].created_at, reverse=True)
    return pairs


def _clone_default_name(source_name: str, siblings: list[WorkbenchNode]) -> str:
    base = f"{source_name.strip() or '任务'} 副本"[:80]
    names = {node.name for node in siblings}
    if base not in names:
        return base
    index = 2
    while index < 1000:
        suffix = f" ({index})"
        candidate = base[: max(1, 80 - len(suffix))] + suffix
        if candidate not in names:
            return candidate
        index += 1
    return f"{base[:73]}-{uuid.uuid4().hex[:6]}"


def _clone_rule_source(
    rules_dir: Path | None, definition: WorkbenchTaskDef
) -> tuple[Any | None, str | None]:
    if rules_dir is None or not rules_dir.is_dir():
        return None, "未配置规则目录"
    if not definition.rule_path:
        return None, "任务定义没有规则文件"
    root = rules_dir.resolve()
    try:
        path = (root / definition.rule_path).resolve()
    except OSError as exc:
        return None, f"规则路径无法解析：{exc}"
    if not path.is_relative_to(root):
        return None, "规则文件不在规则目录内"
    if not path.is_file():
        return None, "规则文件不存在"
    try:
        rule = load_rule(path)
    except Exception as exc:  # noqa: BLE001 - rule files are user data
        return None, f"规则文件无法加载：{exc}"
    if rule.rule_id != definition.rule_id:
        return None, "规则文件与任务定义的 rule_id 不一致"
    if rule.rule_version != definition.rule_version:
        return None, "规则文件与任务定义的 rule_version 不一致"
    if not rule.capabilities.get(definition.task_type):
        return None, f"规则不支持任务类型 {definition.task_type}"
    return rule, None


def _yaml_scalar(value: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:-]*", value):
        return value
    return "'" + value.replace("'", "''") + "'"


def _clone_rule_text(
    text: str, version: str, now: str, *, rule_id: str | None = None
) -> str:
    newline = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()

    def replace_top_level(key: str, value: str) -> int:
        pattern = re.compile(rf"^{re.escape(key)}\s*:")
        for index, line in enumerate(lines):
            if pattern.match(line):
                lines[index] = f"{key}: {value}"
                return index
        return -1

    if rule_id and replace_top_level("rule_id", _yaml_scalar(rule_id)) < 0:
        raise ValueError("规则文件缺少 rule_id")
    version_index = replace_top_level("rule_version", _yaml_scalar(version))
    if version_index < 0:
        raise ValueError("规则文件缺少 rule_version")
    status_index = replace_top_level("status", "candidate")
    if status_index < 0:
        status_index = version_index + 1
        lines.insert(status_index, "status: candidate")
    updated_index = replace_top_level("updated_at", f"'{now}'")
    if updated_index < 0:
        lines.insert(status_index + 1, f"updated_at: '{now}'")
    return newline.join(lines) + newline


def _clone_rule_names(source: Path, source_version: str) -> tuple[str, str]:
    suffix = uuid.uuid4().hex[:6]
    base_version = (source_version.strip() or "clone")[:64].rstrip("-._") or "clone"
    version = f"{base_version}-exp-{suffix}"
    stem = source.stem
    maximum = 120 - len("-exp-") - len(suffix) - len(source.suffix)
    if len(stem) > maximum:
        stem = stem[:maximum].rstrip("-._") or "rule"
    return version, f"{stem}-exp-{suffix}{source.suffix}"


def _write_clone_rule(
    source: Path,
    rules_root: Path,
    *,
    version: str,
    filename: str,
    now: str,
    rule_id: str | None = None,
    target_dir: Path | None = None,
) -> Path:
    directory = target_dir or rules_root
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / filename
    if target.exists():
        raise ValueError(f"规则副本已存在：{filename}")
    text = source.read_bytes().decode("utf-8-sig")
    new_text = _clone_rule_text(text, version, now, rule_id=rule_id)
    with target.open("x", encoding="utf-8", newline="") as handle:
        handle.write(new_text)
    try:
        rule = load_rule(target)
        if rule.rule_version != version or (
            rule_id is not None and rule.rule_id != rule_id
        ):
            raise ValueError("规则副本元数据与原规则不一致")
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def _copy_rule_for_task(
    rules_dir: Path,
    node_id: str,
    source_path: str,
    source_version: str,
    now: str,
) -> tuple[str, str, str, RuleVersion]:
    root = rules_dir.resolve()
    source = (root / source_path).resolve()
    if not source.is_file() or not source.is_relative_to(root):
        raise ValueError(f"规则文件不可用：{source_path}")
    rule_id = f"task-{node_id}"
    task_dir = root / "tasks" / node_id
    filename = f"{source_version}.yaml"
    target = _write_clone_rule(
        source,
        root,
        version=source_version,
        filename=filename,
        now=now,
        rule_id=rule_id,
        target_dir=task_dir,
    )
    relative = target.relative_to(root).as_posix()
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    version = RuleVersion(
        rule_id=rule_id,
        rule_version=source_version,
        sha256=digest,
        path=relative,
        status="active",
        activated_at=now,
        activated_by="task-import",
    )
    return rule_id, source_version, relative, version


def _clone_task_snapshot(
    source: Task, *, task_id: str, node_id: str, now: str
) -> Task:
    task_input = dict(source.input or {})
    task_input["cloned_from"] = source.task_id
    task_input["source_workbench_node_id"] = task_input.get("workbench_node_id")
    task_input["workbench_node_id"] = node_id
    return replace(
        source,
        task_id=task_id,
        input=task_input,
        limits=dict(source.limits or {}),
        output=dict(source.output or {}),
        counters=dict(source.counters or {}),
        created_at=now,
        updated_at=now,
        started_at=now,
        finished_at=now,
        archived_at=None,
        lease_owner=None,
        lease_token=0,
        lease_expires_at=None,
        lease_heartbeat_at=None,
    )


def _copy_clone_output(
    source_dir: Path, target_dir: Path, *, source: Task, clone: Task
) -> None:
    shutil.copytree(source_dir, target_dir)
    result_path = target_dir / "task-result.json"
    payload = json.loads(result_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise TypeError("运行结果文件不是对象")
    payload["task_id"] = clone.task_id
    payload["cloned_from"] = source.task_id
    payload["source_started_at"] = source.started_at
    payload["source_finished_at"] = source.finished_at
    payload["started_at"] = clone.started_at
    payload["finished_at"] = clone.finished_at
    result_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def _workbench_clone_preview(
    store: TaskStore, root: Path, rules_dir: Path | None, node_id: str
) -> dict[str, Any]:
    node = store.get_workbench_node(node_id)
    definition = store.get_workbench_task_def(node_id)
    if node is None or node.node_type != "task" or definition is None:
        raise KeyError(f"unknown workbench task: {node_id}")

    rule, rule_error = _clone_rule_source(rules_dir, definition)
    terminal_runs = _workbench_terminal_runs(store, node_id)
    source_run = terminal_runs[0] if terminal_runs else None
    run_stats = {"bytes": 0, "files": 0}
    data_error: str | None = None
    if source_run is None:
        data_error = "还没有已结束的运行可复制"
    else:
        try:
            source_dir = _task_output_dir(root, source_run[1].task_id)
        except ValueError:
            source_dir = None
        if source_dir is None or not source_dir.is_dir():
            data_error = "运行输出目录不存在"
        else:
            run_stats = _directory_stats(source_dir)
            if not run_stats["files"]:
                data_error = "运行输出目录为空"
            else:
                result_path = source_dir / "task-result.json"
                if not result_path.is_file():
                    data_error = "运行结果文件缺失"
                else:
                    try:
                        payload = json.loads(result_path.read_text(encoding="utf-8"))
                    except (OSError, json.JSONDecodeError):
                        data_error = "运行结果文件损坏"
                    else:
                        if not isinstance(payload, dict):
                            data_error = "运行结果文件不是对象"

    siblings = [
        item
        for item in store.list_workbench_nodes()
        if item.parent_id == node.parent_id and item.node_id != node.node_id
    ]
    source_rule = None
    if rule is not None:
        source_rule = {
            "rule_id": rule.rule_id,
            "rule_version": rule.rule_version,
            "path": rule.path.resolve().relative_to(rules_dir.resolve()).as_posix()
            if rules_dir is not None
            else rule.path.name,
            "status": rule.raw.get("status", "candidate"),
            "sha256": hashlib.sha256(rule.path.read_bytes()).hexdigest(),
        }
    source_run_payload = None
    if source_run is not None:
        source_run_payload = {
            "task_id": source_run[1].task_id,
            "state": source_run[1].state,
            "outcome": source_run[1].outcome,
            "started_at": source_run[1].started_at,
            "finished_at": source_run[1].finished_at,
            "bytes": run_stats["bytes"],
            "files": run_stats["files"],
        }
    return {
        "node_id": node.node_id,
        "name": node.name,
        "parent_id": node.parent_id,
        "definition": _workbench_definition_payload(definition),
        "source_rule": source_rule,
        "source_run": source_run_payload,
        "default_name": _clone_default_name(node.name, siblings),
        "can_copy_rule": rule is not None,
        "can_copy_data": data_error is None,
        "rule_blockers": [rule_error] if rule_error else [],
        "data_blockers": [data_error] if data_error else [],
    }


def _retired_site_rule(
    store: TaskStore, *, site_key: str | None = None, rule_id: str | None = None
) -> SiteRule | None:
    for site_rule in store.list_site_rules():
        if not site_rule.retired_at:
            continue
        if site_key and site_rule.site_key == site_key:
            return site_rule
        if rule_id and site_rule.rule_id == rule_id:
            return site_rule
    return None


def _rule_cleanup_blockers(
    references: dict[str, Any],
    *,
    ignore_tasks: bool = False,
    ignore_feedback: bool = False,
) -> list[str]:
    """Hard blockers for deleting a rule version.

    Child versions are now a warning instead of a blocker: the lineage is
    informational, and keeping the parent record only to preserve
    ``parent_version`` made every historical version undeletable on the
    linear derivation chains used by real tasks.
    """
    blockers: list[str] = []
    if references.get("tasks") and not ignore_tasks:
        blockers.append(f"仍有 {references['tasks']} 个运行引用")
    if references.get("builds_active"):
        blockers.append(f"有 {references['builds_active']} 个进行中的构建引用")
    if references.get("feedback") and not ignore_feedback:
        blockers.append(f"仍有 {references['feedback']} 条反馈引用")
    if references.get("site_rules"):
        blockers.append(f"仍是 {references['site_rules']} 个站点的当前规则")
    if references.get("workbench_defs"):
        blockers.append(f"仍有 {references['workbench_defs']} 个任务定义指向")
    return blockers


def _rule_cleanup_preview(
    store: TaskStore,
    rules_dir: Path | None,
    rule_id: str,
    rule_version: str,
    *,
    purge_associated_runs: bool = False,
) -> dict[str, Any]:
    version = store.get_rule_version(rule_id, rule_version)
    if version is None:
        raise KeyError(f"unknown rule version: {rule_id}@{rule_version}")
    references = store.rule_version_references(
        rule_id, rule_version, version.sha256
    )
    blockers: list[str] = []
    warnings: list[str] = []
    if version.status not in {"candidate", "rejected", "superseded", "retired"}:
        blockers.append(
            f"当前状态为 {version.status}，只允许清理 candidate、rejected、"
            "superseded 或 retired 版本"
        )
    if references.get("child_versions"):
        warnings.append(
            f"{references['child_versions']} 个新版本以它为父版本；"
            "删除后子版本保留，父版本显示为已清理"
        )
    ignore_tasks = False
    ignore_feedback = False
    if purge_associated_runs:
        tasks = store.list_rule_version_tasks(
            rule_id, rule_version, version.sha256
        )
        run_previews = _rule_version_run_previews(store, tasks)
        if tasks and len(tasks) == int(references.get("tasks") or 0):
            ignore_tasks = True
        for item in run_previews:
            if item["can_purge"]:
                continue
            detail = "；".join(item["blockers"]) or "当前状态不可彻底删除"
            blockers.append(f"运行 {item['task_id']}：{detail}")
        if references.get("feedback"):
            run_ids = {task.task_id for task in tasks}
            feedback_rows = store.list_rule_version_feedback(
                rule_id, rule_version, version.sha256
            )
            ignore_feedback = bool(feedback_rows) and all(
                row.get("task_id") in run_ids
                or row.get("rerun_task_id") in run_ids
                for row in feedback_rows
            )
    blockers.extend(
        _rule_cleanup_blockers(
            references,
            ignore_tasks=ignore_tasks,
            ignore_feedback=ignore_feedback,
        )
    )
    file_exists = False
    file_bytes = 0
    if rules_dir is None or not rules_dir.is_dir():
        blockers.append("未配置规则目录")
    else:
        root = rules_dir.resolve()
        try:
            path = (root / version.path).resolve()
        except OSError:
            path = None
        if path is None or not path.is_relative_to(root):
            blockers.append("规则文件不在规则目录内")
        else:
            file_exists = path.is_file()
            if file_exists:
                try:
                    file_bytes = path.stat().st_size
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:
                    digest = None
                if digest is None:
                    blockers.append("规则文件无法读取")
                elif digest != version.sha256:
                    blockers.append("规则文件哈希与账本不一致")
            else:
                warnings.append("规则文件已缺失，清理只移除账本记录")
    if references.get("builds") and not references.get("builds_active"):
        warnings.append(
            f"{references['builds']} 个已结束构建保留版本号和哈希；"
            "构建详情会显示规则版本已清理"
        )
    if references.get("activations"):
        warnings.append(
            f"{references['activations']} 条激活审计保留版本号和哈希；"
            "删除后审计仍可读，但不能解析规则文件"
        )
    return {
        "rule_id": version.rule_id,
        "rule_version": version.rule_version,
        "sha256": version.sha256,
        "status": version.status,
        "path": version.path,
        "file_exists": file_exists,
        "bytes": file_bytes,
        "references": references,
        "blockers": blockers,
        "warnings": warnings,
        "can_purge": not blockers,
        "can_trash": not blockers,
    }


def _normalize_batch_rule_versions(versions: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw in versions:
        value = str(raw or "").strip()
        if not value:
            raise ValueError("规则版本号不能为空")
        if value not in normalized:
            normalized.append(value)
    if not normalized:
        raise ValueError("至少需要选择一个规则版本")
    if len(normalized) > 200:
        raise ValueError("一次最多处理 200 个规则版本")
    return normalized


def _rule_version_run_previews(
    store: TaskStore,
    tasks: list[Any],
    *,
    root: Path | None = None,
    include_stats: bool = False,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for task in tasks:
        try:
            preview = store.cleanup_run_preview(task.task_id)
        except TaskNotFoundError:
            items.append(
                {
                    "task_id": task.task_id,
                    "state": task.state,
                    "outcome": task.outcome,
                    "created_at": task.created_at,
                    "finished_at": task.finished_at,
                    "bytes": 0,
                    "files": 0,
                    "feedback_count": 0,
                    "active_builds": [],
                    "can_purge": False,
                    "blockers": ["运行记录已不存在"],
                }
            )
            continue
        if include_stats and root is not None:
            preview = _with_cleanup_stats(root, preview)
        blockers = list(preview.get("delete_blockers") or preview.get("blockers") or [])
        items.append(
            {
                "task_id": task.task_id,
                "state": task.state,
                "outcome": task.outcome,
                "created_at": task.created_at,
                "finished_at": task.finished_at,
                "bytes": int(preview.get("bytes") or 0),
                "files": int(preview.get("files") or 0),
                "feedback_count": int(preview.get("feedback_count") or 0),
                "active_builds": list(preview.get("active_builds") or []),
                "can_purge": bool(preview.get("can_purge")),
                "blockers": blockers,
            }
        )
    return items


def _rule_version_runs_preview(
    store: TaskStore,
    root: Path,
    rule_id: str,
    versions: list[str],
) -> dict[str, Any]:
    tasks_by_id: dict[str, Any] = {}
    for rule_version in versions:
        version = store.get_rule_version(rule_id, rule_version)
        if version is None:
            raise KeyError(f"unknown rule version: {rule_id}@{rule_version}")
        for task in store.list_rule_version_tasks(
            rule_id, rule_version, version.sha256
        ):
            tasks_by_id.setdefault(task.task_id, task)
    tasks = sorted(tasks_by_id.values(), key=lambda item: (item.created_at, item.task_id))
    items = _rule_version_run_previews(
        store, tasks, root=root, include_stats=True
    )
    return {
        "rule_id": rule_id,
        "versions": versions,
        "run_ids": [item["task_id"] for item in items],
        "run_count": len(items),
        "total_bytes": sum(int(item["bytes"]) for item in items),
        "can_proceed": all(bool(item["can_purge"]) for item in items),
        "items": items,
    }


def _purge_rule_version_runs(
    store: TaskStore,
    root: Path,
    run_ids: list[str],
    *,
    request_id: str,
) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    bytes_total = 0
    files_total = 0
    residual_paths: list[str] = []
    errors: list[str] = []
    for task_id in run_ids:
        try:
            preview = store.cleanup_run_preview(task_id)
        except TaskNotFoundError as exc:
            errors.append(f"{task_id}: {exc}")
            results.append({"task_id": task_id, "status": "FAILED", "error": str(exc)})
            continue
        if not preview.get("can_purge"):
            detail = "；".join(
                preview.get("delete_blockers") or preview.get("blockers") or []
            ) or "当前状态不可彻底删除"
            errors.append(f"{task_id}: {detail}")
            results.append(
                {"task_id": task_id, "status": "FAILED", "error": detail}
            )
            continue
        try:
            path = _task_output_dir(root, task_id)
            file_result = remove_task_files(path, "full")
        except (OSError, ValueError) as exc:
            errors.append(f"{task_id}: {exc}")
            results.append({"task_id": task_id, "status": "FAILED", "error": str(exc)})
            continue
        bytes_total += int(file_result["bytes"])
        files_total += int(file_result["files"])
        residual_paths.extend(
            f"{task_id}/{item}" if item != "." else task_id
            for item in file_result["residual_paths"]
        )
        errors.extend(f"{task_id}: {item}" for item in file_result["errors"])
        if file_result["residual_paths"]:
            results.append(
                {
                    "task_id": task_id,
                    "status": "PARTIAL",
                    "residual_paths": file_result["residual_paths"],
                }
            )
            continue
        try:
            store.purge_run(task_id, purge_feedback=True)
        except (CleanupError, TrashError, TaskNotFoundError, KeyError, ValueError, OSError) as exc:
            errors.append(f"{task_id}: {exc}")
            results.append({"task_id": task_id, "status": "FAILED", "error": str(exc)})
            continue
        results.append({"task_id": task_id, "status": "DONE"})
    status = (
        "PARTIAL"
        if any(item["status"] != "DONE" for item in results)
        else "DONE"
    )
    return {
        "cleanup_id": f"{request_id}:runs",
        "run_ids": run_ids,
        "results": results,
        "bytes": bytes_total,
        "files": files_total,
        "residual_paths": residual_paths,
        "errors": errors,
        "status": status,
    }


def _run_rule_version_run_cleanup(
    store: TaskStore,
    root: Path,
    rule_id: str,
    versions: list[str],
    *,
    request_id: str,
    reason: str | None = None,
) -> dict[str, Any] | None:
    tasks_by_id: dict[str, Any] = {}
    for rule_version in versions:
        version = store.get_rule_version(rule_id, rule_version)
        if version is None:
            raise KeyError(f"unknown rule version: {rule_id}@{rule_version}")
        for task in store.list_rule_version_tasks(
            rule_id, rule_version, version.sha256
        ):
            tasks_by_id.setdefault(task.task_id, task)
    tasks = sorted(tasks_by_id.values(), key=lambda item: (item.created_at, item.task_id))
    if not tasks:
        return None
    items = _rule_version_run_previews(store, tasks, root=root, include_stats=True)
    if not all(bool(item["can_purge"]) for item in items):
        raise _error(
            "RULE_RUN_CLEANUP_BLOCKED",
            "关联运行仍有未结束状态或活跃构建引用，不能彻底删除",
            409,
            {"items": items},
        )
    run_ids = [item["task_id"] for item in items]
    run_request_id = f"{request_id}:runs"
    existing = store.get_data_cleanup_by_request(run_request_id)
    if existing is not None:
        if (
            existing.get("target_type") != "runs"
            or existing.get("target_id") != f"rule:{rule_id}"
            or sorted(existing.get("task_ids") or []) != sorted(run_ids)
        ):
            raise _error(
                "RULE_CLEANUP_CONFLICT",
                "关联运行清理请求编号已被其他对象使用",
                409,
            )
        if existing.get("status") == "DONE":
            return {
                "cleanup_id": existing["cleanup_id"],
                "run_ids": run_ids,
                "status": "DONE",
                "bytes": int(existing.get("bytes") or 0),
                "files": int(existing.get("files") or 0),
                "residual_paths": list(existing.get("residual_paths") or []),
                "errors": [],
                "results": [],
                "duplicate": True,
            }
        raise _error(
            "RULE_RUN_CLEANUP_IN_PROGRESS"
            if existing.get("status") == "RUNNING"
            else "RULE_CLEANUP_CONFLICT",
            "关联运行清理仍在执行或已失败，请使用新的请求编号",
            409,
        )
    audit = store.start_data_cleanup(
        request_id=run_request_id,
        target_type="runs",
        target_id=f"rule:{rule_id}",
        level="delete_run",
        task_ids=run_ids,
        feedback_ids=[],
        summary={
            "source_request_id": request_id,
            "versions": versions,
            "run_ids": run_ids,
        },
        disposition="purge",
    )
    if audit.get("status") != "RUNNING":
        raise _error(
            "RULE_CLEANUP_CONFLICT",
            "关联运行清理请求编号已被使用",
            409,
        )
    try:
        result = _purge_rule_version_runs(
            store, root, run_ids, request_id=request_id
        )
    except Exception as exc:
        store.finish_data_cleanup(
            run_request_id, status="FAILED", error=str(exc)
        )
        raise
    audit = store.finish_data_cleanup(
        run_request_id,
        status=result["status"],
        bytes=int(result["bytes"]),
        files=int(result["files"]),
        residual_paths=list(result["residual_paths"]),
        error="; ".join(result["errors"]) or None,
    )
    result["cleanup_id"] = audit["cleanup_id"]
    result["audit"] = audit
    if result["status"] != "DONE":
        raise _error(
            "RULE_RUN_CLEANUP_FAILED",
            "部分关联运行未能彻底删除，版本未删除",
            409,
            {"run_cleanup": result},
        )
    return result


def _rule_batch_cleanup_payload(
    store: TaskStore,
    audit: dict[str, Any],
    *,
    results: list[dict[str, Any]] | None = None,
    run_cleanup: dict[str, Any] | None = None,
) -> dict[str, Any]:
    versions = list((audit.get("summary") or {}).get("versions") or [])
    if results is None:
        results = []
        for version in versions:
            cleanup = store.get_rule_cleanup_by_request(
                f"{audit['request_id']}:v:{version}"
            )
            if cleanup is not None:
                results.append(_rule_cleanup_payload(cleanup))
    return {
        "cleanup_id": audit["cleanup_id"],
        "rule_id": audit["target_id"],
        "versions": versions,
        "disposition": audit.get("disposition") or "purge",
        "status": audit["status"],
        "total_bytes": int(audit.get("bytes") or 0),
        "moved_to_trash": audit.get("disposition") == "trash",
        "trash_ids": list(audit.get("trash_ids") or []),
        "residual_paths": list(audit.get("residual_paths") or []),
        "results": results,
        "run_cleanup": run_cleanup,
    }


def _resolve_rule_path(
    rules_dir: Path | None, relative: str
) -> Path | None:
    if rules_dir is None or not rules_dir.is_dir():
        return None
    root = rules_dir.resolve()
    try:
        path = (root / relative).resolve()
    except OSError:
        return None
    return path if path.is_relative_to(root) else None


def _finish_rule_cleanup(
    store: TaskStore,
    cleanup: dict[str, Any],
    rules_dir: Path | None,
    *,
    disposition: str = "purge",
) -> dict[str, Any]:
    if disposition == "trash":
        return _rule_cleanup_payload(cleanup)
    path = _resolve_rule_path(rules_dir, str(cleanup["path"]))
    residual_path = None
    file_removed = path is None
    if path is not None:
        if not path.exists():
            file_removed = True
        else:
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except OSError:
                digest = None
            if digest != cleanup["sha256"]:
                residual_path = str(path)
                file_removed = False
            else:
                try:
                    path.unlink()
                    file_removed = True
                except OSError:
                    residual_path = str(path)
                    file_removed = False
    updated = store.update_rule_cleanup_file(
        cleanup["cleanup_id"],
        file_removed=file_removed,
        residual_path=residual_path,
    )
    return _rule_cleanup_payload(updated)


def _rule_cleanup_payload(cleanup: dict[str, Any]) -> dict[str, Any]:
    return {
        "purged": cleanup.get("disposition") != "trash",
        "moved_to_trash": cleanup.get("disposition") == "trash",
        "cleanup_id": cleanup["cleanup_id"],
        "rule_id": cleanup["rule_id"],
        "rule_version": cleanup["rule_version"],
        "sha256": cleanup["sha256"],
        "path": cleanup["path"],
        "bytes": cleanup["bytes"],
        "file_removed": cleanup["file_removed"],
        "residual_path": cleanup["residual_path"],
        "references": cleanup["references"],
        "disposition": cleanup.get("disposition"),
        "trash_id": cleanup.get("trash_id"),
    }


def _counts(
    store: TaskStore,
    task: Task,
    result: dict[str, Any],
    *,
    item_counts: dict[str, dict[str, int]] | None = None,
) -> dict[str, int]:
    raw = result.get("counts")
    if isinstance(raw, dict) and raw:
        counts = {
            str(key): int(value)
            for key, value in raw.items()
            if isinstance(value, int) and not isinstance(value, bool)
        }
    else:
        if item_counts is None:
            items = store.item_counts(task.task_id)
            navigation = store.item_counts(task.task_id, "navigation")
            products = store.item_counts(task.task_id, "product")
        else:
            items = Counter()
            for counts_by_state in item_counts.values():
                items.update(counts_by_state)
            navigation = item_counts.get("navigation", {})
            products = item_counts.get("product", {})
        product_total = sum(products.values())
        pending = products.get("PENDING", 0) + products.get("IN_FLIGHT", 0)
        processed = (
            products.get("DONE", 0)
            + products.get("EXCLUDED", 0)
            + products.get("FAILED", 0)
        )
        if task.task_type == "discovery":
            counts = {
                "navigation_urls": sum(navigation.values()),
                "discovered_urls": sum(items.values()),
                "url_candidates": product_total,
                "pending_urls": pending,
                "valid_urls": products.get("DONE", 0),
                "excluded_urls": products.get("EXCLUDED", 0),
                "failed_urls": products.get("FAILED", 0),
            }
        else:
            counts = {
                "navigation_urls": sum(navigation.values()),
                "discovered_urls": sum(items.values()),
                "product_candidates": product_total,
                "pending_products": pending,
                "in_flight_products": products.get("IN_FLIGHT", 0),
                "processed_products": processed,
                "valid_products": products.get("DONE", 0),
                "excluded_products": products.get("EXCLUDED", 0),
                "failed_products": products.get("FAILED", 0),
                "partial_description_products": 0,
            }
    # The retired Vue console reads the short aliases; v2 reads canonical names.
    counts.setdefault("pending", counts.get("pending_products", 0))
    counts.setdefault("in_flight", counts.get("in_flight_products", 0))
    counts.setdefault("excluded", counts.get("excluded_products", 0))
    counts.setdefault("failed", counts.get("failed_products", 0))
    return counts


def _utc_datetime(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


def _result_validity(
    task: Task, current_rule: RuleVersion | SiteRule | None
) -> tuple[str, str]:
    """Return the read-model validity and a short human-readable reason."""
    if task.results_cleared_at:
        return "PURGED", "结果文件已清理"
    if task.state == "CANCELLED" or task.outcome == "CANCELLED":
        return "CANCELLED", "运行已取消，仅保留部分结果"
    if task.state != "FINISHED":
        return "PENDING", "运行尚未结束"
    if task.outcome == "FAILED":
        return "FAILED", "运行失败或没有可交付结果"
    if task.outcome == "PARTIAL":
        return "PARTIAL", "运行部分完成，默认不进入当前导出"
    if task.outcome != "COMPLETED":
        return "UNKNOWN", f"无法识别的运行结论：{task.outcome or '空'}"
    if current_rule is None:
        return "UNKNOWN", "当前没有生效规则，无法判断结果是否仍有效"
    if not task.plan_version:
        return "UNKNOWN", "运行缺少规则版本，无法判断结果是否仍有效"
    if not task.rule_sha256 or not current_rule.sha256:
        return "UNKNOWN", "运行或当前规则缺少哈希，无法判断结果是否仍有效"
    if task.rule_sha256 != current_rule.sha256:
        return "STALE_RULE", f"当前已使用新规则 {current_rule.rule_version}"
    if task.plan_version != current_rule.rule_version:
        return (
            "STALE_RULE",
            f"运行规则版本 {task.plan_version} 与当前规则版本 {current_rule.rule_version} 不一致",
        )
    return "CURRENT", "运行规则与当前规则一致"


def _summary_workbench_node(task: Task) -> str:
    return str(task.input.get("workbench_node_id") or "").strip()


def _summary(
    store: TaskStore,
    task: Task,
    out_root: Path,
    *,
    site_rules: dict[str, SiteRule] | None = None,
    feedback_summaries: dict[str, dict[str, Any]] | None = None,
    workbench_context: tuple[
        WorkbenchTaskDef | None, RuleVersion | None
    ] | None = None,
    result: dict[str, Any] | None = None,
    item_counts: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    if result is None:
        result = _current_task_result(task, out_root)
    if workbench_context is None:
        task_node_id = _summary_workbench_node(task)
        if not task_node_id:
            link = store.get_workbench_run(task.task_id)
            task_node_id = link.node_id if link else ""
        definition = (
            store.get_workbench_task_def(task_node_id) if task_node_id else None
        )
        task_rule = (
            store.get_rule_version(definition.rule_id, definition.rule_version)
            if definition is not None and definition.rule_id and definition.rule_version
            else None
        )
    else:
        definition, task_rule = workbench_context
    site_key = task.site_key or task.plan_id
    site_rule = (
        site_rules.get(site_key)
        if site_rules is not None
        else store.get_site_rule(site_key)
    )
    if task_rule is not None:
        active_version = task_rule.rule_version
        active_sha256 = task_rule.sha256
    else:
        active_version = site_rule.rule_version if site_rule else None
        active_sha256 = site_rule.sha256 if site_rule else None
    if task_rule is not None:
        stale = (
            task.rule_sha256 != task_rule.sha256
            if task.rule_sha256
            else task.plan_version != task_rule.rule_version
        )
    elif site_rule is None:
        stale = None
    elif task.rule_sha256:
        stale = task.rule_sha256 != site_rule.sha256
    elif task.plan_version != site_rule.rule_version:
        stale = True
    else:
        stale = None
    if feedback_summaries is None:
        feedback, _ = store.list_feedback(task_id=task.task_id, limit=50)
        open_feedback = [
            item
            for item in feedback
            if item.status not in {"RESOLVED", "WONTFIX"}
        ]
        latest_feedback = feedback[0] if feedback else None
        feedback_payload = {
            "open": len(open_feedback),
            "latest_id": latest_feedback.feedback_id if latest_feedback else None,
            "latest_status": latest_feedback.status if latest_feedback else None,
        }
    else:
        feedback_payload = feedback_summaries.get(task.task_id) or {
            "open": 0,
            "latest_id": None,
            "latest_status": None,
        }
    counts = _counts(store, task, result, item_counts=item_counts)
    continuation = _workbench_run_can_continue(
        store,
        task,
        result,
        definition_mode=(
            definition.collection_mode if definition is not None else None
        ),
        item_counts=item_counts,
    )
    result_validity, result_validity_reason = _result_validity(
        task, task_rule or site_rule
    )
    return {
        "task_id": task.task_id,
        "task_type": task.task_type,
        "plan_id": task.plan_id,
        "plan_version": task.plan_version,
        "site_key": task.site_key or task.plan_id,
        "domain_key": task.domain_key,
        "market": task.market,
        "state": task.state,
        "outcome": task.outcome,
        "stop_reason": task.stop_reason,
        "stop_detail": _workbench_stop_detail(task, counts, result),
        "stop_detail_code": result.get("stop_detail_code"),
        "stop_evidence": result.get("stop_evidence") or None,
        "language_check": result.get("language_check") or None,
        "can_continue": continuation["can_continue"],
        "continue_hint": continuation["continue_hint"],
        "cross_mode": continuation["cross_mode"],
        **_task_recovery_payload(task, result),
        "limits": dict(task.limits),
        "counts": counts,
        "coverage": result.get("coverage") or {"status": "UNKNOWN"},
        "quality_exceptions": (
            normalize_quality_exception_statuses(result).get("quality_exceptions") or []
        ),
        "content_audit": result.get("content_audit") or {},
        "rule": {
            "rule_id": task.plan_id,
            "rule_version": task.plan_version,
            "sha256": task.rule_sha256,
            "package_sha256": task.rule_package_sha256,
            "active_version": active_version,
            "active_sha256": active_sha256,
            "stale": stale,
        },
        "result_validity": result_validity,
        "result_validity_reason": result_validity_reason,
        "result_exportable": result_validity == "CURRENT",
        "feedback": feedback_payload,
        "cleanup": {
            "details_cleared_at": task.details_cleared_at,
            "results_cleared_at": task.results_cleared_at,
            "cleared_components": task.cleared_components,
        },
        "archived_at": task.archived_at,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "started_at": task.started_at,
        "finished_at": task.finished_at,
    }


def _task_workbench_context(
    store: TaskStore, task: Task
) -> dict[str, Any] | None:
    run = next(
        (
            item
            for item in store.list_workbench_task_runs()
            if item.task_id == task.task_id
        ),
        None,
    )
    node_id = run.node_id if run is not None else str(
        task.input.get("workbench_node_id") or ""
    ).strip()
    if not node_id:
        return None
    node = store.get_workbench_node(node_id)
    definition = store.get_workbench_task_def(node_id)
    if node is None or definition is None:
        return None
    runs = [item for item in store.list_workbench_task_runs() if item.node_id == node_id]
    latest_task: Task | None = None
    for item in sorted(runs, key=lambda entry: entry.created_at):
        candidate = store.get_task(item.task_id)
        if candidate is not None:
            latest_task = candidate
    active_run = (
        latest_task
        if latest_task is not None and latest_task.state not in TERMINAL_TASK_STATES
        else None
    )
    blocked_reason: str | None = None
    if task.state not in TERMINAL_TASK_STATES:
        blocked_reason = "当前运行尚未结束，结束后才能新建运行。"
    elif active_run is not None and active_run.task_id != task.task_id:
        blocked_reason = f"该任务定义已有运行在运行中：{active_run.task_id}"
    elif not definition.rule_version or not definition.rule_path:
        blocked_reason = "任务尚未绑定规则；请先在工作台完成接入。"
    else:
        version = store.get_rule_version(
            definition.rule_id, definition.rule_version
        )
        if version is not None and version.status in {"rejected", "retired"}:
            blocked_reason = (
                f"任务规则状态为 {version.status}；请先切换任务规则版本。"
            )
    return {
        "node_id": node.node_id,
        "name": node.name,
        "definition": {
            "input_url": definition.input_url,
            "site_key": definition.site_key,
            "task_type": definition.task_type,
            "collection_mode": definition.collection_mode,
            "rule_id": definition.rule_id,
            "rule_version": definition.rule_version,
            "limits": definition.limits,
        },
        "active_run": (
            {"task_id": active_run.task_id, "state": active_run.state}
            if active_run is not None
            else None
        ),
        "can_start": blocked_reason is None,
        "blocked_reason": blocked_reason,
        "sample_url": task.input.get("sample_url") or None,
    }


def _task_sort_value(item: dict[str, Any], key: str) -> Any:
    if key == "task":
        return str(item.get("site_key") or item.get("plan_id") or "").lower()
    if key == "state":
        return str(item.get("state") or "")
    if key == "results":
        counts = item.get("counts") or {}
        return (
            int(counts.get("valid_products") or 0),
            int(counts.get("discovered_urls") or 0),
        )
    if key == "coverage":
        coverage = item.get("coverage") or {}
        return str(coverage.get("status") or "")
    if key == "quality":
        return len(item.get("quality_exceptions") or [])
    if key == "updated":
        return str(item.get("updated_at") or "")
    return ""


def _workbench_host_key(value: str) -> str:
    return normalize_domain(value).removeprefix("www.")


def _is_sample_task(task: Task | None) -> bool:
    return bool(task and task.input.get("sample_url"))


def _task_run_scope(task: Task) -> str:
    explicit = str(task.input.get("run_scope") or "")
    if explicit in {"full", "targeted", "sample"}:
        return explicit
    if task.input.get("sample_url"):
        return "sample"
    if task.input.get("seed_urls") or task.input.get("discover") is False:
        return "targeted"
    return "full"


def _is_formal_full_completed(task: Task) -> bool:
    # A full-scope run that finished with PARTIAL is still the best complete
    # snapshot we have; the UI marks it as partial instead of hiding it.
    return bool(
        _task_run_scope(task) == "full"
        and task.input.get("collection_mode") == "formal"
        and task.state == "FINISHED"
        and task.outcome in {"COMPLETED", "PARTIAL"}
    )


def _task_count(task: Task, key: str) -> int:
    counts = task.counters if isinstance(task.counters, dict) else {}
    output = task.output if isinstance(task.output, dict) else {}
    output_counts = output.get("counts") if isinstance(output.get("counts"), dict) else {}
    return int(counts.get(key) or output_counts.get(key) or 0)


def _task_data_summary(task: Task | None) -> dict[str, Any] | None:
    if task is None:
        return None
    return {
        "task_id": task.task_id,
        "state": task.state,
        "outcome": task.outcome,
        "run_scope": _task_run_scope(task),
        "collection_mode": task.input.get("collection_mode"),
        "rule_version": task.plan_version,
        "created_at": task.created_at,
        "finished_at": task.finished_at,
        "counts": {
            "valid_products": _task_count(task, "valid_products"),
            "failed_products": _task_count(task, "failed_products"),
        },
    }


def _task_data_selection(
    definition: WorkbenchTaskDef,
    tasks: list[Task],
    *,
    active_sha: str | None,
) -> tuple[str, Task | None, Task | None]:
    reset_at = definition.dataset_reset_at
    active_version = definition.rule_version or None

    def after_reset(task: Task) -> bool:
        return not reset_at or (task.created_at or "") > reset_at

    def newest_first(items: list[Task]) -> list[Task]:
        return sorted(
            items,
            key=lambda item: (
                item.finished_at or item.created_at or "",
                item.task_id,
            ),
            reverse=True,
        )

    completed = newest_first(
        [
            task
            for task in tasks
            if _is_formal_full_completed(task) and after_reset(task)
        ]
    )
    current = next(
        (
            task
            for task in completed
            if active_version
            and task.plan_version == active_version
            and (active_sha is None or task.rule_sha256 == active_sha)
        ),
        None,
    )
    stale = next((task for task in completed if task is not current), None)
    latest_partial = max(
        (
            task
            for task in tasks
            if _task_run_scope(task) == "full"
            and task.input.get("collection_mode") == "formal"
            and after_reset(task)
            and task.state in {"FINISHED", "CANCELLED"}
            and not _is_formal_full_completed(task)
        ),
        key=lambda task: (task.finished_at or task.created_at or "", task.task_id),
        default=None,
    )

    if current is not None:
        validity = "CURRENT" if current.outcome == "COMPLETED" else "PARTIAL"
        return validity, current, latest_partial
    if stale is not None:
        return "STALE_RULE", stale, latest_partial
    return "PARTIAL" if latest_partial else "EMPTY", None, latest_partial


def _task_data_payload(
    definition: WorkbenchTaskDef,
    tasks: list[Task],
    *,
    active_sha: str | None,
) -> dict[str, Any]:
    validity, data_run, latest_partial = _task_data_selection(
        definition, tasks, active_sha=active_sha
    )
    reset_at = definition.dataset_reset_at

    def after_reset(task: Task) -> bool:
        return not reset_at or (task.created_at or "") > reset_at

    def newest_first(items: list[Task]) -> list[Task]:
        return sorted(
            items,
            key=lambda item: (item.finished_at or item.created_at or "", item.task_id),
            reverse=True,
        )

    def latest_with_scope(scope: str) -> Task | None:
        candidates = [
            task
            for task in tasks
            if _task_run_scope(task) == scope and after_reset(task)
        ]
        return newest_first(candidates)[0] if candidates else None

    return {
        "validity": validity,
        "current": _task_data_summary(data_run),
        "latest_run": _task_data_summary(latest_partial),
        "export_run_id": (
            data_run.task_id
            if validity in {"CURRENT", "PARTIAL"} and data_run is not None
            else None
        ),
        "stale_export_run_id": (
            data_run.task_id if validity == "STALE_RULE" and data_run is not None else None
        ),
        "exportable": data_run is not None,
        "reset_at": reset_at,
        "auxiliary": {
            "trial": _task_data_summary(
                next(
                    (
                        task
                        for task in newest_first(tasks)
                        if _task_run_scope(task) == "full"
                        and task.input.get("collection_mode") == "sample"
                        and after_reset(task)
                    ),
                    None,
                )
            ),
            "targeted": _task_data_summary(latest_with_scope("targeted")),
            "sample": _task_data_summary(latest_with_scope("sample")),
        },
    }


def _workbench_run_kind(task: Task | None) -> str | None:
    if task is None:
        return None
    if _is_sample_task(task):
        return "sample"
    if task.input.get("feedback_id"):
        return "rerun"
    return "production"


def _workbench_site_rule_for_definition(
    site_rules: list[SiteRule], definition: WorkbenchTaskDef | None
) -> SiteRule | None:
    if definition is None:
        return None
    exact = next(
        (rule for rule in site_rules if rule.site_key == definition.site_key),
        None,
    )
    if exact is not None:
        return exact
    domain = _workbench_host_key(definition.input_url or definition.domain)
    for rule in site_rules:
        if _workbench_host_key(rule.site_key.split("--", 1)[0]) == domain:
            return rule
    return None


def _workbench_definition_payload(definition: WorkbenchTaskDef | None) -> dict[str, Any] | None:
    if definition is None:
        return None
    return {
        "input_url": definition.input_url,
        "domain": definition.domain,
        "site_key": definition.site_key,
        "country": definition.country,
        "language": definition.language,
        "market": definition.market,
        "category": definition.category,
        "task_type": definition.task_type,
        "collection_mode": definition.collection_mode,
        "browser_assist": definition.browser_assist,
        "rule_id": definition.rule_id,
        "rule_version": definition.rule_version,
        "dataset_reset_at": definition.dataset_reset_at,
        "limits": definition.limits,
        "proxy": definition.proxy,
        "note": definition.note,
    }


def _workbench_url_lock_reason(
    definition: WorkbenchTaskDef, builds: list[BuildRecord]
) -> str:
    """Explain why a task URL can no longer be edited.

    URL edits are only safe before any rule is written: a rule or a successful
    candidate targets the old site identity, and an active build is still
    reading the old entry URL. ``builds`` is scoped to the current site key so
    historical builds from an old URL do not lock the new entry.
    """
    if definition.rule_version:
        return "任务已生成规则，URL 已锁定；如需换站点请新建任务。"
    if any(build.state in ACTIVE_BUILD_STATES for build in builds):
        return "构建进行中，结束后可修改 URL。"
    if any(
        build.state == "FINISHED" and build.outcome == "succeeded"
        for build in builds
    ):
        return "已生成候选规则，URL 已锁定；如需换站点请新建任务。"
    return ""


_RUN_DISCOVERY_DETAIL_MARKERS = (
    "max_sitemaps",
    "max_navigation",
    "max_pages",
    "max_depth",
    "max_batches",
    "max_requests",
    "max_products",
    "max_urls",
)

LIMIT_KEYS = (
    "max_urls",
    "max_products",
    "max_seconds",
    "max_attempts",
    "max_navigation",
    "max_sitemaps",
)


def _workbench_stop_detail(
    task: Task, counts: dict[str, int], result: dict[str, Any]
) -> str | None:
    detail = result.get("stop_detail")
    if task.state not in {"FINISHED", "CANCELLED"}:
        return None
    if task.stop_reason != "BUDGET_EXHAUSTED":
        return str(detail) if detail else None
    generic = {
        "task budget exhausted",
        "formal collection reached its product limit",
    }
    if detail and detail not in generic:
        return str(detail)
    if task.task_type == "discovery":
        limit = task.limits.get("max_urls")
        processed = (
            int(counts.get("valid_urls") or 0)
            + int(counts.get("excluded_urls") or 0)
            + int(counts.get("failed_urls") or 0)
        )
        label = "URL 数"
    else:
        limit = task.limits.get("max_products")
        processed = int(counts.get("processed_products") or 0)
        label = "商品数"
    if limit is not None and processed >= int(limit):
        return f"{label}达到入队时的上限 {int(limit)}"
    max_seconds = task.limits.get("max_seconds")
    if max_seconds is not None:
        seconds = int(max_seconds)
        hours = seconds / 3600
        suffix = f"（{hours:g} 小时）" if hours >= 1 else ""
        return f"任务时长达到入队时的上限 {seconds} 秒{suffix}"
    return str(detail) if detail else None


def _current_task_result(task: Task, root: Path) -> dict[str, Any]:
    if task.state not in TERMINAL_TASK_STATES or task.output.get("recovery_export_pending"):
        return {}
    return _load_result(root, task.task_id)


def _task_recovery_payload(task: Task, result: dict[str, Any]) -> dict[str, Any]:
    if task.state in {"RUNNING", "PAUSING", "CANCELLING"} and (
        task.lease_expires_at is None or task.lease_expires_at <= time.time()
    ):
        recovery = "WAITING_FOR_WORKER"
    elif task.output.get("recovery_export_pending"):
        recovery = "EXPORT_PENDING"
    elif (result.get("recovery") or {}).get("missing_product_records"):
        recovery = "RESULT_INCOMPLETE"
    elif task.output.get("recovered_at"):
        recovery = "RECOVERED"
    else:
        recovery = None
    return {"recovery_state": recovery, "recovered_at": task.output.get("recovered_at")}


def _workbench_run_can_continue(
    store: TaskStore,
    task: Task,
    result: dict[str, Any],
    *,
    definition_mode: str | None = None,
    item_counts: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any]:
    blocking_components = [
        component
        for component in ("process.products", "process.progress")
        if component in task.cleared_components
    ]
    eligible = (
        task.state == "FINISHED"
        and task.stop_reason == "BUDGET_EXHAUSTED"
        and task.archived_at is None
        and not task.input.get("cloned_from")
        and task.details_cleared_at is None
        and task.results_cleared_at is None
        and not blocking_components
    )
    stop_detail = str(result.get("stop_detail") or "")
    discovery_limit = str(task.counters.get("discovery_limit") or "")
    discovery_truncated = bool(discovery_limit) or any(
        marker in stop_detail for marker in _RUN_DISCOVERY_DETAIL_MARKERS
    )
    cloned_snapshot = bool(task.input.get("cloned_from"))
    run_mode = str(task.input.get("collection_mode") or "")
    cross_mode = bool(definition_mode and run_mode and definition_mode != run_mode)
    if cross_mode:
        if definition_mode == "formal":
            hint = (
                "任务已切换为正式采集；当前运行仍是试采，不能跨模式续采；"
                "请新建正式运行。"
            )
        elif definition_mode == "sample":
            hint = (
                "任务已切换为试采；当前运行仍是正式采集，不能跨模式续采；"
                "请新建试采运行。"
            )
        else:
            hint = "运行模式与任务当前模式不一致，不能跨模式续采；请新建运行。"
        return {
            "can_continue": False,
            "continue_hint": hint,
            "cross_mode": True,
            "reset_discovery": discovery_truncated,
            "pending_products": 0,
            "pending_navigation": 0,
            "discovery_truncated": discovery_truncated,
        }
    if not eligible:
        # Most recent runs are not eligible. Avoid two per-task item-count
        # queries just to prove that a completed or active run cannot continue.
        if task.details_cleared_at is not None:
            hint = "过程数据已清理，不能续采；如需继续采集，请再次采集。"
        elif task.results_cleared_at is not None:
            hint = "采集结果已清理，不能续采；如需继续采集，请再次采集。"
        elif blocking_components:
            hint = "商品流或进度数据已清理，不能续采；如需继续采集，请再次采集。"
        elif cloned_snapshot:
            hint = "这是克隆的数据快照，不能续采；请从克隆任务定义启动新运行。"
        else:
            hint = None
        return {
            "can_continue": False,
            "continue_hint": hint,
            "cross_mode": False,
            "reset_discovery": discovery_truncated,
            "pending_products": 0,
            "pending_navigation": 0,
            "discovery_truncated": discovery_truncated,
        }
    if item_counts is None:
        products = store.item_counts(task.task_id, "product")
        navigation = store.item_counts(task.task_id, "navigation")
    else:
        products = item_counts.get("product", {})
        navigation = item_counts.get("navigation", {})
    pending_products = products.get("PENDING", 0) + products.get("IN_FLIGHT", 0)
    pending_navigation = navigation.get("PENDING", 0) + navigation.get(
        "IN_FLIGHT", 0
    )
    can_continue = pending_products + pending_navigation > 0 or discovery_truncated
    hints: list[str] = []
    if pending_products:
        valid = int((result.get("counts") or {}).get("valid_products") or 0)
        if not valid:
            valid = products.get("DONE", 0)
        hints.append(
            f"剩余 {pending_products} 个待采商品；续采会保留已采 {valid} 条结果。"
        )
    if pending_navigation:
        hints.append(f"剩余 {pending_navigation} 个导航／发现项。")
    if discovery_truncated:
        detail = stop_detail or discovery_limit or "发现上限"
        hints.append(
            f"发现被「{detail}」截断；续采会重置发现项并重新请求入口、分类或 sitemap。"
        )
    return {
        "can_continue": can_continue,
        "continue_hint": " ".join(hints) or None,
        "cross_mode": False,
        "reset_discovery": discovery_truncated,
        "pending_products": pending_products,
        "pending_navigation": pending_navigation,
        "discovery_truncated": discovery_truncated,
    }


def _workbench_run_rule(task: Task) -> RulePackage | None:
    if not task.rule_path:
        return None
    try:
        return load_rule(task.rule_path)
    except (OSError, RuleError):
        return None


def _workbench_run_rule_limits(
    task: Task,
    rule: RulePackage | None = None,
) -> dict[str, int]:
    rule = rule if rule is not None else _workbench_run_rule(task)
    if rule is None:
        return {}
    discovery_limits = rule.discovery.get("limits", {}) or {}
    sitemap_limits = [
        int(source.get("max_sitemaps", discovery_limits.get("max_sitemaps", 50)))
        for source in rule.sources
        if source.get("type") == "sitemap"
    ]
    return {
        "max_navigation": int(
            discovery_limits.get("max_navigation", 100) or 100
        ),
        "max_sitemaps": int(
            min(sitemap_limits)
            if sitemap_limits
            else discovery_limits.get("max_sitemaps", 50) or 50
        ),
    }


def _workbench_run_config_payload(
    store: TaskStore,
    root: Path,
    task: Task,
    *,
    default_per_domain_rps: float = 1.0,
) -> dict[str, Any]:
    result = _load_result(root, task.task_id)
    counts = _counts(store, task, result)
    raw_limits = dict(task.limits)
    raw_concurrency = raw_limits.get("concurrency")
    if isinstance(raw_concurrency, dict):
        product_concurrency = raw_concurrency.get(
            "product", raw_concurrency.get("navigation")
        )
    else:
        product_concurrency = raw_concurrency
    rate_policy = dict(task.input.get("rate_policy") or {})
    rule = _workbench_run_rule(task)
    rule_limits = (
        {}
        if task.input.get("collection_mode") == "formal"
        else _workbench_run_rule_limits(task, rule)
    )
    raw_max_navigation = raw_limits.get("max_navigation")
    raw_max_sitemaps = raw_limits.get("max_sitemaps")
    raw_delay = raw_limits.get("fetch_delay_ms")
    if raw_delay is None:
        raw_delay = rate_policy.get("delay_ms")
    limits = {
        "max_urls": raw_limits.get("max_urls"),
        "max_products": raw_limits.get("max_products"),
        "max_seconds": raw_limits.get("max_seconds"),
        "max_attempts": int(raw_limits.get("max_attempts", 2) or 2),
        "max_navigation": (
            int(raw_max_navigation)
            if raw_max_navigation is not None
            else rule_limits.get("max_navigation")
        ),
        "max_sitemaps": (
            int(raw_max_sitemaps) if raw_max_sitemaps is not None else None
        ),
        "concurrency": (
            int(product_concurrency)
            if product_concurrency is not None
            else rate_policy.get("concurrency")
        ),
        "per_domain_rps": rate_policy.get("per_domain_rps"),
        "delay_ms": int(raw_delay or 0),
    }
    run = next(
        (
            item
            for item in store.list_workbench_task_runs()
            if item.task_id == task.task_id
        ),
        None,
    )
    definition = store.get_workbench_task_def(run.node_id) if run else None
    node = store.get_workbench_node(run.node_id) if run else None
    site_policy = load_policies(store).get(
        normalize_domain(task.domain_key or task.site_key or ""), {}
    )
    default_rate = effective_policy(
        {
            **default_rate_overrides(load_collection_policy(store)),
            **site_policy,
        },
        default_rps=default_per_domain_rps,
        rule_fetch=dict(rule.fetch) if rule is not None else None,
    )
    can_continue = _workbench_run_can_continue(
        store,
        task,
        result,
        definition_mode=(
            definition.collection_mode if definition is not None else None
        ),
    )
    return {
        "task_id": task.task_id,
        "task_type": task.task_type,
        "collection_mode": (
            task.input.get("collection_mode")
            or (definition.collection_mode if definition is not None else None)
        ),
        "state": task.state,
        "outcome": task.outcome,
        "stop_reason": task.stop_reason,
        "stop_detail": _workbench_stop_detail(task, counts, result),
        "stop_detail_code": result.get("stop_detail_code"),
        "stop_evidence": result.get("stop_evidence") or None,
        "language_check": result.get("language_check") or None,
        "counts": counts,
        "limits": limits,
        "proxy": str(task.input.get("proxy") or "").strip() or None,
        "definition": (
            {
                "node_id": definition.node_id,
                "name": node.name if node else definition.site_key,
                "collection_mode": definition.collection_mode,
                "limits": definition.limits,
            }
            if definition is not None
            else None
        ),
        "rule_limits": rule_limits,
        "site_rate_policy": site_policy or None,
        "rate_defaults": {
            "concurrency": int(default_rate["concurrency"]),
            "per_domain_rps": round(float(default_rate["per_domain_rps"]), 3),
            "delay_ms": int(default_rate["delay_ms"]),
        },
        **can_continue,
    }


def _workbench_task_brief(
    store: TaskStore,
    task: Task | None,
    root: Path,
    *,
    definition_mode: str | None = None,
    result: dict[str, Any] | None = None,
    item_counts: dict[str, dict[str, int]] | None = None,
) -> dict[str, Any] | None:
    if task is None:
        return None
    if result is None:
        result = _current_task_result(task, root)
    continuation = _workbench_run_can_continue(
        store,
        task,
        result,
        definition_mode=definition_mode,
        item_counts=item_counts,
    )
    return {
        "task_id": task.task_id,
        "state": task.state,
        "outcome": task.outcome,
        "stop_reason": task.stop_reason,
        "stop_detail_code": result.get("stop_detail_code"),
        "can_continue": continuation["can_continue"],
        "continue_hint": continuation["continue_hint"],
        "cross_mode": continuation["cross_mode"],
        "collection_mode": task.input.get("collection_mode"),
        **_task_recovery_payload(task, result),
        # Tree status and progress need the same counters as the recent list.
        # Task counters can be sparse (for example only run_seconds) while the
        # item table still has the processed/total split, so merge the shared
        # read model over the raw counters instead of replacing them.
        "counts": {
            **(task.counters or {}),
            **_counts(store, task, result, item_counts=item_counts),
        },
        "started_at": task.started_at,
        "updated_at": task.updated_at,
        "sample_url": task.input.get("sample_url"),
        "sample_baseline_task_id": task.input.get("sample_baseline_task_id"),
    }


def _workbench_path(
    node: WorkbenchNode | None, nodes_by_id: dict[str, WorkbenchNode]
) -> str | None:
    if node is None:
        return None
    parts: list[str] = []
    parent_id = node.parent_id
    seen: set[str] = set()
    while parent_id and parent_id not in seen:
        seen.add(parent_id)
        parent = nodes_by_id.get(parent_id)
        if parent is None:
            break
        parts.append(parent.name)
        parent_id = parent.parent_id
    return " / ".join(reversed(parts)) if parts else None


def _build_list_summary(
    store: TaskStore,
    build_manager: BuildManager | None,
    record: BuildRecord,
) -> dict[str, Any]:
    """Return list fields for one build without loading events or trace data."""
    if build_manager is not None:
        summary = getattr(build_manager, "summary", None)
        if callable(summary):
            try:
                return summary(record.build_id)
            except KeyError:
                pass
    origin_node = (
        store.get_workbench_node(record.origin_task_id)
        if record.origin_task_id
        else None
    )
    validation = record.validation if isinstance(record.validation, dict) else {}
    validation_status = str(validation.get("status") or "").strip()
    queue_position: int | None = None
    if record.state == "QUEUED":
        queued = store.list_builds(states={"QUEUED"}, limit=500, oldest_first=True)
        for index, item in enumerate(queued, 1):
            if item.build_id == record.build_id:
                queue_position = index
                break
    return {
        "build_id": record.build_id,
        "site_key": record.site_key,
        "origin_task_id": record.origin_task_id,
        "origin_task": (
            {"node_id": origin_node.node_id, "name": origin_node.name}
            if origin_node is not None
            else None
        ),
        "state": record.state,
        "outcome": record.outcome,
        "queue_position": queue_position,
        "mode": record.mode,
        "session_id": record.session_id,
        "workspace": record.workspace,
        "reasoning_capture_enabled": bool(
            getattr(build_manager, "reasoning_capture_enabled", False)
        ),
        "error": record.error,
        "rule": (
            {
                "rule_id": record.rule_id,
                "rule_version": record.rule_version,
                "path": record.rule_path,
            }
            if record.rule_id
            else None
        ),
        "source_rule": (
            {
                "rule_version": record.source_rule_version,
                "sha256": record.source_rule_sha256,
            }
            if record.source_rule_version
            else None
        ),
        "candidate_rule": (
            {
                "rule_version": record.target_rule_version,
                "sha256": record.target_rule_sha256,
            }
            if record.target_rule_version
            else None
        ),
        "validation": (
            {"status": validation_status} if validation_status else None
        ),
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "started_at": record.started_at,
        "finished_at": record.finished_at,
    }


def _workbench_state_payload(
    store: TaskStore, build_manager: BuildManager | None, *, node_id: str | None = None
) -> dict[str, Any]:
    """Return task-node live state without the tree structure or definitions."""
    def run_state(row: sqlite3.Row, kind: str) -> dict[str, Any] | None:
        task_id = row[f"{kind}_id"]
        if task_id is None:
            return None
        return {
            "task_id": task_id,
            "state": row[f"{kind}_state"],
            "outcome": row[f"{kind}_outcome"],
            "updated_at": row[f"{kind}_updated_at"],
        }

    items: list[dict[str, Any]] = []
    latest = ""
    display_status = getattr(build_manager, "display_status", None)
    for row in store.workbench_live_rows(node_id):
        build_state: dict[str, Any] | None = None
        if row["build_id"] is not None:
            state, outcome = row["build_state"], row["build_outcome"]
            if callable(display_status):
                state, outcome = display_status(BuildRecord(
                    build_id=row["build_id"],
                    site_key=row["site_key"],
                    origin_task_id=row["node_id"],
                    state=state,
                    outcome=outcome,
                    updated_at=row["build_updated_at"],
                ))
            build_state = {
                "build_id": row["build_id"],
                "state": state,
                "outcome": outcome,
                "updated_at": row["build_updated_at"],
            }
        items.append(
            {
                "node_id": row["node_id"],
                "parent_id": row["parent_id"],
                "current_run": run_state(row, "production"),
                "latest_sample_run": run_state(row, "sample"),
                "build": build_state,
            }
        )
        for value in (
            row["node_updated_at"],
            row["production_updated_at"],
            row["sample_updated_at"],
            row["build_updated_at"],
        ):
            if value and value > latest:
                latest = value
    return {"revision": f"{latest}:{len(items)}", "nodes": items}


def _task_pending_update(
    store: TaskStore, definition: WorkbenchTaskDef
) -> bool:
    """Return whether a validated task rule update is waiting to be applied."""
    return store.workbench_rule_facts(definition.node_id).get(
        definition.node_id, (None, False)
    )[1]


def _workbench_read_run_metrics(
    store: TaskStore, root: Path, tasks: list[Task]
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, dict[str, int]]]]:
    results = {task.task_id: _current_task_result(task, root) for task in tasks}
    count_ids = [
        task.task_id
        for task in tasks
        if not isinstance(results[task.task_id].get("counts"), dict)
        or not results[task.task_id]["counts"]
        or task.stop_reason == "BUDGET_EXHAUSTED"
    ]
    return results, store.item_counts_by_task(count_ids) if count_ids else {}


def _workbench_tree_payload(store: TaskStore, root: Path) -> dict[str, Any]:
    sampled_at_ms = time.time_ns() // 1_000_000
    nodes = store.list_workbench_nodes()
    nodes_by_id = {node.node_id: node for node in nodes}
    definitions = {item.node_id: item for item in store.list_workbench_task_defs()}
    rule_facts = store.workbench_rule_facts()
    builds_by_node: dict[str, list[BuildRecord]] = {}
    for build in store.list_workbench_tree_builds():
        if build.origin_task_id:
            builds_by_node.setdefault(build.origin_task_id, []).append(build)
    production_by_node: dict[str, Task] = {}
    sample_by_node: dict[str, Task] = {}
    tasks_by_node: dict[str, list[Task]] = {}
    run_count_by_node: dict[str, int] = {}
    running_count_by_node: dict[str, int] = {}
    for node_id, task, total, active in store.list_workbench_tree_runs():
        tasks_by_node.setdefault(node_id, []).append(task)
        run_count_by_node[node_id] = total
        running_count_by_node[node_id] = active
        if _is_sample_task(task):
            sample_by_node[node_id] = task
        else:
            production_by_node[node_id] = task

    results, item_counts = _workbench_read_run_metrics(
        store, root, [*production_by_node.values(), *sample_by_node.values()]
    )

    task_counts = {node.node_id: 0 for node in nodes if node.node_type == "group"}
    running_counts = {node.node_id: 0 for node in nodes if node.node_type == "group"}
    for node in nodes:
        if node.node_type != "task":
            continue
        task = production_by_node.get(node.node_id)
        parent_id = node.parent_id
        seen: set[str] = set()
        while parent_id and parent_id not in seen:
            seen.add(parent_id)
            if parent_id in task_counts:
                task_counts[parent_id] += 1
                if task is not None and task.state == "RUNNING":
                    running_counts[parent_id] += 1
            parent = nodes_by_id.get(parent_id)
            parent_id = parent.parent_id if parent else None

    items: list[dict[str, Any]] = []
    for node in nodes:
        payload: dict[str, Any] = {
            "node_id": node.node_id,
            "node_type": node.node_type,
            "parent_id": node.parent_id,
            "name": node.name,
            "sort_order": node.sort_order,
            "created_at": node.created_at,
            "updated_at": node.updated_at,
        }
        active_sha, needs_update = rule_facts.get(node.node_id, (None, False))
        if node.node_type == "task":
            definition_for_data = definitions.get(node.node_id)
            validity, data_run, _ = (
                _task_data_selection(
                    definition_for_data,
                    tasks_by_node.get(node.node_id, []),
                    active_sha=active_sha,
                )
                if definition_for_data is not None
                else (None, None, None)
            )
            payload["data_count"] = _task_count(data_run, "valid_products") if data_run else 0
            payload["data_validity"] = validity
        if node.node_type == "group":
            payload["task_count"] = task_counts.get(node.node_id, 0)
            payload["running_count"] = running_counts.get(node.node_id, 0)
        else:
            definition = definitions.get(node.node_id)
            payload["definition"] = _workbench_definition_payload(definition)
            builds = builds_by_node.get(node.node_id, [])
            build = builds[0] if builds else None
            payload["url_lock_reason"] = (
                _workbench_url_lock_reason(definition, builds) if definition is not None else ""
            )
            payload["build"] = (
                {
                    "build_id": build.build_id,
                    "state": build.state,
                    "outcome": build.outcome,
                    "updated_at": build.updated_at,
                    "rule_id": build.rule_id,
                    "rule_version": build.rule_version,
                }
                if build is not None
                else None
            )
            production = production_by_node.get(node.node_id)
            sample = sample_by_node.get(node.node_id)
            active_rule_version = (
                definition.rule_version if definition is not None else None
            )
            payload["active_rule_version"] = active_rule_version
            payload["needs_update"] = needs_update
            payload["result_stale"] = bool(
                active_rule_version
                and production is not None
                and production.plan_version != active_rule_version
            )
            definition_mode = (
                definition.collection_mode if definition is not None else None
            )
            payload["current_run"] = _workbench_task_brief(
                store,
                production,
                root,
                definition_mode=definition_mode,
                result=results[production.task_id] if production else None,
                item_counts=item_counts.get(production.task_id, {}) if production else None,
            )
            payload["latest_sample_run"] = _workbench_task_brief(
                store,
                sample,
                root,
                definition_mode=definition_mode,
                result=results[sample.task_id] if sample else None,
                item_counts=item_counts.get(sample.task_id, {}) if sample else None,
            )
            payload["run_count"] = run_count_by_node.get(node.node_id, 0)
            payload["running_count"] = running_count_by_node.get(
                node.node_id, 0
            )
            payload["path"] = _workbench_path(node, nodes_by_id)
        items.append(payload)
    return {"nodes": items, "progress_sampled_at_ms": sampled_at_ms}


def _workbench_progress_payload(
    store: TaskStore, root: Path, task_ids: list[str]
) -> dict[str, Any]:
    sampled_at_ms = time.time_ns() // 1_000_000
    tasks = store.workbench_active_tasks(task_ids)
    results, item_counts = _workbench_read_run_metrics(store, root, tasks)
    keys = ("processed_products", "product_candidates", "discovered_urls",
            "valid_products", "failed_products")
    items = []
    for task in tasks:
        counts = _counts(store, task, results[task.task_id],
                         item_counts=item_counts.get(task.task_id, {}))
        items.append({
            "task_id": task.task_id,
            "updated_at": task.updated_at,
            "state": task.state,
            "counts": {
                key: value for key in keys
                if isinstance(value := counts.get(key, task.counters.get(key)), int)
            },
        })
    return {"sampled_at_ms": sampled_at_ms, "items": items}


def _workbench_task_run_payload(
    store: TaskStore,
    root: Path,
    task: Task,
    *,
    site_rules: dict[str, SiteRule],
    delivery_task_id: str | None,
) -> dict[str, Any]:
    summary = _summary(
        store,
        task,
        root,
        site_rules=site_rules,
        feedback_summaries={},
    )
    return {
        "task_id": task.task_id,
        "run_kind": _workbench_run_kind(task) or "production",
        "run_scope": _task_run_scope(task),
        "state": task.state,
        "outcome": task.outcome,
        "stop_reason": task.stop_reason,
        "stop_detail": summary.get("stop_detail"),
        "counts": summary.get("counts") or {},
        "rule_id": task.plan_id,
        "rule_version": task.plan_version,
        "collection_mode": task.input.get("collection_mode"),
        "result_validity": summary.get("result_validity"),
        "result_validity_reason": summary.get("result_validity_reason"),
        "started_at": task.started_at,
        "finished_at": task.finished_at,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "can_continue": summary.get("can_continue"),
        "continue_hint": summary.get("continue_hint"),
        "cross_mode": summary.get("cross_mode"),
        "is_delivery": task.task_id == delivery_task_id,
        "sample_url": task.input.get("sample_url"),
        "sample_baseline_task_id": task.input.get("sample_baseline_task_id"),
        "feedback_id": task.input.get("feedback_id"),
    }


def _workbench_task_detail_payload(
    store: TaskStore,
    root: Path,
    node_id: str,
    *,
    limit: int = 50,
) -> dict[str, Any]:
    node = store.get_workbench_node(node_id)
    definition = store.get_workbench_task_def(node_id)
    if node is None or node.node_type != "task" or definition is None:
        raise KeyError(f"unknown workbench task: {node_id}")
    nodes = store.list_workbench_nodes()
    nodes_by_id = {item.node_id: item for item in nodes}
    site_rules = {item.site_key: item for item in store.list_site_rules()}
    builds = store.list_builds(
        origin_task_id=node_id, site_key=definition.site_key, limit=1
    )
    build = builds[0] if builds else None
    tasks: list[Task] = []
    for run in store.list_workbench_task_runs():
        if run.node_id != node_id:
            continue
        task = store.get_task(run.task_id)
        if task is not None:
            tasks.append(task)
    tasks.sort(
        key=lambda item: (item.started_at or item.created_at, item.task_id),
        reverse=True,
    )
    active_sha, needs_update = store.workbench_rule_facts(node_id).get(
        node_id, (None, False)
    )
    data_payload = _task_data_payload(definition, tasks, active_sha=active_sha)
    data_run_id = (
        str(data_payload["current"]["task_id"])
        if data_payload.get("current")
        else None
    )
    data_run = next(
        (task for task in tasks if task.task_id == data_run_id),
        None,
    )
    delivery_task: Task | None = (
        data_run if data_payload.get("validity") == "CURRENT" else None
    )
    export_source = "latest_production" if delivery_task is not None else None
    delivery_task_id = delivery_task.task_id if delivery_task is not None else None
    production = [task for task in tasks if not _is_sample_task(task)]
    samples = [task for task in tasks if _is_sample_task(task)]
    latest_production = production[0] if production else None
    latest_sample = samples[0] if samples else None

    active_version = definition.rule_version or None
    version = (
        store.get_rule_version(definition.rule_id, definition.rule_version)
        if definition.rule_id and definition.rule_version
        else None
    )
    task_versions, _ = store.list_task_rule_versions(node_id)
    candidate_versions = [
        item.rule_version for item in task_versions if item.status == "candidate"
    ]
    result_stale = data_payload.get("validity") == "STALE_RULE"

    blocked_reason: str | None = None
    needs_onboarding = False
    if not definition.rule_version or not definition.rule_path:
        if build is not None and build.state in ACTIVE_BUILD_STATES:
            blocked_reason = f"接入构建进行中：{build.build_id}"
        elif (
            build is not None
            and build.state == "FINISHED"
            and build.outcome == "succeeded"
        ):
            blocked_reason = "已有候选规则，请先在任务工作台激活。"
        else:
            needs_onboarding = True
    elif version is not None and version.status in {"rejected", "retired"}:
        blocked_reason = (
            f"任务规则状态为 {version.status}；请先更新任务版本。"
        )
    else:
        active_run = next(
            (task for task in tasks if task.state not in TERMINAL_TASK_STATES),
            None,
        )
        if active_run is not None:
            blocked_reason = f"任务已有运行在运行中：{active_run.task_id}"

    def run_payload(task: Task | None) -> dict[str, Any] | None:
        if task is None:
            return None
        return _workbench_task_run_payload(
            store,
            root,
            task,
            site_rules=site_rules,
            delivery_task_id=delivery_task_id,
        )

    return {
        "node": {
            "node_id": node.node_id,
            "name": node.name,
            "parent_id": node.parent_id,
            "path": _workbench_path(node, nodes_by_id),
            "created_at": node.created_at,
            "updated_at": node.updated_at,
        },
        "definition": _workbench_definition_payload(definition),
        "build": (
            {
                "build_id": build.build_id,
                "state": build.state,
                "outcome": build.outcome,
                "updated_at": build.updated_at,
            }
            if build is not None
            else None
        ),
        "rule": {
            "rule_id": definition.rule_id,
            "active_version": active_version,
            "task_version": definition.rule_version or None,
            "task_status": version.status if version is not None else None,
            "candidate_count": len(candidate_versions),
            "needs_update": needs_update,
            "result_stale": result_stale,
        },
        "data": data_payload,
        "actions": {
            "can_start": blocked_reason is None,
            "needs_onboarding": needs_onboarding,
            "blocked_reason": blocked_reason,
            "can_edit": True,
            "export_run_id": delivery_task_id,
            "export_source": export_source,
        },
        "runs": [
            payload
            for task in tasks[:limit]
            if (payload := run_payload(task)) is not None
        ],
        "run_total": len(tasks),
        "production_run_total": len(production),
        "sample_run_total": len(samples),
        "current_run": run_payload(latest_production),
        "current_result_run": run_payload(data_run),
        "latest_production_run": run_payload(latest_production),
        "latest_sample_run": run_payload(latest_sample),
    }


_START_LIMIT_KEYS = ("max_urls", "max_products", "max_seconds")


def _with_sample_defaults(limits: dict[str, Any]) -> dict[str, Any]:
    result = dict(limits)
    for key, value in SAMPLE_COLLECTION_LIMITS.items():
        if result.get(key) is None:
            result[key] = value
    return result


def _normalize_market_value(value: Any) -> str:
    return str(value or "").strip().upper()


def _workbench_effective_limits(
    store: TaskStore,
    definition: WorkbenchTaskDef,
    *,
    sample_entry: str | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    """Resolve the limits a workbench start would use.

    Task values win even when they are ``None`` (unlimited).  Missing keys fall
    back to the mode default so the preview shows what the run will actually
    use instead of only echoing the task row.
    """

    definition_limits = dict(definition.limits or {})
    if sample_entry:
        definition_limits["max_products"] = 1
    policy = load_collection_policy(store)
    if definition.collection_mode == "formal":
        base_limits = formal_collection_limits(policy)
    else:
        base_limits = {"max_urls": 100, "max_products": 20, "max_seconds": 180}
    limits: dict[str, Any] = {}
    sources: dict[str, str] = {}
    for key in _START_LIMIT_KEYS:
        if key in definition_limits:
            limits[key] = definition_limits[key]
            sources[key] = "sample" if sample_entry and key == "max_products" else "task"
        else:
            limits[key] = base_limits[key]
            sources[key] = "default"
    return limits, sources


def _rule_browser_preview(
    package: RulePackage | None, *, assist_allowed: bool
) -> dict[str, Any] | None:
    """Describe the effective browser mode declared by a loaded rule."""
    if package is None:
        return None
    fetch = package.fetch if isinstance(package.fetch, dict) else {}
    engines: set[str] = set()
    default = str(fetch.get("default_engine") or "static").strip().lower()
    if default:
        engines.add("static" if default == "http_json" else default)
    per_url_type = fetch.get("per_url_type")
    if isinstance(per_url_type, dict):
        for value in per_url_type.values():
            if not isinstance(value, dict):
                continue
            engine = str(value.get("engine") or "").strip().lower()
            if engine:
                engines.add("static" if engine == "http_json" else engine)
    if not engines & {"browser", "stealth"}:
        return {
            "required": False,
            "engines": sorted(engines),
            "headless": None,
            "assist_allowed": assist_allowed,
        }
    browser = fetch.get("browser")
    rule_headless = True
    if isinstance(browser, dict) and isinstance(browser.get("headless"), bool):
        rule_headless = browser["headless"]
    if assist_allowed and "stealth" in engines:
        effective_headless = False
    elif not assist_allowed:
        effective_headless = True
    else:
        effective_headless = rule_headless
    return {
        "required": True,
        "engines": sorted(engines),
        "headless": effective_headless,
        "assist_allowed": assist_allowed,
        "rule_headless": rule_headless,
    }


def _rule_requires_headful(package: RulePackage | None) -> bool:
    if package is None:
        return False
    fetch = package.fetch if isinstance(package.fetch, dict) else {}
    browser = fetch.get("browser")
    return isinstance(browser, dict) and browser.get("headless") is False


def _workbench_start_preview_payload(
    store: TaskStore,
    node_id: str,
    *,
    rules_dir: Path | None = None,
    sample_url: str | None = None,
    rule_version: str | None = None,
    proxy_monitor: ProxyMonitor | None = None,
    fallback_proxy: str | None = None,
) -> dict[str, Any]:
    """Describe what ``POST /start`` will do without changing the ledger.

    ``rule_version`` optionally pins the run to one task rule revision without
    moving the task's current rule pointer.
    """

    node = store.get_workbench_node(node_id)
    definition = store.get_workbench_task_def(node_id)
    if node is None or node.node_type != "task" or definition is None:
        raise KeyError(f"unknown workbench task: {node_id}")
    builds = store.list_builds(
        origin_task_id=node_id, site_key=definition.site_key, limit=1
    )
    build = builds[0] if builds else None
    tasks: list[Task] = []
    for run in store.list_workbench_task_runs():
        if run.node_id != node_id:
            continue
        task = store.get_task(run.task_id)
        if task is not None:
            tasks.append(task)
    tasks.sort(
        key=lambda item: (item.started_at or item.created_at, item.task_id),
        reverse=True,
    )
    active_run = next(
        (task for task in tasks if task.state not in TERMINAL_TASK_STATES),
        None,
    )
    current_version = definition.rule_version or None
    requested_version = (rule_version or "").strip() or None
    selected_version = requested_version or current_version
    is_current_rule = bool(selected_version) and selected_version == current_version
    version = (
        store.get_rule_version(definition.rule_id, selected_version)
        if definition.rule_id and selected_version
        else None
    )
    task_versions, _ = store.list_task_rule_versions(node_id)
    candidate_versions = [
        item.rule_version for item in task_versions if item.status == "candidate"
    ]
    active_version = definition.rule_version or None
    needs_update = _task_pending_update(store, definition)
    sample_url = (sample_url or "").strip()
    sample_entry: str | None = None

    blockers: list[dict[str, str]] = []
    warnings: list[dict[str, Any]] = []

    def block(code: str, message: str) -> None:
        blockers.append({"code": code, "message": message})

    package: RulePackage | None = None
    has_rule = bool(
        selected_version
        and definition.rule_id
        and (
            definition.rule_path
            if is_current_rule
            else (version.path if version is not None else "")
        )
    )
    selected_rule_path = (
        definition.rule_path
        if is_current_rule
        else (version.path if version is not None else "")
    )
    if requested_version and not is_current_rule:
        if version is None:
            if definition.rule_id:
                block(
                    "RULE_NOT_FOUND",
                    f"任务没有规则版本 {definition.rule_id}@{requested_version}。",
                )
            else:
                block(
                    "RULE_NOT_FOUND",
                    f"任务还没有规则，无法按版本 {requested_version} 运行。",
                )
        elif version.status not in {"active", "superseded"}:
            block(
                "RULE_STATUS",
                f"规则 {requested_version} 状态为 {version.status}；"
                "只有已生效或已替换的版本可以按版本运行。",
            )
    if not has_rule:
        if not requested_version:
            if build is not None and build.state in ACTIVE_BUILD_STATES:
                block("BUILD_ACTIVE", f"接入构建进行中：{build.build_id}")
            elif (
                build is not None
                and build.state == "FINISHED"
                and build.outcome == "succeeded"
            ):
                block(
                    "BUILD_CANDIDATE_READY",
                    "已有候选规则，请先在任务工作台激活。",
                )
    else:
        if is_current_rule and version is not None and version.status in {
            "rejected",
            "retired",
        }:
            block("RULE_STATUS", f"任务规则状态为 {version.status}；请先更新任务版本。")
        if active_run is not None:
            block("RUN_ACTIVE", f"任务已有运行在运行中：{active_run.task_id}")
        rule_path = (
            (rules_dir / selected_rule_path).resolve()
            if rules_dir and selected_rule_path
            else None
        )
        if rule_path is None or not rule_path.is_file():
            block("INVALID_RULE", "规则包文件缺失，请先修复规则版本。")
        else:
            try:
                package = load_rule(rule_path)
            except (RuleError, ContractError) as exc:
                block("INVALID_RULE", f"规则无法读取：{exc}")
            if package is not None:
                if (
                    package.rule_id != definition.rule_id
                    or package.rule_version != selected_version
                ):
                    block(
                        "RULE_VERSION_MISMATCH",
                        "规则文件为 "
                        f"{package.rule_id}@{package.rule_version}，"
                        f"本次运行绑定 {definition.rule_id}@{selected_version}",
                    )
                else:
                    actual_sha256 = hashlib.sha256(rule_path.read_bytes()).hexdigest()
                    if version is not None and actual_sha256 != version.sha256:
                        block(
                            "RULE_HASH_MISMATCH",
                            "规则文件哈希与账本不一致："
                            f"{definition.rule_id}@{selected_version}",
                        )
                    rule_market = _normalize_market_value(
                        package.site.get("market")
                    )
                    task_market = _normalize_market_value(definition.market)
                    if rule_market and task_market and rule_market != task_market:
                        block(
                            "SITE_MARKET_MISMATCH",
                            f"市场不匹配：规则 {rule_market}，任务 {task_market}",
                        )
        if sample_url:
            parsed_sample = urlsplit(sample_url)
            if (
                parsed_sample.scheme not in {"http", "https"}
                or not parsed_sample.netloc
            ):
                block("INVALID_SAMPLE_URL", "样本 URL 必须是绝对 http(s) 地址。")
            elif package is not None:
                allowed_hosts = {
                    (urlsplit(str(origin)).hostname or "").lower()
                    for origin in package.site.get("allowed_origins") or []
                }
                allowed_hosts.add((definition.domain or "").lower())
                sample_host = (parsed_sample.hostname or "").lower()
                if sample_host not in allowed_hosts:
                    block(
                        "SAMPLE_URL_OUTSIDE_SITE",
                        f"样本站点 {sample_host!r} 不在该任务范围内。",
                    )
                sample_entry = target_entry(sample_url)
                if (
                    not sample_entry
                    or target_entry_mode(package, sample_entry) != "product"
                ):
                    block("SAMPLE_URL_NOT_PRODUCT", "样本 URL 不是规则覆盖的商品页。")

    browser = _rule_browser_preview(
        package, assist_allowed=bool(definition.browser_assist)
    )
    if (
        package is not None
        and _rule_requires_headful(package)
        and not definition.browser_assist
    ):
        block(
            "HEADFUL_FORBIDDEN",
            "规则要求有头浏览器；请先在任务设置中开启“允许有头浏览器”，或改用无头规则。",
        )
    limits, limit_sources = _workbench_effective_limits(
        store, definition, sample_entry=sample_entry
    )
    selected_build = (
        store.get_build(version.source_build_id)
        if version is not None and version.source_build_id
        else None
    )
    selected_validation_status = (
        str(((selected_build.validation or {}) if selected_build else {}).get("status") or "")
        or None
    )
    if has_rule and not is_current_rule:
        warnings.append(
            {
                "code": "HISTORICAL_RULE",
                "message": (
                    f"本次运行使用历史规则 {definition.rule_id}@{selected_version}，"
                    f"不是任务当前规则 {current_version or '未绑定'}；"
                    "结果会标记 STALE_RULE，不会替换任务当前数据。"
                ),
                "requires_ack": True,
            }
        )
    if has_rule and is_current_rule and needs_update:
        warnings.append(
            {
                "code": "STALE_RULE",
                "message": (
                    f"任务已有候选规则 {candidate_versions[0] if candidate_versions else '新版本'}，"
                    f"当前仍绑定 {definition.rule_version}；新结果会标记 STALE_RULE。"
                ),
                "requires_ack": True,
            }
        )
    formal_unlimited = bool(
        has_rule
        and definition.collection_mode == "formal"
        and not sample_url
        and any(limits.get(key) is None for key in _START_LIMIT_KEYS)
    )
    if formal_unlimited:
        unlimited = [
            {"max_urls": "最大 URL", "max_products": "最大商品", "max_seconds": "最大时长"}[
                key
            ]
            for key in _START_LIMIT_KEYS
            if limits.get(key) is None
        ]
        warnings.append(
            {
                "code": "FORMAL_UNLIMITED",
                "message": "正式采集未设置" + "、".join(unlimited) + "上限；可能持续到站点结束。",
                "requires_ack": True,
            }
        )
    if (
        browser is not None
        and browser.get("required")
        and browser.get("headless") is False
    ):
        warnings.append(
            {
                "code": "HEADFUL_BROWSER",
                "message": (
                    "本次运行将使用有头浏览器；需要本机桌面，操作员可在窗口出现时"
                    "协助完成验证。无人值守时仍会等待自动求解或超时失败。"
                ),
                "requires_ack": False,
            }
        )

    proxy_payload: dict[str, Any] | None = None
    effective_proxy = str(definition.proxy or fallback_proxy or "").strip()
    if effective_proxy and proxy_monitor is not None:
        proxy_payload = proxy_monitor.proxy_health(effective_proxy)
        if not proxy_payload.get("ok"):
            blockers.append(
                {
                    "code": "PROXY_UNHEALTHY",
                    "message": proxy_monitor.unhealthy_message(proxy_payload),
                }
            )

    market = definition.market
    language = definition.language
    kind = "onboarding" if not has_rule else "sample" if sample_url else "production"
    return {
        "node_id": node.node_id,
        "name": node.name,
        "kind": kind,
        "definition": _workbench_definition_payload(definition),
        "rule": {
            "rule_id": definition.rule_id,
            "task_version": selected_version,
            "current_version": current_version,
            "active_version": active_version,
            "is_current": is_current_rule,
            "historical": bool(requested_version and not is_current_rule),
            "status": version.status if version is not None else None,
            "validation_status": selected_validation_status,
            "candidate_count": len(candidate_versions),
            "needs_update": needs_update,
            "task_status": version.status if version is not None else None,
        },
        "market": market,
        "language": language,
        "task_type": definition.task_type,
        "collection_mode": definition.collection_mode,
        "browser_assist": bool(definition.browser_assist),
        "browser": browser,
        "limits": {**limits, "max_attempts": (definition.limits or {}).get("max_attempts", 2)},
        "limits_source": limit_sources,
        "scope": {
            "entry_url": definition.input_url,
            "target_entry": sample_entry or target_entry(definition.input_url),
            **limits,
        },
        "warnings": warnings,
        "blockers": blockers,
        "proxy": proxy_payload,
        "can_start": not blockers,
        "requires_confirmation": any(
            warning.get("requires_ack") for warning in warnings
        ),
        "requires_historical_ack": bool(has_rule and not is_current_rule),
        "acknowledge": {
            "stale_rule": bool(has_rule and is_current_rule and needs_update),
            "historical_rule": bool(has_rule and not is_current_rule),
            "unlimited_limits": formal_unlimited,
        },
        "onboarding": (
            {"max_products": 6} if kind == "onboarding" else None
        ),
    }


def _workbench_recent_payload(
    store: TaskStore,
    root: Path,
    *,
    scope: str,
    query: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    nodes_by_id = {node.node_id: node for node in store.list_workbench_nodes()}
    definitions = {item.node_id: item for item in store.list_workbench_task_defs()}
    needle = query.strip().casefold()

    if needle:
        # Keep Python Unicode casefold and directory path matching for search.
        candidates, counts, unassigned_total = store.workbench_recent_page(
            scope, limit=-1, offset=0
        )
        node_by_task = store.workbench_run_nodes([task.task_id for task in candidates])
        matches: list[Task] = []
        for task in candidates:
            node = nodes_by_id.get(node_by_task.get(task.task_id, ""))
            definition = definitions.get(node.node_id) if node else None
            haystack = " ".join(
                filter(
                    None,
                    (
                        task.task_id,
                        task.site_key,
                        task.domain_key,
                        node.name if node else "",
                        definition.domain if definition else "",
                        _workbench_path(node, nodes_by_id),
                    ),
                )
            ).casefold()
            if needle in haystack:
                matches.append(task)
        page = matches[offset : offset + limit]
        total = len(matches)
    else:
        page, counts, unassigned_total = store.workbench_recent_page(
            scope, limit=limit, offset=offset
        )
        node_by_task = store.workbench_run_nodes([task.task_id for task in page])
        total = counts[scope]

    page_task_ids = [task.task_id for task in page]
    context_ids = {
        task.task_id: _summary_workbench_node(task) or node_by_task.get(task.task_id, "")
        for task in page
    }
    active_rules = store.workbench_active_rules(sorted(set(context_ids.values()) - {""}))
    site_rules = {rule.site_key: rule for rule in store.list_site_rules()}
    feedback_by_task = store.feedback_summaries(page_task_ids)
    results, item_counts = _workbench_read_run_metrics(store, root, page)
    items: list[dict[str, Any]] = []
    for task in page:
        node_id = node_by_task.get(task.task_id)
        context_id = context_ids[task.task_id]
        node = nodes_by_id.get(node_id or "")
        definition = definitions.get(node_id or "")
        summary = _summary(
            store,
            task,
            root,
            site_rules=site_rules,
            feedback_summaries=feedback_by_task,
            workbench_context=(definitions.get(context_id), active_rules.get(context_id)),
            result=results[task.task_id],
            item_counts=item_counts.get(task.task_id, {}),
        )
        summary.update(
            {
                "node_id": node_id,
                "path": _workbench_path(node, nodes_by_id),
                "definition_name": node.name if node else None,
                "definition": _workbench_definition_payload(definition),
                "dismissed": scope == "removed",
                "can_dismiss": task.state in TERMINAL_TASK_STATES,
                "requests": request_log_stats(
                    root / task.task_id / "requests.ndjson",
                    started_at=task.started_at,
                ),
            }
        )
        items.append(summary)
    return {
        "total": total,
        "items": items,
        "counts": counts,
        "unassigned_total": unassigned_total,
    }


PRODUCT_INDEX_MAX_BYTES = 128 * 1024 * 1024


@lru_cache(maxsize=8)
def _cached_product_index(
    path_text: str,
    mtime_ns: int,
    size: int,
) -> dict[str, dict[str, str]]:
    """Index exported product rows by source URL for on-demand list enrichment.

    The cache key carries the file timestamp and size so a live products.jsonl
    is re-read after each append without persisting descriptions in the ledger.
    """

    path = Path(path_text)
    index: dict[str, dict[str, str]] = {}
    try:
        if path.suffix.lower() == ".csv":
            with path.open(encoding="utf-8", newline="") as handle:
                for row in csv.DictReader(handle):
                    if not row:
                        continue
                    source_url = str(row.get("source_url") or "").strip()
                    if not source_url:
                        continue
                    normalized = {key: str(row.get(key) or "") for key in CSV_COLUMNS}
                    for key in _lookup_url_keys(source_url) or {source_url}:
                        index.setdefault(key, normalized)
        else:
            with path.open(encoding="utf-8") as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    try:
                        record = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(record, dict):
                        continue
                    source_url = str(record.get("source_url") or "").strip()
                    if not source_url:
                        continue
                    normalized = {
                        key: str(record.get(key) or "") for key in CSV_COLUMNS
                    }
                    for key in _lookup_url_keys(source_url) or {source_url}:
                        index.setdefault(key, normalized)
    except (OSError, csv.Error, UnicodeDecodeError):
        return {}
    return index


def _product_row_index(task: Task, root: Path) -> dict[str, dict[str, str]]:
    task_dir = root / task.task_id
    terminal = task.state in {"FINISHED", "CANCELLED"}
    csv_path = task_dir / "products.csv"
    jsonl_path = task_dir / "products.jsonl"
    path = csv_path if terminal and csv_path.is_file() else jsonl_path
    if not path.is_file():
        return {}
    try:
        stat = path.stat()
    except OSError:
        return {}
    if stat.st_size > PRODUCT_INDEX_MAX_BYTES:
        return {}
    return _cached_product_index(str(path), stat.st_mtime_ns, stat.st_size)


def _item_url_values(item: WorkItem) -> list[Any]:
    """Return request and extracted product URLs recorded on a work item."""
    result = item.result if isinstance(item.result, dict) else {}
    values: list[Any] = [item.url, item.normalized_url, result.get("source_url")]
    for key in ("product", "product_record"):
        value = result.get(key)
        if isinstance(value, dict):
            values.append(value.get("source_url"))
    return values


def _product_row_for_item(
    item: WorkItem,
    product_index: dict[str, dict[str, str]],
) -> dict[str, str] | None:
    """Find an exported product row by request URL or canonical source URL.

    A work item's ``url`` is the discovered request URL and may carry variant or
    tracking parameters; the product row is keyed by the canonical
    ``source_url`` extracted from the page. Prefer values already recorded on
    the item so the join does not guess or strip arbitrary query parameters.
    """
    for value in _item_url_values(item):
        if not value:
            continue
        for key in _lookup_url_keys(str(value)):
            row = product_index.get(key)
            if row:
                return row
    return None


def _item_payload(
    item: WorkItem,
    product_index: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    result = {
        key: value for key, value in item.result.items() if key != "product_record"
    }
    if product_index and item.item_type == "product" and item.state == "DONE":
        row = _product_row_for_item(item, product_index)
        if row:
            preview = dict(result.get("product_preview") or {})
            for key in ("description_html", "attributes"):
                value = row.get(key)
                if value:
                    preview[key] = value
            if preview:
                result["product_preview"] = preview
    return {
        "item_id": item.item_id,
        "item_type": item.item_type,
        "url": item.url,
        "state": item.state,
        "occurred_at": item.updated_at,
        "attempts": item.attempts,
        "failure_class": item.failure_class,
        "discovered_from": item.discovered_from,
        "parent_url": item.parent_url,
        "result": result,
    }


def _task_site_label(task: Task) -> str:
    raw = (task.site_key or task.domain_key or "").strip().lower()
    raw = raw.removeprefix("www.")
    if raw:
        raw = re.sub(r"[^a-z0-9.-]+", "-", raw).strip("-.")
    if not raw:
        for key in ("input_url", "target_entry", "sample_url"):
            candidate = task.input.get(key)
            if not isinstance(candidate, str) or not candidate.strip():
                continue
            host = (urlsplit(candidate).hostname or "").strip().lower()
            host = host.removeprefix("www.")
            host = re.sub(r"[^a-z0-9.-]+", "-", host).strip("-.")
            if host:
                raw = host
                break
    return raw or "task"


def _task_run_stamp(task: Task) -> str:
    raw = task.started_at or task.created_at
    try:
        moment = datetime.fromisoformat(raw)
    except (AttributeError, TypeError, ValueError):
        return "unknown-time"
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).strftime("%Y%m%d-%H%M%SZ")


def _safe_artifact_name(task: Task, label: str, suffix: str) -> str:
    raw = f"{_task_site_label(task)}-{_task_run_stamp(task)}-{label}{suffix}"
    return re.sub(r"[^A-Za-z0-9_.-]+", "-", raw)


def _safe_filename(task: Task) -> str:
    return _safe_artifact_name(task, "run", ".zip")


def _render_products_csv(records: Iterable[dict[str, Any]]) -> str:
    """Render live product records with the same columns and CSV safety as runtime."""
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for record in records:
        row: list[str] = []
        for column in CSV_COLUMNS:
            value = record.get(column, "")
            if column == "price_amount":
                try:
                    row.append(format_price(float(value)))
                except (TypeError, ValueError):
                    row.append(csv_safe(str(value or "")))
            else:
                row.append(csv_safe(str(value or "")))
        writer.writerow(row)
    return buffer.getvalue()


CSV_SEARCH_FIELDS = {
    "all",
    "name",
    "source_url",
    "brand",
    "category",
    "description_html",
    "attributes",
}
CSV_MISSING_FILTERS = {"image", "price", "description"}
CSV_SORT_FIELDS = {"source", "name", "price_amount", "brand", "category"}
_HTML_TAG_PATTERN = re.compile(r"<[^>]+>")


def _plain_text(value: Any) -> str:
    """Return searchable text for a CSV HTML value without a DOM parser."""
    text = html.unescape(str(value or ""))
    text = _HTML_TAG_PATTERN.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


def _search_text(value: Any) -> str:
    """Case- and accent-insensitive text used by CSV search and sorting."""
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(char for char in text if not unicodedata.combining(char))
    return text.casefold()


def _row_search_haystack(row: dict[str, Any], field: str) -> str:
    if field == "all":
        parts = [
            _plain_text(value) if key == "description_html" else str(value or "")
            for key, value in row.items()
        ]
        return _search_text(" \n ".join(parts))
    value = row.get(field, "")
    if field == "description_html":
        value = _plain_text(value)
    return _search_text(value)


def _missing_flags(row: dict[str, Any]) -> dict[str, bool]:
    image = str(row.get("primary_image_url") or "").strip()
    price = str(row.get("price_amount") or "").strip()
    description = _plain_text(row.get("description_html"))
    return {
        "image": not bool(re.match(r"^https?://", image, re.IGNORECASE)),
        "price": not bool(price),
        "description": not bool(description),
    }


def _parse_missing_filters(raw: str | None) -> set[str]:
    if not raw:
        return set()
    values = {part.strip().lower() for part in raw.split(",") if part.strip()}
    invalid = values - CSV_MISSING_FILTERS
    if invalid:
        raise ValueError(
            "不支持的缺失筛选：" + "、".join(sorted(invalid))
        )
    return values


def _csv_facets(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = {
        "missing_image": 0,
        "missing_price": 0,
        "missing_description": 0,
    }
    for row in rows:
        flags = _missing_flags(row)
        if flags["image"]:
            counts["missing_image"] += 1
        if flags["price"]:
            counts["missing_price"] += 1
        if flags["description"]:
            counts["missing_description"] += 1
    return counts


def _csv_sort_value(row: dict[str, Any], field: str) -> str | float | None:
    if field == "source":
        field = "source_url"
    if field == "price_amount":
        try:
            value = float(str(row.get(field) or "").strip())
        except (TypeError, ValueError):
            return None
        return value if math.isfinite(value) else None
    value = _search_text(row.get(field))
    return value or None


def _sort_csv_rows(
    rows: list[dict[str, Any]],
    field: str,
    order: str,
) -> list[dict[str, Any]]:
    present: list[tuple[str | float, int, dict[str, Any]]] = []
    missing: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        value = _csv_sort_value(row, field)
        if value is None:
            missing.append(row)
        else:
            present.append((value, index, row))
    present.sort(key=lambda item: item[0], reverse=order == "desc")
    return [item[2] for item in present] + missing


def _read_task_products(
    task: Task,
    root: Path,
) -> tuple[list[str], list[dict[str, Any]], str | None]:
    """Read the current CSV or live JSONL snapshot without changing task state."""
    task_dir = root / task.task_id
    columns: list[str] = list(CSV_COLUMNS)
    rows: list[dict[str, Any]] = []
    source: str | None = None
    terminal = task.state in {"FINISHED", "CANCELLED"}
    csv_path = task_dir / "products.csv"
    jsonl_path = task_dir / "products.jsonl"
    if terminal and csv_path.is_file():
        try:
            with csv_path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                if reader.fieldnames:
                    columns = list(reader.fieldnames)
                rows = [dict(row) for row in reader]
            source = "products.csv"
        except OSError:
            rows = []
    if source is None and jsonl_path.is_file():
        try:
            for line in jsonl_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict):
                    continue
                rows.append(
                    {column: record.get(column, "") for column in columns}
                )
            source = "products.jsonl"
        except OSError:
            rows = []
    return columns, rows, source


def _lookup_url_variants(value: str) -> tuple[str, set[str]]:
    """Normalize a user URL and keep trailing-slash variants for matching."""
    text = str(value or "").strip()
    parsed = urlsplit(text)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("请输入完整的 http(s) URL")
    if parsed.username or parsed.password:
        raise ValueError("URL 不能包含账号或密码")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL 端口无效") from exc
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL 缺少主机名")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = 80 if scheme == "http" else 443
    netloc = host if port in {None, default_port} else f"{host}:{port}"
    path = parsed.path or "/"
    query = parsed.query
    normalized = urlunsplit((scheme, netloc, path, query, ""))
    variants = {normalized}
    if path == "/":
        variants.add(urlunsplit((scheme, netloc, "", query, "")))
    else:
        trimmed = path.rstrip("/") or "/"
        variants.add(urlunsplit((scheme, netloc, trimmed, query, "")))
        if trimmed != "/":
            variants.add(urlunsplit((scheme, netloc, trimmed + "/", query, "")))
    return normalized, variants


def _lookup_url_keys(value: str) -> set[str]:
    try:
        _, variants = _lookup_url_variants(value)
    except ValueError:
        return set()
    return variants


def _compact_csv_match(row: dict[str, Any], index: int) -> dict[str, Any]:
    return {
        "index": index,
        "name": str(row.get("name") or ""),
        "price_amount": str(row.get("price_amount") or ""),
        "price_currency": str(row.get("price_currency") or ""),
        "brand": str(row.get("brand") or ""),
        "category": str(row.get("category") or ""),
        "source_url": str(row.get("source_url") or ""),
        "primary_image_url": str(row.get("primary_image_url") or ""),
    }


def _compact_item_match(item: WorkItem) -> dict[str, Any]:
    result = item.result if isinstance(item.result, dict) else {}
    product = (
        result.get("product")
        if isinstance(result.get("product"), dict)
        else {}
    )
    record = (
        result.get("product_record")
        if isinstance(result.get("product_record"), dict)
        else {}
    )
    reasons = result.get("reasons")
    return {
        "item_id": item.item_id,
        "item_type": item.item_type,
        "url": item.url,
        "state": item.state,
        "attempts": item.attempts,
        "failure_class": item.failure_class or result.get("failure_class"),
        "discovered_from": item.discovered_from,
        "parent_url": item.parent_url,
        "updated_at": item.updated_at,
        "reason": result.get("reason"),
        "reasons": (
            [str(value) for value in reasons]
            if isinstance(reasons, list)
            else []
        ),
        "name": product.get("name")
        or record.get("name")
        or result.get("name"),
        "price_amount": product.get("price_amount")
        if product.get("price_amount") is not None
        else record.get("price_amount")
        or result.get("price_amount"),
        "price_currency": product.get("price_currency")
        or record.get("price_currency")
        or result.get("price_currency"),
        "status": result.get("status"),
        "links": result.get("links"),
        "added": result.get("added"),
        "error": (
            str(result.get("error"))[:500]
            if result.get("error")
            else None
        ),
    }


def _item_lookup_keys(item: WorkItem) -> set[str]:
    keys: set[str] = set()
    for value in _item_url_values(item):
        if value:
            keys.update(_lookup_url_keys(str(value)))
    return keys


def _url_lookup_status(
    *,
    csv_matched: bool,
    item_matches: list[dict[str, Any]],
    csv_available: bool,
    items_available: bool,
) -> str:
    if csv_matched:
        return "collected"
    states = {str(match.get("state") or "") for match in item_matches}
    if "FAILED" in states:
        return "failed"
    if "EXCLUDED" in states:
        return "excluded"
    if states & {"PENDING", "IN_FLIGHT"}:
        return "pending"
    if "DONE" in states:
        return "done_without_row"
    if not csv_available and not items_available:
        return "unavailable"
    if not csv_available or not items_available:
        return "unknown"
    return "not_found"


def _read_jsonl_records(path: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(record, dict):
                records.append(record)
    except OSError as exc:
        raise _error("NOT_FOUND", "原始采集数据无法读取", 404) from exc
    return records


def _is_loopback_client(request: Request) -> bool:
    client = request.client
    host = client.host if client is not None else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def _directory_open_supported() -> tuple[bool, str | None]:
    if os.name == "nt" or platform.system() == "Darwin":
        return True, None
    if shutil.which("xdg-open"):
        return True, None
    return False, "当前系统没有可用的目录打开程序；可复制路径后在文件管理器中打开"


def _open_directory_in_file_manager(path: Path) -> None:
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
        return
    if platform.system() == "Darwin":
        subprocess.Popen(["open", str(path)])
        return
    opener = shutil.which("xdg-open")
    if opener is None:
        raise OSError("xdg-open not found")
    subprocess.Popen(
        [opener, str(path)],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


WRITE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _error(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message, "details": details or {}},
    )


async def _read_limited_json(request: Request, max_bytes: int) -> Any:
    length_header = request.headers.get("content-length")
    if length_header:
        try:
            declared = int(length_header)
        except ValueError as exc:
            raise _error("INVALID_CONTENT_LENGTH", "Content-Length 无效", 400) from exc
        if declared > max_bytes:
            raise _error("PAYLOAD_TOO_LARGE", "偏好文件超过大小限制", 413)
    body = await request.body()
    if len(body) > max_bytes:
        raise _error("PAYLOAD_TOO_LARGE", "偏好文件超过大小限制", 413)
    if not body:
        raise _error("INVALID_JSON", "请求体不能为空", 400)
    try:
        return json.loads(body)
    except (TypeError, ValueError) as exc:
        raise _error("INVALID_JSON", "请求体不是有效 JSON", 400) from exc


def _client_is_loopback(request: Request) -> bool:
    client = request.client
    if client is None:
        return False
    try:
        address = ipaddress.ip_address(client.host)
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped is not None:
        return address.ipv4_mapped.is_loopback
    return address.is_loopback


def _is_dev_loopback_request(request: Request) -> bool:
    """Return True only for a loopback peer using a loopback Host header."""
    return _client_is_loopback(request) and is_loopback_host(
        request.headers.get("host", "")
    )


def _forbidden(message: str) -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={
            "error": {
                "code": "FORBIDDEN",
                "message": message,
                "details": {},
            }
        },
    )


def _display_path(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        relative = path.resolve().relative_to(Path.home().resolve())
    except (OSError, ValueError):
        return str(path)
    return "~/" + relative.as_posix() if relative.parts else "~"


def _disk_target(path: Path) -> Path:
    candidate = path
    while not candidate.exists() and candidate.parent != candidate:
        candidate = candidate.parent
    return candidate if candidate.exists() else Path.cwd()


def _is_allowed_host(host_header: str, allowed_hosts: frozenset[str]) -> bool:
    name = normalize_host_name(host_header)
    return name in LOOPBACK_HOSTS or name in allowed_hosts


def _origin_matches_host(
    origin: str,
    host_header: str,
    allowed_hosts: frozenset[str],
) -> bool:
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    if parsed.scheme != "http" or not parsed.netloc:
        return False
    if not _is_allowed_host(parsed.netloc, allowed_hosts):
        return False
    return parsed.netloc.lower() == host_header.strip().lower()


def _basic_password(header: str | None) -> str | None:
    """Extract the password from an HTTP Basic header; the user name is ignored."""
    if not header:
        return None
    parts = header.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "basic":
        return None
    try:
        decoded = base64.b64decode(parts[1], validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return None
    _user, separator, password = decoded.partition(":")
    return password if separator else None


def _unauthorized(message: str = "authentication required") -> JSONResponse:
    response = JSONResponse(
        status_code=401,
        content={
            "error": {
                "code": "UNAUTHORIZED",
                "message": message,
                "details": {},
            }
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _invalid_key(message: str = "访问密钥不正确") -> JSONResponse:
    response = JSONResponse(
        status_code=401,
        content={
            "error": {
                "code": "INVALID_KEY",
                "message": message,
                "details": {},
            }
        },
    )
    response.headers["Cache-Control"] = "no-store"
    return response


def _too_many_requests(retry_after: int) -> JSONResponse:
    response = JSONResponse(
        status_code=429,
        content={
            "error": {
                "code": "TOO_MANY_ATTEMPTS",
                "message": f"尝试次数过多，请 {retry_after} 秒后重试",
                "details": {"retry_after": retry_after},
            }
        },
    )
    response.headers["Retry-After"] = str(retry_after)
    response.headers["Cache-Control"] = "no-store"
    return response


def _client_key(request: Request) -> str:
    return request.client.host if request.client is not None else "unknown"


def _is_public_static(path: str, method: str) -> bool:
    if method not in {"GET", "HEAD"}:
        return False
    # SPA 壳和静态资源不要求会话；数据接口一律放在 /api/ 下。
    return path != "/api" and not path.startswith("/api/")


def _is_panel_controller_path(path: str) -> bool:
    """The embedded metacubexd panel sends same-origin writes without XHR headers."""

    return path.startswith("/api/proxies/instances/") and "/controller/" in path


def _frontend_index_response() -> Response:
    index = FRONTEND_DIST_DIR / "index.html"
    if index.is_file():
        # The SPA shell decides which hashed assets a tab loads. It must be
        # revalidated on every navigation so a rebuilt dist is picked up by a
        # reload instead of serving a stale shell that points at deleted chunks.
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
    raise _error(
        "UI_NOT_BUILT",
        "frontend build not found; build app/frontend/dist",
        503,
    )


def _is_auth_path(path: str) -> bool:
    return path in {"/api/auth/login", "/api/auth/logout"}


def _sse(event: str, data: Any, event_id: int | None = None) -> str:
    payload = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
    lines = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.extend((f"event: {event}", f"data: {payload}"))
    return "\n".join(lines) + "\n\n"


class _EventLogIndex:
    """Byte offsets of non-empty lines in an append-only events.ndjson."""

    __slots__ = ("ends", "size", "starts")

    def __init__(self) -> None:
        self.size = 0
        self.starts: list[int] = []
        self.ends: list[int] = []


_EVENT_LOG_INDEXES: dict[str, _EventLogIndex] = {}
_EVENT_LOG_INDEX_LOCK = threading.Lock()


def _event_log_index(path: Path) -> _EventLogIndex:
    key = str(path)
    with _EVENT_LOG_INDEX_LOCK:
        index = _EVENT_LOG_INDEXES.get(key)
        if index is None:
            index = _EventLogIndex()
            _EVENT_LOG_INDEXES[key] = index
        if not path.is_file():
            index.size = 0
            index.starts.clear()
            index.ends.clear()
            return index
        stat = path.stat()
        if stat.st_size < index.size:
            index.size = 0
            index.starts.clear()
            index.ends.clear()
        if stat.st_size == index.size:
            return index
        with path.open("rb") as handle:
            handle.seek(index.size)
            data = handle.read()
        complete = data.rfind(b"\n") + 1
        if complete <= 0:
            return index
        chunk = data[:complete]
        cursor = index.size
        parts = chunk.split(b"\n")
        if parts and parts[-1] == b"":
            parts.pop()
        for raw in parts:
            if raw.strip():
                index.starts.append(cursor)
                index.ends.append(cursor + len(raw))
            cursor += len(raw) + 1
        index.size += complete
        return index


def _event_log_page(
    path: Path,
    *,
    limit: int,
    tail: int | None = None,
    before: int | None = None,
    after: int | None = None,
) -> dict[str, Any]:
    index = _event_log_index(path)
    total = len(index.starts)
    window = tail if tail is not None else limit
    if before is not None:
        end = min(max(0, before - 1), total)
        start = max(0, end - window)
        has_more = start > 0
    elif after is not None:
        start = min(max(0, after), total)
        end = min(total, start + window)
        has_more = end < total
    else:
        end = total
        start = max(0, total - window)
        has_more = start > 0

    items: list[dict[str, Any]] = []
    if end > start:
        with path.open("rb") as handle:
            for seq in range(start + 1, end + 1):
                handle.seek(index.starts[seq - 1])
                raw = handle.read(index.ends[seq - 1] - index.starts[seq - 1])
                try:
                    payload = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if isinstance(payload, dict):
                    items.append({**payload, "seq": seq})
    return {
        "items": items,
        "total": total,
        "has_more": has_more,
        "oldest_seq": start + 1 if end > start else None,
        "newest_seq": end if end > start else None,
    }


def _rule_entries(rules_dir: Path | None) -> list[dict[str, Any]]:
    if rules_dir is None or not rules_dir.is_dir():
        return []
    root = rules_dir.resolve()
    entries: list[dict[str, Any]] = []
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() not in {".yaml", ".yml"} or not path.is_file():
            continue
        resolved = path.resolve()
        if not resolved.is_relative_to(root):
            continue
        entry: dict[str, Any] = {
            "path": resolved.relative_to(root).as_posix(),
            "rule_id": None,
            "rule_version": None,
            "sha256": hashlib.sha256(resolved.read_bytes()).hexdigest(),
            "package_sha256": None,
            "task_types": [],
            "site": None,
            "domains": [],
            "status": None,
            "market": None,
            "locale": None,
            "currency": None,
            "valid": False,
            "errors": [],
        }
        try:
            rule = load_rule(resolved)
        except Exception as exc:  # noqa: BLE001 - invalid rules are catalog data
            entry["errors"].append(f"{type(exc).__name__}: {exc}")
        else:
            site = rule.site if isinstance(rule.site, dict) else {}
            capabilities = (
                rule.capabilities if isinstance(rule.capabilities, dict) else {}
            )
            entry.update(
                {
                    "rule_id": rule.rule_id,
                    "rule_version": rule.rule_version,
                    "package_sha256": rule.package_sha256,
                    "task_types": [
                        name
                        for name in ("product", "discovery")
                        if capabilities.get(name)
                    ],
                    "site": site.get("name"),
                    "domains": sorted(rule_domains(site)),
                    "status": rule.raw.get("status", "candidate"),
                    "market": site.get("market"),
                    "locale": site.get("locale"),
                    "currency": site.get("currency"),
                    "valid": True,
                }
            )
        entries.append(entry)

    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for entry in entries:
        if entry["valid"] and entry["rule_id"] and entry["rule_version"]:
            groups.setdefault(
                (str(entry["rule_id"]), str(entry["rule_version"])), []
            ).append(entry)
    for group in groups.values():
        if len(group) > 1:
            for entry in group:
                entry["valid"] = False
                entry["errors"].append("duplicate rule_id/version")
    entries.sort(
        key=lambda entry: (
            str(entry["rule_id"] or ""),
            str(entry["rule_version"] or ""),
            str(entry["path"]),
        )
    )
    return entries


MAX_RULE_SOURCE_BYTES = 512 * 1024


def _rule_source_file(rules_dir: Path | None, path: str) -> Path:
    if rules_dir is None or not rules_dir.is_dir():
        raise _error("RULES_NOT_CONFIGURED", "serve --rules-dir is not set", 400)
    root = rules_dir.resolve()
    target = (root / path).resolve()
    if target != root and not target.is_relative_to(root):
        raise _error("INVALID_RULE_PATH", "规则路径不在 rules 目录内", 400)
    if not target.is_file():
        raise _error(
            "RULE_SOURCE_MISSING",
            "规则文件不存在或已被清理，无法显示源码",
            404,
            {"path": path},
        )
    return target


def _rule_source_payload(
    rules_dir: Path | None,
    *,
    rule_id: str,
    rule_version: str,
    sha256: str | None,
    path: str,
    status: str | None,
    kind: str,
) -> dict[str, Any]:
    target = _rule_source_file(rules_dir, path)
    size = target.stat().st_size
    if size > MAX_RULE_SOURCE_BYTES:
        raise _error(
            "RULE_SOURCE_TOO_LARGE",
            f"规则文件超过 {MAX_RULE_SOURCE_BYTES} 字节，无法在页面内显示",
            413,
            {"path": path, "bytes": size},
        )
    raw = target.read_bytes()
    try:
        content = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise _error(
            "RULE_SOURCE_NOT_TEXT",
            "规则文件不是 UTF-8 文本，无法显示源码",
            422,
            {"path": path},
        ) from exc
    actual_sha256 = hashlib.sha256(raw).hexdigest()
    return {
        "rule_id": rule_id,
        "rule_version": rule_version,
        "sha256": sha256,
        "actual_sha256": actual_sha256,
        "sha256_matches": None if not sha256 else actual_sha256 == sha256,
        "status": status,
        "path": path,
        "content": content,
        "format": "yaml",
        "kind": kind,
        "empty": False,
    }


def _empty_rule_template(definition: WorkbenchTaskDef) -> dict[str, Any]:
    market = definition.market or ""
    currency = MARKET_CURRENCY.get(market.upper(), "")
    limits = dict(definition.limits or {})
    template = {
        "schema_version": "1.5",
        "rule_id": "",
        "rule_version": "",
        "kind": "declarative",
        "status": "draft",
        "site": {
            "name": definition.domain or definition.site_key,
            "entry_urls": [definition.input_url],
            "allowed_origins": [],
            "allowed_path_prefixes": [],
            "market": market,
            "locale": definition.language or "",
            "currency": currency,
        },
        "scope": {
            "include": [],
            "exclude": [],
            "max_products": limits.get("max_products"),
            "max_seconds": limits.get("max_seconds"),
            "notes": "空模板；接入构建后由 Agent 填写。",
        },
        "capabilities": {"discovery": False, "product": True},
        "discovery": {
            "strategies": [],
            "entry_url": definition.input_url,
            "link_selector": "",
            "product_url_patterns": [],
        },
        "fetch": {
            "default_engine": "static",
            "concurrency": 1,
            "delay_ms": 1000,
            "retry": {"max_attempts": 2, "backoff_ms": 1000},
            "timeout_ms": 45000,
            "browser": False,
            "login": False,
        },
        "extract": {
            "fields": {
                name: {"required": name in {"name", "price.amount"}, "fallbacks": []}
                for name in (
                    "name",
                    "price.amount",
                    "price.currency",
                    "description_html",
                    "product_image_url",
                    "sku",
                    "availability",
                )
            }
        },
        "audit": {"blocks": {}},
    }
    header = (
        "# 空采集任务模板\n"
        "# 这是任务定义占位，不是可执行规则。接入构建后由 Agent 分析站点并填写。\n"
    )
    return {
        "rule_id": "",
        "rule_version": "",
        "sha256": None,
        "actual_sha256": None,
        "sha256_matches": None,
        "status": "draft",
        "path": None,
        "content": header
        + yaml.safe_dump(template, allow_unicode=True, sort_keys=False),
        "format": "yaml",
        "kind": "template",
        "empty": True,
    }


def create_app(
    db_path: str | Path,
    out_root: str | Path,
    rules_dir: str | Path | None = None,
    *,
    manage_worker: bool = False,
    max_tasks: int | None = None,
    max_builds: int | None = None,
    max_browser_tasks: int = 1,
    per_domain_rps: float = 1.0,
    lease_ttl_seconds: float = 30.0,
    heartbeat_interval: float | None = None,
    build_manager: BuildManager | None = None,
    build_extra_permissions: list[dict[str, Any]] | None = None,
    build_dependency_policy: DependencyPolicy | None = None,
    proxy: str | None = None,
    read_only: bool = False,
    access_token: str | None = None,
    dev_no_auth: bool = False,
    allowed_hosts: Iterable[str] | None = None,
    serve_host: str = "127.0.0.1",
    serve_port: int = 8765,
    access_urls: Iterable[str] | None = None,
    logging_handle: Any | None = None,
) -> FastAPI:
    if read_only and manage_worker:
        raise ValueError("read_only mode cannot manage a worker")
    if read_only and build_manager is not None:
        raise ValueError("read_only mode cannot accept a build manager")
    token = access_token if access_token is None else str(access_token)
    if token is not None:
        try:
            token = validate_access_token(token)
        except ValueError as exc:
            raise ValueError(str(exc)) from exc
    raw_hosts = (
        [allowed_hosts] if isinstance(allowed_hosts, str) else list(allowed_hosts or ())
    )
    allowed = frozenset(
        name for name in (normalize_host_name(item) for item in raw_hosts) if name
    )
    store = TaskStore(db_path, read_only=read_only)
    slots_override = max_tasks is not None
    if slots_override:
        max_tasks = max(1, max_tasks or 1)
    else:
        max_tasks = _saved_slots(store, COLLECTION_SLOTS_SETTING) or DEFAULT_COLLECTION_SLOTS
    build_slots_override = max_builds is not None or build_manager is not None
    max_builds = (
        build_manager.max_concurrent if build_manager is not None
        else max(1, max_builds) if max_builds is not None
        else _saved_slots(store, BUILD_SLOTS_SETTING) or 1
    )
    root = Path(out_root)
    if not read_only:
        root.mkdir(parents=True, exist_ok=True)
    rules = Path(rules_dir).resolve() if rules_dir is not None else None
    if logging_handle is not None:
        log_paths = logging_handle.paths
    else:
        from ..runtime.logging_setup import default_log_paths

        log_paths = default_log_paths(store.path)
    builds_disabled = os.environ.get("ECOM_BUILD_DISABLED") == "1"

    stored_token = parse_token_setting(store.get_setting(SETTING_TOKEN))
    token_salt: str | None
    token_hash: str | None
    token_updated_at: str | None
    if token is not None:
        token_salt = secrets.token_hex(16)
        token_hash = hash_token(token, token_salt)
        token_updated_at = utc_now()
        if not read_only:
            store.set_setting(
                SETTING_TOKEN,
                token_setting(token_salt, token_hash, token_updated_at),
            )
    elif stored_token is not None:
        token_salt, token_hash, token_updated_at = stored_token
    else:
        token_salt = token_hash = token_updated_at = None
    if allowed and token_hash is None:
        raise ValueError("allowed_hosts requires access_token")
    lan_capable = not is_loopback_bind(serve_host)
    if lan_capable and token_hash is None:
        raise ValueError(
            "non-loopback serve_host requires an access token or a stored token"
        )
    stored_lan = store.get_setting(SETTING_LAN_ENABLED)
    lan_enabled = lan_capable and (stored_lan != "0" if stored_lan is not None else True)
    stored_dev_no_auth = store.get_setting(SETTING_DEV_NO_AUTH)
    dev_no_auth_setting = stored_dev_no_auth == "1"
    dev_no_auth_forced = bool(dev_no_auth)
    dev_no_auth_active = dev_no_auth_forced or dev_no_auth_setting
    access_lock = threading.Lock()
    access_state: dict[str, Any] = {
        "lan_enabled": lan_enabled,
        "token_salt": token_salt,
        "token_hash": token_hash,
        "token_updated_at": token_updated_at,
        "dev_no_auth_setting": dev_no_auth_setting,
        "dev_no_auth_active": dev_no_auth_active,
        "dev_no_auth_forced": dev_no_auth_forced,
    }
    login_limiter = LoginRateLimiter()
    collection_policy_lock = threading.Lock()
    image_proxy_lock = threading.Lock()
    preview_settings_lock = threading.Lock()
    build_trace_settings_lock = threading.Lock()

    def _image_proxy_payload() -> dict[str, Any]:
        setting = load_image_proxy(store)
        return {
            **setting,
            "service_proxy_configured": bool(proxy),
        }

    def _collection_policy_payload() -> dict[str, Any]:
        policy = load_collection_policy(store)
        return {
            "policy": policy,
            "formal_limits": formal_collection_limits(policy),
            "default_rate": default_rate_overrides(policy),
            "site_policies": [
                {"domain": domain, **fields}
                for domain, fields in sorted(load_policies(store).items())
            ],
        }

    urls = [str(url) for url in (access_urls or ()) if str(url).strip()]
    if not urls:
        display = f"[{serve_host}]" if ":" in serve_host else serve_host
        urls = [f"http://{display}:{serve_port}/"]
    started_at = utc_now()
    frontend_mounted = (FRONTEND_DIST_DIR / "index.html").is_file()
    frontend_kind = "react" if frontend_mounted else "none"
    startup_code_fingerprint = code_fingerprint(Path(__file__).resolve().parents[1])
    startup_frontend = frontend_info(FRONTEND_DIST_DIR)
    startup_git = git_info(Path(__file__).resolve().parents[4])
    instance_id = uuid.uuid4().hex[:12]
    worker_label = "read-only" if read_only else ("managed" if manage_worker else "external")

    def identity_fields() -> dict[str, Any]:
        return {
            "pid": os.getpid(),
            "host": serve_host,
            "port": serve_port,
            "started_at": started_at,
            "instance_id": instance_id,
            "code_fingerprint": startup_code_fingerprint,
            "git": startup_git,
            "frontend": {
                "kind": frontend_kind,
                "mounted": frontend_mounted,
                "index_sha256": startup_frontend["sha256"],
                "built_at": startup_frontend["built_at"],
            },
            "db": str(store.path),
            "worker": worker_label,
            "read_only": read_only,
        }

    started_monotonic = time.monotonic()
    process_sampler = ProcessTreeSampler()
    system_metrics = SystemMetricsSampler(
        disk_path=_disk_target(root),
        process_sampler=process_sampler.snapshot,
    )
    storage_scan_service = StorageScanService(
        db_path=Path(store.path),
        out_root=root,
        rules_dir=rules,
        log_dir=log_paths.log_dir,
    )
    if build_manager is None and rules is not None:
        build_manager = BuildManager(
            store,
            root,
            rules,
            default_proxy=proxy,
            extra_permissions=build_extra_permissions,
            dependency_policy=build_dependency_policy,
            read_only=read_only,
            max_concurrent=max_builds,
        )
    builds_available = build_manager is not None and not builds_disabled and not read_only

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> Any:
        startup = logging_handle.startup if logging_handle is not None else None
        started_monotonic = time.monotonic()
        stop: threading.Event | None = None
        thread: threading.Thread | None = None
        trash_stop: threading.Event | None = None
        trash_thread: threading.Thread | None = None
        try:
            if build_manager is not None and not read_only:
                build_manager.reconcile()
            if not read_only:
                _reconcile_trash(store, root, rules)
            system_metrics.start()
            stop = threading.Event() if manage_worker else None
            if stop is not None:
                worker = Worker(
                    store,
                    out_root=root,
                    max_tasks=max_tasks,
                    max_browser_tasks=max_browser_tasks,
                    per_domain_rps=per_domain_rps,
                    lease_ttl_seconds=lease_ttl_seconds,
                    heartbeat_interval=heartbeat_interval,
                    proxy=proxy,
                )
                thread = threading.Thread(
                    target=worker.run_forever,
                    kwargs={"stop_event": stop},
                    name="managed-worker",
                    daemon=True,
                )
                thread.start()
            if manage_worker and not read_only:
                trash_stop = threading.Event()
                trash_thread = threading.Thread(
                    target=_trash_janitor,
                    args=(store, root, rules, trash_stop),
                    name="trash-janitor",
                    daemon=True,
                )
                trash_thread.start()
            if startup is not None:
                startup.record(
                    "started",
                    pid=os.getpid(),
                    host=serve_host,
                    port=serve_port,
                    worker=worker_label,
                    urls=list(urls),
                    frontend_mounted=frontend_mounted,
                    uptime_seconds=round(
                        time.monotonic() - started_monotonic, 3
                    ),
                )
            logger.info("service ready: %s", urls[0] if urls else "-")
        except BaseException as exc:
            if startup is not None and not startup.failed:
                startup.record(
                    "failed",
                    phase="lifespan",
                    error_type=type(exc).__name__,
                    error=str(exc)[:2000],
                    traceback=traceback.format_exc(limit=20)[-8000:],
                    uptime_seconds=round(
                        time.monotonic() - started_monotonic, 3
                    ),
                )
            raise
        try:
            yield
        finally:
            system_metrics.stop()
            if build_manager is not None and not read_only:
                build_manager.shutdown()
            if stop is not None:
                stop.set()
            if trash_stop is not None:
                trash_stop.set()
            if thread is not None:
                thread.join(timeout=10)
                if thread.is_alive():
                    logger.warning("managed worker did not stop within 10s")
            if trash_thread is not None:
                trash_thread.join(timeout=5)
                if trash_thread.is_alive():
                    logger.warning("trash janitor did not stop within 5s")
            logger.info("service stopped")
            if startup is not None and not startup.stopped and not startup.failed:
                startup.record(
                    "stopped",
                    uptime_seconds=round(
                        time.monotonic() - started_monotonic, 3
                    ),
                )

    app = FastAPI(
        title="ecom-crawler",
        version=__version__,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.store = store
    app.state.proxy_monitor = ProxyMonitor(Path(store.path).resolve().parent)
    app.state.subscription_monitor = SubscriptionMonitor(
        Path(store.path).resolve().parent,
        read_only=read_only,
    )
    app.state.out_root = root
    app.state.rules_dir = rules
    app.state.worker_managed = manage_worker
    app.state.build_manager = build_manager
    app.state.proxy = proxy
    app.state.read_only = read_only
    app.state.auth_required = token_hash is not None
    app.state.token_configured = token_hash is not None
    app.state.dev_no_auth_setting = dev_no_auth_setting
    app.state.dev_no_auth_active = dev_no_auth_active
    app.state.dev_no_auth_forced = dev_no_auth_forced
    app.state.lan_capable = lan_capable
    app.state.lan_enabled = lan_enabled
    app.state.serve_host = serve_host
    app.state.serve_port = serve_port
    app.state.access_urls = tuple(urls)
    app.state.allowed_hosts = tuple(sorted(allowed))
    app.state.session_ttl_seconds = SESSION_TTL_SECONDS
    app.state.logging_handle = logging_handle
    app.state.log_paths = log_paths

    def rule_error(exc: Exception) -> HTTPException:
        if isinstance(exc, RuleActivationConflictError):
            code = "ACTIVATION_CONFLICT"
        else:
            text = str(exc)
            if "hash mismatch" in text:
                code = "RULE_HASH_MISMATCH"
            elif "not a candidate" in text or "expected candidate" in text:
                code = "RULE_NOT_CANDIDATE"
            elif "not a superseded" in text or "expected superseded" in text:
                code = "RULE_NOT_ACTIVE"
            elif "already retired" in text:
                code = "RULE_RETIRED"
            elif "already exists" in text:
                code = "RULE_VERSION_CONFLICT"
            elif "rule_id mismatch" in text:
                code = "RULE_ID_MISMATCH"
            else:
                code = "RULE_CONFLICT"
        return _error(code, str(exc), 409)

    def site_busy(site_key: str) -> dict[str, str] | None:
        tasks = [
            task
            for task in store.list_tasks()
            if (task.site_key or task.plan_id) == site_key
            and task.state in ACTIVE_TASK_STATES
        ]
        builds = store.list_builds(
            site_key=site_key, states=ACTIVE_BUILD_STATES, limit=1
        )
        if tasks:
            task = tasks[0]
            return {"task_id": task.task_id, "task_state": task.state}
        if builds:
            build = builds[0]
            return {"build_id": build.build_id, "build_state": build.state}
        return None

    def rule_version_payload(
        version: RuleVersion, build: BuildRecord | None = None
    ) -> RuleVersionRecord:
        return RuleVersionRecord(
            rule_id=version.rule_id,
            rule_version=version.rule_version,
            sha256=version.sha256,
            package_sha256=version.package_sha256,
            parent_version=version.parent_version,
            status=version.status,
            source_build_id=version.source_build_id,
            source_feedback_id=version.source_feedback_id,
            path=version.path,
            created_at=version.created_at,
            activated_at=version.activated_at,
            activated_by=version.activated_by,
            reviewed_by=version.reviewed_by,
            reviewed_at=version.reviewed_at,
            notes=version.notes,
            change_summary=(build.change_summary or None) if build else None,
            validation=(build.validation or None) if build else None,
        )

    def task_rule_payload(definition: WorkbenchTaskDef) -> dict[str, Any]:
        versions, total = store.list_task_rule_versions(
            definition.node_id, limit=200
        )
        current_version = definition.rule_version or None
        current_record = (
            store.get_rule_version(definition.rule_id, current_version)
            if current_version
            else None
        )
        current_sha = current_record.sha256 if current_record else None
        version_payloads: list[dict[str, Any]] = []
        candidates: list[dict[str, Any]] = []
        for version in versions:
            build = (
                store.get_build(version.source_build_id)
                if version.source_build_id
                else None
            )
            payload = rule_version_payload(version, build).model_dump()
            payload["origin_task_id"] = (
                build.origin_task_id if build is not None else None
            )
            payload["is_current"] = version.rule_version == current_version
            payload["validation_status"] = (
                str((build.validation or {}).get("status") or "") or None
                if build is not None
                else None
            )
            version_payloads.append(payload)
            if version.status == "candidate":
                candidates.append(payload)
        candidates.sort(
            key=lambda item: str(item.get("created_at") or ""), reverse=True
        )
        pending_update = next(
            (
                item
                for item in candidates
                if item.get("validation_status") == "PASSED"
            ),
            None,
        )
        activations = store.list_task_rule_activations(
            definition.node_id, limit=20
        )
        previous: dict[str, Any] | None = None
        if current_version:
            for activation in activations:
                if (
                    activation.to_version == current_version
                    and activation.from_version
                ):
                    previous_record = store.get_rule_version(
                        definition.rule_id, activation.from_version
                    )
                    previous = {
                        "rule_version": activation.from_version,
                        "sha256": (
                            previous_record.sha256
                            if previous_record is not None
                            else activation.from_sha256
                        ),
                        "source_build_id": (
                            previous_record.source_build_id
                            if previous_record is not None
                            else None
                        ),
                        "activated_at": (
                            previous_record.activated_at
                            if previous_record is not None
                            else None
                        ),
                    }
                    break
        latest_production = None
        for run in sorted(
            (item for item in store.list_workbench_task_runs() if item.node_id == definition.node_id),
            key=lambda item: item.created_at,
            reverse=True,
        ):
            task = store.get_task(run.task_id)
            if task is not None and not _is_sample_task(task):
                latest_production = task
                break
        needs_update = pending_update is not None
        result_stale = bool(
            current_version
            and latest_production is not None
            and latest_production.plan_version != current_version
        )
        return {
            "node_id": definition.node_id,
            "rule_id": definition.rule_id,
            "current": (
                {
                    "rule_id": definition.rule_id,
                    "rule_version": current_version,
                    "sha256": current_sha,
                    "path": definition.rule_path,
                    "activated_at": (
                        current_record.activated_at if current_record else None
                    ),
                    "created_at": (
                        current_record.created_at if current_record else None
                    ),
                    "source_build_id": (
                        current_record.source_build_id if current_record else None
                    ),
                }
                if current_version
                else None
            ),
            "pending_update": pending_update,
            "latest_candidate": candidates[0] if candidates else None,
            "previous": previous,
            "can_restore": previous is not None,
            "versions": version_payloads,
            "version_total": total,
            "candidates": candidates,
            "activations": [asdict(item) for item in activations],
            "needs_update": needs_update,
            "result_stale": result_stale,
        }

    def ensure_site_rule(site_key: str) -> SiteRule | None:
        if build_manager is not None:
            return build_manager.ensure_site_rule(site_key)
        return store.get_site_rule(site_key)

    def known_site(site_key: str) -> bool:
        return bool(
            store.get_site_rule(site_key)
            or store.list_builds(site_key=site_key, limit=1)
        )

    def build_summary(build_id: str | None) -> dict[str, Any] | None:
        if not build_id:
            return None
        record = store.get_build(build_id)
        if record is None:
            return None
        approval_required = False
        if build_manager is not None and record.state in {"RUNNING", "PAUSED"}:
            details = build_manager.describe(build_id, event_limit=1)
            approval_required = bool(
                details.get("pending_permissions")
                or details.get("pending_dependencies")
            )
        return {
            "build_id": record.build_id,
            "state": record.state,
            "outcome": record.outcome,
            "cancellable_onboarding": bool(
                record.state in ACTIVE_BUILD_STATES
                and record.request.get("auto_collect")
            ),
            "approval_required": approval_required,
            "proxy": _mask_proxy(record.proxy),
            "error": record.error,
            "build_assist": bool(record.request.get("build_assist")),
            "rule": (
                {
                    "rule_id": record.rule_id,
                    "rule_version": record.rule_version,
                    "path": record.rule_path,
                }
                if record.rule_id
                else None
            ),
            "updated_at": record.updated_at,
        }

    def task_export_files(task_id: str) -> list[tuple[str, Path]]:
        run_dir = (root / task_id).resolve()
        files = []
        for name in EXPORT_FILES:
            path = (run_dir / name).resolve()
            if path.is_relative_to(run_dir) and path.is_file():
                files.append((name, path))
        return files

    def require_build(build_id: str) -> dict[str, Any]:
        if build_manager is None:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is not configured; start serve with --rules-dir",
                409,
            )
        record = store.get_build(build_id)
        if record is None:
            raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
        return build_manager.describe(build_id)

    def build_failure(exc: Exception) -> HTTPException:
        if isinstance(exc, KeyError):
            return _error("NOT_FOUND", str(exc), 404)
        return _error("BUILD_CONFLICT", str(exc), 409)

    def site_rule_payload(site_key: str) -> SiteRuleResponse:
        if not known_site(site_key):
            raise _error("SITE_NOT_FOUND", f"unknown site: {site_key}", 404)
        active = ensure_site_rule(site_key)
        rule_id = active.rule_id if active else None
        candidates: list[RuleVersion] = []
        if rule_id is None:
            builds = store.list_builds(site_key=site_key, limit=1)
            if builds and builds[0].rule_id:
                rule_id = builds[0].rule_id
        if rule_id:
            candidates = store.list_candidate_rules(rule_id, site_key)
        tasks = [
            task
            for task in store.list_tasks()
            if (task.site_key or task.plan_id) == site_key
        ]
        stale_tasks = 0
        if active is not None:
            for task in tasks:
                if task.plan_version != active.rule_version or (
                    task.rule_sha256 and task.rule_sha256 != active.sha256
                ):
                    stale_tasks += 1
        feedback, _ = store.list_feedback(site_key=site_key, limit=200)
        open_feedback = sum(
            1
            for item in feedback
            if item.status
            not in {"RESOLVED", "WONTFIX"}
        )
        active_record = (
            store.get_rule_version(active.rule_id, active.rule_version)
            if active
            else None
        )
        candidate_payloads: list[SiteRuleCandidate] = []
        for item in candidates:
            build = (
                store.get_build(item.source_build_id)
                if item.source_build_id
                else None
            )
            candidate_payloads.append(
                SiteRuleCandidate(
                    rule_version=item.rule_version,
                    sha256=item.sha256,
                    build_id=item.source_build_id,
                    validation_status=(
                        str((build.validation or {}).get("status") or "") or None
                        if build
                        else None
                    ),
                    change_summary=(build.change_summary or None) if build else None,
                    validation=(build.validation or None) if build else None,
                    created_at=item.created_at,
                )
            )
        return SiteRuleResponse(
            site_key=site_key,
            rule_id=rule_id,
            active=(
                SiteRuleActive(
                    rule_version=active.rule_version,
                    sha256=active.sha256,
                    path=active.path,
                    activated_at=active_record.activated_at if active_record else None,
                )
                if active
                else None
            ),
            candidates=candidate_payloads,
            stale_tasks=stale_tasks,
            open_feedback=open_feedback,
            retired_at=active.retired_at if active else None,
            retired_by=active.retired_by if active else None,
        )

    def require_file_hash(version: RuleVersion) -> str | None:
        if rules is None:
            raise _error("RULES_NOT_CONFIGURED", "rules directory is not set", 400)
        path = rules / version.path
        if not path.is_file():
            raise _error(
                "RULE_HASH_MISMATCH",
                f"rule file is missing: {version.path}",
                409,
            )
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != version.sha256:
            raise _error(
                "RULE_HASH_MISMATCH",
                f"rule file hash does not match ledger: {version.path}",
                409,
            )
        if version.package_sha256:
            try:
                actual = load_rule(path).package_sha256
            except (OSError, RuleError) as exc:
                raise _error(
                    "RULE_HASH_MISMATCH",
                    f"rule package is unreadable: {type(exc).__name__}: {exc}",
                    409,
                ) from exc
            if actual != version.package_sha256:
                raise _error(
                    "RULE_HASH_MISMATCH",
                    f"rule package hash does not match ledger: {version.path}",
                    409,
                )
            return actual
        return None

    def sample_key(value: Any) -> str:
        return str(value or "").strip().rstrip("/").casefold()

    def activation_validation_error(
        target: RuleVersion, feedback_id: str | None
    ) -> tuple[str, str] | None:
        """Return ``(code, message)`` when activation lacks valid evidence."""
        build = (
            store.get_build(target.source_build_id)
            if target.source_build_id
            else None
        )
        if build is None:
            return (
                "VALIDATION_REQUIRED",
                "候选没有关联的构建验证记录",
            )
        if (
            build.target_rule_version != target.rule_version
            or build.target_rule_sha256 != target.sha256
        ):
            return (
                "VALIDATION_REQUIRED",
                "候选版本或哈希与构建验证记录不一致",
            )
        validation = build.validation if isinstance(build.validation, dict) else {}
        evidence = str(validation.get("evidence_sha256") or "")
        if (
            not re.fullmatch(r"[0-9a-f]{64}", evidence)
            or evidence != str(build.evidence_sha256 or "")
        ):
            return (
                "VALIDATION_REQUIRED",
                "候选缺少可核对的验证证据哈希",
            )
        smoke = validation.get("candidate_smoke")
        if not isinstance(smoke, dict) or not smoke.get("executed"):
            return (
                "VALIDATION_REQUIRED",
                "候选缺少候选冒烟记录；请重新运行修复构建",
            )
        if int(smoke.get("valid_products") or 0) < 1:
            return (
                "VALIDATION_REQUIRED",
                "候选冒烟没有产生有效商品",
            )
        status = str(validation.get("status") or "").upper()
        if status == "INCOMPLETE":
            reasons = [
                str(reason)
                for reason in (validation.get("status_reasons") or [])
                if str(reason).strip()
            ]
            return (
                "VALIDATION_REQUIRED",
                "验证证据不完整" + (f"：{'；'.join(reasons)}" if reasons else ""),
            )
        if status != "PASSED":
            regression = validation.get("regression")
            regression = regression if isinstance(regression, dict) else {}
            regressions = regression.get("regressions") or []
            reasons = [
                str(reason)
                for reason in (validation.get("status_reasons") or [])
                if str(reason).strip()
            ]
            if regressions:
                return (
                    "VALIDATION_FAILED",
                    f"候选验证发现 {len(regressions)} 项回归，不能激活",
                )
            return (
                "VALIDATION_FAILED",
                "候选验证未通过" + (f"：{'；'.join(reasons)}" if reasons else ""),
            )
        regression = validation.get("regression")
        regression = regression if isinstance(regression, dict) else {}
        if regression.get("required"):
            if not regression.get("executed") or int(
                regression.get("checked") or 0
            ) < 1:
                return (
                    "VALIDATION_REQUIRED",
                    "修复候选缺少新旧规则同页回归；请重新运行修复构建",
                )
            expected_checked = int(regression.get("required_checked") or 0)
            if expected_checked < 1:
                samples = smoke.get("product_samples") or []
                expected_checked = min(3, len(samples)) if samples else 0
            checked = int(regression.get("checked") or 0)
            if expected_checked and checked < expected_checked:
                return (
                    "VALIDATION_REQUIRED",
                    (
                        "同页回归覆盖不足："
                        f"{checked} / {expected_checked} 条必需页面"
                    ),
                )
            if regression.get("regressions"):
                return (
                    "VALIDATION_FAILED",
                    "新旧规则回归发现字段退化，不能激活",
                )
        linked_ids = list(
            dict.fromkeys(
                [
                    *([feedback_id] if feedback_id else []),
                    *([target.source_feedback_id] if target.source_feedback_id else []),
                    *(build.feedback_ids or []),
                ]
            )
        )
        for linked in linked_ids:
            feedback = store.get_feedback(linked)
            samples = [
                str(sample).strip()
                for sample in (feedback.samples if feedback else [])
                if str(sample).strip()
            ]
            if not samples:
                continue
            checks = {
                sample_key(check.get("sample")): check
                for check in (validation.get("issue_checks") or [])
                if isinstance(check, dict)
            }
            for sample in samples:
                check = checks.get(sample_key(sample))
                if check is None:
                    return (
                        "VALIDATION_REQUIRED",
                        f"问题样本缺少主机检查：{sample}",
                    )
                if not check.get("passed"):
                    return (
                        "VALIDATION_FAILED",
                        f"问题样本检查未通过：{sample}",
                    )
        return None

    @app.middleware("http")
    async def read_only_guard(request: Request, call_next: Any) -> Any:
        if (
            read_only
            and request.method.upper() in WRITE_METHODS
            and not _is_auth_path(request.url.path)
        ):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "READ_ONLY",
                        "message": "read-only mode rejects write operations",
                        "details": {},
                    }
                },
            )
        return await call_next(request)

    @app.middleware("http")
    async def access_guard(request: Request, call_next: Any) -> Any:
        host = request.headers.get("host", "")
        if not _is_allowed_host(host, allowed):
            return _forbidden("request host is not allowed")
        path = request.url.path
        method = request.method.upper()
        auth_path = _is_auth_path(path)
        public_static = _is_public_static(path, method)
        dev_identity = path == DEV_IDENTITY_PATH
        with access_lock:
            lan_enabled_now = bool(access_state["lan_enabled"])
            token_salt_now = access_state["token_salt"]
            token_hash_now = access_state["token_hash"]
            dev_no_auth_now = bool(access_state["dev_no_auth_active"])
        if lan_capable and not lan_enabled_now and not is_loopback_host(host):
            return _forbidden("LAN access is disabled")
        protected = not auth_path and not public_static and not dev_identity
        dev_bypass = (
            protected and dev_no_auth_now and _is_dev_loopback_request(request)
        )
        if token_hash_now is not None and protected and not dev_bypass:
            session_value = request.cookies.get(SESSION_COOKIE_NAME)
            if not verify_session(session_value, token_hash_now):
                password = _basic_password(request.headers.get("authorization"))
                if password is None:
                    return _unauthorized()
                client = _client_key(request)
                retry_after = login_limiter.retry_after(client)
                if retry_after is not None:
                    return _too_many_requests(retry_after)
                if verify_token(password, token_salt_now, token_hash_now):
                    login_limiter.success(client)
                else:
                    login_limiter.failure(client)
                    return _unauthorized()
        if method in WRITE_METHODS:
            origin = request.headers.get("origin", "")
            if not _origin_matches_host(origin, host, allowed):
                return _forbidden("write requests require a same-origin Origin")
            if (
                not _is_panel_controller_path(path)
                and request.headers.get("x-requested-with") != "XMLHttpRequest"
            ):
                return _forbidden("write requests require X-Requested-With: XMLHttpRequest")
        return await call_next(request)

    def _ws_client_is_loopback(websocket: WebSocket) -> bool:
        client = websocket.client
        if client is None:
            return False
        try:
            address = ipaddress.ip_address(client.host)
        except ValueError:
            return False
        if address.version == 6 and address.ipv4_mapped is not None:
            return address.ipv4_mapped.is_loopback
        return address.is_loopback

    def panel_ws_authorized(websocket: WebSocket) -> bool:
        """Apply the HTTP access policy to the panel WebSocket proxy.

        Starlette HTTP middleware does not run for WebSocket routes, so the
        controller proxy checks the same host, LAN and session rules here.
        """

        host = websocket.headers.get("host", "")
        if not _is_allowed_host(host, allowed):
            return False
        with access_lock:
            lan_enabled_now = bool(access_state["lan_enabled"])
            token_hash_now = access_state["token_hash"]
            dev_no_auth_now = bool(access_state["dev_no_auth_active"])
        if lan_capable and not lan_enabled_now and not is_loopback_host(host):
            return False
        origin = websocket.headers.get("origin", "")
        if origin and not _origin_matches_host(origin, host, allowed):
            return False
        if token_hash_now is None:
            return True
        if (
            dev_no_auth_now
            and _ws_client_is_loopback(websocket)
            and is_loopback_host(host)
        ):
            return True
        return verify_session(
            websocket.cookies.get(SESSION_COOKIE_NAME),
            token_hash_now,
        )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, dict) else {}
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": detail.get("code", "ERROR"),
                    "message": detail.get("message", str(exc.detail)),
                    "details": detail.get("details", {}),
                }
            },
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = [
            {
                "loc": list(error.get("loc", [])),
                "msg": str(error.get("msg", "")),
                "type": str(error.get("type", "")),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "request validation failed",
                    "details": {"errors": errors},
                }
            },
        )

    def require_task(task_id: str) -> Task:
        task = store.get_task(task_id)
        if task is None:
            raise _error("NOT_FOUND", f"unknown task: {task_id}", 404)
        return task

    def control(task_id: str, action: str) -> dict[str, Any]:
        if action in {"start", "resume"}:
            current = store.get_task(task_id)
            if current is not None and (
                (action == "start" and current.state == "DRAFT")
                or (action == "resume" and current.state == "PAUSED")
            ):
                _proxy_gate(current.input.get("proxy"))
        try:
            task = getattr(store, f"request_{action}")(task_id)
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except TaskTransitionError as exc:
            raise _error("INVALID_STATE", str(exc), 409) from exc
        return {
            "accepted": True,
            "task_id": task.task_id,
            "state": task.state,
            "archived_at": task.archived_at,
        }

    ACTIVE_TASK_STATES = {"QUEUED", "RUNNING", "PAUSING", "PAUSED", "CANCELLING"}

    @app.get("/", include_in_schema=False)
    def index() -> Response:
        return _frontend_index_response()

    @app.get("/favicon.svg", include_in_schema=False)
    def frontend_favicon() -> Response:
        favicon = FRONTEND_DIST_DIR / "favicon.svg"
        if favicon.is_file():
            return FileResponse(favicon)
        raise _error("NOT_FOUND", "frontend favicon not found", 404)

    def _access_payload() -> dict[str, Any]:
        with access_lock:
            state = dict(access_state)
        token_configured = state["token_hash"] is not None
        return {
            "host": serve_host,
            "port": serve_port,
            "lan_capable": lan_capable,
            "lan_enabled": bool(state["lan_enabled"]),
            "auth_required": token_configured,
            "token_configured": token_configured,
            "token_updated_at": state["token_updated_at"],
            "dev_no_auth_setting": bool(state["dev_no_auth_setting"]),
            "dev_no_auth_active": bool(state["dev_no_auth_active"]),
            "dev_no_auth_forced": bool(state["dev_no_auth_forced"]),
            "session_ttl_seconds": SESSION_TTL_SECONDS,
            "allowed_hosts": sorted(allowed),
            "urls": list(urls),
        }

    def _storage_payload() -> dict[str, Any]:
        disk_target = _disk_target(root)
        disk = system_metrics.disk_snapshot() or {}
        return {
            "db_bytes": sqlite_bytes(Path(store.path)),
            "disk_total_bytes": int(disk.get("disk_total_bytes") or 0),
            "disk_used_bytes": int(disk.get("disk_used_bytes") or 0),
            "disk_free_bytes": int(disk.get("disk_free_bytes") or 0),
            "disk_path": _display_path(disk_target),
        }

    def _system_payload() -> dict[str, Any]:
        db_path = Path(store.path)
        worker = (
            "read-only"
            if read_only
            else ("managed" if manage_worker else "external")
        )
        return {
            "status": "ok",
            "version": __version__,
            "started_at": started_at,
            "uptime_seconds": max(0, int(time.monotonic() - started_monotonic)),
            "server": _access_payload(),
            "runtime": {
                "worker": worker,
                "max_tasks": max_tasks if manage_worker else None,
                "max_browser_tasks": max_browser_tasks if manage_worker else None,
                "per_domain_rps": per_domain_rps if manage_worker else None,
                "collection_slots": _collection_slots_payload() if manage_worker else None,
                "max_builds": max_builds if builds_available else None,
                "build_slots": _slots_payload(BUILD_SLOTS_SETTING, max_builds, build_slots_override) if builds_available else None,
                "read_only": read_only,
                "builds_available": builds_available,
                "builds_disabled": builds_disabled,
                "rules_configured": rules is not None and rules.is_dir(),
                "python": platform.python_version(),
                "platform": platform.platform(),
                "threads": threading.active_count(),
            },
            "work": load_work_summary(store),
            "resources": system_metrics.latest(),
            "storage": _storage_payload(),
            "paths": {
                "db": _display_path(db_path),
                "out_root": _display_path(root),
                "rules_dir": _display_path(rules),
                "log_dir": _display_path(log_paths.log_dir),
            },
            "logs": {
                "dir": _display_path(log_paths.log_dir),
                "app": _display_path(log_paths.app),
                "access": _display_path(log_paths.access),
                "startup": _display_path(log_paths.startup),
                "file_logging": bool(
                    logging_handle is not None and logging_handle.file_logging
                ),
            },
        }

    @app.post("/api/auth/login")
    def login(payload: LoginRequest, request: Request, response: Response) -> Any:
        with access_lock:
            salt = access_state["token_salt"]
            digest = access_state["token_hash"]
        if digest is None:
            raise _error("TOKEN_NOT_CONFIGURED", "尚未配置访问密钥", 409)
        client = _client_key(request)
        retry_after = login_limiter.retry_after(client)
        if retry_after is not None:
            return _too_many_requests(retry_after)
        try:
            key = validate_access_token(payload.key)
        except ValueError as exc:
            login_limiter.failure(client)
            raise _error("INVALID_ACCESS_KEY", str(exc), 400) from exc
        if not verify_token(key, salt, digest):
            login_limiter.failure(client)
            return _invalid_key()
        login_limiter.success(client)
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=create_session(digest),
            max_age=SESSION_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            path="/",
        )
        response.headers["Cache-Control"] = "no-store"
        return {"ok": True, "expires_in": SESSION_TTL_SECONDS}

    @app.post("/api/auth/logout")
    def logout(response: Response) -> dict[str, Any]:
        response.delete_cookie(SESSION_COOKIE_NAME, path="/")
        response.headers["Cache-Control"] = "no-store"
        return {"ok": True}

    @app.get("/api/trash/summary")
    def trash_summary() -> dict[str, Any]:
        settings = _trash_settings(store)
        summary = store.trash_summary()
        return {
            **summary,
            "settings": settings,
            "quota_exceeded": (
                settings["quota_bytes"] > 0
                and int(summary["bytes"]) > settings["quota_bytes"]
            ),
        }

    @app.get("/api/trash")
    def list_trash(
        kind: str | None = None,
        status: Literal["READY", "FAILED", "RESTORED", "PURGED"] | None = None,
    ) -> dict[str, Any]:
        try:
            _purge_expired_trash(store, root, rules, limit=2)
        except Exception:
            logger.exception("failed to purge expired trash before listing")
        statuses = [status] if status else ["READY", "FAILED"]
        items = [
            _trash_public(item)
            for item in store.list_trash_items(
                kinds=[kind] if kind else None,
                statuses=statuses,
                limit=200,
            )
        ]
        summary = store.trash_summary()
        settings = _trash_settings(store)
        return {
            **summary,
            "items": items,
            "settings": settings,
            "quota_exceeded": (
                settings["quota_bytes"] > 0
                and int(summary["bytes"]) > settings["quota_bytes"]
            ),
        }

    @app.put("/api/trash/settings")
    def save_trash_settings(payload: TrashSettingsRequest) -> dict[str, Any]:
        store.set_setting(TRASH_RETENTION_SETTING, str(payload.retention_days))
        store.set_setting(TRASH_QUOTA_SETTING, str(payload.quota_bytes))
        summary = store.trash_summary()
        return {
            **summary,
            "settings": _trash_settings(store),
            "quota_exceeded": (
                payload.quota_bytes > 0
                and int(summary["bytes"]) > payload.quota_bytes
            ),
        }

    @app.post("/api/trash/{trash_id}/restore")
    def restore_trash(trash_id: str) -> dict[str, Any]:
        item = store.get_trash_item(trash_id)
        if item is None:
            raise _error("NOT_FOUND", f"unknown trash item: {trash_id}", 404)
        if item["status"] != "READY":
            raise _error(
                "TRASH_NOT_READY",
                f"回收站条目状态为 {item['status']}，不能还原",
                409,
            )
        payload = item["payload"] or {}
        kind = item["kind"]
        task_ids: list[str] = []
        warnings: list[str] = []
        files_moved = False
        if kind == "run":
            task_id = str((payload.get("task") or {}).get("task_id") or "")
            task_ids = [task_id] if task_id else []
        elif kind == "task":
            task_ids = [
                str(task.get("task_id"))
                for task in payload.get("tasks") or []
                if task.get("task_id")
            ]
        if kind in {"run", "task"} and task_ids:
            result = restore_run_dirs_from_trash(root, trash_id, task_ids)
            if result["conflicts"]:
                raise _error(
                    "TRASH_CONFLICT",
                    "目标运行目录已存在：" + "、".join(result["conflicts"]),
                    409,
                )
            warnings.extend(
                f"运行 {task_id} 的结果文件已缺失，只还原账本记录"
                for task_id in result["missing"]
            )
            files_moved = bool(result["restored"])
        elif kind == "rule_version":
            if rules is None:
                raise _error("TRASH_UNAVAILABLE", "规则目录未配置，不能还原规则版本", 409)
            version = payload.get("version") or {}
            result = restore_rule_file(
                rules, trash_id, str(version.get("path") or "")
            )
            if result.get("missing"):
                raise _error("TRASH_FILE_MISSING", "规则文件已缺失，不能还原", 409)
            if result.get("conflict"):
                raise _error("TRASH_CONFLICT", "规则文件目标已存在", 409)
            files_moved = bool(result.get("restored"))
        request_id = f"trash-restore-{uuid.uuid4().hex[:12]}"
        store.start_data_cleanup(
            request_id=request_id,
            target_type="trash",
            target_id=trash_id,
            level="restore",
            task_ids=task_ids,
            feedback_ids=[],
            summary={"kind": kind, "label": item["label"]},
            disposition="restore",
            trash_ids=[trash_id],
        )
        try:
            restored = store.restore_trash_item(trash_id)
        except (TrashConflictError, TrashError) as exc:
            if files_moved and kind in {"run", "task"}:
                try:
                    move_run_dirs_to_trash(root, task_ids, trash_id)
                except OSError:
                    logger.exception("failed to move files back after restore error")
            elif files_moved and kind == "rule_version" and rules is not None:
                try:
                    move_rule_file_to_trash(
                        rules, str((payload.get("version") or {}).get("path")), trash_id
                    )
                except (OSError, ValueError):
                    logger.exception("failed to move rule file back after restore error")
            store.finish_data_cleanup(
                request_id, status="FAILED", error=str(exc)
            )
            raise _error("TRASH_CONFLICT", str(exc), 409) from exc
        store.finish_data_cleanup(request_id, status="DONE")
        current = store.get_trash_item(trash_id)
        return {
            "restored": True,
            "item": _trash_public(current) if current else None,
            "warnings": warnings + list(restored.get("warnings") or []),
        }

    @app.post("/api/trash/{trash_id}/purge")
    def purge_trash(trash_id: str) -> dict[str, Any]:
        item = store.get_trash_item(trash_id)
        if item is None:
            raise _error("NOT_FOUND", f"unknown trash item: {trash_id}", 404)
        try:
            purged = _purge_trash_item(store, root, rules, item)
        except TrashError as exc:
            raise _error("TRASH_PURGE_FAILED", str(exc), 409,
                         {"trash_id": trash_id}) from exc
        return {"purged": True, "item": _trash_public(purged)}

    @app.post("/api/trash/empty")
    def empty_trash(payload: TrashEmptyRequest) -> dict[str, Any]:
        if payload.confirm.strip() != "清空回收站":
            raise _error(
                "TRASH_CONFIRM_REQUIRED",
                "请输入“清空回收站”以确认",
                400,
            )
        items = store.list_trash_items(
            statuses=["READY", "FAILED"], limit=500
        )
        purged: list[dict[str, Any]] = []
        errors: list[str] = []
        for item in items:
            try:
                purged.append(_purge_trash_item(store, root, rules, item))
            except (TrashError, OSError, KeyError) as exc:
                errors.append(f"{item['trash_id']}: {exc}")
        return {
            "purged": len(purged),
            "bytes": sum(int(item["bytes"]) for item in purged),
            "errors": errors,
        }

    @app.get("/api/system")
    def system_status() -> dict[str, Any]:
        return _system_payload()

    @app.get("/api/system/metrics")
    def system_resource_metrics() -> dict[str, Any]:
        resources = system_metrics.latest()
        history = system_metrics.history_payload()
        return {
            "status": "ok",
            "started_at": started_at,
            "uptime_seconds": max(0, int(time.monotonic() - started_monotonic)),
            "resources": resources,
            "storage": _storage_payload(),
            "history": history,
        }

    monitor_service = MonitorService(
        store=store,
        out_root=root,
        system_metrics=system_metrics,
        process_sampler=process_sampler,
        storage_scan_service=storage_scan_service,
        storage_payload=_storage_payload,
        trash_settings=lambda: _trash_settings(store),
        browser_slots_max=max_browser_tasks if manage_worker else None,
        collection_slots=(
            (lambda: _collection_slots_payload()) if manage_worker else None
        ),
        build_slots=(
            (
                lambda: _slots_payload(
                    BUILD_SLOTS_SETTING, max_builds, build_slots_override
                )
            )
            if builds_available
            else None
        ),
    )
    register_monitor_routes(app, monitor_service)

    @app.get("/api/system/diagnostics")
    def system_diagnostics(
        task_id: str | None = None,
        build_id: str | None = None,
    ) -> Response:
        from ..runtime.diagnostics import build_diagnostics_bundle

        task_payload: dict[str, Any] | None = None
        task_dir: Path | None = None
        if task_id:
            task = require_task(task_id)
            task_payload = {
                "task_id": task.task_id,
                "task_type": task.task_type,
                "site_key": task.site_key,
                "state": task.state,
                "outcome": task.outcome,
                "stop_reason": task.stop_reason,
                "plan_id": task.plan_id,
                "plan_version": task.plan_version,
                "created_at": task.created_at,
                "started_at": task.started_at,
                "finished_at": task.finished_at,
            }
            task_dir = root / task.task_id
        build_payload: dict[str, Any] | None = None
        build_dir: Path | None = None
        if build_id:
            described = require_build(build_id)
            record = store.get_build(build_id)
            if record is None:
                raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
            build_payload = {
                key: described.get(key)
                for key in (
                    "build_id",
                    "site_key",
                    "state",
                    "outcome",
                    "mode",
                    "rule",
                    "error",
                    "validation",
                    "created_at",
                    "started_at",
                    "finished_at",
                    "repair_round",
                    "trace_available",
                    "harness_log_available",
                )
            }
            build_dir = Path(record.workspace) if record.workspace else None
        payload = build_diagnostics_bundle(
            app_version=__version__,
            identity=identity_fields(),
            health=health(),
            system=_system_payload(),
            log_paths=app.state.log_paths,
            process_log=os.environ.get("ECOM_SERVE_LOG"),
            task=task_payload,
            task_dir=task_dir,
            build=build_payload,
            build_dir=build_dir,
        )
        filename = (
            "ai-ecom-crawler-diagnostics-"
            f"{datetime.now(UTC).strftime('%Y%m%d-%H%M%S')}.zip"
        )
        return Response(
            content=payload,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/system/collection-policy")
    def get_collection_policy() -> dict[str, Any]:
        return _collection_policy_payload()

    @app.put("/api/system/collection-policy")
    def put_collection_policy(payload: CollectionPolicyRequest) -> dict[str, Any]:
        try:
            policy = validate_collection_policy(payload.model_dump())
        except CollectionPolicyError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with collection_policy_lock:
            store.set_setting(
                COLLECTION_POLICY_SETTING,
                dump_collection_policy(policy),
            )
        return _collection_policy_payload()

    @app.get("/api/system/image-proxy")
    def get_image_proxy() -> dict[str, Any]:
        return _image_proxy_payload()

    @app.put("/api/system/image-proxy")
    def put_image_proxy(payload: ImageProxyRequest) -> dict[str, Any]:
        try:
            setting = validate_image_proxy(payload.model_dump())
        except ImageProxyConfigError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with image_proxy_lock:
            store.set_setting(IMAGE_PROXY_SETTING, dump_image_proxy(setting))
        return _image_proxy_payload()

    @app.get("/api/system/preview-settings")
    def get_preview_settings() -> dict[str, Any]:
        return load_preview_settings(store)

    @app.put("/api/system/preview-settings")
    def put_preview_settings(payload: PreviewSettingsRequest) -> dict[str, Any]:
        try:
            setting = validate_preview_settings(payload.model_dump())
        except PreviewSettingsError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with preview_settings_lock:
            store.set_setting(
                PREVIEW_SETTINGS_SETTING,
                dump_preview_settings(setting),
            )
        return load_preview_settings(store)

    @app.get("/api/system/build-trace-settings")
    def get_build_trace_settings() -> dict[str, Any]:
        return load_build_trace_settings(store)

    @app.put("/api/system/build-trace-settings")
    def put_build_trace_settings(payload: BuildTraceSettingsRequest) -> dict[str, Any]:
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)
        try:
            setting = validate_build_trace_settings(payload.model_dump())
        except BuildTraceSettingsError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with build_trace_settings_lock:
            store.set_setting(
                BUILD_TRACE_SETTINGS_SETTING,
                dump_build_trace_settings(setting),
            )
        return load_build_trace_settings(store)

    # Manual collector drafts (SPEC-127 T-02). The whole surface is gated by
    # the manual_collector_enabled setting (default off -> 404), so enabling
    # it never changes existing product flows.
    def _manual_service() -> ManualDraftService:
        return ManualDraftService(store, rules)

    def _require_manual_enabled() -> None:
        if not manual_enabled(store):
            raise _error("MANUAL_DISABLED", "通用人工采集未启用", 404)

    def _require_manual_writable() -> None:
        _require_manual_enabled()
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)

    @app.get("/api/system/manual-settings")
    def get_manual_settings() -> dict[str, Any]:
        return {"enabled": manual_enabled(store)}

    @app.put("/api/system/manual-settings")
    def put_manual_settings(payload: ManualSettingsRequest) -> dict[str, Any]:
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)
        store.set_setting(
            MANUAL_ENABLED_SETTING_KEY,
            "true" if payload.manual_collector_enabled else "false",
        )
        return {"enabled": payload.manual_collector_enabled}

    @app.post("/api/tasks/{node_id}/manual-drafts", status_code=201)
    def create_manual_draft(
        node_id: str, payload: ManualDraftCreateRequest
    ) -> dict[str, Any]:
        _require_manual_writable()
        try:
            return _manual_service().create_draft(node_id, preset=payload.preset)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ManualValidationError as exc:
            raise _error(
                "VALIDATION_ERROR", str(exc), 422, {"issues": issues_payload(exc.issues)}
            ) from exc

    @app.get("/api/tasks/{node_id}/manual-drafts")
    def list_manual_drafts(node_id: str) -> dict[str, Any]:
        _require_manual_enabled()
        try:
            items = _manual_service().list_drafts(node_id)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        return {"items": items}

    @app.get("/api/manual-drafts/{draft_id}")
    def get_manual_draft(draft_id: str) -> dict[str, Any]:
        _require_manual_enabled()
        try:
            return _manual_service().get_draft(draft_id)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.put("/api/manual-drafts/{draft_id}")
    def update_manual_draft(
        draft_id: str, payload: ManualDraftUpdateRequest
    ) -> dict[str, Any]:
        _require_manual_writable()
        try:
            return _manual_service().update_draft(
                draft_id, document=payload.document, revision=payload.revision
            )
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ManualValidationError as exc:
            raise _error(
                "VALIDATION_ERROR", str(exc), 422, {"issues": issues_payload(exc.issues)}
            ) from exc
        except ManualRevisionConflict as exc:
            raise _error(
                "REVISION_CONFLICT",
                str(exc),
                409,
                {"revision": exc.current_revision},
            ) from exc

    @app.delete("/api/manual-drafts/{draft_id}")
    def delete_manual_draft(draft_id: str) -> dict[str, Any]:
        _require_manual_writable()
        try:
            _manual_service().delete_draft(draft_id)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        return {"deleted": True}

    @app.post("/api/manual-drafts/{draft_id}/publish")
    def publish_manual_draft(
        draft_id: str, payload: ManualPublishRequest
    ) -> dict[str, Any]:
        _require_manual_writable()
        try:
            return _manual_service().publish_draft(draft_id, note=payload.note)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ManualPublishBlocked as exc:
            raise _error(
                "PUBLISH_BLOCKED",
                str(exc),
                422,
                {"issues": issues_payload(exc.issues)},
            ) from exc
        except ManualRulesUnavailable as exc:
            raise _error("RULES_DIR_UNAVAILABLE", str(exc), 409) from exc
        except RuleVersionError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc

    def _preferences_model_available() -> bool:
        return build_manager is not None and not builds_disabled

    @app.get("/api/system/preferences")
    def get_preferences() -> dict[str, Any]:
        bundle, warnings = export_bundle(
            store,
            build_manager,
            PORTABLE_SECTIONS,
            app_version=__version__,
            strict=False,
        )
        return {
            "bundle": bundle,
            "warnings": [item.as_dict() for item in warnings],
            "model_available": _preferences_model_available(),
        }

    @app.get("/api/system/preferences/export")
    def export_preferences(include: str | None = None) -> Response:
        if include is None:
            sections = list(DEFAULT_EXPORT_SECTIONS)
        else:
            sections = [
                item.strip() for item in include.split(",") if item.strip()
            ]
        try:
            bundle, _ = export_bundle(
                store,
                build_manager,
                sections,
                app_version=__version__,
                strict=True,
            )
        except PreferencesError as exc:
            raise _error("PREFERENCES_UNAVAILABLE", str(exc), 409) from exc
        filename = (
            "ai-ecom-crawler-preferences-"
            f"{datetime.now(UTC).strftime('%Y%m%d-%H%M%SZ')}.json"
        )
        return Response(
            content=json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    async def _preferences_request(request: Request) -> PreferencesRequest:
        raw = await _read_limited_json(request, MAX_PREFERENCES_BYTES)
        try:
            return PreferencesRequest.model_validate(raw)
        except ValidationError as exc:
            raise _error(
                "VALIDATION_ERROR",
                "偏好请求格式无效",
                422,
                {"errors": exc.errors(include_url=False)},
            ) from exc

    @app.post(
        "/api/system/preferences/validate",
        openapi_extra=PREFERENCES_OPENAPI_EXTRA,
    )
    async def validate_preferences(request: Request) -> dict[str, Any]:
        payload = await _preferences_request(request)
        result = validate_bundle(
            payload.bundle,
            payload.sections,
            build_manager=build_manager,
            model_available=_preferences_model_available(),
        )
        return result.as_dict()

    @app.post(
        "/api/system/preferences/import",
        openapi_extra=PREFERENCES_OPENAPI_EXTRA,
    )
    async def import_system_preferences(request: Request) -> dict[str, Any]:
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)
        payload = await _preferences_request(request)
        try:
            with (
                collection_policy_lock,
                image_proxy_lock,
                preview_settings_lock,
            ):
                result = import_preferences(
                    store,
                    build_manager,
                    payload.bundle,
                    payload.sections,
                    app_version=__version__,
                    model_available=_preferences_model_available(),
                )
        except PreferencesValidationError as exc:
            validation = exc.validation
            raise _error(
                "PREFERENCES_INVALID",
                "配置校验失败",
                422,
                {
                    "errors": [item.as_dict() for item in validation.errors],
                    "warnings": [item.as_dict() for item in validation.warnings],
                },
            ) from exc
        except PreferencesError as exc:
            raise _error("PREFERENCES_INVALID", str(exc), 422) from exc
        return {
            "applied": result.applied,
            "warnings": [item.as_dict() for item in result.warnings],
            "backup": str(result.backup),
            "settings": result.settings,
        }

    def _slots_payload(setting: str, current: int, override: bool) -> dict[str, Any]:
        if override:
            return {"next_start": current, "source": "cli"}
        saved = _saved_slots(store, setting)
        return {
            "next_start": saved if saved is not None else DEFAULT_COLLECTION_SLOTS,
            "source": "settings" if saved is not None else "default",
        }

    def _collection_slots_payload() -> dict[str, Any]:
        return _slots_payload(COLLECTION_SLOTS_SETTING, max_tasks, slots_override)

    def _save_slots(setting: str, payload: SystemCollectionSlotsRequest) -> None:
        if payload.max_tasks is None:
            store.delete_setting(setting)
        else:
            store.set_setting(setting, payload.model_dump_json())

    @app.put("/api/system/collection-slots")
    def update_collection_slots(payload: SystemCollectionSlotsRequest) -> dict[str, Any]:
        if not manage_worker:
            raise _error("WORKER_NOT_MANAGED", "当前服务未托管采集 worker", 409)
        if slots_override:
            raise _error("WORKER_SLOTS_OVERRIDDEN", "任务数由启动参数 --max-tasks 决定", 409)
        _save_slots(COLLECTION_SLOTS_SETTING, payload)
        return _collection_slots_payload()

    @app.put("/api/system/build-slots")
    def update_build_slots(payload: SystemCollectionSlotsRequest) -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error("BUILDS_UNAVAILABLE", "当前服务未启用规则分析", 409)
        if build_slots_override:
            raise _error("BUILD_SLOTS_OVERRIDDEN", "分析并发由服务启动配置决定", 409)
        _save_slots(BUILD_SLOTS_SETTING, payload)
        return _slots_payload(BUILD_SLOTS_SETTING, max_builds, build_slots_override)

    @app.put("/api/system/access")
    def update_system_access(payload: SystemAccessRequest) -> dict[str, Any]:
        if not lan_capable:
            raise _error(
                "LAN_NOT_CAPABLE",
                "服务以回环地址启动；修改 --host 后重启才能开放局域网",
                409,
            )
        with access_lock:
            token_configured = access_state["token_hash"] is not None
        if payload.lan_enabled and not token_configured:
            raise _error(
                "TOKEN_REQUIRED",
                "开启局域网前需要配置访问令牌",
                409,
            )
        if not read_only:
            store.set_setting(
                SETTING_LAN_ENABLED,
                "1" if payload.lan_enabled else "0",
            )
        with access_lock:
            access_state["lan_enabled"] = payload.lan_enabled
        app.state.lan_enabled = payload.lan_enabled
        return {"access": _access_payload()}

    @app.put("/api/system/access/dev-no-auth")
    def update_dev_no_auth(
        request: Request, payload: SystemDevNoAuthRequest
    ) -> dict[str, Any]:
        if not _is_dev_loopback_request(request):
            raise _error(
                "DEV_MODE_LOOPBACK_ONLY",
                "开发者模式只能从本机回环入口修改",
                403,
            )
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)
        with access_lock:
            forced = bool(access_state["dev_no_auth_forced"])
        if forced:
            raise _error(
                "DEV_MODE_FORCED",
                "开发者模式由启动参数 --dev-no-auth 强制开启",
                409,
            )
        store.set_setting(
            SETTING_DEV_NO_AUTH,
            "1" if payload.enabled else "0",
        )
        with access_lock:
            access_state["dev_no_auth_setting"] = payload.enabled
            access_state["dev_no_auth_active"] = payload.enabled
        app.state.dev_no_auth_setting = payload.enabled
        app.state.dev_no_auth_active = payload.enabled
        return {"access": _access_payload()}

    @app.post("/api/system/access/token")
    def rotate_system_token(
        response: Response,
        payload: SystemTokenRequest | None = None,
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        generated = payload is None or payload.token is None
        if generated:
            token_value, salt, digest = new_token()
        else:
            try:
                token_value = validate_access_token(payload.token)
            except ValueError as exc:
                raise _error("INVALID_ACCESS_KEY", str(exc), 400) from exc
            salt = secrets.token_hex(16)
            digest = hash_token(token_value, salt)
        updated_at = utc_now()
        if not read_only:
            store.set_setting(
                SETTING_TOKEN,
                token_setting(salt, digest, updated_at),
            )
        with access_lock:
            access_state["token_salt"] = salt
            access_state["token_hash"] = digest
            access_state["token_updated_at"] = updated_at
        app.state.auth_required = True
        app.state.token_configured = True
        return {
            "token": token_value if generated else None,
            "generated": generated,
            "access": _access_payload(),
        }

    def proxy_error(exc: ProxyError) -> HTTPException:
        return _error(
            exc.code,
            exc.message,
            exc.status,
            getattr(exc, "details", None) or None,
        )

    def _fallback_proxy() -> str:
        for candidate in (proxy, os.environ.get("ECOM_FETCH_PROXY")):
            text = str(candidate or "").strip()
            if text:
                return text
        return ""

    def _effective_proxy(explicit: str | None) -> str:
        text = str(explicit or "").strip()
        return text or _fallback_proxy()

    def _proxy_gate_error(explicit: str | None) -> ProxyError | None:
        effective = _effective_proxy(explicit)
        if not effective:
            return None
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            monitor.require_proxy_health(effective)
        except ProxyError as exc:
            return exc
        return None

    def _proxy_gate(explicit: str | None) -> None:
        exc = _proxy_gate_error(explicit)
        if exc is not None:
            raise proxy_error(exc)

    @app.get("/api/proxies/instances")
    def proxy_instances(refresh: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"instances": monitor.list_instances(refresh=refresh)}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/discover")
    def proxy_discover() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"instances": monitor.list_instances(refresh=True)}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/overview")
    def proxy_overview() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.overview()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/entries")
    def proxy_entries() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            instances = monitor.list_instances()
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        errors: dict[str, str] = {}

        def add(item: dict[str, Any]) -> None:
            if item["url"] in seen:
                return
            seen.add(item["url"])
            entries.append(item)

        for instance in instances:
            if str(instance.get("status") or "") != "online":
                continue
            instance_id = str(instance.get("id") or "")
            try:
                snapshot = monitor.snapshot(instance_id)
            except ProxyError as exc:
                errors[instance_id] = exc.message
                continue
            public = snapshot.get("instance") or {}
            label = str(public.get("label") or instance.get("label") or instance_id)
            mixed_port = public.get("mixed_port")
            if mixed_port:
                port = int(mixed_port)
                add(
                    {
                        "url": f"http://127.0.0.1:{port}",
                        "port": port,
                        "instance_id": instance_id,
                        "instance_label": label,
                        "kind": "mixed",
                        "name": "默认 mixed",
                        "country": None,
                        "group": None,
                        "alive": None,
                        "total": None,
                        "protocol": "mixed",
                    }
                )
            groups = {
                str(group.get("name")): group
                for group in snapshot.get("groups") or []
                if group.get("name")
            }
            for listener in snapshot.get("listeners") or []:
                group_name = str(listener.get("bound_group") or "").strip()
                if not group_name:
                    continue
                group = groups.get(group_name)
                if group is None:
                    continue
                alive = int(group.get("alive_count") or 0)
                if alive <= 0:
                    continue
                port = listener.get("port")
                if not port:
                    continue
                host = str(listener.get("listen") or "127.0.0.1")
                if host in {"", "0.0.0.0", "::"}:
                    host = "127.0.0.1"
                port = int(port)
                add(
                    {
                        "url": f"http://{host}:{port}",
                        "port": port,
                        "instance_id": instance_id,
                        "instance_label": label,
                        "kind": "listener",
                        "name": str(listener.get("name") or ""),
                        "country": str(listener.get("country") or "") or None,
                        "group": group_name,
                        "alive": alive,
                        "total": int(group.get("member_count") or 0),
                        "protocol": str(listener.get("protocol") or "mixed"),
                    }
                )
        entries.sort(
            key=lambda entry: (
                entry["instance_label"],
                0 if entry["kind"] == "mixed" else 1,
                entry["country"] or "",
                entry["port"],
            )
        )
        return {
            "entries": entries,
            "errors": errors,
            "collected_at": utc_now(),
        }

    @app.post("/api/proxies/instances/{instance_id}/start")
    def proxy_instance_start(instance_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.start_instance(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}")
    def proxy_instance(instance_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.snapshot(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}/groups/{group_name}")
    def proxy_instance_group(instance_id: str, group_name: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.group(instance_id, group_name)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}/connections")
    def proxy_instance_connections(
        instance_id: str,
        limit: int = Query(default=200, ge=1, le=200),
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.connections(instance_id, limit=limit)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/instances/{instance_id}/actions")
    def proxy_instance_action(
        instance_id: str,
        payload: ProxyActionRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.action(instance_id, payload.model_dump())
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare")
    def proxy_webshare(refresh: bool = False, nodes_only: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            # ``refresh`` is the explicit node-list pull; the default read
            # only refreshes account usage and reuses the cached list.
            return monitor.webshare_view(refresh=refresh, nodes_only=nodes_only)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/refresh")
    def proxy_webshare_refresh(nodes_only: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_view(refresh=True, nodes_only=nodes_only)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/usage")
    def proxy_webshare_usage(refresh: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_usage(refresh=refresh)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/activity")
    def proxy_webshare_activity(
        minutes: int = Query(default=30, ge=1, le=129600),
        failed_only: bool = False,
        limit: int = Query(default=50, ge=1, le=100),
        starting_after: str = "",
        until: str = "",
        outbound: str = "",
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_activity(
                minutes=minutes,
                failed_only=failed_only,
                limit=limit,
                starting_after=starting_after,
                until=until,
                outbound=outbound,
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/nodes/test")
    def proxy_webshare_nodes_test(
        payload: ProxyWebshareNodeTestRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.test_webshare_nodes(payload.proxy_ids)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/nodes/{proxy_id}/test")
    def proxy_webshare_node_test(proxy_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"test": monitor.test_webshare_node(proxy_id)}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/config")
    def proxy_webshare_config() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_config_view()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/groups/preview")
    def proxy_webshare_groups_preview() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.preview_webshare_config()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/groups/apply")
    def proxy_webshare_groups_apply(
        payload: ProxyWebshareConfigRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.apply_webshare_config(
                confirmation=payload.confirmation
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/groups/rollback")
    def proxy_webshare_groups_rollback(
        payload: ProxyWebshareConfigRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.rollback_webshare_config(
                confirmation=payload.confirmation
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/provider/refresh")
    def proxy_webshare_provider_refresh() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.refresh_webshare_provider()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/metacubexd/status")
    def proxy_metacubexd_status() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.metacubexd_status()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/metacubexd/install")
    def proxy_metacubexd_install(
        payload: ProxyMetacubexdInstallRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.install_metacubexd()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}/panel")
    def proxy_instance_panel(instance_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.panel_view(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    def panel_asset_response(instance_id: str, asset_path: str) -> Response:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            monitor._get_instance(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        install = monitor.metacubexd.current()
        if install is None:
            raise _error("METACUBEXD_NOT_INSTALLED", "metacubexd 尚未安装", 409)
        if asset_path == PANEL_CONFIG_FILENAME:
            return Response(
                panel_config_js(instance_id),
                media_type="text/javascript; charset=utf-8",
                headers={"Cache-Control": "no-store"},
            )
        asset = panel_asset_path(
            install.path, asset_path or PANEL_INDEX_FILENAME
        )
        if asset is None:
            raise _error("NOT_FOUND", "panel asset not found", 404)
        return FileResponse(
            asset,
            media_type=panel_media_type(asset),
            headers=panel_headers(asset),
        )

    @app.get(
        "/api/proxies/instances/{instance_id}/panel/ui",
        include_in_schema=False,
    )
    def proxy_panel_ui_redirect(instance_id: str) -> Response:
        return RedirectResponse(panel_path(instance_id), status_code=307)

    @app.get(
        "/api/proxies/instances/{instance_id}/panel/ui/",
        include_in_schema=False,
    )
    def proxy_panel_ui_index(instance_id: str) -> Response:
        return panel_asset_response(instance_id, PANEL_INDEX_FILENAME)

    @app.get(
        "/api/proxies/instances/{instance_id}/panel/ui/{asset_path:path}",
        include_in_schema=False,
    )
    def proxy_panel_ui_asset(instance_id: str, asset_path: str) -> Response:
        return panel_asset_response(instance_id, asset_path)

    async def panel_controller_response(
        request: Request, instance_id: str
    ) -> Response:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            controller, secret = monitor.panel_controller(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        return await proxy_http(
            request,
            controller,
            secret,
            raw_suffix(
                request.scope.get("raw_path", b""),
                instance_id,
            ),
        )

    @app.api_route(
        "/api/proxies/instances/{instance_id}/controller/{proxy_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        include_in_schema=False,
    )
    async def proxy_instance_controller(
        request: Request, instance_id: str, proxy_path: str
    ) -> Response:
        del proxy_path
        return await panel_controller_response(request, instance_id)

    @app.api_route(
        "/api/proxies/instances/{instance_id}/controller/",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        include_in_schema=False,
    )
    async def proxy_instance_controller_root(
        request: Request, instance_id: str
    ) -> Response:
        return await panel_controller_response(request, instance_id)

    @app.websocket(
        "/api/proxies/instances/{instance_id}/controller/{proxy_path:path}"
    )
    async def proxy_instance_controller_ws(
        websocket: WebSocket, instance_id: str, proxy_path: str
    ) -> None:
        del proxy_path
        if not panel_ws_authorized(websocket):
            await websocket.close(code=1008)
            return
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            controller, secret = monitor.panel_controller(instance_id)
        except ProxyError:
            await websocket.close(code=1011)
            return
        await proxy_websocket(
            websocket,
            controller,
            secret,
            raw_suffix(
                websocket.scope.get("raw_path", b""),
                instance_id,
            ),
            str(websocket.url.query),
        )

    @app.post("/api/proxies/webshare/healthcheck")
    def proxy_webshare_healthcheck() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.check_webshare_health()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/settings")
    def proxy_webshare_settings() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        return monitor.settings_view()

    @app.put("/api/proxies/webshare/settings")
    def proxy_webshare_settings_update(
        payload: ProxyWebshareSettingsUpdate,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            monitor.update_webshare_settings(payload.model_dump(exclude_unset=True))
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        return monitor.settings_view()

    @app.post("/api/proxies/webshare/test")
    def proxy_webshare_test() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"test": monitor.test_webshare()}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/manual-instances")
    def proxy_manual_instances() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        return {"instances": monitor.manual_instances_view()}

    @app.put("/api/proxies/manual-instances")
    def proxy_manual_instances_update(
        payload: ProxyManualInstancesUpdate,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            instances = monitor.update_manual_instances(
                [item.model_dump() for item in payload.instances]
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        return {"instances": instances}

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            **identity_fields(),
            "tasks": len(store.list_tasks()),
            "max_tasks": max_tasks if manage_worker else None,
            "max_browser_tasks": max_browser_tasks if manage_worker else None,
            "rules_configured": rules is not None and rules.is_dir(),
            "builds_readable": build_manager is not None,
            "builds_available": (
                build_manager is not None
                and not builds_disabled
                and not read_only
            ),
        }

    @app.get(DEV_IDENTITY_PATH, include_in_schema=False)
    def dev_identity(request: Request) -> dict[str, Any]:
        if not _client_is_loopback(request):
            raise _error("NOT_FOUND", "not found", 404)
        return {"status": "ok", "version": __version__, **identity_fields()}

    @app.get("/api/rules")
    def list_rules() -> dict[str, Any]:
        return {
            "configured": rules is not None and rules.is_dir(),
            "items": _rule_entries(rules),
        }

    @app.get("/api/tasks")
    def list_tasks(
        state: Annotated[list[str] | None, Query()] = None,
        task_type: Annotated[str | None, Query()] = None,
        site_key: Annotated[str | None, Query(max_length=200)] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
        include_archived: Annotated[bool, Query()] = False,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        sort: Annotated[str | None, Query(max_length=40)] = None,
        order: Annotated[str, Query(pattern="^(asc|desc)$")] = "asc",
    ) -> dict[str, Any]:
        tasks = store.list_tasks(set(state) if state else None)
        tasks = [
            task
            for task in tasks
            if include_archived or task.archived_at is None
        ]
        if task_type:
            tasks = [task for task in tasks if task.task_type == task_type]
        if site_key:
            tasks = [
                task
                for task in tasks
                if (task.site_key or task.plan_id) == site_key
            ]
        if q:
            needle = q.strip().casefold()
            if needle:
                tasks = [
                    task
                    for task in tasks
                    if needle
                    in " ".join(
                        filter(
                            None,
                            [
                                task.task_id,
                                task.site_key,
                                task.plan_id,
                            ],
                        )
                    ).casefold()
                ]
        total = len(tasks)
        sort_keys = {"task", "state", "results", "coverage", "quality", "updated"}
        if sort in sort_keys:
            # Sorting by a computed field needs the summary for every task in
            # the filtered set; the task list is a local, bounded workspace.
            items = [_summary(store, task, root) for task in tasks]
            items.sort(
                key=lambda item: _task_sort_value(item, sort),
                reverse=order == "desc",
            )
            return {"total": total, "items": items[offset : offset + limit]}
        return {
            "total": total,
            "items": [_summary(store, task, root) for task in tasks[offset : offset + limit]],
        }

    @app.post("/api/tasks", status_code=201)
    def create_task(payload: CreateTaskRequest) -> JSONResponse:
        if rules is None or not rules.is_dir():
            raise _error("RULES_NOT_CONFIGURED", "serve --rules-dir is not set", 400)
        entries = _rule_entries(rules)
        matches = [
            entry
            for entry in entries
            if entry.get("rule_id") == payload.rule_id
            and entry.get("rule_version") == payload.rule_version
        ]
        if not matches:
            raise _error("NOT_FOUND", "rule package not found", 404)
        if len(matches) != 1 or not matches[0]["valid"]:
            raise _error("INVALID_RULE", "rule package is invalid or duplicated", 400)
        entry = matches[0]
        if payload.task_type not in entry["task_types"]:
            raise _error(
                "INVALID_TASK_TYPE",
                f"rule does not support {payload.task_type}",
                400,
            )
        try:
            rule = load_rule(rules / str(entry["path"]))
            collection_policy = load_collection_policy(store)
            rate_policy = {
                **default_rate_overrides(collection_policy),
                **load_policies(store).get(
                    normalize_domain(rule.entry_url),
                    {},
                ),
            }
            task = build_task(
                rule_path=rules / str(entry["path"]),
                task_id=new_web_task_id(rule.entry_url),
                task_type=payload.task_type,
                max_urls=payload.limits.max_urls,
                max_products=payload.limits.max_products,
                max_seconds=payload.limits.max_seconds,
                max_attempts=(
                    rate_policy["max_attempts"]
                    if rate_policy.get("max_attempts") is not None
                    else payload.limits.max_attempts
                ),
                proxy=payload.proxy,
                concurrency=rate_policy.get("concurrency"),
                delay_ms=rate_policy.get("delay_ms"),
                retry_backoff_ms=rate_policy.get("backoff_ms"),
                rate_policy=rate_policy,
            )
        except (RuleError, ContractError) as exc:
            raise _error("INVALID_RULE", str(exc), 400) from exc
        retired = _retired_site_rule(
            store, site_key=task.site_key, rule_id=task.plan_id
        )
        if retired is not None:
            raise _error(
                "SITE_RULE_RETIRED",
                f"站点规则已停用：{retired.rule_id}@{retired.rule_version}",
                409,
            )
        request_json = json.dumps(
            payload.model_dump(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        try:
            task, created = store.create_task_idempotent(
                task,
                payload.request_id,
                request_json,
            )
        except RequestConflictError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        except ValueError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return JSONResponse(
            status_code=201 if created else 200,
            content={"created": created, "task": _summary(store, task, root)},
        )

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str) -> dict[str, Any]:
        task = require_task(task_id)
        payload = _summary(store, task, root)
        payload["workbench"] = _task_workbench_context(store, task)
        return payload

    @app.get("/api/tasks/{task_id}/analysis")
    def get_task_analysis(
        task_id: str,
        request: Request,
        window_seconds: Annotated[int | None, Query(ge=60, le=30 * 24 * 3600)] = None,
        bucket_seconds: Annotated[int | None, Query(ge=60, le=3600)] = None,
        start: Annotated[datetime | None, Query()] = None,
        end: Annotated[datetime | None, Query()] = None,
    ) -> Response:
        task = require_task(task_id)
        start = _utc_datetime(start)
        end = _utc_datetime(end)
        if start is not None and end is not None and start >= end:
            raise _error("INVALID_RANGE", "analysis start must be before end", 400)
        if start is not None or end is not None:
            window_seconds = None
        result = _current_task_result(task, root)
        counts = _counts(store, task, result)
        task_dir = root / task.task_id
        fingerprint = analysis_fingerprint(
            task,
            task_dir,
            counts=counts,
            window_seconds=window_seconds,
            bucket_seconds=bucket_seconds,
            start=start,
            end=end,
        )
        etag = analysis_etag(fingerprint)
        terminal = task.state in {"FINISHED", "CANCELLED"}
        headers = {
            "ETag": etag,
            "Cache-Control": "private, max-age=15" if terminal else "no-store",
        }
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        payload = build_analysis_cached(
            task,
            task_dir,
            counts=counts,
            result=result,
            window_seconds=window_seconds,
            bucket_seconds=bucket_seconds,
            start=start,
            end=end,
        )
        return JSONResponse(content=payload, headers=headers)

    @app.get("/api/tasks/{task_id}/discovery")
    def get_task_discovery(task_id: str) -> dict[str, Any]:
        task = require_task(task_id)
        return build_discovery_payload(task, store, root / task.task_id)

    @app.get("/api/tasks/{task_id}/requests")
    def list_task_requests(
        task_id: str,
        request: Request,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        level: Annotated[str, Query(pattern="^(all|errors|retry|429)$")] = "all",
        q: Annotated[str | None, Query(max_length=2048)] = None,
        filter: Annotated[str | None, Query(max_length=MAX_FILTER_BYTES)] = None,
        match: Annotated[str, Query(pattern="^(all|any)$")] = "all",
        order: Annotated[str, Query(pattern="^(desc|asc)$")] = "desc",
    ) -> Response:
        task = require_task(task_id)
        try:
            filters = parse_request_filters(filter)
        except RequestFilterError as exc:
            raise _error("INVALID_FILTER", str(exc), 400) from exc
        task_dir = root / task.task_id
        path = task_dir / "requests.ndjson"
        page = read_request_page(
            path,
            limit=limit,
            offset=offset,
            level=level,
            query=q,
            filters=filters,
            match=match,
            order=order,
        )
        if (
            page["reason"] == "legacy"
            and task.state in {"DRAFT", "QUEUED"}
            and not task.started_at
        ):
            page["reason"] = "not_started"
        fingerprint = request_log_fingerprint(
            path,
            limit=limit,
            offset=offset,
            level=level,
            query=q,
            filters=filter,
            match=match,
            order=order,
            state=task.state,
            updated_at=task.updated_at,
        )
        etag = request_log_etag(fingerprint)
        terminal = task.state in {"FINISHED", "CANCELLED"}
        headers = {
            "ETag": etag,
            "Cache-Control": "private, max-age=15" if terminal else "no-store",
        }
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        payload = {
            "task_id": task.task_id,
            "state": task.state,
            "live": not terminal,
            **page,
        }
        return JSONResponse(content=payload, headers=headers)

    @app.get("/api/tasks/{task_id}/csv")
    def preview_task_csv(
        task_id: str,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        q: Annotated[str | None, Query(max_length=200)] = None,
        field: Annotated[
            Literal[
                "all",
                "name",
                "source_url",
                "brand",
                "category",
                "description_html",
                "attributes",
            ],
            Query(),
        ] = "all",
        missing: Annotated[str | None, Query(max_length=60)] = None,
        sort: Annotated[
            Literal["source", "name", "price_amount", "brand", "category"],
            Query(),
        ] = "source",
        order: Annotated[Literal["asc", "desc"], Query()] = "asc",
    ) -> dict[str, Any]:
        task = require_task(task_id)
        columns, rows, source = _read_task_products(task, root)
        facets = _csv_facets(rows)
        try:
            missing_fields = _parse_missing_filters(missing)
        except ValueError as exc:
            raise _error("INVALID_MISSING_FILTER", str(exc), 400) from exc
        needle = _search_text((q or "").strip())
        filtered = rows
        if needle:
            filtered = [
                row
                for row in filtered
                if needle in _row_search_haystack(row, field)
            ]
        if missing_fields:
            filtered = [
                row
                for row in filtered
                if any(
                    _missing_flags(row)[name]
                    for name in missing_fields
                )
            ]
        filtered = _sort_csv_rows(filtered, sort, order)
        return {
            "task_id": task.task_id,
            "state": task.state,
            "live": task.state not in {"FINISHED", "CANCELLED"},
            "columns": columns,
            "rows": filtered[offset : offset + limit],
            "total": len(rows),
            "matched_total": len(filtered),
            "source": source,
            "facets": facets,
        }

    @app.get("/api/tasks/{task_id}/url-status")
    def task_url_status(
        task_id: str,
        url: Annotated[str, Query(min_length=4, max_length=2048)],
    ) -> dict[str, Any]:
        task = require_task(task_id)
        try:
            normalized, url_keys = _lookup_url_variants(url)
        except ValueError as exc:
            raise _error("INVALID_URL", str(exc), 400) from exc
        terminal = task.state in {"FINISHED", "CANCELLED"}
        items_available = task.details_cleared_at is None
        items = store.items(task_id) if items_available else []
        item_matches: list[dict[str, Any]] = []
        matched_source_keys: set[str] = set()
        for item in items:
            if not _item_lookup_keys(item) & url_keys:
                continue
            item_matches.append(_compact_item_match(item))
            if item.item_type != "product" or item.state != "DONE":
                continue
            for value in _item_url_values(item):
                if value:
                    matched_source_keys.update(_lookup_url_keys(str(value)))
        csv_available = False
        source: str | None = None
        csv_matches: list[dict[str, Any]] = []
        if task.results_cleared_at is None:
            _, all_rows, source = _read_task_products(task, root)
            csv_available = source is not None
            if csv_available:
                csv_keys = url_keys | matched_source_keys
                for index, row in enumerate(all_rows):
                    row_keys = _lookup_url_keys(
                        str(row.get("source_url") or "")
                    )
                    if row_keys & csv_keys:
                        csv_matches.append(_compact_csv_match(row, index))
        status = _url_lookup_status(
            csv_matched=bool(csv_matches),
            item_matches=item_matches,
            csv_available=csv_available,
            items_available=items_available,
        )
        notes: list[str] = []
        if task.results_cleared_at:
            notes.append("results_cleared")
        if task.details_cleared_at:
            notes.append("details_cleared")
        if status == "done_without_row" and not terminal:
            notes.append("row_pending")
        if normalized != str(url or "").strip():
            notes.append("url_normalized")
        return {
            "task_id": task.task_id,
            "state": task.state,
            "live": not terminal,
            "url": str(url or "").strip(),
            "normalized_url": normalized,
            "status": status,
            "notes": notes,
            "csv": {
                "available": csv_available,
                "source": source,
                "match_total": len(csv_matches),
                "matches": csv_matches[:10],
            },
            "items": {
                "available": items_available,
                "match_total": len(item_matches),
                "matches": item_matches[:10],
            },
        }

    @app.get("/api/tasks/{task_id}/download/{kind}")
    def download_task_data(
        task_id: str,
        kind: Literal["csv", "jsonl", "summary"],
    ) -> Response:
        task = require_task(task_id)
        task_dir = _task_output_dir(root, task_id)
        if task.results_cleared_at and kind in {"csv", "jsonl"}:
            raise _error(
                "RESULTS_CLEARED",
                "采集结果已清理，CSV 和原始数据不可用；运行摘要仍可下载",
                409,
            )
        if task.output.get("recovery_export_pending") and kind in {"csv", "jsonl"}:
            raise _error(
                "EXPORT_NOT_READY",
                "正在恢复已采数据，恢复完成后可下载",
                409,
            )
        if kind == "summary":
            if task.state not in {"FINISHED", "CANCELLED"}:
                raise _error("DATA_NOT_READY", "运行结束后才会生成运行摘要", 409)
            path = task_dir / "task-result.json"
            if not path.is_file():
                raise _error("NOT_FOUND", "运行摘要不存在", 404)
            return FileResponse(
                path,
                media_type="application/json",
                filename=_safe_artifact_name(task, "summary", ".json"),
                headers={"Cache-Control": "no-store"},
            )
        if kind == "jsonl":
            if task.task_type == "discovery":
                raise _error(
                    "DATA_NOT_AVAILABLE",
                    "发现型运行没有商品原始数据",
                    409,
                )
            path = task_dir / "products.jsonl"
            if not path.is_file():
                raise _error("NOT_FOUND", "还没有原始采集数据", 404)
            return FileResponse(
                path,
                media_type="application/x-ndjson",
                filename=_safe_artifact_name(task, "products", ".jsonl"),
                headers={"Cache-Control": "no-store"},
            )
        if task.task_type == "discovery":
            path = task_dir / "urls.csv"
            if not path.is_file():
                raise _error("NOT_FOUND", "发现型运行还没有 URL CSV", 404)
            return FileResponse(
                path,
                media_type="text/csv",
                filename=_safe_artifact_name(task, "urls", ".csv"),
                headers={"Cache-Control": "no-store"},
            )
        path = task_dir / "products.csv"
        if path.is_file():
            return FileResponse(
                path,
                media_type="text/csv",
                filename=_safe_artifact_name(task, "products", ".csv"),
                headers={"Cache-Control": "no-store"},
            )
        path = task_dir / "products.jsonl"
        if not path.is_file():
            raise _error("NOT_FOUND", "还没有可下载的采集数据", 404)
        content = _render_products_csv(_read_jsonl_records(path))
        return Response(
            content=content.encode("utf-8"),
            media_type="text/csv",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{_safe_artifact_name(task, "products", ".csv")}"'
                ),
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/tasks/{task_id}/data-directory")
    def get_task_data_directory(task_id: str, request: Request) -> dict[str, Any]:
        require_task(task_id)
        path = _task_output_dir(root, task_id)
        exists = path.is_dir()
        supported, reason = _directory_open_supported()
        local = _is_loopback_client(request)
        if not local:
            reason = "仅能在运行服务的主机上打开目录；可复制路径后在文件管理器中打开"
        elif not supported:
            reason = reason or "当前系统没有可用的目录打开程序"
        elif not exists:
            reason = "运行数据目录不存在；可能已被清理"
        else:
            reason = None
        return {
            "task_id": task_id,
            "path": str(path),
            "exists": exists,
            "openable": local and supported and exists,
            "reason": reason,
        }

    @app.post("/api/tasks/{task_id}/open-directory")
    def open_task_data_directory(task_id: str, request: Request) -> dict[str, Any]:
        require_task(task_id)
        path = _task_output_dir(root, task_id)
        if not _is_loopback_client(request):
            raise _error(
                "LOCAL_ONLY",
                "仅能在运行服务的主机上打开数据目录；可复制路径后在文件管理器中打开",
                403,
                {"path": str(path)},
            )
        supported, reason = _directory_open_supported()
        if not supported:
            raise _error(
                "OPEN_DIRECTORY_UNAVAILABLE",
                reason or "当前系统不能打开目录",
                501,
                {"path": str(path)},
            )
        if not path.is_dir():
            raise _error(
                "DATA_DIRECTORY_MISSING",
                "运行数据目录不存在；可能已被清理",
                404,
                {"path": str(path)},
            )
        try:
            _open_directory_in_file_manager(path)
        except OSError as exc:
            raise _error(
                "OPEN_DIRECTORY_FAILED",
                f"打开数据目录失败：{exc}",
                500,
                {"path": str(path)},
            ) from exc
        return {"opened": True, "path": str(path)}

    @app.get("/api/tasks/{task_id}/items")
    def list_items(
        task_id: str,
        kind: Annotated[str, Query(pattern="^(url|product)$")] = "product",
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        state: Annotated[str | None, Query(max_length=20)] = None,
        order: Annotated[str, Query(pattern="^(asc|desc)$")] = "asc",
        include_description: bool = False,
        source_url: Annotated[str | None, Query(max_length=2048)] = None,
        source: Annotated[str | None, Query(max_length=100)] = None,
    ) -> dict[str, Any]:
        task = require_task(task_id)
        item_type = "navigation" if kind == "url" else "product"
        items = store.items(task_id, item_type)
        source_counts = store.item_source_counts(task_id, item_type)
        if source:
            items = [item for item in items if item.discovered_from == source]
        if source_url:
            wanted_keys = _lookup_url_keys(source_url)
            items = [
                item for item in items if _item_lookup_keys(item) & wanted_keys
            ]
        if state:
            wanted = state.strip().upper()
            items = [item for item in items if item.state == wanted]
        if order == "desc":
            items = list(reversed(items))
        product_index = (
            _product_row_index(task, root)
            if include_description and item_type == "product"
            else None
        )
        return {
            "total": len(items),
            "sources": source_counts,
            "items": [
                _item_payload(item, product_index)
                for item in items[offset : offset + limit]
            ],
        }

    @app.get("/api/media/image")
    def media_image(
        url: Annotated[str, Query(min_length=1, max_length=2048)],
        task_id: Annotated[str | None, Query(max_length=100)] = None,
    ) -> Response:
        task_proxy: str | None = None
        if task_id:
            task = require_task(task_id)
            task_proxy = str(task.input.get("proxy") or "").strip() or None
        setting = load_image_proxy(store)
        attempts = image_proxy_attempts(
            mode=str(setting["mode"]),
            task_proxy=task_proxy,
            service_proxy=proxy,
            system_proxy=setting.get("proxy"),
        )
        try:
            content, content_type = fetch_image_with_attempts(url, attempts)
        except ImageProxyUrlError as exc:
            raise _error("INVALID_IMAGE_URL", str(exc), 400) from exc
        except ImageProxyError as exc:
            logger.warning(
                "image proxy failed: task=%s host=%s attempts=%s",
                task_id or "none",
                urlsplit(url).hostname or "unknown",
                exc.attempts,
            )
            raise _error("IMAGE_FETCH_FAILED", str(exc), 502) from exc
        return Response(
            content=content,
            media_type=content_type,
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/page-preview")
    def page_preview(
        request: Request,
        response: Response,
        url: Annotated[str, Query(min_length=1, max_length=2048)],
        task_id: Annotated[str | None, Query(max_length=100)] = None,
        source: Annotated[Literal["auto", "live", "archive"], Query()] = "auto",
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        task = require_task(task_id) if task_id else None
        try:
            validate_page_url(url)
        except PagePreviewUrlError as exc:
            raise _error("INVALID_PAGE_URL", str(exc), 400) from exc
        archive_root = (
            resolve_archive_root(task, root) if task is not None else root / "archive"
        )
        archive_meta = read_archive_meta(archive_root, url)
        archived = None
        if source in {"auto", "archive"}:
            try:
                archived = load_archived_page(archive_root, url)
            except PagePreviewTooLargeError as exc:
                if source == "archive":
                    raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
                archived = None
            if archived is None and source == "archive":
                raise _error(
                    "ARCHIVE_MISS",
                    "该 URL 没有可用的抓取时存档",
                    404,
                )
        if archived is not None:
            try:
                page_html, title = sanitize_page_html(
                    archived.body,
                    base_url=archived.final_url,
                )
            except PagePreviewTooLargeError as exc:
                raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
            return {
                "url": url,
                "final_url": archived.final_url,
                "title": title,
                "strategy": "source",
                "origin": "archive",
                "frame_allowed": False,
                "frame_block_reason": None,
                "http_status": archived.status,
                "content_type": archived.content_type or None,
                "proxy_route": None,
                "fetched_at": archived.fetched_at,
                "bytes": len(archived.body),
                "html": page_html,
                "archive_available": True,
                "archive": archive_payload(
                    {
                        "fetched_at": archived.fetched_at,
                        "status": archived.status,
                        "task_id": archived.task_id,
                    }
                ),
            }

        setting = load_image_proxy(store)
        task_proxy = None
        if task is not None:
            task_proxy = str(task.input.get("proxy") or "").strip() or None
        attempts = image_proxy_attempts(
            mode=str(setting["mode"]),
            task_proxy=task_proxy,
            service_proxy=proxy,
            system_proxy=setting.get("proxy"),
        )
        try:
            page, attempt = fetch_page_with_attempts(url, attempts)
        except PagePreviewUrlError as exc:
            raise _error("INVALID_PAGE_URL", str(exc), 400) from exc
        except PagePreviewTypeError as exc:
            raise _error("PAGE_TYPE_UNSUPPORTED", str(exc), 415) from exc
        except PagePreviewTooLargeError as exc:
            raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
        except PagePreviewError as exc:
            logger.warning(
                "page preview failed: task=%s host=%s attempts=%s",
                task_id or "none",
                urlsplit(url).hostname or "unknown",
                exc.attempts,
            )
            raise _error("PAGE_FETCH_FAILED", str(exc), 502) from exc
        block = frame_block_reason(
            page.headers,
            frame_origin=str(request.base_url).rstrip("/"),
            page_url=page.final_url,
        )
        try:
            page_html, title = sanitize_page_html(page.body, base_url=page.final_url)
        except PagePreviewTooLargeError as exc:
            raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
        return {
            "url": url,
            "final_url": page.final_url,
            "title": title,
            "strategy": "frame" if block is None and attempt.proxy is None else "source",
            "origin": "live",
            "frame_allowed": block is None,
            "frame_block_reason": block,
            "http_status": page.status,
            "content_type": page.content_type or None,
            "proxy_route": attempt.source,
            "fetched_at": preview_timestamp(),
            "bytes": len(page.body),
            "html": page_html,
            "archive_available": archive_meta is not None,
            "archive": archive_payload(archive_meta),
        }

    @app.post("/api/tasks/{task_id}/start", status_code=202)
    def start_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "start")

    @app.post("/api/tasks/{task_id}/pause", status_code=202)
    def pause_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "pause")

    @app.post("/api/tasks/{task_id}/resume", status_code=202)
    def resume_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "resume")

    @app.post("/api/tasks/{task_id}/cancel", status_code=202)
    def cancel_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "cancel")

    @app.post("/api/tasks/{task_id}/archive", status_code=202)
    def archive_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "archive")

    @app.post("/api/tasks/{task_id}/restore", status_code=202)
    def restore_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "restore")

    @app.post("/api/tasks/bulk/control", status_code=202)
    def bulk_task_control(payload: BulkTaskControlRequest) -> dict[str, Any]:
        task_ids = list(dict.fromkeys(item for item in payload.task_ids if item))
        if not task_ids:
            raise _error("INVALID_CONTROL_TARGET", "task_ids 不能为空", 400)
        items: list[dict[str, Any]] = []
        succeeded = 0
        skipped = 0
        failed = 0
        for task_id in task_ids:
            if payload.action == "resume":
                current = store.get_task(task_id)
                if current is not None and current.state == "PAUSED":
                    gate_error = _proxy_gate_error(current.input.get("proxy"))
                    if gate_error is not None:
                        failed += 1
                        items.append(
                            {
                                "task_id": task_id,
                                "ok": False,
                                "code": gate_error.code,
                                "message": gate_error.message,
                                "details": gate_error.details,
                            }
                        )
                        continue
            try:
                task = getattr(store, f"request_{payload.action}")(task_id)
            except TaskNotFoundError as exc:
                failed += 1
                items.append(
                    {
                        "task_id": task_id,
                        "ok": False,
                        "code": "NOT_FOUND",
                        "message": str(exc),
                    }
                )
                continue
            except TaskTransitionError as exc:
                skipped += 1
                items.append(
                    {
                        "task_id": task_id,
                        "ok": False,
                        "code": "INVALID_STATE",
                        "message": str(exc),
                    }
                )
                continue
            succeeded += 1
            items.append(
                {
                    "task_id": task.task_id,
                    "ok": True,
                    "state": task.state,
                    "outcome": task.outcome,
                    "archived_at": task.archived_at,
                    "updated_at": task.updated_at,
                }
            )
        return {
            "action": payload.action,
            "items": items,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        }

    @app.get("/api/tasks/{task_id}/events")
    async def task_events(
        task_id: str,
        request: Request,
        after: Annotated[int | None, Query(ge=0)] = None,
    ) -> StreamingResponse:
        require_task(task_id)
        header_value = request.headers.get("last-event-id", "")
        try:
            header_after = int(header_value) if header_value.strip() else None
        except ValueError:
            header_after = None
        cursor = max(
            (value for value in (after, header_after) if value is not None),
            default=None,
        )

        async def stream() -> Any:
            yield _sse("snapshot", _summary(store, require_task(task_id), root))
            path = root / task_id / "events.ndjson"
            request_path = root / task_id / "requests.ndjson"
            if cursor is None:
                cursor_seq = _event_log_page(path, limit=1)["total"]
            else:
                cursor_seq = cursor
            last_heartbeat = time.monotonic()
            while True:
                page = _event_log_page(path, after=cursor_seq, limit=500)
                if page["total"] < cursor_seq:
                    cursor_seq = 0
                    yield _sse("reset", {"reason": "events_reset"})
                    continue
                for item in enrich_event_items(request_path, page["items"]):
                    yield _sse(
                        "update",
                        {key: value for key, value in item.items() if key != "seq"},
                        item["seq"],
                    )
                if page["newest_seq"] is not None:
                    cursor_seq = max(cursor_seq, int(page["newest_seq"]))
                current = store.get_task(task_id)
                if current is None:
                    break
                if current.state in {"FINISHED", "CANCELLED"}:
                    final = _event_log_page(path, after=cursor_seq, limit=500)
                    for item in enrich_event_items(request_path, final["items"]):
                        yield _sse(
                            "update",
                            {key: value for key, value in item.items() if key != "seq"},
                            item["seq"],
                        )
                    yield _sse("end", {"state": current.state})
                    break
                if time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()
                await asyncio.sleep(0.5)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/tasks/{task_id}/events/history")
    def task_events_history(
        task_id: str,
        tail: Annotated[int | None, Query(ge=1, le=500)] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 500,
        before: Annotated[int | None, Query(ge=1)] = None,
        after: Annotated[int | None, Query(ge=0)] = None,
    ) -> dict[str, Any]:
        require_task(task_id)
        if before is not None and after is not None:
            raise _error(
                "BAD_REQUEST", "before and after cannot be used together", 400
            )
        page = _event_log_page(
            root / task_id / "events.ndjson",
            limit=limit,
            tail=tail,
            before=before,
            after=after,
        )
        page["items"] = enrich_event_items(
            root / task_id / "requests.ndjson", page["items"]
        )
        return page

    def _task_export_response(
        task: Task,
        partial: bool,
        extra: dict[str, Any] | None = None,
    ) -> Response:
        task_id = task.task_id
        if task.output.get("recovery_export_pending"):
            raise _error("EXPORT_NOT_READY", "正在恢复已采数据，恢复完成后可导出", 409)
        if task.state not in {"FINISHED", "CANCELLED"} and not partial:
            raise _error("EXPORT_NOT_READY", "task is not finished; use partial=true", 409)
        run_dir = (root / task_id).resolve()
        if not run_dir.is_dir():
            raise _error("NOT_FOUND", f"no output directory for task: {task_id}", 404)
        buffer = io.BytesIO()
        written = 0
        summary = _summary(store, task, root)
        validity = summary["result_validity"]
        warning = None
        if validity != "CURRENT":
            warning = (
                f"结果有效性为 {validity}：{summary['result_validity_reason']}；"
                "此包仅用于历史对照，不代表站点当前生效规则下的结果。"
            )
        export_payload: dict[str, Any] = {
            "exported_at": utc_now(),
            "task_id": task.task_id,
            "site_key": task.site_key,
            "rule_id": task.plan_id,
            "rule_version": task.plan_version,
            "rule_sha256": task.rule_sha256,
            "result_validity": validity,
            "result_validity_reason": summary["result_validity_reason"],
            "warning": warning,
        }
        if extra:
            export_payload.update(extra)
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, path in task_export_files(task_id):
                if name == "task-result.json":
                    try:
                        payload = json.loads(path.read_text(encoding="utf-8-sig"))
                    except (OSError, json.JSONDecodeError):
                        archive.write(path, arcname=name)
                    else:
                        payload = normalize_quality_exception_statuses(payload)
                        archive.writestr(
                            name,
                            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                        )
                else:
                    archive.write(path, arcname=name)
                written += 1
            archive.writestr(
                "export.json",
                json.dumps(export_payload, ensure_ascii=False, indent=2),
            )
        if written == 0:
            raise _error("NOT_FOUND", "no exportable files", 404)
        headers = {"Content-Disposition": f'attachment; filename="{_safe_filename(task)}"'}
        return Response(
            content=buffer.getvalue(),
            media_type="application/zip",
            headers=headers,
        )

    @app.get("/api/tasks/{task_id}/export")
    def export_task(task_id: str, partial: bool = False) -> Response:
        return _task_export_response(require_task(task_id), partial)

    @app.post(
        "/api/tasks/{task_id}/feedback",
        status_code=201,
        response_model=FeedbackCreateResponse,
        responses={200: {"model": FeedbackCreateResponse}},
    )
    def create_task_feedback(
        task_id: str, payload: FeedbackCreateRequest, response: Response
    ) -> FeedbackCreateResponse:
        task = require_task(task_id)
        if task.state not in {
            "QUEUED",
            "RUNNING",
            "PAUSING",
            "PAUSED",
            "FINISHED",
            "CANCELLED",
        }:
            raise _error(
                "INVALID_TASK_STATE",
                "feedback requires a queued, running, paused, finished or cancelled task",
                409,
            )
        terminal = task.state in {"FINISHED", "CANCELLED"}
        samples = [sample.strip() for sample in payload.samples]
        if any(not sample or not _valid_http_url(sample) for sample in samples):
            raise _error(
                "VALIDATION_ERROR",
                "samples must be non-empty http or https URLs",
                400,
            )
        expectation = payload.expectation.strip()
        if not expectation:
            raise _error("VALIDATION_ERROR", "expectation must not be empty", 400)
        if not samples and payload.category not in {"BUSINESS_EXPECTATION", "OTHER"}:
            raise _error(
                "VALIDATION_ERROR",
                "this category requires at least one sample URL",
                400,
            )
        now = utc_now()
        request_json = json.dumps(
            {"task_id": task_id, **payload.model_dump()},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        feedback = QualityFeedback(
            feedback_id=f"fb-{uuid.uuid4().hex[:12]}",
            request_id=payload.request_id,
            task_id=task_id,
            category=payload.category,
            expectation=expectation,
            site_key=task.site_key,
            rule_id=task.plan_id,
            rule_version=task.plan_version,
            rule_sha256=_rule_sha256(rules, task.rule_path),
            samples=samples,
            note=payload.note,
            scope=payload.scope or "Task-scoped review.",
            applies_to="CURRENT_RUN" if terminal else "NEXT_RUN",
            created_by=payload.created_by or "local-user",
            created_at=now,
            updated_at=now,
            request_json=request_json,
        )
        try:
            record, created = store.create_feedback(feedback)
        except FeedbackRequestConflictError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        response.status_code = 201 if created else 200
        return FeedbackCreateResponse(
            created=created,
            feedback=_feedback_payload(
                record,
                active_repair_build_id=store.find_active_repair_build(record.site_key),
            ),
        )

    @app.get(
        "/api/tasks/{task_id}/feedback",
        response_model=FeedbackListResponse,
    )
    def list_task_feedback(
        task_id: str,
        status: Annotated[str | None, Query(max_length=30)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> FeedbackListResponse:
        require_task(task_id)
        items, total = store.list_feedback(
            task_id=task_id,
            status=status.strip().upper() if status else None,
            limit=limit,
            offset=offset,
        )
        return FeedbackListResponse(
            total=total,
            items=_feedback_payloads(store, items),
        )

    @app.get("/api/feedback", response_model=FeedbackListResponse)
    def list_feedback(
        task_id: Annotated[str | None, Query(max_length=200)] = None,
        site_key: Annotated[str | None, Query(max_length=200)] = None,
        status: Annotated[str | None, Query(max_length=30)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> FeedbackListResponse:
        items, total = store.list_feedback(
            task_id=task_id,
            site_key=site_key,
            status=status.strip().upper() if status else None,
            limit=limit,
            offset=offset,
        )
        return FeedbackListResponse(
            total=total,
            items=_feedback_payloads(store, items),
        )

    @app.get("/api/feedback/{feedback_id}", response_model=FeedbackRecord)
    def get_feedback(feedback_id: str) -> FeedbackRecord:
        feedback = store.get_feedback(feedback_id)
        if feedback is None:
            raise _error("FEEDBACK_NOT_FOUND", f"unknown feedback: {feedback_id}", 404)
        return _feedback_payloads(store, [feedback])[0]

    @app.post(
        "/api/feedback/{feedback_id}/triage",
        response_model=FeedbackTriageResponse,
    )
    def triage_feedback(
        feedback_id: str, payload: FeedbackTriageRequest
    ) -> FeedbackTriageResponse:
        if payload.triage == "DUPLICATE":
            if not payload.duplicate_of:
                raise _error(
                    "VALIDATION_ERROR",
                    "duplicate_of is required for DUPLICATE triage",
                    400,
                )
            if payload.duplicate_of == feedback_id:
                raise _error(
                    "VALIDATION_ERROR",
                    "feedback cannot duplicate itself",
                    400,
                )
            if store.get_feedback(payload.duplicate_of) is None:
                raise _error(
                    "VALIDATION_ERROR",
                    f"unknown duplicate_of feedback: {payload.duplicate_of}",
                    400,
                )
        elif payload.duplicate_of:
            raise _error(
                "VALIDATION_ERROR",
                "duplicate_of is only allowed with DUPLICATE triage",
                400,
            )
        try:
            feedback = store.triage_feedback(
                feedback_id,
                triage=payload.triage,
                note=payload.note,
                duplicate_of=payload.duplicate_of,
                actor=payload.actor or "local-user",
            )
        except FeedbackNotFoundError as exc:
            raise _error("FEEDBACK_NOT_FOUND", str(exc), 404) from exc
        except FeedbackTransitionError as exc:
            raise _error("INVALID_FEEDBACK_STATE", str(exc), 409) from exc
        return FeedbackTriageResponse(feedback=_feedback_payload(feedback))

    @app.post("/api/feedback/bundle", response_model=FeedbackBundleResponse)
    def bundle_feedback(payload: FeedbackBundleRequest) -> FeedbackBundleResponse:
        result = _feedback_bundle(store, payload.feedback_ids)
        return FeedbackBundleResponse(
            can_repair=result["can_repair"],
            site_key=result["site_key"],
            rule=result["rule"],
            items=_feedback_payloads(store, result["items"]),
            blockers=result["blockers"],
        )

    @app.post("/api/feedback/{feedback_id}/repair", status_code=202)
    def repair_feedback(
        feedback_id: str, payload: FeedbackRepairRequest
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is not configured; start serve with --rules-dir",
                409,
            )
        if builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is disabled in read-only preview",
                409,
            )
        feedback = store.get_feedback(feedback_id)
        if feedback is None:
            raise _error("FEEDBACK_NOT_FOUND", f"unknown feedback: {feedback_id}", 404)
        existing_build = store.get_build_by_request_id(payload.request_id)
        if existing_build is not None:
            if (
                existing_build.feedback_id != feedback_id
                and feedback_id not in (existing_build.feedback_ids or [])
            ):
                raise _error(
                    "CONFLICT", "request_id belongs to another feedback", 409
                )
            return {
                "accepted": True,
                "build": build_manager.describe(existing_build.build_id),
                "feedback": _feedback_payloads(
                    store, [store.get_feedback(feedback_id) or feedback]
                )[0],
            }
        feedback_ids = list(
            dict.fromkeys([feedback_id, *payload.feedback_ids])
        )
        bundle = _feedback_bundle(store, feedback_ids)
        if not bundle["can_repair"]:
            raise _error(
                "FEEDBACK_BUNDLE_BLOCKED",
                "这些反馈不能合并到一次规则修复",
                409,
                {"blockers": bundle["blockers"]},
            )
        items: list[QualityFeedback] = bundle["items"]
        reference: QualityFeedback = items[0]
        busy = site_busy(reference.site_key)  # type: ignore[arg-type]
        if busy:
            raise _error("SITE_BUSY", "site has active work", 409, busy)
        origin_task_id = next(
            (
                run.node_id
                for run in store.list_workbench_task_runs()
                if run.task_id == reference.task_id
            ),
            None,
        )
        definition = (
            store.get_workbench_task_def(origin_task_id)
            if origin_task_id
            else None
        )
        if definition is not None:
            if not definition.rule_version or not definition.rule_path:
                raise _error(
                    "TASK_RULE_MISSING",
                    "任务还没有当前规则；请先完成接入或激活候选",
                    409,
                )
            active = store.get_rule_version(
                definition.rule_id, definition.rule_version
            )
        else:
            active = build_manager.ensure_site_rule(reference.site_key)  # type: ignore[arg-type]
        if active is None:
            raise _error(
                "RULE_NOT_ACTIVE",
                "任务或站点没有可用的当前规则",
                409,
            )
        try:
            target = _feedback_target(store, reference)
        except ValueError as exc:
            raise _error("INVALID_STATE", str(exc), 409) from exc
        _proxy_gate(target.proxy)
        reason = (payload.reason or "").strip()
        if not reason:
            reason = "；".join(
                f"{item.feedback_id}: {item.expectation}" for item in items
            )[:2000]
        for item in items:
            store.update_feedback(
                item.feedback_id,
                status="REPAIRING",
                triage=item.triage or "RULE_REPAIR",
                triage_source=item.triage_source or "repair",
            )
        try:
            record = build_manager.repair(
                target,
                reason=reason,
                max_products=payload.max_products,
                max_seconds=payload.max_seconds,
                max_total_seconds=payload.max_total_seconds,
                max_input_tokens=payload.max_input_tokens,
                max_output_tokens=payload.max_output_tokens,
                capture_reasoning=payload.capture_reasoning,
                repair_rounds=payload.repair_rounds,
                archive_mode=payload.archive_mode,
                archive_root=payload.archive_root,
                archive_sample_limit=payload.archive_sample_limit,
                archive_max_bytes=payload.archive_max_bytes,
                feedback_id=items[0].feedback_id,
                feedback_ids=[item.feedback_id for item in items],
                request_id=payload.request_id,
                model_ref=payload.model_ref,
                origin_task_id=origin_task_id,
            )
        except BuildError as exc:
            for item in items:
                store.update_feedback(item.feedback_id, status="TRIAGED")
            raise _error("BUILD_CONFLICT", str(exc), 409) from exc
        for item in items:
            store.update_feedback(
                item.feedback_id, repair_build_id=record.build_id
            )
        updated = store.get_feedback(items[0].feedback_id) or items[0]
        return {
            "accepted": True,
            "build": build_manager.describe(record.build_id),
            "feedback": _feedback_payloads(store, [updated])[0],
            "feedbacks": _feedback_payloads(
                store,
                [
                    store.get_feedback(item.feedback_id) or item
                    for item in items
                ],
            ),
        }

    @app.post("/api/feedback/{feedback_id}/rerun", status_code=202)
    def rerun_feedback(
        feedback_id: str, payload: FeedbackRerunRequest
    ) -> dict[str, Any]:
        if rules is None or not rules.is_dir():
            raise _error("RULES_NOT_CONFIGURED", "rules directory is not set", 400)
        feedback = store.get_feedback(feedback_id)
        if feedback is None:
            raise _error("FEEDBACK_NOT_FOUND", f"unknown feedback: {feedback_id}", 404)
        mapped_run = store.get_workbench_run(feedback.task_id)
        node_id = mapped_run.node_id if mapped_run is not None else None
        if node_id:
            definition = store.get_workbench_task_def(node_id)
            if (
                definition is None
                or definition.site_key != feedback.site_key
            ):
                node_id = None
        linked_ids = [feedback_id]
        if feedback.repair_build_id:
            repair_build = store.get_build(feedback.repair_build_id)
            if repair_build is not None:
                for candidate in [
                    repair_build.feedback_id,
                    *(repair_build.feedback_ids or []),
                ]:
                    if candidate and candidate not in linked_ids:
                        linked_ids.append(candidate)
        linked_feedbacks = [
            item
            for linked_id in linked_ids
            if (item := store.get_feedback(linked_id)) is not None
            and item.site_key == feedback.site_key
        ]
        request_json = json.dumps(
            {
                "feedback_id": feedback_id,
                "feedback_ids": [item.feedback_id for item in linked_feedbacks],
                **payload.model_dump(),
            },
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        )
        try:
            existing = store.get_task_request(payload.request_id, request_json)
        except RequestConflictError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        if existing is not None:
            return {
                "accepted": True, "created": False,
                "task": _summary(store, existing, root),
                "feedback": _feedback_payload(feedback),
                "feedbacks": _feedback_payloads(store, linked_feedbacks),
            }
        if feedback.status == "RERUN_PENDING":
            if not feedback.rerun_task_id:
                raise _error(
                    "INVALID_FEEDBACK_STATE",
                    "rerun task is missing",
                    409,
                )
            previous = store.get_task(feedback.rerun_task_id)
            if previous is None:
                raise _error(
                    "RERUN_TASK_MISSING",
                    "previous rerun task is missing",
                    409,
                )
            if previous.state not in {"FINISHED", "CANCELLED"}:
                raise _error(
                    "RERUN_IN_PROGRESS",
                    "previous rerun is still active",
                    409,
                    {"task_id": previous.task_id, "task_state": previous.state},
                )
            if previous.state == "FINISHED" and previous.outcome == "COMPLETED":
                raise _error(
                    "RERUN_READY_TO_ADOPT",
                    "previous rerun completed; adopt it instead of retrying",
                    409,
                    {"task_id": previous.task_id},
                )
            retry_ids = [
                item.feedback_id
                for item in linked_feedbacks
                if item.status == "RERUN_PENDING"
                and item.rerun_task_id == feedback.rerun_task_id
            ]
            if feedback.feedback_id not in retry_ids:
                retry_ids.insert(0, feedback.feedback_id)
            if not store.reset_failed_rerun(retry_ids, feedback.rerun_task_id):
                raise _error(
                    "INVALID_FEEDBACK_STATE",
                    "feedback is no longer waiting for this rerun",
                    409,
                )
            linked_feedbacks = [
                store.get_feedback(item.feedback_id) or item
                for item in linked_feedbacks
            ]
            feedback = store.get_feedback(feedback_id) or feedback
        if feedback.status != "AWAITING_RERUN":
            raise _error(
                "INVALID_FEEDBACK_STATE",
                f"feedback is {feedback.status}, expected AWAITING_RERUN",
                409,
            )
        rerun_feedbacks = [
            item for item in linked_feedbacks if item.status == "AWAITING_RERUN"
        ]
        if feedback.feedback_id not in {
            item.feedback_id for item in rerun_feedbacks
        }:
            rerun_feedbacks.insert(0, feedback)
        rerun_ids = [item.feedback_id for item in rerun_feedbacks]
        if not feedback.site_key:
            raise _error(
                "INVALID_STATE",
                "feedback has no site; create a task manually",
                409,
            )
        try:
            target = _feedback_target(store, feedback)
        except ValueError as exc:
            raise _error("INVALID_STATE", str(exc), 409) from exc
        active = ensure_site_rule(feedback.site_key)
        if active is None:
            raise _error("RULE_NOT_ACTIVE", "site has no active rule", 409)
        if active.retired_at:
            raise _error(
                "SITE_RULE_RETIRED",
                f"站点规则已停用：{active.rule_id}@{active.rule_version}",
                409,
            )
        busy = site_busy(feedback.site_key)
        if busy:
            raise _error("SITE_BUSY", "site has active work", 409, busy)
        rule_path = rules / active.path
        if not rule_path.is_file():
            raise _error("RULE_HASH_MISMATCH", "active rule file is missing", 409)
        task_id = new_web_task_id(target.domain)
        source = store.get_task(feedback.task_id)
        limits = payload.limits.model_dump()
        if target.collection_mode and source is not None:
            limits = {key: source.limits.get(key, value) for key, value in limits.items()}
            if (
                target_entry_mode(
                    load_rule(rule_path), target_entry(target.input_value)
                )
                is None
            ):
                raise _error(
                    "INVALID_STATE",
                    "active rule does not cover the requested entry",
                    409,
                )
        _proxy_gate(source.input.get("proxy") if source is not None else None)
        task = build_task(
            rule_path=rule_path,
            task_id=task_id,
            task_type="product",
            max_urls=limits["max_urls"],
            max_products=limits["max_products"],
            max_seconds=limits["max_seconds"],
            max_attempts=limits["max_attempts"],
            proxy=source.input.get("proxy") if source is not None else None,
            archive_mode=payload.archive_mode,
            archive_root=root / "archive",
        )
        task.site_key = feedback.site_key
        task.rule_sha256 = active.sha256
        active_version = store.get_rule_version(active.rule_id, active.rule_version)
        task.rule_package_sha256 = (
            active_version.package_sha256
            if active_version is not None and active_version.package_sha256
            else task.rule_package_sha256
        )
        task.input["feedback_id"] = feedback_id
        task.input["feedback_ids"] = rerun_ids
        task.state = "QUEUED"
        if source is not None:
            task.domain_key = source.domain_key
            task.market = source.market or task.market
            if mode := source.input.get("collection_mode"):
                task.input["collection_mode"] = mode
            if entry := source.input.get("target_entry"):
                task.input["target_entry"] = entry
        try:
            task, created = store.create_task_idempotent(
                task,
                payload.request_id,
                request_json,
                feedback_id=feedback_id,
                feedback_ids=rerun_ids,
                node_id=node_id,
            )
        except RequestConflictError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        except FeedbackTransitionError as exc:
            raise _error("INVALID_FEEDBACK_STATE", str(exc), 409) from exc
        except ValueError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        updated = store.get_feedback(feedback_id) or feedback
        return {
            "accepted": True,
            "created": created,
            "task": _summary(store, store.get_task(task.task_id) or task, root),
            "feedback": _feedback_payload(updated),
            "feedbacks": _feedback_payloads(
                store,
                [
                    store.get_feedback(item.feedback_id) or item
                    for item in rerun_feedbacks
                ],
            ),
        }

    @app.post("/api/feedback/{feedback_id}/resolve")
    def resolve_feedback(
        feedback_id: str, payload: FeedbackResolveRequest
    ) -> dict[str, Any]:
        feedback = store.get_feedback(feedback_id)
        if feedback is None:
            raise _error("FEEDBACK_NOT_FOUND", f"unknown feedback: {feedback_id}", 404)
        if payload.resolution == "RESOLVED":
            if feedback.status == "RERUN_PENDING":
                if not feedback.rerun_task_id:
                    raise _error(
                        "INVALID_FEEDBACK_STATE", "rerun task is missing", 409
                    )
                try:
                    updated = store.adopt_feedback_result(
                        feedback, note=payload.note, actor=payload.actor or "local-user"
                    )
                except FeedbackTransitionError as exc:
                    raise _error("INVALID_FEEDBACK_STATE", str(exc), 409) from exc
                return {"feedback": _feedback_payload(updated)}
            elif feedback.status == "TRIAGED" and feedback.triage in {
                "RUNTIME",
                "BUSINESS",
            }:
                pass
            else:
                raise _error(
                    "INVALID_FEEDBACK_STATE",
                    f"feedback is {feedback.status}; cannot resolve as RESOLVED",
                    409,
                )
            resolution = "RESOLVED"
        else:
            if feedback.status in {"RESOLVED", "WONTFIX"}:
                raise _error(
                    "INVALID_FEEDBACK_STATE", "feedback is already closed", 409
                )
            if feedback.status == "REPAIRING":
                raise _error(
                    "SITE_BUSY",
                    "repair build is still active; wait or cancel it first",
                    409,
                )
            resolution = "WONTFIX"
        updated = store.update_feedback(
            feedback_id,
            status=resolution,
            resolution=resolution,
            resolution_note=payload.note,
            resolved_by=payload.actor or "local-user",
            closed_at=utc_now(),
        )
        return {"feedback": _feedback_payload(updated)}

    @app.get(
        "/api/rules/{rule_id}/versions",
        response_model=RuleVersionListResponse,
    )
    def list_rule_versions(
        rule_id: str,
        status: Annotated[str | None, Query(max_length=30)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> RuleVersionListResponse:
        items, total = store.list_rule_versions(
            rule_id,
            status=status.strip().lower() if status else None,
            limit=limit,
            offset=offset,
        )
        return RuleVersionListResponse(
            total=total, items=[rule_version_payload(item) for item in items]
        )

    @app.get(
        "/api/rules/{rule_id}/versions/{rule_version}",
        response_model=RuleVersionRecord,
    )
    def get_rule_version(rule_id: str, rule_version: str) -> RuleVersionRecord:
        version = store.get_rule_version(rule_id, rule_version)
        if version is None:
            raise _error(
                "RULE_NOT_FOUND",
                f"unknown rule version: {rule_id}@{rule_version}",
                404,
            )
        build = (
            store.get_build(version.source_build_id)
            if version.source_build_id
            else None
        )
        return rule_version_payload(version, build)

    @app.get("/api/rules/{rule_id}/versions/{rule_version}/source")
    def get_rule_version_source(
        rule_id: str, rule_version: str
    ) -> dict[str, Any]:
        version = store.get_rule_version(rule_id, rule_version)
        if version is None:
            raise _error(
                "RULE_NOT_FOUND",
                f"unknown rule version: {rule_id}@{rule_version}",
                404,
            )
        return _rule_source_payload(
            rules,
            rule_id=version.rule_id,
            rule_version=version.rule_version,
            sha256=version.sha256,
            path=version.path,
            status=version.status,
            kind="candidate" if version.status == "candidate" else "current",
        )

    @app.post(
        "/api/rules/{rule_id}/versions/{rule_version}/reject",
        response_model=RuleVersionRecord,
    )
    def reject_rule_version(
        rule_id: str,
        rule_version: str,
        payload: RuleRejectRequest,
    ) -> RuleVersionRecord:
        try:
            version = store.reject_rule_version(
                rule_id,
                rule_version,
                reason=payload.reason,
                feedback_id=payload.feedback_id,
                retry=payload.retry,
                actor=payload.actor or "local-user",
            )
        except RuleVersionError as exc:
            raise rule_error(exc) from exc
        return rule_version_payload(version)

    @app.get(
        "/api/rules/{rule_id}/versions/{rule_version}/cleanup-preview",
        response_model=RuleVersionCleanupPreview,
    )
    def get_rule_cleanup_preview(
        rule_id: str,
        rule_version: str,
        purge_associated_runs: bool = False,
    ) -> RuleVersionCleanupPreview:
        try:
            return RuleVersionCleanupPreview.model_validate(
                _rule_cleanup_preview(
                    store,
                    rules,
                    rule_id,
                    rule_version,
                    purge_associated_runs=purge_associated_runs,
                )
            )
        except KeyError as exc:
            raise _error("RULE_NOT_FOUND", str(exc), 404) from exc

    @app.post(
        "/api/rules/{rule_id}/versions/{rule_version}/cleanup",
        response_model=RuleCleanupResult,
    )
    @app.post(
        "/api/rules/{rule_id}/versions/{rule_version}/purge",
        response_model=RuleCleanupResult,
    )
    def purge_rule_version(
        rule_id: str,
        rule_version: str,
        payload: RuleCleanupRequest,
    ) -> RuleCleanupResult:
        disposition = payload.disposition
        existing = store.get_rule_cleanup_by_request(payload.request_id)
        if existing is not None:
            if (
                existing["rule_id"] != rule_id
                or existing["rule_version"] != rule_version
            ):
                raise _error(
                    "RULE_CLEANUP_CONFLICT",
                    "request ID belongs to another rule cleanup",
                    409,
                )
            return RuleCleanupResult.model_validate(
                _finish_rule_cleanup(
                    store,
                    existing,
                    rules,
                    disposition=existing.get("disposition") or "purge",
                )
            )
        try:
            preview = _rule_cleanup_preview(
                store,
                rules,
                rule_id,
                rule_version,
                purge_associated_runs=payload.purge_associated_runs,
            )
        except KeyError as exc:
            raise _error("RULE_NOT_FOUND", str(exc), 404) from exc
        if not preview["can_purge"]:
            raise _error(
                "RULE_CLEANUP_BLOCKED",
                "规则版本仍被引用，不能清理",
                409,
                {"blockers": preview["blockers"]},
            )
        if disposition == "trash" and not payload.accept_trash:
            raise _error(
                "RULE_CLEANUP_CONFIRMATION_REQUIRED",
                "规则版本会移入回收站，请先确认",
                409,
                {"requires": ["accept_trash"]},
            )
        version = store.get_rule_version(rule_id, rule_version)
        if version is None:
            raise _error("RULE_NOT_FOUND", "rule version disappeared", 404)
        run_cleanup: dict[str, Any] | None = None
        associated_tasks = (
            store.list_rule_version_tasks(
                rule_id, rule_version, version.sha256
            )
            if payload.purge_associated_runs
            else []
        )
        if associated_tasks:
            if not payload.accept_run_purge:
                raise _error(
                    "RULE_RUN_CLEANUP_CONFIRMATION_REQUIRED",
                    "删除版本会同时永久删除关联运行，请先确认",
                    409,
                    {"requires": ["accept_run_purge"]},
                )
            run_cleanup = _run_rule_version_run_cleanup(
                store,
                root,
                rule_id,
                [rule_version],
                request_id=payload.request_id,
                reason=payload.reason,
            )
            try:
                preview = _rule_cleanup_preview(
                    store,
                    rules,
                    rule_id,
                    rule_version,
                    purge_associated_runs=True,
                )
            except KeyError as exc:
                raise _error("RULE_NOT_FOUND", str(exc), 404) from exc
            if not preview["can_purge"]:
                raise _error(
                    "RULE_CLEANUP_BLOCKED",
                    "关联运行已清理，但规则版本仍被其他对象引用",
                    409,
                    {"blockers": preview["blockers"], "run_cleanup": run_cleanup},
                )
        trash_id: str | None = None
        if disposition == "trash":
            settings = _trash_settings(store)
            item = store.create_trash_item(
                request_id=payload.request_id,
                kind="rule_version",
                label=f"{rule_id}@{rule_version}",
                payload=store.build_rule_trash_payload(rule_id, rule_version),
                files_path=None,
                bytes_count=0,
                process_bytes=0,
                expires_at=_trash_expires_at(settings["retention_days"]),
            )
            trash_id = item["trash_id"]
            moved = {"moved": False, "bytes": 0}
            if rules is not None:
                try:
                    moved = move_rule_file_to_trash(
                        rules, version.path, trash_id
                    )
                except (OSError, ValueError) as exc:
                    store.mark_trash_purged(trash_id)
                    raise _error(
                        "RULE_CLEANUP_FILES",
                        f"规则文件无法移入回收站：{exc}",
                        409,
                    ) from exc
            store.update_trash_item(
                trash_id,
                status="READY",
                files_path=trash_relative(trash_id),
                bytes_count=int(moved.get("bytes") or 0),
            )
        try:
            cleanup = store.purge_rule_version(
                rule_id,
                rule_version,
                request_id=payload.request_id,
                sha256=version.sha256,
                path=version.path,
                bytes_count=int(preview["bytes"]),
                references=preview["references"],
                actor=payload.actor or "local-user",
                reason=payload.reason,
                disposition=disposition,
                trash_id=trash_id,
            )
        except RuleVersionError as exc:
            if trash_id is not None:
                try:
                    if rules is not None and version.path:
                        move_rule_file_to_trash(
                            rules, version.path, trash_id
                        )
                except (OSError, ValueError):
                    logger.exception("failed to move rule file back")
                store.mark_trash_purged(trash_id)
            raise rule_error(exc) from exc
        payload_out = _finish_rule_cleanup(
            store, cleanup, rules, disposition=disposition
        )
        payload_out["run_cleanup"] = run_cleanup
        return RuleCleanupResult.model_validate(payload_out)

    @app.post(
        "/api/rules/{rule_id}/versions/runs-preview",
        response_model=RuleVersionRunsPreview,
    )
    def get_rule_version_runs_preview(
        rule_id: str, payload: RuleVersionRunsPreviewRequest
    ) -> RuleVersionRunsPreview:
        try:
            versions = _normalize_batch_rule_versions(payload.versions)
            return RuleVersionRunsPreview.model_validate(
                _rule_version_runs_preview(store, root, rule_id, versions)
            )
        except ValueError as exc:
            raise _error("INVALID_VERSIONS", str(exc), 422) from exc
        except KeyError as exc:
            raise _error("RULE_NOT_FOUND", str(exc), 404) from exc

    @app.post(
        "/api/rules/{rule_id}/versions/batch-cleanup-preview",
        response_model=RuleVersionBatchCleanupPreview,
    )
    def get_rule_version_batch_cleanup_preview(
        rule_id: str, payload: RuleVersionBatchCleanupPreviewRequest
    ) -> RuleVersionBatchCleanupPreview:
        try:
            versions = _normalize_batch_rule_versions(payload.versions)
        except ValueError as exc:
            raise _error("INVALID_VERSIONS", str(exc), 422) from exc
        items: list[dict[str, Any]] = []
        blockers: dict[str, list[str]] = {}
        warnings: dict[str, list[str]] = {}
        for version in versions:
            try:
                preview = _rule_cleanup_preview(
                    store,
                    rules,
                    rule_id,
                    version,
                    purge_associated_runs=payload.purge_associated_runs,
                )
            except KeyError as exc:
                raise _error(
                    "RULE_NOT_FOUND", str(exc), 404, {"rule_version": version}
                ) from exc
            items.append(preview)
            if preview["blockers"]:
                blockers[version] = list(preview["blockers"])
            if preview["warnings"]:
                warnings[version] = list(preview["warnings"])
        deletable = [version for version in versions if version not in blockers]
        return RuleVersionBatchCleanupPreview.model_validate(
            {
                "rule_id": rule_id,
                "versions": versions,
                "items": items,
                "blockers": blockers,
                "warnings": warnings,
                "deletable_versions": deletable,
                "can_proceed": not blockers,
                "total_bytes": sum(int(item["bytes"]) for item in items),
            }
        )

    @app.post(
        "/api/rules/{rule_id}/versions/batch-cleanup",
        response_model=RuleVersionBatchCleanupResult,
    )
    def batch_cleanup_rule_versions(
        rule_id: str, payload: RuleVersionBatchCleanupRequest
    ) -> RuleVersionBatchCleanupResult:
        try:
            versions = _normalize_batch_rule_versions(payload.versions)
        except ValueError as exc:
            raise _error("INVALID_VERSIONS", str(exc), 422) from exc
        disposition = payload.disposition
        existing = store.get_data_cleanup_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.get("target_type") != "rule_versions"
                or existing.get("target_id") != rule_id
            ):
                raise _error(
                    "RULE_CLEANUP_CONFLICT",
                    "batch request ID belongs to another target",
                    409,
                )
            summary = existing.get("summary") or {}
            existing_versions = list(summary.get("versions") or [])
            if (
                sorted(existing_versions) != sorted(versions)
                or (summary.get("disposition") or existing.get("disposition"))
                != disposition
            ):
                raise _error(
                    "RULE_CLEANUP_CONFLICT",
                    "batch request ID belongs to another version set or disposition",
                    409,
                )
            if existing.get("status") == "RUNNING":
                raise _error(
                    "RULE_CLEANUP_IN_PROGRESS",
                    "batch cleanup is still running",
                    409,
                )
            if existing.get("status") == "FAILED":
                raise _error(
                    "RULE_CLEANUP_FAILED",
                    existing.get("error") or "batch cleanup failed",
                    409,
                )
            run_audit = store.get_data_cleanup_by_request(
                f"{payload.request_id}:runs"
            )
            return RuleVersionBatchCleanupResult.model_validate(
                _rule_batch_cleanup_payload(
                    store,
                    existing,
                    run_cleanup=(
                        {
                            "cleanup_id": run_audit["cleanup_id"],
                            "run_ids": list(run_audit.get("task_ids") or []),
                            "status": run_audit.get("status"),
                            "bytes": int(run_audit.get("bytes") or 0),
                            "results": [],
                        }
                        if run_audit is not None
                        else None
                    ),
                )
            )

        previews: list[dict[str, Any]] = []
        for version in versions:
            try:
                preview = _rule_cleanup_preview(
                    store,
                    rules,
                    rule_id,
                    version,
                    purge_associated_runs=payload.purge_associated_runs,
                )
            except KeyError as exc:
                raise _error(
                    "RULE_NOT_FOUND", str(exc), 404, {"rule_version": version}
                ) from exc
            previews.append(preview)
        blockers = {
            version: preview["blockers"]
            for version, preview in zip(versions, previews, strict=True)
            if preview["blockers"]
        }
        if blockers:
            raise _error(
                "RULE_CLEANUP_BLOCKED",
                "有规则版本仍被引用，整批未执行",
                409,
                {"blockers": blockers, "items": previews},
            )
        if disposition == "trash" and not payload.accept_trash:
            raise _error(
                "RULE_CLEANUP_CONFIRMATION_REQUIRED",
                "规则版本会移入回收站，请先确认",
                409,
                {"requires": ["accept_trash"]},
            )

        run_cleanup: dict[str, Any] | None = None
        if payload.purge_associated_runs:
            run_preview = _rule_version_runs_preview(
                store, root, rule_id, versions
            )
            if run_preview["run_count"] and not payload.accept_run_purge:
                raise _error(
                    "RULE_RUN_CLEANUP_CONFIRMATION_REQUIRED",
                    "删除版本会同时永久删除关联运行，请先确认",
                    409,
                    {"requires": ["accept_run_purge"], "run_count": run_preview["run_count"]},
                )
            if run_preview["run_count"] and not run_preview["can_proceed"]:
                raise _error(
                    "RULE_RUN_CLEANUP_BLOCKED",
                    "关联运行仍有未结束状态或活跃构建引用，整批未执行",
                    409,
                    {"items": run_preview["items"]},
                )
            run_cleanup = _run_rule_version_run_cleanup(
                store,
                root,
                rule_id,
                versions,
                request_id=payload.request_id,
                reason=payload.reason,
            )
            # Re-check versions after run deletion so a newly-created reference
            # cannot slip through.
            previews = []
            for version in versions:
                try:
                    preview = _rule_cleanup_preview(
                        store,
                        rules,
                        rule_id,
                        version,
                        purge_associated_runs=True,
                    )
                except KeyError as exc:
                    raise _error(
                        "RULE_NOT_FOUND", str(exc), 404, {"rule_version": version}
                    ) from exc
                previews.append(preview)
            blockers = {
                version: preview["blockers"]
                for version, preview in zip(versions, previews, strict=True)
                if preview["blockers"]
            }
            if blockers:
                raise _error(
                    "RULE_CLEANUP_BLOCKED",
                    "关联运行已清理，但规则版本仍被其他对象引用",
                    409,
                    {
                        "blockers": blockers,
                        "items": previews,
                        "run_cleanup": run_cleanup,
                    },
                )

        audit = store.start_data_cleanup(
            request_id=payload.request_id,
            target_type="rule_versions",
            target_id=rule_id,
            level="cleanup_rule_versions",
            task_ids=[],
            feedback_ids=[],
            summary={
                "versions": versions,
                "disposition": disposition,
                "purge_associated_runs": bool(payload.purge_associated_runs),
                "run_cleanup_id": (run_cleanup or {}).get("cleanup_id"),
            },
            disposition=disposition,
        )
        if audit.get("status") != "RUNNING":
            raise _error(
                "RULE_CLEANUP_CONFLICT",
                "batch cleanup request is already running or completed",
                409,
            )

        trash_items: list[dict[str, Any]] = []
        try:
            if disposition == "trash":
                settings = _trash_settings(store)
                expires_at = _trash_expires_at(settings["retention_days"])
                for preview in previews:
                    version = store.get_rule_version(
                        rule_id, str(preview["rule_version"])
                    )
                    if version is None:
                        raise RuleVersionError(
                            f"unknown rule version: {rule_id}@{preview['rule_version']}"
                        )
                    path = _resolve_rule_path(rules, version.path)
                    if path is not None and path.is_file():
                        digest = hashlib.sha256(path.read_bytes()).hexdigest()
                        if digest != version.sha256:
                            raise RuleVersionError(
                                f"规则文件哈希与账本不一致：{rule_id}@{version.rule_version}"
                            )
                    item = store.create_trash_item(
                        request_id=f"{payload.request_id}:v:{version.rule_version}",
                        kind="rule_version",
                        label=f"{rule_id}@{version.rule_version}",
                        payload=store.build_rule_trash_payload(
                            rule_id, version.rule_version
                        ),
                        files_path=None,
                        bytes_count=0,
                        process_bytes=0,
                        expires_at=expires_at,
                    )
                    moved = {"moved": False, "bytes": 0}
                    if rules is not None:
                        moved = move_rule_file_to_trash(
                            rules, version.path, item["trash_id"]
                        )
                    store.update_trash_item(
                        item["trash_id"],
                        status="READY",
                        files_path=trash_relative(item["trash_id"]),
                        bytes_count=int(moved.get("bytes") or 0),
                    )
                    trash_items.append(
                        {
                            "trash_id": item["trash_id"],
                            "path": version.path,
                            "rule_version": version.rule_version,
                        }
                    )
            cleanup_specs = []
            trash_by_version = {
                str(item["rule_version"]): item for item in trash_items
            }
            for preview in previews:
                version = store.get_rule_version(
                    rule_id, str(preview["rule_version"])
                )
                if version is None:
                    raise RuleVersionError(
                        f"unknown rule version: {rule_id}@{preview['rule_version']}"
                    )
                trash = trash_by_version.get(version.rule_version)
                cleanup_specs.append(
                    {
                        "rule_version": version.rule_version,
                        "sha256": version.sha256,
                        "path": version.path,
                        "bytes": int(preview["bytes"]),
                        "references": preview["references"],
                        "trash_id": trash["trash_id"] if trash else None,
                    }
                )
            cleanups = store.purge_rule_versions(
                rule_id,
                cleanup_specs,
                request_id=payload.request_id,
                disposition=disposition,
                actor=payload.actor or "local-user",
                reason=payload.reason,
            )
        except (RuleVersionError, OSError, ValueError) as exc:
            for item in trash_items:
                try:
                    if rules is not None:
                        restore_result = restore_rule_file(
                            rules, item["trash_id"], str(item["path"])
                        )
                        if not restore_result.get("restored"):
                            store.mark_trash_failed(
                                item["trash_id"],
                                "规则文件无法移回原路径",
                            )
                            continue
                    store.mark_trash_purged(item["trash_id"])
                except (OSError, ValueError, KeyError):
                    logger.exception("failed to roll back rule trash item")
            store.finish_data_cleanup(
                payload.request_id, status="FAILED", error=str(exc)
            )
            if isinstance(exc, RuleVersionError):
                raise rule_error(exc) from exc
            raise _error(
                "RULE_CLEANUP_FILES",
                f"规则版本文件处理失败：{exc}",
                409,
            ) from exc

        results: list[dict[str, Any]] = []
        residual_paths: list[str] = []
        for cleanup in cleanups:
            if disposition == "trash":
                updated = store.update_rule_cleanup_file(
                    cleanup["cleanup_id"],
                    file_removed=True,
                    residual_path=None,
                )
                results.append(_rule_cleanup_payload(updated))
                continue
            result = _finish_rule_cleanup(
                store, cleanup, rules, disposition="purge"
            )
            results.append(result)
            if result["residual_path"]:
                residual_paths.append(result["residual_path"])
        total_bytes = sum(int(item["bytes"]) for item in results)
        audit = store.finish_data_cleanup(
            payload.request_id,
            status="PARTIAL" if residual_paths else "DONE",
            bytes=total_bytes,
            files=len(results),
            residual_paths=residual_paths,
            trash_ids=[item["trash_id"] for item in trash_items] or None,
        )
        return RuleVersionBatchCleanupResult.model_validate(
            _rule_batch_cleanup_payload(
                store,
                audit,
                results=results,
                run_cleanup=run_cleanup,
            )
        )

    @app.get("/api/sites/{site_key}/rule", response_model=SiteRuleResponse)
    def read_site_rule(site_key: str) -> SiteRuleResponse:
        return site_rule_payload(site_key)

    @app.post("/api/sites/{site_key}/rule/activate")
    def activate_site_rule(
        site_key: str, payload: RuleActivateRequest
    ) -> dict[str, Any]:
        existing = store.get_activation_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.site_key != site_key
                or existing.action != "activate"
                or existing.to_version != payload.rule_version
                or (payload.rule_id is not None and existing.rule_id != payload.rule_id)
                or (payload.expected_active_version is not None and existing.from_version != payload.expected_active_version)
                or (payload.expected_active_sha256 is not None and existing.from_sha256 != payload.expected_active_sha256)
            ):
                raise _error("ACTIVATION_CONFLICT", "request ID belongs to another rule activation", 409)
            return {
                "activated": True,
                "site": site_rule_payload(site_key).model_dump(),
                "previous": {
                    "rule_version": existing.from_version,
                    "sha256": existing.from_sha256,
                },
            }
        busy = site_busy(site_key)
        if busy:
            raise _error("SITE_BUSY", "site has active work", 409, busy)
        active = ensure_site_rule(site_key)
        target = store.get_rule_version(
            payload.rule_id or (active.rule_id if active else ""),
            payload.rule_version,
        )
        if target is None:
            raise _error("RULE_NOT_FOUND", "candidate rule version not found", 404)
        if payload.rule_id and payload.rule_id != target.rule_id:
            raise _error(
                "RULE_ID_MISMATCH",
                f"rule_id does not match candidate: {target.rule_id}",
                409,
            )
        gate_error = activation_validation_error(
            target, payload.feedback_id or target.source_feedback_id
        )
        if gate_error is not None:
            code, message = gate_error
            raise _error(
                code,
                message,
                409,
                {
                    "rule_version": target.rule_version,
                    "build_id": target.source_build_id,
                },
            )
        package_digest = require_file_hash(target)
        linked_build = (
            store.get_build(target.source_build_id)
            if target.source_build_id
            else None
        )
        activation_feedback_ids = list(
            dict.fromkeys(
                [
                    *([payload.feedback_id] if payload.feedback_id else []),
                    *([target.source_feedback_id] if target.source_feedback_id else []),
                    *((linked_build.feedback_ids if linked_build else None) or []),
                ]
            )
        )
        try:
            site_rule, activation = store.activate_rule(
                site_key=site_key,
                rule_id=target.rule_id,
                rule_version=target.rule_version,
                sha256=target.sha256,
                package_sha256=package_digest,
                expected_active_version=payload.expected_active_version,
                expected_active_sha256=payload.expected_active_sha256,
                feedback_id=payload.feedback_id,
                feedback_ids=activation_feedback_ids,
                request_id=payload.request_id,
                reason=payload.reason,
                actor=payload.actor or "local-user",
                action="activate",
            )
        except RuleVersionError as exc:
            raise rule_error(exc) from exc
        feedback = None
        linked = payload.feedback_id or target.source_feedback_id
        if linked:
            record = store.get_feedback(linked)
            feedback = _feedback_payload(record) if record else None
        return {
            "activated": True,
            "site": {
                "site_key": site_rule.site_key,
                "active": {
                    "rule_version": site_rule.rule_version,
                    "sha256": site_rule.sha256,
                    "path": site_rule.path,
                },
            },
            "previous": {
                "rule_version": activation.from_version,
                "sha256": activation.from_sha256,
            },
            "feedback": feedback,
        }

    @app.post("/api/sites/{site_key}/rule/rollback")
    def rollback_site_rule(
        site_key: str, payload: RuleRollbackRequest
    ) -> dict[str, Any]:
        existing = store.get_activation_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.site_key != site_key
                or existing.action != "rollback"
                or (payload.to_version is not None and existing.to_version != payload.to_version)
            ):
                raise _error("ACTIVATION_CONFLICT", "request ID belongs to another rule activation", 409)
            return {
                "rolled_back": True,
                "site": site_rule_payload(site_key).model_dump(),
                "previous": {
                    "rule_version": existing.from_version,
                    "sha256": existing.from_sha256,
                },
                "target": {
                    "rule_version": existing.to_version,
                    "sha256": existing.to_sha256,
                },
            }
        busy = site_busy(site_key)
        if busy:
            raise _error("SITE_BUSY", "site has active work", 409, busy)
        active = ensure_site_rule(site_key)
        if active is None:
            raise _error("RULE_NOT_ACTIVE", "site has no active rule", 409)
        target = store.find_rollback_rule(active, payload.to_version)
        if target is None:
            raise _error("RULE_NOT_ACTIVE", "no rollback target found", 409)
        package_digest = require_file_hash(target)
        try:
            site_rule, activation = store.activate_rule(
                site_key=site_key,
                rule_id=target.rule_id,
                rule_version=target.rule_version,
                sha256=target.sha256,
                package_sha256=package_digest,
                expected_active_version=(
                    payload.expected_active_version or active.rule_version
                ),
                expected_active_sha256=active.sha256,
                feedback_id=None,
                request_id=payload.request_id,
                reason=payload.reason,
                actor=payload.actor or "local-user",
                action="rollback",
            )
        except RuleVersionError as exc:
            raise rule_error(exc) from exc
        return {
            "rolled_back": True,
            "site": {
                "site_key": site_rule.site_key,
                "active": {
                    "rule_version": site_rule.rule_version,
                    "sha256": site_rule.sha256,
                    "path": site_rule.path,
                },
            },
            "previous": {
                "rule_version": activation.from_version,
                "sha256": activation.from_sha256,
            },
            "target": {
                "rule_version": target.rule_version,
                "sha256": target.sha256,
            },
        }

    @app.post("/api/sites/{site_key}/rule/retire")
    def retire_site_rule(
        site_key: str, payload: RuleRetireRequest
    ) -> dict[str, Any]:
        existing = store.get_activation_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.site_key != site_key
                or existing.action != "retire"
                or (
                    payload.expected_active_version is not None
                    and existing.to_version != payload.expected_active_version
                )
            ):
                raise _error(
                    "ACTIVATION_CONFLICT",
                    "request ID belongs to another rule retirement",
                    409,
                )
            return {
                "retired": True,
                "site": site_rule_payload(site_key).model_dump(),
                "previous": {
                    "rule_version": existing.from_version,
                    "sha256": existing.from_sha256,
                },
            }
        builds = store.list_builds(
            site_key=site_key, states=ACTIVE_BUILD_STATES, limit=1
        )
        if builds:
            raise _error(
                "SITE_BUSY",
                "site has an active build; wait or cancel it before retiring the rule",
                409,
                {"build_id": builds[0].build_id, "build_state": builds[0].state},
            )
        active = store.get_site_rule(site_key)
        if active is None:
            raise _error("RULE_NOT_ACTIVE", "site has no active rule", 409)
        try:
            _site_rule, activation = store.retire_site_rule(
                site_key=site_key,
                request_id=payload.request_id,
                expected_active_version=payload.expected_active_version,
                expected_active_sha256=payload.expected_active_sha256,
                reason=payload.reason,
                actor=payload.actor or "local-user",
            )
        except RuleVersionError as exc:
            raise rule_error(exc) from exc
        return {
            "retired": True,
            "site": site_rule_payload(site_key).model_dump(),
            "previous": {
                "rule_version": activation.from_version,
                "sha256": activation.from_sha256,
            },
        }

    @app.post("/api/sites/{site_key}/rule/restore")
    def restore_site_rule(
        site_key: str, payload: RuleRestoreRequest
    ) -> dict[str, Any]:
        existing = store.get_activation_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.site_key != site_key
                or existing.action != "restore"
                or (
                    payload.expected_active_version is not None
                    and existing.to_version != payload.expected_active_version
                )
            ):
                raise _error(
                    "ACTIVATION_CONFLICT",
                    "request ID belongs to another rule restore",
                    409,
                )
            return {
                "restored": True,
                "site": site_rule_payload(site_key).model_dump(),
                "previous": {
                    "rule_version": existing.from_version,
                    "sha256": existing.from_sha256,
                },
            }
        try:
            _site_rule, activation = store.restore_site_rule(
                site_key=site_key,
                request_id=payload.request_id,
                expected_active_version=payload.expected_active_version,
                expected_active_sha256=payload.expected_active_sha256,
                reason=payload.reason,
                actor=payload.actor or "local-user",
            )
        except RuleVersionError as exc:
            raise rule_error(exc) from exc
        return {
            "restored": True,
            "site": site_rule_payload(site_key).model_dump(),
            "previous": {
                "rule_version": activation.from_version,
                "sha256": activation.from_sha256,
            },
        }

    @app.get("/api/workbench/tree", response_model=dict[str, Any])
    def get_workbench_tree() -> JSONResponse:
        return JSONResponse(_workbench_tree_payload(store, root))

    @app.get(
        "/api/workbench/state",
        response_model=dict[str, Any],
        responses={304: {"description": "State matches the cached response"}},
    )
    def get_workbench_state(
        request: Request,
        node_id: Annotated[str | None, Query(min_length=1, max_length=128)] = None,
    ) -> Response:
        response = JSONResponse(_workbench_state_payload(store, build_manager, node_id=node_id))
        # The weak validator also applies to the gzip representation.
        etag = f'W/"{hashlib.sha256(response.body).hexdigest()}"'
        headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
        validators = request.headers.get("if-none-match", "").split(",")
        if any(value.strip().removeprefix("W/") in {"*", etag[2:]} for value in validators):
            headers["Vary"] = "Accept-Encoding"
            return Response(status_code=304, headers=headers)
        response.headers.update(headers)
        return response

    @app.get("/api/workbench/progress")
    def get_workbench_progress(
        task_id: Annotated[list[Annotated[str, Field(min_length=1, max_length=128)]],
                           Query(min_length=1, max_length=100)],
    ) -> dict[str, Any]:
        return _workbench_progress_payload(store, root, task_id)

    @app.post("/api/workbench/groups", status_code=201)
    def create_workbench_group(payload: WorkbenchGroupCreateRequest) -> dict[str, Any]:
        name = payload.name.strip()
        if not name:
            raise _error("VALIDATION_ERROR", "name must not be blank", 422)
        if payload.parent_id:
            parent = store.get_workbench_node(payload.parent_id)
            if parent is None:
                raise _error("NOT_FOUND", f"unknown workbench parent: {payload.parent_id}", 404)
            if parent.node_type != "group":
                raise _error("INVALID_PARENT", "parent must be a workbench group", 409)
        siblings = [
            node
            for node in store.list_workbench_nodes()
            if node.parent_id == payload.parent_id
        ]
        node = WorkbenchNode(
            node_id=f"g-{uuid.uuid4().hex[:12]}",
            node_type="group",
            name=name,
            parent_id=payload.parent_id,
            sort_order=max((item.sort_order for item in siblings), default=-1) + 1,
        )
        try:
            created = store.create_workbench_group(node)
        except ValueError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return {
            "node": {
                "node_id": created.node_id,
                "node_type": created.node_type,
                "parent_id": created.parent_id,
                "name": created.name,
                "sort_order": created.sort_order,
            }
        }

    @app.patch("/api/workbench/nodes/{node_id}")
    def rename_workbench_node(
        node_id: str, payload: WorkbenchNodeRenameRequest
    ) -> dict[str, Any]:
        name = payload.name.strip()
        if not name or any(ord(char) < 32 for char in name):
            raise _error("VALIDATION_ERROR", "name is invalid", 422)
        try:
            node = store.rename_workbench_node(node_id, name, utc_now())
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        return {
            "node": {
                "node_id": node.node_id,
                "node_type": node.node_type,
                "parent_id": node.parent_id,
                "name": node.name,
                "sort_order": node.sort_order,
            }
        }

    @app.post("/api/workbench/nodes/{node_id}/move")
    def move_workbench_node(
        node_id: str, payload: WorkbenchNodeMoveRequest
    ) -> dict[str, Any]:
        try:
            node = store.move_workbench_node(
                node_id,
                payload.parent_id,
                payload.after_node_id,
                utc_now(),
                before_node_id=payload.before_node_id,
            )
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            raise _error("INVALID_MOVE", str(exc), 409) from exc
        return {
            "node": {
                "node_id": node.node_id,
                "node_type": node.node_type,
                "parent_id": node.parent_id,
                "name": node.name,
                "sort_order": node.sort_order,
            }
        }

    @app.delete("/api/workbench/groups/{node_id}")
    def dissolve_workbench_group(node_id: str) -> dict[str, Any]:
        try:
            moved = store.dissolve_workbench_group(node_id, utc_now())
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            raise _error("INVALID_GROUP", str(exc), 409) from exc
        return {"node_id": node_id, "dissolved": True, "moved": moved}

    @app.post("/api/workbench/tasks", status_code=201)
    def create_workbench_task(payload: WorkbenchTaskCreateRequest) -> dict[str, Any]:
        if (payload.rule_id or "").strip() or (payload.rule_version or "").strip():
            raise _error(
                "INVALID_RULE",
                "新建任务自带规则身份，不能再选择规则包",
                422,
            )
        parsed = normalize_site(payload.input_url)
        if not parsed.valid or not (parsed.site_key or parsed.domain):
            raise _error(
                "INVALID_SITE",
                parsed.error or "站点 URL 无效",
                422,
            )
        if payload.parent_id:
            parent = store.get_workbench_node(payload.parent_id)
            if parent is None:
                raise _error("NOT_FOUND", f"unknown workbench parent: {payload.parent_id}", 404)
            if parent.node_type != "group":
                raise _error("INVALID_PARENT", "parent must be a workbench group", 409)
        site_key = parsed.site_key or parsed.domain
        siblings = [
            node
            for node in store.list_workbench_nodes()
            if node.parent_id == payload.parent_id
        ]
        now = utc_now()
        node = WorkbenchNode(
            node_id=f"n-{uuid.uuid4().hex[:12]}",
            node_type="task",
            name=(payload.name or parsed.domain or site_key).strip(),
            parent_id=payload.parent_id,
            sort_order=max((item.sort_order for item in siblings), default=-1) + 1,
            created_at=now,
            updated_at=now,
        )
        limits = payload.limits.model_dump()
        if payload.collection_mode == "sample":
            limits = _with_sample_defaults(limits)
        definition = WorkbenchTaskDef(
            node_id=node.node_id,
            input_url=payload.input_url.strip(),
            domain=parsed.domain,
            site_key=site_key,
            rule_id=f"task-{node.node_id}",
            rule_version="",
            rule_path="",
            task_type=payload.task_type,
            collection_mode=payload.collection_mode,
            browser_assist=payload.browser_assist,
            country=payload.country,
            language=payload.language,
            market=payload.market,
            category=payload.category,
            limits=limits,
            proxy=payload.proxy,
            note=payload.note or "待接入：尚未生成任务规则",
            created_at=now,
            updated_at=now,
        )
        try:
            store.create_workbench_task(node, definition)
        except ValueError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return {
            "node": {
                "node_id": node.node_id,
                "node_type": node.node_type,
                "parent_id": node.parent_id,
                "name": node.name,
                "sort_order": node.sort_order,
            },
            "definition": _workbench_definition_payload(definition),
        }

    @app.get("/api/workbench/tasks/{node_id}")
    def get_workbench_task_detail(
        node_id: str,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ) -> dict[str, Any]:
        try:
            return _workbench_task_detail_payload(
                store, root, node_id, limit=limit
            )
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.get("/api/workbench/tasks/{node_id}/rule-source")
    def get_workbench_task_rule_source(node_id: str) -> dict[str, Any]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        if definition.rule_id and definition.rule_version:
            version = store.get_rule_version(
                definition.rule_id, definition.rule_version
            )
            if version is None:
                raise _error(
                    "RULE_VERSION_MISSING",
                    "任务绑定的规则版本不在账本中，无法显示源码",
                    404,
                )
            return _rule_source_payload(
                rules,
                rule_id=version.rule_id,
                rule_version=version.rule_version,
                sha256=version.sha256,
                path=version.path,
                status=version.status,
                kind="current",
            )
        return _empty_rule_template(definition)

    @app.get("/api/workbench/tasks/{node_id}/rules")
    def get_workbench_task_rules(node_id: str) -> dict[str, Any]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        return task_rule_payload(definition)

    @app.post("/api/workbench/tasks/{node_id}/rule/activate")
    def activate_workbench_task_rule(
        node_id: str, payload: TaskRuleActivateRequest
    ) -> dict[str, Any]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        existing = store.get_task_rule_activation_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.node_id != node_id
                or existing.rule_id != definition.rule_id
                or existing.to_version != payload.rule_version
            ):
                raise _error(
                    "TASK_RULE_CONFLICT",
                    "request_id belongs to another task rule activation",
                    409,
                )
            current = store.get_workbench_task_def(node_id)
            return {
                "activated": True,
                "task": task_rule_payload(current or definition),
                "activation": asdict(existing),
            }
        target = store.get_rule_version(
            definition.rule_id, payload.rule_version
        )
        if target is None:
            raise _error(
                "RULE_NOT_FOUND",
                f"任务规则版本不存在：{definition.rule_id}@{payload.rule_version}",
                404,
            )
        gate_error = activation_validation_error(
            target, payload.feedback_id or target.source_feedback_id
        )
        if gate_error is not None:
            code, message = gate_error
            raise _error(
                code,
                message,
                409,
                {
                    "rule_version": target.rule_version,
                    "build_id": target.source_build_id,
                },
            )
        package_digest = require_file_hash(target)
        active_runs = [
            task
            for run in store.list_workbench_task_runs()
            if run.node_id == node_id
            for task in [store.get_task(run.task_id)]
            if task is not None and task.state not in TERMINAL_TASK_STATES
        ]
        if active_runs:
            raise _error(
                "TASK_RUN_ACTIVE",
                f"任务有运行未结束：{active_runs[0].task_id}；请等待或取消后再激活",
                409,
                {"task_id": active_runs[0].task_id},
            )
        active_builds = store.list_builds(
            origin_task_id=node_id, states=ACTIVE_BUILD_STATES, limit=1
        )
        if active_builds:
            raise _error(
                "BUILD_ACTIVE",
                f"任务构建进行中：{active_builds[0].build_id}；请等待构建结束后再激活",
                409,
                {"build_id": active_builds[0].build_id},
            )
        try:
            updated, activation = store.activate_task_rule(
                node_id=node_id,
                rule_id=definition.rule_id,
                rule_version=target.rule_version,
                sha256=target.sha256,
                package_sha256=package_digest,
                expected_current_version=payload.expected_current_version,
                expected_current_sha256=payload.expected_current_sha256,
                request_id=payload.request_id,
                reason=payload.reason,
                actor=payload.actor or "local-user",
                action="activate",
            )
        except RuleActivationConflictError as exc:
            raise _error("TASK_RULE_CONFLICT", str(exc), 409) from exc
        except RuleVersionError as exc:
            raise _error("TASK_RULE_CONFLICT", str(exc), 409) from exc
        return {
            "activated": True,
            "task": task_rule_payload(updated),
            "activation": asdict(activation),
        }

    def _switch_task_rule(
        node_id: str,
        *,
        target_version: str | None,
        request_id: str,
        expected_current_version: str | None,
        expected_current_sha256: str | None,
        reason: str | None,
        actor: str | None,
        action: str,
    ) -> tuple[WorkbenchTaskDef, TaskRuleActivation]:
        """Point a task at an already activated rule revision.

        ``target_version=None`` keeps the legacy restore-previous lookup.
        """
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        existing = store.get_task_rule_activation_by_request(request_id)
        if existing is not None:
            if existing.node_id != node_id or existing.action != action:
                raise _error(
                    "TASK_RULE_CONFLICT",
                    "request_id belongs to another task rule activation",
                    409,
                )
            current = store.get_workbench_task_def(node_id) or definition
            return current, existing
        current_version = definition.rule_version or None
        version = target_version
        if version is None:
            for activation in store.list_task_rule_activations(node_id, limit=50):
                if (
                    activation.to_version == current_version
                    and activation.from_version
                ):
                    version = activation.from_version
                    break
        if not version:
            raise _error(
                "NO_PREVIOUS_RULE",
                "任务没有可恢复的上一版规则",
                409,
            )
        if version == current_version:
            raise _error(
                "RULE_ALREADY_CURRENT",
                f"规则 {version} 已经是任务当前规则",
                409,
            )
        target = store.get_rule_version(definition.rule_id, version)
        if target is None:
            raise _error(
                "RULE_NOT_FOUND",
                f"规则版本不在账本中：{definition.rule_id}@{version}",
                404,
            )
        if target.status not in {"active", "superseded"}:
            raise _error(
                "RULE_STATUS",
                f"规则状态为 {target.status}；只能切换到已生效或已替换版本",
                409,
            )
        package_digest = require_file_hash(target)
        active_runs = [
            task
            for run in store.list_workbench_task_runs()
            if run.node_id == node_id
            for task in [store.get_task(run.task_id)]
            if task is not None and task.state not in TERMINAL_TASK_STATES
        ]
        if active_runs:
            raise _error(
                "TASK_RUN_ACTIVE",
                f"任务有运行未结束：{active_runs[0].task_id}；请等待或取消后再切换",
                409,
                {"task_id": active_runs[0].task_id},
            )
        active_builds = store.list_builds(
            origin_task_id=node_id, states=ACTIVE_BUILD_STATES, limit=1
        )
        if active_builds:
            raise _error(
                "BUILD_ACTIVE",
                f"任务构建进行中：{active_builds[0].build_id}；请等待构建结束后再切换",
                409,
                {"build_id": active_builds[0].build_id},
            )
        try:
            updated, activation = store.activate_task_rule(
                node_id=node_id,
                rule_id=definition.rule_id,
                rule_version=target.rule_version,
                sha256=target.sha256,
                package_sha256=package_digest,
                expected_current_version=expected_current_version,
                expected_current_sha256=expected_current_sha256,
                request_id=request_id,
                reason=reason or "切换到指定规则版本",
                actor=actor or "local-user",
                action=action,
            )
        except RuleActivationConflictError as exc:
            raise _error("TASK_RULE_CONFLICT", str(exc), 409) from exc
        except RuleVersionError as exc:
            raise _error("TASK_RULE_CONFLICT", str(exc), 409) from exc
        return updated, activation

    @app.post("/api/workbench/tasks/{node_id}/rule/switch-current")
    def switch_workbench_task_rule(
        node_id: str, payload: TaskRuleSwitchRequest
    ) -> dict[str, Any]:
        updated, activation = _switch_task_rule(
            node_id,
            target_version=payload.rule_version,
            request_id=payload.request_id,
            expected_current_version=payload.expected_current_version,
            expected_current_sha256=payload.expected_current_sha256,
            reason=payload.reason,
            actor=payload.actor,
            action="switch",
        )
        return {
            "switched": True,
            "task": task_rule_payload(updated),
            "activation": asdict(activation),
        }

    @app.post("/api/workbench/tasks/{node_id}/rule/restore-previous")
    def restore_workbench_task_rule(
        node_id: str, payload: TaskRuleRestoreRequest
    ) -> dict[str, Any]:
        updated, activation = _switch_task_rule(
            node_id,
            target_version=None,
            request_id=payload.request_id,
            expected_current_version=payload.expected_current_version,
            expected_current_sha256=payload.expected_current_sha256,
            reason=payload.reason or "恢复上一版任务规则",
            actor=payload.actor,
            action="restore",
        )
        return {
            "restored": True,
            "task": task_rule_payload(updated),
            "activation": asdict(activation),
        }

    @app.post("/api/workbench/tasks/{node_id}/data/clear")
    def clear_workbench_task_data(
        node_id: str, payload: TaskDataClearRequest
    ) -> dict[str, Any]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        existing = store.get_data_cleanup_by_request(payload.request_id)
        if existing is not None:
            if (
                existing.get("target_type") != "workbench_task_data"
                or existing.get("target_id") != node_id
            ):
                raise _error(
                    "TASK_DATA_CONFLICT",
                    "request_id belongs to another cleanup",
                    409,
                )
            current = store.get_workbench_task_def(node_id)
            return {
                "cleared": True,
                "dataset_reset_at": (
                    current.dataset_reset_at if current is not None else None
                ),
                "cleanup": existing,
            }
        now = utc_now()
        cleanup = store.start_data_cleanup(
            request_id=payload.request_id,
            target_type="workbench_task_data",
            target_id=node_id,
            level="logical_reset",
            task_ids=[],
            feedback_ids=[],
            summary={
                "previous_reset_at": definition.dataset_reset_at,
                "reason": payload.reason,
                "actor": payload.actor or "local-user",
            },
            disposition="logical",
        )
        try:
            updated = store.update_workbench_task(
                node_id, now, dataset_reset_at=now
            )
            cleanup = store.finish_data_cleanup(
                payload.request_id, status="DONE"
            )
        except Exception as exc:
            with suppress(KeyError, RuntimeError, ValueError):
                store.finish_data_cleanup(
                    payload.request_id, status="FAILED", error=str(exc)
                )
            raise _error(
                "TASK_DATA_CLEAR_FAILED",
                f"清空任务数据失败：{exc}",
                500,
            ) from exc
        return {
            "cleared": True,
            "dataset_reset_at": updated.dataset_reset_at,
            "cleanup": cleanup,
        }

    @app.get("/api/workbench/tasks/{node_id}/start-preview")
    def get_workbench_task_start_preview(
        node_id: str,
        sample_url: Annotated[str | None, Query(max_length=2048)] = None,
        rule_version: Annotated[str | None, Query(max_length=120)] = None,
    ) -> dict[str, Any]:
        try:
            return _workbench_start_preview_payload(
                store,
                node_id,
                rules_dir=rules,
                sample_url=sample_url,
                rule_version=rule_version,
                proxy_monitor=app.state.proxy_monitor,
                fallback_proxy=_fallback_proxy(),
            )
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.get("/api/workbench/tasks/{node_id}/runs")
    def list_workbench_task_runs(
        node_id: str,
        limit: Annotated[int, Query(ge=1, le=100)] = 10,
        offset: Annotated[int, Query(ge=0)] = 0,
        state: Annotated[str | None, Query(max_length=30)] = None,
        kind: Annotated[str | None, Query(max_length=20)] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
    ) -> dict[str, Any]:
        node = store.get_workbench_node(node_id)
        definition = store.get_workbench_task_def(node_id)
        if node is None or node.node_type != "task" or definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        valid_states = {
            "DRAFT",
            "QUEUED",
            "RUNNING",
            "PAUSING",
            "PAUSED",
            "CANCELLING",
            "CANCELLED",
            "FINISHED",
        }
        normalized_state = (state or "").strip().upper()
        if normalized_state and normalized_state not in valid_states:
            raise _error("INVALID_STATE", f"unknown run state: {normalized_state}", 422)
        normalized_kind = (kind or "").strip().lower()
        if normalized_kind and normalized_kind not in {
            "production",
            "sample",
            "rerun",
        }:
            raise _error("INVALID_KIND", f"unknown run kind: {normalized_kind}", 422)
        needle = (q or "").strip().casefold()

        rows: list[tuple[str, Task]] = []
        for link in store.list_workbench_task_runs():
            if link.node_id != node_id:
                continue
            task = store.get_task(link.task_id)
            if task is None:
                continue
            run_kind = _workbench_run_kind(task) or "production"
            if normalized_state and task.state != normalized_state:
                continue
            if normalized_kind and run_kind != normalized_kind:
                continue
            haystack = " ".join(
                filter(
                    None,
                    (
                        task.task_id,
                        task.plan_id,
                        task.plan_version,
                        task.input.get("feedback_id"),
                    ),
                )
            ).casefold()
            if needle and needle not in haystack:
                continue
            rows.append((task.started_at or task.created_at, task))
        rows.sort(key=lambda item: (item[0], item[1].task_id), reverse=True)
        total = len(rows)
        page = rows[offset : offset + limit]
        site_rules = {rule.site_key: rule for rule in store.list_site_rules()}
        delivery_task_id = next(
            (
                row[1].task_id
                for row in rows
                if row[1].state in {"FINISHED", "CANCELLED"}
                and not _is_sample_task(row[1])
            ),
            None,
        )
        items = []
        for _, task in page:
            payload = _workbench_task_run_payload(
                store,
                root,
                task,
                site_rules=site_rules,
                delivery_task_id=delivery_task_id,
            )
            payload["node_id"] = node_id
            items.append(payload)
        return {
            "node_id": node_id,
            "total": total,
            "limit": limit,
            "offset": offset,
            "has_more": offset + len(page) < total,
            "items": items,
        }

    @app.get("/api/workbench/tasks/{node_id}/clone-preview")
    def get_workbench_task_clone_preview(node_id: str) -> dict[str, Any]:
        try:
            return _workbench_clone_preview(store, root, rules, node_id)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.post("/api/workbench/tasks/{node_id}/clone", status_code=201)
    def clone_workbench_task(
        node_id: str, payload: WorkbenchTaskCloneRequest
    ) -> dict[str, Any]:
        node = store.get_workbench_node(node_id)
        definition = store.get_workbench_task_def(node_id)
        if node is None or node.node_type != "task" or definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        rule, rule_error = _clone_rule_source(rules, definition)
        if payload.copy_rule and rule is None:
            raise _error(
                "CLONE_RULE_UNAVAILABLE",
                rule_error or "规则文件不可用",
                409,
            )

        terminal_runs = _workbench_terminal_runs(store, node_id)
        source_task: Task | None = None
        if payload.copy_data:
            if payload.copy_run_id:
                source_task = next(
                    (
                        task
                        for _, task in terminal_runs
                        if task.task_id == payload.copy_run_id
                    ),
                    None,
                )
                if source_task is None:
                    raise _error(
                        "CLONE_DATA_UNAVAILABLE",
                        "指定的运行不存在或未结束",
                        409,
                    )
            elif terminal_runs:
                source_task = terminal_runs[0][1]
            if source_task is None:
                raise _error(
                    "CLONE_DATA_UNAVAILABLE",
                    "还没有已结束的运行可复制",
                    409,
                )
            try:
                source_dir = _task_output_dir(root, source_task.task_id)
            except ValueError:
                source_dir = None
            if source_dir is None or not source_dir.is_dir():
                raise _error(
                    "CLONE_DATA_UNAVAILABLE",
                    "运行输出目录不存在",
                    409,
                )
            result_path = source_dir / "task-result.json"
            if not result_path.is_file():
                raise _error(
                    "CLONE_DATA_UNAVAILABLE",
                    "运行结果文件缺失",
                    409,
                )
            try:
                result_payload = json.loads(result_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                result_payload = None
            if not isinstance(result_payload, dict):
                raise _error(
                    "CLONE_DATA_UNAVAILABLE",
                    "运行结果文件损坏",
                    409,
                )

        if "parent_id" in payload.model_fields_set:
            parent_id = payload.parent_id or None
        else:
            parent_id = node.parent_id
        if parent_id:
            parent = store.get_workbench_node(parent_id)
            if parent is None or parent.node_type != "group":
                raise _error(
                    "INVALID_PARENT",
                    "目标目录不存在或不是目录",
                    409,
                )
        siblings = [
            item
            for item in store.list_workbench_nodes()
            if item.parent_id == parent_id
        ]
        name = (payload.name or "").strip() or _clone_default_name(node.name, siblings)
        if len(name) > 80:
            raise _error("INVALID_NAME", "名称不能超过 80 个字符", 422)
        if any(ord(character) < 32 for character in name):
            raise _error("INVALID_NAME", "名称不能包含控制字符", 422)

        now = utc_now()
        existing_node_ids = {item.node_id for item in store.list_workbench_nodes()}
        new_node_id = f"n-{uuid.uuid4().hex[:12]}"
        while new_node_id in existing_node_ids:
            new_node_id = f"n-{uuid.uuid4().hex[:12]}"
        new_task_id = new_web_task_id(definition.domain)
        while (
            store.get_task(new_task_id) is not None
            or (root / new_task_id).exists()
        ):
            new_task_id = new_web_task_id(definition.domain)

        created_rule: Path | None = None
        created_data: Path | None = None
        cloned_task: Task | None = None
        rule_version_record: RuleVersion | None = None
        new_rule_id = f"task-{new_node_id}"
        new_rule_path = ""
        new_rule_version = ""
        try:
            rules_root = rules.resolve()
            rule_payload = None
            if payload.copy_rule and rule is not None:
                version, filename = _clone_rule_names(
                    rule.path, rule.rule_version
                )
                task_rule_dir = rules_root / "tasks" / new_node_id
                copied_rule = _write_clone_rule(
                    rule.path,
                    rules_root,
                    version=version,
                    filename=filename,
                    now=now,
                    rule_id=new_rule_id,
                    target_dir=task_rule_dir,
                )
                created_rule = copied_rule
                new_rule_path = (
                    copied_rule.resolve().relative_to(rules_root).as_posix()
                )
                new_rule_version = version
                rule_digest = hashlib.sha256(copied_rule.read_bytes()).hexdigest()
                rule_version_record = RuleVersion(
                    rule_id=new_rule_id,
                    rule_version=version,
                    sha256=rule_digest,
                    path=new_rule_path,
                    status="active",
                    parent_version=rule.rule_version,
                    activated_at=now,
                    activated_by="clone",
                    notes=f"任务克隆规则，克隆自 {node.name}",
                )
                rule_payload = {
                    "rule_id": new_rule_id,
                    "rule_version": version,
                    "path": new_rule_path,
                    "status": "active",
                    "sha256": rule_digest,
                }
            if source_task is not None:
                cloned_task = _clone_task_snapshot(
                    source_task,
                    task_id=new_task_id,
                    node_id=new_node_id,
                    now=now,
                )
                target_dir = _task_output_dir(root, cloned_task.task_id)
                source_dir = _task_output_dir(root, source_task.task_id)
                created_data = target_dir
                _copy_clone_output(
                    source_dir,
                    target_dir,
                    source=source_task,
                    clone=cloned_task,
                )

            provenance = f"克隆自「{node.name}」（{node.node_id}）"
            note = (definition.note or "").strip()
            if note:
                room = max(0, 2000 - len(provenance) - 1)
                note = f"{note[:room]}\n{provenance}"[:2000]
            else:
                note = provenance
            new_node = WorkbenchNode(
                node_id=new_node_id,
                node_type="task",
                name=name,
                parent_id=parent_id,
                sort_order=max(
                    (item.sort_order for item in siblings), default=-1
                )
                + 1,
                created_at=now,
                updated_at=now,
            )
            new_definition = WorkbenchTaskDef(
                node_id=new_node_id,
                input_url=definition.input_url,
                domain=definition.domain,
                site_key=definition.site_key,
                rule_id=new_rule_id,
                rule_version=new_rule_version,
                rule_path=new_rule_path,
                task_type=definition.task_type,
                collection_mode=definition.collection_mode,
                browser_assist=definition.browser_assist,
                country=definition.country,
                language=definition.language,
                market=definition.market,
                category=definition.category,
                limits=dict(definition.limits or {}),
                proxy=definition.proxy,
                note=note,
                created_at=now,
                updated_at=now,
            )
            store.clone_workbench_task(
                new_node,
                new_definition,
                source_task=cloned_task,
                copy_items_from=(
                    source_task.task_id if source_task is not None else None
                ),
                rule_version=rule_version_record,
            )
        except ValueError as exc:
            if created_data is not None and created_data.exists():
                shutil.rmtree(created_data, ignore_errors=True)
            if created_rule is not None and created_rule.exists():
                created_rule.unlink(missing_ok=True)
            raise _error("CLONE_FAILED", str(exc), 409) from exc
        except Exception:
            if created_data is not None and created_data.exists():
                shutil.rmtree(created_data, ignore_errors=True)
            if created_rule is not None and created_rule.exists():
                created_rule.unlink(missing_ok=True)
            raise

        run_payload = None
        if cloned_task is not None and created_data is not None:
            stats = _directory_stats(created_data)
            run_payload = {
                "task_id": cloned_task.task_id,
                "source_task_id": cloned_task.input.get("cloned_from"),
                "state": cloned_task.state,
                "outcome": cloned_task.outcome,
                "bytes": stats["bytes"],
                "files": stats["files"],
            }
        return {
            "node": {
                "node_id": new_node.node_id,
                "node_type": new_node.node_type,
                "parent_id": new_node.parent_id,
                "name": new_node.name,
                "sort_order": new_node.sort_order,
            },
            "definition": _workbench_definition_payload(new_definition),
            "rule": rule_payload,
            "run": run_payload,
        }

    @app.patch("/api/workbench/tasks/{node_id}")
    def update_workbench_task(
        node_id: str, payload: WorkbenchTaskUpdateRequest
    ) -> dict[str, Any]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        node = store.get_workbench_node(node_id)
        if node is None:
            raise _error("NOT_FOUND", f"unknown workbench node: {node_id}", 404)
        updates = payload.model_dump(exclude_unset=True)
        for key in ("country", "language", "market", "category", "proxy", "note"):
            if key in updates:
                value = updates[key]
                updates[key] = value.strip() or None if isinstance(value, str) else value
        for key in ("rule_id", "rule_version"):
            if key in updates and str(updates[key] or "") not in {
                "",
                str(getattr(definition, key) or ""),
            }:
                raise _error(
                    "INVALID_RULE",
                    "任务规则只能通过激活接口变更，不能手工改 rule_id 或 rule_version",
                    422,
                )
            updates.pop(key, None)
        if (
            "task_type" in updates
            and updates["task_type"] != definition.task_type
            and definition.rule_version
        ):
            raise _error(
                "INVALID_TASK_TYPE",
                "已有规则的任务不能修改任务类型；请新建任务",
                409,
            )
        name = updates.pop("name", None)
        if name is not None:
            name = name.strip()
            if not name or any(ord(char) < 32 for char in name):
                raise _error("VALIDATION_ERROR", "任务名称不能为空", 422)
            updates["name"] = name
        input_url = updates.pop("input_url", None)
        url_changed = False
        if input_url is not None:
            input_url = input_url.strip()
            if not input_url:
                raise _error("INVALID_SITE", "站点 URL 不能为空", 422)
            if input_url != definition.input_url:
                builds = store.list_builds(
                    origin_task_id=node_id,
                    site_key=definition.site_key,
                    limit=None,
                )
                lock_reason = _workbench_url_lock_reason(definition, builds)
                if lock_reason:
                    raise _error("URL_LOCKED", lock_reason, 409)
                parsed = normalize_site(input_url)
                if not parsed.valid or not (parsed.site_key or parsed.domain):
                    raise _error(
                        "INVALID_SITE",
                        parsed.error or "站点 URL 无效",
                        422,
                    )
                updates["input_url"] = input_url
                updates["domain"] = parsed.domain
                updates["site_key"] = parsed.site_key or parsed.domain
                url_changed = True
        if "parent_id" in updates:
            target_parent = updates["parent_id"]
            if target_parent is not None:
                parent = store.get_workbench_node(target_parent)
                if parent is None:
                    raise _error(
                        "NOT_FOUND",
                        f"unknown workbench parent: {target_parent}",
                        404,
                    )
                if parent.node_type != "group":
                    raise _error(
                        "INVALID_PARENT",
                        "parent must be a workbench group",
                        409,
                    )
        if "limits" in updates and updates["limits"] is None:
            updates.pop("limits")
        next_mode = updates.get("collection_mode", definition.collection_mode)
        if next_mode == "sample":
            sample_limits = dict(updates.get("limits", definition.limits or {}))
            updates["limits"] = _with_sample_defaults(sample_limits)
        if (
            updates.get("collection_mode") == "formal"
            and "limits" not in updates
            and is_legacy_sample_limits(definition.limits or {})
        ):
            limits = dict(definition.limits or {})
            for key in SAMPLE_COLLECTION_LIMITS:
                limits.pop(key, None)
            updates["limits"] = limits
        if not updates:
            return {
                "definition": _workbench_definition_payload(definition),
                "node": {
                    "node_id": node.node_id,
                    "node_type": node.node_type,
                    "parent_id": node.parent_id,
                    "name": node.name,
                    "sort_order": node.sort_order,
                },
                "url_changed": False,
            }
        try:
            updated = store.update_workbench_task(node_id, utc_now(), **updates)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            code = "INVALID_MOVE" if "parent_id" in updates else "INVALID_TASK"
            status = 409 if "parent_id" in updates else 400
            raise _error(code, str(exc), status) from exc
        refreshed = store.get_workbench_node(node_id)
        if refreshed is None:
            raise _error("NOT_FOUND", f"unknown workbench node: {node_id}", 404)
        return {
            "definition": _workbench_definition_payload(updated),
            "node": {
                "node_id": refreshed.node_id,
                "node_type": refreshed.node_type,
                "parent_id": refreshed.parent_id,
                "name": refreshed.name,
                "sort_order": refreshed.sort_order,
            },
            "url_changed": url_changed,
        }

    def _attach_run_to_workbench(
        task: Task,
        parent_id: str | None,
        name: str | None = None,
    ) -> dict[str, Any]:
        task_id = task.task_id
        existing_run = next(
            (run for run in store.list_workbench_task_runs() if run.task_id == task_id),
            None,
        )
        if existing_run is not None:
            return {
                "task_id": task_id,
                "node_id": existing_run.node_id,
                "created": False,
                "attached": False,
            }
        if parent_id:
            parent = store.get_workbench_node(parent_id)
            if parent is None:
                raise _error("NOT_FOUND", f"unknown workbench parent: {parent_id}", 404)
            if parent.node_type != "group":
                raise _error("INVALID_PARENT", "parent must be a workbench group", 409)
        site_key = task.site_key or task.domain_key or task.plan_id
        if "." not in site_key and task.domain_key:
            site_key = task.domain_key
        site_key = site_key.removeprefix("www.")
        definitions = store.list_workbench_task_defs()
        existing = next(
            (
                definition
                for definition in definitions
                if definition.site_key.removeprefix("www.") == site_key
            ),
            None,
        )
        if existing is not None:
            store.attach_workbench_run(existing.node_id, task_id, utc_now())
            return {
                "task_id": task_id,
                "node_id": existing.node_id,
                "created": False,
                "attached": True,
            }
        if rules is None or not rules.is_dir():
            raise _error("RULES_NOT_CONFIGURED", "serve --rules-dir is not set", 400)
        entries = _rule_entries(rules)
        matches = [
            entry
            for entry in entries
            if entry.get("rule_id") == task.plan_id
            and entry.get("rule_version") == task.plan_version
        ]
        if len(matches) != 1 or not matches[0].get("valid"):
            raise _error(
                "RULE_NOT_AVAILABLE",
                "任务使用的规则包当前不可用，无法加入任务树",
                409,
            )
        entry = matches[0]
        if task.task_type not in entry.get("task_types", []):
            raise _error(
                "INVALID_TASK_TYPE",
                f"rule does not support {task.task_type}",
                400,
            )
        domain = (task.domain_key or site_key).removeprefix("www.")
        rule_domains = [
            _workbench_host_key(str(item)) for item in entry.get("domains", [])
        ]
        if rule_domains and _workbench_host_key(domain) not in rule_domains:
            raise _error("RULE_SITE_MISMATCH", "站点域名与规则包不匹配", 422)
        input_url = str(
            task.input.get("input_url")
            or task.input.get("target_entry")
            or task.input.get("sample_url")
            or ""
        ).strip()
        if not input_url:
            input_url = f"https://{domain}/"
        limits = {
            key: task.limits[key]
            for key in ("max_urls", "max_products", "max_seconds", "max_attempts")
            if task.limits.get(key) is not None
        }
        mode = task.input.get("collection_mode")
        now = utc_now()
        siblings = [
            node for node in store.list_workbench_nodes() if node.parent_id == parent_id
        ]
        node = WorkbenchNode(
            node_id=f"n-{uuid.uuid4().hex[:12]}",
            node_type="task",
            name=(name or site_key).strip(),
            parent_id=parent_id,
            sort_order=max((item.sort_order for item in siblings), default=-1) + 1,
            created_at=now,
            updated_at=now,
        )
        try:
            (
                task_rule_id,
                task_rule_version,
                task_rule_path,
                task_rule_record,
            ) = _copy_rule_for_task(
                rules,
                node.node_id,
                str(entry["path"]),
                task.plan_version,
                now,
            )
        except (OSError, ValueError) as exc:
            raise _error(
                "RULE_NOT_AVAILABLE",
                f"任务规则副本失败：{exc}",
                409,
            ) from exc
        definition = WorkbenchTaskDef(
            node_id=node.node_id,
            input_url=input_url,
            domain=domain,
            site_key=site_key,
            country=None,
            language=None,
            market=task.market,
            category=None,
            task_type=task.task_type,
            collection_mode=mode if mode in {"sample", "formal"} else "formal",
            rule_id=task_rule_id,
            rule_version=task_rule_version,
            rule_path=task_rule_path,
            limits=limits,
            proxy=str(task.input.get("proxy") or "").strip() or None,
            note=None,
            created_at=now,
            updated_at=now,
        )
        try:
            store.create_workbench_task(node, definition)
            store.create_rule_version(task_rule_record)
            store.attach_workbench_run(node.node_id, task_id, now)
        except (ValueError, KeyError) as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return {
            "task_id": task_id,
            "node_id": node.node_id,
            "created": True,
            "attached": True,
        }

    @app.post("/api/workbench/runs/{task_id}/attach")
    def attach_workbench_run(
        task_id: str, payload: WorkbenchRunAttachRequest
    ) -> dict[str, Any]:
        task = store.get_task(task_id)
        if task is None:
            raise _error("NOT_FOUND", f"unknown task: {task_id}", 404)
        return _attach_run_to_workbench(task, payload.parent_id, payload.name)

    @app.get("/api/workbench/runs/{task_id}/config")
    def get_workbench_run_config(task_id: str) -> dict[str, Any]:
        task = store.get_task(task_id)
        if task is None:
            raise _error("NOT_FOUND", f"unknown task: {task_id}", 404)
        return _workbench_run_config_payload(
            store,
            root,
            task,
            default_per_domain_rps=per_domain_rps,
        )

    @app.patch("/api/workbench/runs/{task_id}/config")
    def update_workbench_run_config(
        task_id: str, payload: WorkbenchRunConfigUpdate
    ) -> dict[str, Any]:
        task = store.get_task(task_id)
        if task is None:
            raise _error("NOT_FOUND", f"unknown task: {task_id}", 404)
        limits_update = (
            payload.limits.model_dump(exclude_unset=True) if payload.limits else {}
        )
        rate_update = (
            payload.rate.model_dump(exclude_unset=True) if payload.rate else {}
        )
        for key in ("max_attempts",):
            if key in limits_update and limits_update[key] is None:
                raise _error(
                    "INVALID_LIMITS", f"{key} cannot be empty", 422
                )
        for key in ("concurrency", "per_domain_rps", "delay_ms"):
            if key in rate_update and rate_update[key] is None:
                raise _error(
                    "INVALID_LIMITS", f"{key} cannot be empty", 422
                )
        merged_limits = dict(task.limits)
        for key in (
            "max_urls",
            "max_products",
            "max_seconds",
            "max_navigation",
            "max_sitemaps",
        ):
            if key in limits_update:
                value = limits_update[key]
                merged_limits[key] = None if value is None else int(value)
        if "max_attempts" in limits_update:
            merged_limits["max_attempts"] = int(limits_update["max_attempts"])
        merged_input = dict(task.input)
        merged_rate = dict(task.input.get("rate_policy") or {})
        proxy_update = "proxy" in payload.model_fields_set
        proxy_value: str | None = None
        if proxy_update:
            raw_proxy = str(payload.proxy or "").strip()
            if raw_proxy:
                try:
                    proxy_value = validate_proxy_url(raw_proxy)
                except ImageProxyConfigError as exc:
                    raise _error("INVALID_PROXY", str(exc), 422) from exc
            if proxy_value:
                merged_input["proxy"] = proxy_value
            else:
                merged_input.pop("proxy", None)
        run_changed = proxy_update or any(
            key in limits_update
            for key in (
                "max_urls",
                "max_products",
                "max_seconds",
                "max_attempts",
                "max_navigation",
                "max_sitemaps",
            )
        )
        resume_required = proxy_update and task.state in {"RUNNING", "PAUSING"}
        if "concurrency" in rate_update:
            value = int(rate_update["concurrency"])
            merged_limits["concurrency"] = {
                "navigation": value,
                "product": value,
            }
            merged_rate["concurrency"] = value
            run_changed = True
            resume_required = resume_required or task.state == "RUNNING"
        if "per_domain_rps" in rate_update:
            value = round(float(rate_update["per_domain_rps"]), 3)
            merged_rate["per_domain_rps"] = value
            run_changed = True
            resume_required = resume_required or task.state == "RUNNING"
        if "delay_ms" in rate_update:
            value = int(rate_update["delay_ms"])
            merged_limits["fetch_delay_ms"] = value
            merged_rate["delay_ms"] = value
            run_changed = True
            resume_required = resume_required or task.state == "RUNNING"
        if merged_rate:
            merged_input["rate_policy"] = merged_rate
        run = next(
            (
                item
                for item in store.list_workbench_task_runs()
                if item.task_id == task_id
            ),
            None,
        )
        definition = store.get_workbench_task_def(run.node_id) if run else None
        editable_states = {"QUEUED", "RUNNING", "PAUSED", "PAUSING"}
        continued = False
        applied_run = False
        warnings: list[str] = []
        if payload.action == "continue":
            result = _load_result(root, task_id)
            can_continue = _workbench_run_can_continue(
                store,
                task,
                result,
                definition_mode=(
                    definition.collection_mode if definition is not None else None
                ),
            )
            if can_continue["cross_mode"]:
                raise _error(
                    "TASK_NOT_CONTINUABLE",
                    can_continue["continue_hint"]
                    or "任务已切换采集模式，当前运行不能跨模式续采；请新建运行",
                    409,
                )
            if task.state != "FINISHED" or not can_continue["can_continue"]:
                raise _error(
                    "TASK_NOT_CONTINUABLE",
                    "该运行没有可续采的剩余工作，或当前状态不允许续采",
                    409,
                )
            _proxy_gate(merged_input.get("proxy"))
            try:
                updated = store.continue_task(
                    task_id,
                    limits=merged_limits,
                    input=merged_input,
                    reset_navigation=payload.reset_discovery,
                )
            except TaskTransitionError as exc:
                raise _error("TASK_NOT_CONTINUABLE", str(exc), 409) from exc
            continued = True
            applied_run = True
            if payload.reset_discovery:
                warnings.append(
                    "已重置发现项；续采会重新请求入口、分类或 sitemap。"
                )
            warnings.append("续采已排入队列，保留此前已采结果。")
        elif task.state in editable_states:
            if run_changed:
                store.update_task(
                    task_id,
                    limits=merged_limits,
                    input=merged_input,
                )
                applied_run = True
            updated = store.get_task(task_id) or task
            if resume_required:
                pending_fields: list[str] = []
                if any(
                    key in rate_update
                    for key in ("concurrency", "per_domain_rps", "delay_ms")
                ):
                    pending_fields.append("并发、每域 RPS 和请求间隔")
                if proxy_update:
                    pending_fields.append("代理")
                warnings.append(
                    f"{'、'.join(pending_fields)}会在暂停并继续后生效。"
                )
            if task.state == "RUNNING" and any(
                key in limits_update
                for key in ("max_navigation", "max_sitemaps")
            ):
                warnings.append(
                    "发现上限已写入账本；已经结束的入口不会自动重跑，需要续采或下次运行重新发现。"
                )
        elif definition is not None:
            updated = task
            warnings.append("历史运行限额不变；新参数只用于之后的运行。")
            if proxy_update:
                warnings.append("已结束运行的实际出口不变。")
        else:
            raise _error(
                "TASK_NOT_EDITABLE",
                "该运行已结束且未关联任务定义，不能修改运行配置",
                409,
            )
        definition_updated = False
        if payload.sync_definition and definition is not None:
            definition_limits = dict(definition.limits)
            for key in LIMIT_KEYS:
                if key in limits_update:
                    definition_limits[key] = merged_limits.get(key)
            if "concurrency" in rate_update:
                definition_limits["concurrency"] = int(rate_update["concurrency"])
            if "per_domain_rps" in rate_update:
                definition_limits["per_domain_rps"] = round(
                    float(rate_update["per_domain_rps"]), 3
                )
            if "delay_ms" in rate_update:
                definition_limits["delay_ms"] = int(rate_update["delay_ms"])
            try:
                store.update_workbench_task(
                    definition.node_id,
                    utc_now(),
                    limits=definition_limits,
                    **({"proxy": proxy_value} if proxy_update else {}),
                )
                definition_updated = True
            except (KeyError, ValueError) as exc:
                if applied_run:
                    warnings.append(f"运行已保存，但任务定义同步失败：{exc}")
                else:
                    raise _error("TASK_NOT_EDITABLE", str(exc), 409) from exc
        elif payload.sync_definition:
            warnings.append("该运行未加入任务树，未同步任务定义。")
        if (applied_run or definition_updated) and any(
            key in limits_update and limits_update[key] is None
            for key in ("max_products", "max_seconds", "max_urls")
        ):
            warnings.append("本次保存已取消对应预算上限。")
        summary = _summary(store, updated, root)
        return {
            "task": summary,
            "applied": {
                "run": applied_run,
                "definition": definition_updated,
                "continued": continued,
                "resume_required": resume_required,
            },
            "warnings": warnings,
        }

    def _ensure_default_workbench_group() -> tuple[WorkbenchNode, bool]:
        nodes = store.list_workbench_nodes()
        existing = next(
            (
                node
                for node in nodes
                if node.node_type == "group" and node.name == "Default"
            ),
            None,
        )
        if existing is not None:
            return existing, False
        siblings = [node for node in nodes if node.parent_id is None]
        now = utc_now()
        node = WorkbenchNode(
            node_id=f"g-{uuid.uuid4().hex[:12]}",
            node_type="group",
            name="Default",
            parent_id=None,
            sort_order=max((item.sort_order for item in siblings), default=-1) + 1,
            created_at=now,
            updated_at=now,
        )
        try:
            created = store.create_workbench_group(node)
        except ValueError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return created, True

    @app.post("/api/workbench/defaults/attach-unassigned")
    def attach_unassigned_workbench_runs() -> dict[str, Any]:
        mapped = {run.task_id for run in store.list_workbench_task_runs()}
        dismissed = store.list_workbench_dismissals()
        tasks = [
            task
            for task in store.list_tasks()
            if task.archived_at is None
            and task.task_id not in mapped
            and task.task_id not in dismissed
        ]
        existing_default = next(
            (
                node
                for node in store.list_workbench_nodes()
                if node.node_type == "group" and node.name == "Default"
            ),
            None,
        )
        if not tasks:
            return {
                "default_group": (
                    {
                        "node_id": existing_default.node_id,
                        "name": existing_default.name,
                        "created": False,
                    }
                    if existing_default is not None
                    else None
                ),
                "processed": 0,
                "attached": [],
                "skipped": [],
            }
        default_group, created_group = _ensure_default_workbench_group()
        attached: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for task in tasks:
            try:
                result = _attach_run_to_workbench(task, default_group.node_id, None)
                attached.append({**result, "site_key": task.site_key or task.domain_key})
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, dict) else {}
                skipped.append(
                    {
                        "task_id": task.task_id,
                        "site_key": task.site_key or task.domain_key,
                        "code": detail.get("code") or "ATTACH_FAILED",
                        "reason": detail.get("message") or str(exc.detail),
                    }
                )
        return {
            "default_group": {
                "node_id": default_group.node_id,
                "name": default_group.name,
                "created": created_group,
            },
            "processed": len(tasks),
            "attached": attached,
            "skipped": skipped,
        }

    @app.post("/api/workbench/tasks/{node_id}/start", status_code=202)
    def start_workbench_task(
        node_id: str, payload: WorkbenchStartRequest | None = None
    ) -> dict[str, Any]:
        if rules is None or not rules.is_dir():
            raise _error("RULES_NOT_CONFIGURED", "serve --rules-dir is not set", 400)
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        if not definition.rule_version or not definition.rule_path:
            if build_manager is None or builds_disabled:
                raise _error(
                    "BUILD_UNAVAILABLE",
                    "构建服务不可用；请配置规则目录后重启",
                    409,
                )
            target = BuildTarget.from_workbench_definition(definition)
            active_builds = store.list_builds(
                site_key=definition.site_key,
                states=ACTIVE_BUILD_STATES,
                limit=1,
            )
            if active_builds:
                build = active_builds[0]
                return {
                    "accepted": [],
                    "task": None,
                    "onboarding": [
                        {
                            "site_key": definition.site_key,
                            "build_id": build.build_id,
                        }
                    ],
                    "build": build_summary(build.build_id),
                }
            budget, _ = build_manager.onboarding_budget()
            _proxy_gate(definition.proxy)
            try:
                build = build_manager.start(
                    target,
                    max_products=6,
                    max_total_seconds=budget["max_seconds"],
                    repair_rounds=1,
                    proxy=definition.proxy,
                    auto_collect=True,
                    workbench_node_id=node_id,
                    origin_task_id=node_id,
                    build_assist=definition.browser_assist,
                    **budget,
                )
            except BuildError as exc:
                raise _error("BUILD_ERROR", str(exc), 409) from exc
            return {
                "accepted": [],
                "task": None,
                "onboarding": [
                    {
                        "site_key": definition.site_key,
                        "build_id": build.build_id,
                    }
                ],
                "build": build_summary(build.build_id),
            }
        requested_version = (
            (payload.rule_version or "").strip() if payload is not None else ""
        ) or None
        current_version = definition.rule_version or None
        selected_version = requested_version or current_version
        is_current_rule = bool(selected_version) and selected_version == current_version
        selected_record = (
            store.get_rule_version(definition.rule_id, selected_version)
            if definition.rule_id and selected_version
            else None
        )
        if requested_version and not is_current_rule:
            if selected_record is None:
                raise _error(
                    "RULE_NOT_FOUND",
                    f"任务没有规则版本：{definition.rule_id}@{requested_version}",
                    404,
                )
            if selected_record.status not in {"active", "superseded"}:
                raise _error(
                    "RULE_STATUS",
                    f"规则 {requested_version} 状态为 {selected_record.status}；"
                    "只有已生效或已替换的版本可以按版本运行",
                    409,
                    {"rule_version": requested_version},
                )
        if (
            is_current_rule
            and selected_record is not None
            and selected_record.status in {"rejected", "retired"}
        ):
            raise _error(
                "RULE_STATUS",
                f"任务规则状态为 {selected_record.status}；请先更新任务版本",
                409,
            )
        selected_rule_path = (
            selected_record.path
            if requested_version and selected_record is not None and not is_current_rule
            else definition.rule_path
        )
        active_builds = store.list_builds(
            site_key=definition.site_key,
            states=ACTIVE_BUILD_STATES,
            limit=1,
        )
        if active_builds:
            active_build = active_builds[0]
            raise _error(
                "BUILD_ACTIVE",
                f"站点有构建进行中：{active_build.build_id}；"
                "请等待构建结束或取消后再启动运行",
                409,
                {"build_id": active_build.build_id},
            )
        runs = [
            run for run in store.list_workbench_task_runs() if run.node_id == node_id
        ]
        latest: Task | None = None
        for run in sorted(runs, key=lambda item: item.created_at):
            latest = store.get_task(run.task_id) or latest
        if latest is not None and latest.state not in TERMINAL_TASK_STATES:
            raise _error(
                "WORKBENCH_TASK_ACTIVE",
                f"task is already active: {latest.task_id}",
                409,
            )
        rule_path = (rules / str(selected_rule_path)).resolve()
        if not rule_path.is_file():
            raise _error("INVALID_RULE", "rule package file is missing", 409)
        try:
            package = load_rule(rule_path)
        except (RuleError, ContractError) as exc:
            raise _error("INVALID_RULE", str(exc), 409) from exc
        if (
            package.rule_id != definition.rule_id
            or package.rule_version != selected_version
        ):
            raise _error(
                "RULE_VERSION_MISMATCH",
                "规则文件为 "
                f"{package.rule_id}@{package.rule_version}，"
                f"本次运行绑定 {definition.rule_id}@{selected_version}",
                409,
            )
        if _rule_requires_headful(package) and not definition.browser_assist:
            raise _error(
                "HEADFUL_FORBIDDEN",
                "规则要求有头浏览器；请先在任务设置中开启“允许有头浏览器”，"
                "或改用无头规则。",
                409,
            )
        actual_sha256 = hashlib.sha256(rule_path.read_bytes()).hexdigest()
        if selected_record is not None and actual_sha256 != selected_record.sha256:
            raise _error(
                "RULE_HASH_MISMATCH",
                f"规则文件哈希与账本不一致：{definition.rule_id}@"
                f"{selected_version}",
                409,
            )
        rule_market = _normalize_market_value(package.site.get("market"))
        task_market = _normalize_market_value(definition.market)
        if rule_market and task_market and rule_market != task_market:
            raise _error(
                "SITE_MARKET_MISMATCH",
                f"市场不匹配：规则 {rule_market}，任务 {task_market}",
                409,
            )
        sample_url = (
            payload.sample_url.strip()
            if payload is not None and payload.sample_url
            else ""
        )
        sample_entry: str | None = None
        if sample_url:
            parsed_sample = urlsplit(sample_url)
            if (
                parsed_sample.scheme not in {"http", "https"}
                or not parsed_sample.netloc
            ):
                raise _error(
                    "INVALID_SAMPLE_URL",
                    "sample_url must be an absolute http(s) URL",
                    400,
                )
            allowed_hosts = {
                (urlsplit(str(origin)).hostname or "").lower()
                for origin in package.site.get("allowed_origins") or []
            }
            allowed_hosts.add((definition.domain or "").lower())
            sample_host = (parsed_sample.hostname or "").lower()
            if sample_host not in allowed_hosts:
                raise _error(
                    "SAMPLE_URL_OUTSIDE_SITE",
                    f"sample_url host {sample_host!r} is outside the site",
                    400,
                )
            sample_entry = target_entry(sample_url)
            if (
                not sample_entry
                or target_entry_mode(package, sample_entry) != "product"
            ):
                raise _error(
                    "SAMPLE_URL_NOT_PRODUCT",
                    "sample_url is not a product URL covered by the bound rule",
                    400,
                )
        seed_urls = [
            value.strip()
            for value in (payload.seed_urls if payload is not None else None) or []
            if value.strip()
        ]
        if seed_urls and sample_url:
            raise _error(
                "INVALID_START_REQUEST",
                "sample_url and seed_urls cannot be combined",
                400,
            )
        allowed_hosts = {
            (urlsplit(str(origin)).hostname or "").lower()
            for origin in package.site.get("allowed_origins") or []
        }
        allowed_hosts.add((definition.domain or "").lower())
        seed_entries: list[str] = []
        for raw in seed_urls:
            parsed_seed = urlsplit(raw)
            if parsed_seed.scheme not in {"http", "https"} or not parsed_seed.netloc:
                raise _error(
                    "INVALID_SEED_URL",
                    f"seed_urls must be absolute http(s) URLs: {raw}",
                    400,
                )
            seed_host = (parsed_seed.hostname or "").lower()
            if seed_host not in allowed_hosts:
                raise _error(
                    "SEED_URL_OUTSIDE_SITE",
                    f"seed_urls host {seed_host!r} is outside the site",
                    400,
                )
            entry = target_entry(raw)
            if not entry or target_entry_mode(package, entry) != "product":
                raise _error(
                    "SEED_URL_NOT_PRODUCT",
                    f"seed_urls entry is not a product URL covered by the rule: {raw}",
                    400,
                )
            seed_entries.append(raw)
        preview = _workbench_start_preview_payload(
            store,
            node_id,
            rules_dir=rules,
            sample_url=sample_url or None,
            rule_version=requested_version,
            proxy_monitor=app.state.proxy_monitor,
            fallback_proxy=_fallback_proxy(),
        )
        missing_acks: list[tuple[str, str]] = []
        if preview["acknowledge"]["historical_rule"] and not (
            payload is not None and payload.acknowledge_historical
        ):
            missing_acks.append(
                (
                    "HISTORICAL_RULE_ACK_REQUIRED",
                    (
                        f"本次运行使用历史规则 {definition.rule_id}@"
                        f"{selected_version}，不是任务当前规则 "
                        f"{current_version or '未绑定'}；确认后结果会标记 STALE_RULE。"
                    ),
                )
            )
        if preview["acknowledge"]["stale_rule"] and not (
            payload is not None and payload.acknowledge_stale
        ):
            missing_acks.append(
                (
                    "STALE_RULE_ACK_REQUIRED",
                    (
                        "任务绑定旧规则，请确认后以 "
                        f"{definition.rule_version} 启动；结果会标记 STALE_RULE。"
                    ),
                )
            )
        if preview["acknowledge"]["unlimited_limits"] and not (
            payload is not None and payload.acknowledge_unlimited
        ):
            missing_acks.append(
                (
                    "FORMAL_LIMITS_ACK_REQUIRED",
                    "正式采集存在未设置的上限，请确认后启动。",
                )
            )
        if missing_acks:
            code, message = missing_acks[0]
            raise _error(code, message, 409, {"preview": preview})
        definition_limits = dict(definition.limits or {})
        if sample_entry:
            # A sample run deliberately tests one concrete product page.
            definition_limits["max_products"] = 1
        if seed_entries:
            # A targeted retry only crawls the supplied product URLs.
            definition_limits["max_products"] = max(
                int(definition_limits.get("max_products") or 0),
                len(seed_entries),
            )
            definition_limits["max_urls"] = max(
                int(definition_limits.get("max_urls") or 0),
                len(seed_entries),
            )
            definition_limits["max_seconds"] = max(
                int(definition_limits.get("max_seconds") or 0),
                min(3600, max(600, len(seed_entries) * 15)),
            )
        policy = load_collection_policy(store)
        if definition.collection_mode == "formal":
            base_limits = formal_collection_limits(policy)
        else:
            base_limits = {
                "max_urls": 100,
                "max_products": 20,
                "max_seconds": 180,
            }
        effective_limits = {
            key: (
                definition_limits[key]
                if key in definition_limits
                else base_limits[key]
            )
            for key in ("max_urls", "max_products", "max_seconds")
        }
        rate_policy = {
            **default_rate_overrides(policy),
            **load_policies(store).get(
                normalize_domain(definition.domain), {}
            ),
        }
        raw_concurrency = definition_limits.get("concurrency")
        if isinstance(raw_concurrency, dict):
            raw_concurrency = raw_concurrency.get(
                "product", raw_concurrency.get("navigation")
            )
        if raw_concurrency is not None:
            rate_policy["concurrency"] = int(raw_concurrency)
        if definition_limits.get("per_domain_rps") is not None:
            rate_policy["per_domain_rps"] = float(
                definition_limits["per_domain_rps"]
            )
        if definition_limits.get("delay_ms") is not None:
            rate_policy["delay_ms"] = int(definition_limits["delay_ms"])
        max_attempts = definition_limits.get("max_attempts")
        if max_attempts is None:
            max_attempts = rate_policy.get("max_attempts", 2)
        _proxy_gate(definition.proxy)
        try:
            task = build_task(
                rule_path=rule_path,
                task_id=new_web_task_id(definition.domain),
                task_type=definition.task_type,
                max_urls=effective_limits["max_urls"],
                max_products=effective_limits["max_products"],
                max_seconds=effective_limits["max_seconds"],
                max_attempts=int(max_attempts),
                proxy=definition.proxy,
                target_entry=sample_entry or target_entry(definition.input_url),
                seed_urls=seed_entries or None,
                discover=not bool(seed_entries),
                concurrency=rate_policy.get("concurrency"),
                delay_ms=rate_policy.get("delay_ms"),
                retry_backoff_ms=rate_policy.get("backoff_ms"),
                rate_policy=rate_policy,
                max_navigation=definition_limits.get("max_navigation"),
                browser_assist=definition.browser_assist,
            )
        except (RuleError, ContractError) as exc:
            raise _error("INVALID_RULE", str(exc), 400) from exc
        task.site_key = definition.site_key
        task.domain_key = definition.domain
        task.market = definition.market or task.market
        task.input["collection_mode"] = definition.collection_mode
        task.input["workbench_node_id"] = node_id
        task.input["run_scope"] = (
            "sample" if sample_url else ("targeted" if seed_entries else "full")
        )
        if requested_version and not is_current_rule:
            # The run keeps its own frozen rule snapshot; the task pointer is
            # untouched so a comparison run never silently promotes a revision.
            task.input["rule_version_override"] = selected_version
            task.input["rule_version_override_reason"] = "historical_rule_run"
        if sample_url:
            task.input["sample_url"] = sample_url
            if latest is not None:
                task.input["sample_baseline_task_id"] = latest.task_id
        if seed_entries:
            task.input["targeted_retry"] = True
        task.state = "QUEUED"
        request_id = (
            payload.request_id
            if payload is not None and payload.request_id
            else f"wb-{uuid.uuid4().hex[:16]}"
        )
        request_json = json.dumps(
            {
                "node_id": node_id,
                "rule_id": definition.rule_id,
                "rule_version": selected_version,
                "current_rule_version": current_version,
                "limits": effective_limits,
                "rate_policy": rate_policy,
                "browser_assist": bool(definition.browser_assist),
                **({"sample_url": sample_url} if sample_url else {}),
                **({"seed_urls": seed_entries} if seed_entries else {}),
            },
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        try:
            created_task, created = store.create_workbench_run(
                task,
                node_id=node_id,
                request_id=request_id,
                request_json=request_json,
            )
        except (ValueError, RequestConflictError) as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return {
            "created": created,
            "task": _summary(store, created_task, root),
            "node_id": node_id,
        }

    def _workbench_task_export_run(
        node_id: str,
        run_id: str | None,
        partial: bool,
    ) -> tuple[Task, str]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error("NOT_FOUND", f"unknown workbench task: {node_id}", 404)
        mapped = {
            run.task_id
            for run in store.list_workbench_task_runs()
            if run.node_id == node_id
        }

        def usable(task: Task, *, allow_active: bool = False) -> bool:
            if _is_sample_task(task):
                return False
            return task.state in {"FINISHED", "CANCELLED"} or allow_active

        if run_id:
            task = store.get_task(run_id)
            if task is None or run_id not in mapped:
                raise _error(
                    "NOT_FOUND",
                    f"run {run_id} does not belong to task {node_id}",
                    404,
                )
            if _is_sample_task(task):
                raise _error(
                    "SAMPLE_RUN_NOT_EXPORTABLE",
                    "样本运行不能作为任务结果导出",
                    409,
                )
            if not usable(task, allow_active=partial):
                raise _error(
                    "EXPORT_NOT_READY",
                    "run is not terminal; use partial=true",
                    409,
                )
            return task, "explicit_run"

        production = [
            task
            for task_id in mapped
            for task in [store.get_task(task_id)]
            if task is not None and usable(task)
        ]
        if production:
            latest = max(
                production,
                key=lambda task: (task.started_at or task.created_at or "", task.task_id),
            )
            return latest, "latest_production"

        if partial:
            active = [
                task
                for task_id in mapped
                for task in [store.get_task(task_id)]
                if task is not None and usable(task, allow_active=True)
            ]
            if active:
                latest = max(
                    active,
                    key=lambda task: (
                        task.started_at or task.created_at or "",
                        task.task_id,
                    ),
                )
                return latest, "partial"

        raise _error(
            "TASK_EXPORT_NOT_READY",
            "task has no exportable production run",
            409,
            {"node_id": node_id},
        )

    @app.get("/api/workbench/tasks/{node_id}/export")
    def export_workbench_task(
        node_id: str,
        run_id: str | None = None,
        partial: bool = False,
    ) -> Response:
        task, selection = _workbench_task_export_run(node_id, run_id, partial)
        node = store.get_workbench_node(node_id)
        return _task_export_response(
            task,
            partial,
            {
                "node_id": node_id,
                "task_name": node.name if node is not None else None,
                "selection": selection,
                "requested_run_id": run_id,
            },
        )

    @app.get("/api/workbench/recent")
    def list_workbench_recent(
        scope: Literal["recent", "running", "removed"] = "recent",
        q: Annotated[str, Query(max_length=200)] = "",
        limit: Annotated[int, Query(ge=1, le=200)] = 100,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        return _workbench_recent_payload(
            store,
            root,
            scope=scope,
            query=q,
            limit=limit,
            offset=offset,
        )

    @app.post("/api/workbench/recent/dismiss")
    def dismiss_workbench_recent_bulk(
        request: WorkbenchRecentDismissRequest,
    ) -> dict[str, Any]:
        task_ids = list(dict.fromkeys(request.task_ids))
        tasks = {task_id: store.get_task(task_id) for task_id in task_ids}
        missing = [task_id for task_id, task in tasks.items() if task is None]
        if missing:
            raise _error("NOT_FOUND", f"unknown task: {', '.join(missing)}", 404)
        non_terminal = [
            task_id
            for task_id, task in tasks.items()
            if task is not None and task.state not in TERMINAL_TASK_STATES
        ]
        if non_terminal:
            raise _error(
                "NON_TERMINAL_TASK",
                "只有已结束的任务可以从最近列表移除: " + ", ".join(non_terminal),
                409,
            )
        store.dismiss_workbench_runs(task_ids)
        return {"task_ids": task_ids, "dismissed": True}

    @app.post("/api/workbench/recent/{task_id}/dismiss")
    def dismiss_workbench_recent(task_id: str) -> dict[str, Any]:
        task = require_task(task_id)
        if task.state not in TERMINAL_TASK_STATES:
            raise _error(
                "NON_TERMINAL_TASK",
                "只有已结束的任务可以从最近列表移除",
                409,
            )
        store.dismiss_workbench_runs([task_id])
        return {"task_id": task_id, "dismissed": True}

    @app.post("/api/workbench/recent/{task_id}/restore")
    def restore_workbench_recent(task_id: str) -> dict[str, Any]:
        require_task(task_id)
        store.restore_workbench_runs([task_id])
        return {"task_id": task_id, "dismissed": False}

    @app.get("/api/workbench/nodes/{node_id}")
    def get_workbench_node(node_id: str) -> dict[str, Any]:
        node = store.get_workbench_node(node_id)
        if node is None:
            raise _error("NOT_FOUND", f"unknown workbench node: {node_id}", 404)
        definition = store.get_workbench_task_def(node_id)
        return {
            "node": {
                "node_id": node.node_id,
                "node_type": node.node_type,
                "parent_id": node.parent_id,
                "name": node.name,
                "sort_order": node.sort_order,
            },
            "definition": _workbench_definition_payload(definition),
            "path": _workbench_path(
                node,
                {item.node_id: item for item in store.list_workbench_nodes()},
            ),
        }

    def _cleanup_request_id(request: WorkbenchCleanupRequest) -> str:
        value = (request.request_id or "").strip()
        return value or f"cleanup-{uuid.uuid4().hex[:12]}"

    def _cleanup_level_entry(
        preview: dict[str, Any], level: str
    ) -> dict[str, Any] | None:
        return next(
            (
                item
                for item in preview.get("levels", [])
                if item.get("level") == level
            ),
            None,
        )

    def _cleanup_validate(
        preview: dict[str, Any],
        request: WorkbenchCleanupRequest,
        *,
        level: str,
        disposition: str = "purge",
    ) -> dict[str, Any]:
        entry = _cleanup_level_entry(preview, level)
        if entry is None:
            raise _error(
                "INVALID_CLEANUP_LEVEL",
                f"unsupported cleanup level for this target: {level}",
                400,
            )
        if not entry["available"]:
            raise _error(
                "CLEANUP_BLOCKED",
                "当前清理方式不可用",
                409,
                {
                    "level": level,
                    "blockers": entry.get("blockers") or [],
                },
            )
        requires = list(entry.get("requires") or [])
        if level in {"delete_run", "delete_task", "remove_task"}:
            requires = list(
                entry.get(
                    "requires_trash" if disposition == "trash" else "requires_purge",
                    requires,
                )
                or []
            )
        missing: list[str] = []
        target_name = str(preview.get("name") or "").strip()
        for requirement in requires:
            if requirement == "confirm_name":
                if not target_name or (request.confirm_name or "").strip() != target_name:
                    missing.append(requirement)
            elif requirement == "accept_trash":
                if not bool(request.accept_trash):
                    missing.append(requirement)
            elif not bool(getattr(request, requirement, False)):
                missing.append(requirement)
        if missing:
            raise _error(
                "CLEANUP_CONFIRMATION_REQUIRED",
                "清理影响尚未确认",
                409,
                {
                    "level": level,
                    "disposition": disposition,
                    "requires": missing,
                    "target_name": target_name or None,
                },
            )
        return entry

    def _cleanup_files(
        task_ids: list[str], level: str
    ) -> dict[str, Any]:
        file_level = "full" if level in {"delete_run", "delete_task", "delete_runs"} else level
        total_bytes = 0
        total_files = 0
        residual_paths: list[str] = []
        errors: list[str] = []
        for task_id in task_ids:
            try:
                path = _task_output_dir(root, task_id)
            except ValueError as exc:
                residual_paths.append(task_id)
                errors.append(f"{task_id}: {exc}")
                continue
            result = remove_task_files(path, file_level)  # type: ignore[arg-type]
            total_bytes += int(result["bytes"])
            total_files += int(result["files"])
            residual_paths.extend(
                f"{task_id}/{item}" if item != "." else task_id
                for item in result["residual_paths"]
            )
            errors.extend(
                f"{task_id}: {item}" for item in result["errors"]
            )
        return {
            "bytes": total_bytes,
            "files": total_files,
            "residual_paths": residual_paths,
            "errors": errors,
            "status": "PARTIAL" if residual_paths else "DONE",
        }

    def _cleanup_component_files(
        task_ids: list[str], components: list[str]
    ) -> dict[str, Any]:
        file_components = [
            component for component in components if component in RUN_FILE_COMPONENTS
        ]
        total_bytes = 0
        total_files = 0
        residual_paths: list[str] = []
        errors: list[str] = []
        if not file_components:
            return {
                "bytes": 0,
                "files": 0,
                "residual_paths": [],
                "errors": [],
                "status": "DONE",
            }
        for task_id in task_ids:
            try:
                path = _task_output_dir(root, task_id)
            except ValueError as exc:
                residual_paths.append(task_id)
                errors.append(f"{task_id}: {exc}")
                continue
            result = remove_task_components(path, file_components)
            total_bytes += int(result["bytes"])
            total_files += int(result["files"])
            residual_paths.extend(
                f"{task_id}/{item}" if item != "." else task_id
                for item in result["residual_paths"]
            )
            errors.extend(f"{task_id}: {item}" for item in result["errors"])
        return {
            "bytes": total_bytes,
            "files": total_files,
            "residual_paths": residual_paths,
            "errors": errors,
            "status": "PARTIAL" if residual_paths else "DONE",
        }

    def _cleanup_component_plan(
        preview: dict[str, Any],
        request: WorkbenchCleanupRequest,
        *,
        target_type: str,
        disposition: str,
    ) -> dict[str, Any]:
        if request.level is not None:
            raise _error(
                "INVALID_CLEANUP_REQUEST",
                "components 与 level 只能二选一",
                400,
            )
        components = list(
            dict.fromkeys(str(item) for item in (request.components or []))
        )
        if not components:
            raise _error(
                "INVALID_CLEANUP_COMPONENTS",
                "至少选择一个清理组件",
                400,
            )
        invalid = [item for item in components if item not in COMPONENTS]
        if invalid:
            raise _error(
                "INVALID_CLEANUP_COMPONENTS",
                "包含不支持的清理组件",
                400,
                {"components": invalid},
            )
        if "run_record" in components:
            for component in RUN_FILE_COMPONENTS:
                if component not in components:
                    components.append(component)
            if int(preview.get("feedback_count") or 0) and "feedback" not in components:
                components.append("feedback")

        entries = {
            str(component.get("id")): component
            for component in preview.get("components") or []
        }
        forced = set(RUN_FILE_COMPONENTS) if "run_record" in components else set()
        blockers: list[str] = []
        for component_id in components:
            entry = entries.get(component_id)
            if entry is None:
                raise _error(
                    "INVALID_CLEANUP_COMPONENTS",
                    "组件不适用于当前目标",
                    400,
                    {"component": component_id},
                )
            if not entry.get("available") and not (
                component_id in forced and int(entry.get("bytes") or 0) == 0
            ):
                blockers.extend(
                    entry.get("blockers") or [f"{component_id} 当前不可用"]
                )
        if blockers:
            raise _error(
                "CLEANUP_BLOCKED",
                "当前清理项不可用",
                409,
                {"components": components, "blockers": list(dict.fromkeys(blockers))},
            )

        requirement_components = components
        if "run_record" in components:
            requirement_components = [
                component
                for component in components
                if component
                in {"run_record", "task_config", "feedback"}
            ]
        requires: set[str] = set()
        for component_id in requirement_components:
            entry = entries.get(component_id) or {}
            if component_id in {"run_record", "task_config"}:
                key = "requires_trash" if disposition == "trash" else "requires_purge"
                values = entry.get(key) or entry.get("requires") or []
            else:
                values = entry.get("requires") or []
            requires.update(values)
        if target_type in {"runs", "tasks"} and "confirm_name" in requires:
            requires.remove("confirm_name")
            requires.add("confirm_phrase")

        missing: list[str] = []
        target_name = str(preview.get("name") or "").strip()
        for requirement in sorted(requires):
            if requirement == "confirm_name":
                if not target_name or (request.confirm_name or "").strip() != target_name:
                    missing.append(requirement)
            elif requirement == "confirm_phrase":
                if (request.confirm_phrase or "").strip() != "彻底删除":
                    missing.append(requirement)
            elif requirement == "accept_trash":
                if not bool(request.accept_trash):
                    missing.append(requirement)
            elif not bool(getattr(request, requirement, False)):
                missing.append(requirement)
        if missing:
            raise _error(
                "CLEANUP_CONFIRMATION_REQUIRED",
                "清理影响尚未确认",
                409,
                {
                    "components": components,
                    "disposition": disposition,
                    "requires": missing,
                    "target_name": target_name or None,
                },
            )
        return {"components": components, "requires": sorted(requires)}

    def _cleanup_summary(
        preview: dict[str, Any], *, target_type: str
    ) -> dict[str, Any]:
        if target_type == "run":
            return {
                "runs": [
                    {
                        "task_id": preview.get("task_id"),
                        "state": preview.get("state"),
                        "outcome": preview.get("outcome"),
                        "plan_id": preview.get("plan_id"),
                        "plan_version": preview.get("plan_version"),
                        "counts": preview.get("counts") or {},
                        "started_at": preview.get("started_at"),
                        "finished_at": preview.get("finished_at"),
                    }
                ]
            }
        summary = {
            "name": preview.get("name"),
            "runs": [
                {
                    "task_id": run.get("task_id"),
                    "state": run.get("state"),
                    "outcome": run.get("outcome"),
                    "plan_id": run.get("plan_id"),
                    "plan_version": run.get("plan_version"),
                    "counts": run.get("counts") or {},
                    "started_at": run.get("started_at"),
                    "finished_at": run.get("finished_at"),
                }
                for run in preview.get("runs") or []
            ],
        }
        if target_type == "group":
            summary["node_ids"] = list(preview.get("node_ids") or [])
            summary["task_count"] = int(preview.get("task_count") or 0)
        return summary

    def _finish_cleanup(
        request_id: str,
        *,
        status: str,
        file_result: dict[str, Any] | None = None,
        error: str | None = None,
        trash_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        try:
            return store.finish_data_cleanup(
                request_id,
                status=status,
                bytes=int((file_result or {}).get("bytes") or 0),
                files=int((file_result or {}).get("files") or 0),
                residual_paths=list((file_result or {}).get("residual_paths") or []),
                error=error,
                trash_ids=trash_ids,
            )
        except Exception:
            logger.exception("failed to finish cleanup audit %s", request_id)
            return None

    def _cleanup_duplicate(
        request: WorkbenchCleanupRequest,
        *,
        target_type: str,
        target_id: str,
        level: str,
        disposition: str | None = None,
        components: list[str] | None = None,
    ) -> dict[str, Any] | None:
        request_id = (request.request_id or "").strip()
        if not request_id:
            return None
        existing = store.get_data_cleanup_by_request(request_id)
        if existing is None:
            return None
        if (
            existing.get("target_type") != target_type
            or existing.get("target_id") != target_id
            or existing.get("level") != level
            or (
                components is not None
                and sorted(existing.get("components") or [])
                != sorted(components)
            )
            or (disposition is not None and existing.get("disposition") != disposition)
        ):
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这个清理请求编号已被其他目标或方式使用",
                409,
                {"cleanup": existing},
            )
        if existing["status"] == "DONE":
            return {"duplicate": True, "cleanup": existing}
        if existing["status"] == "RUNNING":
            raise _error(
                "CLEANUP_IN_PROGRESS",
                "同一清理请求仍在执行",
                409,
                {"cleanup": existing},
            )
        raise _error(
            "CLEANUP_REQUEST_REUSED",
            "这次清理请求已失败或部分完成，请使用新的请求编号重试",
            409,
            {"cleanup": existing},
        )

    def _trash_run_record(
        task_id: str,
        preview: dict[str, Any],
        request_id: str,
    ) -> dict[str, Any]:
        settings = _trash_settings(store)
        process_bytes = int(
            (preview.get("bytes_by_category") or {}).get("process") or 0
        )
        payload = store.build_run_trash_payload(
            task_id, details_cleared=process_bytes > 0
        )
        label = str(preview.get("name") or task_id)
        item = store.create_trash_item(
            request_id=f"{request_id}:{task_id}",
            kind="run",
            label=label,
            payload=payload,
            files_path=None,
            bytes_count=0,
            process_bytes=0,
            expires_at=_trash_expires_at(settings["retention_days"]),
        )
        trash_id = item["trash_id"]
        files = move_run_dirs_to_trash(root, [task_id], trash_id)
        if files["errors"] and not files["moved"]:
            store.mark_trash_purged(trash_id)
            raise TrashError(
                "运行文件无法移入回收站：" + "; ".join(files["errors"])
            )
        if files["process_bytes"] and not payload["task"].get("details_cleared_at"):
            payload["task"]["details_cleared_at"] = utc_now()
            store.update_trash_item(trash_id, payload=payload)
        store.update_trash_item(
            trash_id,
            status="READY",
            files_path=trash_relative(trash_id),
            bytes_count=files["bytes"],
            process_bytes=files["process_bytes"],
        )
        try:
            result = store.purge_run(
                task_id,
                purge_feedback=True,
            )
        except Exception:
            restore_run_dirs_from_trash(root, trash_id, files["moved"])
            store.mark_trash_purged(trash_id)
            raise
        return {
            "trash_id": trash_id,
            "label": label,
            "files": files,
            "ledger": result,
        }

    def _prepare_task_trash_records(
        node_ids: list[str],
        request_id: str,
        *,
        purge_runs: bool,
    ) -> list[dict[str, Any]]:
        settings = _trash_settings(store)
        records: list[dict[str, Any]] = []
        try:
            for node_id in node_ids:
                payload = store.build_task_trash_payload(
                    node_id, purge_runs=purge_runs
                )
                node = payload.get("node") or {}
                label = str(node.get("name") or node_id)
                kind = "task" if purge_runs else "task_config"
                item = store.create_trash_item(
                    request_id=f"{request_id}:{node_id}",
                    kind=kind,
                    label=label,
                    payload=payload,
                    files_path=None,
                    bytes_count=0,
                    process_bytes=0,
                    expires_at=_trash_expires_at(settings["retention_days"]),
                )
                record = {
                    "node_id": node_id,
                    "trash_id": item["trash_id"],
                    "label": label,
                    "files": {
                        "moved": [],
                        "bytes": 0,
                        "files": 0,
                        "process_bytes": 0,
                        "process_files": 0,
                        "residual_paths": [],
                        "errors": [],
                    },
                }
                if purge_runs:
                    task_ids = [
                        str(link["task_id"])
                        for link in payload.get("run_links") or []
                    ]
                    files = move_run_dirs_to_trash(
                        root, task_ids, item["trash_id"]
                    )
                    record["files"] = files
                    if files["errors"] and not files["moved"]:
                        raise TrashError(
                            f"任务「{label}」的运行文件无法移入回收站："
                            + "; ".join(files["errors"])
                        )
                    if files["process_bytes"]:
                        for task in payload.get("tasks") or []:
                            if not task.get("details_cleared_at"):
                                task["details_cleared_at"] = utc_now()
                        store.update_trash_item(item["trash_id"], payload=payload)
                store.update_trash_item(
                    item["trash_id"],
                    status="READY",
                    files_path=(
                        trash_relative(item["trash_id"]) if purge_runs else None
                    ),
                    bytes_count=int(record["files"]["bytes"]),
                    process_bytes=int(record["files"]["process_bytes"]),
                )
                records.append(record)
        except Exception:
            _rollback_task_trash_records(records)
            raise
        return records

    def _rollback_task_trash_records(records: list[dict[str, Any]]) -> None:
        for record in records:
            files = record.get("files") or {}
            if files.get("moved"):
                try:
                    restore_run_dirs_from_trash(
                        root, record["trash_id"], files["moved"]
                    )
                except OSError:
                    logger.exception(
                        "failed to restore run files for trash %s",
                        record["trash_id"],
                    )
            try:
                store.mark_trash_purged(record["trash_id"])
            except Exception:
                logger.exception(
                    "failed to clear trash item %s after rollback",
                    record["trash_id"],
                )

    def _bulk_run_cleanup(
        request: WorkbenchCleanupRequest,
        level: str,
        disposition: str,
        request_id: str,
        preview: dict[str, Any],
    ) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        bytes_total = 0
        files_total = 0
        trash_bytes = 0
        trash_ids: list[str] = []
        residual_paths: list[str] = []
        errors: list[str] = []
        for task_id in preview.get("task_ids") or []:
            if level in {"details", "results", "results_only"}:
                file_result = _cleanup_files([task_id], level)
                bytes_total += int(file_result["bytes"])
                files_total += int(file_result["files"])
                residual_paths.extend(file_result["residual_paths"])
                errors.extend(file_result["errors"])
                if file_result["residual_paths"]:
                    results.append(
                        {
                            "task_id": task_id,
                            "status": "PARTIAL",
                            "residual_paths": file_result["residual_paths"],
                        }
                    )
                    continue
                store.mark_task_cleanup([task_id], level=level)
                results.append({"task_id": task_id, "status": "DONE"})
                continue
            if disposition == "trash":
                try:
                    run_preview = _with_cleanup_stats(
                        root, store.cleanup_run_preview(task_id)
                    )
                    run_preview = _enrich_cleanup_preview(
                        store, root, run_preview, target_type="run"
                    )
                    record = _trash_run_record(
                        task_id,
                        run_preview,
                        f"{request_id}:{task_id}",
                    )
                except (CleanupError, TrashError, TaskNotFoundError, KeyError, ValueError, OSError) as exc:
                    errors.append(f"{task_id}: {exc}")
                    results.append(
                        {"task_id": task_id, "status": "FAILED", "error": str(exc)}
                    )
                    continue
                files = record["files"]
                bytes_total += int(files["process_bytes"])
                files_total += int(files["process_files"])
                trash_bytes += int(files["bytes"])
                trash_ids.append(record["trash_id"])
                residual_paths.extend(files["residual_paths"])
                errors.extend(files["errors"])
                results.append(
                    {
                        "task_id": task_id,
                        "status": "PARTIAL" if files["residual_paths"] else "DONE",
                        "trash_id": record["trash_id"],
                    }
                )
                continue
            file_result = _cleanup_files([task_id], "delete_run")
            bytes_total += int(file_result["bytes"])
            files_total += int(file_result["files"])
            residual_paths.extend(file_result["residual_paths"])
            errors.extend(file_result["errors"])
            if file_result["residual_paths"]:
                results.append(
                    {
                        "task_id": task_id,
                        "status": "PARTIAL",
                        "residual_paths": file_result["residual_paths"],
                    }
                )
                continue
            try:
                store.purge_run(
                    task_id,
                    purge_feedback=request.purge_feedback,
                )
            except (CleanupError, TrashError, TaskNotFoundError, KeyError, ValueError, OSError) as exc:
                errors.append(f"{task_id}: {exc}")
                results.append(
                    {"task_id": task_id, "status": "FAILED", "error": str(exc)}
                )
                continue
            results.append({"task_id": task_id, "status": "DONE"})
        status = "PARTIAL" if any(
            item["status"] != "DONE" for item in results
        ) else "DONE"
        return {
            "results": results,
            "bytes": bytes_total,
            "files": files_total,
            "trash_bytes": trash_bytes,
            "trash_ids": trash_ids,
            "residual_paths": residual_paths,
            "errors": errors,
            "status": status,
        }

    def _bulk_task_cleanup(
        request: WorkbenchCleanupRequest,
        level: str,
        disposition: str,
        request_id: str,
        preview: dict[str, Any],
    ) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        bytes_total = 0
        files_total = 0
        trash_bytes = 0
        trash_ids: list[str] = []
        residual_paths: list[str] = []
        errors: list[str] = []
        for node_id in preview.get("node_ids") or []:
            try:
                node_preview = store.cleanup_definition_preview(node_id)
            except (CleanupError, TrashError, TaskNotFoundError, KeyError, ValueError, OSError) as exc:
                errors.append(f"{node_id}: {exc}")
                results.append(
                    {"node_id": node_id, "status": "FAILED", "error": str(exc)}
                )
                continue
            if level in {"details", "results", "results_only"}:
                file_result = _cleanup_files(
                    list(node_preview.get("task_ids") or []), level
                )
                bytes_total += int(file_result["bytes"])
                files_total += int(file_result["files"])
                residual_paths.extend(file_result["residual_paths"])
                errors.extend(file_result["errors"])
                if file_result["residual_paths"]:
                    results.append(
                        {
                            "node_id": node_id,
                            "status": "PARTIAL",
                            "residual_paths": file_result["residual_paths"],
                        }
                    )
                    continue
                store.mark_task_cleanup(
                    list(node_preview.get("task_ids") or []), level=level
                )
                results.append({"node_id": node_id, "status": "DONE"})
                continue
            purge_runs = level == "delete_task"
            if disposition == "trash":
                records = _prepare_task_trash_records(
                    [node_id], f"{request_id}:{node_id}", purge_runs=purge_runs
                )
                try:
                    store.delete_workbench_task_definition(
                        node_id,
                        purge_runs=purge_runs,
                        purge_feedback=purge_runs,
                    )
                except (CleanupError, TrashError, TaskNotFoundError, KeyError, ValueError, OSError) as exc:
                    _rollback_task_trash_records(records)
                    errors.append(f"{node_id}: {exc}")
                    results.append(
                        {"node_id": node_id, "status": "FAILED", "error": str(exc)}
                    )
                    continue
                for record in records:
                    files = record["files"]
                    bytes_total += int(files["process_bytes"])
                    files_total += int(files["process_files"])
                    trash_bytes += int(files["bytes"])
                    trash_ids.append(record["trash_id"])
                    residual_paths.extend(files["residual_paths"])
                    errors.extend(files["errors"])
                results.append(
                    {
                        "node_id": node_id,
                        "status": "PARTIAL"
                        if any(record["files"]["residual_paths"] for record in records)
                        else "DONE",
                        "trash_ids": [record["trash_id"] for record in records],
                    }
                )
                continue
            if purge_runs:
                file_result = _cleanup_files(
                    list(node_preview.get("task_ids") or []), "delete_task"
                )
                bytes_total += int(file_result["bytes"])
                files_total += int(file_result["files"])
                residual_paths.extend(file_result["residual_paths"])
                errors.extend(file_result["errors"])
                if file_result["residual_paths"]:
                    results.append(
                        {
                            "node_id": node_id,
                            "status": "PARTIAL",
                            "residual_paths": file_result["residual_paths"],
                        }
                    )
                    continue
            try:
                store.delete_workbench_task_definition(
                    node_id,
                    purge_runs=purge_runs,
                    purge_feedback=request.purge_feedback,
                )
            except (CleanupError, TrashError, TaskNotFoundError, KeyError, ValueError, OSError) as exc:
                errors.append(f"{node_id}: {exc}")
                results.append(
                    {"node_id": node_id, "status": "FAILED", "error": str(exc)}
                )
                continue
            results.append({"node_id": node_id, "status": "DONE"})
        status = "PARTIAL" if any(
            item["status"] != "DONE" for item in results
        ) else "DONE"
        return {
            "results": results,
            "bytes": bytes_total,
            "files": files_total,
            "trash_bytes": trash_bytes,
            "trash_ids": trash_ids,
            "residual_paths": residual_paths,
            "errors": errors,
            "status": status,
        }

    def _workbench_cleanup_target(
        node_id: str,
    ) -> tuple[dict[str, Any], str]:
        node = store.get_workbench_node(node_id)
        if node is None:
            raise _error(
                "NOT_FOUND", f"unknown workbench node: {node_id}", 404
            )
        try:
            if node.node_type == "group":
                return store.cleanup_group_preview(node_id), "group"
            return store.cleanup_definition_preview(node_id), "task"
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            raise _error("INVALID_CLEANUP_TARGET", str(exc), 409) from exc

    @app.post("/api/tasks/bulk/cleanup-preview")
    def bulk_task_cleanup_preview(
        payload: WorkbenchCleanupRequest,
    ) -> dict[str, Any]:
        task_ids = [str(item) for item in payload.task_ids or [] if item]
        if not task_ids:
            raise _error("INVALID_CLEANUP_TARGET", "task_ids 不能为空", 400)
        try:
            return _bulk_cleanup_preview(store, root, task_ids=task_ids)
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    def _cleanup_bulk_components(
        request: WorkbenchCleanupRequest,
        *,
        task_ids: list[str] | None = None,
        node_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "数据组件清理不支持回收站",
                400,
            )
        preview = _bulk_cleanup_preview(
            store, root, task_ids=task_ids, node_ids=node_ids
        )
        target_type = str(preview.get("target_type") or "runs")
        plan = _cleanup_component_plan(
            preview, request, target_type=target_type, disposition="purge"
        )
        components = list(plan["components"])
        if any(
            component
            in {"run_record", "task_config", "rule_files", "build_workspace"}
            for component in components
        ):
            raise _error(
                "INVALID_CLEANUP_COMPONENTS",
                "记录删除和规则/构建请使用对应方式",
                400,
            )
        resolved_task_ids = [
            str(item) for item in preview.get("task_ids") or [] if item
        ]
        request_id = _cleanup_request_id(request)
        existing = store.get_data_cleanup_by_request(request_id)
        if existing is not None:
            if (
                existing.get("target_type") != target_type
                or existing.get("level") != "custom"
                or sorted(existing.get("components") or []) != sorted(components)
                or sorted(existing.get("task_ids") or [])
                != sorted(set(resolved_task_ids))
            ):
                raise _error(
                    "CLEANUP_REQUEST_REUSED",
                    "这个清理请求编号已被其他批量目标或方式使用",
                    409,
                )
            if existing["status"] == "DONE":
                return {"duplicate": True, "cleanup": existing}
            raise _error(
                "CLEANUP_IN_PROGRESS"
                if existing["status"] == "RUNNING"
                else "CLEANUP_REQUEST_REUSED",
                "这次批量清理请求仍在执行或已部分完成，请使用新的请求编号",
                409,
            )
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type=target_type,
            target_id="bulk",
            level="custom",
            components=components,
            preset=request.preset,
            task_ids=resolved_task_ids,
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary={
                "targets": preview.get("targets") or [],
                "node_ids": list(preview.get("node_ids") or []),
            },
            disposition=None,
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {"duplicate": True, "cleanup": audit}
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这次清理请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )
        file_result = _cleanup_component_files(resolved_task_ids, components)
        if file_result["residual_paths"]:
            _finish_cleanup(
                request_id,
                status="PARTIAL",
                file_result=file_result,
                error="; ".join(file_result["errors"]) or "partial cleanup",
            )
            raise _error(
                "CLEANUP_FILES",
                "部分文件未能删除",
                409,
                {
                    "residual_paths": file_result["residual_paths"],
                    "cleanup": store.get_data_cleanup_by_request(request_id),
                },
            )
        store.mark_task_components(resolved_task_ids, components=components)
        audit = _finish_cleanup(
            request_id, status="DONE", file_result=file_result
        )
        return {
            "cleaned": True,
            "level": "custom",
            "components": components,
            "task_ids": resolved_task_ids,
            "bytes": file_result["bytes"],
            "files": file_result["files"],
            "cleanup": audit,
        }

    @app.post("/api/tasks/bulk/cleanup")
    def bulk_task_cleanup(
        payload: WorkbenchCleanupRequest,
    ) -> dict[str, Any]:
        request = payload
        if request.components is not None:
            component_task_ids = [
                str(item) for item in request.task_ids or [] if item
            ]
            if not component_task_ids:
                raise _error("INVALID_CLEANUP_TARGET", "task_ids 不能为空", 400)
            return _cleanup_bulk_components(
                request, task_ids=component_task_ids
            )
        level = request.level
        if level not in {"details", "results", "results_only", "delete_run"}:
            raise _error(
                "INVALID_CLEANUP_LEVEL",
                "运行批量清理需要选择 details、results、results_only 或 delete_run",
                400,
            )
        disposition = request.disposition if level == "delete_run" else None
        if level == "delete_run" and disposition is None:
            disposition = "trash"
        if level in {"details", "results", "results_only"} and request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "清理过程数据和采集结果不支持回收站",
                400,
            )
        task_ids = [str(item) for item in request.task_ids or [] if item]
        if not task_ids:
            raise _error("INVALID_CLEANUP_TARGET", "task_ids 不能为空", 400)
        request_id = _cleanup_request_id(request)
        existing = store.get_data_cleanup_by_request(request_id)
        if existing is not None:
            if (
                existing.get("target_type") != "runs"
                or existing.get("level") != level
                or existing.get("disposition") != disposition
                or sorted(existing.get("task_ids") or []) != sorted(set(task_ids))
            ):
                raise _error(
                    "CLEANUP_REQUEST_REUSED",
                    "这个清理请求编号已被其他批量目标或方式使用",
                    409,
                )
            if existing["status"] == "DONE":
                return {"duplicate": True, "cleanup": existing}
            raise _error(
                "CLEANUP_IN_PROGRESS" if existing["status"] == "RUNNING" else "CLEANUP_REQUEST_REUSED",
                "这次批量清理请求仍在执行或已部分完成，请使用新的请求编号",
                409,
            )
        try:
            preview = _bulk_cleanup_preview(store, root, task_ids=task_ids)
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        _bulk_cleanup_validate(
            preview, request, level=level, disposition=disposition or "purge"
        )
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type="runs",
            target_id="bulk",
            level=level,
            components=_cleanup_audit_components(preview, level),
            preset=request.preset,
            task_ids=task_ids,
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary={
                "targets": preview.get("targets") or [],
                "node_ids": [],
            },
            disposition=disposition,
        )
        result = _bulk_run_cleanup(
            request, level, disposition or "purge", request_id, preview
        )
        audit = _finish_cleanup(
            request_id,
            status=result["status"],
            file_result=result,
            error="; ".join(result["errors"]) or None,
            trash_ids=result["trash_ids"] if disposition == "trash" else None,
        )
        return {
            "deleted": level == "delete_run",
            "cleaned": level in {"details", "results"},
            "disposition": disposition,
            "level": level,
            "task_ids": task_ids,
            "results": result["results"],
            "bytes": result["bytes"],
            "files": result["files"],
            "trash_bytes": result["trash_bytes"],
            "trash_ids": result["trash_ids"],
            "residual_paths": result["residual_paths"],
            "cleanup": audit,
        }

    @app.post("/api/workbench/bulk/cleanup-preview")
    def bulk_workbench_cleanup_preview(
        payload: WorkbenchCleanupRequest,
    ) -> dict[str, Any]:
        node_ids = [str(item) for item in payload.node_ids or [] if item]
        if not node_ids:
            raise _error("INVALID_CLEANUP_TARGET", "node_ids 不能为空", 400)
        try:
            return _bulk_cleanup_preview(store, root, node_ids=node_ids)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            raise _error("INVALID_CLEANUP_TARGET", str(exc), 409) from exc

    @app.post("/api/workbench/bulk/cleanup")
    def bulk_workbench_cleanup(
        payload: WorkbenchCleanupRequest,
    ) -> dict[str, Any]:
        request = payload
        if request.components is not None:
            component_node_ids = [
                str(item) for item in request.node_ids or [] if item
            ]
            if not component_node_ids:
                raise _error("INVALID_CLEANUP_TARGET", "node_ids 不能为空", 400)
            return _cleanup_bulk_components(
                request, node_ids=component_node_ids
            )
        level = request.level
        if level not in {"details", "results", "results_only", "remove_task", "delete_task"}:
            raise _error(
                "INVALID_CLEANUP_LEVEL",
                "任务批量清理需要选择 details、results、results_only、remove_task 或 delete_task",
                400,
            )
        disposition = request.disposition if level in {"remove_task", "delete_task"} else None
        if level in {"remove_task", "delete_task"} and disposition is None:
            disposition = "trash"
        if level in {"details", "results", "results_only"} and request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "清理过程数据和采集结果不支持回收站",
                400,
            )
        node_ids = [str(item) for item in request.node_ids or [] if item]
        if not node_ids:
            raise _error("INVALID_CLEANUP_TARGET", "node_ids 不能为空", 400)
        request_id = _cleanup_request_id(request)
        existing = store.get_data_cleanup_by_request(request_id)
        if existing is not None:
            summary = existing.get("summary") or {}
            if (
                existing.get("target_type") != "tasks"
                or existing.get("level") != level
                or existing.get("disposition") != disposition
                or sorted(summary.get("node_ids") or []) != sorted(set(node_ids))
            ):
                raise _error(
                    "CLEANUP_REQUEST_REUSED",
                    "这个清理请求编号已被其他批量目标或方式使用",
                    409,
                )
            if existing["status"] == "DONE":
                return {"duplicate": True, "cleanup": existing}
            raise _error(
                "CLEANUP_IN_PROGRESS" if existing["status"] == "RUNNING" else "CLEANUP_REQUEST_REUSED",
                "这次批量清理请求仍在执行或已部分完成，请使用新的请求编号",
                409,
            )
        try:
            preview = _bulk_cleanup_preview(store, root, node_ids=node_ids)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            raise _error("INVALID_CLEANUP_TARGET", str(exc), 409) from exc
        _bulk_cleanup_validate(
            preview, request, level=level, disposition=disposition or "purge"
        )
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type="tasks",
            target_id="bulk",
            level=level,
            components=_cleanup_audit_components(preview, level),
            preset=request.preset,
            task_ids=list(preview.get("task_ids") or []),
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary={
                "targets": preview.get("targets") or [],
                "node_ids": node_ids,
            },
            disposition=disposition,
        )
        result = _bulk_task_cleanup(
            request, level, disposition or "purge", request_id, preview
        )
        audit = _finish_cleanup(
            request_id,
            status=result["status"],
            file_result=result,
            error="; ".join(result["errors"]) or None,
            trash_ids=result["trash_ids"] if disposition == "trash" else None,
        )
        return {
            "deleted": level in {"remove_task", "delete_task"},
            "cleaned": level in {"details", "results"},
            "disposition": disposition,
            "level": level,
            "node_ids": node_ids,
            "task_ids": list(preview.get("task_ids") or []),
            "results": result["results"],
            "bytes": result["bytes"],
            "files": result["files"],
            "trash_bytes": result["trash_bytes"],
            "trash_ids": result["trash_ids"],
            "residual_paths": result["residual_paths"],
            "cleanup": audit,
        }

    @app.get("/api/workbench/nodes/{node_id}/cleanup-preview")
    def get_workbench_node_cleanup_preview(node_id: str) -> dict[str, Any]:
        preview, target_type = _workbench_cleanup_target(node_id)
        preview = _with_cleanup_stats(root, preview)
        preview = _attach_task_rule_build_preview(
            preview, target_type=target_type, node_id=node_id
        )
        return _enrich_cleanup_preview(
            store, root, preview, target_type=target_type
        )

    def _attach_task_rule_build_preview(
        preview: dict[str, Any], *, target_type: str, node_id: str
    ) -> dict[str, Any]:
        if target_type != "task":
            return preview
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            return preview
        try:
            preview["rule_cleanup"] = _rule_cleanup_preview(
                store, rules, definition.rule_id, definition.rule_version
            )
        except KeyError:
            preview["rule_cleanup"] = None
        workspaces: list[dict[str, Any]] = []
        for build in store.list_builds(site_key=definition.site_key, limit=None):
            path = root / "builds" / build.build_id
            total_bytes = 0
            total_files = 0
            if path.is_dir():
                for directory, _, filenames in os.walk(path):
                    for filename in filenames:
                        try:
                            total_bytes += (Path(directory) / filename).stat().st_size
                            total_files += 1
                        except OSError:
                            continue
            workspaces.append(
                {
                    "build_id": build.build_id,
                    "state": build.state,
                    "bytes": total_bytes,
                    "files": total_files,
                    "active": build.state in ACTIVE_BUILD_STATES,
                }
            )
        preview["build_workspaces"] = workspaces
        return preview

    def _cleanup_task_rule_files(
        node_id: str, request: WorkbenchCleanupRequest
    ) -> dict[str, Any]:
        definition = store.get_workbench_task_def(node_id)
        if definition is None:
            raise _error(
                "CLEANUP_TARGET_UNSUPPORTED",
                "规则文件清理只支持单任务目标",
                400,
            )
        rule_request = RuleCleanupRequest(
            request_id=request.request_id or f"rule-cleanup-{node_id}",
            disposition="purge",
        )
        result = purge_rule_version(
            definition.rule_id, definition.rule_version, rule_request
        )
        payload = result.model_dump() if hasattr(result, "model_dump") else dict(result)
        return {
            "cleaned": True,
            "level": "custom",
            "components": ["rule_files"],
            "bytes": int(payload.get("bytes") or 0),
            "files": 1 if payload.get("file_removed") else 0,
            "cleanup": payload,
        }

    def _cleanup_task_build_workspaces(
        node_id: str, request: WorkbenchCleanupRequest, preview: dict[str, Any]
    ) -> dict[str, Any]:
        workspaces = list(preview.get("build_workspaces") or [])
        active = [item for item in workspaces if item.get("active")]
        finished = [item for item in workspaces if not item.get("active")]
        if active:
            raise _error(
                "CLEANUP_BLOCKED",
                "有进行中的构建，构建工作区暂不可清理",
                409,
                {"builds": [item["build_id"] for item in active]},
            )
        if not finished:
            raise _error(
                "CLEANUP_BLOCKED",
                "没有可清理的已结束构建工作区",
                409,
            )
        duplicate = _cleanup_duplicate(
            request,
            target_type="task",
            target_id=node_id,
            level="build_workspace",
            disposition=None,
            components=["build_workspace"],
        )
        if duplicate is not None:
            return duplicate
        request_id = _cleanup_request_id(request)
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type="task",
            target_id=node_id,
            level="build_workspace",
            components=["build_workspace"],
            preset=request.preset,
            task_ids=[],
            feedback_ids=[],
            summary={"builds": [item["build_id"] for item in finished]},
            disposition=None,
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {"duplicate": True, "cleanup": audit}
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这次清理请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )
        total_bytes = 0
        total_files = 0
        residual_paths: list[str] = []
        for item in finished:
            path = root / "builds" / str(item["build_id"])
            if not path.is_dir():
                continue
            for directory, _, filenames in os.walk(path):
                for filename in filenames:
                    try:
                        total_bytes += (Path(directory) / filename).stat().st_size
                        total_files += 1
                    except OSError:
                        continue
            try:
                shutil.rmtree(path)
            except OSError as exc:
                residual_paths.append(f"{item['build_id']}: {exc}")
        file_result = {
            "bytes": total_bytes,
            "files": total_files,
            "residual_paths": residual_paths,
            "errors": residual_paths,
            "status": "PARTIAL" if residual_paths else "DONE",
        }
        audit = _finish_cleanup(
            request_id,
            status=file_result["status"],
            file_result=file_result,
            error="; ".join(residual_paths) or None,
        )
        return {
            "cleaned": True,
            "level": "custom",
            "components": ["build_workspace"],
            "bytes": total_bytes,
            "files": total_files,
            "residual_paths": residual_paths,
            "cleanup": audit,
        }

    def _cleanup_node_components(
        node_id: str, request: WorkbenchCleanupRequest
    ) -> dict[str, Any]:
        if request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "数据组件清理不支持回收站",
                400,
            )
        preview, target_type = _workbench_cleanup_target(node_id)
        preview = _with_cleanup_stats(root, preview)
        preview = _attach_task_rule_build_preview(
            preview, target_type=target_type, node_id=node_id
        )
        preview = _enrich_cleanup_preview(
            store, root, preview, target_type=target_type
        )
        plan = _cleanup_component_plan(
            preview, request, target_type=target_type, disposition="purge"
        )
        components = list(plan["components"])
        if "rule_files" in components or "build_workspace" in components:
            if len(components) == 1:
                if components[0] == "rule_files":
                    return _cleanup_task_rule_files(node_id, request)
                return _cleanup_task_build_workspaces(node_id, request, preview)
            raise _error(
                "INVALID_CLEANUP_COMPONENTS",
                "规则文件和构建工作区请单独清理",
                400,
            )
        if any(
            component in {"run_record", "task_config"}
            for component in components
        ):
            raise _error(
                "INVALID_CLEANUP_COMPONENTS",
                "记录删除请使用对应方式",
                400,
            )
        duplicate = _cleanup_duplicate(
            request,
            target_type=target_type,
            target_id=node_id,
            level="custom",
            disposition=None,
            components=components,
        )
        if duplicate is not None:
            return duplicate
        request_id = _cleanup_request_id(request)
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type=target_type,
            target_id=node_id,
            level="custom",
            components=components,
            preset=request.preset,
            task_ids=list(preview.get("task_ids") or []),
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary=_cleanup_summary(preview, target_type=target_type),
            disposition=None,
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {"duplicate": True, "cleanup": audit}
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这次清理请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )
        task_ids = list(preview.get("task_ids") or [])
        file_result = _cleanup_component_files(task_ids, components)
        if file_result["residual_paths"]:
            _finish_cleanup(
                request_id,
                status="PARTIAL",
                file_result=file_result,
                error="; ".join(file_result["errors"]) or "partial cleanup",
            )
            raise _error(
                "CLEANUP_FILES",
                "部分文件未能删除",
                409,
                {
                    "residual_paths": file_result["residual_paths"],
                    "cleanup": store.get_data_cleanup_by_request(request_id),
                },
            )
        store.mark_task_components(task_ids, components=components)
        audit = _finish_cleanup(
            request_id, status="DONE", file_result=file_result
        )
        return {
            "cleaned": True,
            "level": "custom",
            "components": components,
            "bytes": file_result["bytes"],
            "files": file_result["files"],
            "cleanup": audit,
        }

    @app.post("/api/workbench/nodes/{node_id}/cleanup")
    def cleanup_workbench_node(
        node_id: str, payload: WorkbenchCleanupRequest | None = None
    ) -> dict[str, Any]:
        request = payload or WorkbenchCleanupRequest()
        if request.components is not None:
            return _cleanup_node_components(node_id, request)
        level = request.level
        if level not in {
            "details",
            "results",
            "results_only",
            "delete_runs",
            "remove_task",
            "delete_task",
        }:
            raise _error(
                "INVALID_CLEANUP_LEVEL",
                "任务或目录清理需要选择 details、results、results_only、delete_runs、remove_task 或 delete_task",
                400,
            )
        if level in {"details", "results", "results_only"} and request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "清理过程数据和采集结果不支持回收站",
                400,
            )
        node = store.get_workbench_node(node_id)
        if node is None:
            raise _error(
                "NOT_FOUND", f"unknown workbench node: {node_id}", 404
            )
        target_type = "group" if node.node_type == "group" else "task"
        disposition = (
            request.disposition
            if level in {"remove_task", "delete_task", "delete_runs"}
            else None
        )
        if level in {"remove_task", "delete_task", "delete_runs"} and disposition is None:
            disposition = "purge"
        duplicate = _cleanup_duplicate(
            request,
            target_type=target_type,
            target_id=node_id,
            level=level,
            disposition=disposition,
        )
        if duplicate is not None:
            return duplicate
        preview, target_type = _workbench_cleanup_target(node_id)
        preview = _with_cleanup_stats(root, preview)
        preview = _enrich_cleanup_preview(
            store, root, preview, target_type=target_type
        )
        _cleanup_validate(
            preview, request, level=level, disposition=disposition or "purge"
        )
        request_id = _cleanup_request_id(request)
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type=target_type,
            target_id=node_id,
            level=level,
            components=_cleanup_audit_components(preview, level),
            preset=request.preset,
            task_ids=list(preview.get("task_ids") or []),
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary=_cleanup_summary(preview, target_type=target_type),
            disposition=disposition,
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {"duplicate": True, "cleanup": audit}
            if audit["status"] == "RUNNING":
                raise _error(
                    "CLEANUP_IN_PROGRESS",
                    "同一清理请求仍在执行",
                    409,
                    {"cleanup": audit},
                )
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这次清理请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )

        file_result: dict[str, Any] = {
            "bytes": 0,
            "files": 0,
            "residual_paths": [],
            "errors": [],
            "status": "DONE",
        }
        trash_records: list[dict[str, Any]] = []
        try:
            if level in {"details", "results", "results_only"}:
                file_result = _cleanup_files(
                    list(preview.get("task_ids") or []), level
                )
                if file_result["residual_paths"]:
                    _finish_cleanup(
                        request_id,
                        status="PARTIAL",
                        file_result=file_result,
                        error="; ".join(file_result["errors"]) or "partial cleanup",
                    )
                    raise _error(
                        "CLEANUP_FILES",
                        "部分结果文件未能删除",
                        409,
                        {
                            "residual_paths": file_result["residual_paths"],
                            "cleanup": store.get_data_cleanup_by_request(request_id),
                        },
                    )
                store.mark_task_cleanup(
                    list(preview.get("task_ids") or []), level=level
                )
                audit = _finish_cleanup(
                    request_id, status="DONE", file_result=file_result
                )
                return {
                    "cleaned": True,
                    "level": level,
                    "bytes": file_result["bytes"],
                    "files": file_result["files"],
                    "cleanup": audit,
                }
            if level == "delete_runs":
                task_ids = list(preview.get("task_ids") or [])
                trash_ids: list[str] = []
                trash_bytes = 0
                results: list[dict[str, Any]] = []
                for task_id in task_ids:
                    if disposition == "trash":
                        run_preview = _with_cleanup_stats(
                            root, store.cleanup_run_preview(task_id)
                        )
                        run_preview = _enrich_cleanup_preview(
                            store, root, run_preview, target_type="run"
                        )
                        record = _trash_run_record(
                            task_id,
                            run_preview,
                            f"{request_id}:{task_id}",
                        )
                        files = record["files"]
                        trash_ids.append(record["trash_id"])
                        trash_bytes += int(files["bytes"])
                        file_result["bytes"] += int(files["process_bytes"])
                        file_result["files"] += int(files["process_files"])
                        file_result["residual_paths"].extend(files["residual_paths"])
                        file_result["errors"].extend(files["errors"])
                        results.append(
                            {
                                "task_id": task_id,
                                "status": (
                                    "PARTIAL"
                                    if files["residual_paths"]
                                    else "DONE"
                                ),
                                "trash_id": record["trash_id"],
                            }
                        )
                        continue
                    run_files = _cleanup_files([task_id], "delete_run")
                    file_result["bytes"] += int(run_files["bytes"])
                    file_result["files"] += int(run_files["files"])
                    file_result["residual_paths"].extend(run_files["residual_paths"])
                    file_result["errors"].extend(run_files["errors"])
                    if run_files["residual_paths"]:
                        results.append(
                            {
                                "task_id": task_id,
                                "status": "PARTIAL",
                                "residual_paths": run_files["residual_paths"],
                            }
                        )
                        continue
                    try:
                        store.purge_run(
                            task_id,
                            purge_feedback=request.purge_feedback,
                        )
                    except (
                        CleanupError,
                        TrashError,
                        TaskNotFoundError,
                        KeyError,
                        ValueError,
                        OSError,
                    ) as exc:
                        file_result["errors"].append(f"{task_id}: {exc}")
                        results.append(
                            {
                                "task_id": task_id,
                                "status": "FAILED",
                                "error": str(exc),
                            }
                        )
                        continue
                    results.append({"task_id": task_id, "status": "DONE"})
                file_result["status"] = (
                    "PARTIAL"
                    if file_result["residual_paths"]
                    or any(item["status"] != "DONE" for item in results)
                    else "DONE"
                )
                audit = _finish_cleanup(
                    request_id,
                    status=file_result["status"],
                    file_result=file_result,
                    error="; ".join(file_result["errors"]) or None,
                    trash_ids=trash_ids if disposition == "trash" else None,
                )
                return {
                    "deleted": True,
                    "disposition": disposition,
                    "level": level,
                    "task_ids": task_ids,
                    "trash_ids": trash_ids,
                    "trash_bytes": trash_bytes,
                    "results": results,
                    "bytes": file_result["bytes"],
                    "files": file_result["files"],
                    "residual_paths": file_result["residual_paths"],
                    "cleanup": audit,
                }
            purge_runs = level == "delete_task"
            if disposition == "trash":
                node_ids = (
                    list(preview.get("node_ids") or [])
                    if target_type == "group"
                    else [node_id]
                )
                trash_records = _prepare_task_trash_records(
                    node_ids, request_id, purge_runs=purge_runs
                )
            else:
                if purge_runs:
                    file_result = _cleanup_files(
                        list(preview.get("task_ids") or []), level
                    )
                    if file_result["residual_paths"]:
                        _finish_cleanup(
                            request_id,
                            status="PARTIAL",
                            file_result=file_result,
                            error="; ".join(file_result["errors"])
                            or "partial cleanup",
                        )
                        raise _error(
                            "CLEANUP_FILES",
                            "部分结果文件未能删除",
                            409,
                            {
                                "residual_paths": file_result["residual_paths"],
                                "cleanup": store.get_data_cleanup_by_request(
                                    request_id
                                ),
                            },
                        )
            try:
                if target_type == "group":
                    result = store.delete_workbench_group_task_definitions(
                        node_id,
                        purge_runs=purge_runs,
                        purge_feedback=(
                            True if disposition == "trash" and purge_runs
                            else request.purge_feedback
                        ),
                    )
                else:
                    result = store.delete_workbench_task_definition(
                        node_id,
                        purge_runs=purge_runs,
                        purge_feedback=(
                            True if disposition == "trash" and purge_runs
                            else request.purge_feedback
                        ),
                    )
            except Exception:
                if trash_records:
                    _rollback_task_trash_records(trash_records)
                raise
            trash_ids: list[str] = []
            trash_bytes = 0
            if disposition == "trash":
                for record in trash_records:
                    files = record["files"]
                    trash_ids.append(record["trash_id"])
                    trash_bytes += int(files["bytes"])
                    file_result["bytes"] += int(files["process_bytes"])
                    file_result["files"] += int(files["process_files"])
                    file_result["residual_paths"].extend(files["residual_paths"])
                    file_result["errors"].extend(files["errors"])
                file_result["status"] = (
                    "PARTIAL" if file_result["residual_paths"] else "DONE"
                )
            audit = _finish_cleanup(
                request_id,
                status=file_result["status"],
                file_result=file_result,
                error="; ".join(file_result["errors"]) or None,
                trash_ids=trash_ids if disposition == "trash" else None,
            )
            return {
                "deleted": True,
                "disposition": disposition or "purge",
                "level": level,
                "trash_ids": trash_ids,
                "trash_bytes": trash_bytes,
                **result,
                "bytes": file_result["bytes"],
                "files": file_result["files"],
                "residual_paths": file_result["residual_paths"],
                "cleanup": audit,
            }
        except HTTPException:
            raise
        except TrashError as exc:
            _finish_cleanup(
                request_id,
                status="FAILED",
                file_result=file_result,
                error=str(exc),
            )
            raise _error("CLEANUP_TRASH", str(exc), 409) from exc
        except CleanupError as exc:
            _finish_cleanup(
                request_id,
                status="PARTIAL" if file_result["bytes"] else "FAILED",
                file_result=file_result,
                error=str(exc),
            )
            raise _error("CLEANUP_BLOCKED", str(exc), 409) from exc
        except Exception as exc:
            _finish_cleanup(
                request_id,
                status="FAILED",
                file_result=file_result,
                error=str(exc),
            )
            raise

    @app.post("/api/workbench/nodes/{node_id}/delete")
    def delete_workbench_node(
        node_id: str, payload: WorkbenchCleanupRequest | None = None
    ) -> dict[str, Any]:
        request = payload or WorkbenchCleanupRequest()
        try:
            preview = store.cleanup_definition_preview(node_id)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ValueError as exc:
            raise _error("INVALID_CLEANUP_TARGET", str(exc), 409) from exc
        _with_cleanup_stats(root, preview)
        delete_blockers = (
            preview.get("delete_blockers")
            if request.purge_runs
            else preview.get("details_blockers")
        ) or []
        if delete_blockers:
            raise _error(
                "CLEANUP_BLOCKED",
                "任务仍有未结束运行，不能删除"
                if not request.purge_runs
                else "任务或关联构建仍活跃，不能删除",
                409,
                {"blockers": delete_blockers},
            )
        if (
            request.purge_runs
            and preview["feedback_count"]
            and not request.purge_feedback
        ):
            raise _error(
                "CLEANUP_REFERENCED",
                "任务下的运行仍有关联反馈；请确认同时删除反馈，或先关闭后再清理",
                409,
                {"feedback_count": preview["feedback_count"]},
            )
        deleted_dirs = 0
        if request.purge_runs:
            for run in preview["runs"]:
                path = _task_output_dir(root, run["task_id"])
                if not path.exists():
                    continue
                try:
                    shutil.rmtree(path)
                    deleted_dirs += 1
                except OSError as exc:
                    raise _error(
                        "CLEANUP_FILES",
                        f"删除运行结果失败：{run['task_id']}：{exc}",
                        409,
                        {"task_id": run["task_id"]},
                    ) from exc
        try:
            result = store.delete_workbench_task_definition(
                node_id,
                purge_runs=request.purge_runs,
                purge_feedback=request.purge_feedback,
            )
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except CleanupError as exc:
            raise _error("CLEANUP_BLOCKED", str(exc), 409) from exc
        except ValueError as exc:
            raise _error("INVALID_CLEANUP_TARGET", str(exc), 409) from exc
        return {
            "deleted": True,
            **result,
            "deleted_directories": deleted_dirs,
            "bytes": preview["bytes"],
            "files": preview["files"],
        }

    @app.get("/api/tasks/{task_id}/cleanup-preview")
    def get_task_cleanup_preview(task_id: str) -> dict[str, Any]:
        require_task(task_id)
        try:
            preview = store.cleanup_run_preview(task_id)
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        preview = _with_cleanup_stats(root, preview)
        return _enrich_cleanup_preview(store, root, preview, target_type="run")

    def _cleanup_run_components(
        task_id: str, request: WorkbenchCleanupRequest
    ) -> dict[str, Any]:
        if request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "数据组件清理不支持回收站",
                400,
            )
        require_task(task_id)
        preview = store.cleanup_run_preview(task_id)
        preview = _with_cleanup_stats(root, preview)
        preview = _enrich_cleanup_preview(
            store, root, preview, target_type="run"
        )
        plan = _cleanup_component_plan(
            preview, request, target_type="run", disposition="purge"
        )
        components = list(plan["components"])
        if any(
            component
            in {"run_record", "task_config", "rule_files", "build_workspace"}
            for component in components
        ):
            raise _error(
                "INVALID_CLEANUP_COMPONENTS",
                "记录删除和规则/构建请使用对应方式",
                400,
            )
        duplicate = _cleanup_duplicate(
            request,
            target_type="run",
            target_id=task_id,
            level="custom",
            disposition=None,
            components=components,
        )
        if duplicate is not None:
            return duplicate
        request_id = _cleanup_request_id(request)
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type="run",
            target_id=task_id,
            level="custom",
            components=components,
            preset=request.preset,
            task_ids=[task_id],
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary=_cleanup_summary(preview, target_type="run"),
            disposition=None,
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {"duplicate": True, "cleanup": audit}
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这次清理请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )
        file_result = _cleanup_component_files([task_id], components)
        if file_result["residual_paths"]:
            _finish_cleanup(
                request_id,
                status="PARTIAL",
                file_result=file_result,
                error="; ".join(file_result["errors"]) or "partial cleanup",
            )
            raise _error(
                "CLEANUP_FILES",
                "部分文件未能删除",
                409,
                {
                    "residual_paths": file_result["residual_paths"],
                    "cleanup": store.get_data_cleanup_by_request(request_id),
                },
            )
        store.mark_task_components([task_id], components=components)
        audit = _finish_cleanup(
            request_id, status="DONE", file_result=file_result
        )
        return {
            "cleaned": True,
            "level": "custom",
            "components": components,
            "bytes": file_result["bytes"],
            "files": file_result["files"],
            "cleanup": audit,
        }

    @app.post("/api/tasks/{task_id}/cleanup")
    def cleanup_task_run(
        task_id: str, payload: WorkbenchCleanupRequest | None = None
    ) -> dict[str, Any]:
        request = payload or WorkbenchCleanupRequest()
        if request.components is not None:
            return _cleanup_run_components(task_id, request)
        level = request.level
        if level not in {"details", "results", "results_only", "delete_run"}:
            raise _error(
                "INVALID_CLEANUP_LEVEL",
                "运行清理需要选择 details、results、results_only 或 delete_run",
                400,
            )
        if level in {"details", "results", "results_only"} and request.disposition is not None:
            raise _error(
                "INVALID_CLEANUP_DISPOSITION",
                "清理过程数据和采集结果不支持回收站",
                400,
            )
        disposition = request.disposition if level == "delete_run" else None
        if level == "delete_run" and disposition is None:
            disposition = "purge"
        duplicate = _cleanup_duplicate(
            request,
            target_type="run",
            target_id=task_id,
            level=level,
            disposition=disposition,
        )
        if duplicate is not None:
            return duplicate
        require_task(task_id)
        try:
            preview = store.cleanup_run_preview(task_id)
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        preview = _with_cleanup_stats(root, preview)
        preview = _enrich_cleanup_preview(store, root, preview, target_type="run")
        _cleanup_validate(
            preview, request, level=level, disposition=disposition or "purge"
        )
        request_id = _cleanup_request_id(request)
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type="run",
            target_id=task_id,
            level=level,
            components=_cleanup_audit_components(preview, level),
            preset=request.preset,
            task_ids=[task_id],
            feedback_ids=list(preview.get("feedback_ids") or []),
            summary=_cleanup_summary(preview, target_type="run"),
            disposition=disposition,
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {"duplicate": True, "cleanup": audit}
            if audit["status"] == "RUNNING":
                raise _error(
                    "CLEANUP_IN_PROGRESS",
                    "同一清理请求仍在执行",
                    409,
                    {"cleanup": audit},
                )
            raise _error(
                "CLEANUP_REQUEST_REUSED",
                "这次清理请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )

        file_result: dict[str, Any] = {
            "bytes": 0,
            "files": 0,
            "residual_paths": [],
            "errors": [],
            "status": "DONE",
        }
        try:
            if level in {"details", "results", "results_only"}:
                file_result = _cleanup_files([task_id], level)
                if file_result["residual_paths"]:
                    _finish_cleanup(
                        request_id,
                        status="PARTIAL",
                        file_result=file_result,
                        error="; ".join(file_result["errors"])
                        or "partial cleanup",
                    )
                    raise _error(
                        "CLEANUP_FILES",
                        "部分结果文件未能删除",
                        409,
                        {
                            "residual_paths": file_result["residual_paths"],
                            "cleanup": store.get_data_cleanup_by_request(request_id),
                        },
                    )
                store.mark_task_cleanup([task_id], level=level)
                audit = _finish_cleanup(
                    request_id, status="DONE", file_result=file_result
                )
                return {
                    "cleaned": True,
                    "level": level,
                    "bytes": file_result["bytes"],
                    "files": file_result["files"],
                    "cleanup": audit,
                }
            if disposition == "trash":
                record = _trash_run_record(
                    task_id,
                    preview,
                    request_id,
                )
                files = record["files"]
                file_result = {
                    "bytes": files["process_bytes"],
                    "files": files["process_files"],
                    "residual_paths": list(files["residual_paths"]),
                    "errors": list(files["errors"]),
                    "status": "PARTIAL" if files["residual_paths"] else "DONE",
                }
                audit = _finish_cleanup(
                    request_id,
                    status=file_result["status"],
                    file_result=file_result,
                    error="; ".join(file_result["errors"]) or None,
                    trash_ids=[record["trash_id"]],
                )
                return {
                    "purged": True,
                    "deleted": True,
                    "disposition": "trash",
                    "trash_id": record["trash_id"],
                    "trash_bytes": files["bytes"],
                    "level": level,
                    **record["ledger"],
                    "bytes": file_result["bytes"],
                    "files": file_result["files"],
                    "residual_paths": file_result["residual_paths"],
                    "cleanup": audit,
                }
            file_result = _cleanup_files([task_id], level)
            if file_result["residual_paths"]:
                _finish_cleanup(
                    request_id,
                    status="PARTIAL",
                    file_result=file_result,
                    error="; ".join(file_result["errors"]) or "partial cleanup",
                )
                raise _error(
                    "CLEANUP_FILES",
                    "部分结果文件未能删除",
                    409,
                    {
                        "residual_paths": file_result["residual_paths"],
                        "cleanup": store.get_data_cleanup_by_request(request_id),
                    },
                )
            result = store.purge_run(
                task_id,
                purge_feedback=request.purge_feedback,
            )
            audit = _finish_cleanup(
                request_id, status="DONE", file_result=file_result
            )
            return {
                "purged": True,
                "deleted": True,
                "disposition": "purge",
                "level": level,
                **result,
                "bytes": file_result["bytes"],
                "files": file_result["files"],
                "cleanup": audit,
            }
        except HTTPException:
            raise
        except TrashError as exc:
            _finish_cleanup(
                request_id,
                status="FAILED",
                file_result=file_result,
                error=str(exc),
            )
            raise _error("CLEANUP_TRASH", str(exc), 409) from exc
        except CleanupError as exc:
            _finish_cleanup(
                request_id,
                status="PARTIAL" if file_result["bytes"] else "FAILED",
                file_result=file_result,
                error=str(exc),
            )
            raise _error("CLEANUP_BLOCKED", str(exc), 409) from exc
        except Exception as exc:
            _finish_cleanup(
                request_id,
                status="FAILED",
                file_result=file_result,
                error=str(exc),
            )
            raise

    @app.post("/api/tasks/{task_id}/purge")
    def purge_task(
        task_id: str, payload: WorkbenchCleanupRequest | None = None
    ) -> dict[str, Any]:
        request = payload or WorkbenchCleanupRequest()
        require_task(task_id)
        try:
            preview = store.cleanup_run_preview(task_id)
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        _with_cleanup_stats(root, preview)
        if not preview["can_purge"]:
            raise _error(
                "CLEANUP_BLOCKED",
                "只有已结束的运行可以永久删除",
                409,
                {"blockers": preview.get("delete_blockers") or preview["blockers"]},
            )
        if preview["feedback_count"] and not request.purge_feedback:
            raise _error(
                "CLEANUP_REFERENCED",
                "运行仍有关联反馈；请确认同时删除反馈，或先关闭后再清理",
                409,
                {"feedback_count": preview["feedback_count"]},
            )
        path = _task_output_dir(root, task_id)
        if path.exists():
            try:
                shutil.rmtree(path)
            except OSError as exc:
                raise _error(
                    "CLEANUP_FILES",
                    f"删除运行结果失败：{exc}",
                    409,
                    {"task_id": task_id},
                ) from exc
        try:
            result = store.purge_run(
                task_id, purge_feedback=request.purge_feedback
            )
        except TaskNotFoundError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except CleanupError as exc:
            raise _error("CLEANUP_BLOCKED", str(exc), 409) from exc
        return {
            "purged": True,
            **result,
            "bytes": preview["bytes"],
            "files": preview["files"],
        }

    @app.get("/api/builds")
    def list_builds(
        site_key: str | None = None,
        origin_task_id: str | None = None,
        feedback_id: str | None = None,
        state: str | None = None,
        limit: int = Query(default=20, ge=1, le=100),
        view: Literal["full", "summary"] = "full",
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        records = store.list_builds(
            site_key=site_key,
            origin_task_id=origin_task_id,
            feedback_id=feedback_id,
            states={state} if state else None,
            limit=limit,
        )
        if view == "summary":
            return {
                "builds": [
                    _build_list_summary(store, build_manager, record)
                    for record in records
                ]
            }
        return {
            "builds": [
                build_manager.describe(record.build_id, event_limit=1)
                for record in records
            ]
        }

    def _build_workspace_stats(path: Path) -> tuple[bool, int, int]:
        if not path.is_dir():
            return False, 0, 0
        total_bytes = 0
        total_files = 0
        for directory, _, filenames in os.walk(path):
            for filename in filenames:
                try:
                    total_bytes += (Path(directory) / filename).stat().st_size
                    total_files += 1
                except OSError:
                    continue
        return True, total_bytes, total_files

    def _normalize_build_delete_ids(build_ids: list[str]) -> list[str]:
        normalized = list(
            dict.fromkeys(value.strip() for value in build_ids if value.strip())
        )
        if not normalized:
            raise _error("INVALID_BUILD_IDS", "至少选择一个构建记录", 400)
        for build_id in normalized:
            if (
                "/" in build_id
                or "\\" in build_id
                or build_id in {".", ".."}
                or ".." in build_id
            ):
                raise _error(
                    "INVALID_BUILD_IDS",
                    f"构建编号不合法：{build_id}",
                    400,
                )
        return normalized

    def _build_delete_preview(build_ids: list[str]) -> dict[str, Any]:
        ids = _normalize_build_delete_ids(build_ids)
        references = store.build_delete_references(ids)
        continuations = store.build_continuation_counts(ids)
        items: list[dict[str, Any]] = []
        missing: list[str] = []
        blockers: list[dict[str, Any]] = []
        total_bytes = 0
        total_files = 0
        for build_id in ids:
            record = store.get_build(build_id)
            if record is None:
                missing.append(build_id)
                continue
            workspace_exists, bytes_count, files_count = _build_workspace_stats(
                root / "builds" / build_id
            )
            total_bytes += bytes_count
            total_files += files_count
            item_blockers: list[dict[str, Any]] = []
            if record.state not in {"CANCELLED", "FINISHED"}:
                item_blockers.append(
                    {
                        "build_id": build_id,
                        "code": "BUILD_ACTIVE",
                        "message": f"构建仍在进行（{record.state}）",
                    }
                )
            rule_references = references[build_id]["rule_versions"]
            feedback_references = references[build_id]["feedback"]
            for rule in rule_references:
                item_blockers.append(
                    {
                        "build_id": build_id,
                        "code": "BUILD_REFERENCED_BY_RULE",
                        "message": (
                            f"被规则版本 {rule['rule_id']}@{rule['rule_version']} 引用"
                        ),
                    }
                )
            for feedback in feedback_references:
                item_blockers.append(
                    {
                        "build_id": build_id,
                        "code": "BUILD_REFERENCED_BY_FEEDBACK",
                        "message": (
                            f"被验收反馈 {feedback['feedback_id']}"
                            f"（任务 {feedback['task_id']}）引用"
                        ),
                    }
                )
            item = {
                "build_id": build_id,
                "site_key": record.site_key,
                "state": record.state,
                "outcome": record.outcome,
                "workspace_exists": workspace_exists,
                "bytes": bytes_count,
                "files": files_count,
                "continuations": continuations.get(build_id, 0),
                "rule_references": rule_references,
                "feedback_references": feedback_references,
                "blockers": item_blockers,
                "can_delete": not item_blockers,
            }
            items.append(item)
            blockers.extend(item_blockers)
        deletable = [item["build_id"] for item in items if item["can_delete"]]
        blocked = [item["build_id"] for item in items if not item["can_delete"]]
        return {
            "requested": len(ids),
            "items": items,
            "missing": missing,
            "deletable_build_ids": deletable,
            "blocked_build_ids": blocked,
            "blockers": blockers,
            "can_delete": bool(deletable) and not blockers and not missing,
            "total_bytes": total_bytes,
            "total_files": total_files,
        }

    def _build_delete_duplicate(
        request_id: str, ids: list[str]
    ) -> dict[str, Any] | None:
        existing = store.get_data_cleanup_by_request(request_id)
        if existing is None:
            return None
        summary = existing.get("summary") or {}
        existing_ids = sorted(str(item) for item in (summary.get("build_ids") or []))
        if (
            existing.get("target_type") != "build"
            or existing.get("level") != "build_record"
            or sorted(existing.get("components") or [])
            != ["build_record", "build_workspace"]
            or existing.get("disposition") != "purge"
            or existing_ids != sorted(ids)
        ):
            raise _error(
                "BUILD_DELETE_CONFLICT",
                "这个请求编号已被其他构建集合或目标使用",
                409,
                {"cleanup": existing},
            )
        if existing["status"] == "DONE":
            return {
                "duplicate": True,
                "deleted": len(existing_ids),
                "build_ids": existing_ids,
                "bytes": existing["bytes"],
                "files": existing["files"],
                "cleanup": existing,
            }
        if existing["status"] == "RUNNING":
            raise _error(
                "BUILD_DELETE_IN_PROGRESS",
                "同一构建删除请求仍在执行",
                409,
                {"cleanup": existing},
            )
        raise _error(
            "BUILD_DELETE_REQUEST_REUSED",
            "这次删除请求已失败或部分完成，请使用新的请求编号重试",
            409,
            {"cleanup": existing},
        )

    @app.post("/api/builds/delete-preview")
    def preview_build_delete(payload: BuildDeletePreviewRequest) -> dict[str, Any]:
        return _build_delete_preview(payload.build_ids)

    @app.post("/api/builds/batch-delete")
    def delete_builds(payload: BuildDeleteRequest) -> dict[str, Any]:
        ids = _normalize_build_delete_ids(payload.build_ids)
        request_id = payload.request_id.strip()
        if not request_id:
            raise _error("INVALID_REQUEST_ID", "请求编号不能为空", 400)
        if not payload.accept_delete:
            raise _error(
                "BUILD_DELETE_CONFIRMATION_REQUIRED",
                "永久删除构建记录需要确认",
                409,
            )
        duplicate = _build_delete_duplicate(request_id, ids)
        if duplicate is not None:
            return duplicate
        preview = _build_delete_preview(ids)
        if preview["missing"]:
            raise _error(
                "BUILD_NOT_FOUND",
                "部分构建记录已不存在",
                404,
                {"missing": preview["missing"], "preview": preview},
            )
        if not preview["can_delete"]:
            raise _error(
                "BUILD_DELETE_BLOCKED",
                "所选构建仍有阻断项，不能删除",
                409,
                {"preview": preview, "blockers": preview["blockers"]},
            )
        audit = store.start_data_cleanup(
            request_id=request_id,
            target_type="build",
            target_id=",".join(ids),
            level="build_record",
            components=["build_record", "build_workspace"],
            task_ids=[],
            feedback_ids=[],
            summary={
                "build_ids": ids,
                "requested": len(ids),
                "deleted": len(ids),
            },
            disposition="purge",
        )
        if audit["status"] != "RUNNING":
            if audit["status"] == "DONE":
                return {
                    "duplicate": True,
                    "deleted": len(ids),
                    "build_ids": ids,
                    "bytes": audit["bytes"],
                    "files": audit["files"],
                    "cleanup": audit,
                }
            raise _error(
                "BUILD_DELETE_REQUEST_REUSED",
                "这次删除请求已失败或部分完成，请使用新的请求编号重试",
                409,
                {"cleanup": audit},
            )
        total_bytes = 0
        total_files = 0
        residual_paths: list[str] = []
        for build_id in ids:
            path = root / "builds" / build_id
            exists, bytes_count, files_count = _build_workspace_stats(path)
            if not exists:
                continue
            total_bytes += bytes_count
            total_files += files_count
            try:
                shutil.rmtree(path)
            except OSError as exc:
                residual_paths.append(f"{build_id}: {exc}")
        if residual_paths:
            store.finish_data_cleanup(
                request_id,
                status="PARTIAL",
                bytes=total_bytes,
                files=total_files,
                residual_paths=residual_paths,
                error="; ".join(residual_paths),
            )
            raise _error(
                "BUILD_DELETE_FILES",
                "删除构建工作区失败，构建记录仍保留",
                409,
                {"residual_paths": residual_paths},
            )
        try:
            result = store.delete_builds(ids)
        except BuildDeleteError as exc:
            store.finish_data_cleanup(
                request_id,
                status="FAILED",
                bytes=total_bytes,
                files=total_files,
                error=str(exc),
            )
            missing = [
                item["build_id"]
                for item in exc.blockers
                if item.get("code") == "BUILD_NOT_FOUND"
            ]
            if missing and len(missing) == len(exc.blockers):
                raise _error(
                    "BUILD_NOT_FOUND",
                    "部分构建记录已不存在",
                    404,
                    {"missing": missing},
                ) from exc
            raise _error(
                "BUILD_DELETE_BLOCKED",
                str(exc),
                409,
                {"blockers": exc.blockers},
            ) from exc
        except Exception as exc:
            store.finish_data_cleanup(
                request_id,
                status="FAILED",
                bytes=total_bytes,
                files=total_files,
                error=str(exc),
            )
            raise
        finished = store.finish_data_cleanup(
            request_id,
            status="DONE",
            bytes=total_bytes,
            files=total_files,
        )
        return {
            "deleted": result["deleted"],
            "build_ids": result["build_ids"],
            "bytes": total_bytes,
            "files": total_files,
            "cleanup": finished or audit,
        }

    @app.post("/api/builds/{build_id}/rebuild", status_code=202)
    def rebuild_build(
        build_id: str, payload: BuildRebuildRequest | None = None
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is not configured; start serve with --rules-dir",
                409,
            )
        if builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is disabled in read-only preview",
                409,
            )
        record = store.get_build(build_id)
        if record is None:
            raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
        request = payload or BuildRebuildRequest()
        if request.request_id:
            existing = store.get_build_by_request_id(request.request_id)
            if existing is not None:
                if existing.site_key != record.site_key:
                    raise _error(
                        "CONFLICT", "request_id belongs to another build", 409
                    )
                return {
                    "accepted": True,
                    "build": build_manager.describe(existing.build_id),
                }
        if record.state in ACTIVE_BUILD_STATES:
            raise _error(
                "BUILD_ACTIVE",
                f"构建仍在进行，不能重新构建：{build_id}",
                409,
            )
        try:
            target = build_manager.target_for_record(record)
        except BuildError as exc:
            raise _error("BUILD_TARGET_MISSING", str(exc), 409) from exc
        original = dict(record.request or {})
        archive = (
            original.get("archive") if isinstance(original.get("archive"), dict) else {}
        )
        catalog = (
            original.get("catalog") if isinstance(original.get("catalog"), dict) else {}
        )
        archive_mode = str(archive.get("mode") or "off").lower()
        if archive_mode not in {"off", "sample", "full"}:
            archive_mode = "off"
        catalog_scope = str(catalog.get("catalog_scope") or "sample").lower()
        if catalog_scope not in {"sample", "target", "full"}:
            catalog_scope = "sample"
        common: dict[str, Any] = {
            "max_products": original.get("max_products"),
            "max_seconds": (
                request.max_seconds
                if request.max_seconds is not None
                else original.get("max_seconds")
            ),
            "max_total_seconds": (
                request.max_total_seconds
                if request.max_total_seconds is not None
                else original.get("max_total_seconds")
            ),
            "max_input_tokens": original.get("max_input_tokens"),
            "max_output_tokens": original.get("max_output_tokens"),
            "proxy": target.proxy or record.proxy,
            "capture_reasoning": bool(original.get("capture_reasoning")),
            "repair_rounds": original.get("repair_rounds"),
            "archive_mode": archive_mode,
            "archive_root": archive.get("root"),
            "archive_sample_limit": archive.get("sample_limit"),
            "archive_max_bytes": archive.get("max_bytes"),
            "request_id": request.request_id,
        }
        _proxy_gate(target.proxy or record.proxy)
        active_rule = build_manager.ensure_site_rule(target.site_key)
        installed_rule = bool(
            target.rule_path
            and rules is not None
            and (rules / target.rule_path).is_file()
        )
        repair = target.readiness == "ready" and (
            active_rule is not None or installed_rule
        )
        try:
            if repair:
                rebuilt = build_manager.repair(
                    target,
                    reason=f"从构建 {build_id} 重新构建",
                    **common,
                )
            else:
                rebuilt = build_manager.start(
                    target,
                    catalog_scope=catalog_scope,
                    catalog_products=catalog.get("catalog_products"),
                    **common,
                )
        except BuildError as exc:
            raise _error("BUILD_CONFLICT", str(exc), 409) from exc
        return {
            "accepted": True,
            "build": build_manager.describe(rebuilt.build_id),
        }

    @app.post("/api/builds/{build_id}/rewrite", status_code=202)
    def rewrite_build(
        build_id: str, payload: BuildRewriteRequest | None = None
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is not configured; start serve with --rules-dir",
                409,
            )
        if builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is disabled in read-only preview",
                409,
            )
        record = store.get_build(build_id)
        if record is None:
            raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
        request = payload or BuildRewriteRequest()
        if request.request_id:
            existing = store.get_build_by_request_id(request.request_id)
            if existing is not None:
                if existing.site_key != record.site_key:
                    raise _error(
                        "CONFLICT", "request_id belongs to another build", 409
                    )
                return {
                    "accepted": True,
                    "build": build_manager.describe(existing.build_id),
                }
        if record.state in ACTIVE_BUILD_STATES:
            raise _error(
                "BUILD_ACTIVE",
                f"构建仍在进行，不能全量重写：{build_id}",
                409,
            )
        try:
            target = build_manager.target_for_record(record)
        except BuildError as exc:
            raise _error("BUILD_TARGET_MISSING", str(exc), 409) from exc
        _proxy_gate(target.proxy or record.proxy)
        requested_market = (request.market or "").strip().upper()
        current_market = (target.market or "").strip().upper()
        if requested_market and requested_market != current_market:
            raise _error(
                "MARKET_CHANGE_NOT_SUPPORTED",
                "全量重写暂不支持改变市场；请另立任务或先完成市场迁移",
                409,
            )
        requested_currency = (request.currency or "").strip().upper()
        expected_currency = MARKET_CURRENCY.get(current_market, "")
        if requested_currency and expected_currency and requested_currency != expected_currency:
            raise _error(
                "CURRENCY_CHANGE_NOT_SUPPORTED",
                "全量重写暂不支持改变币种；请另立任务或先完成市场迁移",
                409,
            )
        original = dict(record.request or {})
        archive = (
            original.get("archive") if isinstance(original.get("archive"), dict) else {}
        )
        catalog = (
            original.get("catalog") if isinstance(original.get("catalog"), dict) else {}
        )
        archive_mode = str(archive.get("mode") or "off").lower()
        if archive_mode not in {"off", "sample", "full"}:
            archive_mode = "off"
        catalog_scope = request.catalog_scope or str(
            catalog.get("catalog_scope") or "sample"
        ).lower()
        if catalog_scope not in {"sample", "target", "full"}:
            catalog_scope = "sample"
        catalog_products = (
            request.catalog_products
            if request.catalog_products is not None
            else catalog.get("catalog_products")
        )
        try:
            rewritten = build_manager.rebuild(
                target,
                reason=f"从构建 {build_id} 全量重写",
                max_products=original.get("max_products"),
                max_seconds=(
                    request.max_seconds
                    if request.max_seconds is not None
                    else original.get("max_seconds")
                ),
                max_total_seconds=(
                    request.max_total_seconds
                    if request.max_total_seconds is not None
                    else original.get("max_total_seconds")
                ),
                max_input_tokens=original.get("max_input_tokens"),
                max_output_tokens=original.get("max_output_tokens"),
                proxy=target.proxy or record.proxy,
                capture_reasoning=bool(original.get("capture_reasoning")),
                repair_rounds=original.get("repair_rounds"),
                archive_mode=archive_mode,
                archive_root=archive.get("root"),
                archive_sample_limit=archive.get("sample_limit"),
                archive_max_bytes=archive.get("max_bytes"),
                catalog_scope=catalog_scope,
                catalog_products=catalog_products,
                request_id=request.request_id,
                origin_task_id=record.origin_task_id,
            )
        except BuildError as exc:
            raise _error("BUILD_CONFLICT", str(exc), 409) from exc
        return {
            "accepted": True,
            "build": build_manager.describe(rewritten.build_id),
        }

    @app.post("/api/builds/{build_id}/repair-candidate", status_code=202)
    def repair_candidate_build(
        build_id: str, payload: BuildRepairCandidateRequest | None = None
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is not configured; start serve with --rules-dir",
                409,
            )
        if builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is disabled in read-only preview",
                409,
            )
        record = store.get_build(build_id)
        if record is None:
            raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
        request = payload or BuildRepairCandidateRequest()
        if record.state in ACTIVE_BUILD_STATES:
            raise _error(
                "BUILD_ACTIVE",
                f"构建仍在进行，不能基于候选继续修复：{build_id}",
                409,
            )
        try:
            target = build_manager.target_for_record(record)
        except BuildError as exc:
            raise _error("BUILD_TARGET_MISSING", str(exc), 409) from exc
        if request.request_id:
            existing = store.get_build_by_request_id(request.request_id)
            if existing is not None:
                if existing.site_key != record.site_key:
                    raise _error(
                        "CONFLICT", "request_id belongs to another build", 409
                    )
                return {
                    "accepted": True,
                    "build": build_manager.describe(existing.build_id),
                }
        _proxy_gate(target.proxy or record.proxy)
        candidate_version = record.target_rule_version or record.rule_version
        candidate_rule_id = record.rule_id
        if not candidate_rule_id or not candidate_version:
            raise _error(
                "CANDIDATE_NOT_FOUND",
                "这次构建没有可继续修复的候选版本",
                409,
            )
        candidate = store.get_rule_version(candidate_rule_id, candidate_version)
        if candidate is None or candidate.status not in {"candidate", "active"}:
            raise _error(
                "CANDIDATE_NOT_FOUND",
                f"候选版本不存在或不可继续：{candidate_rule_id}@{candidate_version}",
                409,
            )
        if candidate.source_build_id != record.build_id:
            raise _error(
                "CANDIDATE_NOT_CONTINUABLE",
                "候选版本不是由这次构建产生的",
                409,
            )
        validation = record.validation if isinstance(record.validation, dict) else {}
        validation_status = str(validation.get("status") or "").upper()
        if validation_status == "PASSED":
            raise _error(
                "CANDIDATE_VALIDATION_PASSED",
                "候选验证已通过；请直接激活或放弃，不要继续修复",
                409,
            )
        if validation_status not in {"FAILED", "INCOMPLETE"}:
            raise _error(
                "CANDIDATE_NOT_CONTINUABLE",
                "候选缺少可继续修复的验证状态",
                409,
            )
        if rules is None:
            raise _error("RULES_NOT_CONFIGURED", "rules directory is not set", 400)
        candidate_path = rules / candidate.path
        if not candidate_path.is_file():
            raise _error(
                "CANDIDATE_NOT_FOUND",
                f"候选规则文件不存在：{candidate.path}",
                409,
            )
        digest = hashlib.sha256(candidate_path.read_bytes()).hexdigest()
        if digest != candidate.sha256:
            raise _error(
                "RULE_HASH_MISMATCH",
                f"候选规则哈希与账本不一致：{candidate.path}",
                409,
            )
        if record.origin_task_id:
            definition = store.get_workbench_task_def(record.origin_task_id)
            active_rule = (
                store.get_rule_version(
                    definition.rule_id, definition.rule_version
                )
                if definition is not None
                and definition.rule_id
                and definition.rule_version
                else None
            )
        else:
            active_rule = store.get_site_rule(target.site_key)
        if active_rule is None:
            raise _error(
                "RULE_NOT_ACTIVE",
                "任务没有可用的回归基线规则"
                if record.origin_task_id
                else "站点没有可用的回归基线规则",
                409,
            )
        if request.context_mode == "fork":
            if not record.session_id:
                raise _error(
                    "BUILD_SESSION_UNAVAILABLE",
                    "源构建没有可复用的模型会话；请改用上下文回放",
                    409,
                )
            if not record.workspace or not Path(record.workspace).is_dir():
                raise _error(
                    "BUILD_SESSION_UNAVAILABLE",
                    "源构建工作区不可用；请改用上下文回放",
                    409,
                )
        original = dict(record.request or {})
        archive = (
            original.get("archive") if isinstance(original.get("archive"), dict) else {}
        )
        archive_mode = str(archive.get("mode") or "off").lower()
        if archive_mode not in {"off", "sample", "full"}:
            archive_mode = "off"
        try:
            continued = build_manager.repair_candidate(
                target,
                base_rule=candidate,
                parent_build_id=record.build_id,
                context_mode=request.context_mode,
                context_source_session_id=(
                    record.session_id if request.context_mode == "fork" else None
                ),
                reason=request.reason or f"从构建 {build_id} 的候选继续修复",
                max_products=original.get("max_products"),
                max_seconds=original.get("max_seconds"),
                max_total_seconds=original.get("max_total_seconds"),
                max_input_tokens=original.get("max_input_tokens"),
                max_output_tokens=original.get("max_output_tokens"),
                proxy=target.proxy or record.proxy,
                capture_reasoning=bool(original.get("capture_reasoning")),
                repair_rounds=original.get("repair_rounds"),
                archive_mode=archive_mode,
                archive_root=archive.get("root"),
                archive_sample_limit=archive.get("sample_limit"),
                archive_max_bytes=archive.get("max_bytes"),
                request_id=request.request_id,
                origin_task_id=record.origin_task_id,
            )
        except BuildError as exc:
            raise _error("BUILD_CONFLICT", str(exc), 409) from exc
        return {
            "accepted": True,
            "build": build_manager.describe(continued.build_id),
        }

    def build_config_payload() -> dict[str, Any]:
        if build_manager is None:
            return {
                "available": False,
                "unavailable_reason": "unconfigured",
                "reasoning_capture_enabled": False,
                "max_repair_rounds": 0,
                "models": [],
                "default_model": None,
                "model_pool_source": "none",
                "model_pool_editable": False,
                "model_pool_override": False,
                "model_catalog": known_models(),
            }
        unavailable_reason = (
            "read_only" if read_only else ("disabled" if builds_disabled else None)
        )
        onboarding_budget, budget_override = build_manager.onboarding_budget()
        return {
            "available": not builds_disabled and not read_only,
            "unavailable_reason": unavailable_reason,
            "reasoning_capture_enabled": build_manager.reasoning_capture_enabled,
            "max_repair_rounds": build_manager.max_repair_rounds,
            "models": build_manager.model_pool.describe(),
            "default_model": build_manager.model_pool.default_ref,
            "model_pool_source": build_manager.model_pool_source,
            "model_pool_editable": not builds_disabled and not read_only,
            "model_pool_override": build_manager.model_pool_override,
            "model_catalog": known_models(),
            "onboarding_budget": onboarding_budget,
            "onboarding_budget_override": budget_override,
        }

    @app.get("/api/builds/config")
    def get_build_config() -> dict[str, Any]:
        return build_config_payload()

    @app.put("/api/builds/config/onboarding-budget")
    def update_onboarding_budget(payload: OnboardingBudgetRequest) -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error("BUILD_UNAVAILABLE", "build service unavailable", 409)
        build_manager.set_onboarding_budget(payload.model_dump())
        return build_config_payload()

    @app.delete("/api/builds/config/onboarding-budget")
    def reset_onboarding_budget() -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error("BUILD_UNAVAILABLE", "build service unavailable", 409)
        build_manager.set_onboarding_budget(None)
        return build_config_payload()

    @app.put("/api/builds/config/models")
    def update_build_models(payload: BuildModelPoolRequest) -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error("BUILD_UNAVAILABLE", "build service unavailable", 409)
        try:
            build_manager.update_model_pool(payload.refs, payload.default_ref)
        except ModelPoolError as exc:
            raise _error("MODEL_POOL_INVALID", str(exc), 400) from exc
        except BuildError as exc:
            raise _error("MODEL_POOL_UNAVAILABLE", str(exc), 409) from exc
        return build_config_payload()

    @app.delete("/api/builds/config/models")
    def reset_build_models() -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error("BUILD_UNAVAILABLE", "build service unavailable", 409)
        try:
            build_manager.reset_model_pool()
        except ModelPoolError as exc:
            raise _error("MODEL_POOL_UNAVAILABLE", str(exc), 409) from exc
        except BuildError as exc:
            raise _error("MODEL_POOL_UNAVAILABLE", str(exc), 409) from exc
        return build_config_payload()

    @app.get("/api/builds/models/available")
    def list_available_build_models(refresh: bool = False) -> dict[str, Any]:
        try:
            models = discover_models(
                inherit_env=not (build_manager and build_manager.isolate_env),
                refresh=refresh,
            )
        except ModelPoolError as exc:
            return {"models": [], "error": str(exc)}
        return {"models": models, "error": None}

    @app.post("/api/builds/models/check")
    def check_build_model(payload: BuildModelCheckRequest) -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error("BUILD_UNAVAILABLE", "build service unavailable", 409)
        try:
            return build_manager.model_pool.check(payload.model_ref)
        except ModelPoolError as exc:
            raise _error("MODEL_CHECK_UNAVAILABLE", str(exc), 409) from exc

    def subscription_http_error(exc: SubscriptionError) -> HTTPException:
        status = {
            "invalid_provider": 422,
            "invalid_label": 422,
            "invalid_key": 422,
            "invalid_variant": 422,
            "model_unsupported": 422,
            "model_disabled": 409,
            "forbidden": 422,
            "rate_limited": 429,
            "probe_busy": 409,
            "not_found": 404,
            "read_only": 403,
            "config_invalid": 500,
            "opencode_unavailable": 503,
            "opencode_auth": 502,
            "opencode_invalid_response": 502,
            "opencode_error": 502,
            "opencode_not_found": 404,
            "opencode_not_linked": 409,
            "opencode_link_stale": 409,
        }.get(exc.kind, 502)
        details: dict[str, Any] = {}
        if exc.retry_after is not None:
            details["retry_after"] = exc.retry_after
        return _error(exc.kind.upper(), exc.message, status, details)

    def subscription_monitor() -> SubscriptionMonitor:
        return app.state.subscription_monitor

    @app.get("/api/subscriptions")
    def get_subscriptions() -> dict[str, Any]:
        return subscription_monitor().overview()

    @app.post("/api/subscriptions/accounts")
    def create_subscription_account(
        payload: SubscriptionAccountCreateRequest,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.create_account(
                payload.provider, payload.label, payload.api_key
            )
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {**monitor.overview(), "account": account}

    @app.patch("/api/subscriptions/accounts/{account_id}")
    def update_subscription_account(
        account_id: str,
        payload: SubscriptionAccountUpdateRequest,
    ) -> dict[str, Any]:
        if payload.label is None and payload.api_key is None:
            raise _error("VALIDATION_ERROR", "至少提供名称或 API key", 422)
        monitor = subscription_monitor()
        try:
            account = monitor.update_account(
                account_id,
                label=payload.label,
                key=payload.api_key,
            )
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {**monitor.overview(), "account": account}

    @app.delete("/api/subscriptions/accounts/{account_id}")
    def delete_subscription_account(account_id: str) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            monitor.delete_account(account_id)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return monitor.overview()

    @app.post("/api/subscriptions/refresh")
    def refresh_subscriptions(
        payload: SubscriptionRefreshRequest,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            result = monitor.refresh(payload.account_id)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {**monitor.overview(), "refreshed_at": result["refreshed_at"]}

    @app.get("/api/subscriptions/accounts/{account_id}/history")
    def subscription_history(
        account_id: str,
        hours: int = Query(default=24, ge=1, le=168),
    ) -> dict[str, Any]:
        try:
            return subscription_monitor().history(account_id, hours=hours)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc

    @app.get("/api/subscriptions/accounts/{account_id}/models")
    def subscription_models(account_id: str) -> dict[str, Any]:
        try:
            return subscription_monitor().models(account_id)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc

    @app.post("/api/subscriptions/accounts/{account_id}/models/check")
    def check_subscription_model(
        account_id: str,
        payload: SubscriptionModelCheckRequest,
    ) -> dict[str, Any]:
        try:
            return subscription_monitor().check_model(
                account_id, payload.model_id, payload.variant
            )
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc

    @app.get("/api/subscriptions/opencode")
    def get_subscription_opencode(refresh: bool = False) -> dict[str, Any]:
        try:
            return subscription_monitor().opencode_status(refresh=refresh)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc

    @app.post("/api/subscriptions/opencode/import")
    def import_subscription_opencode(
        payload: SubscriptionOpenCodeImportRequest | None = None,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            result = monitor.import_opencode_accounts(
                payload.credential_ids if payload is not None else None
            )
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {
            **monitor.overview(),
            **result,
            "opencode": monitor.opencode_status(),
        }

    @app.post("/api/subscriptions/accounts/{account_id}/opencode/apply")
    def apply_subscription_opencode(
        account_id: str,
        payload: SubscriptionOpenCodeApplyRequest,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.apply_opencode(account_id, activate=payload.activate)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {
            **monitor.overview(),
            "account": account,
            "opencode": monitor.opencode_status(),
        }

    @app.post("/api/subscriptions/accounts/{account_id}/opencode/activate")
    def activate_subscription_opencode(account_id: str) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.activate_opencode(account_id)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {
            **monitor.overview(),
            "account": account,
            "opencode": monitor.opencode_status(),
        }

    @app.delete("/api/subscriptions/accounts/{account_id}/opencode")
    def unlink_subscription_opencode(account_id: str) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.unlink_opencode(account_id)
        except SubscriptionError as exc:
            raise subscription_http_error(exc) from exc
        return {**monitor.overview(), "account": account}

    @app.get("/api/builds/{build_id}")
    def get_build(build_id: str) -> dict[str, Any]:
        return {"build": require_build(build_id)}

    @app.get("/api/builds/{build_id}/efficiency")
    def get_build_efficiency(build_id: str) -> dict[str, Any]:
        require_build(build_id)
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        try:
            return build_manager.efficiency_report(build_id)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.get("/api/builds/{build_id}/session-link")
    def get_build_session_link(build_id: str) -> dict[str, Any]:
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        try:
            return build_manager.session_link(build_id)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.get("/api/builds/{build_id}/opencode-session")
    def get_build_opencode_session_compat(build_id: str) -> dict[str, Any]:
        return get_build_session_link(build_id)

    @app.get("/api/builds/{build_id}/messages")
    def get_build_messages(build_id: str) -> dict[str, Any]:
        require_build(build_id)
        try:
            return build_manager.messages(build_id)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc

    @app.get("/api/builds/{build_id}/visual/{filename:path}")
    def get_build_visual(build_id: str, filename: str) -> FileResponse:
        require_build(build_id)
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        try:
            path, media_type = build_manager.visual_file(build_id, filename)
        except KeyError as exc:
            raise _error("NOT_FOUND", "visual evidence not found", 404) from exc
        return FileResponse(
            path,
            media_type=media_type,
            headers={
                "Cache-Control": "private, max-age=60",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/builds/{build_id}/file")
    def get_build_file(
        build_id: str,
        file_path: str = Query(..., alias="path", min_length=1),
    ) -> FileResponse:
        require_build(build_id)
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        try:
            path, media_type = build_manager.build_image(build_id, file_path)
        except KeyError as exc:
            raise _error("NOT_FOUND", "workspace image not found", 404) from exc
        return FileResponse(
            path,
            media_type=media_type,
            headers={
                "Cache-Control": "private, max-age=60",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/builds/{build_id}/events")
    async def build_events(build_id: str, request: Request) -> StreamingResponse:
        """Stream the visible build timeline as it grows.

        The payload is the same shape as ``/messages``; the first frame is a
        ``snapshot`` and later changes are ``timeline`` frames.  This keeps the
        build view live without making the browser poll a large timeline every
        few seconds.
        """
        require_build(build_id)

        async def stream() -> Any:
            last_fingerprint = ""
            last_heartbeat = time.monotonic()
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.to_thread(
                        build_manager.messages, build_id
                    )
                except KeyError:
                    yield _sse("error", {"message": "build disappeared"})
                    break
                fingerprint = hashlib.sha256(
                    json.dumps(
                        payload, ensure_ascii=False, sort_keys=True
                    ).encode("utf-8")
                ).hexdigest()
                if fingerprint != last_fingerprint:
                    event = "snapshot" if not last_fingerprint else "timeline"
                    last_fingerprint = fingerprint
                    yield _sse(event, payload)
                record = store.get_build(build_id)
                if record is None:
                    break
                if record.state in {"FINISHED", "CANCELLED"}:
                    yield _sse("end", {"state": record.state})
                    break
                if time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()
                await asyncio.sleep(0.3)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/builds/{build_id}/trace")
    def get_build_trace(
        build_id: str,
        format: Literal["json", "md"] = "md",
    ) -> FileResponse:
        require_build(build_id)
        record = store.get_build(build_id)
        if record is None or not record.workspace:
            raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
        name = "trace.md" if format == "md" else "trace.json"
        path = Path(record.workspace) / "out" / name
        if not path.is_file():
            raise _error("NOT_FOUND", f"build trace is not available: {name}", 404)
        return FileResponse(
            path,
            media_type="text/markdown; charset=utf-8"
            if format == "md"
            else "application/json",
            filename=f"{build_id}-{name}",
        )

    @app.get("/api/builds/{build_id}/harness-log")
    def get_build_harness_log(build_id: str) -> FileResponse:
        require_build(build_id)
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        try:
            path = build_manager.harness_log(build_id)
        except KeyError as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        return FileResponse(
            path,
            media_type="text/plain; charset=utf-8",
            filename=f"{build_id}-opencode.log",
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/builds/bulk/control", status_code=202)
    def bulk_build_control(payload: BulkBuildControlRequest) -> dict[str, Any]:
        if build_manager is None or builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is not available",
                409,
            )
        build_ids = list(dict.fromkeys(item for item in payload.build_ids if item))
        if not build_ids:
            raise _error("INVALID_CONTROL_TARGET", "build_ids 不能为空", 400)
        allowed_states = {
            "pause": {"RUNNING"},
            "resume": {"PAUSING", "PAUSED"},
            "stop": {"RUNNING", "PAUSING", "PAUSED"},
            "cancel": {"QUEUED", "CREATED", "RUNNING", "PAUSING", "PAUSED"},
        }[payload.action]
        items: list[dict[str, Any]] = []
        succeeded = 0
        skipped = 0
        failed = 0
        for build_id in build_ids:
            record = store.get_build(build_id)
            if record is None:
                failed += 1
                items.append(
                    {
                        "build_id": build_id,
                        "ok": False,
                        "code": "NOT_FOUND",
                        "message": f"unknown build: {build_id}",
                    }
                )
                continue
            if record.state in TERMINAL_BUILD_STATES or record.state not in allowed_states:
                skipped += 1
                items.append(
                    {
                        "build_id": build_id,
                        "ok": False,
                        "code": "INVALID_STATE",
                        "state": record.state,
                        "message": f"cannot {payload.action} build in state {record.state}",
                    }
                )
                continue
            if payload.action == "resume":
                gate_error = _proxy_gate_error(record.proxy)
                if gate_error is not None:
                    failed += 1
                    items.append(
                        {
                            "build_id": build_id,
                            "ok": False,
                            "code": gate_error.code,
                            "message": gate_error.message,
                            "details": gate_error.details,
                        }
                    )
                    continue
            try:
                described = getattr(build_manager, payload.action)(build_id)
            except (BuildError, HarnessStateError, KeyError, ValueError) as exc:
                failed += 1
                items.append(
                    {
                        "build_id": build_id,
                        "ok": False,
                        "code": "ERROR",
                        "message": str(exc),
                    }
                )
                continue
            succeeded += 1
            items.append(
                {
                    "build_id": build_id,
                    "ok": True,
                    "state": described.get("state"),
                    "outcome": described.get("outcome"),
                    "updated_at": described.get("updated_at"),
                }
            )
        return {
            "action": payload.action,
            "items": items,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        }

    @app.post("/api/builds/{build_id}/pause", status_code=202)
    def pause_build(build_id: str) -> dict[str, Any]:
        require_build(build_id)
        try:
            payload = build_manager.pause(build_id)
        except (BuildError, HarnessStateError, KeyError, ValueError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": payload}

    @app.post("/api/builds/{build_id}/resume", status_code=202)
    def resume_build(build_id: str) -> dict[str, Any]:
        require_build(build_id)
        record = store.get_build(build_id)
        _proxy_gate(record.proxy if record is not None else None)
        try:
            payload = build_manager.resume(build_id)
        except (BuildError, HarnessStateError, KeyError, ValueError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": payload}

    @app.post("/api/builds/{build_id}/interject", status_code=202)
    def interject_build(
        build_id: str, payload: BuildInterjectRequest
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        if builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is disabled in read-only preview",
                409,
            )
        require_build(build_id)
        record = store.get_build(build_id)
        _proxy_gate(record.proxy if record is not None else None)
        try:
            described = build_manager.interject(build_id, payload.message)
        except (BuildError, HarnessStateError, KeyError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": described}

    @app.post("/api/builds/{build_id}/continue", status_code=202)
    def continue_build(
        build_id: str, payload: BuildContinueRequest
    ) -> dict[str, Any]:
        if build_manager is None:
            raise _error("BUILD_UNAVAILABLE", "build agent is not configured", 409)
        if builds_disabled:
            raise _error(
                "BUILD_UNAVAILABLE",
                "build agent is disabled in read-only preview",
                409,
            )
        require_build(build_id)
        record = store.get_build(build_id)
        if record is None:
            raise _error("NOT_FOUND", f"unknown build: {build_id}", 404)
        digest = hashlib.sha256(payload.message.encode("utf-8")).hexdigest()
        existing = store.get_build_continuation(payload.request_id)
        if existing is not None:
            if (
                existing.build_id != build_id
                or existing.message_sha256 != digest
            ):
                raise _error(
                    "CONFLICT",
                    "request_id belongs to another build continuation",
                    409,
                )
            if existing.state == "FAILED":
                raise _error(
                    "BUILD_SESSION_UNAVAILABLE",
                    existing.error or "build continuation failed",
                    409,
                )
            return {"accepted": True, "build": build_manager.describe(build_id)}
        if record.state != "FINISHED":
            raise _error(
                "BUILD_NOT_CONTINUABLE",
                f"build {build_id} is {record.state}; only finished builds can continue",
                409,
            )
        _proxy_gate(record.proxy)
        try:
            store.create_build_continuation(
                BuildContinuation(
                    request_id=payload.request_id,
                    build_id=build_id,
                    message_sha256=digest,
                    message_chars=len(payload.message),
                    message_text=sanitize_visible_text(payload.message),
                )
            )
        except BuildContinuationConflictError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        try:
            described = build_manager.continue_session_async(
                build_id,
                payload.message,
                continuation_id=payload.request_id,
            )
        except (BuildError, HarnessStateError, KeyError) as exc:
            store.update_build_continuation(
                payload.request_id,
                state="FAILED",
                error=str(exc)[:2000],
            )
            code = (
                "BUILD_SESSION_UNAVAILABLE"
                if "session is no longer available" in str(exc)
                else "BUILD_CONFLICT"
                if "another build is still active" in str(exc)
                else "BUILD_NOT_CONTINUABLE"
            )
            raise _error(code, str(exc), 409) from exc
        return {"accepted": True, "build": described}

    @app.post("/api/builds/{build_id}/stop", status_code=202)
    def stop_build(build_id: str) -> dict[str, Any]:
        require_build(build_id)
        try:
            payload = build_manager.stop(build_id)
        except (BuildError, HarnessStateError, KeyError, ValueError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": payload}

    @app.post("/api/builds/{build_id}/cancel", status_code=202)
    def cancel_build(build_id: str) -> dict[str, Any]:
        require_build(build_id)
        try:
            payload = build_manager.cancel(build_id)
        except (HarnessStateError, ValueError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": payload}

    @app.post(
        "/api/builds/{build_id}/permissions/{request_id}",
        status_code=202,
    )
    def reply_build_permission(
        build_id: str,
        request_id: str,
        payload: BuildPermissionRequest,
    ) -> dict[str, Any]:
        require_build(build_id)
        try:
            result = build_manager.reply_permission(
                build_id,
                request_id,
                payload.decision,
                message=payload.message,
            )
        except (HarnessStateError, ValueError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": result}

    @app.post(
        "/api/builds/{build_id}/dependencies/{request_id}",
        status_code=202,
    )
    def reply_build_dependency(
        build_id: str,
        request_id: str,
        payload: BuildDependencyRequest,
    ) -> dict[str, Any]:
        require_build(build_id)
        try:
            result = build_manager.reply_dependency(
                build_id,
                request_id,
                payload.decision,
                message=payload.message,
            )
        except (HarnessStateError, ValueError) as exc:
            raise build_failure(exc) from exc
        return {"accepted": True, "build": result}

    if frontend_mounted:
        assets_dir = FRONTEND_DIST_DIR / "assets"
        if assets_dir.is_dir():
            app.mount(
                "/assets",
                StaticFiles(directory=assets_dir),
                name="assets",
            )

    @app.get("/{path:path}", include_in_schema=False)
    def spa_fallback(path: str) -> Response:
        # API 与静态资源必须先匹配；这里只接管前端页面路径。
        if path == "api" or path.startswith("api/"):
            raise _error("NOT_FOUND", "not found", 404)
        if path in {"legacy", "batch", "static", "next"} or path.startswith(
            ("legacy/", "batch/", "static/", "next/")
        ):
            raise _error("NOT_FOUND", "not found", 404)
        if path == "favicon.ico":
            raise _error("NOT_FOUND", "frontend favicon not found", 404)
        if path.startswith("assets/"):
            raise _error("NOT_FOUND", "asset not found", 404)
        return _frontend_index_response()

    # Compress static assets, JSON and text exports. Starlette excludes
    # text/event-stream and already-compressed media by default, so SSE build
    # and task streams keep their flush behavior.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
    return app
