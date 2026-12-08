"""Read and write OpenCode provider credentials through its local service.

The OpenCode CLI exposes the same integration and credential store that the
build harness uses.  Going through its HTTP API keeps a subscription key in
OpenCode's own store instead of writing the database or the global
configuration file directly.  All calls stay on loopback and every key stays
inside the server process; the web layer only publishes masked hints.
"""

from __future__ import annotations

import base64
import re
import subprocess
import threading
import time
from typing import Any
from urllib.parse import quote

import httpx2

from ..harness.opencode import OpenCodeServerError, resolve_opencode_command
from .models import (
    PROVIDER_COMMANDCODE_GOAT,
    PROVIDER_OPENCODE_GO,
    SubscriptionError,
    mask_key,
    utc_now,
)

PROVIDER_TO_INTEGRATION = {
    PROVIDER_OPENCODE_GO: "opencode-go",
    PROVIDER_COMMANDCODE_GOAT: "commandcode",
}
INTEGRATION_TO_PROVIDER = {
    integration: provider for provider, integration in PROVIDER_TO_INTEGRATION.items()
}
SUPPORTED_INTEGRATIONS = frozenset(INTEGRATION_TO_PROVIDER)

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
URL_RE = re.compile(r"https?://[^\s]+")
SERVICE_CACHE_SECONDS = 20.0
CLI_TIMEOUT_SECONDS = 5.0
HTTP_TIMEOUT_SECONDS = 5.0


def _strip_ansi(value: str) -> str:
    return ANSI_RE.sub("", value)


def _basic_auth(password: str) -> str:
    token = base64.b64encode(f"opencode:{password}".encode()).decode("ascii")
    return f"Basic {token}"


