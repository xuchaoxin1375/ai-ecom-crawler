"""Serve the pinned metacubexd build and proxy its controller traffic.

The app hosts the static panel itself so every discovered instance gets the
same UI without writing ``external-ui`` into someone else's config.  The panel
is same-origin with the app; controller requests are forwarded server-side so
the controller secret never enters the browser, the iframe URL, or a log.
"""

from __future__ import annotations

import asyncio
import json
import mimetypes
from collections.abc import Mapping
from contextlib import suppress
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import httpx2
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.websockets import WebSocket
from websockets.asyncio.client import connect as websocket_connect
from websockets.exceptions import WebSocketException

PANEL_PREFIX = "/api/proxies/instances"
PANEL_SUFFIX = "/panel/ui/"
CONTROLLER_SUFFIX = "/controller/"
PANEL_CONFIG_FILENAME = "config.js"
PANEL_INDEX_FILENAME = "index.html"
PANEL_ASSET_CACHE = "public, max-age=3600"
PANEL_INDEX_CACHE = "no-cache"
PANEL_NO_STORE = "no-store"

_REQUEST_HEADERS = frozenset(
    {
        "accept",
        "content-type",
        "if-none-match",
        "if-modified-since",
        "range",
    }
)
_RESPONSE_HEADERS = (
    "content-type",
    "cache-control",
    "etag",
    "last-modified",
    "content-range",
    "accept-ranges",
)
_JS_TYPES = {
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
}


def panel_path(instance_id: str) -> str:
    return f"{PANEL_PREFIX}/{instance_id}{PANEL_SUFFIX}"


def controller_path(instance_id: str) -> str:
    return f"{PANEL_PREFIX}/{instance_id}{CONTROLLER_SUFFIX}"


def panel_config_js(instance_id: str) -> str:
    """Return the per-instance bootstrap loaded before the panel app.

    metacubexd keeps endpoints in ``localStorage``.  Pre-seeding both keys
    skips its connect form, including after a page reload or a new tab, and
    the empty secret is intentional: the app injects the real secret when it
    forwards controller traffic.
    """

    endpoint = controller_path(instance_id)
    endpoint_id = f"ecom-{instance_id}"
    return (
        "var ecomPanelEndpoint = window.location.origin + "
        f"{json.dumps(endpoint)};\n"
        "window.__METACUBEXD_CONFIG__ = {\n"
        "  defaultBackendURL: ecomPanelEndpoint,\n"
        "  githubToken: '',\n"
        "};\n"
        "try {\n"
        f"  localStorage.setItem('selectedEndpoint', {json.dumps(endpoint_id)});\n"
        "  localStorage.setItem('endpointList', JSON.stringify([{"
        f"id: {json.dumps(endpoint_id)}, url: ecomPanelEndpoint, secret: ''"
        "}]));\n"
        "  // The host console is light; keep the first panel load consistent.\n"
        "  if (!localStorage.getItem('theme')) localStorage.setItem('theme', 'light');\n"
        "} catch (error) {}\n"
    )


def panel_asset_path(install_dir: Path, relative: str) -> Path | None:
    """Resolve a panel asset inside the pinned install directory."""

    text = str(relative or "").replace("\\", "/").lstrip("/")
    if not text:
        return None
    parts = PurePosixPath(text).parts
    if not parts or ".." in parts or any(part in {"", "."} for part in parts):
        return None
    root = install_dir.resolve()
    candidate = (root / Path(*parts)).resolve()
    if not candidate.is_relative_to(root) or not candidate.is_file():
        return None
    return candidate


