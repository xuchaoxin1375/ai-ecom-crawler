"""Feedback endpoints: create, list, triage, bundle, repair, rerun and resolve."""

import json
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Any

from fastapi import FastAPI, HTTPException, Query, Response

from ..builds import BuildError, BuildManager
from ..execution import build_task, new_web_task_id
from ..runtime.models import QualityFeedback, SiteRule, Task, WorkbenchTaskDef, utc_now
from ..runtime.rule import RuleError, load_rule
from ..runtime.store import (
    FeedbackNotFoundError,
    FeedbackRequestConflictError,
    FeedbackTransitionError,
    RequestConflictError,
    TaskStore,
)
from ..runtime.target import (
    resolve_effective_target,
    target_entry,
    target_entry_mode,
    target_mismatch_message,
    target_rule_mismatches,
)
from .feedback_views import (
    _feedback_bundle,
    _feedback_payload,
    _feedback_payloads,
    _feedback_target,
    _rule_sha256,
    _valid_http_url,
)
from .schemas import (
    FeedbackBundleRequest,
    FeedbackBundleResponse,
    FeedbackCreateRequest,
    FeedbackCreateResponse,
    FeedbackListResponse,
    FeedbackRecord,
    FeedbackRepairRequest,
    FeedbackRerunRequest,
    FeedbackResolveRequest,
    FeedbackTriageRequest,
    FeedbackTriageResponse,
)
from .task_views import _summary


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


_RERUN_SCOPE_KEYS = (
    "seed_urls",
    "discover",
    "run_scope",
    "sample_url",
    "sample_baseline_task_id",
    "targeted_retry",
)


def _copy_rerun_scope(task: Task, source: Task) -> None:
    """Keep targeted/sample run markers when a feedback rerun is created."""
    source_input = source.input if isinstance(source.input, dict) else {}
    for key in _RERUN_SCOPE_KEYS:
        value = source_input.get(key)
        if value is None:
            continue
        if key == "seed_urls" and isinstance(value, list):
            task.input[key] = list(value)
        else:
            task.input[key] = value


def _resolved_rerun_rule(
    store: TaskStore,
    rules: Path,
    *,
    feedback: QualityFeedback,
    definition: WorkbenchTaskDef | None,
    ensure_site_rule: Callable[[str], SiteRule | None],
) -> tuple[str, str, Path, str, str | None]:
    """Resolve the rule snapshot a feedback rerun must use.

    Returns ``(rule_id, rule_version, absolute_path, sha256, package_sha256)``.
    Task-owned feedback uses the task's current rule; only legacy feedback
    without a workbench task falls back to ``site_rules``.
    """
    if definition is not None:
        if not definition.rule_version or not definition.rule_path:
            raise _error(
                "TASK_RULE_MISSING",
                "任务还没有当前规则；请先完成接入或激活候选",
                409,
            )
        active_version = store.get_rule_version(
            definition.rule_id, definition.rule_version
        )
        if active_version is None or active_version.status not in {
            "active",
            "superseded",
        }:
            raise _error(
                "RULE_NOT_ACTIVE",
                f"任务当前规则不可用：{definition.rule_id}@{definition.rule_version}",
                409,
            )
        rule_path = (rules / active_version.path).resolve()
        if not rule_path.is_relative_to(rules.resolve()) or not rule_path.is_file():
            raise _error("RULE_HASH_MISMATCH", "任务当前规则文件缺失", 409)
        if _rule_sha256(rules, active_version.path) != active_version.sha256:
            raise _error(
                "RULE_HASH_MISMATCH", "任务当前规则文件哈希与账本不一致", 409
            )
        return (
            active_version.rule_id,
            active_version.rule_version,
            rule_path,
            active_version.sha256,
            active_version.package_sha256,
        )
    active = ensure_site_rule(feedback.site_key or "")
    if active is None:
        raise _error("RULE_NOT_ACTIVE", "site has no active rule", 409)
    if active.retired_at:
        raise _error(
            "SITE_RULE_RETIRED",
            f"站点规则已停用：{active.rule_id}@{active.rule_version}",
            409,
        )
    rule_path = rules / active.path
    if not rule_path.is_file():
        raise _error("RULE_HASH_MISMATCH", "active rule file is missing", 409)
    active_version = store.get_rule_version(active.rule_id, active.rule_version)
    return (
        active.rule_id,
        active.rule_version,
        rule_path,
        active.sha256,
        active_version.package_sha256 if active_version is not None else None,
    )


