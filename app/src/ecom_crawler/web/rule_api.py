"""Rule version and site rule endpoints."""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query

from ..builds import ACTIVE_BUILD_STATES
from ..runtime.models import RuleVersion, SiteRule
from ..runtime.store import RuleVersionError, TaskStore
from ..runtime.trash import (
    move_rule_file_to_trash,
    restore_rule_file,
    trash_relative,
)
from .cleanup_views import (
    _finish_rule_cleanup,
    _normalize_batch_rule_versions,
    _resolve_rule_path,
    _rule_batch_cleanup_payload,
    _rule_cleanup_payload,
    _rule_cleanup_preview,
    _rule_version_runs_preview,
    _run_rule_version_run_cleanup,
    _trash_expires_at,
    _trash_settings,
)
from .feedback_views import _feedback_payload
from .schemas import (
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
    SiteRuleResponse,
)
from .workbench_views import _rule_source_payload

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


def register_rule_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    root: Path,
    rules: Path | None,
    rule_error: Callable[[Exception], HTTPException],
    rule_version_payload: Callable[..., Any],
    ensure_site_rule: Callable[[str], SiteRule | None],
    site_busy: Callable[[str], dict[str, str] | None],
    site_rule_payload: Callable[[str], SiteRuleResponse],
    require_file_hash: Callable[[RuleVersion], str | None],
    activation_validation_error: Callable[..., Any],
) -> Callable[[str, str, RuleCleanupRequest], RuleCleanupResult]:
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

    return purge_rule_version