def panel_media_type(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in _JS_TYPES:
        return _JS_TYPES[suffix]
    media_type, _encoding = mimetypes.guess_type(path.name)
    return media_type or "application/octet-stream"


def panel_headers(path: Path) -> dict[str, str]:
    if path.name == PANEL_INDEX_FILENAME:
        return {"Cache-Control": PANEL_INDEX_CACHE}
    return {"Cache-Control": PANEL_ASSET_CACHE}


def raw_suffix(raw_path: bytes, instance_id: str) -> str:
    """Return the still-encoded path after ``/controller/``.

    ``Request.path_params`` is already decoded, which would turn an encoded
    slash in a proxy name into a real path separator.  ``raw_path`` keeps the
    encoding the panel sent.
    """

    prefix = controller_path(instance_id).encode("ascii")
    if raw_path.startswith(prefix):
        return raw_path[len(prefix) :].decode("latin-1")
    marker = CONTROLLER_SUFFIX.encode("ascii")
    index = raw_path.find(marker)
    if index >= 0:
        return raw_path[index + len(marker) :].decode("latin-1")
    return raw_path.lstrip(b"/").decode("latin-1")


def _without_token(query: str) -> str:
    pairs = [
        (key, value)
        for key, value in parse_qsl(query, keep_blank_values=True)
        if key.lower() != "token"
    ]
    return urlencode(pairs, doseq=True)


def controller_http_url(
    controller: str,
    path: str,
    query: str = "",
) -> str:
    base = controller.rstrip("/")
    suffix = path.lstrip("/")
    url = f"{base}/{suffix}" if suffix else f"{base}/"
    cleaned = _without_token(query)
    return f"{url}?{cleaned}" if cleaned else url


def controller_ws_url(
    controller: str,
    path: str,
    query: str = "",
    secret: str = "",
) -> str:
    parts = urlsplit(controller)
    scheme = "wss" if parts.scheme == "https" else "ws"
    base_path = parts.path.rstrip("/")
    suffix = path.lstrip("/")
    full_path = f"{base_path}/{suffix}" if suffix else f"{base_path}/"
    pairs = [
        (key, value)
        for key, value in parse_qsl(query, keep_blank_values=True)
        if key.lower() != "token"
    ]
    if secret:
        pairs.append(("token", secret))
    cleaned = urlencode(pairs, doseq=True)
    return urlunsplit(
        (scheme, parts.netloc, full_path, cleaned if cleaned else "", "")
    )


def upstream_request_headers(headers: Mapping[str, str], secret: str) -> dict[str, str]:
    forwarded = {
        key: value
        for key, value in headers.items()
        if key.lower() in _REQUEST_HEADERS
    }
    forwarded["accept"] = headers.get("accept", "application/json")
    if secret:
        forwarded["authorization"] = f"Bearer {secret}"
    return forwarded


def upstream_response_headers(headers: Mapping[str, str]) -> dict[str, str]:
    forwarded = {
        key: value
        for key, value in headers.items()
        if key.lower() in _RESPONSE_HEADERS
    }
    forwarded["cache-control"] = PANEL_NO_STORE
    return forwarded


def _proxy_error(message: str, *, status_code: int = 502) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "code": "PANEL_PROXY_FAILED",
                "message": message,
                "details": {},
            }
        },
        headers={"Cache-Control": PANEL_NO_STORE},
    )


async def proxy_http(
    request: Request,
    controller: str,
    secret: str,
    path: str,
) -> Response:
    """Forward one HTTP controller request with the server-side secret."""

    method = request.method.upper()
    body = await request.body() if method not in {"GET", "HEAD"} else None
    url = controller_http_url(controller, path, str(request.url.query))
    headers = upstream_request_headers(dict(request.headers), secret)
    try:
        async with httpx2.AsyncClient(
            timeout=httpx2.Timeout(60.0, connect=3.0),
            trust_env=False,
        ) as client:
            upstream = await client.request(
                method,
                url,
                content=body,
                headers=headers,
            )
    except httpx2.TimeoutException:
        return _proxy_error("控制口请求超时", status_code=504)
    except httpx2.HTTPError as exc:
        return _proxy_error(f"控制口不可达：{type(exc).__name__}", status_code=503)
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=upstream_response_headers(dict(upstream.headers)),
    )


async def proxy_websocket(
    websocket: WebSocket,
    controller: str,
    secret: str,
    path: str,
    query: str,
) -> None:
    """Pipe one panel WebSocket to the controller without exposing its secret."""

    await websocket.accept()
    url = controller_ws_url(controller, path, query, secret)
    try:
        upstream = await websocket_connect(
            url,
            open_timeout=5.0,
            close_timeout=2.0,
            max_size=None,
            ping_interval=20.0,
            ping_timeout=20.0,
        )
    except (OSError, WebSocketException):
        with suppress(Exception):
            await websocket.close(code=1011, reason="controller unreachable")
        return

    async def client_to_upstream() -> None:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                return
            text = message.get("text")
            binary = message.get("bytes")
            if text is not None:
                await upstream.send(text)
            elif binary is not None:
                await upstream.send(binary)

    async def upstream_to_client() -> None:
        async for message in upstream:
            if isinstance(message, str):
                await websocket.send_text(message)
            else:
                await websocket.send_bytes(message)

    tasks = [
        asyncio.create_task(client_to_upstream()),
        asyncio.create_task(upstream_to_client()),
    ]
    try:
        done, pending = await asyncio.wait(
            tasks,
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in done:
            with suppress(Exception):
                await task
        for task in pending:
            task.cancel()
        for task in pending:
            with suppress(asyncio.CancelledError):
                await task
    finally:
        for task in tasks:
            task.cancel()
        with suppress(Exception):
            await upstream.close()
        with suppress(Exception):
            await websocket.close()
