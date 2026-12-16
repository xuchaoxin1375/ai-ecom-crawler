"""Best-effort discovery of local mihomo instances.

Discovery is deliberately conservative: it only returns loopback controllers
and never writes to a process or config.  Network probing is performed later by
the service so this module can be unit-tested without sockets.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Iterable, Mapping
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from .models import (
    InstanceInfo,
    ListenerInfo,
    ProxyError,
    map_listeners,
    validate_loopback_controller,
)
from .settings import ManualInstance

MAX_CONFIG_BYTES = 5 * 1024 * 1024
MAX_CONFIG_FILES = 40
_PROCESS_HINTS = ("mihomo", "clash")
ConfigReader = Callable[[Path], dict[str, Any] | None]


def _read_yaml(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file() or path.stat().st_size > MAX_CONFIG_BYTES:
            return None
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        return None
    return data if isinstance(data, dict) else None


def _normalize_controller(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.startswith(("0.0.0.0:", "[::]:", ":::")):
        text = text.replace("0.0.0.0:", "127.0.0.1:").replace("[::]:", "[::1]:").replace(":::", "[::1]:")
    try:
        return validate_loopback_controller(text)
    except ProxyError:
        return None


def _provider_intervals(config: Mapping[str, Any]) -> dict[str, int | None]:
    raw = config.get("proxy-providers")
    result: dict[str, int | None] = {}
    if not isinstance(raw, Mapping):
        return result
    for name, value in raw.items():
        if not isinstance(value, Mapping):
            continue
        try:
            interval = int(value.get("interval") or 0)
        except (TypeError, ValueError):
            interval = 0
        result[str(name)] = interval or None
    return result


def _listeners(config: Mapping[str, Any]) -> list[ListenerInfo]:
    raw_listeners = config.get("listeners")
    raw_rules = config.get("rules")
    listeners = raw_listeners if isinstance(raw_listeners, list) else []
    rules = raw_rules if isinstance(raw_rules, list) else []
    mapped = map_listeners(listeners, rules)
    return [ListenerInfo(**item) for item in mapped]


def _instance_id(controller: str, config_path: str) -> str:
    digest = hashlib.sha1(f"{controller}|{config_path}".encode()).hexdigest()[:10]
    return f"mh-{digest}"


def _client_label(name: str, home: Path | None) -> str:
    lowered = name.lower()
    if home is not None and "clash-verge" in home.name.lower():
        return "Clash Verge"
    if "mihomo" in lowered or "clash-meta" in lowered:
        return "mihomo"
    if "clash" in lowered:
        return "Clash"
    return name or "mihomo"


def _label(name: str, home: Path | None, config_path: Path | None, pid: int | None) -> str:
    client = _client_label(name, home)
    if home is not None and "clash-verge" in home.name.lower():
        return "Clash Verge"
    if home is not None and home.name and home.name not in {".", "/", "\\"}:
        return f"{client}/{home.name}"
    if config_path is not None:
        stem = config_path.name.removesuffix(".generated.yaml").removesuffix(".yaml")
        if stem:
            return f"{client}/{stem}"
    return f"{client}#{pid}" if pid else client


def _instance_from_config(
    controller: str,
    *,
    name: str,
    home: Path | None,
    config_path: Path | None,
    pid: int | None,
    source: str,
    config: Mapping[str, Any] | None,
    secret_override: str = "",
) -> InstanceInfo | None:
    config = config or {}
    secret = str(config.get("secret") or secret_override or "")
    mixed_port = config.get("mixed-port")
    try:
        mixed_port_number = int(mixed_port) if mixed_port is not None else None
    except (TypeError, ValueError):
        mixed_port_number = None
    return InstanceInfo(
        id=_instance_id(controller, str(config_path or "")),
        label=_label(name, home, config_path, pid),
        controller=controller,
        client=_client_label(name, home),
        pid=pid,
        config_path=str(config_path) if config_path is not None else "",
        home=str(home) if home is not None else "",
        mixed_port=mixed_port_number,
        listeners=_listeners(config),
        provider_intervals=_provider_intervals(config),
        source=source,
        secret=secret,
    )


def instance_from_path(
    controller: Any,
    config_path: str | Path | None,
    *,
    home: str | Path | None = None,
    label: str = "",
    instance_id: str = "",
    source: str = "config",
) -> InstanceInfo | None:
    """Build a candidate from an instance recorded outside discovery.

    The app-managed Webshare setup keeps its target (controller, live config
    and ``-d`` home) in ``proxy/webshare/state.json``.  When the process is not
    running, process discovery cannot see it; this helper restores the same
    candidate so the panel can still list and start it.
    """

    normalized = _normalize_controller(controller)
    path = Path(config_path).expanduser() if config_path else None
    if normalized is None or path is None or not path.is_file():
        return None
    home_path = Path(home).expanduser() if home else path.parent
    instance = _instance_from_config(
        normalized,
        name="mihomo",
        home=home_path,
        config_path=path,
        pid=None,
        source=source,
        config=_read_yaml(path),
    )
    if instance is None:
        return None
    if label.strip():
        instance.label = label.strip()
    if instance_id.strip():
        instance.id = instance_id.strip()
    return instance


def _parse_cmdline(cmdline: Iterable[str]) -> dict[str, str]:
    args = [str(item) for item in cmdline]
    flags = {
        "-d": "home",
        "--directory": "home",
        "-home": "home",
        "-f": "config",
        "--config": "config",
        "-ext-ctl": "controller",
        "--ext-ctl": "controller",
        "-secret": "secret",
        "--secret": "secret",
    }
    result: dict[str, str] = {}
    index = 0
    while index < len(args):
        token = args[index]
        lowered = token.lower()
        key = flags.get(lowered)
        if key is None and "=" in token:
            prefix, _, value = token.partition("=")
            key = flags.get(prefix.lower())
            if key is not None and value:
                result[key] = value
                index += 1
                continue
        if key is not None and index + 1 < len(args):
            value = args[index + 1]
            if not value.startswith("-") or key == "secret":
                result[key] = value
                index += 2
                continue
        index += 1
    return result


def _process_candidates(read_config: ConfigReader) -> list[InstanceInfo]:
    try:
        import psutil
    except ImportError:  # pragma: no cover - psutil is a runtime dependency
        return []
    candidates: list[InstanceInfo] = []
    # Reading cmdline for every process is the slowest part of discovery on
    # Windows (often >1s). Fetch only pid/name first and read cmdline for the
    # few processes whose executable name matches a known client.
    for process in psutil.process_iter(["pid", "name"]):
        try:
            info = process.info
            name = str(info.get("name") or "")
            lowered = name.lower()
            if not any(hint in lowered for hint in _PROCESS_HINTS):
                continue
            cmdline = process.cmdline() or []
            parsed = _parse_cmdline(cmdline)
            if not parsed.get("config") and not parsed.get("home") and not parsed.get("controller"):
                continue
            home = Path(parsed["home"]).expanduser() if parsed.get("home") else None
            config_path = Path(parsed["config"]).expanduser() if parsed.get("config") else None
            if config_path is not None and home is not None and not config_path.is_absolute():
                config_path = home / config_path
            config = read_config(config_path) if config_path is not None else None
            controller = _normalize_controller(parsed.get("controller"))
            if controller is None:
                controller = _normalize_controller((config or {}).get("external-controller"))
            if controller is None:
                continue
            instance = _instance_from_config(
                controller,
                name=name,
                home=home,
                config_path=config_path,
                pid=int(info.get("pid") or 0) or None,
                source="process",
                config=config,
                secret_override=str(parsed.get("secret") or ""),
            )
            if instance is not None:
                candidates.append(instance)
        except (psutil.Error, OSError, ValueError):
            continue
    return candidates


def _known_config_paths() -> list[Path]:
    home = Path.home()
    paths: list[Path] = []
    for directory in (
        home / "Desktop" / "mihomo-profiles",
        home / "mihomo-profiles",
        home / ".config" / "mihomo",
        home / ".config" / "clash",
    ):
        try:
            if directory.is_dir():
                paths.extend(sorted(directory.glob("*.yaml"))[:MAX_CONFIG_FILES])
        except OSError:
            continue
    appdata = os.environ.get("APPDATA")
    if appdata:
        for relative in (
            Path("io.github.clash-verge-rev.clash-verge-rev") / "clash-verge.yaml",
            Path("clash-verge") / "clash-verge.yaml",
        ):
            candidate = Path(appdata) / relative
            if candidate.is_file():
                paths.append(candidate)
    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        key = str(path.resolve())
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
        if len(unique) >= MAX_CONFIG_FILES:
            break
    return unique


def _path_key(path: Path) -> str:
    try:
        resolved = path.expanduser().resolve()
    except OSError:
        resolved = path.expanduser().absolute()
    return os.path.normcase(str(resolved))


def _manifest_homes() -> dict[str, Path]:
    """Map config paths to their mihomo home from local pid manifests.

    learnProxy style launchers keep ``<state>/<name>/mihomo.pid`` JSON with
    ``home`` and ``config``.  Offline config candidates need that home so
    relative provider paths resolve the same way on a later start.  Missing or
    malformed manifests are ignored rather than failing discovery.
    """

    home = Path.home()
    roots = (
        home / "mihomo-sticky",
        home / "mihomo-profiles",
        home / "Desktop" / "mihomo-profiles",
    )
    mapping: dict[str, Path] = {}
    for root in roots:
        try:
            if not root.is_dir():
                continue
            entries = sorted(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            manifest = entry / "mihomo.pid"
            try:
                if not manifest.is_file() or manifest.stat().st_size > 64 * 1024:
                    continue
                data = json.loads(manifest.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(data, Mapping):
                continue
            raw_config = str(data.get("config") or "").strip()
            raw_home = str(data.get("home") or "").strip()
            if not raw_config or not raw_home:
                continue
            mapping.setdefault(
                _path_key(Path(raw_config)), Path(raw_home).expanduser()
            )
    return mapping


def _config_candidates(
    read_config: ConfigReader,
    manifest_homes: Mapping[str, Path] | None = None,
) -> list[InstanceInfo]:
    candidates: list[InstanceInfo] = []
    manifests = manifest_homes or {}
    for path in _known_config_paths():
        config = read_config(path)
        if not config:
            continue
        controller = _normalize_controller(config.get("external-controller"))
        if controller is None:
            continue
        instance = _instance_from_config(
            controller,
            name="mihomo",
            home=manifests.get(_path_key(path), path.parent),
            config_path=path,
            pid=None,
            source="config",
            config=config,
        )
        if instance is not None:
            stem = path.name.removesuffix(".generated.yaml").removesuffix(".yaml")
            if stem:
                instance.label = f"mihomo/{stem}"
            candidates.append(instance)
    return candidates


def _manual_candidates(
    manual: Iterable[ManualInstance],
    read_config: ConfigReader,
    manifest_homes: Mapping[str, Path] | None = None,
) -> list[InstanceInfo]:
    candidates: list[InstanceInfo] = []
    manifests = manifest_homes or {}
    for item in manual:
        try:
            controller = validate_loopback_controller(item.controller)
        except ProxyError:
            continue
        config_path = Path(item.config_path).expanduser() if item.config_path else None
        existing_path = config_path if config_path and config_path.is_file() else None
        home: Path | None = None
        if item.home.strip():
            home = Path(item.home).expanduser()
        elif existing_path is not None:
            home = manifests.get(_path_key(existing_path)) or existing_path.parent
        instance = _instance_from_config(
            controller,
            name="mihomo",
            home=home,
            config_path=existing_path,
            pid=None,
            source="manual",
            config=read_config(existing_path) if existing_path is not None else None,
            secret_override=item.secret,
        )
        if instance is None:
            continue
        instance.label = item.label.strip() or instance.label
        instance.binary_path = item.binary_path.strip()
        candidates.append(instance)
    return candidates


def discover_instances(
    manual: Iterable[ManualInstance] | None = None,
) -> list[InstanceInfo]:
    """Return deduplicated local instances, manual entries first."""

    @cache
    def read_config(path: Path) -> dict[str, Any] | None:
        return _read_yaml(path)

    manifests = _manifest_homes()
    merged: dict[str, InstanceInfo] = {}
    for instance in _manual_candidates(manual or [], read_config, manifests):
        merged[instance.controller] = instance
    for instance in _process_candidates(read_config):
        current = merged.get(instance.controller)
        if current is None:
            merged[instance.controller] = instance
            continue
        # Keep the manual label/secret, but fill process metadata.
        current.pid = current.pid or instance.pid
        current.config_path = current.config_path or instance.config_path
        current.home = current.home or instance.home
        current.client = current.client or instance.client
        current.mixed_port = current.mixed_port or instance.mixed_port
        current.listeners = current.listeners or instance.listeners
        current.provider_intervals = current.provider_intervals or instance.provider_intervals
        current.secret = current.secret or instance.secret
    for instance in _config_candidates(read_config, manifests):
        current = merged.get(instance.controller)
        if current is None:
            merged[instance.controller] = instance
            continue
        current.config_path = current.config_path or instance.config_path
        current.home = current.home or instance.home
        current.mixed_port = current.mixed_port or instance.mixed_port
        current.listeners = current.listeners or instance.listeners
        current.provider_intervals = current.provider_intervals or instance.provider_intervals
        current.secret = current.secret or instance.secret
    return sorted(merged.values(), key=lambda item: (item.label.lower(), item.controller))
