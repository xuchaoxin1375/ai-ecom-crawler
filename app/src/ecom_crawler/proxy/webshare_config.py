"""Generate mihomo config and file provider from the Webshare node list.

The generated setup follows the listener-per-country pattern used by
learnProxy: every country has a ``load-balance`` group fed by one file
provider, and a mixed listener binds directly to that group. The main config
is stable; changing nodes only rewrites the provider file.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .models import ProxyError, normalize_country

PROVIDER_NAME = "webshare"
PROVIDER_FILENAME = "webshare-provider.yaml"
CONFIG_FILENAME = "config.yaml"
RUNTIME_CONFIG_FILENAME = "webshare.generated.yaml"
STATE_FILENAME = "state.json"
BACKUP_DIRNAME = "backups"
HEALTH_URL = "https://www.gstatic.com/generate_204"
HEALTH_INTERVAL = 86400
HEALTH_TIMEOUT_MS = 5000
HEALTH_EXPECTED_STATUS = 204
DEFAULT_MIXED_PORT = 17397
DEFAULT_CONTROLLER = "127.0.0.1:19397"
MAX_BACKUPS = 10


@dataclass(frozen=True)
class WebshareGroupPlan:
    key: str
    name: str
    label: str
    port: int
    countries: tuple[str, ...]
    filter: str = ""


# Compact dedicated band. learnProxy allocates a full 100-port band per
# profile (+0 all, +10 eu, +11... countries); this instance only needs the six
# countries present in the current Webshare plan, so the band stays compact.
GROUP_PLANS: tuple[WebshareGroupPlan, ...] = (
    WebshareGroupPlan("all", "WEBSHARE-ALL", "全部", 17400, ()),
    WebshareGroupPlan("us", "WEBSHARE-US", "美国", 17401, ("US",), "ws-us-"),
    WebshareGroupPlan(
        "eu",
        "WEBSHARE-EU",
        "欧洲",
        17402,
        ("GB", "DE", "FR", "IT", "ES"),
        "ws-(gb|de|fr|it|es)-",
    ),
    WebshareGroupPlan("gb", "WEBSHARE-GB", "英国", 17403, ("GB",), "ws-gb-"),
    WebshareGroupPlan("de", "WEBSHARE-DE", "德国", 17404, ("DE",), "ws-de-"),
    WebshareGroupPlan("fr", "WEBSHARE-FR", "法国", 17405, ("FR",), "ws-fr-"),
    WebshareGroupPlan("es", "WEBSHARE-ES", "西班牙", 17406, ("ES",), "ws-es-"),
    WebshareGroupPlan("it", "WEBSHARE-IT", "意大利", 17407, ("IT",), "ws-it-"),
)


@dataclass(frozen=True)
class GeneratedWebshareConfig:
    provider: dict[str, Any]
    config: dict[str, Any]
    provider_text: str
    config_text: str
    summary: dict[str, Any]


def yaml_dump(data: Mapping[str, Any]) -> str:
    return yaml.safe_dump(
        dict(data),
        allow_unicode=True,
        sort_keys=False,
        default_flow_style=False,
    )


def _country_of(proxy: Mapping[str, Any]) -> str:
    return normalize_country(proxy.get("country") or proxy.get("country_code")) or "XX"


def _provider_node(
    proxy: Mapping[str, Any],
    credential: Mapping[str, Any],
    *,
    name: str,
) -> dict[str, Any] | None:
    address = str(
        credential.get("address")
        or proxy.get("raw_address")
        or proxy.get("proxy_address")
        or proxy.get("address")
        or ""
    ).strip()
    try:
        port = int(credential.get("port") or proxy.get("port") or 0)
    except (TypeError, ValueError):
        port = 0
    username = str(credential.get("username") or "").strip()
    password = str(credential.get("password") or "")
    if not address or not 1 <= port <= 65535 or not username:
        return None
    return {
        "name": name,
        "type": "http",
        "server": address,
        "port": port,
        "username": username,
        "password": password,
        "udp": False,
    }


def build_provider_nodes(
    pool: Mapping[str, Any],
    credentials: Mapping[str, Mapping[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, int], list[str], list[dict[str, str]]]:
    """Return provider nodes, per-country counts, warnings and skipped nodes.

    Node names are generated as ``ws-<cc>-<nnn>`` so country groups can use
    exact prefix filters instead of fuzzy matching arbitrary subscription names.
    """

    raw_proxies = pool.get("proxies")
    proxies: Iterable[Mapping[str, Any]] = (
        [item for item in raw_proxies if isinstance(item, Mapping)]
        if isinstance(raw_proxies, list)
        else []
    )
    candidates: list[tuple[str, str, int, Mapping[str, Any]]] = []
    skipped: list[dict[str, str]] = []
    for proxy in proxies:
        country = _country_of(proxy)
        proxy_id = str(proxy.get("id") or "").strip()
        credential = credentials.get(proxy_id)
        if not isinstance(credential, Mapping):
            skipped.append(
                {
                    "id": proxy_id,
                    "country": country,
                    "reason": "缺少账号口令",
                }
            )
            continue
        try:
            address = str(
                credential.get("address")
                or proxy.get("raw_address")
                or proxy.get("proxy_address")
                or ""
            ).strip()
            port = int(credential.get("port") or proxy.get("port") or 0)
        except (TypeError, ValueError):
            address, port = "", 0
        candidates.append(
            (
                country,
                address,
                port,
                {
                    "proxy": proxy,
                    "credential": credential,
                },
            )
        )

    # Stable names keep provider refreshes/rollbacks comparable.
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))

    nodes: list[dict[str, Any]] = []
    counts: dict[str, int] = {}
    seen: set[tuple[str, int]] = set()
    for country, address, port, item in candidates:
        key = (address, port)
        if key in seen:
            skipped.append(
                {
                    "id": str(item["proxy"].get("id") or ""),
                    "country": country,
                    "reason": "地址和端口重复",
                }
            )
            continue
        index = counts.get(country, 0) + 1
        name = f"ws-{country.lower()}-{index:03d}"
        node = _provider_node(
            item["proxy"], item["credential"], name=name
        )
        if node is None:
            skipped.append(
                {
                    "id": str(item["proxy"].get("id") or ""),
                    "country": country,
                    "reason": "地址、端口或账号无效",
                }
            )
            continue
        seen.add(key)
        nodes.append(node)
        counts[country] = index

    warnings: list[str] = []
    if not nodes:
        raise ProxyError(
            "WEBSHARE_CONFIG_EMPTY",
            "Webshare 池没有可用于生成 provider 的节点，请重新拉取节点",
            409,
        )
    if skipped:
        warnings.append(f"{len(skipped)} 个节点缺少凭据、地址或重复，已跳过")
    return nodes, counts, warnings, skipped


def build_group_entries(
    nodes_by_country: Mapping[str, int],
    *,
    total: int,
    health_check_interval: int = HEALTH_INTERVAL,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[str]]:
    groups: list[dict[str, Any]] = []
    listeners: list[dict[str, Any]] = []
    summaries: list[dict[str, Any]] = []
    warnings: list[str] = []
    interval = max(0, int(health_check_interval))
    for plan in GROUP_PLANS:
        if plan.key == "all":
            count = total
        else:
            count = sum(nodes_by_country.get(code, 0) for code in plan.countries)
        if count <= 0:
            warnings.append(f"{plan.name} 没有节点，已跳过该组和端口 {plan.port}")
            continue
        group: dict[str, Any] = {
            "name": plan.name,
            "type": "load-balance",
            "strategy": "round-robin",
            "use": [PROVIDER_NAME],
            "url": HEALTH_URL,
            "interval": interval,
            "expected-status": HEALTH_EXPECTED_STATUS,
        }
        if plan.filter:
            group["filter"] = plan.filter
        groups.append(group)
        listener = {
            "name": f"webshare-{plan.key}",
            "type": "mixed",
            "port": plan.port,
            "listen": "127.0.0.1",
            "udp": False,
            "proxy": plan.name,
        }
        listeners.append(listener)
        summaries.append(
            {
                "key": plan.key,
                "name": plan.name,
                "label": plan.label,
                "port": plan.port,
                "countries": list(plan.countries),
                "filter": plan.filter,
                "nodes": count,
            }
        )
    return groups, listeners, summaries, warnings


def build_config(
    *,
    provider_reference: str,
    groups: list[dict[str, Any]],
    listeners: list[dict[str, Any]],
    mixed_port: int,
    controller: str,
    secret: str = "",
    health_check_interval: int = HEALTH_INTERVAL,
    external_ui: str = "",
) -> dict[str, Any]:
    interval = max(0, int(health_check_interval))
    config: dict[str, Any] = {
        "mixed-port": int(mixed_port),
        "allow-lan": False,
        "bind-address": "127.0.0.1",
        "mode": "rule",
        "log-level": "warning",
        "ipv6": False,
        "external-controller": controller,
    }
    if secret:
        config["secret"] = secret
    if external_ui:
        config["external-ui"] = str(external_ui)
    config["proxy-providers"] = {
        PROVIDER_NAME: {
            "type": "file",
            "path": provider_reference,
            "health-check": {
                "enable": interval > 0,
                "url": HEALTH_URL,
                "interval": interval,
                "timeout": HEALTH_TIMEOUT_MS,
                "expected-status": HEALTH_EXPECTED_STATUS,
                "lazy": False,
            },
        }
    }
    config["proxy-groups"] = groups
    config["rules"] = ["MATCH,WEBSHARE-ALL"]
    config["listeners"] = listeners
    return config


def _hash_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def build_generated_config(
    pool: Mapping[str, Any],
    credentials: Mapping[str, Mapping[str, Any]],
    *,
    provider_path: Path,
    provider_reference: str | None = None,
    mixed_port: int = DEFAULT_MIXED_PORT,
    controller: str = DEFAULT_CONTROLLER,
    secret: str = "",
    health_check_interval: int = HEALTH_INTERVAL,
    external_ui: str = "",
) -> GeneratedWebshareConfig:
    nodes, nodes_by_country, warnings, skipped = build_provider_nodes(
        pool, credentials
    )
    interval = max(0, int(health_check_interval))
    groups, listeners, group_summaries, group_warnings = build_group_entries(
        nodes_by_country, total=len(nodes), health_check_interval=interval
    )
    warnings.extend(group_warnings)
    provider = {"proxies": nodes}
    config = build_config(
        provider_reference=(
            provider_reference or provider_path.as_posix()
        ),
        groups=groups,
        listeners=listeners,
        mixed_port=mixed_port,
        controller=controller,
        secret=secret,
        health_check_interval=interval,
        external_ui=external_ui,
    )
    provider_text = yaml_dump(provider)
    config_text = yaml_dump(config)
    summary = {
        "provider_nodes": len(nodes),
        "by_country": dict(sorted(nodes_by_country.items())),
        "groups": group_summaries,
        "listeners": listeners,
        "mixed_port": int(mixed_port),
        "controller": controller,
        "health_check_interval": interval,
        "external_ui": str(external_ui or ""),
        "provider_path": provider_path.as_posix(),
        "config_hash": _hash_text(config_text),
        "provider_hash": _hash_text(provider_text),
        "warnings": warnings,
        "skipped": skipped[:20],
    }
    return GeneratedWebshareConfig(
        provider=provider,
        config=config,
        provider_text=provider_text,
        config_text=config_text,
        summary=summary,
    )
