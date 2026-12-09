"""Read-mostly client for the mihomo (Clash Meta) external controller."""

from __future__ import annotations

import time
from collections.abc import Iterable, Mapping
from typing import Any, Self
from urllib.parse import quote, urlencode

import httpx2

from .models import (
    ProxyError,
    TrafficSample,
    compute_traffic,
    is_group,
    isoformat,
    merge_nodes,
    normalize_subscription,
    parse_datetime,
    provider_freshness,
    summarize_group,
    utc_now,
    validate_loopback_controller,
)

DEFAULT_TIMEOUT = 2.0
CONNECTIONS_TIMEOUT = 3.0
ACTION_TIMEOUT = 8.0
PROVIDER_REFRESH_TIMEOUT = 30.0
# Non-Google 204 endpoint: Google domains are unreachable from some
# pools in use here, which would corrupt manual delay results.
DELAY_URL = "https://cp.cloudflare.com/generate_204"


class MihomoClient:
    """A small synchronous client with loopback-only targets."""

    def __init__(
        self,
        controller: str,
        secret: str = "",
        *,
        timeout: float = DEFAULT_TIMEOUT,
        connect_timeout: float = 1.5,
    ) -> None:
        self.controller = validate_loopback_controller(controller)
        self._secret = str(secret or "")
        self._timeout = float(timeout)
        self._connect_timeout = connect_timeout
        self._headers = {"Accept": "application/json"}
        if self._secret:
            self._headers["Authorization"] = f"Bearer {self._secret}"
        self._client = httpx2.Client(
            timeout=httpx2.Timeout(
                self._timeout, connect=min(self._timeout, self._connect_timeout)
            ),
            trust_env=False,
            headers=self._headers,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any | None = None,
        timeout: float | None = None,
    ) -> Any:
        request_timeout = float(timeout or self._timeout)
        try:
            response = self._client.request(
                method,
                f"{self.controller}{path}",
                json=json_body,
                timeout=httpx2.Timeout(
                    request_timeout, connect=min(request_timeout, self._connect_timeout)
                ),
            )
        except httpx2.TimeoutException as exc:
            raise ProxyError(
                "PROXY_CONTROLLER_UNREACHABLE",
                f"控制口 {self.controller} 请求超时",
                504,
            ) from exc
        except httpx2.HTTPError as exc:
            raise ProxyError(
                "PROXY_CONTROLLER_UNREACHABLE",
                f"控制口 {self.controller} 不可达：{type(exc).__name__}",
                503,
            ) from exc
        if response.status_code in {401, 403}:
            raise ProxyError(
                "PROXY_CONTROLLER_INVALID",
                "控制口 secret 无效或未授权",
                401,
            )
        if response.status_code == 404:
            raise ProxyError("PROXY_TARGET_NOT_FOUND", "控制口目标不存在", 404)
        if response.status_code == 409:
            raise ProxyError("PROXY_ACTION_IN_PROGRESS", "控制口正在执行其他操作", 409)
        if response.status_code >= 400:
            detail = response.text.strip()[:300]
            raise ProxyError(
                "PROXY_CONTROLLER_UNREACHABLE",
                f"控制口返回 HTTP {response.status_code}"
                + (f"：{detail}" if detail else ""),
                502,
            )
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise ProxyError(
                "PROXY_CONTROLLER_UNREACHABLE",
                "控制口返回了非 JSON 响应",
                502,
            ) from exc

    def get(self, path: str, *, timeout: float | None = None) -> Any:
        return self._request("GET", path, timeout=timeout)

    def version(self) -> dict[str, Any]:
        data = self.get("/version")
        return data if isinstance(data, dict) else {}

    def configs(self) -> dict[str, Any]:
        data = self.get("/configs")
        return data if isinstance(data, dict) else {}

    def proxies(self) -> dict[str, Any]:
        data = self.get("/proxies")
        return data if isinstance(data, dict) else {}

    def providers(self) -> dict[str, Any]:
        data = self.get("/providers/proxies")
        return data if isinstance(data, dict) else {}

    def connections(self) -> dict[str, Any]:
        data = self.get("/connections", timeout=CONNECTIONS_TIMEOUT)
        return data if isinstance(data, dict) else {}

    def select(self, group: str, target: str) -> None:
        self._request(
            "PUT",
            f"/proxies/{quote(group, safe='')}",
            json_body={"name": target},
        )

    def delay(
        self,
        name: str,
        *,
        url: str = DELAY_URL,
        timeout_ms: int = 5000,
    ) -> int | None:
        query = urlencode({"url": url, "timeout": timeout_ms})
        data = self.get(
            f"/proxies/{quote(name, safe='')}/delay?{query}",
            timeout=(timeout_ms / 1000) + 3,
        )
        if isinstance(data, Mapping):
            try:
                value = int(data.get("delay") or 0)
            except (TypeError, ValueError):
                return None
            return value if value > 0 else None
        return None

    def group_delay(
        self,
        name: str,
        *,
        url: str = DELAY_URL,
        timeout_ms: int = 5000,
    ) -> dict[str, Any]:
        query = urlencode({"url": url, "timeout": timeout_ms})
        data = self.get(
            f"/group/{quote(name, safe='')}/delay?{query}",
            timeout=(timeout_ms / 1000) + 15,
        )
        return data if isinstance(data, dict) else {}

    def refresh_provider(self, name: str) -> None:
        self._request(
            "PUT",
            f"/providers/proxies/{quote(name, safe='')}",
            timeout=PROVIDER_REFRESH_TIMEOUT,
        )

    def reload_config(self, path: str) -> None:
        """Reload a config file through the controller.

        mihomo applies listener changes on reload; the caller still owns
        backup/validation and must restore the previous file on failure.
        """

        self._request(
            "PUT",
            "/configs?force=true",
            json_body={"path": str(path)},
            timeout=PROVIDER_REFRESH_TIMEOUT,
        )

    def close_connection(self, connection_id: str) -> None:
        self._request("DELETE", f"/connections/{quote(connection_id, safe='')}")

    def close_all_connections(self) -> None:
        self._request("DELETE", "/connections", timeout=ACTION_TIMEOUT)

    def set_mode(self, mode: str) -> None:
        self._request("PATCH", "/configs", json_body={"mode": mode})


