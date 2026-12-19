"""Local FastAPI surface for the D08 read-only and control slices."""

from __future__ import annotations

import base64
import binascii
import hashlib
import ipaddress
import json
import logging
import os
import platform
import re
import secrets
import shutil
import threading
import time
import traceback
import uuid
from collections.abc import Iterable
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    Response,
)
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.gzip import GZipMiddleware

from .. import __version__
from ..build_trace_settings import (
    BUILD_TRACE_SETTINGS_SETTING,
    BuildTraceSettingsError,
    dump_build_trace_settings,
    load_build_trace_settings,
    validate_build_trace_settings,
)
from ..builds import (
    ACTIVE_BUILD_STATES,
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
from ..harness.dependencies import DependencyPolicy
from ..image_proxy import (
    IMAGE_PROXY_SETTING,
    ImageProxyConfigError,
    dump_image_proxy,
    load_image_proxy,
    validate_image_proxy,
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
from ..proxy.service import ProxyMonitor
from ..rate_policy import (
    load_policies,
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
from ..runtime.identity import code_fingerprint, frontend_info, git_info
from ..runtime.models import (
    TERMINAL_TASK_STATES,
    BuildRecord,
    BuildTarget,
    QualityFeedback,
    RuleVersion,
    SiteRule,
    Task,
    WorkbenchTaskDef,
    utc_now,
)
from ..runtime.process_metrics import ProcessTreeSampler
from ..runtime.rule import RuleError, load_rule
from ..runtime.storage_scan import StorageScanService, sqlite_bytes
from ..runtime.store import (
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
from ..subscriptions import SubscriptionMonitor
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
from .builds_api import register_build_routes
from .monitor import MonitorService, load_work_summary, register_monitor_routes
from .proxy_api import (
    proxy_gate,
    proxy_gate_error,
    register_proxy_routes,
)
from .schemas import (
    BuildTraceSettingsRequest,
    CollectionPolicyRequest,
    FeedbackBundleRequest,
    FeedbackBundleResponse,
    FeedbackCreateRequest,
    FeedbackCreateResponse,
    FeedbackListResponse,
    FeedbackRecord,
    FeedbackRepairRequest,
    FeedbackRerunRequest,
    FeedbackResolveRequest,
    FeedbackRuleRef,
    FeedbackTriageRequest,
    FeedbackTriageResponse,
    ImageProxyRequest,
    LoginRequest,
    ManualDraftCreateRequest,
    ManualDraftUpdateRequest,
    ManualPublishRequest,
    ManualSettingsRequest,
    PreferencesRequest,
    PreviewSettingsRequest,
    RuleActivateRequest,
    RuleCleanupRequest,
    RuleCleanupResult,
    RuleRejectRequest,
    RuleRestoreRequest,
    RuleRetireRequest,
    RuleRollbackRequest,
    RuleVersionBatchCleanupPreview,
    RuleVersionBatchCleanupPreviewRequest,
    RuleVersionBatchCleanupRequest,
    RuleVersionBatchCleanupResult,
    RuleVersionCleanupPreview,
    RuleVersionListResponse,
    RuleVersionRecord,
    RuleVersionRunsPreview,
    RuleVersionRunsPreviewRequest,
    SiteRuleActive,
    SiteRuleCandidate,
    SiteRuleResponse,
    SystemAccessRequest,
    SystemCollectionSlotsRequest,
    SystemDevNoAuthRequest,
    SystemTokenRequest,
    TrashEmptyRequest,
    TrashSettingsRequest,
    WorkbenchCleanupRequest,
)
from .subscriptions_api import register_subscription_routes
from .task_views import (
    _current_task_result,
    _sse,
    _summary,
    _task_output_dir,
    _workbench_run_can_continue,
)
from .tasks_api import register_task_routes
from .workbench_api import register_workbench_routes
from .workbench_views import (
    _is_sample_task,
    _rule_source_payload,
    _workbench_host_key,
)

logger = logging.getLogger(__name__)

FRONTEND_DIST_DIR = Path(__file__).resolve().parents[3] / "frontend" / "dist"
DEV_IDENTITY_PATH = "/api/dev/identity"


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

    def _proxy_gate_error(explicit: str | None) -> ProxyError | None:
        return proxy_gate_error(app, explicit, proxy)

    def _proxy_gate(explicit: str | None) -> None:
        proxy_gate(app, explicit, proxy)

    register_proxy_routes(app, authorize_websocket=panel_ws_authorized)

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

    register_task_routes(
        app,
        proxy=proxy,
        control=control,
        require_task=require_task,
        _proxy_gate_error=_proxy_gate_error,
    )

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

    register_workbench_routes(
        app,
        proxy=proxy,
        per_domain_rps=per_domain_rps,
        builds_disabled=builds_disabled,
        activation_validation_error=activation_validation_error,
        build_summary=build_summary,
        require_file_hash=require_file_hash,
        require_task=require_task,
        task_rule_payload=task_rule_payload,
        _proxy_gate=_proxy_gate,
    )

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

    register_subscription_routes(app)
    register_build_routes(
        app,
        builds_disabled=builds_disabled,
        require_build=require_build,
        sse=_sse,
    )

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