def register_feedback_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    root: Path,
    rules: Path | None,
    build_manager: BuildManager | None,
    builds_disabled: bool,
    ensure_site_rule: Callable[[str], SiteRule | None],
    site_busy: Callable[[str], dict[str, str] | None],
    require_task: Callable[[str], Task],
    _proxy_gate: Callable[[str | None], None],
) -> None:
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
        definition = (
            store.get_workbench_task_def(node_id) if node_id is not None else None
        )
        if node_id is not None and (
            definition is None or definition.site_key != feedback.site_key
        ):
            node_id = None
            definition = None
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
        source = store.get_task(feedback.task_id)
        if definition is not None:
            target_effective = resolve_effective_target(
                country=definition.country,
                language=definition.language,
                market=definition.market,
            )
        elif source is not None:
            source_input = source.input if isinstance(source.input, dict) else {}
            target_effective = resolve_effective_target(
                country=source_input.get("country"),
                language=source_input.get("locale") or source_input.get("language"),
                market=source.market,
            )
        else:
            target_effective = resolve_effective_target()
        try:
            target = _feedback_target(store, feedback)
        except ValueError as exc:
            raise _error("INVALID_STATE", str(exc), 409) from exc
        try:
            (
                rule_id,
                rule_version,
                rule_path,
                rule_sha256,
                rule_package_sha256,
            ) = _resolved_rerun_rule(
                store,
                rules,
                feedback=feedback,
                definition=definition,
                ensure_site_rule=ensure_site_rule,
            )
            rule_package = load_rule(rule_path)
        except RuleError as exc:
            raise _error("INVALID_RULE", str(exc), 409) from exc
        mismatches = target_rule_mismatches(target_effective, rule_package.site)
        if mismatches:
            first = mismatches[0]
            raise _error(
                str(first.get("code") or "SITE_MARKET_MISMATCH"),
                target_mismatch_message(first),
                409,
                {"mismatches": mismatches},
            )
        snapshot_market = (
            target_effective.market
            or str(rule_package.site.get("market") or "").strip()
            or None
        )
        snapshot_locale = (
            target_effective.locale
            or str(rule_package.site.get("locale") or "").strip()
            or None
        )
        request_json = json.dumps(
            {
                "feedback_id": feedback_id,
                "feedback_ids": [item.feedback_id for item in linked_feedbacks],
                "market": snapshot_market,
                "locale": snapshot_locale,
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
        busy = site_busy(feedback.site_key)
        if busy:
            raise _error("SITE_BUSY", "site has active work", 409, busy)
        task_id = new_web_task_id(target.domain)
        limits = payload.limits.model_dump()
        if target.collection_mode and source is not None:
            limits = {key: source.limits.get(key, value) for key, value in limits.items()}
            if (
                target_entry_mode(
                    rule_package, target_entry(target.input_value)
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
            browser_assist=(
                definition.browser_assist if definition is not None else None
            ),
            market=snapshot_market,
            locale=snapshot_locale,
        )
        if task.plan_id != rule_id or task.plan_version != rule_version:
            raise _error(
                "RULE_VERSION_MISMATCH",
                "规则文件为 "
                f"{task.plan_id}@{task.plan_version}，"
                f"本次复跑绑定 {rule_id}@{rule_version}",
                409,
            )
        task.market = snapshot_market or task.market
        if snapshot_locale:
            task.input["locale"] = snapshot_locale
        if definition is not None:
            task.site_key = definition.site_key
            task.domain_key = definition.domain
            task.input["workbench_node_id"] = node_id
            mode = definition.collection_mode or (
                source.input.get("collection_mode") if source is not None else None
            )
            if mode:
                task.input["collection_mode"] = mode
        else:
            task.site_key = feedback.site_key
            if source is not None:
                task.domain_key = source.domain_key
                if mode := source.input.get("collection_mode"):
                    task.input["collection_mode"] = mode
                if entry := source.input.get("target_entry"):
                    task.input["target_entry"] = entry
        task.rule_sha256 = rule_sha256
        task.rule_package_sha256 = (
            rule_package_sha256 or task.rule_package_sha256
        )
        task.input["feedback_id"] = feedback_id
        task.input["feedback_ids"] = rerun_ids
        if source is not None:
            _copy_rerun_scope(task, source)
        task.state = "QUEUED"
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
