"""Domain models and pure helpers for proxy monitoring.

The module deliberately keeps raw controller secrets, Webshare API tokens and
proxy passwords out of serialized fields.  Service code may carry them in
``repr=False`` fields, but API responses are built from the masked values.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

Health = Literal["alive", "failed", "untested", "disabled"]
ListenerMapping = Literal["bound", "rule", "rules", "unknown"]
WebshareStatus = Literal[
    "active",
    "bandwidth_limit",
    "auth_error",
    "rate_limited",
    "timeout",
    "unknown",
]

EUROPE_COUNTRIES = frozenset(
    {
        "AD",
        "AL",
        "AT",
        "BA",
        "BE",
        "BG",
        "CH",
        "CY",
        "CZ",
        "DE",
        "DK",
        "EE",
        "ES",
        "FI",
        "FR",
        "GB",
        "GR",
        "HR",
        "HU",
        "IE",
        "IS",
        "IT",
        "LI",
        "LT",
        "LU",
        "LV",
        "MC",
        "MD",
        "ME",
        "MK",
        "MT",
        "NL",
        "NO",
        "PL",
        "PT",
        "RO",
        "RS",
        "SE",
        "SI",
        "SK",
        "SM",
        "UA",
        "VA",
        "XK",
    }
)

COUNTRY_LABELS = {
    "US": "美国",
    "GB": "英国",
    "DE": "德国",
    "FR": "法国",
    "IT": "意大利",
    "ES": "西班牙",
}

# The order is the UI order; ``all`` is always first and ``other`` last.
WEBSHARE_GROUP_ORDER = ("all", "us", "eu", "gb", "de", "fr", "it", "es", "other")
WEBSHARE_GROUP_LABELS = {
    "all": "全部",
    "us": "美国",
    "eu": "欧洲",
    "gb": "英国",
    "de": "德国",
    "fr": "法国",
    "it": "意大利",
    "es": "西班牙",
    "other": "其他",
}
WEBSHARE_SINGLE_COUNTRIES = {
    "gb": "GB",
    "de": "DE",
    "fr": "FR",
    "it": "IT",
    "es": "ES",
}

PROXY_ERROR_CODES = (
    "PROXY_INSTANCE_NOT_FOUND",
    "PROXY_CONTROLLER_UNREACHABLE",
    "PROXY_CONTROLLER_INVALID",
    "PROXY_ACTION_UNSUPPORTED",
    "PROXY_TARGET_NOT_FOUND",
    "PROXY_CONFIRMATION_REQUIRED",
    "PROXY_ACTION_IN_PROGRESS",
    "PROXY_CONFIG_INVALID",
    "PROXY_CONFIG_RELOAD_FAILED",
    "PROXY_CONFIG_PORT_CONFLICT",
    "PROXY_CONFIG_BACKUP_FAILED",
    "WEBSHARE_NOT_CONFIGURED",
    "WEBSHARE_AUTH_ERROR",
    "WEBSHARE_BANDWIDTH_LIMIT",
    "WEBSHARE_RATE_LIMITED",
    "WEBSHARE_TIMEOUT",
    "WEBSHARE_API_ERROR",
    "PROXY_START_FAILED",
    "PROXY_ALREADY_RUNNING",
    "PROXY_CONFIG_MISSING",
    "PROXY_HOME_MISSING",
    "PROXY_BINARY_NOT_FOUND",
    "PROXY_UNHEALTHY",
    "METACUBEXD_NOT_INSTALLED",
    "METACUBEXD_DOWNLOAD_FAILED",
    "METACUBEXD_INSTALL_FAILED",
    "METACUBEXD_EXTERNAL_UI_MISSING",
    "METACUBEXD_RESTART_REQUIRED",
    "METACUBEXD_PANEL_UNREACHABLE",
    "METACUBEXD_PANEL_UNAUTHORIZED",
    "METACUBEXD_PANEL_UNAVAILABLE",
)


class ProxyError(Exception):
    """A stable error code plus a human-readable message."""

    def __init__(
        self,
        code: str,
        message: str,
        status: int = 400,
        details: Mapping[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
        self.details: dict[str, Any] = dict(details or {})


def utc_now() -> datetime:
    return datetime.now(UTC)


def parse_datetime(value: Any) -> datetime | None:
    """Parse an ISO timestamp or a Unix timestamp from mihomo/Webshare.

    mihomo uses Go's zero timestamp ``0001-01-01T00:00:00Z`` for providers
    that have never been updated; treat that as missing.  Subscription
    ``Expire`` values are often Unix seconds (occasionally milliseconds).
    """

    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if text.startswith("0001-01-01"):
        return None
    if text.isdigit() and len(text) in {10, 13}:
        try:
            seconds = int(text) / (1000 if len(text) == 13 else 1)
            return datetime.fromtimestamp(seconds, UTC)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.year <= 1:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def normalize_country(value: Any) -> str:
    text = str(value or "").strip().upper()
    if text == "UK":
        return "GB"
    if len(text) == 2 and text.isalpha():
        return text
    return ""


def country_label(code: str) -> str:
    normalized = normalize_country(code)
    return COUNTRY_LABELS.get(normalized, normalized or "未知")


def webshare_group_keys(country: Any) -> tuple[str, ...]:
    """Return every Webshare group a country belongs to."""

    code = normalize_country(country)
    keys = ["all"]
    if code == "US":
        keys.append("us")
    elif code in EUROPE_COUNTRIES:
        keys.append("eu")
        single = next(
            (key for key, value in WEBSHARE_SINGLE_COUNTRIES.items() if value == code),
            "",
        )
        if single:
            keys.append(single)
    else:
        keys.append("other")
    return tuple(keys)


def is_webshare_group_key(value: str) -> bool:
    return value in WEBSHARE_GROUP_ORDER


def validate_outbound_proxy(value: Any) -> str:
    """Validate an app outbound proxy without accepting embedded credentials."""

    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) > 500:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理 URL 不能超过 500 个字符")
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理 URL 格式无效") from exc
    if parsed.scheme not in {"http", "https", "socks5"}:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理只支持 http、https 或 socks5")
    if not parsed.hostname:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理缺少主机名")
    if parsed.username or parsed.password:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理不能包含账号或密码")
    if parsed.query or parsed.fragment:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理不能包含查询参数或片段")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理端口无效") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理端口无效")
    return text


MAX_OUTBOUND_CANDIDATES = 10
DEFAULT_HEALTH_CHECK_URL = "https://cp.cloudflare.com/generate_204"
HEALTH_EXPECTED_STATUSES = {200, 204}
# Failure-threshold policy stored in settings: -1 disables mihomo's
# failure-triggered forced health check (generated as a huge threshold),
# 0 keeps the kernel default (omit the field), >0 is an explicit count.
HEALTH_FAILURE_DISABLED = -1
HEALTH_FAILURE_DEFAULT = 0
MAX_HEALTH_FAILURE_THRESHOLD = 1_000_000


def validate_outbound_proxies(value: Any) -> list[str]:
    """Validate an ordered outbound proxy candidate chain (deduped)."""

    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise ProxyError("PROXY_CONFIG_INVALID", "出站代理候选必须是列表")
    if len(value) > MAX_OUTBOUND_CANDIDATES:
        raise ProxyError(
            "PROXY_CONFIG_INVALID",
            f"出站代理候选最多 {MAX_OUTBOUND_CANDIDATES} 个",
        )
    chain: list[str] = []
    for item in value:
        validated = validate_outbound_proxy(item)
        if validated and validated not in chain:
            chain.append(validated)
    return chain


def validate_health_check_url(value: Any) -> str:
    """Validate the node health-check test URL (https, no credentials)."""

    text = str(value or "").strip()
    if not text:
        return ""
    if len(text) > 500:
        raise ProxyError("PROXY_CONFIG_INVALID", "健康检查地址不能超过 500 个字符")
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise ProxyError("PROXY_CONFIG_INVALID", "健康检查地址格式无效") from exc
    if parsed.scheme != "https":
        raise ProxyError("PROXY_CONFIG_INVALID", "健康检查地址必须使用 https")
    if not parsed.hostname:
        raise ProxyError("PROXY_CONFIG_INVALID", "健康检查地址缺少主机名")
    if parsed.username or parsed.password:
        raise ProxyError("PROXY_CONFIG_INVALID", "健康检查地址不能包含账号或密码")
    if parsed.query or parsed.fragment:
        raise ProxyError("PROXY_CONFIG_INVALID", "健康检查地址不能包含查询参数或片段")
    return text


def validate_health_failure_threshold(value: Any) -> int:
    try:
        threshold = int(value)
    except (TypeError, ValueError) as exc:
        raise ProxyError(
            "PROXY_CONFIG_INVALID", "失败阈值必须是整数"
        ) from exc
    if threshold == HEALTH_FAILURE_DISABLED or threshold == HEALTH_FAILURE_DEFAULT:
        return threshold
    if 1 <= threshold <= MAX_HEALTH_FAILURE_THRESHOLD:
        return threshold
    raise ProxyError(
        "PROXY_CONFIG_INVALID",
        f"失败阈值只能是 -1（关闭）、0（默认）或 1–{MAX_HEALTH_FAILURE_THRESHOLD}",
    )


def mask_secret(value: Any, keep_last: int = 4) -> str:
    text = str(value or "")
    if not text:
        return ""
    if len(text) <= keep_last:
        return "****"
    return f"****{text[-keep_last:]}"


def mask_url_credentials(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return "***"
    if not parsed.scheme or not parsed.hostname:
        return mask_secret(text)
    host = parsed.hostname
    if parsed.port:
        host = f"{host}:{parsed.port}"
    if parsed.username or parsed.password:
        host = f"***@{host}"
    return urlunsplit((parsed.scheme, host, parsed.path, parsed.query, ""))


def mask_proxy_address(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if ":" in text and text.count(":") > 1:
        # IPv6: keep the first two groups.
        parts = text.split(":")
        return ":".join(parts[:2]) + ":***"
    parts = text.split(".")
    if len(parts) == 4 and all(part.isdigit() for part in parts):
        return ".".join([parts[0], parts[1], "*", "*"])
    if "." in text:
        first = text.split(".", 1)[0]
        return f"{first}.***"
    return f"{text[:2]}***" if len(text) > 2 else "***"


def mask_download_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        parsed = urlsplit(text)
    except ValueError:
        return "***"
    if not parsed.scheme or not parsed.hostname:
        return "***"
    path = parsed.path
    marker = "/download/"
    if marker in path:
        prefix, _, _rest = path.partition(marker)
        path = f"{prefix}{marker}***"
    return urlunsplit((parsed.scheme, parsed.hostname, path, "", ""))


def validate_loopback_controller(value: Any) -> str:
    """Validate a mihomo controller endpoint and return a normalized URL.

    Only TCP loopback endpoints are accepted.  Unix sockets, remote hosts,
    userinfo and paths are rejected in v1.
    """

    text = str(value or "").strip()
    if not text:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 不能为空")
    if text.startswith(("unix:", "/", "./", "../")):
        raise ProxyError("PROXY_CONTROLLER_INVALID", "v1 不支持 Unix socket controller")
    if "://" not in text:
        text = f"http://{text}"
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 格式无效") from exc
    if parsed.scheme not in {"http", "https"}:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 只支持 http 或 https")
    if parsed.username or parsed.password:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 不能包含账号或口令")
    if parsed.path not in {"", "/"} or parsed.query or parsed.fragment:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 只接受主机和端口")
    host = (parsed.hostname or "").lower()
    if host not in {"localhost", "127.0.0.1", "::1"} and not host.startswith("127."):
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 只接受回环地址")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 端口无效") from exc
    if port is None:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 缺少端口")
    if not 1 <= port <= 65535:
        raise ProxyError("PROXY_CONTROLLER_INVALID", "controller 端口无效")
    return f"{parsed.scheme}://{host}:{port}"


def node_health(node: Mapping[str, Any] | None) -> Health:
    """Classify a mihomo node without treating "not tested" as "dead"."""

    if not isinstance(node, Mapping):
        return "untested"
    history = node.get("history")
    if isinstance(history, list) and history:
        last = history[-1]
        if isinstance(last, Mapping):
            try:
                delay = int(last.get("delay") or 0)
            except (TypeError, ValueError):
                delay = 0
            return "alive" if delay > 0 else "failed"
    if node.get("alive") is True:
        return "alive"
    return "untested"


def node_delay(node: Mapping[str, Any] | None) -> int | None:
    if not isinstance(node, Mapping):
        return None
    history = node.get("history")
    if isinstance(history, list) and history:
        last = history[-1]
        if isinstance(last, Mapping):
            try:
                delay = int(last.get("delay") or 0)
            except (TypeError, ValueError):
                return None
            return delay if delay > 0 else None
    return None


def summarize_group(
    name: str,
    group: Mapping[str, Any],
    nodes: Mapping[str, Mapping[str, Any]],
    *,
    include_members: bool = True,
    max_members: int = 200,
) -> dict[str, Any]:
    members = group.get("all")
    if not isinstance(members, list):
        members = []
    counts: Counter[str] = Counter()
    for member in members:
        if member in nodes:
            counts[node_health(nodes[member])] += 1
    member_items = [
        {
            "name": member,
            "health": node_health(nodes.get(member)),
            "delay": node_delay(nodes.get(member)),
        }
        for member in members[: max(0, int(max_members))]
    ]
    return {
        "name": name,
        "type": str(group.get("type") or "Unknown"),
        "now": group.get("now"),
        "member_count": len(members),
        "alive_count": counts["alive"],
        "untested_count": counts["untested"],
        "failed_count": counts["failed"],
        "disabled_count": counts["disabled"],
        "test_url": group.get("testUrl") or "",
        "interval": group.get("interval"),
        "strategy": group.get("strategy"),
        "hash_key": group.get("hashKey") or group.get("hash-key"),
        "members": member_items if include_members else [],
        "members_truncated": bool(include_members and len(members) > len(member_items)),
    }


_MIHOMO_GROUP_TYPES = {"Selector", "URLTest", "Fallback", "LoadBalance", "Relay"}


def is_group(node: Mapping[str, Any] | None) -> bool:
    return isinstance(node, Mapping) and node.get("type") in _MIHOMO_GROUP_TYPES


def merge_nodes(
    proxies: Mapping[str, Mapping[str, Any]],
    providers: Mapping[str, Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    nodes: dict[str, Mapping[str, Any]] = {}
    for name, node in proxies.items():
        if not is_group(node):
            nodes[str(name)] = node
    for provider in providers.values():
        for node in provider.get("proxies") or []:
            if isinstance(node, Mapping) and node.get("name"):
                nodes[str(node["name"])] = node
    return nodes


def listener_country(name: str, explicit: Any = None) -> str:
    code = normalize_country(explicit)
    if code:
        return code
    suffix = str(name or "").rsplit("-", 1)[-1].rsplit("_", 1)[-1].lower()
    aliases = {
        "uk": "GB",
        "us": "US",
        "de": "DE",
        "fr": "FR",
        "it": "IT",
        "es": "ES",
        "eu": "EU",
        "all": "",
    }
    return aliases.get(suffix, normalize_country(suffix))


def _in_name_target(rules: Iterable[Any], listener: str) -> str | None:
    for raw in rules:
        if not isinstance(raw, str):
            continue
        parts = [part.strip() for part in raw.split(",")]
        if len(parts) >= 3 and parts[0].upper() == "IN-NAME" and parts[1] == listener:
            return parts[2]
    return None


def map_listeners(
    listeners: Iterable[Mapping[str, Any]],
    rules: Iterable[Any],
) -> list[dict[str, Any]]:
    mapped: list[dict[str, Any]] = []
    for listener in listeners:
        if not isinstance(listener, Mapping):
            continue
        name = str(listener.get("name") or "")
        explicit = listener.get("proxy")
        if explicit:
            bound_group = str(explicit)
            mapping: ListenerMapping = "bound"
        else:
            target = _in_name_target(rules, name)
            if target:
                bound_group = target
                mapping = "rule"
            else:
                bound_group = None
                mapping = "rules"
        try:
            port = int(listener.get("port") or 0)
        except (TypeError, ValueError):
            port = 0
        mapped.append(
            {
                "name": name,
                "port": port,
                "protocol": str(listener.get("type") or "mixed"),
                "listen": str(listener.get("listen") or ""),
                "udp": bool(listener.get("udp")),
                "country": listener_country(name, listener.get("country")),
                "bound_group": bound_group,
                "mapping": mapping,
                "active_connections": 0,
            }
        )
    return mapped


def normalize_subscription(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, Mapping) or not value:
        return None
    normalized: dict[str, Any] = {}
    for key, item in value.items():
        lowered = str(key).strip().lower()
        if lowered not in {"upload", "download", "total", "expire"}:
            continue
        if lowered == "expire":
            parsed = parse_datetime(item)
            normalized["expire"] = isoformat(parsed) if parsed else (str(item) if item else None)
        else:
            try:
                normalized[lowered] = int(item)
            except (TypeError, ValueError):
                normalized[lowered] = None
    return normalized or None


def provider_freshness(
    updated_at: Any,
    interval_seconds: int | None,
    now: datetime | None = None,
) -> str:
    parsed = parse_datetime(updated_at)
    if parsed is None:
        return "unknown"
    current = now or utc_now()
    interval = int(interval_seconds or 86400)
    age = (current - parsed).total_seconds()
    if age < 0:
        return "fresh"
    return "fresh" if age <= interval * 1.5 else "stale"


def compute_traffic(
    previous: TrafficSample | None,
    current: TrafficSample,
) -> dict[str, Any]:
    download_rate = None
    upload_rate = None
    if previous is not None:
        elapsed = (current.sampled_at - previous.sampled_at).total_seconds()
        if elapsed > 0:
            download_delta = current.download_total - previous.download_total
            upload_delta = current.upload_total - previous.upload_total
            if download_delta >= 0 and upload_delta >= 0:
                download_rate = download_delta / elapsed
                upload_rate = upload_delta / elapsed
    return {
        "download_total": current.download_total,
        "upload_total": current.upload_total,
        "download_rate": download_rate,
        "upload_rate": upload_rate,
        "sampled_at": isoformat(current.sampled_at),
    }


def webshare_proxy_model(item: Mapping[str, Any]) -> dict[str, Any]:
    address = str(item.get("proxy_address") or item.get("address") or "")
    try:
        port = int(item.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    last_verified = parse_datetime(item.get("last_verification"))
    return {
        "id": str(item.get("id") or ""),
        "address": mask_proxy_address(address),
        "port": port,
        "country": normalize_country(item.get("country_code")),
        "city": str(item.get("city_name") or ""),
        "asn": str(item.get("asn_name") or ""),
        "asn_number": item.get("asn_number"),
        "valid": bool(item.get("valid")),
        "last_verification": isoformat(last_verified),
        "raw_address": address,
    }


def webshare_group_summaries(proxies: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    items = list(proxies)
    total = len(items)
    summaries: list[dict[str, Any]] = []
    for key in WEBSHARE_GROUP_ORDER:
        members = [
            item
            for item in items
            if key in webshare_group_keys(item.get("country") or item.get("country_code"))
        ]
        valid = sum(1 for item in members if item.get("valid"))
        last_values = [
            parse_datetime(item.get("last_verification"))
            for item in members
            if item.get("last_verification")
        ]
        last_values = [value for value in last_values if value is not None]
        cities = Counter(
            str(item.get("city") or "").strip()
            for item in members
            if str(item.get("city") or "").strip()
        )
        asns = {
            str(item.get("asn") or "").strip()
            for item in members
            if str(item.get("asn") or "").strip()
        }
        summaries.append(
            {
                "key": key,
                "label": WEBSHARE_GROUP_LABELS[key],
                "countries": sorted(
                    {
                        normalize_country(item.get("country") or item.get("country_code"))
                        for item in members
                        if normalize_country(item.get("country") or item.get("country_code"))
                    }
                ),
                "total": len(members),
                "valid": valid,
                "share": (len(members) / total) if total else 0.0,
                "last_verification": isoformat(max(last_values)) if last_values else None,
                "cities": dict(cities.most_common(8)),
                "asn_count": len(asns),
            }
        )
    return summaries


def drift_summary(
    instance_proxies: Iterable[Mapping[str, Any]],
    pool_proxies: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    def key(address: Any, port: Any) -> tuple[str, int]:
        try:
            return str(address or "").strip(), int(port or 0)
        except (TypeError, ValueError):
            return str(address or "").strip(), 0

    instance = {key(item.get("server"), item.get("port")) for item in instance_proxies}
    pool = {
        key(item.get("raw_address") or item.get("proxy_address"), item.get("port"))
        for item in pool_proxies
    }
    instance.discard(("", 0))
    pool.discard(("", 0))
    return {
        "instance_count": len(instance),
        "pool_count": len(pool),
        "missing_in_instance": [
            {"address": mask_proxy_address(address), "port": port}
            for address, port in sorted(pool - instance)[:20]
        ],
        "missing_in_pool": [
            {"address": mask_proxy_address(address), "port": port}
            for address, port in sorted(instance - pool)[:20]
        ],
        "missing_in_instance_count": len(pool - instance),
        "missing_in_pool_count": len(instance - pool),
    }


@dataclass
class TrafficSample:
    sampled_at: datetime
    download_total: int
    upload_total: int


@dataclass
class ListenerInfo:
    name: str
    port: int
    protocol: str = "mixed"
    listen: str = ""
    udp: bool = False
    country: str = ""
    bound_group: str | None = None
    mapping: ListenerMapping = "unknown"
    active_connections: int = 0


@dataclass
class InstanceInfo:
    id: str
    label: str
    controller: str
    status: str = "unknown"
    kind: str = "mihomo"
    client: str = ""
    pid: int | None = None
    config_path: str = ""
    home: str = ""
    binary_path: str = ""
    mixed_port: int | None = None
    version: str = ""
    meta: bool = False
    listeners: list[ListenerInfo] = field(default_factory=list)
    provider_intervals: dict[str, int | None] = field(default_factory=dict)
    last_seen: datetime | None = None
    last_error: str = ""
    source: str = "discovered"
    secret: str = field(default="", repr=False)


@dataclass
class InstanceSnapshot:
    instance: InstanceInfo
    mode: str = ""
    allow_lan: bool = False
    tun_enabled: bool = False
    groups: list[dict[str, Any]] = field(default_factory=list)
    providers: list[dict[str, Any]] = field(default_factory=list)
    nodes: dict[str, Mapping[str, Any]] = field(default_factory=dict)
    traffic: dict[str, Any] = field(default_factory=dict)
    traffic_history: list[dict[str, Any]] = field(default_factory=list)
    connections: list[dict[str, Any]] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)
    collected_at: datetime = field(default_factory=utc_now)


@dataclass
class WebshareSettings:
    api_key: str = field(default="", repr=False)
    download_url: str = field(default="", repr=False)
    outbound_proxy: str = field(default="", repr=False)
    # Effective ordered candidate chain (list wins over the legacy single
    # outbound_proxy; env fills in only when neither is configured).
    outbound_proxies: list[str] = field(default_factory=list)
    refresh_interval: int = 900
    health_check_interval: int = 0
    health_check_url: str = DEFAULT_HEALTH_CHECK_URL
    health_expected_status: int = 204
    health_failure_threshold: int = HEALTH_FAILURE_DISABLED
    block_trackers: bool = True
    enabled: bool = True
    source: str = "none"

    def masked(self) -> dict[str, Any]:
        return {
            "configured": bool(self.api_key or self.download_url),
            "api_key_masked": mask_secret(self.api_key),
            "download_url_masked": mask_download_url(self.download_url),
            "outbound_proxy_masked": mask_url_credentials(self.outbound_proxy),
            "outbound_proxies": [
                mask_url_credentials(item) for item in self.outbound_proxies
            ],
            "refresh_interval": self.refresh_interval,
            "health_check_interval": self.health_check_interval,
            "health_check_url": self.health_check_url,
            "health_expected_status": self.health_expected_status,
            "health_failure_threshold": self.health_failure_threshold,
            "block_trackers": self.block_trackers,
            "enabled": self.enabled,
            "source": self.source,
        }
