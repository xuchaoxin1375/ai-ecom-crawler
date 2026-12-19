"""Subscription account and OpenCode bridge endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query

from ..subscriptions import SubscriptionError, SubscriptionMonitor
from .schemas import (
    SubscriptionAccountCreateRequest,
    SubscriptionAccountUpdateRequest,
    SubscriptionModelCheckRequest,
    SubscriptionOpenCodeApplyRequest,
    SubscriptionOpenCodeImportRequest,
    SubscriptionRefreshRequest,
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


def _subscription_http_error(exc: SubscriptionError) -> HTTPException:
    status = {
        "invalid_provider": 422,
        "invalid_label": 422,
        "invalid_key": 422,
        "invalid_variant": 422,
        "model_unsupported": 422,
        "model_disabled": 409,
        "forbidden": 422,
        "rate_limited": 429,
        "probe_busy": 409,
        "not_found": 404,
        "read_only": 403,
        "config_invalid": 500,
        "opencode_unavailable": 503,
        "opencode_auth": 502,
        "opencode_invalid_response": 502,
        "opencode_error": 502,
        "opencode_not_found": 404,
        "opencode_not_linked": 409,
        "opencode_link_stale": 409,
    }.get(exc.kind, 502)
    details: dict[str, Any] = {}
    if exc.retry_after is not None:
        details["retry_after"] = exc.retry_after
    return _error(exc.kind.upper(), exc.message, status, details)


def register_subscription_routes(app: FastAPI) -> None:
    def subscription_monitor() -> SubscriptionMonitor:
        return app.state.subscription_monitor

    @app.get("/api/subscriptions")
    def get_subscriptions() -> dict[str, Any]:
        return subscription_monitor().overview()

    @app.post("/api/subscriptions/accounts")
    def create_subscription_account(
        payload: SubscriptionAccountCreateRequest,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.create_account(
                payload.provider, payload.label, payload.api_key
            )
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {**monitor.overview(), "account": account}

    @app.patch("/api/subscriptions/accounts/{account_id}")
    def update_subscription_account(
        account_id: str,
        payload: SubscriptionAccountUpdateRequest,
    ) -> dict[str, Any]:
        if payload.label is None and payload.api_key is None:
            raise _error("VALIDATION_ERROR", "至少提供名称或 API key", 422)
        monitor = subscription_monitor()
        try:
            account = monitor.update_account(
                account_id,
                label=payload.label,
                key=payload.api_key,
            )
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {**monitor.overview(), "account": account}

    @app.delete("/api/subscriptions/accounts/{account_id}")
    def delete_subscription_account(account_id: str) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            monitor.delete_account(account_id)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return monitor.overview()

    @app.post("/api/subscriptions/refresh")
    def refresh_subscriptions(
        payload: SubscriptionRefreshRequest,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            result = monitor.refresh(payload.account_id)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {**monitor.overview(), "refreshed_at": result["refreshed_at"]}

    @app.get("/api/subscriptions/accounts/{account_id}/history")
    def subscription_history(
        account_id: str,
        hours: int = Query(default=24, ge=1, le=168),
    ) -> dict[str, Any]:
        try:
            return subscription_monitor().history(account_id, hours=hours)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc

    @app.get("/api/subscriptions/accounts/{account_id}/models")
    def subscription_models(account_id: str) -> dict[str, Any]:
        try:
            return subscription_monitor().models(account_id)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc

    @app.post("/api/subscriptions/accounts/{account_id}/models/check")
    def check_subscription_model(
        account_id: str,
        payload: SubscriptionModelCheckRequest,
    ) -> dict[str, Any]:
        try:
            return subscription_monitor().check_model(
                account_id, payload.model_id, payload.variant
            )
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc

    @app.get("/api/subscriptions/opencode")
    def get_subscription_opencode(refresh: bool = False) -> dict[str, Any]:
        try:
            return subscription_monitor().opencode_status(refresh=refresh)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc

    @app.post("/api/subscriptions/opencode/import")
    def import_subscription_opencode(
        payload: SubscriptionOpenCodeImportRequest | None = None,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            result = monitor.import_opencode_accounts(
                payload.credential_ids if payload is not None else None
            )
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {
            **monitor.overview(),
            **result,
            "opencode": monitor.opencode_status(),
        }

    @app.post("/api/subscriptions/accounts/{account_id}/opencode/apply")
    def apply_subscription_opencode(
        account_id: str,
        payload: SubscriptionOpenCodeApplyRequest,
    ) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.apply_opencode(account_id, activate=payload.activate)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {
            **monitor.overview(),
            "account": account,
            "opencode": monitor.opencode_status(),
        }

    @app.post("/api/subscriptions/accounts/{account_id}/opencode/activate")
    def activate_subscription_opencode(account_id: str) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.activate_opencode(account_id)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {
            **monitor.overview(),
            "account": account,
            "opencode": monitor.opencode_status(),
        }

    @app.delete("/api/subscriptions/accounts/{account_id}/opencode")
    def unlink_subscription_opencode(account_id: str) -> dict[str, Any]:
        monitor = subscription_monitor()
        try:
            account = monitor.unlink_opencode(account_id)
        except SubscriptionError as exc:
            raise _subscription_http_error(exc) from exc
        return {**monitor.overview(), "account": account}