def _provider_interval(
    name: str,
    provider_intervals: Mapping[str, int | None] | None,
) -> int | None:
    if not provider_intervals:
        return None
    value = provider_intervals.get(name)
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def provider_summaries(
    providers: Mapping[str, Any],
    *,
    provider_intervals: Mapping[str, int | None] | None = None,
    now: Any | None = None,
) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for name, provider in providers.items():
        if not isinstance(provider, Mapping):
            continue
        proxies = provider.get("proxies") or []
        subscription = normalize_subscription(provider.get("subscriptionInfo"))
        interval = _provider_interval(name, provider_intervals)
        result.append(
            {
                "name": str(name),
                "vehicle_type": str(provider.get("vehicleType") or ""),
                "type": str(provider.get("type") or ""),
                "node_count": len(proxies) if isinstance(proxies, list) else 0,
                "updated_at": isoformat(parse_datetime(provider.get("updatedAt"))),
                "subscription": subscription,
                "freshness": provider_freshness(
                    provider.get("updatedAt"), interval, now=now
                ),
                "test_url": str(provider.get("testUrl") or ""),
                "interval": interval,
            }
        )
    result.sort(key=lambda item: item["name"])
    return result


def connection_summaries(payload: Mapping[str, Any], *, limit: int = 200) -> dict[str, Any]:
    raw = payload.get("connections")
    items = raw if isinstance(raw, list) else []
    connections: list[dict[str, Any]] = []
    for item in items[: max(0, int(limit))]:
        if not isinstance(item, Mapping):
            continue
        metadata = item.get("metadata") if isinstance(item.get("metadata"), Mapping) else {}
        connections.append(
            {
                "id": str(item.get("id") or ""),
                "host": str(metadata.get("host") or metadata.get("destinationIP") or ""),
                "network": str(metadata.get("network") or ""),
                "type": str(metadata.get("type") or ""),
                "chains": list(item.get("chains") or []),
                "rule": str(item.get("rule") or ""),
                "rule_payload": str(item.get("rulePayload") or ""),
                "download": int(item.get("download") or 0),
                "upload": int(item.get("upload") or 0),
                "start": str(item.get("start") or ""),
                "inbound_name": str(metadata.get("inboundName") or ""),
                "inbound_port": metadata.get("inboundPort"),
            }
        )
    connections.sort(key=lambda item: item["download"], reverse=True)
    return {
        "download_total": int(payload.get("downloadTotal") or 0),
        "upload_total": int(payload.get("uploadTotal") or 0),
        "active_count": len(items),
        "items": connections,
    }


def listener_connection_counts(connections: Iterable[Mapping[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in connections:
        name = str(item.get("inbound_name") or "")
        if name:
            counts[name] = counts.get(name, 0) + 1
    return counts


def instance_traffic(
    payload: Mapping[str, Any],
    previous: TrafficSample | None,
) -> tuple[dict[str, Any], TrafficSample]:
    sample = TrafficSample(
        sampled_at=utc_now(),
        download_total=int(payload.get("download_total") or payload.get("downloadTotal") or 0),
        upload_total=int(payload.get("upload_total") or payload.get("uploadTotal") or 0),
    )
    return compute_traffic(previous, sample), sample


def config_summary(configs: Mapping[str, Any]) -> dict[str, Any]:
    tun = configs.get("tun") if isinstance(configs.get("tun"), Mapping) else {}
    return {
        "mode": str(configs.get("mode") or ""),
        "allow_lan": bool(configs.get("allow-lan")),
        "mixed_port": configs.get("mixed-port"),
        "http_port": configs.get("port"),
        "socks_port": configs.get("socks-port"),
        "ipv6": bool(configs.get("ipv6")),
        "tun_enabled": bool(tun.get("enable")),
    }


def build_groups(
    proxies: Mapping[str, Any],
    providers: Mapping[str, Any],
    *,
    include_members: bool = False,
    max_members: int = 200,
) -> tuple[list[dict[str, Any]], dict[str, Mapping[str, Any]]]:
    raw_proxies = proxies.get("proxies") if isinstance(proxies.get("proxies"), Mapping) else {}
    raw_providers = (
        providers.get("providers") if isinstance(providers.get("providers"), Mapping) else {}
    )
    nodes = merge_nodes(raw_proxies, raw_providers)
    groups = [
        summarize_group(
            name,
            node,
            nodes,
            include_members=include_members,
            max_members=max_members,
        )
        for name, node in raw_proxies.items()
        if is_group(node)
    ]
    groups.sort(key=lambda item: item["name"])
    return groups, nodes


def wait_for_controller(
    controller: str,
    secret: str = "",
    *,
    timeout: float = 5.0,
    interval: float = 0.2,
) -> MihomoClient:
    """Poll a controller until it responds or the bounded timeout expires."""

    deadline = time.monotonic() + max(0.0, timeout)
    last_error: Exception | None = None
    while time.monotonic() <= deadline:
        client = MihomoClient(controller, secret, timeout=1.5)
        try:
            client.version()
            return client
        except ProxyError as exc:
            last_error = exc
            client.close()
            time.sleep(interval)
    if last_error is not None:
        raise last_error
    raise ProxyError("PROXY_CONTROLLER_UNREACHABLE", "控制口不可达", 503)
