"""Workbench endpoints: tree, task definitions, runs, start and export."""

import hashlib
import json
import logging
import shutil
import uuid
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, replace
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from pydantic import Field

from ..builds import ACTIVE_BUILD_STATES, BuildError
from ..execution import build_task, new_web_task_id
from ..image_proxy import ImageProxyConfigError, validate_proxy_url
from ..manual.plan import compile_plan_yaml
from ..manual.schema import ManualSchemaError
from ..manual.trials import (
    ManualRulePackageError,
    manual_rule_schema_version,
    validate_manual_rule_package,
)
from ..model import ContractError
from ..runtime.manual_runner import build_manual_task
from ..runtime.models import (
    SAMPLE_COLLECTION_LIMITS,
    TERMINAL_TASK_STATES,
    BuildTarget,
    RuleVersion,
    Task,
    TaskRuleActivation,
    WorkbenchNode,
    WorkbenchTaskDef,
    is_legacy_sample_limits,
    utc_now,
)
from ..runtime.rule import RuleError, load_rule
from ..runtime.store import (
    RequestConflictError,
    RuleActivationConflictError,
    RuleVersionError,
    TaskTransitionError,
)
from ..runtime.target import (
    normalize_site,
    resolve_effective_target,
    target_entry,
    target_entry_mode,
    target_mismatch_message,
    target_rule_mismatches,
)
from ..workbench_run_config import resolve_workbench_run_config
from .proxy_api import fallback_proxy
from .schemas import (
    TaskDataClearRequest,
    TaskRuleActivateRequest,
    TaskRuleRestoreRequest,
    TaskRuleSwitchRequest,
    WorkbenchGroupCreateRequest,
    WorkbenchNodeMoveRequest,
    WorkbenchNodeRenameRequest,
    WorkbenchRecentDismissRequest,
    WorkbenchRunAttachRequest,
    WorkbenchRunConfigUpdate,
    WorkbenchStartRequest,
    WorkbenchTaskCloneRequest,
    WorkbenchTaskCreateRequest,
    WorkbenchTaskUpdateRequest,
)
from .task_views import (
    LIMIT_KEYS,
    _load_result,
    _rule_entries,
    _summary,
    _task_output_dir,
    _workbench_run_can_continue,
)
from .tasks_api import task_export_response
from .workbench_views import (
    _clone_default_name,
    _clone_rule_names,
    _clone_rule_source,
    _clone_task_snapshot,
    _copy_clone_output,
    _copy_rule_for_task,
    _directory_stats,
    _empty_rule_template,
    _is_sample_task,
    _rule_requires_headful,
    _rule_source_payload,
    _task_data_payload,
    _with_sample_defaults,
    _workbench_clone_preview,
    _workbench_definition_payload,
    _workbench_host_key,
    _workbench_path,
    _workbench_progress_payload,
    _workbench_recent_payload,
    _workbench_run_config_payload,
    _workbench_run_kind,
    _workbench_start_preview_payload,
    _workbench_state_payload,
    _workbench_task_detail_payload,
    _workbench_task_run_payload,
    _workbench_terminal_runs,
    _workbench_tree_payload,
    _workbench_url_lock_reason,
    _write_clone_rule,
)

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


