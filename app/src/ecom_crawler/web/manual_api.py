"""Manual collector settings, draft, sample and selector-check endpoints."""

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

from ..manual.sampling import SampleError
from ..manual.service import (
    ENABLED_SETTING_KEY as MANUAL_ENABLED_SETTING_KEY,
)
from ..manual.service import (
    ManualDraftLegacy,
    ManualDraftService,
    ManualNotFound,
    ManualPublishBlocked,
    ManualRevisionConflict,
    ManualRulesUnavailable,
    ManualTrialStale,
    ManualValidationError,
    issues_payload,
    manual_enabled,
)
from ..runtime.fetcher import DomainLimiter
from ..runtime.store import RuleVersionError, TaskStore
from .proxy_api import fallback_proxy
from .schemas import (
    ManualDraftCreateRequest,
    ManualDraftUpdateRequest,
    ManualPublishRequest,
    ManualSampleCreateRequest,
    ManualSelectorCheckRequest,
    ManualSettingsRequest,
    ManualTrialCreateRequest,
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


# Manual collector routes (SPEC-127B). The whole surface is gated by the
# manual_collector_enabled setting (default off -> 404), so enabling it never
# changes existing product flows.
def register_manual_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    rules: Path | None,
    read_only: bool,
    per_domain_rps: float = 1.0,
) -> ManualDraftService:
    service = ManualDraftService(
        store,
        rules,
        default_proxy=fallback_proxy(getattr(app.state, "proxy", None)) or None,
        limiter=DomainLimiter(per_domain_rps),
    )

    def _manual_service() -> ManualDraftService:
        return service

    def _require_manual_enabled() -> None:
        if not manual_enabled(store):
            raise _error("MANUAL_DISABLED", "通用人工采集未启用", 404)

    def _require_manual_writable() -> None:
        _require_manual_enabled()
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)

    def _sample_error(exc: SampleError) -> HTTPException:
        return _error(exc.code, exc.message, exc.status_code, exc.details)

    def _legacy_error(exc: ManualDraftLegacy) -> HTTPException:
        return _error(
            "LEGACY_DRAFT_READ_ONLY",
            "旧 manual-v0 草稿为只读，请新建草稿",
            409,
            {
                "schema_version": exc.schema_version,
                "action": "create_new_draft",
            },
        )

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
        node_id: str, payload: ManualDraftCreateRequest | None = None
    ) -> dict[str, Any]:
        _ = payload
        _require_manual_writable()
        try:
            return _manual_service().create_draft(node_id)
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
        except ManualDraftLegacy as exc:
            raise _legacy_error(exc) from exc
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
        except ManualDraftLegacy as exc:
            raise _legacy_error(exc) from exc
        except ManualPublishBlocked as exc:
            raise _error(
                "PUBLISH_BLOCKED",
                str(exc),
                422,
                {
                    "issues": issues_payload(exc.issues),
                    "blockers": issues_payload(exc.blockers),
                    "warnings": issues_payload(exc.warnings),
                },
            ) from exc
        except ManualRulesUnavailable as exc:
            raise _error("RULES_DIR_UNAVAILABLE", str(exc), 409) from exc
        except RuleVersionError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc

    @app.get("/api/manual-drafts/{draft_id}/samples")
    def list_manual_samples(draft_id: str) -> dict[str, Any]:
        _require_manual_enabled()
        try:
            items = _manual_service().list_samples(draft_id)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        return {"items": items}

    @app.post("/api/manual-drafts/{draft_id}/samples", status_code=201)
    def create_manual_sample(
        draft_id: str, payload: ManualSampleCreateRequest | None = None
    ) -> dict[str, Any]:
        _require_manual_writable()
        request = payload or ManualSampleCreateRequest()
        try:
            return _manual_service().create_sample(
                draft_id, url=request.url, engine=request.engine
            )
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ManualDraftLegacy as exc:
            raise _legacy_error(exc) from exc
        except SampleError as exc:
            raise _sample_error(exc) from exc

    @app.get("/api/manual-drafts/{draft_id}/samples/{sample_id}")
    def get_manual_sample(draft_id: str, sample_id: str) -> dict[str, Any]:
        _require_manual_enabled()
        try:
            return _manual_service().get_sample(draft_id, sample_id)
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except SampleError as exc:
            raise _sample_error(exc) from exc

    @app.post("/api/manual-drafts/{draft_id}/selector-check")
    def check_manual_selector(
        draft_id: str, payload: ManualSelectorCheckRequest
    ) -> dict[str, Any]:
        # Read-only evaluation: allowed for read-only clients because it never
        # writes the ledger or sample files.
        _require_manual_enabled()
        try:
            return _manual_service().check_selector(
                draft_id,
                sample_id=payload.sample_id,
                scope=payload.scope,
                selector=payload.selector,
                selector_type=payload.selector_type,
                row_selector=payload.row_selector,
                attr=payload.attr,
            )
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ManualValidationError as exc:
            raise _error(
                "VALIDATION_ERROR",
                str(exc),
                422,
                {"issues": issues_payload(exc.issues)},
            ) from exc
        except SampleError as exc:
            raise _sample_error(exc) from exc

    @app.post("/api/manual-drafts/{draft_id}/trials", status_code=201)
    def create_manual_trial(
        draft_id: str, payload: ManualTrialCreateRequest
    ) -> dict[str, Any]:
        _require_manual_writable()
        try:
            return _manual_service().create_trial(
                draft_id,
                revision=payload.revision,
                sample_id=payload.sample_id,
                verify_advance=payload.verify_advance,
            )
        except ManualNotFound as exc:
            raise _error("NOT_FOUND", str(exc), 404) from exc
        except ManualDraftLegacy as exc:
            raise _legacy_error(exc) from exc
        except ManualTrialStale as exc:
            raise _error("TRIAL_STALE", str(exc), 409, exc.details) from exc
        except ManualValidationError as exc:
            raise _error(
                "VALIDATION_ERROR",
                str(exc),
                422,
                {"issues": issues_payload(exc.issues)},
            ) from exc
        except SampleError as exc:
            raise _sample_error(exc) from exc

    return service
