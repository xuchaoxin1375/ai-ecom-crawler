"""Cleanup and trash endpoints: previews, cleanup, delete, restore and purge."""

from __future__ import annotations

import logging
import os
import shutil
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException

from ..builds import ACTIVE_BUILD_STATES
from ..runtime.cleanup import (
    COMPONENTS,
    RUN_FILE_COMPONENTS,
    remove_task_components,
    remove_task_files,
)
from ..runtime.models import Task, utc_now
from ..runtime.store import (
    CleanupError,
    TaskNotFoundError,
    TaskStore,
    TrashConflictError,
    TrashError,
)
from ..runtime.trash import (
    move_rule_file_to_trash,
    move_run_dirs_to_trash,
    restore_rule_file,
    restore_run_dirs_from_trash,
    trash_relative,
)
from .cleanup_views import (
    TRASH_QUOTA_SETTING,
    TRASH_RETENTION_SETTING,
    _bulk_cleanup_preview,
    _bulk_cleanup_validate,
    _cleanup_audit_components,
    _enrich_cleanup_preview,
    _purge_expired_trash,
    _purge_trash_item,
    _rule_cleanup_preview,
    _trash_expires_at,
    _trash_public,
    _trash_settings,
    _with_cleanup_stats,
)
from .schemas import (
    RuleCleanupRequest,
    RuleCleanupResult,
    TrashEmptyRequest,
    TrashSettingsRequest,
    WorkbenchCleanupRequest,
)
from .task_views import _task_output_dir

logger = logging.getLogger(__name__)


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


def register_cleanup_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    root: Path,
    rules: Path | None,
    require_task: Callable[[str], Task],
    purge_rule_version: Callable[[str, str, RuleCleanupRequest], RuleCleanupResult],
) -> None:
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
