"""Workbench view models and payload builders."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import yaml
from fastapi import HTTPException

from ..builds import ACTIVE_BUILD_STATES, MARKET_CURRENCY, BuildManager
from ..collection_policy import (
    default_rate_overrides,
    load_collection_policy,
)
from ..manual.plan import ManualPlan, compile_plan_yaml
from ..manual.schema import ManualSchemaError
from ..manual.trials import (
    ManualRulePackageError,
    manual_rule_schema_version,
    validate_manual_rule_package,
)
from ..model import ContractError
from ..proxy.service import ProxyMonitor
from ..rate_policy import effective_policy, load_policies, normalize_domain
from ..runtime.models import (
    SAMPLE_COLLECTION_LIMITS,
    TERMINAL_TASK_STATES,
    BuildRecord,
    RuleVersion,
    SiteRule,
    Task,
    WorkbenchNode,
    WorkbenchTaskDef,
)
from ..runtime.request_log import request_log_stats
from ..runtime.rule import RuleError, RulePackage, load_rule
from ..runtime.store import (
    TaskStore,
)
from ..runtime.target import (
    resolve_effective_target,
    run_target_values,
    target_entry,
    target_entry_mode,
    target_mismatch_message,
    target_rule_mismatches,
)
from ..workbench_run_config import START_LIMIT_KEYS, resolve_workbench_run_config
from .task_views import (
    _counts,
    _current_task_result,
    _load_result,
    _summary,
    _summary_workbench_node,
    _task_output_dir,
    _task_recovery_payload,
    _workbench_run_can_continue,
    _workbench_stop_detail,
)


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


_START_LIMIT_KEYS = START_LIMIT_KEYS


MAX_RULE_SOURCE_BYTES = 512 * 1024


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
            "records": _task_count(task, "records"),
            "pages": _task_count(task, "pages"),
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


def _workbench_run_rule(task: Task) -> RulePackage | None:
    if not task.rule_path:
        return None
    try:
        return load_rule(task.rule_path)
    except (OSError, RuleError):
        return None


def _workbench_task_target(task: Task) -> tuple[str | None, str | None]:
    market, locale = run_target_values(task)
    if market is not None and locale is not None:
        return market, locale
    rule = _workbench_run_rule(task)
    return run_target_values(task, rule.site if rule is not None else None)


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
    market, locale = run_target_values(task, rule.site if rule is not None else None)
    return {
        "task_id": task.task_id,
        "task_type": task.task_type,
        "market": market,
        "locale": locale,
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
    market, locale = _workbench_task_target(task)
    return {
        "task_id": task.task_id,
        "market": market,
        "locale": locale,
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
    manual_rule_keys = store.manual_published_rule_keys()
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
            if (
                definition_for_data is not None
                and definition_for_data.rule_version
                and (
                    definition_for_data.rule_id,
                    definition_for_data.rule_version,
                )
                in manual_rule_keys
            ):
                payload["rule_kind"] = "manual"
            elif definition_for_data is not None and definition_for_data.rule_version:
                payload["rule_kind"] = "build"
            else:
                payload["rule_kind"] = None
            payload["data_count"] = (
                _task_count(
                    data_run,
                    "records"
                    if data_run.task_type == "manual"
                    else "valid_products",
                )
                if data_run
                else 0
            )
            payload["data_validity"] = validity
            payload["data_exportable"] = bool(
                validity in {"CURRENT", "PARTIAL"} and data_run is not None
            )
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
    market, locale = _workbench_task_target(task)
    return {
        "task_id": task.task_id,
        "task_type": task.task_type,
        "run_kind": _workbench_run_kind(task) or "production",
        "run_scope": _task_run_scope(task),
        "market": market,
        "locale": locale,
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
        data_run
        if data_payload.get("export_run_id") and data_run is not None
        else None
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
    is_manual_rule = bool(
        definition.rule_id
        and definition.rule_version
        and store.has_manual_rule_trials(definition.rule_id, definition.rule_version)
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
            "rule_kind": (
                "manual"
                if is_manual_rule
                else ("build" if definition.rule_version else None)
            ),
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


def _with_sample_defaults(limits: dict[str, Any]) -> dict[str, Any]:
    result = dict(limits)
    for key, value in SAMPLE_COLLECTION_LIMITS.items():
        if result.get(key) is None:
            result[key] = value
    return result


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

    effective = resolve_effective_target(
        country=definition.country,
        language=definition.language,
        market=definition.market,
    )
    package: RulePackage | None = None
    manual_plan: ManualPlan | None = None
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
                raw_rule = rule_path.read_bytes()
            except OSError as exc:
                raw_rule = None
                block("INVALID_RULE", f"规则无法读取：{exc}")
            if (
                raw_rule is not None
                and manual_rule_schema_version(raw_rule) == "manual-v1"
            ):
                try:
                    manual_plan = compile_plan_yaml(
                        raw_rule.decode("utf-8"), for_publish=True
                    )
                except (UnicodeDecodeError, ManualSchemaError) as exc:
                    block("INVALID_RULE", f"规则无法读取：{exc}")
                else:
                    if manual_plan.rule_id != definition.rule_id:
                        block(
                            "RULE_VERSION_MISMATCH",
                            "规则文件为 "
                            f"{manual_plan.rule_id}@manual-v1，"
                            f"本次运行绑定 {definition.rule_id}@{selected_version}",
                        )
                    else:
                        try:
                            validate_manual_rule_package(
                                raw_rule,
                                expected_sha256=(
                                    version.sha256
                                    if version is not None
                                    else hashlib.sha256(raw_rule).hexdigest()
                                ),
                                expected_package_sha256=(
                                    version.package_sha256
                                    if version is not None
                                    else None
                                ),
                            )
                        except ManualRulePackageError as exc:
                            block("RULE_HASH_MISMATCH", str(exc))
            elif raw_rule is not None:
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
                    for mismatch in target_rule_mismatches(effective, package.site):
                        block(
                            str(mismatch.get("code") or "TARGET_MISMATCH"),
                            target_mismatch_message(mismatch),
                        )
        if sample_url:
            parsed_sample = urlsplit(sample_url)
            if (
                parsed_sample.scheme not in {"http", "https"}
                or not parsed_sample.netloc
            ):
                block("INVALID_SAMPLE_URL", "样本 URL 必须是绝对 http(s) 地址。")
            elif manual_plan is not None:
                block(
                    "INVALID_START_REQUEST",
                    "通用采集任务从任务入口运行，不支持样本 URL 运行。",
                )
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
    if manual_plan is not None:
        engine = manual_plan.fetch_engine
        browser = {
            "required": engine == "browser",
            "engines": [engine],
            "headless": True if engine == "browser" else None,
            "assist_allowed": bool(definition.browser_assist),
            "rule_headless": True,
        }
    if (
        package is not None
        and _rule_requires_headful(package)
        and not definition.browser_assist
    ):
        block(
            "HEADFUL_FORBIDDEN",
            "规则要求有头浏览器；请先在任务设置中开启“允许有头浏览器”，或改用无头规则。",
        )
    effective_definition = (
        replace(definition, collection_mode="formal")
        if manual_plan is not None
        else definition
    )
    limits_config = resolve_workbench_run_config(
        store, effective_definition, sample_entry=sample_entry
    )
    limits, limit_sources = limits_config.limits, limits_config.limit_sources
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
        and effective_definition.collection_mode == "formal"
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

    market = effective.market
    language = effective.locale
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
            "manual": manual_plan is not None,
            "columns": list(manual_plan.columns) if manual_plan is not None else None,
        },
        "market": market,
        "language": language,
        "currency": effective.currency,
        "effective_target": effective.to_payload(),
        "task_type": "manual" if manual_plan is not None else definition.task_type,
        "collection_mode": effective_definition.collection_mode,
        "browser_assist": bool(definition.browser_assist),
        "browser": browser,
        "limits": {**limits, "max_attempts": limits_config.max_attempts},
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
        market, locale = _workbench_task_target(task)
        summary.update(
            {
                "market": market,
                "locale": locale,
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
