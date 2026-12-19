"""Preferences export, validation and import endpoints."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response
from pydantic import ValidationError

from .. import __version__
from ..builds import BuildManager
from ..preferences import (
    DEFAULT_EXPORT_SECTIONS,
    MAX_PREFERENCES_BYTES,
    PORTABLE_SECTIONS,
    PreferencesError,
    PreferencesValidationError,
    export_bundle,
    import_preferences,
    validate_bundle,
)
from ..runtime.store import TaskStore
from .schemas import PreferencesRequest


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


PREFERENCES_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": PreferencesRequest.model_json_schema(),
            }
        },
    }
}


async def _read_limited_json(request: Request, max_bytes: int) -> Any:
    length_header = request.headers.get("content-length")
    if length_header:
        try:
            declared = int(length_header)
        except ValueError as exc:
            raise _error("INVALID_CONTENT_LENGTH", "Content-Length 无效", 400) from exc
        if declared > max_bytes:
            raise _error("PAYLOAD_TOO_LARGE", "偏好文件超过大小限制", 413)
    body = await request.body()
    if len(body) > max_bytes:
        raise _error("PAYLOAD_TOO_LARGE", "偏好文件超过大小限制", 413)
    if not body:
        raise _error("INVALID_JSON", "请求体不能为空", 400)
    try:
        return json.loads(body)
    except (TypeError, ValueError) as exc:
        raise _error("INVALID_JSON", "请求体不是有效 JSON", 400) from exc


def register_preferences_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    build_manager: BuildManager | None,
    builds_disabled: bool,
    read_only: bool,
    collection_policy_lock: Any,
    image_proxy_lock: Any,
    preview_settings_lock: Any,
) -> None:
    def _preferences_model_available() -> bool:
        return build_manager is not None and not builds_disabled

    @app.get("/api/system/preferences")
    def get_preferences() -> dict[str, Any]:
        bundle, warnings = export_bundle(
            store,
            build_manager,
            PORTABLE_SECTIONS,
            app_version=__version__,
            strict=False,
        )
        return {
            "bundle": bundle,
            "warnings": [item.as_dict() for item in warnings],
            "model_available": _preferences_model_available(),
        }

    @app.get("/api/system/preferences/export")
    def export_preferences(include: str | None = None) -> Response:
        if include is None:
            sections = list(DEFAULT_EXPORT_SECTIONS)
        else:
            sections = [
                item.strip() for item in include.split(",") if item.strip()
            ]
        try:
            bundle, _ = export_bundle(
                store,
                build_manager,
                sections,
                app_version=__version__,
                strict=True,
            )
        except PreferencesError as exc:
            raise _error("PREFERENCES_UNAVAILABLE", str(exc), 409) from exc
        filename = (
            "ai-ecom-crawler-preferences-"
            f"{datetime.now(UTC).strftime('%Y%m%d-%H%M%SZ')}.json"
        )
        return Response(
            content=json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                "Cache-Control": "no-store",
            },
        )

    async def _preferences_request(request: Request) -> PreferencesRequest:
        raw = await _read_limited_json(request, MAX_PREFERENCES_BYTES)
        try:
            return PreferencesRequest.model_validate(raw)
        except ValidationError as exc:
            raise _error(
                "VALIDATION_ERROR",
                "偏好请求格式无效",
                422,
                {"errors": exc.errors(include_url=False)},
            ) from exc

    @app.post(
        "/api/system/preferences/validate",
        openapi_extra=PREFERENCES_OPENAPI_EXTRA,
    )
    async def validate_preferences(request: Request) -> dict[str, Any]:
        payload = await _preferences_request(request)
        result = validate_bundle(
            payload.bundle,
            payload.sections,
            build_manager=build_manager,
            model_available=_preferences_model_available(),
        )
        return result.as_dict()

    @app.post(
        "/api/system/preferences/import",
        openapi_extra=PREFERENCES_OPENAPI_EXTRA,
    )
    async def import_system_preferences(request: Request) -> dict[str, Any]:
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)
        payload = await _preferences_request(request)
        try:
            with (
                collection_policy_lock,
                image_proxy_lock,
                preview_settings_lock,
            ):
                result = import_preferences(
                    store,
                    build_manager,
                    payload.bundle,
                    payload.sections,
                    app_version=__version__,
                    model_available=_preferences_model_available(),
                )
        except PreferencesValidationError as exc:
            validation = exc.validation
            raise _error(
                "PREFERENCES_INVALID",
                "配置校验失败",
                422,
                {
                    "errors": [item.as_dict() for item in validation.errors],
                    "warnings": [item.as_dict() for item in validation.warnings],
                },
            ) from exc
        except PreferencesError as exc:
            raise _error("PREFERENCES_INVALID", str(exc), 422) from exc
        return {
            "applied": result.applied,
            "warnings": [item.as_dict() for item in result.warnings],
            "backup": str(result.backup),
            "settings": result.settings,
        }
