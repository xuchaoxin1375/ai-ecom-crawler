"""Monitoring service with in-memory caches and explicit control actions."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

import httpx2
import psutil
import yaml

from .discovery import discover_instances, instance_from_path
from .health import (
    DEFAULT_PROXY_TIMEOUT_SECONDS,
    is_loopback_host,
    probe_proxy_tcp,
)
from .metacubexd import (
    EXTERNAL_UI_REFERENCE,
    MetacubexdManager,
    read_external_ui,
)
from .mihomo import (
    DELAY_URL,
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
    WebshareSettings,
    isoformat,
    mask_url_credentials,
    utc_now,
    validate_loopback_controller,
)
from .panel import panel_path
from .settings import ManualInstance, ProxySettingsStore
from .webshare import (
    WebshareClient,
    activity_summary,
    bandwidth_summary,
    build_pool,
    parse_download_list,
    proxy_credentials,
    subscription_summary,
    usage_summary,
)
from .webshare_config import (
    BACKUP_DIRNAME,
    CONFIG_FILENAME,
    DEFAULT_CONTROLLER,
    DEFAULT_MIXED_PORT,
    GROUP_PLANS,
    HEALTH_TIMEOUT_MS,
    HEALTH_URL,
    MAX_BACKUPS,
    PROVIDER_FILENAME,
    PROVIDER_NAME,
    RUNTIME_CONFIG_FILENAME,
    STATE_FILENAME,
    GeneratedWebshareConfig,
    build_generated_config,
)

DISCOVERY_TTL_SECONDS = 60.0
DISCOVERY_CONNECT_TIMEOUT = 0.35
STRUCTURE_TTL_SECONDS = 15.0
TRAFFIC_TTL_SECONDS = 4.0
MAX_TRAFFIC_SAMPLES = 120
MAX_CONNECTIONS = 200
WEBSHARE_MAX_PUBLIC_PROXIES = 200
WEBSHARE_PLAN_TTL_SECONDS = 3600.0
WEBSHARE_NODE_TEST_CONCURRENCY = 5
WEBSHARE_NODE_TEST_URL = "https://api.ipify.org?format=json"
WEBSHARE_NODE_TEST_USER_AGENT = "ecom-crawler-proxy-monitor"
WEBSHARE_NODE_TEST_TIMEOUT_SECONDS = 10.0
WEBSHARE_NODE_TEST_CONNECT_TIMEOUT_SECONDS = 6.0
# Outbound candidate chain: failed candidates cool down exponentially
# (30s doubling, capped at 300s); a successful candidate is preferred
# while its last-good stamp is fresh.
OUTBOUND_PROBE_URL = "https://proxy.webshare.io/api/v2/subscription/"
OUTBOUND_LAST_GOOD_TTL_SECONDS = 300.0
# A candidate verified this recently is reused without another probe;
# paging through activity would otherwise pay one probe request per page.
OUTBOUND_PROBE_SKIP_SECONDS = 30.0
OUTBOUND_COOLDOWN_BASE_SECONDS = 30.0
OUTBOUND_COOLDOWN_MAX_SECONDS = 300.0
START_READY_TIMEOUT_SECONDS = 8.0
START_POLL_INTERVAL_SECONDS = 0.2
START_REASON_LABELS = {
    "ALREADY_ONLINE": "已在运行",
    "CONFIG_MISSING": "缺少可读的配置文件",
    "HOME_MISSING": "工作目录不存在",
    "BINARY_NOT_FOUND": "未找到 mihomo 可执行文件",
}


def _known_client_binary_candidates() -> list[Path]:
    home = Path.home()
    candidates: list[Path] = []
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            candidates.extend(
                [
                    Path(local) / "Programs" / "Clash Verge" / "verge-mihomo.exe",
                    Path(local) / "Programs" / "Clash Verge" / "verge-mihomo-alpha.exe",
                    Path(local) / "Programs" / "mihomo" / "mihomo.exe",
                ]
            )
        candidates.extend(
            [
                Path("C:/Program Files/Clash Verge/verge-mihomo.exe"),
                Path("C:/Program Files/Clash Verge/verge-mihomo-alpha.exe"),
                Path("C:/scoop/apps/clash-verge-rev/current/verge-mihomo.exe"),
                Path("C:/scoop/apps/mihomo/current/mihomo.exe"),
            ]
        )
    candidates.extend(
        [
            home / "scoop" / "apps" / "clash-verge-rev" / "current" / "verge-mihomo.exe",
            home / "scoop" / "apps" / "mihomo" / "current" / "mihomo.exe",
            home / ".local" / "bin" / "mihomo",
            Path("/usr/local/bin/mihomo"),
            Path("/opt/homebrew/bin/mihomo"),
        ]
    )
    return candidates


def _spawn_detached_mihomo(
    binary: str,
    home: Path,
    config_path: Path,
    log_path: Path,
) -> subprocess.Popen[Any]:
    """Start mihomo detached from the service process and log to ``log_path``."""

    log_path.parent.mkdir(parents=True, exist_ok=True)
    kwargs: dict[str, Any] = {
        "cwd": str(home),
        "stdin": subprocess.DEVNULL,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = (
            subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        )
    else:
        kwargs["start_new_session"] = True
    with log_path.open("ab") as handle:
        handle.write(
            f"\n===== ecom-crawler start {isoformat(utc_now())} =====\n".encode()
        )
        handle.flush()
        return subprocess.Popen(
            [binary, "-d", str(home), "-f", str(config_path)],
            stdout=handle,
            stderr=subprocess.STDOUT,
            **kwargs,
        )


def _probe_outbound_proxy(candidate: str) -> bool:
    """Return True when the proxy can reach the Webshare API host at all.

    Any HTTP response (including 401 without a token) proves transport
    reachability; only transport errors count as failure.
    """

    try:
        with httpx2.Client(
            proxy=candidate or None,
            timeout=httpx2.Timeout(10.0, connect=5.0),
            trust_env=False,
        ) as client:
            client.get(OUTBOUND_PROBE_URL)
    except httpx2.HTTPError:
        return False
    return True


def webshare_node_test_request(status_code: int | None = None) -> dict[str, Any]:
    """Describe the fixed probe request without exposing credentials."""

    return {
        "method": "GET",
        "url": WEBSHARE_NODE_TEST_URL,
        "user_agent": WEBSHARE_NODE_TEST_USER_AGENT,
        "timeout_ms": int(WEBSHARE_NODE_TEST_TIMEOUT_SECONDS * 1000),
        "connect_timeout_ms": int(WEBSHARE_NODE_TEST_CONNECT_TIMEOUT_SECONDS * 1000),
        "status_code": status_code,
    }


@dataclass(frozen=True)
class WebshareUsageSample:
    account: dict[str, Any]
    settings: WebshareSettings
    plan_at: float
    sampled_at: float
    fetched_at: str


class ProxyMonitor:
    def __init__(
        self,
        data_dir: Path | str,
        *,
        discovery_fn: Callable[..., list[InstanceInfo]] = discover_instances,
        mihomo_factory: Callable[..., MihomoClient] = MihomoClient,
        webshare_factory: Callable[..., WebshareClient] = WebshareClient,
        metacubexd: MetacubexdManager | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.proxy_dir = self.data_dir / "proxy"
        self.settings = ProxySettingsStore(self.proxy_dir / "proxy-sources.json")
        self.metacubexd = metacubexd or MetacubexdManager(self.proxy_dir)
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
        self._webshare_credentials: dict[str, dict[str, Any]] = {}
        self._webshare_usage: WebshareUsageSample | None = None
        self._webshare_usage_lock = threading.Lock()
        self._webshare_test_lock = threading.Lock()
        self._webshare_config_lock = threading.Lock()
        self._outbound_lock = threading.Lock()
        self._outbound_cooldown_until: dict[str, float] = {}
        self._outbound_failures: dict[str, int] = {}
        self._outbound_last_good = ""
        self._outbound_last_good_at = 0.0
        self._outbound_probe = _probe_outbound_proxy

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
            persisted = self._webshare_state_instance()
            if persisted is not None:
                existing = next(
                    (
                        item
                        for item in discovered
                        if item.controller == persisted.controller
                    ),
                    None,
                )
                if existing is None:
                    discovered.append(persisted)
                else:
                    existing.config_path = (
                        existing.config_path or persisted.config_path
                    )
                    existing.home = existing.home or persisted.home
                    existing.secret = existing.secret or persisted.secret
            if discovered:
                # Probe controllers concurrently to keep independent waits off
                # the same critical path.
                with ThreadPoolExecutor(max_workers=min(6, len(discovered))) as pool:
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
        # An unused loopback port can consume the full TCP connect timeout on
        # Windows. Keep the HTTP read budget for controllers that accept it.
        client = self._mihomo_factory(
            instance.controller,
            instance.secret,
            timeout=1.5,
            connect_timeout=DISCOVERY_CONNECT_TIMEOUT,
        )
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

    # ------------------------------------------------------------------
    # Proxy endpoint health gate and offline instance start
    # ------------------------------------------------------------------
    def _instance_home(self, instance: InstanceInfo) -> Path | None:
        raw_home = str(instance.home or "").strip()
        if raw_home:
            return Path(raw_home).expanduser()
        raw_config = str(instance.config_path or "").strip()
        if raw_config:
            return Path(raw_config).expanduser().parent
        return None

    def _start_blocked_reason(self, instance: InstanceInfo) -> str:
        if instance.status == "online":
            return "ALREADY_ONLINE"
        raw_config = str(instance.config_path or "").strip()
        if not raw_config or not Path(raw_config).expanduser().is_file():
            return "CONFIG_MISSING"
        home = self._instance_home(instance)
        if home is None or not home.is_dir():
            return "HOME_MISSING"
        if not self._mihomo_binary(instance):
            return "BINARY_NOT_FOUND"
        return ""

    def _find_instance_for_port(self, host: str, port: int) -> InstanceInfo | None:
        if not is_loopback_host(host) or not 1 <= int(port) <= 65535:
            return None
        try:
            instances = self.discover()
        except Exception:  # noqa: BLE001 - matching is best effort for the gate
            return None
        matches: list[InstanceInfo] = []
        for instance in instances:
            ports: set[int] = set()
            if instance.mixed_port is not None:
                try:
                    ports.add(int(instance.mixed_port))
                except (TypeError, ValueError):
                    pass
            for listener in instance.listeners:
                try:
                    ports.add(int(listener.port))
                except (TypeError, ValueError):
                    continue
            if int(port) in ports:
                matches.append(instance)
        if not matches:
            return None
        offline = [item for item in matches if item.status != "online"]
        return (offline or matches)[0]

    def proxy_health(
        self,
        proxy_url: str,
        *,
        timeout: float = DEFAULT_PROXY_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        """Probe TCP reachability and, on failure, match a local instance."""

        try:
            health = probe_proxy_tcp(proxy_url, timeout=timeout)
        except Exception as exc:  # noqa: BLE001 - the gate must fail closed
            health = {
                "ok": False,
                "url": str(proxy_url or "").strip(),
                "host": "",
                "port": None,
                "error": f"健康检查失败：{type(exc).__name__}",
                "latency_ms": None,
                "instance": None,
            }
        if health.get("ok") or not health.get("port"):
            return health
        instance = self._find_instance_for_port(
            str(health.get("host") or ""), int(health["port"])
        )
        if instance is not None:
            blocked = self._start_blocked_reason(instance)
            health["instance"] = {
                "id": instance.id,
                "label": instance.label,
                "status": instance.status,
                "startable": blocked == "",
                "start_blocked_reason": blocked,
            }
        return health

    def unhealthy_message(self, health: Mapping[str, Any]) -> str:
        url = str(health.get("url") or "").strip()
        error = str(health.get("error") or "无法连接")
        base = (
            f"代理入口不可达：{url}（{error}）。"
            if url
            else f"代理入口不可达：{error}。"
        )
        raw_instance = health.get("instance")
        if isinstance(raw_instance, Mapping):
            label = str(raw_instance.get("label") or raw_instance.get("id") or "未命名")
            if str(raw_instance.get("status") or "") == "online":
                return (
                    base
                    + f" 匹配的 mihomo 实例「{label}」控制口在线，但该端口不可达；"
                    "请检查监听配置。"
                )
            if raw_instance.get("startable"):
                return (
                    base
                    + f" 对应 mihomo 实例「{label}」未运行；"
                    "请在「代理监控」页启动后重试。"
                )
            reason_code = str(raw_instance.get("start_blocked_reason") or "")
            reason = START_REASON_LABELS.get(reason_code, "无法自动启动")
            return (
                base
                + f" 对应 mihomo 实例「{label}」未运行，且{reason}。"
            )
        return base + " 请确认代理已启动，或到「代理监控」页检查。"

    def require_proxy_health(
        self,
        proxy_url: str,
        *,
        timeout: float = DEFAULT_PROXY_TIMEOUT_SECONDS,
    ) -> dict[str, Any]:
        health = self.proxy_health(proxy_url, timeout=timeout)
        if health.get("ok"):
            return health
        raise ProxyError(
            "PROXY_UNHEALTHY",
            self.unhealthy_message(health),
            409,
            details={"proxy": health},
        )

    def _terminate_started_process(self, process: Any) -> None:
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
        except (OSError, subprocess.SubprocessError):
            pass

    def start_instance(self, instance_id: str) -> dict[str, Any]:
        instance = self._get_instance(instance_id)
        lock = self._instance_lock(instance_id)
        with lock:
            self._probe_instance(instance)
            if instance.status == "online":
                raise ProxyError(
                    "PROXY_ALREADY_RUNNING",
                    f"实例「{instance.label}」已在线，无需重复启动",
                    409,
                )
            raw_config = str(instance.config_path or "").strip()
            config_path = Path(raw_config).expanduser() if raw_config else None
            if config_path is None or not config_path.is_file():
                raise ProxyError(
                    "PROXY_CONFIG_MISSING",
                    f"实例「{instance.label}」缺少可用的配置文件；"
                    "请在「代理池 → 手动补充实例」中登记配置路径",
                    409,
                )
            home = self._instance_home(instance)
            if home is None or not home.is_dir():
                raise ProxyError(
                    "PROXY_HOME_MISSING",
                    f"实例「{instance.label}」的工作目录不存在："
                    f"{instance.home or '未登记'}",
                    409,
                )
            binary = self._mihomo_binary(instance)
            if not binary:
                raise ProxyError(
                    "PROXY_BINARY_NOT_FOUND",
                    "未找到 mihomo 可执行文件；请设置环境变量 MIHOMO_BIN，"
                    "或为手动实例登记二进制路径",
                    409,
                )
            log_path = self.proxy_dir / "logs" / f"mihomo-{instance.id}.log"
            try:
                process = self._spawn_mihomo(
                    binary, home.resolve(), config_path.resolve(), log_path
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise ProxyError(
                    "PROXY_START_FAILED",
                    f"无法启动 mihomo：{type(exc).__name__}: {exc}",
                    502,
                    details={"log_path": str(log_path)},
                ) from exc
            deadline = time.monotonic() + START_READY_TIMEOUT_SECONDS
            client: MihomoClient | None = None
            last_error = ""
            version = ""
            while True:
                if process.poll() is not None:
                    raise ProxyError(
                        "PROXY_START_FAILED",
                        f"mihomo 启动后立即退出（退出码 {process.returncode}）；"
                        f"日志见 {log_path}",
                        502,
                        details={
                            "instance_id": instance_id,
                            "log_path": str(log_path),
                            "exit_code": process.returncode,
                        },
                    )
                client = self._mihomo_factory(
                    instance.controller,
                    instance.secret,
                    timeout=1.5,
                    connect_timeout=DISCOVERY_CONNECT_TIMEOUT,
                )
                try:
                    data = client.version()
                    version = str((data or {}).get("version") or "")
                    break
                except ProxyError as exc:
                    last_error = exc.message
                    client.close()
                    client = None
                    if time.monotonic() >= deadline:
                        self._terminate_started_process(process)
                        raise ProxyError(
                            "PROXY_START_FAILED",
                            f"mihomo 启动后 {int(START_READY_TIMEOUT_SECONDS)} 秒内"
                            f"控制口未就绪：{last_error}；日志见 {log_path}",
                            502,
                            details={
                                "instance_id": instance_id,
                                "log_path": str(log_path),
                            },
                        ) from exc
                    time.sleep(START_POLL_INTERVAL_SECONDS)
            if client is not None:
                client.close()
            with self._lock:
                instance.status = "online"
                instance.pid = int(getattr(process, "pid", 0) or 0) or None
                instance.version = version
                instance.last_seen = utc_now()
                instance.last_error = ""
                self._structures.pop(instance.id, None)
                self._snapshots.pop(instance.id, None)
            self._audit(instance, "start", instance.controller, "ok", "", "")
            return {
                "started": True,
                "instance": self._public_instance(instance),
                "pid": process.pid,
                "log_path": str(log_path),
            }

    def _spawn_mihomo(
        self,
        binary: str,
        home: Path,
        config_path: Path,
        log_path: Path,
    ) -> subprocess.Popen[Any]:
        return _spawn_detached_mihomo(binary, home, config_path, log_path)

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

        # Proxies are independent; sampling them sequentially makes the page
        # wait for the sum of every controller round-trip. Workers catch the
        # error so one offline controller cannot fail the whole overview, and
        # results stay in instance order.
        snapshots: list[dict[str, Any] | ProxyError] = []
        if instances:
            with ThreadPoolExecutor(max_workers=min(6, len(instances))) as pool:
                snapshots = list(pool.map(self._overview_snapshot, instances))

        for instance, item in zip(instances, snapshots):
            if isinstance(item, ProxyError):
                errors[instance.id] = item.message
                public_instances.append(
                    self._public_instance(instance) | {
                        "download_rate": None,
                        "upload_rate": None,
                        "active_connections": 0,
                    }
                )
                continue
            snapshot = item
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

    def _overview_snapshot(self, instance: InstanceInfo) -> dict[str, Any] | ProxyError:
        # Discovery already marked unreachable controllers offline. Retrying
        # every overview tick would add the controller timeout to every page
        # load, so offline instances keep their last public row until the next
        # discovery probe (60s) reclassifies them.
        if instance.status == "offline":
            return ProxyError(
                "PROXY_INSTANCE_OFFLINE",
                instance.last_error or "实例离线",
                503,
            )
        try:
            return self.snapshot(instance.id)
        except ProxyError as exc:
            return exc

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
                    delay = client.delay(target, url=str(payload.get("url") or "") or DELAY_URL, timeout_ms=int(payload.get("timeout_ms") or 5000))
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
            view = self.settings.masked()
        with self._outbound_lock:
            active = self._outbound_last_good
        view["webshare"]["outbound_active_masked"] = active
        return view

    def _select_outbound(self, settings: WebshareSettings) -> str:
        """Pick a reachable outbound candidate for Webshare API access.

        A single candidate (or direct) keeps the historical behavior:
        no probe, the real request surfaces any transport error. With
        multiple candidates, probe in order (fresh last-good first,
        cooling-down candidates skipped) and back off failures
        exponentially.
        """

        chain = list(settings.outbound_proxies or [])
        if not chain and settings.outbound_proxy:
            chain = [settings.outbound_proxy]
        if not chain:
            return ""
        if len(chain) == 1:
            with self._outbound_lock:
                self._outbound_last_good = chain[0]
                self._outbound_last_good_at = time.monotonic()
            return chain[0]
        now = time.monotonic()
        with self._outbound_lock:
            ordered: list[str] = []
            last_good = self._outbound_last_good
            if (
                last_good in chain
                and now - self._outbound_last_good_at <= OUTBOUND_PROBE_SKIP_SECONDS
                and self._outbound_cooldown_until.get(last_good, 0.0) <= now
            ):
                return last_good
            if (
                last_good in chain
                and now - self._outbound_last_good_at <= OUTBOUND_LAST_GOOD_TTL_SECONDS
                and self._outbound_cooldown_until.get(last_good, 0.0) <= now
            ):
                ordered.append(last_good)
            for candidate in chain:
                if candidate in ordered:
                    continue
                if self._outbound_cooldown_until.get(candidate, 0.0) > now:
                    continue
                ordered.append(candidate)
            if not ordered:
                ordered = list(chain)
        for candidate in ordered:
            if self._outbound_probe(candidate):
                with self._outbound_lock:
                    self._outbound_last_good = candidate
                    self._outbound_last_good_at = time.monotonic()
                    self._outbound_failures.pop(candidate, None)
                    self._outbound_cooldown_until.pop(candidate, None)
                return candidate
            with self._outbound_lock:
                failures = self._outbound_failures.get(candidate, 0) + 1
                self._outbound_failures[candidate] = failures
                cooldown = min(
                    OUTBOUND_COOLDOWN_BASE_SECONDS * (2 ** (failures - 1)),
                    OUTBOUND_COOLDOWN_MAX_SECONDS,
                )
                self._outbound_cooldown_until[candidate] = time.monotonic() + cooldown
        raise ProxyError(
            "WEBSHARE_API_ERROR",
            f"所有出站代理候选均不可达（共 {len(chain)} 个候选）",
            503,
        )

    def _webshare_client(
        self, settings: WebshareSettings, outbound_override: str | None = None
    ) -> Any:
        outbound = (
            self._select_outbound(settings)
            if outbound_override is None
            else outbound_override
        )
        return self._webshare_factory(
            settings.api_key,
            outbound_proxy=outbound,
        )

    def _resolve_activity_outbound(
        self, settings: WebshareSettings, outbound: str
    ) -> str | None:
        """Resolve a dialog outbound token to a concrete proxy or None=auto.

        Tokens are ``auto`` (configured candidate chain), ``direct`` (no
        proxy), or a decimal index into the configured candidate chain.
        Indices keep credentials out of the request and make anything
        outside the configured list rejectable instead of arbitrary.
        """

        token = str(outbound or "").strip()
        if token in ("", "auto"):
            return None
        if token == "direct":
            return ""
        chain = list(settings.outbound_proxies or []) or (
            [settings.outbound_proxy] if settings.outbound_proxy else []
        )
        try:
            index = int(token)
        except ValueError:
            index = -1
        if not 0 <= index < len(chain):
            raise ProxyError(
                "WEBSHARE_OUTBOUND_INVALID",
                "所选出口不在已配置的出站候选列表中",
                400,
            )
        return chain[index]

    def manual_instances_view(self) -> list[dict[str, Any]]:
        with self._lock:
            return [item.masked() for item in self.settings.manual_instances()]

    def update_manual_instances(self, items: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
        parsed = [
            ManualInstance(
                label=str(item.get("label") or ""),
                controller=str(item.get("controller") or ""),
                config_path=str(item.get("config_path") or ""),
                home=str(item.get("home") or ""),
                binary_path=str(item.get("binary_path") or ""),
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
                outbound_proxies=payload.get("outbound_proxies") if "outbound_proxies" in payload else None,
                refresh_interval=payload.get("refresh_interval") if "refresh_interval" in payload else None,
                health_check_interval=payload.get("health_check_interval")
                if "health_check_interval" in payload
                else None,
                health_check_url=payload.get("health_check_url")
                if "health_check_url" in payload
                else None,
                health_expected_status=payload.get("health_expected_status")
                if "health_expected_status" in payload
                else None,
                health_failure_threshold=payload.get("health_failure_threshold")
                if "health_failure_threshold" in payload
                else None,
                block_trackers=payload.get("block_trackers")
                if "block_trackers" in payload
                else None,
                enabled=payload.get("enabled") if "enabled" in payload else None,
            )
            # Changing only mihomo health-check settings does not invalidate
            # the account snapshot or credentials.
            if any(
                key in payload
                for key in (
                    "api_key",
                    "download_url",
                    "outbound_proxy",
                    "outbound_proxies",
                    "enabled",
                )
            ):
                self._webshare_pool = None
                self._webshare_at = 0.0
                self._webshare_error = None
                self._webshare_credentials = {}
                self._webshare_usage = None
            return self.settings.masked()

    def test_webshare(self) -> dict[str, Any]:
        settings = self.settings.webshare()
        if not settings.api_key:
            raise ProxyError("WEBSHARE_NOT_CONFIGURED", "尚未配置 Webshare API key", 400)
        client = self._webshare_client(settings)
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

    def webshare_usage(self, *, refresh: bool = False) -> dict[str, Any]:
        with self._webshare_usage_lock:
            with self._lock:
                settings = self.settings.webshare()
                sample = self._webshare_usage
            mode = "api" if settings.api_key else "download" if settings.download_url else "none"
            view: dict[str, Any] = {
                "mode": mode,
                "bandwidth": None,
                "subscription": None,
                "requests": None,
                "fetched_at": "",
                "error": None,
            }
            if mode != "api":
                return view
            if sample is not None and sample.settings != settings:
                sample = None
            now = time.monotonic()
            if refresh or sample is None or now - sample.sampled_at >= settings.refresh_interval:
                try:
                    sample = self._read_webshare_usage(settings, sample, now)
                except ProxyError as exc:
                    view["error"] = {"code": exc.code, "message": exc.message}
                else:
                    with self._lock:
                        if self.settings.webshare() != settings:
                            raise ProxyError("WEBSHARE_SETTINGS_CHANGED", "Webshare 设置已变更，请重试", 409)
                        self._webshare_usage = sample
            if sample is not None:
                summary = usage_summary(sample.account["plan"], sample.account["stats"])
                view["bandwidth"] = bandwidth_summary(sample.account["plan"], sample.account["stats"])
                view["subscription"] = subscription_summary(
                    dict(sample.account.get("subscription") or {})
                )
                view["requests"] = {
                    "total": summary["stats"]["requests_total"],
                    "successful": summary["stats"]["requests_successful"],
                    "failed": summary["stats"]["requests_failed"],
                    "last_request_sent_at": summary["stats"]["last_request_sent_at"],
                }
                view["fetched_at"] = sample.fetched_at
            return view

    def webshare_activity(
        self,
        *,
        minutes: int = 30,
        failed_only: bool = False,
        limit: int = 50,
        starting_after: str = "",
        until: str = "",
        outbound: str = "",
    ) -> dict[str, Any]:
        """Return a masked page of recent Webshare proxy activity.

        ``outbound`` is a transient per-request override (``auto`` /
        ``direct`` / candidate index); it never rewrites the configured
        candidate chain used by other Webshare calls.
        """

        settings = self.settings.webshare()
        if not settings.api_key:
            raise ProxyError(
                "WEBSHARE_NOT_CONFIGURED",
                "最近请求需要 Webshare API key",
                400,
            )
        override = self._resolve_activity_outbound(settings, outbound)
        resolved_outbound = (
            self._select_outbound(settings) if override is None else override
        )
        with self._lock:
            cached = self._webshare_pool
            plan_id = str((cached or {}).get("plan_id") or "").strip() or None
        client = self._webshare_client(settings, resolved_outbound)
        try:
            data = client.activity(
                plan_id,
                limit=limit,
                starting_after=starting_after,
                minutes=minutes,
                failed_only=failed_only,
                until=until,
            )
        finally:
            client.close()
        return {
            "mode": "api",
            "fetched_at": isoformat(utc_now()),
            "outbound_masked": mask_url_credentials(resolved_outbound),
            **activity_summary(
                data,
                minutes=minutes,
                failed_only=failed_only,
                limit=limit,
            ),
        }

    def _read_webshare_usage(
        self, settings: WebshareSettings, previous: WebshareUsageSample | None, now: float
    ) -> WebshareUsageSample:
        client = self._webshare_client(settings)
        try:
            if previous is not None and now - previous.plan_at < WEBSHARE_PLAN_TTL_SECONDS:
                account = previous.account | {"stats": client.stats(previous.account["plan_id"])}
                plan_at = previous.plan_at
            else:
                account = client.usage()
                plan_at = now
        finally:
            client.close()
        return WebshareUsageSample(account, settings, plan_at, time.monotonic(), isoformat(utc_now()))

    def webshare_view(self, *, refresh: bool = False, nodes_only: bool = False) -> dict[str, Any]:
        """Return the pool view.

        The proxy list is stable, so a normal read uses the cached list and
        only refreshes account usage (plan/stats). ``refresh=True`` is the
        explicit user action that re-downloads the node list.
        """

        settings = self.settings.webshare()
        configured = bool(settings.api_key or settings.download_url)
        if not configured:
            return {
                "configured": False,
                "settings": settings.masked(),
                "pool": None,
                "error": None,
            }
        if nodes_only and not refresh:
            return self._read_webshare_nodes(settings)
        now = time.monotonic()
        ttl = max(60, settings.refresh_interval)
        with self._lock:
            cached_pool = self._webshare_pool
            usage_fresh = now - self._webshare_at <= ttl
        if not refresh and cached_pool is not None and usage_fresh:
            return {
                "configured": True,
                "settings": settings.masked(),
                "pool": self._public_webshare(cached_pool),
                "error": self._webshare_error,
            }
        try:
            credentials = None
            if not refresh and cached_pool is not None:
                # Node list unchanged; refresh only the bandwidth/request
                # counters so the page stays current without a 5-request pull.
                pool = self._refresh_webshare_usage(settings, cached_pool)
            else:
                pool, credentials = self._fetch_webshare(settings, nodes_only=nodes_only)
            with self._lock:
                if self.settings.webshare() != settings:
                    raise ProxyError("WEBSHARE_SETTINGS_CHANGED", "Webshare 设置已变更，请重试", 409)
                if credentials is not None:
                    try:
                        self._save_webshare_nodes(settings, pool)
                    except OSError as exc:
                        if nodes_only:
                            raise ProxyError("WEBSHARE_CACHE_WRITE_FAILED", "无法保存 Webshare 节点缓存", 500) from exc
                    self._webshare_credentials = credentials
                self._webshare_pool = pool
                self._webshare_at = 0.0 if nodes_only else time.monotonic()
                self._webshare_error = None
            if nodes_only:
                return self._read_webshare_nodes(settings)
        except ProxyError as exc:
            if nodes_only:
                return self._read_webshare_nodes(settings) | {"error": {"code": exc.code, "message": exc.message}}
            with self._lock:
                cached = self._public_webshare(self._webshare_pool) if self._webshare_pool else None
                self._webshare_error = {"code": exc.code, "message": exc.message}
            return {
                "configured": True,
                "settings": settings.masked(),
                "pool": cached,
                "error": self._webshare_error,
            }
        return {
            "configured": True,
            "settings": settings.masked(),
            "pool": self._public_webshare(pool),
            "error": None,
        }

    def _refresh_webshare_usage(
        self,
        settings: Any,
        cached_pool: Mapping[str, Any],
    ) -> dict[str, Any]:
        if settings.api_key:
            client = self._webshare_client(settings)
            try:
                usage = client.usage(cached_pool.get("plan_id"))
            finally:
                client.close()
            pool = dict(cached_pool)
            summary = usage_summary(usage.get("plan"), usage.get("stats"))
            pool["plan"] = summary["plan"]
            pool["stats"] = summary["stats"]
            pool["status"] = summary["status"]
            pool["subscription"] = subscription_summary(
                dict(usage.get("subscription") or {})
            )
            return pool
        # Download-list mode has no usage API; report the cached pool as-is.
        return dict(cached_pool)

    def _webshare_test_credentials(self) -> dict[str, dict[str, Any]]:
        """Return node credentials for testing, reading upstream only on demand.

        Credentials stay out of the public pool cache and API responses. After a
        restart the cached node list is still testable: the first test fetches
        the credentials again from the configured Webshare source.
        """

        settings = self.settings.webshare()
        if not settings.api_key and not settings.download_url:
            raise ProxyError(
                "WEBSHARE_NOT_CONFIGURED",
                "节点可用性测试需要配置 Webshare API key 或名单 URL",
                400,
            )
        with self._lock:
            pool = self._webshare_pool
            credentials = {
                str(key): dict(value)
                for key, value in self._webshare_credentials.items()
            }
        if pool is None:
            view = self.webshare_view(nodes_only=True)
            error = view.get("error")
            if error:
                raise ProxyError(
                    str(error.get("code") or "WEBSHARE_UNAVAILABLE"),
                    str(error.get("message") or "无法读取 Webshare 节点列表"),
                    409,
                )
            cached_pool = view.get("pool")
            if isinstance(cached_pool, dict):
                pool = cached_pool
        if not isinstance(pool, dict):
            raise ProxyError(
                "WEBSHARE_POOL_EMPTY",
                "还没有可测试的 Webshare 节点列表，请先重新拉取节点",
                409,
            )
        if credentials:
            return credentials
        with self._webshare_test_lock:
            with self._lock:
                credentials = {
                    str(key): dict(value)
                    for key, value in self._webshare_credentials.items()
                }
            if credentials:
                return credentials
            _, fetched = self._fetch_webshare(settings, nodes_only=True)
            if not fetched:
                raise ProxyError(
                    "WEBSHARE_CREDENTIALS_MISSING",
                    "无法读取节点测试凭据，请稍后重试或重新拉取节点",
                    409,
                )
            with self._lock:
                if self.settings.webshare() != settings:
                    raise ProxyError(
                        "WEBSHARE_SETTINGS_CHANGED",
                        "Webshare 设置已变更，请重试",
                        409,
                    )
                self._webshare_credentials = fetched
            return {str(key): dict(value) for key, value in fetched.items()}

    def test_webshare_node(self, proxy_id: str) -> dict[str, Any]:
        """Check whether one Webshare proxy can reach the outside world."""

        credentials = self._webshare_test_credentials()
        raw = dict(credentials.get(str(proxy_id)) or {})
        if not raw:
            raise ProxyError("WEBSHARE_PROXY_NOT_FOUND", "节点不在当前池中", 404)
        result = self._probe_webshare_node(str(proxy_id), raw)
        self._audit_webshare_test(proxy_id, result["ok"], result["tested_at"])
        return result

    def test_webshare_nodes(self, proxy_ids: list[str]) -> dict[str, Any]:
        """Test selected nodes with bounded concurrency and per-node errors."""

        # Preserve request order while avoiding duplicate probes.
        ids = list(dict.fromkeys(str(proxy_id) for proxy_id in proxy_ids if proxy_id))
        if not ids:
            raise ProxyError("WEBSHARE_PROXY_IDS_EMPTY", "请选择要测试的节点", 400)
        credentials = self._webshare_test_credentials()
        started = time.monotonic()

        def run(proxy_id: str) -> dict[str, Any]:
            raw = dict(credentials.get(proxy_id) or {})
            probe_started = time.monotonic()
            if not raw:
                return {
                    "proxy_id": proxy_id,
                    "ok": False,
                    "latency_ms": 0,
                    "exit_ip": "",
                    "tested_at": isoformat(utc_now()),
                    "error": {
                        "code": "WEBSHARE_PROXY_NOT_FOUND",
                        "message": "节点不在当前池中",
                    },
                    "request": webshare_node_test_request(),
                }
            try:
                return self._probe_webshare_node(proxy_id, raw)
            except ProxyError as exc:
                return {
                    "proxy_id": proxy_id,
                    "ok": False,
                    "latency_ms": round((time.monotonic() - probe_started) * 1000),
                    "exit_ip": "",
                    "tested_at": isoformat(utc_now()),
                    "error": {"code": exc.code, "message": exc.message},
                    "request": webshare_node_test_request(),
                }

        with ThreadPoolExecutor(
            max_workers=min(WEBSHARE_NODE_TEST_CONCURRENCY, len(ids))
        ) as executor:
            results = list(executor.map(run, ids))
        for result in results:
            error = result.get("error") or {}
            self._audit_webshare_test(
                result["proxy_id"],
                bool(result["ok"]),
                result["tested_at"],
                code=str(error.get("code") or ""),
                reason=str(error.get("message") or ""),
            )
        ok = sum(1 for result in results if result["ok"])
        return {
            "summary": {
                "requested": len(ids),
                "ok": ok,
                "failed": len(ids) - ok,
                "duration_ms": round((time.monotonic() - started) * 1000),
                "tested_at": isoformat(utc_now()),
                "concurrency": WEBSHARE_NODE_TEST_CONCURRENCY,
            },
            "results": results,
        }

    def _probe_webshare_node(
        self,
        proxy_id: str,
        raw: Mapping[str, Any],
    ) -> dict[str, Any]:
        address = str(raw.get("address") or "").strip()
        try:
            port = int(raw.get("port") or 0)
        except (TypeError, ValueError):
            port = 0
        username = str(raw.get("username") or "").strip()
        password = str(raw.get("password") or "")
        if not address or not 1 <= port <= 65535:
            raise ProxyError("WEBSHARE_PROXY_INVALID", "节点地址或端口无效", 409)
        proxy_url = f"http://{username}:{password}@{address}:{port}" if username else f"http://{address}:{port}"
        started = time.monotonic()
        status_code: int | None = None
        try:
            with httpx2.Client(
                proxy=proxy_url,
                timeout=httpx2.Timeout(
                    WEBSHARE_NODE_TEST_TIMEOUT_SECONDS,
                    connect=WEBSHARE_NODE_TEST_CONNECT_TIMEOUT_SECONDS,
                ),
                trust_env=False,
            ) as client:
                response = client.get(
                    WEBSHARE_NODE_TEST_URL,
                    headers={"User-Agent": WEBSHARE_NODE_TEST_USER_AGENT},
                )
                status_code = response.status_code
                ok = status_code == 200
                latency_ms = round((time.monotonic() - started) * 1000)
                payload: Any = None
                try:
                    payload = response.json()
                except ValueError:
                    payload = None
        except httpx2.TimeoutException as exc:
            raise ProxyError("WEBSHARE_PROXY_TIMEOUT", "节点测试超时", 504) from exc
        except httpx2.HTTPError as exc:
            raise ProxyError(
                "WEBSHARE_PROXY_UNREACHABLE",
                f"节点不可用：{type(exc).__name__}",
                502,
            ) from exc
        exit_ip = str((payload or {}).get("ip") or "") if isinstance(payload, Mapping) else ""
        return {
            "proxy_id": str(proxy_id),
            "ok": ok,
            "latency_ms": latency_ms,
            "exit_ip": exit_ip,
            "tested_at": isoformat(utc_now()),
            "error": None,
            "request": webshare_node_test_request(status_code),
        }

    def check_webshare_health(self) -> dict[str, Any]:
        """Run one explicit health check for the Webshare provider group.

        Automatic checks are intentionally infrequent; this endpoint gives the
        operator an on-demand check without changing the generated config.
        """

        target = self._webshare_target()
        if target is None:
            raise ProxyError(
                "WEBSHARE_CONFIG_TARGET_MISSING",
                "没有发现带配置路径的 mihomo 实例，无法检查 Webshare 节点",
                409,
            )
        group = GROUP_PLANS[0].name
        started = time.monotonic()
        client = self._mihomo_factory(target.controller, target.secret, timeout=2.0)
        try:
            proxies = client.proxies().get("proxies") or {}
            group_data = proxies.get(group) if isinstance(proxies, Mapping) else None
            expected = (
                len(group_data.get("all") or [])
                if isinstance(group_data, Mapping)
                else 0
            )
            settings = self.settings.webshare()
            delays = client.group_delay(
                group,
                url=settings.health_check_url or HEALTH_URL,
                timeout_ms=HEALTH_TIMEOUT_MS,
            )
        finally:
            client.close()
        alive = sum(
            1
            for value in delays.values()
            if isinstance(value, int) and not isinstance(value, bool) and value > 0
        )
        checked = expected or len(delays)
        return {
            "group": group,
            "checked": checked,
            "alive": alive,
            "failed": max(0, checked - alive),
            "duration_ms": round((time.monotonic() - started) * 1000),
            "checked_at": isoformat(utc_now()),
        }

    def _audit_webshare_test(
        self,
        proxy_id: str,
        ok: bool,
        tested_at: str,
        *,
        code: str = "",
        reason: str = "",
    ) -> None:
        event = {
            "ts": tested_at,
            "action": "webshare_test",
            "instance": "",
            "label": "webshare",
            "target": proxy_id,
            "result": "ok" if ok else "error",
            "code": "" if ok else (code or "WEBSHARE_PROXY_HTTP_ERROR"),
            "reason": "" if ok else reason,
        }
        try:
            self.proxy_dir.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def _fetch_webshare(
        self, settings: WebshareSettings, *, nodes_only: bool = False
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        if settings.api_key:
            client = self._webshare_client(settings)
            try:
                if hasattr(client, "snapshot_with_credentials"):
                    with self._lock:
                        usage = self._webshare_usage
                    if nodes_only and usage is not None and usage.settings == settings and time.monotonic() - usage.plan_at < WEBSHARE_PLAN_TTL_SECONDS:
                        return client.snapshot_with_credentials(account=usage.account)
                    return client.snapshot_with_credentials(nodes_only=nodes_only)
                else:  # test doubles that only implement snapshot()
                    return client.snapshot(), {}
            finally:
                client.close()
        text = self._fetch_download_list(
            settings.download_url, self._select_outbound(settings)
        )
        raw = parse_download_list(text)
        credentials = proxy_credentials(raw)
        return build_pool(raw, source="download", fetched_at=utc_now()), credentials

    @staticmethod
    def _webshare_nodes_source(settings: WebshareSettings) -> str:
        source = f"api:{settings.api_key}" if settings.api_key else f"download:{settings.download_url}"
        return hashlib.sha256(source.encode()).hexdigest()

    def _read_webshare_nodes(self, settings: WebshareSettings) -> dict[str, Any]:
        pool = None
        try:
            cache = json.loads(
                (self.proxy_dir / "webshare-nodes.json").read_text(encoding="utf-8")
            )
            if isinstance(cache, dict) and cache.get("source") == self._webshare_nodes_source(settings):
                pool = cache.get("pool")
        except FileNotFoundError:
            pool = self._read_applied_webshare_nodes()
        except (OSError, ValueError):
            pass
        with self._lock:
            can_test_nodes = bool(
                (settings.api_key or settings.download_url)
                and isinstance(pool, dict)
                and pool.get("source") in {"api", "provider", "download"}
            )
        return {
            "configured": True,
            "settings": settings.masked(),
            "pool": pool if isinstance(pool, dict) else None,
            "error": None,
            "can_test_nodes": can_test_nodes,
        }

    def _read_applied_webshare_nodes(self) -> dict[str, Any] | None:
        state = self._read_webshare_state()
        if not state or state.get("rolled_back_at") or not state.get("provider_path"):
            return None
        try:
            provider = yaml.safe_load(Path(state["provider_path"]).read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError):
            return None
        entries = provider.get("proxies") if isinstance(provider, Mapping) else None
        if not isinstance(entries, list):
            return None
        raw = []
        for item in entries:
            if not isinstance(item, Mapping) or not item.get("server"):
                continue
            parts = str(item.get("name") or "").split("-")
            raw.append({
                "id": item.get("name"),
                "proxy_address": item["server"],
                "port": item.get("port"),
                "country_code": parts[1] if len(parts) == 3 and parts[0] == "ws" else "",
            })
        return self._public_webshare(
            build_pool(
                raw,
                source="provider",
                fetched_at=state.get("provider_refreshed_at") or state.get("applied_at"),
            )
        )

    def _save_webshare_nodes(self, settings: WebshareSettings, pool: Mapping[str, Any]) -> None:
        self._write_private(
            self.proxy_dir / "webshare-nodes.json",
            json.dumps(
                {"source": self._webshare_nodes_source(settings), "pool": self._public_webshare(pool)},
                ensure_ascii=False,
            ),
        )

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
    # Webshare mihomo config generation
    # ------------------------------------------------------------------
    @property
    def _webshare_config_dir(self) -> Path:
        return self.proxy_dir / "webshare"

    @staticmethod
    def _webshare_provider_path(
        target: InstanceInfo,
    ) -> Path | None:
        if not target.home:
            return None
        return Path(target.home) / PROVIDER_FILENAME

    @staticmethod
    def _webshare_runtime_config_path(
        target: InstanceInfo,
    ) -> Path | None:
        if not target.home:
            return None
        return Path(target.home) / RUNTIME_CONFIG_FILENAME

    @property
    def _webshare_config_path(self) -> Path:
        return self._webshare_config_dir / CONFIG_FILENAME

    @property
    def _webshare_state_path(self) -> Path:
        return self._webshare_config_dir / STATE_FILENAME

    @property
    def _webshare_backups_dir(self) -> Path:
        return self._webshare_config_dir / BACKUP_DIRNAME

    def _webshare_state_instance(self) -> InstanceInfo | None:
        """Restore the app-managed Webshare target when its process is off.

        Discovery only sees a mihomo process while it runs or configs in known
        locations.  The generated Webshare config lives under the app data
        directory, so after a reboot the offline instance disappeared from the
        panel and the proxy health gate could not offer to start it.
        """

        state = self._read_webshare_state()
        if not state:
            return None
        live = str(state.get("live_config_path") or "").strip()
        runtime = str(state.get("runtime_config_path") or "").strip()
        config_path = next(
            (
                value
                for value in (live, runtime)
                if value and Path(value).expanduser().is_file()
            ),
            "",
        )
        if not config_path:
            return None
        runtime_home = (
            Path(runtime).expanduser().parent if runtime else None
        )
        return instance_from_path(
            state.get("controller"),
            config_path,
            home=runtime_home,
            label=str(state.get("label") or ""),
            instance_id=str(state.get("instance_id") or ""),
        )

    def _webshare_target(self) -> InstanceInfo | None:
        instances = self.discover()
        candidates = [item for item in instances if item.config_path]
        if not candidates:
            return None
        state = self._read_webshare_state() or {}
        applied_id = str(state.get("instance_id") or "").strip()
        if applied_id:
            match = next(
                (item for item in candidates if item.id == applied_id), None
            )
            if match is not None:
                return match
        try:
            applied_controller = validate_loopback_controller(
                str(state.get("controller") or "")
            )
        except ProxyError:
            applied_controller = ""
        if applied_controller:
            match = next(
                (
                    item
                    for item in candidates
                    if item.controller == applied_controller
                ),
                None,
            )
            if match is not None:
                return match
        preferred = [
            item
            for item in candidates
            if "webshare" in item.label.lower()
            or "webshare" in item.config_path.lower()
        ]
        if not preferred:
            # Never fall back to an arbitrary instance (for example Clash
            # Verge): applying a generated Webshare config would overwrite it.
            return None
        online = [item for item in preferred if item.status == "online"]
        return (online or preferred)[0]

    @staticmethod
    def _webshare_target_view(target: InstanceInfo | None) -> dict[str, Any] | None:
        if target is None:
            return None
        return {
            "id": target.id,
            "label": target.label,
            "controller": target.controller,
            "status": target.status,
            "config_path": target.config_path,
            "mixed_port": target.mixed_port,
            "pid": target.pid,
            "listener_count": len(target.listeners),
        }

    @staticmethod
    def _controller_address(controller: str) -> str:
        text = str(controller or "").strip()
        for prefix in ("http://", "https://"):
            if text.startswith(prefix):
                text = text[len(prefix) :]
                break
        return text.rstrip("/") or DEFAULT_CONTROLLER

    def _require_webshare_pool(self) -> dict[str, Any]:
        with self._lock:
            pool = self._webshare_pool
        if pool is None:
            view = self.webshare_view()
            if view.get("error"):
                error = view["error"]
                raise ProxyError(error["code"], error["message"], 409)
            with self._lock:
                pool = self._webshare_pool
        if pool is None:
            raise ProxyError(
                "WEBSHARE_POOL_EMPTY",
                "尚未拉取 Webshare 节点列表，请先重新拉取节点",
                409,
            )
        return pool

    def _require_webshare_credentials(self) -> dict[str, dict[str, Any]]:
        with self._lock:
            credentials = {
                str(key): dict(value)
                for key, value in self._webshare_credentials.items()
            }
        if not credentials:
            raise ProxyError(
                "WEBSHARE_CREDENTIALS_MISSING",
                "节点口令只保存在服务端内存，请先重新拉取节点",
                409,
            )
        return credentials

    def _generated_webshare_config(
        self, target: InstanceInfo
    ) -> tuple[GeneratedWebshareConfig, dict[str, Any]]:
        pool = self._require_webshare_pool()
        credentials = self._require_webshare_credentials()
        provider_path = self._webshare_provider_path(target)
        if provider_path is None:
            provider_path = self._webshare_config_dir / PROVIDER_FILENAME
        settings = self.settings.webshare()
        generated = build_generated_config(
            pool,
            credentials,
            provider_path=provider_path,
            provider_reference=f"./{PROVIDER_FILENAME}",
            mixed_port=target.mixed_port or DEFAULT_MIXED_PORT,
            controller=self._controller_address(target.controller),
            secret=target.secret,
            health_check_interval=settings.health_check_interval,
            health_url=settings.health_check_url or HEALTH_URL,
            expected_status=settings.health_expected_status,
            failure_threshold=settings.health_failure_threshold,
            block_trackers=settings.block_trackers,
            external_ui=self._metacubexd_external_ui(),
        )
        return generated, pool

    def _metacubexd_external_ui(self) -> str:
        """Return the relative UI path written into generated configs.

        The install lives under the app data dir, outside every instance home,
        so each home gets a ``metacubexd-ui`` directory link applied at the
        same time as the config.  Relative paths keep one generated config
        valid across instances.
        """

        current = self.metacubexd.current()
        return EXTERNAL_UI_REFERENCE if current is not None else ""

    def _webshare_listening_ports(self) -> dict[int, int | None]:
        try:
            connections = psutil.net_connections(kind="tcp")
        except (psutil.Error, OSError):
            return {}
        ports: dict[int, int | None] = {}
        for connection in connections:
            if connection.status != psutil.CONN_LISTEN or not connection.laddr:
                continue
            try:
                ports[int(connection.laddr.port)] = connection.pid
            except (AttributeError, TypeError, ValueError):
                continue
        return ports

    def _webshare_port_conflicts(
        self,
        target: InstanceInfo,
        summary: Mapping[str, Any],
    ) -> list[dict[str, Any]]:
        listening = self._webshare_listening_ports()
        target_ports = {target.mixed_port} if target.mixed_port else set()
        target_ports.update(item.port for item in target.listeners)
        requested = [int(summary["mixed_port"])]
        requested.extend(
            int(item["port"]) for item in summary.get("listeners") or []
        )
        conflicts: list[dict[str, Any]] = []
        for port in sorted(set(requested)):
            pid = listening.get(port)
            if pid is None:
                continue
            if port in target_ports or (target.pid is not None and pid == target.pid):
                continue
            conflicts.append({"port": port, "pid": pid})
        return conflicts

    def _mihomo_binary(self, target: InstanceInfo) -> str:
        configured = str(os.environ.get("MIHOMO_BIN") or "").strip()
        if configured:
            candidate = Path(configured).expanduser()
            if candidate.is_file():
                return str(candidate)
            found = shutil.which(configured)
            if found:
                return found
        manual = str(getattr(target, "binary_path", "") or "").strip()
        if manual:
            candidate = Path(manual).expanduser()
            if candidate.is_file():
                return str(candidate)
            found = shutil.which(manual)
            if found:
                return found
        for name in (
            "mihomo",
            "verge-mihomo",
            "clash-meta",
            "mihomo.exe",
            "verge-mihomo.exe",
            "clash-meta.exe",
        ):
            found = shutil.which(name)
            if found:
                return found
        if target.pid:
            try:
                executable = psutil.Process(target.pid).exe()
            except (psutil.Error, OSError):
                executable = ""
            if executable and Path(executable).is_file():
                return executable
        for candidate in _known_client_binary_candidates():
            try:
                if candidate.is_file():
                    return str(candidate)
            except OSError:
                continue
        return ""

    def _run_mihomo_test(
        self,
        binary: str,
        config_path: Path,
        workdir: Path,
    ) -> dict[str, Any]:
        try:
            result = subprocess.run(
                [binary, "-t", "-d", str(workdir), "-f", str(config_path)],
                check=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            return {
                "ok": False,
                "skipped": False,
                "output": f"无法运行 mihomo -t：{type(exc).__name__}",
            }
        output = ((result.stdout or "") + (result.stderr or "")).strip()
        return {
            "ok": result.returncode == 0,
            "skipped": False,
            "output": output[-1200:],
        }

    def _validate_webshare_preview(
        self,
        generated: GeneratedWebshareConfig,
        target: InstanceInfo,
    ) -> dict[str, Any]:
        binary = self._mihomo_binary(target)
        if not binary:
            return {
                "ok": None,
                "skipped": True,
                "output": "未找到 mihomo 可执行文件，跳过本地校验",
            }
        self.proxy_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(
            prefix="webshare-preview-", dir=str(self.proxy_dir)
        ) as raw:
            temporary = Path(raw)
            (temporary / PROVIDER_FILENAME).write_text(
                generated.provider_text, encoding="utf-8"
            )
            config_path = temporary / CONFIG_FILENAME
            config_path.write_text(generated.config_text, encoding="utf-8")
            if generated.summary.get("external_ui"):
                self.metacubexd.link_for_home(temporary)
            return self._run_mihomo_test(binary, config_path, temporary)

    def _ensure_webshare_ui_link(self, target: InstanceInfo) -> dict[str, Any] | None:
        if not self._metacubexd_external_ui():
            return None
        return self.metacubexd.link_for_home(target.home)

    def _validate_webshare_apply(
        self,
        target: InstanceInfo,
    ) -> dict[str, Any]:
        binary = self._mihomo_binary(target)
        if not binary:
            return {
                "ok": None,
                "skipped": True,
                "output": "未找到 mihomo 可执行文件，跳过本地校验",
            }
        return self._run_mihomo_test(
            binary, self._webshare_config_path, Path(target.home)
        )

    @staticmethod
    def _write_private(path: Path, content: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            try:
                os.chmod(temporary, 0o600)
            except OSError:
                pass
            temporary.replace(path)
        finally:
            if temporary.exists():
                try:
                    temporary.unlink()
                except OSError:
                    pass

    def _remove_legacy_webshare_provider(self, target: InstanceInfo) -> None:
        provider_path = self._webshare_provider_path(target)
        legacy = self._webshare_config_dir / PROVIDER_FILENAME
        if provider_path is None or legacy == provider_path or not legacy.is_file():
            return
        try:
            legacy.unlink()
        except OSError:
            pass

    def _read_webshare_state(self) -> dict[str, Any] | None:
        path = self._webshare_state_path
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _write_webshare_state(self, state: Mapping[str, Any]) -> None:
        payload = json.dumps(dict(state), ensure_ascii=False, indent=2) + "\n"
        self._write_private(self._webshare_state_path, payload)

    def _prune_webshare_backups(self) -> None:
        root = self._webshare_backups_dir
        if not root.is_dir():
            return
        directories = sorted(
            (item for item in root.iterdir() if item.is_dir()),
            key=lambda item: item.name,
            reverse=True,
        )
        for stale in directories[MAX_BACKUPS:]:
            try:
                shutil.rmtree(stale)
            except OSError:
                pass

    def _backup_webshare_config(
        self,
        target: InstanceInfo,
        *,
        reason: str,
        summary: Mapping[str, Any] | None = None,
        include_live: bool = True,
    ) -> Path:
        root = self._webshare_backups_dir
        root.mkdir(parents=True, exist_ok=True)
        stamp = utc_now().strftime("%Y%m%dT%H%M%S%fZ")
        backup_dir = root / stamp
        backup_dir.mkdir(parents=True, exist_ok=False)
        live = Path(target.config_path) if target.config_path else None
        if include_live and live is not None and live.is_file():
            shutil.copy2(live, backup_dir / "live-config.yaml")
        runtime = self._webshare_runtime_config_path(target)
        if runtime is not None and runtime.is_file():
            shutil.copy2(runtime, backup_dir / "runtime-config.yaml")
        provider_path = self._webshare_provider_path(target)
        if provider_path is not None and provider_path.is_file():
            shutil.copy2(
                provider_path,
                backup_dir / "webshare-provider.yaml",
            )
        meta = {
            "created_at": isoformat(utc_now()),
            "reason": reason,
            "instance_id": target.id,
            "label": target.label,
            "live_config_path": target.config_path,
            "runtime_config_path": str(runtime) if runtime else "",
            "provider_path": str(provider_path) if provider_path else "",
            "provider_nodes": (summary or {}).get("provider_nodes", 0),
            "groups": [
                item.get("name", "")
                for item in (summary or {}).get("groups", [])
            ],
            "ports": [
                item.get("port")
                for item in (summary or {}).get("listeners", [])
            ],
        }
        (backup_dir / "meta.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        self._prune_webshare_backups()
        return backup_dir

    def _list_webshare_backups(self) -> list[dict[str, Any]]:
        root = self._webshare_backups_dir
        if not root.is_dir():
            return []
        result: list[dict[str, Any]] = []
        for path in sorted(
            (item for item in root.iterdir() if item.is_dir()),
            key=lambda item: item.name,
            reverse=True,
        )[:MAX_BACKUPS]:
            meta: dict[str, Any] = {}
            meta_path = path / "meta.json"
            if meta_path.is_file():
                try:
                    loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        meta = loaded
                except (OSError, ValueError):
                    pass
            result.append(
                {
                    "name": path.name,
                    "created_at": meta.get("created_at"),
                    "reason": meta.get("reason", ""),
                    "provider_nodes": meta.get("provider_nodes", 0),
                    "groups": meta.get("groups", []),
                    "ports": meta.get("ports", []),
                    "has_live_config": (path / "live-config.yaml").is_file(),
                    "has_provider": (
                        path / "webshare-provider.yaml"
                    ).is_file(),
                    "rollback_eligible": bool(
                        (path / "live-config.yaml").is_file()
                        and meta.get("reason")
                        not in {"pre-rollback", "provider-refresh"}
                    ),
                }
            )
        return result

    def _restore_webshare_backup(
        self,
        backup_dir: Path,
        target: InstanceInfo,
        *,
        reload: bool = True,
    ) -> None:
        live_backup = backup_dir / "live-config.yaml"
        if live_backup.is_file() and target.config_path:
            self._write_private(
                Path(target.config_path),
                live_backup.read_text(encoding="utf-8"),
            )
        runtime = self._webshare_runtime_config_path(target)
        if runtime is None:
            raise ProxyError(
                "WEBSHARE_CONFIG_HOME_MISSING",
                f"{target.label} 没有运行目录，无法恢复配置",
                409,
            )
        runtime_backup = backup_dir / "runtime-config.yaml"
        if runtime_backup.is_file():
            self._write_private(
                runtime,
                runtime_backup.read_text(encoding="utf-8"),
            )
        elif live_backup.is_file():
            # First apply has no previous runtime copy; use the previous live
            # content so the controller can reload a path under its home.
            self._write_private(
                runtime,
                live_backup.read_text(encoding="utf-8"),
            )
        provider_backup = backup_dir / "webshare-provider.yaml"
        if provider_backup.is_file():
            provider_path = self._webshare_provider_path(target)
            if provider_path is None:
                raise ProxyError(
                    "WEBSHARE_CONFIG_HOME_MISSING",
                    f"{target.label} 没有运行目录，无法恢复 provider",
                    409,
                )
            self._write_private(
                provider_path,
                provider_backup.read_text(encoding="utf-8"),
            )
        if reload:
            client = self._mihomo_factory(
                target.controller, target.secret, timeout=10.0
            )
            try:
                client.reload_config(str(runtime))
            finally:
                client.close()

    def _restore_after_webshare_failure(
        self,
        backup_dir: Path,
        target: InstanceInfo,
    ) -> None:
        try:
            self._restore_webshare_backup(backup_dir, target)
        except (ProxyError, OSError):
            # The caller already has the original error; a failed rollback is
            # reported through the returned message and audit instead.
            pass

    def _invalidate_webshare_target(self, instance_id: str) -> None:
        with self._lock:
            self._discovered_at = 0.0
            self._snapshots.pop(instance_id, None)
            self._structures.pop(instance_id, None)
        try:
            self.discover(force=True)
        except (ProxyError, OSError):
            pass

    def _audit_webshare_config(
        self,
        target: InstanceInfo | None,
        action: str,
        result: str,
        code: str,
        reason: str,
        summary: Mapping[str, Any] | None = None,
    ) -> None:
        event: dict[str, Any] = {
            "ts": isoformat(utc_now()),
            "action": action,
            "instance": target.id if target else "",
            "label": target.label if target else "webshare",
            "target": "webshare",
            "result": result,
            "code": code,
            "reason": reason,
        }
        if summary:
            event.update(
                {
                    "config_hash": summary.get("config_hash", ""),
                    "provider_hash": summary.get("provider_hash", ""),
                    "provider_nodes": summary.get("provider_nodes", 0),
                    "ports": [
                        item.get("port")
                        for item in summary.get("listeners", [])
                    ],
                }
            )
        try:
            self.proxy_dir.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def webshare_config_view(self) -> dict[str, Any]:
        target = self._webshare_target()
        state = self._read_webshare_state()
        provider_path = (
            self._webshare_provider_path(target) if target else None
        )
        if provider_path is None and state and state.get("provider_path"):
            provider_path = Path(str(state["provider_path"]))
        runtime_path = (
            self._webshare_runtime_config_path(target) if target else None
        )
        if runtime_path is None and state and state.get("runtime_config_path"):
            runtime_path = Path(str(state["runtime_config_path"]))
        provider_nodes = 0
        if state:
            try:
                provider_nodes = int(state.get("provider_nodes") or 0)
            except (TypeError, ValueError):
                provider_nodes = 0
        if (
            not provider_nodes
            and provider_path is not None
            and provider_path.is_file()
        ):
            try:
                provider = yaml.safe_load(
                    provider_path.read_text(encoding="utf-8")
                )
                if isinstance(provider, Mapping):
                    provider_nodes = len(provider.get("proxies") or [])
            except (OSError, ValueError, yaml.YAMLError):
                provider_nodes = 0
        pool_fetched_at = ""
        with self._lock:
            if self._webshare_pool:
                pool_fetched_at = str(
                    self._webshare_pool.get("fetched_at") or ""
                )
        provider_refreshed_at = str(
            (state or {}).get("provider_refreshed_at") or ""
        )
        provider_stale = bool(
            state
            and pool_fetched_at
            and provider_refreshed_at
            and pool_fetched_at > provider_refreshed_at
        )
        rolled_back = bool(state and state.get("rolled_back_at"))
        return {
            "target": self._webshare_target_view(target),
            "generated": self._webshare_config_path.is_file(),
            "applied": bool(state) and not rolled_back,
            "rolled_back": rolled_back,
            "provider_nodes": provider_nodes,
            "provider_path": (
                str(provider_path)
                if provider_path is not None and provider_path.is_file()
                else ""
            ),
            "config_path": (
                str(self._webshare_config_path)
                if self._webshare_config_path.is_file()
                else ""
            ),
            "runtime_config_path": (
                str(runtime_path)
                if runtime_path is not None and runtime_path.is_file()
                else ""
            ),
            "live_config_path": target.config_path if target else "",
            "state": state,
            "backups": self._list_webshare_backups(),
            "pool_fetched_at": pool_fetched_at,
            "provider_refreshed_at": provider_refreshed_at,
            "provider_stale": provider_stale,
            "warnings": (state or {}).get("warnings", []),
        }

    # ------------------------------------------------------------------
    # metacubexd panel
    # ------------------------------------------------------------------
    def metacubexd_status(self) -> dict[str, Any]:
        status = self.metacubexd.status()
        instances = self.discover()
        target = self._webshare_target()
        managed_id = target.id if target is not None else ""
        if not instances:
            status["instances"] = []
            return status
        with ThreadPoolExecutor(max_workers=min(6, len(instances))) as pool:
            status["instances"] = list(
                pool.map(
                    lambda item: self._panel_entry(
                        item,
                        status=status,
                        managed=item.id == managed_id,
                    ),
                    instances,
                )
            )
        return status

    def install_metacubexd(self) -> dict[str, Any]:
        try:
            result = self.metacubexd.install()
        except ProxyError as exc:
            self._audit_metacubexd("error", exc.code, exc.message)
            raise
        self._audit_metacubexd(
            "ok",
            "",
            f"version={result.get('version')} source={result.get('source_url')}",
        )
        return result

    def panel_view(self, instance_id: str) -> dict[str, Any]:
        instance = self._get_instance(instance_id)
        status = self.metacubexd.status()
        target = self._webshare_target()
        entry = self._panel_entry(
            instance,
            status=status,
            managed=target is not None and target.id == instance.id,
        )
        return {
            "instance": self._public_instance(instance),
            "metacubexd": status,
            "managed": entry["managed"],
            "external_ui": entry["external_ui"],
            "panel_url": entry["panel_url"],
            "available": entry["available"],
            "reason": entry["reason"],
            "http_status": entry["http_status"],
            "elapsed_ms": entry["elapsed_ms"],
        }

    def _panel_entry(
        self,
        instance: InstanceInfo,
        *,
        status: Mapping[str, Any],
        managed: bool = False,
    ) -> dict[str, Any]:
        external_ui = (
            read_external_ui(instance.config_path)
            if instance.config_path
            else ""
        )
        online = instance.status == "online"
        installed = bool(status.get("installed"))
        available = online and installed
        if not online:
            reason = "PROXY_CONTROLLER_UNREACHABLE"
        elif not installed:
            reason = "METACUBEXD_NOT_INSTALLED"
        else:
            reason = ""
        return {
            "id": instance.id,
            "label": instance.label,
            "status": instance.status,
            "controller": instance.controller,
            "managed": managed,
            "external_ui": external_ui,
            # The app hosts the same pinned build for every instance and
            # forwards controller traffic server-side.  The old per-instance
            # /ui/ route is no longer needed for the in-app panel.
            "panel_url": panel_path(instance.id),
            "available": available,
            "reason": reason,
            "http_status": None,
            "elapsed_ms": 0,
        }

    def panel_controller(self, instance_id: str) -> tuple[str, str]:
        """Return the loopback controller and secret for the panel proxy."""

        instance = self._get_instance(instance_id)
        if instance.status != "online":
            raise ProxyError(
                "PROXY_CONTROLLER_UNREACHABLE",
                f"{instance.label} 当前离线，无法转发面板请求",
                503,
            )
        return instance.controller, instance.secret

    def preview_webshare_config(self) -> dict[str, Any]:
        target = self._webshare_target()
        if target is None:
            raise ProxyError(
                "WEBSHARE_CONFIG_TARGET_MISSING",
                "没有发现带配置路径的 mihomo 实例，请先启动或登记 webshare 实例",
                409,
            )
        generated, _pool = self._generated_webshare_config(target)
        runtime_config_path = self._webshare_runtime_config_path(target)
        if runtime_config_path is None or not Path(target.home).is_dir():
            generated.summary["warnings"].append(
                "目标实例没有可用的 -d 运行目录，无法应用；provider 和运行配置必须放在该目录。"
            )
        conflicts = self._webshare_port_conflicts(target, generated.summary)
        validation = self._validate_webshare_preview(generated, target)
        return {
            "target": self._webshare_target_view(target),
            "summary": generated.summary,
            "conflicts": conflicts,
            "validation": validation,
            "provider_path": generated.summary["provider_path"],
            "config_path": str(self._webshare_config_path),
            "runtime_config_path": (
                str(runtime_config_path) if runtime_config_path else ""
            ),
            "live_config_path": target.config_path,
        }

    def apply_webshare_config(self, *, confirmation: bool = False) -> dict[str, Any]:
        if not confirmation:
            raise ProxyError(
                "PROXY_CONFIRMATION_REQUIRED",
                "应用 mihomo 配置会写文件并热重载实例，需要确认",
                409,
            )
        with self._webshare_config_lock:
            target = self._webshare_target()
            if target is None:
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_MISSING",
                    "没有发现带配置路径的 mihomo 实例",
                    409,
                )
            if target.status != "online":
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_OFFLINE",
                    f"{target.label} 当前离线，无法校验和重载",
                    409,
                )
            if not target.config_path:
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_MISSING",
                    f"{target.label} 没有发现配置路径，无法替换",
                    409,
                )
            provider_path = self._webshare_provider_path(target)
            runtime_config_path = self._webshare_runtime_config_path(target)
            if (
                provider_path is None
                or runtime_config_path is None
                or not Path(target.home).is_dir()
            ):
                raise ProxyError(
                    "WEBSHARE_CONFIG_HOME_MISSING",
                    f"{target.label} 没有可用的运行目录，provider 和运行配置必须放在 mihomo 的 -d 目录",
                    409,
                )
            generated, _pool = self._generated_webshare_config(target)
            conflicts = self._webshare_port_conflicts(target, generated.summary)
            if conflicts:
                ports = ", ".join(
                    f"{item['port']}(pid {item['pid']})" for item in conflicts
                )
                raise ProxyError(
                    "WEBSHARE_CONFIG_PORT_CONFLICT",
                    f"端口被其他进程占用：{ports}",
                    409,
                )
            backup = self._backup_webshare_config(
                target, reason="apply", summary=generated.summary
            )
            validation: dict[str, Any] = {
                "ok": None,
                "skipped": True,
                "output": "尚未校验",
            }
            try:
                self._write_private(
                    provider_path, generated.provider_text
                )
                self._write_private(
                    self._webshare_config_path, generated.config_text
                )
                self._ensure_webshare_ui_link(target)
                validation = self._validate_webshare_apply(target)
                if validation.get("ok") is False:
                    raise ProxyError(
                        "WEBSHARE_CONFIG_INVALID",
                        "mihomo 校验失败："
                        + str(validation.get("output") or "")[:500],
                        400,
                    )
                live = Path(target.config_path)
                self._write_private(runtime_config_path, generated.config_text)
                self._write_private(live, generated.config_text)
                client = self._mihomo_factory(
                    target.controller, target.secret, timeout=10.0
                )
                try:
                    client.reload_config(str(runtime_config_path))
                finally:
                    client.close()
            except ProxyError as exc:
                self._restore_after_webshare_failure(backup, target)
                self._audit_webshare_config(
                    target,
                    "webshare_config_apply",
                    "error",
                    exc.code,
                    exc.message,
                    generated.summary,
                )
                raise
            except Exception as exc:
                self._restore_after_webshare_failure(backup, target)
                self._audit_webshare_config(
                    target,
                    "webshare_config_apply",
                    "error",
                    "WEBSHARE_CONFIG_APPLY_FAILED",
                    type(exc).__name__,
                    generated.summary,
                )
                raise ProxyError(
                    "WEBSHARE_CONFIG_APPLY_FAILED",
                    f"应用配置失败：{type(exc).__name__}",
                    502,
                ) from exc

            self._remove_legacy_webshare_provider(target)
            state = dict(generated.summary)
            state.update(
                {
                    "version": 1,
                    "applied_at": isoformat(utc_now()),
                    "provider_refreshed_at": isoformat(utc_now()),
                    "instance_id": target.id,
                    "label": target.label,
                    "live_config_path": target.config_path,
                    "runtime_config_path": str(runtime_config_path),
                }
            )
            self._write_webshare_state(state)
            self._invalidate_webshare_target(target.id)
            self._audit_webshare_config(
                target,
                "webshare_config_apply",
                "ok",
                "",
                "",
                generated.summary,
            )
            return {
                "ok": True,
                "target": self._webshare_target_view(target),
                "summary": generated.summary,
                "validation": validation,
                "backup": backup.name,
                "state": state,
            }

    def rollback_webshare_config(
        self, *, confirmation: bool = False
    ) -> dict[str, Any]:
        if not confirmation:
            raise ProxyError(
                "PROXY_CONFIRMATION_REQUIRED",
                "回滚 mihomo 配置会写文件并热重载实例，需要确认",
                409,
            )
        with self._webshare_config_lock:
            target = self._webshare_target()
            if target is None:
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_MISSING",
                    "没有发现带配置路径的 mihomo 实例",
                    409,
                )
            if not target.config_path:
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_MISSING",
                    f"{target.label} 没有发现配置路径",
                    409,
                )
            backups = self._list_webshare_backups()
            candidates = [
                item for item in backups if item["rollback_eligible"]
            ]
            if not candidates:
                raise ProxyError(
                    "WEBSHARE_CONFIG_ROLLBACK_EMPTY",
                    "没有可回滚的 live 配置备份",
                    409,
                )
            latest = candidates[0]["name"]
            backup_dir = self._webshare_backups_dir / latest
            safety = self._backup_webshare_config(
                target, reason="pre-rollback"
            )
            try:
                self._restore_webshare_backup(backup_dir, target)
            except Exception as exc:
                try:
                    self._restore_webshare_backup(
                        safety, target, reload=False
                    )
                except (ProxyError, OSError):
                    pass
                raise ProxyError(
                    "WEBSHARE_CONFIG_ROLLBACK_FAILED",
                    f"回滚失败：{type(exc).__name__}",
                    502,
                ) from exc
            state = self._read_webshare_state() or {}
            state.update(
                {
                    "version": 1,
                    "rolled_back_at": isoformat(utc_now()),
                    "rollback_backup": latest,
                }
            )
            self._write_webshare_state(state)
            self._invalidate_webshare_target(target.id)
            self._audit_webshare_config(
                target,
                "webshare_config_rollback",
                "ok",
                "",
                latest,
            )
            return {
                "ok": True,
                "backup": latest,
                "target": self._webshare_target_view(target),
                "state": state,
            }

    def refresh_webshare_provider(self) -> dict[str, Any]:
        with self._webshare_config_lock:
            target = self._webshare_target()
            if target is None:
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_MISSING",
                    "没有发现带配置路径的 mihomo 实例",
                    409,
                )
            if target.status != "online":
                raise ProxyError(
                    "WEBSHARE_CONFIG_TARGET_OFFLINE",
                    f"{target.label} 当前离线，无法刷新 provider",
                    409,
                )
            state = self._read_webshare_state()
            provider_path = self._webshare_provider_path(target)
            if (
                not state
                or state.get("rolled_back_at")
                or provider_path is None
                or not provider_path.is_file()
            ):
                raise ProxyError(
                    "WEBSHARE_CONFIG_NOT_APPLIED",
                    "还没有应用过 webshare mihomo 配置",
                    409,
                )
            generated, _pool = self._generated_webshare_config(target)
            backup = self._backup_webshare_config(
                target,
                reason="provider-refresh",
                summary=generated.summary,
                include_live=False,
            )
            try:
                self._write_private(
                    provider_path, generated.provider_text
                )
                client = self._mihomo_factory(
                    target.controller, target.secret, timeout=10.0
                )
                try:
                    client.refresh_provider(PROVIDER_NAME)
                finally:
                    client.close()
            except Exception as exc:
                try:
                    self._restore_webshare_backup(
                        backup, target, reload=False
                    )
                except (ProxyError, OSError):
                    pass
                self._audit_webshare_config(
                    target,
                    "webshare_provider_refresh",
                    "error",
                    "WEBSHARE_PROVIDER_REFRESH_FAILED",
                    type(exc).__name__,
                    generated.summary,
                )
                raise ProxyError(
                    "WEBSHARE_PROVIDER_REFRESH_FAILED",
                    f"provider 刷新失败：{type(exc).__name__}",
                    502,
                ) from exc
            self._remove_legacy_webshare_provider(target)
            refreshed = dict(state)
            refreshed.update(
                {
                    "provider_refreshed_at": isoformat(utc_now()),
                    "provider_nodes": generated.summary["provider_nodes"],
                    "by_country": generated.summary["by_country"],
                    "provider_hash": generated.summary["provider_hash"],
                    "warnings": generated.summary["warnings"],
                }
            )
            self._write_webshare_state(refreshed)
            self._invalidate_webshare_target(target.id)
            self._audit_webshare_config(
                target,
                "webshare_provider_refresh",
                "ok",
                "",
                "",
                generated.summary,
            )
            return {
                "ok": True,
                "provider_nodes": generated.summary["provider_nodes"],
                "summary": generated.summary,
                "backup": backup.name,
                "state": refreshed,
            }

    # ------------------------------------------------------------------
    # Serialization and audit
    # ------------------------------------------------------------------
    def _public_instance(self, instance: InstanceInfo) -> dict[str, Any]:
        blocked = self._start_blocked_reason(instance)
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
            "config_path": instance.config_path,
            "home": instance.home,
            "startable": blocked == "",
            "start_blocked_reason": blocked,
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
        self._write_audit(
            {
                "ts": isoformat(utc_now()),
                "action": action,
                "instance": instance.id,
                "label": instance.label,
                "target": target,
                "result": result,
                "code": code,
                "reason": reason,
            }
        )

    def _audit_metacubexd(self, result: str, code: str, reason: str) -> None:
        self._write_audit(
            {
                "ts": isoformat(utc_now()),
                "action": "metacubexd_install",
                "instance": "",
                "label": "metacubexd",
                "target": self.metacubexd.status().get("version", ""),
                "result": result,
                "code": code,
                "reason": reason,
            }
        )

    def _write_audit(self, event: Mapping[str, Any]) -> None:
        try:
            self.proxy_dir.mkdir(parents=True, exist_ok=True)
            with self.audit_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(dict(event), ensure_ascii=False) + "\n")
        except OSError:
            pass
