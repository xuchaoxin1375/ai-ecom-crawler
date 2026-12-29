"""Read models and view helpers for tasks, items, CSV and event logs."""

from __future__ import annotations

import csv
import hashlib
import html
import io
import ipaddress
import json
import math
import os
import platform
import re
import shutil
import subprocess
import threading
import time
import unicodedata
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from fastapi import HTTPException, Request

from ..bridge import normalize_quality_exception_statuses
from ..executor.normalize import csv_safe, format_price
from ..executor.runner import CSV_COLUMNS
from ..runtime.models import (
    TERMINAL_TASK_STATES,
    RuleVersion,
    SiteRule,
    Task,
    WorkbenchTaskDef,
    WorkItem,
)
from ..runtime.rule import load_rule
from ..runtime.store import TaskStore
from ..runtime.target import rule_domains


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

def _counts(
    store: TaskStore,
    task: Task,
    result: dict[str, Any],
    *,
    item_counts: dict[str, dict[str, int]] | None = None,
) -> dict[str, int]:
    raw = result.get("counts")
    if task.task_type == "manual" and not (isinstance(raw, dict) and raw):
        counters = task.counters if isinstance(task.counters, dict) else {}
        counts = {
            key: int(counters.get(key) or 0)
            for key in ("records", "pages", "matched", "duplicates", "conflicts")
        }
    elif isinstance(raw, dict) and raw:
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
