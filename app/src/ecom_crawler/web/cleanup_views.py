"""Cleanup and trash view helpers: previews, plans and trash lifecycle."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException

from ..runtime.cleanup import (
    COMPONENT_ORDER,
    COMPONENTS,
    RUN_FILE_COMPONENTS,
    level_components,
    remove_task_files,
    scan_task_components,
)
from ..runtime.models import TERMINAL_TASK_STATES
from ..runtime.store import CleanupError, TaskNotFoundError, TaskStore, TrashError
from ..runtime.trash import (
    find_orphan_trash_dirs,
    purge_rule_trash,
    purge_trash_files,
    restore_rule_file,
    restore_run_dirs_from_trash,
)
from .schemas import WorkbenchCleanupRequest
from .task_views import (
    _current_task_result,
    _task_output_dir,
    _workbench_run_can_continue,
)

logger = logging.getLogger(__name__)

TRASH_RETENTION_SETTING = "trash_retention_days"
TRASH_QUOTA_SETTING = "trash_quota_bytes"
DEFAULT_TRASH_RETENTION_DAYS = 7
DEFAULT_TRASH_QUOTA_BYTES = 20 * 1024**3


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
