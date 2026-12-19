"""Proxy instance, Webshare and metacubexd panel endpoints."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket
from fastapi.responses import FileResponse, RedirectResponse, Response

from ..proxy.models import ProxyError
from ..proxy.panel import (
    PANEL_CONFIG_FILENAME,
    PANEL_INDEX_FILENAME,
    panel_asset_path,
    panel_config_js,
    panel_headers,
    panel_media_type,
    panel_path,
    proxy_http,
    proxy_websocket,
    raw_suffix,
)
from ..proxy.schemas import (
    ProxyActionRequest,
    ProxyManualInstancesUpdate,
    ProxyMetacubexdInstallRequest,
    ProxyWebshareConfigRequest,
    ProxyWebshareNodeTestRequest,
    ProxyWebshareSettingsUpdate,
)
from ..proxy.service import ProxyMonitor
from ..runtime.models import utc_now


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


def proxy_error(exc: ProxyError) -> HTTPException:
    return _error(
        exc.code,
        exc.message,
        exc.status,
        getattr(exc, "details", None) or None,
    )


def fallback_proxy(fallback: str | None) -> str:
    for candidate in (fallback, os.environ.get("ECOM_FETCH_PROXY")):
        text = str(candidate or "").strip()
        if text:
            return text
    return ""


def effective_proxy(explicit: str | None, fallback: str | None) -> str:
    text = str(explicit or "").strip()
    return text or fallback_proxy(fallback)


def proxy_gate_error(
    app: FastAPI,
    explicit: str | None,
    fallback: str | None = None,
) -> ProxyError | None:
    effective = effective_proxy(explicit, fallback)
    if not effective:
        return None
    monitor: ProxyMonitor = app.state.proxy_monitor
    try:
        monitor.require_proxy_health(effective)
    except ProxyError as exc:
        return exc
    return None


def proxy_gate(
    app: FastAPI,
    explicit: str | None,
    fallback: str | None = None,
) -> None:
    exc = proxy_gate_error(app, explicit, fallback)
    if exc is not None:
        raise proxy_error(exc)


def register_proxy_routes(
    app: FastAPI,
    *,
    authorize_websocket: Callable[[WebSocket], bool],
) -> None:
    @app.get("/api/proxies/instances")
    def proxy_instances(refresh: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"instances": monitor.list_instances(refresh=refresh)}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/discover")
    def proxy_discover() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"instances": monitor.list_instances(refresh=True)}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/overview")
    def proxy_overview() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.overview()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/entries")
    def proxy_entries() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            instances = monitor.list_instances()
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        errors: dict[str, str] = {}

        def add(item: dict[str, Any]) -> None:
            if item["url"] in seen:
                return
            seen.add(item["url"])
            entries.append(item)

        for instance in instances:
            if str(instance.get("status") or "") != "online":
                continue
            instance_id = str(instance.get("id") or "")
            try:
                snapshot = monitor.snapshot(instance_id)
            except ProxyError as exc:
                errors[instance_id] = exc.message
                continue
            public = snapshot.get("instance") or {}
            label = str(public.get("label") or instance.get("label") or instance_id)
            mixed_port = public.get("mixed_port")
            if mixed_port:
                port = int(mixed_port)
                add(
                    {
                        "url": f"http://127.0.0.1:{port}",
                        "port": port,
                        "instance_id": instance_id,
                        "instance_label": label,
                        "kind": "mixed",
                        "name": "默认 mixed",
                        "country": None,
                        "group": None,
                        "alive": None,
                        "total": None,
                        "protocol": "mixed",
                    }
                )
            groups = {
                str(group.get("name")): group
                for group in snapshot.get("groups") or []
                if group.get("name")
            }
            for listener in snapshot.get("listeners") or []:
                group_name = str(listener.get("bound_group") or "").strip()
                if not group_name:
                    continue
                group = groups.get(group_name)
                if group is None:
                    continue
                alive = int(group.get("alive_count") or 0)
                if alive <= 0:
                    continue
                port = listener.get("port")
                if not port:
                    continue
                host = str(listener.get("listen") or "127.0.0.1")
                if host in {"", "0.0.0.0", "::"}:
                    host = "127.0.0.1"
                port = int(port)
                add(
                    {
                        "url": f"http://{host}:{port}",
                        "port": port,
                        "instance_id": instance_id,
                        "instance_label": label,
                        "kind": "listener",
                        "name": str(listener.get("name") or ""),
                        "country": str(listener.get("country") or "") or None,
                        "group": group_name,
                        "alive": alive,
                        "total": int(group.get("member_count") or 0),
                        "protocol": str(listener.get("protocol") or "mixed"),
                    }
                )
        entries.sort(
            key=lambda entry: (
                entry["instance_label"],
                0 if entry["kind"] == "mixed" else 1,
                entry["country"] or "",
                entry["port"],
            )
        )
        return {
            "entries": entries,
            "errors": errors,
            "collected_at": utc_now(),
        }

    @app.post("/api/proxies/instances/{instance_id}/start")
    def proxy_instance_start(instance_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.start_instance(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}")
    def proxy_instance(instance_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.snapshot(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}/groups/{group_name}")
    def proxy_instance_group(instance_id: str, group_name: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.group(instance_id, group_name)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}/connections")
    def proxy_instance_connections(
        instance_id: str,
        limit: int = Query(default=200, ge=1, le=200),
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.connections(instance_id, limit=limit)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/instances/{instance_id}/actions")
    def proxy_instance_action(
        instance_id: str,
        payload: ProxyActionRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.action(instance_id, payload.model_dump())
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare")
    def proxy_webshare(refresh: bool = False, nodes_only: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            # ``refresh`` is the explicit node-list pull; the default read
            # only refreshes account usage and reuses the cached list.
            return monitor.webshare_view(refresh=refresh, nodes_only=nodes_only)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/refresh")
    def proxy_webshare_refresh(nodes_only: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_view(refresh=True, nodes_only=nodes_only)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/usage")
    def proxy_webshare_usage(refresh: bool = False) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_usage(refresh=refresh)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/activity")
    def proxy_webshare_activity(
        minutes: int = Query(default=30, ge=1, le=129600),
        failed_only: bool = False,
        limit: int = Query(default=50, ge=1, le=100),
        starting_after: str = "",
        until: str = "",
        outbound: str = "",
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_activity(
                minutes=minutes,
                failed_only=failed_only,
                limit=limit,
                starting_after=starting_after,
                until=until,
                outbound=outbound,
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/nodes/test")
    def proxy_webshare_nodes_test(
        payload: ProxyWebshareNodeTestRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.test_webshare_nodes(payload.proxy_ids)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/nodes/{proxy_id}/test")
    def proxy_webshare_node_test(proxy_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"test": monitor.test_webshare_node(proxy_id)}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/config")
    def proxy_webshare_config() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.webshare_config_view()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/groups/preview")
    def proxy_webshare_groups_preview() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.preview_webshare_config()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/groups/apply")
    def proxy_webshare_groups_apply(
        payload: ProxyWebshareConfigRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.apply_webshare_config(
                confirmation=payload.confirmation
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/groups/rollback")
    def proxy_webshare_groups_rollback(
        payload: ProxyWebshareConfigRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.rollback_webshare_config(
                confirmation=payload.confirmation
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/webshare/provider/refresh")
    def proxy_webshare_provider_refresh() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.refresh_webshare_provider()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/metacubexd/status")
    def proxy_metacubexd_status() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.metacubexd_status()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.post("/api/proxies/metacubexd/install")
    def proxy_metacubexd_install(
        payload: ProxyMetacubexdInstallRequest,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.install_metacubexd()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/instances/{instance_id}/panel")
    def proxy_instance_panel(instance_id: str) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.panel_view(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    def panel_asset_response(instance_id: str, asset_path: str) -> Response:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            monitor._get_instance(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        install = monitor.metacubexd.current()
        if install is None:
            raise _error("METACUBEXD_NOT_INSTALLED", "metacubexd 尚未安装", 409)
        if asset_path == PANEL_CONFIG_FILENAME:
            return Response(
                panel_config_js(instance_id),
                media_type="text/javascript; charset=utf-8",
                headers={"Cache-Control": "no-store"},
            )
        asset = panel_asset_path(
            install.path, asset_path or PANEL_INDEX_FILENAME
        )
        if asset is None:
            raise _error("NOT_FOUND", "panel asset not found", 404)
        return FileResponse(
            asset,
            media_type=panel_media_type(asset),
            headers=panel_headers(asset),
        )

    @app.get(
        "/api/proxies/instances/{instance_id}/panel/ui",
        include_in_schema=False,
    )
    def proxy_panel_ui_redirect(instance_id: str) -> Response:
        return RedirectResponse(panel_path(instance_id), status_code=307)

    @app.get(
        "/api/proxies/instances/{instance_id}/panel/ui/",
        include_in_schema=False,
    )
    def proxy_panel_ui_index(instance_id: str) -> Response:
        return panel_asset_response(instance_id, PANEL_INDEX_FILENAME)

    @app.get(
        "/api/proxies/instances/{instance_id}/panel/ui/{asset_path:path}",
        include_in_schema=False,
    )
    def proxy_panel_ui_asset(instance_id: str, asset_path: str) -> Response:
        return panel_asset_response(instance_id, asset_path)

    async def panel_controller_response(
        request: Request, instance_id: str
    ) -> Response:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            controller, secret = monitor.panel_controller(instance_id)
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        return await proxy_http(
            request,
            controller,
            secret,
            raw_suffix(
                request.scope.get("raw_path", b""),
                instance_id,
            ),
        )

    @app.api_route(
        "/api/proxies/instances/{instance_id}/controller/{proxy_path:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        include_in_schema=False,
    )
    async def proxy_instance_controller(
        request: Request, instance_id: str, proxy_path: str
    ) -> Response:
        del proxy_path
        return await panel_controller_response(request, instance_id)

    @app.api_route(
        "/api/proxies/instances/{instance_id}/controller/",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
        include_in_schema=False,
    )
    async def proxy_instance_controller_root(
        request: Request, instance_id: str
    ) -> Response:
        return await panel_controller_response(request, instance_id)

    @app.websocket(
        "/api/proxies/instances/{instance_id}/controller/{proxy_path:path}"
    )
    async def proxy_instance_controller_ws(
        websocket: WebSocket, instance_id: str, proxy_path: str
    ) -> None:
        del proxy_path
        if not authorize_websocket(websocket):
            await websocket.close(code=1008)
            return
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            controller, secret = monitor.panel_controller(instance_id)
        except ProxyError:
            await websocket.close(code=1011)
            return
        await proxy_websocket(
            websocket,
            controller,
            secret,
            raw_suffix(
                websocket.scope.get("raw_path", b""),
                instance_id,
            ),
            str(websocket.url.query),
        )

    @app.post("/api/proxies/webshare/healthcheck")
    def proxy_webshare_healthcheck() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return monitor.check_webshare_health()
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/webshare/settings")
    def proxy_webshare_settings() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        return monitor.settings_view()

    @app.put("/api/proxies/webshare/settings")
    def proxy_webshare_settings_update(
        payload: ProxyWebshareSettingsUpdate,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            monitor.update_webshare_settings(payload.model_dump(exclude_unset=True))
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        return monitor.settings_view()

    @app.post("/api/proxies/webshare/test")
    def proxy_webshare_test() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            return {"test": monitor.test_webshare()}
        except ProxyError as exc:
            raise proxy_error(exc) from exc

    @app.get("/api/proxies/manual-instances")
    def proxy_manual_instances() -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        return {"instances": monitor.manual_instances_view()}

    @app.put("/api/proxies/manual-instances")
    def proxy_manual_instances_update(
        payload: ProxyManualInstancesUpdate,
    ) -> dict[str, Any]:
        monitor: ProxyMonitor = app.state.proxy_monitor
        try:
            instances = monitor.update_manual_instances(
                [item.model_dump() for item in payload.instances]
            )
        except ProxyError as exc:
            raise proxy_error(exc) from exc
        return {"instances": instances}
