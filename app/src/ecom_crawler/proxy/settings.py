"""Private proxy source settings.

Webshare API credentials and manual controller entries live outside the task
database in a small JSON file next to ``tasks.db``.  Environment variables win
over the file so a user can run a one-off instance without writing secrets to
disk.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .models import (
    ProxyError,
    WebshareSettings,
    mask_download_url,
    mask_secret,
    validate_loopback_controller,
    validate_outbound_proxy,
)

DEFAULT_REFRESH_SECONDS = 900
MIN_REFRESH_SECONDS = 60
MAX_REFRESH_SECONDS = 86400
DEFAULT_HEALTH_CHECK_SECONDS = 86400
MAX_HEALTH_CHECK_SECONDS = 7 * 86400


@dataclass
class ManualInstance:
    label: str
    controller: str
    config_path: str = ""
    secret: str = field(default="", repr=False)

    def masked(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "controller": self.controller,
            "config_path": self.config_path,
            "secret_set": bool(self.secret),
        }


class ProxySettingsStore:
    """Read and write the private proxy-sources JSON file."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._data: dict[str, Any] | None = None

    @property
    def _env_api_key(self) -> str:
        return str(os.environ.get("ECOM_WEBSHARE_API_KEY") or "").strip()

    @property
    def _env_download_url(self) -> str:
        return str(os.environ.get("ECOM_WEBSHARE_DOWNLOAD_URL") or "").strip()

    @property
    def _env_outbound_proxy(self) -> str:
        return str(
            os.environ.get("ECOM_WEBSHARE_PROXY")
            or os.environ.get("ECOM_FETCH_PROXY")
            or ""
        ).strip()

    def _load(self) -> dict[str, Any]:
        if self._data is not None:
            return self._data
        if not self.path.exists():
            self._data = {"version": 1, "webshare": {}, "instances": []}
            return self._data
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ProxyError(
                "PROXY_CONFIG_INVALID",
                f"无法读取代理配置文件：{self.path.name}",
                500,
            ) from exc
        if not isinstance(raw, dict):
            raw = {}
        raw.setdefault("version", 1)
        if not isinstance(raw.get("webshare"), dict):
            raw["webshare"] = {}
        if not isinstance(raw.get("instances"), list):
            raw["instances"] = []
        self._data = raw
        return raw

    def _write(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=self.path.parent,
            prefix=f".{self.path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            try:
                os.chmod(temp_path, 0o600)
            except OSError:
                pass
            temp_path.replace(self.path)
        finally:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError:
                    pass
        self._data = data

    def _webshare_file(self) -> dict[str, Any]:
        return dict(self._load().get("webshare") or {})

    def webshare(self) -> WebshareSettings:
        raw = self._webshare_file()
        env_key = self._env_api_key
        env_url = self._env_download_url
        env_proxy = self._env_outbound_proxy
        api_key = env_key or str(raw.get("api_key") or "")
        download_url = env_url or str(raw.get("download_url") or "")
        outbound_proxy = str(raw.get("outbound_proxy") or "") or env_proxy
        if env_key or env_url:
            source = "env"
        elif self.path.exists() and (raw.get("api_key") or raw.get("download_url")):
            source = "private"
        else:
            source = "none"
        try:
            refresh = int(raw.get("refresh_interval") or DEFAULT_REFRESH_SECONDS)
        except (TypeError, ValueError):
            refresh = DEFAULT_REFRESH_SECONDS
        refresh = max(MIN_REFRESH_SECONDS, min(MAX_REFRESH_SECONDS, refresh))
        try:
            health_check = int(
                raw.get("health_check_interval", DEFAULT_HEALTH_CHECK_SECONDS)
            )
        except (TypeError, ValueError):
            health_check = DEFAULT_HEALTH_CHECK_SECONDS
        health_check = max(0, min(MAX_HEALTH_CHECK_SECONDS, health_check))
        return WebshareSettings(
            api_key=api_key,
            download_url=download_url,
            outbound_proxy=outbound_proxy,
            refresh_interval=refresh,
            health_check_interval=health_check,
            enabled=bool(raw.get("enabled", True)),
            source=source,
        )

    def update_webshare(
        self,
        *,
        api_key: str | None = None,
        download_url: str | None = None,
        outbound_proxy: str | None = None,
        refresh_interval: int | None = None,
        health_check_interval: int | None = None,
        enabled: bool | None = None,
    ) -> WebshareSettings:
        data = self._load()
        webshare = self._webshare_file()
        if api_key is not None:
            webshare["api_key"] = str(api_key).strip()
        if download_url is not None:
            webshare["download_url"] = str(download_url).strip()
        if outbound_proxy is not None:
            webshare["outbound_proxy"] = validate_outbound_proxy(outbound_proxy)
        if refresh_interval is not None:
            try:
                value = int(refresh_interval)
            except (TypeError, ValueError) as exc:
                raise ProxyError("PROXY_CONFIG_INVALID", "刷新间隔必须是整数") from exc
            webshare["refresh_interval"] = max(
                MIN_REFRESH_SECONDS, min(MAX_REFRESH_SECONDS, value)
            )
        if health_check_interval is not None:
            try:
                value = int(health_check_interval)
            except (TypeError, ValueError) as exc:
                raise ProxyError(
                    "PROXY_CONFIG_INVALID", "健康检查间隔必须是整数"
                ) from exc
            webshare["health_check_interval"] = max(
                0, min(MAX_HEALTH_CHECK_SECONDS, value)
            )
        if enabled is not None:
            webshare["enabled"] = bool(enabled)
        data["webshare"] = webshare
        self._write(data)
        return self.webshare()

    def manual_instances(self) -> list[ManualInstance]:
        items: list[ManualInstance] = []
        for raw in self._load().get("instances") or []:
            if not isinstance(raw, dict):
                continue
            controller = str(raw.get("controller") or "").strip()
            if not controller:
                continue
            try:
                normalized = validate_loopback_controller(controller)
            except ProxyError:
                continue
            items.append(
                ManualInstance(
                    label=str(raw.get("label") or normalized),
                    controller=normalized,
                    config_path=str(raw.get("config_path") or ""),
                    secret=str(raw.get("secret") or ""),
                )
            )
        return items

    def save_manual_instances(self, items: list[ManualInstance]) -> list[ManualInstance]:
        existing = {item.controller: item.secret for item in self.manual_instances()}
        normalized: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in items:
            controller = validate_loopback_controller(item.controller)
            if controller in seen:
                continue
            seen.add(controller)
            normalized.append(
                {
                    "label": item.label.strip() or controller,
                    "controller": controller,
                    "config_path": item.config_path.strip(),
                    "secret": item.secret or existing.get(controller, ""),
                }
            )
        data = self._load()
        data["instances"] = normalized
        self._write(data)
        return self.manual_instances()

    def masked(self) -> dict[str, Any]:
        return {
            "webshare": self.webshare().masked(),
            "instances": [item.masked() for item in self.manual_instances()],
        }

    def masked_secret(self, value: str) -> str:
        return mask_secret(value)

    def masked_download(self, value: str) -> str:
        return mask_download_url(value)
