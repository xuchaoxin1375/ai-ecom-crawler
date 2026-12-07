"""Monitoring service with in-memory caches and explicit control actions."""

from __future__ import annotations

import json
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import httpx2

from .discovery import discover_instances
from .mihomo import (
    MihomoClient,
    build_groups,
    connection_summaries,
    instance_traffic,
    listener_connection_counts,
    provider_summaries,
)
from .models import (
    InstanceInfo,
    InstanceSnapshot,
    ListenerInfo,
    ProxyError,
    TrafficSample,
    isoformat,
    utc_now,
)
from .settings import ManualInstance, ProxySettingsStore
from .webshare import WebshareClient, build_pool, parse_download_list

DISCOVERY_TTL_SECONDS = 60.0
STRUCTURE_TTL_SECONDS = 15.0
TRAFFIC_TTL_SECONDS = 4.0
MAX_TRAFFIC_SAMPLES = 120
MAX_CONNECTIONS = 200
WEBSHARE_MAX_PUBLIC_PROXIES = 200


class ProxyMonitor:
    def __init__(
        self,
        data_dir: Path | str,
        *,
        discovery_fn: Callable[..., list[InstanceInfo]] = discover_instances,
        mihomo_factory: Callable[..., MihomoClient] = MihomoClient,
        webshare_factory: Callable[..., WebshareClient] = WebshareClient,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.proxy_dir = self.data_dir / "proxy"
        self.settings = ProxySettingsStore(self.proxy_dir / "proxy-sources.json")
        self.audit_path = self.proxy_dir / "audit.ndjson"
        self._discovery_fn = discovery_fn
        self._mihomo_factory = mihomo_factory
        self._webshare_factory = webshare_factory
        self._lock = threading.RLock()
        self._discovery_lock = threading.Lock()
        self._instance_locks: dict[str, threading.Lock] = {}
        self._instances: dict[str, InstanceInfo] = {}
        self._discovered_at = 0.0
        self._structures: dict[str, dict[str, Any]] = {}
        self._snapshots: dict[str, InstanceSnapshot] = {}
        self._traffic: dict[str, TrafficSample] = {}
        self._traffic_history: dict[str, deque[dict[str, Any]]] = {}
        self._webshare_pool: dict[str, Any] | None = None
        self._webshare_at = 0.0
        self._webshare_error: dict[str, str] | None = None

    # ------------------------------------------------------------------
    # Discovery and instance reads
    # ------------------------------------------------------------------
    def _instance_lock(self, instance_id: str) -> threading.Lock:
        with self._lock:
            return self._instance_locks.setdefault(instance_id, threading.Lock())

    def discover(self, *, force: bool = False) -> list[InstanceInfo]:
        now = time.monotonic()
        with self._discovery_lock:
            with self._lock:
                if not force and now - self._discovered_at < DISCOVERY_TTL_SECONDS:
                    return list(self._instances.values())
            manual = self.settings.manual_instances()
            discovered = list(self._discovery_fn(manual))
            if discovered:
                with ThreadPoolExecutor(max_workers=min(4, len(discovered))) as pool:
                    list(pool.map(self._probe_instance, discovered))
            with self._lock:
                self._instances = {item.id: item for item in discovered}
                if discovered:
                    self._discovered_at = time.monotonic()
                else:
                    # A transient process-scan miss must not hide every proxy
                    # for a full discovery window; retry shortly.
                    self._discovered_at = (
                        time.monotonic() - DISCOVERY_TTL_SECONDS + 5.0
                    )
                live_ids = set(self._instances)
                self._structures = {
                    key: value for key, value in self._structures.items() if key in live_ids
                }
                return list(self._instances.values())

    def _probe_instance(self, instance: InstanceInfo) -> None:
        client = self._mihomo_factory(instance.controller, instance.secret, timeout=1.5)
        try:
            version = client.version()
            instance.version = str(version.get("version") or "")
            instance.meta = bool(version.get("meta"))
            instance.status = "online"
            instance.last_seen = utc_now()
            instance.last_error = ""
        except ProxyError as exc:
            instance.status = "offline"
            instance.last_error = exc.message
        finally:
            client.close()

    def _get_instance(self, instance_id: str) -> InstanceInfo:
        self.discover()
        with self._lock:
            instance = self._instances.get(instance_id)
        if instance is None:
            raise ProxyError("PROXY_INSTANCE_NOT_FOUND", "代理实例不存在", 404)
        return instance

    def list_instances(self, *, refresh: bool = False) -> list[dict[str, Any]]:
        instances = self.discover(force=refresh)
        return [self._public_instance(instance) for instance in instances]

    def overview(self) -> dict[str, Any]:
        instances = self.discover()
        public_instances: list[dict[str, Any]] = []
        errors: dict[str, str] = {}
        total_rate_down = 0.0
        total_rate_up = 0.0
        total_connections = 0
        for instance in instances:
            try:
                snapshot = self.snapshot(instance.id)
                public_instances.append(snapshot["instance"] | {
                    "download_rate": snapshot.get("traffic", {}).get("download_rate"),
                    "upload_rate": snapshot.get("traffic", {}).get("upload_rate"),
                    "active_connections": snapshot.get("traffic", {}).get("active_connections", 0),
                })
                total_rate_down += float(snapshot.get("traffic", {}).get("download_rate") or 0)
                total_rate_up += float(snapshot.get("traffic", {}).get("upload_rate") or 0)
                total_connections += int(snapshot.get("traffic", {}).get("active_connections") or 0)
                if snapshot.get("errors"):
                    errors.update({f"{instance.id}.{key}": value for key, value in snapshot["errors"].items()})
            except ProxyError as exc:
                errors[instance.id] = exc.message
                public_instances.append(
                    self._public_instance(instance) | {
                        "download_rate": None,
                        "upload_rate": None,
                        "active_connections": 0,
                    }
                )
        online = sum(1 for item in public_instances if item["status"] == "online")
        webshare = self._webshare_summary_if_cached()
        return {
            "instances": public_instances,
            "totals": {
                "instances": len(public_instances),
                "online": online,
                "active_connections": total_connections,
                "download_rate": total_rate_down,
                "upload_rate": total_rate_up,
            },
            "webshare": webshare,
            "errors": errors,
            "discovered_at": isoformat(utc_now()),
        }

    def snapshot(self, instance_id: str, *, force: bool = False) -> dict[str, Any]:
        instance = self._get_instance(instance_id)
        lock = self._instance_lock(instance_id)
        with lock:
            return self._snapshot_locked(instance, force=force)

    def _snapshot_locked(self, instance: InstanceInfo, *, force: bool) -> dict[str, Any]:
        previous = self._snapshots.get(instance.id)
        now = time.monotonic()
        structure = self._structures.get(instance.id)
        errors: dict[str, str] = {}
        if force:
            structure = None
        if structure is not None and now - structure["at"] <= STRUCTURE_TTL_SECONDS:
            version = structure["version"]
            configs = structure["configs"]
            proxies = structure["proxies"]
            providers = structure["providers"]
        else:
            client = self._mihomo_factory(instance.controller, instance.secret, timeout=2.0)
            try:
                try:
                    version = client.version()
                except ProxyError as exc:
                    instance.status = "offline"
                    instance.last_error = exc.message
                    if previous is not None:
                        previous.errors["version"] = exc.message
                        return self._public_snapshot(previous)
                    raise
                try:
                    configs = client.configs()
                except ProxyError as exc:
                    errors["configs"] = exc.message
                    configs = (structure or {}).get("configs") or {}
                try:
                    proxies = client.proxies()
                except ProxyError as exc:
                    errors["proxies"] = exc.message
                    proxies = (structure or {}).get("proxies") or {}
                try:
                    providers = client.providers()
                except ProxyError as exc:
                    errors["providers"] = exc.message
                    providers = (structure or {}).get("providers") or {}
            finally:
                client.close()
            structure = {
                "at": now,
                "version": version,
                "configs": configs,
                "proxies": proxies,
                "providers": providers,
            }
            with self._lock:
                self._structures[instance.id] = structure
        instance.version = str(version.get("version") or instance.version)
        instance.meta = bool(version.get("meta", instance.meta))
        instance.status = "degraded" if errors else "online"
        instance.last_error = next(iter(errors.values()), "")
        if not errors:
            instance.last_seen = utc_now()

        connections_payload: dict[str, Any] = {}
        connections_error: str | None = None
        previous_traffic = self._traffic.get(instance.id)
        cached_traffic_at = previous_traffic.sampled_at if previous_traffic else None
        use_cached_traffic = (
            not force
            and cached_traffic_at is not None
            and (utc_now() - cached_traffic_at).total_seconds() < TRAFFIC_TTL_SECONDS
        )
        if use_cached_traffic and previous is not None:
            connections_payload = {
                "download_total": previous.traffic.get("download_total", 0),
                "upload_total": previous.traffic.get("upload_total", 0),
                "connections": [],
            }
            connections = previous.connections
            traffic = previous.traffic
        else:
            client = self._mihomo_factory(instance.controller, instance.secret, timeout=3.0)
            try:
                try:
                    connections_payload = client.connections()
                except ProxyError as exc:
                    connections_error = exc.message
                    errors["connections"] = exc.message
                    connections_payload = {}
            finally:
                client.close()
            if connections_payload:
                connection_payload = connection_summaries(connections_payload, limit=MAX_CONNECTIONS)
                connections = connection_payload["items"]
                traffic, sample = instance_traffic(connection_payload, previous_traffic)
                traffic["active_connections"] = connection_payload["active_count"]
                with self._lock:
                    self._traffic[instance.id] = sample
                    history = self._traffic_history.setdefault(
                        instance.id, deque(maxlen=MAX_TRAFFIC_SAMPLES)
                    )
                    history.append(
                        {
                            "sampled_at": traffic.get("sampled_at"),
                            "download_rate": traffic.get("download_rate"),
                            "upload_rate": traffic.get("upload_rate"),
                            "download_total": traffic.get("download_total"),
                            "upload_total": traffic.get("upload_total"),
                            "active_connections": traffic.get("active_connections"),
                        }
                    )
            else:
                connections = previous.connections if previous is not None else []
                traffic = previous.traffic if previous is not None else {}
        if connections_error:
            errors["connections"] = connections_error

        groups, _nodes = build_groups(proxies, providers)
        provider_list = provider_summaries(
            providers.get("providers") if isinstance(providers.get("providers"), Mapping) else {},
            provider_intervals=instance.provider_intervals,
            now=utc_now(),
        )
        listener_counts = listener_connection_counts(connections)
        listeners = [
            replace(listener, active_connections=listener_counts.get(listener.name, 0))
            for listener in instance.listeners
        ]
        traffic_history = list(self._traffic_history.get(instance.id) or [])
        snapshot = InstanceSnapshot(
            instance=replace(instance, listeners=listeners),
            mode=str(configs.get("mode") or ""),
            allow_lan=bool(configs.get("allow-lan")),
            tun_enabled=bool((configs.get("tun") or {}).get("enable"))
            if isinstance(configs.get("tun"), Mapping)
            else False,
            groups=groups,
            providers=provider_list,
            traffic=traffic,
            traffic_history=traffic_history,
            connections=connections,
            errors=errors,
            collected_at=utc_now(),
        )
        snapshot.instance = instance
        with self._lock:
            self._snapshots[instance.id] = snapshot
        return self._public_snapshot(snapshot, listeners=listeners)

    def group(self, instance_id: str, group_name: str) -> dict[str, Any]:
        instance = self._get_instance(instance_id)
        with self._lock:
            structure = self._structures.get(instance.id)
        if structure is not None:
            proxies = structure.get("proxies") or {}
            providers = structure.get("providers") or {}
        else:
            client = self._mihomo_factory(instance.controller, instance.secret, timeout=2.0)
            try:
                proxies = client.proxies()
                providers = client.providers()
            finally:
                client.close()
        groups, _nodes = build_groups(
            proxies,
            providers,
            include_members=True,
            max_members=500,
        )
        match = next((item for item in groups if item["name"] == group_name), None)
        if match is None:
            raise ProxyError("PROXY_TARGET_NOT_FOUND", f"分组不存在：{group_name}", 404)
        return {"instance_id": instance_id, "group": match}

    def connections(self, instance_id: str, *, limit: int = MAX_CONNECTIONS) -> dict[str, Any]:
        snapshot = self.snapshot(instance_id)
        items = snapshot.get("connections") or []
        return {
            "instance_id": instance_id,
            "items": items[: max(1, min(int(limit), MAX_CONNECTIONS))],
            "active_count": snapshot.get("traffic", {}).get("active_connections", len(items)),
            "collected_at": snapshot.get("collected_at"),
            "errors": snapshot.get("errors", {}),
        }

    # ------------------------------------------------------------------
    # Controls
    # ------------------------------------------------------------------
    def action(self, instance_id: str, payload: Mapping[str, Any]) -> dict[str, Any]:
        instance = self._get_instance(instance_id)
        action = str(payload.get("action") or "").strip()
        target = str(payload.get("target") or "").strip()
        group = str(payload.get("group") or "").strip()
        confirmation = bool(payload.get("confirmation"))
        reason = str(payload.get("reason") or "").strip()
        client = self._mihomo_factory(instance.controller, instance.secret, timeout=2.0)
        try:
            if action == "select":
                if not group or not target:
                    raise ProxyError("PROXY_TARGET_NOT_FOUND", "切换分组需要 group 和 target", 400)
                proxies = client.proxies().get("proxies") or {}
                group_data = proxies.get(group) if isinstance(proxies, Mapping) else None
                if not isinstance(group_data, Mapping):
                    raise ProxyError("PROXY_TARGET_NOT_FOUND", f"分组不存在：{group}", 404)
                if group_data.get("type") != "Selector":
                    raise ProxyError("PROXY_ACTION_UNSUPPORTED", f"{group} 不是 Selector 分组", 409)
                if target not in (group_data.get("all") or []):
                    raise ProxyError("PROXY_TARGET_NOT_FOUND", f"节点不在分组中：{target}", 404)
                client.select(group, target)
                result = {"group": group, "selected": target}
            elif action == "delay":
                if not target:
                    raise ProxyError("PROXY_TARGET_NOT_FOUND", "测速需要 target", 400)
                proxies = client.proxies().get("proxies") or {}
                node = proxies.get(target) if isinstance(proxies, Mapping) else None
                if isinstance(node, Mapping) and node.get("type") in {
                    "Selector",
                    "URLTest",
                    "Fallback",
                    "LoadBalance",
                    "Relay",
                }:
                    result = client.group_delay(target)
                else:
                    delay = client.delay(target, url=str(payload.get("url") or "") or "https://www.gstatic.com/generate_204", timeout_ms=int(payload.get("timeout_ms") or 5000))
                    result = {"delay": delay}
            elif action == "refresh_provider":
                if not target:
                    raise ProxyError("PROXY_TARGET_NOT_FOUND", "刷新订阅需要 target", 400)
                if not confirmation:
                    raise ProxyError("PROXY_CONFIRMATION_REQUIRED", "刷新订阅会消耗订阅流量，需要确认", 409)
                client.refresh_provider(target)
                result = {"provider": target}
            elif action == "close_connection":
                connection_id = str(payload.get("connection_id") or "").strip()
                if not connection_id:
                    raise ProxyError("PROXY_TARGET_NOT_FOUND", "关闭连接需要 connection_id", 400)
                client.close_connection(connection_id)
                result = {"connection_id": connection_id}
            elif action == "close_all_connections":
                if not confirmation:
                    raise ProxyError("PROXY_CONFIRMATION_REQUIRED", "关闭全部连接需要确认", 409)
                client.close_all_connections()
                result = {"closed": "all"}
            elif action == "set_mode":
                mode = str(payload.get("mode") or "").strip()
                if mode not in {"rule", "global", "direct"}:
                    raise ProxyError("PROXY_ACTION_UNSUPPORTED", "模式只支持 rule/global/direct", 400)
                if mode in {"global", "direct"} and not confirmation:
                    raise ProxyError("PROXY_CONFIRMATION_REQUIRED", f"切换到 {mode} 需要确认", 409)
                client.set_mode(mode)
                result = {"mode": mode}
            elif action == "apply_config":
                raise ProxyError("PROXY_ACTION_UNSUPPORTED", "配置应用在 P2 提供", 409)
            else:
                raise ProxyError("PROXY_ACTION_UNSUPPORTED", f"未知动作：{action}", 400)
        except ProxyError as exc:
            self._audit(instance, action, target or group, "error", exc.code, reason)
            raise
        finally:
            client.close()
        self._audit(instance, action, target or group, "ok", "", reason)
        with self._lock:
            self._snapshots.pop(instance.id, None)
            self._structures.pop(instance.id, None)
        return {"ok": True, "action": action, "result": result}

    # ------------------------------------------------------------------
    # Webshare
    # ------------------------------------------------------------------
    def settings_view(self) -> dict[str, Any]:
        with self._lock:
            return self.settings.masked()

    def manual_instances_view(self) -> list[dict[str, Any]]:
        with self._lock:
            return [item.masked() for item in self.settings.manual_instances()]

    def update_manual_instances(self, items: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        parsed = [
            ManualInstance(
                label=str(item.get("label") or ""),
                controller=str(item.get("controller") or ""),
                config_path=str(item.get("config_path") or ""),
                secret=str(item.get("secret") or ""),
            )
            for item in items
        ]
        with self._lock:
            saved = self.settings.save_manual_instances(parsed)
            self._discovered_at = 0.0
            return [item.masked() for item in saved]

    def update_webshare_settings(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        with self._lock:
            self.settings.update_webshare(
                api_key=payload.get("api_key") if "api_key" in payload else None,
                download_url=payload.get("download_url") if "download_url" in payload else None,
                outbound_proxy=payload.get("outbound_proxy") if "outbound_proxy" in payload else None,
                refresh_interval=payload.get("refresh_interval") if "refresh_interval" in payload else None,
                enabled=payload.get("enabled") if "enabled" in payload else None,
            )
            self._webshare_pool = None
            self._webshare_at = 0.0
            self._webshare_error = None
            return self.settings.masked()

    def test_webshare(self) -> dict[str, Any]:
        settings = self.settings.webshare()
        if not settings.api_key:
            raise ProxyError("WEBSHARE_NOT_CONFIGURED", "尚未配置 Webshare API key", 400)
        client = self._webshare_factory(
            settings.api_key,
            outbound_proxy=settings.outbound_proxy,
        )
        try:
            subscription = client.subscription()
            plan_id = str(subscription.get("plan") or "")
            plan = client.plan(plan_id) if plan_id else {}
            stats = client.stats(plan_id) if plan_id else {}
            return {
                "plan_id": plan_id,
                "subscription": subscription,
                "plan": plan,
                "stats": stats,
            }
        finally:
            client.close()

    def webshare_view(self, *, force: bool = False) -> dict[str, Any]:
        settings = self.settings.webshare()
        configured = bool(settings.api_key or settings.download_url)
        if not configured:
            return {
                "configured": False,
                "settings": settings.masked(),
                "pool": None,
                "error": None,
            }
        now = time.monotonic()
        ttl = max(60, settings.refresh_interval)
        with self._lock:
            if not force and self._webshare_pool is not None and now - self._webshare_at <= ttl:
                return {
                    "configured": True,
                    "settings": settings.masked(),
                    "pool": self._public_webshare(self._webshare_pool),
                    "error": self._webshare_error,
                }
        try:
            pool = self._fetch_webshare(settings)
        except ProxyError as exc:
            with self._lock:
                cached = self._public_webshare(self._webshare_pool) if self._webshare_pool else None
                self._webshare_error = {"code": exc.code, "message": exc.message}
            return {
                "configured": True,
                "settings": settings.masked(),
                "pool": cached,
                "error": self._webshare_error,
            }
        with self._lock:
            self._webshare_pool = pool
            self._webshare_at = time.monotonic()
            self._webshare_error = None
        return {
            "configured": True,
            "settings": settings.masked(),
            "pool": self._public_webshare(pool),
            "error": None,
        }

    def _fetch_webshare(self, settings: Any) -> dict[str, Any]:
        if settings.api_key:
            client = self._webshare_factory(
                settings.api_key,
                outbound_proxy=settings.outbound_proxy,
            )
            try:
                return client.snapshot()
            finally:
                client.close()
        text = self._fetch_download_list(settings.download_url, settings.outbound_proxy)
        raw = parse_download_list(text)
        return build_pool(raw, source="download", fetched_at=utc_now())

    def _fetch_download_list(self, url: str, outbound_proxy: str) -> str:
        if not url:
            raise ProxyError("WEBSHARE_NOT_CONFIGURED", "尚未配置 Webshare 名单 URL", 400)
        proxy = outbound_proxy or None
        try:
            with httpx2.Client(
                proxy=proxy,
                timeout=httpx2.Timeout(20.0, connect=10.0),
                trust_env=False,
            ) as client:
                response = client.get(url)
        except httpx2.TimeoutException as exc:
            raise ProxyError("WEBSHARE_TIMEOUT", "Webshare 名单请求超时", 504) from exc
        except httpx2.HTTPError as exc:
            raise ProxyError("WEBSHARE_API_ERROR", f"Webshare 名单不可达：{type(exc).__name__}", 503) from exc
        if response.status_code == 401:
            raise ProxyError("WEBSHARE_AUTH_ERROR", "Webshare 名单 token 无效", 401)
        if response.status_code == 402:
            raise ProxyError("WEBSHARE_BANDWIDTH_LIMIT", "Webshare 返回 402", 402)
        if response.status_code >= 400:
            raise ProxyError("WEBSHARE_API_ERROR", f"Webshare 名单返回 HTTP {response.status_code}", 502)
        return response.text

    def _public_webshare(self, pool: Mapping[str, Any] | None) -> dict[str, Any] | None:
        if pool is None:
            return None
        public = {key: value for key, value in pool.items() if not key.startswith("_")}
        proxies = public.get("proxies")
        if isinstance(proxies, list):
            public["proxies"] = proxies[:WEBSHARE_MAX_PUBLIC_PROXIES]
        return public

    def _webshare_summary_if_cached(self) -> dict[str, Any] | None:
        with self._lock:
            if self._webshare_pool is None:
                return None
            pool = self._webshare_pool
            return {
                "configured": True,
                "total": pool.get("total", 0),
                "valid": pool.get("valid", 0),
                "groups": pool.get("groups", []),
                "status": pool.get("status"),
                "fetched_at": pool.get("fetched_at"),
                "error": self._webshare_error,
            }

    # ------------------------------------------------------------------
    # Serialization and audit
    # ------------------------------------------------------------------
    def _public_instance(self, instance: InstanceInfo) -> dict[str, Any]:
        return {
            "id": instance.id,
            "label": instance.label,
            "controller": instance.controller,
            "status": instance.status,
            "kind": instance.kind,
            "client": instance.client,
            "pid": instance.pid,
            "mixed_port": instance.mixed_port,
            "version": instance.version,
            "meta": instance.meta,
            "listener_count": len(instance.listeners),
            "source": instance.source,
            "last_seen": isoformat(instance.last_seen),
            "last_error": instance.last_error,
            "secret_set": bool(instance.secret),
        }

    def _public_snapshot(
        self,
        snapshot: InstanceSnapshot,
        *,
        listeners: list[ListenerInfo] | None = None,
    ) -> dict[str, Any]:
        return {
            "instance": self._public_instance(snapshot.instance),
            "config": {
                "mode": snapshot.mode,
                "allow_lan": snapshot.allow_lan,
                "tun_enabled": snapshot.tun_enabled,
            },
            "listeners": [asdict(item) for item in (listeners or snapshot.instance.listeners)],
            "groups": snapshot.groups,
            "providers": snapshot.providers,
            "traffic": snapshot.traffic,
            "traffic_history": snapshot.traffic_history,
            "connections": snapshot.connections,
            "errors": snapshot.errors,
            "collected_at": isoformat(snapshot.collected_at),
        }

    def _audit(
        self,
        instance: InstanceInfo,
        action: str,
        target: str,
        result: str,
        code: str,
        reason: str,
    ) -> None:
        event = {
            "ts": isoformat(utc_now()),
            "action": action,
            "instance": instance.id,
            "label": instance.label,
            "target": target,
            "result": result,
            "code": code,
            "reason": reason,
        }
        try:
            self.proxy_dir.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass
