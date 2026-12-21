"""Build workflow endpoints: list, lifecycle, events and model settings."""

import asyncio
import hashlib
import json
import os
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse

from ..build_models import ModelPoolError, discover_models, known_models
from ..builds import (
    ACTIVE_BUILD_STATES,
    MARKET_CURRENCY,
    TERMINAL_BUILD_STATES,
    BuildError,
    BuildManager,
)
from ..harness.adapter import HarnessStateError
from ..harness.trace import sanitize_visible_text
from ..proxy.models import ProxyError
from ..runtime.models import (
    BuildContinuation,
    BuildRecord,
)
from ..runtime.store import (
    BuildContinuationConflictError,
    BuildDeleteError,
    TaskStore,
)
from .proxy_api import proxy_gate, proxy_gate_error
from .schemas import (
    BuildContinueRequest,
    BuildDeletePreviewRequest,
    BuildDeleteRequest,
    BuildDependencyRequest,
    BuildInterjectRequest,
    BuildModelCheckRequest,
    BuildModelPoolRequest,
    BuildPermissionRequest,
    BuildRebuildRequest,
    BuildRepairCandidateRequest,
    BuildRewriteRequest,
    BulkBuildControlRequest,
    OnboardingBudgetRequest,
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


def build_failure(exc: Exception) -> HTTPException:
    if isinstance(exc, KeyError):
        return _error("NOT_FOUND", str(exc), 404)
    return _error("BUILD_CONFLICT", str(exc), 409)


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


def register_build_routes(
    app: FastAPI,
    *,
    builds_disabled: bool,
    require_build: Callable[[str], dict[str, Any]],
    sse: Callable[[str, Any, int | None], str],
) -> None:
    store = app.state.store
    root = app.state.out_root
    rules = app.state.rules_dir
    build_manager = app.state.build_manager
    read_only = app.state.read_only

    def _proxy_gate(explicit: str | None) -> None:
        proxy_gate(app, explicit, app.state.proxy)

    def _proxy_gate_error(explicit: str | None) -> ProxyError | None:
        return proxy_gate_error(app, explicit, app.state.proxy)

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
        linked_feedback_ids = list(record.feedback_ids or [])
        if record.feedback_id and record.feedback_id not in linked_feedback_ids:
            linked_feedback_ids.insert(0, record.feedback_id)
        repairable_feedback = []
        for feedback_id in linked_feedback_ids:
            feedback = store.get_feedback(feedback_id)
            if (
                feedback is not None
                and feedback.status == "TRIAGED"
                and feedback.site_key == record.site_key
            ):
                repairable_feedback.append(feedback)
        for feedback in repairable_feedback:
            store.update_feedback(feedback.feedback_id, status="REPAIRING")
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
                feedback_id=(
                    repairable_feedback[0].feedback_id
                    if repairable_feedback
                    else None
                ),
                feedback_ids=[item.feedback_id for item in repairable_feedback],
            )
        except BuildError as exc:
            for feedback in repairable_feedback:
                store.update_feedback(feedback.feedback_id, status="TRIAGED")
            raise _error("BUILD_CONFLICT", str(exc), 409) from exc
        except Exception:
            for feedback in repairable_feedback:
                store.update_feedback(feedback.feedback_id, status="TRIAGED")
            raise
        for feedback in repairable_feedback:
            store.update_feedback(
                feedback.feedback_id, repair_build_id=continued.build_id
            )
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
                    yield sse("error", {"message": "build disappeared"})
                    break
                fingerprint = hashlib.sha256(
                    json.dumps(
                        payload, ensure_ascii=False, sort_keys=True
                    ).encode("utf-8")
                ).hexdigest()
                if fingerprint != last_fingerprint:
                    event = "snapshot" if not last_fingerprint else "timeline"
                    last_fingerprint = fingerprint
                    yield sse(event, payload)
                record = store.get_build(build_id)
                if record is None:
                    break
                if record.state in {"FINISHED", "CANCELLED"}:
                    yield sse("end", {"state": record.state})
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
