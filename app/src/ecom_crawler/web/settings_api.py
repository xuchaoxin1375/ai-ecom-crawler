"""System collection, image proxy, preview and build trace settings endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from ..build_trace_settings import (
    BUILD_TRACE_SETTINGS_SETTING,
    BuildTraceSettingsError,
    dump_build_trace_settings,
    load_build_trace_settings,
    validate_build_trace_settings,
)
from ..collection_policy import (
    COLLECTION_POLICY_SETTING,
    CollectionPolicyError,
    default_rate_overrides,
    dump_collection_policy,
    formal_collection_limits,
    load_collection_policy,
    validate_collection_policy,
)
from ..image_proxy import (
    IMAGE_PROXY_SETTING,
    ImageProxyConfigError,
    dump_image_proxy,
    load_image_proxy,
    validate_image_proxy,
)
from ..preview_settings import (
    PREVIEW_SETTINGS_SETTING,
    PreviewSettingsError,
    dump_preview_settings,
    load_preview_settings,
    validate_preview_settings,
)
from ..rate_policy import load_policies
from ..runtime.store import TaskStore
from .schemas import (
    BuildTraceSettingsRequest,
    CollectionPolicyRequest,
    ImageProxyRequest,
    PreviewSettingsRequest,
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


def register_settings_routes(
    app: FastAPI,
    *,
    store: TaskStore,
    proxy: str | None,
    read_only: bool,
    collection_policy_lock: Any,
    image_proxy_lock: Any,
    preview_settings_lock: Any,
    build_trace_settings_lock: Any,
) -> None:
    def _image_proxy_payload() -> dict[str, Any]:
        setting = load_image_proxy(store)
        return {
            **setting,
            "service_proxy_configured": bool(proxy),
        }

    def _collection_policy_payload() -> dict[str, Any]:
        policy = load_collection_policy(store)
        return {
            "policy": policy,
            "formal_limits": formal_collection_limits(policy),
            "default_rate": default_rate_overrides(policy),
            "site_policies": [
                {"domain": domain, **fields}
                for domain, fields in sorted(load_policies(store).items())
            ],
        }

    @app.get("/api/system/collection-policy")
    def get_collection_policy() -> dict[str, Any]:
        return _collection_policy_payload()

    @app.put("/api/system/collection-policy")
    def put_collection_policy(payload: CollectionPolicyRequest) -> dict[str, Any]:
        try:
            policy = validate_collection_policy(payload.model_dump())
        except CollectionPolicyError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with collection_policy_lock:
            store.set_setting(
                COLLECTION_POLICY_SETTING,
                dump_collection_policy(policy),
            )
        return _collection_policy_payload()

    @app.get("/api/system/image-proxy")
    def get_image_proxy() -> dict[str, Any]:
        return _image_proxy_payload()

    @app.put("/api/system/image-proxy")
    def put_image_proxy(payload: ImageProxyRequest) -> dict[str, Any]:
        try:
            setting = validate_image_proxy(payload.model_dump())
        except ImageProxyConfigError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with image_proxy_lock:
            store.set_setting(IMAGE_PROXY_SETTING, dump_image_proxy(setting))
        return _image_proxy_payload()

    @app.get("/api/system/preview-settings")
    def get_preview_settings() -> dict[str, Any]:
        return load_preview_settings(store)

    @app.put("/api/system/preview-settings")
    def put_preview_settings(payload: PreviewSettingsRequest) -> dict[str, Any]:
        try:
            setting = validate_preview_settings(payload.model_dump())
        except PreviewSettingsError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with preview_settings_lock:
            store.set_setting(
                PREVIEW_SETTINGS_SETTING,
                dump_preview_settings(setting),
            )
        return load_preview_settings(store)

    @app.get("/api/system/build-trace-settings")
    def get_build_trace_settings() -> dict[str, Any]:
        return load_build_trace_settings(store)

    @app.put("/api/system/build-trace-settings")
    def put_build_trace_settings(payload: BuildTraceSettingsRequest) -> dict[str, Any]:
        if read_only:
            raise _error("READ_ONLY", "read-only mode rejects write operations", 403)
        try:
            setting = validate_build_trace_settings(payload.model_dump())
        except BuildTraceSettingsError as exc:
            raise _error("VALIDATION_ERROR", str(exc), 422) from exc
        with build_trace_settings_lock:
            store.set_setting(
                BUILD_TRACE_SETTINGS_SETTING,
                dump_build_trace_settings(setting),
            )
        return load_build_trace_settings(store)