class OpenCodeBridge:
    """Small client for the local OpenCode integration/credential API."""

    def __init__(
        self,
        *,
        command: list[str] | None = None,
        cli_timeout: float = CLI_TIMEOUT_SECONDS,
        http_timeout: float = HTTP_TIMEOUT_SECONDS,
    ) -> None:
        self._command = command
        self.cli_timeout = cli_timeout
        self.http_timeout = http_timeout
        self._lock = threading.RLock()
        self._service_url: str | None = None
        self._service_password: str | None = None
        self._service_at = 0.0

    # ------------------------------------------------------------------
    # CLI and service discovery
    # ------------------------------------------------------------------
    def _command_line(self) -> list[str]:
        if self._command:
            return list(self._command)
        try:
            return resolve_opencode_command()
        except OpenCodeServerError as exc:
            raise SubscriptionError("opencode_unavailable", str(exc)) from exc

    def _run_cli(self, args: list[str]) -> str:
        command = [*self._command_line(), *args]
        try:
            completed = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.cli_timeout,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise SubscriptionError(
                "opencode_unavailable", "无法执行 OpenCode CLI"
            ) from exc
        output = _strip_ansi(f"{completed.stdout}\n{completed.stderr}").strip()
        if completed.returncode != 0:
            raise SubscriptionError(
                "opencode_unavailable",
                "OpenCode CLI 返回错误" if not output else output.splitlines()[-1][:200],
            )
        return output

    def _service(self, *, refresh: bool = False) -> tuple[str, str]:
        with self._lock:
            fresh = (
                self._service_url
                and self._service_password
                and time.monotonic() - self._service_at < SERVICE_CACHE_SECONDS
            )
            if fresh and not refresh:
                return self._service_url, self._service_password

            status = self._run_cli(["service", "status"])
            match = URL_RE.search(status)
            if match is None:
                raise SubscriptionError(
                    "opencode_unavailable", "未检测到运行中的 OpenCode 服务"
                )
            url = match.group(0).rstrip("/")
            password = self._run_cli(["service", "get", "password"]).strip().lstrip(
                "\ufeff"
            )
            if not password or len(password) < 8 or any(
                item.isspace() for item in password
            ):
                raise SubscriptionError(
                    "opencode_unavailable", "无法读取 OpenCode 服务密码"
                )
            self._service_url = url
            self._service_password = password
            self._service_at = time.monotonic()
            return url, password

    def _clear_service(self) -> None:
        with self._lock:
            self._service_url = None
            self._service_password = None
            self._service_at = 0.0

    def _request(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        *,
        retry: bool = True,
    ) -> object | None:
        url, password = self._service()
        headers = {
            "Accept": "application/json",
            "Authorization": _basic_auth(password),
        }
        try:
            with httpx2.Client(
                timeout=httpx2.Timeout(self.http_timeout, connect=2.0),
                follow_redirects=False,
            ) as client:
                response = client.request(
                    method,
                    f"{url}{path}",
                    headers=headers,
                    **({"json": payload} if payload is not None else {}),
                )
        except httpx2.TimeoutException as exc:
            raise SubscriptionError(
                "opencode_unavailable", "OpenCode 服务响应超时"
            ) from exc
        except (httpx2.HTTPError, OSError) as exc:
            raise SubscriptionError(
                "opencode_unavailable", "无法连接 OpenCode 服务"
            ) from exc

        status = response.status_code
        if status == 401 and retry:
            self._clear_service()
            return self._request(method, path, payload, retry=False)
        if 200 <= status < 300:
            if status == 204 or not response.content:
                return None
            try:
                return response.json()
            except ValueError as exc:
                raise SubscriptionError(
                    "opencode_invalid_response", "OpenCode 返回了无效 JSON"
                ) from exc
        if status == 401:
            raise SubscriptionError(
                "opencode_auth", "OpenCode 服务拒绝了本机凭据"
            )
        if status == 404:
            raise SubscriptionError(
                "opencode_not_found", "OpenCode 中找不到对应的集成或凭据", status_code=404
            )
        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                detail = str(body.get("message") or body.get("error") or "")[:200]
        except ValueError:
            detail = ""
        raise SubscriptionError(
            "opencode_error",
            f"OpenCode 返回 HTTP {status}" + (f"：{detail}" if detail else ""),
            status_code=status,
        )

    # ------------------------------------------------------------------
    # Credentials
    # ------------------------------------------------------------------
    def credentials(self) -> list[dict[str, Any]]:
        """Return supported key credentials, including their secret values.

        Callers must strip ``key`` before returning data to the browser.
        """
        payload = self._request("GET", "/api/credential")
        rows = payload.get("data") if isinstance(payload, dict) else None
        result: list[dict[str, Any]] = []
        if not isinstance(rows, list):
            return result
        for row in rows:
            if not isinstance(row, dict):
                continue
            integration = str(row.get("integrationID") or "")
            provider = INTEGRATION_TO_PROVIDER.get(integration)
            if provider is None:
                continue
            value = row.get("value")
            if not isinstance(value, dict) or value.get("type") != "key":
                continue
            key = value.get("key")
            if not isinstance(key, str) or not key:
                continue
            result.append(
                {
                    "provider": provider,
                    "integration_id": integration,
                    "credential_id": str(row.get("id") or ""),
                    "label": str(row.get("label") or ""),
                    "active": bool(row.get("active")),
                    "key": key,
                    "key_hint": mask_key(key),
                }
            )
        result.sort(
            key=lambda item: (
                item["provider"],
                not item["active"],
                item["label"].lower(),
                item["credential_id"],
            )
        )
        return result

    def public_credentials(self) -> list[dict[str, Any]]:
        return [
            {key: value for key, value in item.items() if key != "key"}
            for item in self.credentials()
        ]

    def connect_key(
        self, provider: str, key: str, label: str
    ) -> dict[str, Any]:
        integration = PROVIDER_TO_INTEGRATION.get(provider)
        if integration is None:
            raise SubscriptionError("invalid_provider", "未知的订阅供应商")
        before = {
            item["credential_id"] for item in self.credentials()
        }
        self._request(
            "POST",
            f"/api/integration/{quote(integration, safe='')}/connect/key",
            {"key": key, "label": label},
        )
        after = self.credentials()
        created = [
            item
            for item in after
            if item["integration_id"] == integration
            and item["credential_id"] not in before
            and item["key"] == key
        ]
        if created:
            return created[0]
        reusable = [
            item
            for item in after
            if item["integration_id"] == integration and item["key"] == key
        ]
        if reusable:
            return reusable[0]
        raise SubscriptionError(
            "opencode_error", "OpenCode 未返回新写入的凭据"
        )

    def activate(self, credential_id: str) -> None:
        self._request(
            "POST",
            f"/api/credential/{quote(credential_id, safe='')}/activate",
        )

    def delete_credential(self, credential_id: str) -> None:
        self._request(
            "DELETE",
            f"/api/credential/{quote(credential_id, safe='')}",
        )

    # ------------------------------------------------------------------
    # Public status
    # ------------------------------------------------------------------
    def status(
        self, *, refresh: bool = False, include_keys: bool = False
    ) -> dict[str, Any]:
        checked_at = utc_now()
        try:
            if refresh:
                self._service(refresh=True)
            credentials = (
                self.credentials() if include_keys else self.public_credentials()
            )
        except SubscriptionError as exc:
            return {
                "available": False,
                "error": exc.message,
                "connections": [],
                "checked_at": checked_at,
            }
        return {
            "available": True,
            "error": None,
            "connections": credentials,
            "checked_at": checked_at,
        }
