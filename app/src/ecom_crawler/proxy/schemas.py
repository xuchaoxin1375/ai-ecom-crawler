"""Request models for the proxy monitoring API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ProxyActionRequest(BaseModel):
    action: Literal[
        "select",
        "delay",
        "refresh_provider",
        "close_connection",
        "close_all_connections",
        "set_mode",
        "apply_config",
    ]
    group: str | None = Field(default=None, max_length=200)
    target: str | None = Field(default=None, max_length=300)
    connection_id: str | None = Field(default=None, max_length=200)
    mode: Literal["rule", "global", "direct"] | None = None
    url: str | None = Field(default=None, max_length=2048)
    timeout_ms: int | None = Field(default=None, ge=1000, le=30000)
    confirmation: bool = False
    reason: str | None = Field(default=None, max_length=500)


class ProxyWebshareSettingsUpdate(BaseModel):
    api_key: str | None = Field(default=None, max_length=300)
    download_url: str | None = Field(default=None, max_length=2048)
    outbound_proxy: str | None = Field(default=None, max_length=500)
    outbound_proxies: list[str] | None = Field(default=None, max_length=10)
    refresh_interval: int | None = Field(default=None, ge=60, le=86400)
    health_check_interval: int | None = Field(default=None, ge=0, le=604800)
    health_check_url: str | None = Field(default=None, max_length=500)
    health_expected_status: int | None = Field(default=None, ge=100, le=599)
    health_failure_threshold: int | None = Field(
        default=None, ge=-1, le=1_000_000
    )
    block_trackers: bool | None = None
    enabled: bool | None = None


class ProxyWebshareConfigRequest(BaseModel):
    confirmation: bool = False


class ProxyWebshareNodeTestRequest(BaseModel):
    proxy_ids: list[str] = Field(min_length=1, max_length=100)


class ProxyMetacubexdInstallRequest(BaseModel):
    force: bool = False


class ProxyManualInstance(BaseModel):
    label: str = Field(default="", max_length=80)
    controller: str = Field(min_length=1, max_length=300)
    config_path: str = Field(default="", max_length=1000)
    home: str = Field(default="", max_length=1000)
    binary_path: str = Field(default="", max_length=1000)
    secret: str = Field(default="", max_length=500)


class ProxyManualInstancesUpdate(BaseModel):
    instances: list[ProxyManualInstance] = Field(default_factory=list, max_length=50)