def register_workbench_routes(
    app: FastAPI,
    *,
    proxy: str | None,
    per_domain_rps: float,
    builds_disabled: bool,
    activation_validation_error: Callable[..., Any],
    manual_activation_validation: (
        Callable[[str, RuleVersion], tuple[bool, tuple[str, str] | None]] | None
    ) = None,
    build_summary: Callable[[str | None], dict[str, Any] | None],
    require_file_hash: Callable[[RuleVersion], str | None],
    require_task: Callable[[str], Task],
    task_rule_payload: Callable[[WorkbenchTaskDef], dict[str, Any]],
    _proxy_gate: Callable[[str | None], None],
) -> None:
    store = app.state.store
    root = app.state.out_root
    rules = app.state.rules_dir
    build_manager = app.state.build_manager

    def raise_rule_target_mismatch(
        definition: WorkbenchTaskDef,
        version: RuleVersion,
        *,
        details: dict[str, Any] | None = None,
    ) -> None:
        if rules is None:
            return
        rule_path = (rules / version.path).resolve()
        if not rule_path.is_relative_to(rules.resolve()) or not rule_path.is_file():
            return
        try:
            package = load_rule(rule_path)
        except (OSError, RuleError, ContractError):
            return
        effective = resolve_effective_target(
            country=definition.country,
            language=definition.language,
            market=definition.market,
        )
        mismatches = target_rule_mismatches(effective, package.site)
        if not mismatches:
            return
        first = mismatches[0]
        raise _error(
            str(first.get("code") or "SITE_MARKET_MISMATCH"),
            target_mismatch_message(first),
            409,
            {
                "rule_version": version.rule_version,
                **(details or {}),
                "mismatches": mismatches,
            },
        )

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
        gate_error: tuple[str, str] | None = None
        manual_handled = False
        if manual_activation_validation is not None:
            manual_handled, gate_error = manual_activation_validation(
                node_id, target
            )
        if not manual_handled:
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
        raise_rule_target_mismatch(
            definition,
            target,
            details={"build_id": target.source_build_id},
        )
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
                feedback_id=payload.feedback_id,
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
        raise_rule_target_mismatch(definition, target)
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
                fallback_proxy=fallback_proxy(proxy),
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
        raw_rule = rule_path.read_bytes()
        if manual_rule_schema_version(raw_rule) == "manual-v1":
            if payload is not None and (
                (payload.sample_url or "").strip() or payload.seed_urls
            ):
                raise _error(
                    "INVALID_START_REQUEST",
                    "通用采集任务从任务入口运行，不支持 sample_url 或 seed_urls",
                    400,
                )
            try:
                plan = compile_plan_yaml(
                    raw_rule.decode("utf-8"), for_publish=True
                )
            except (UnicodeDecodeError, ManualSchemaError) as exc:
                raise _error(
                    "INVALID_RULE", f"manual rule file is invalid: {exc}", 409
                ) from exc
            if plan.rule_id != definition.rule_id:
                raise _error(
                    "RULE_VERSION_MISMATCH",
                    "规则文件为 "
                    f"{plan.rule_id}@manual-v1，"
                    f"本次运行绑定 {definition.rule_id}@{selected_version}",
                    409,
                )
            actual_sha256 = hashlib.sha256(raw_rule).hexdigest()
            if selected_record is not None and actual_sha256 != selected_record.sha256:
                raise _error(
                    "RULE_HASH_MISMATCH",
                    f"规则文件哈希与账本不一致：{definition.rule_id}@"
                    f"{selected_version}",
                    409,
                )
            try:
                validate_manual_rule_package(
                    raw_rule,
                    expected_sha256=(
                        selected_record.sha256
                        if selected_record is not None
                        else actual_sha256
                    ),
                    expected_package_sha256=(
                        selected_record.package_sha256
                        if selected_record is not None
                        else None
                    ),
                )
            except ManualRulePackageError as exc:
                raise _error("RULE_HASH_MISMATCH", str(exc), 409) from exc
            preview = _workbench_start_preview_payload(
                store,
                node_id,
                rules_dir=rules,
                rule_version=requested_version,
                proxy_monitor=app.state.proxy_monitor,
                fallback_proxy=fallback_proxy(proxy),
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
            effective_definition = replace(definition, collection_mode="formal")
            run_config = resolve_workbench_run_config(store, effective_definition)
            effective_limits = run_config.limits
            rate_policy = run_config.rate_policy
            max_attempts = run_config.max_attempts
            _proxy_gate(definition.proxy)
            effective_target = resolve_effective_target(
                country=definition.country,
                language=definition.language,
                market=definition.market,
            )
            snapshot_market = (
                effective_target.market
                or str(definition.market or "").strip()
                or None
            )
            snapshot_locale = (
                effective_target.locale
                or str(definition.language or "").strip()
                or None
            )
            task = build_manual_task(
                rule_path=rule_path,
                rule_version=str(selected_version or definition.rule_version),
                task_id=new_web_task_id(definition.domain),
                plan=plan,
                entry_url=definition.input_url,
                max_urls=effective_limits["max_urls"],
                max_products=effective_limits["max_products"],
                max_seconds=effective_limits["max_seconds"],
                max_attempts=int(max_attempts),
                proxy=definition.proxy,
                concurrency=rate_policy.get("concurrency"),
                delay_ms=rate_policy.get("delay_ms"),
                retry_backoff_ms=rate_policy.get("backoff_ms"),
                rate_policy=rate_policy,
                browser_assist=run_config.browser_assist,
                market=snapshot_market,
                locale=snapshot_locale,
                site_key=definition.site_key,
                domain_key=definition.domain,
                collection_mode="formal",
                rule_bytes=raw_rule,
            )
            task.market = snapshot_market or task.market
            task.input["workbench_node_id"] = node_id
            if requested_version and not is_current_rule:
                task.input["rule_version_override"] = selected_version
                task.input["rule_version_override_reason"] = "historical_rule_run"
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
                    "market": snapshot_market,
                    "locale": snapshot_locale,
                    "limits": effective_limits,
                    "rate_policy": rate_policy,
                    "browser_assist": bool(run_config.browser_assist),
                    "task_type": "manual",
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
        effective_target = resolve_effective_target(
            country=definition.country,
            language=definition.language,
            market=definition.market,
        )
        mismatches = target_rule_mismatches(effective_target, package.site)
        if mismatches:
            first = mismatches[0]
            raise _error(
                str(first.get("code") or "SITE_MARKET_MISMATCH"),
                target_mismatch_message(first),
                409,
                {"mismatches": mismatches},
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
            fallback_proxy=fallback_proxy(proxy),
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
        run_config = resolve_workbench_run_config(
            store,
            definition,
            sample_entry=sample_entry,
            seed_entries=seed_entries,
        )
        effective_limits = run_config.limits
        rate_policy = run_config.rate_policy
        max_attempts = run_config.max_attempts
        _proxy_gate(definition.proxy)
        snapshot_market = (
            effective_target.market
            or str(package.site.get("market") or "").strip()
            or None
        )
        snapshot_locale = (
            effective_target.locale
            or str(package.site.get("locale") or "").strip()
            or None
        )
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
                max_navigation=run_config.max_navigation,
                browser_assist=run_config.browser_assist,
                market=snapshot_market,
                locale=snapshot_locale,
            )
        except (RuleError, ContractError) as exc:
            raise _error("INVALID_RULE", str(exc), 400) from exc
        task.site_key = definition.site_key
        task.domain_key = definition.domain
        task.market = snapshot_market or task.market
        if snapshot_locale:
            task.input["locale"] = snapshot_locale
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
                "market": snapshot_market,
                "locale": snapshot_locale,
                "limits": effective_limits,
                "rate_policy": rate_policy,
                "browser_assist": bool(run_config.browser_assist),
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

        active_sha, _ = store.workbench_rule_facts(node_id).get(
            node_id, (None, False)
        )
        tasks = [
            task
            for task_id in sorted(mapped)
            if (task := store.get_task(task_id)) is not None
        ]
        data_payload = _task_data_payload(definition, tasks, active_sha=active_sha)
        validity = data_payload.get("validity")
        export_run_id = data_payload.get("export_run_id")
        if validity in {"CURRENT", "PARTIAL"} and export_run_id:
            data_task = next(
                (task for task in tasks if task.task_id == export_run_id), None
            )
            if data_task is not None:
                selection = (
                    "current_data"
                    if validity == "CURRENT"
                    else "current_partial_data"
                )
                return data_task, selection

        details = {
            "node_id": node_id,
            "validity": validity,
            "export_run_id": export_run_id,
            "stale_export_run_id": data_payload.get("stale_export_run_id"),
        }
        if validity == "STALE_RULE":
            message = (
                "task data is STALE_RULE; default export is disabled, "
                "export an explicit run_id"
            )
        else:
            message = (
                f"task has no exportable current data (validity={validity}); "
                "export an explicit run_id from the data tab"
            )
        raise _error("TASK_EXPORT_NOT_READY", message, 409, details)

    @app.get("/api/workbench/tasks/{node_id}/export")
    def export_workbench_task(
        node_id: str,
        run_id: str | None = None,
        partial: bool = False,
    ) -> Response:
        task, selection = _workbench_task_export_run(node_id, run_id, partial)
        node = store.get_workbench_node(node_id)
        return task_export_response(
            store,
            root,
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
