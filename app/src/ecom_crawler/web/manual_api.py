"""Manual collector settings and draft endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException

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
from ..runtime.store import RuleVersionError, TaskStore
from .schemas import (
    ManualDraftCreateRequest,
    ManualDraftUpdateRequest,
    ManualPublishRequest,
    ManualSettingsRequest,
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


# Manual collector drafts (SPEC-127 T-02). The whole surface is gated by
# the manual_collector_enabled setting (default off -> 404), so enabling
# it never changes existing product flows.
def register_manual_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    rules: Path | None,
    read_only: bool,
) -> None:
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
