"""Task-owned build workflow around a pluggable agent harness.

The workflow is deliberately narrow:

1. a task without a rule becomes ``needs_onboarding``;
2. the build agent receives a workspace brief and writes ``out/plan/rule.yaml``;
3. the host validates the rule in a bounded run and installs it as a candidate;
4. the task becomes rule-ready and can be started from the normal workbench flow.

The harness session itself remains an internal object; the API exposes only a
small build record, events and pending approvals.  This is the first vertical
slice of the user workflow, not a full build-session UI.
"""

from __future__ import annotations

import copy
import csv
import hashlib
import ipaddress
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections import Counter, deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

import yaml

from .build_check import attribute_evidence_status as _attribute_evidence_status
from .build_check import visual_evidence_status as _visual_evidence_status
from .build_models import BuildModelPool, ModelPoolError, model_metadata
from .build_trace_settings import load_build_trace_settings
from .execution import build_task, new_web_task_id, run_task
from .executor.preflight import format_preflight_errors, preflight_rule
from .harness import (
    BuildService,
    BuildTask,
    BuildWorkspace,
    HarnessEvent,
)
from .harness.adapter import BuildSession
from .harness.capabilities import EngineCapabilities, load_engine_capabilities
from .harness.contracts import HarnessDescriptor, SessionRef
from .harness.dependencies import (
    DependencyPolicy,
    install_with_pip,
    install_with_uv,
    verify_with_python,
)
from .harness.efficiency import (
    SCHEMA_VERSION,
    build_efficiency_report,
    load_efficiency_report,
    write_efficiency_report,
)
from .harness.provider import (
    HarnessConfig,
    HarnessProviderError,
    default_harness_id,
    find_harness_provider,
    get_harness_provider,
    harness_descriptor,
)
from .harness.runtime_env import (
    child_environment_overlay,
    format_agent_rules,
    format_brief_line,
    resolve_build_python,
    runtime_payload,
)
from .harness.trace import (
    build_trace,
    render_trace_markdown,
    sanitize_visible_text,
    strip_ansi,
)
from .robots import extract_sitemaps, robots_url_for
from .rule_diff import (
    build_change_summary,
    compare_product_samples,
    feedback_issue_checks,
    normalize_validation,
)
from .runtime import target as _runtime_target
from .runtime.archive import prefetch_rule_samples
from .runtime.models import (
    BuildRecord,
    BuildTarget,
    EffectiveTarget,
    RuleVersion,
    SiteRule,
    utc_now,
)
from .runtime.rule import RuleError, load_rule
from .runtime.store import RequestConflictError, RuleVersionError, TaskStore
from .runtime.target import (
    effective_target_changed,
    normalize_site,
    resolve_effective_target,
    rule_domains,
    rule_has_catalog_discovery,
    target_entry,
    target_entry_mode,
    target_rule_mismatches,
)
from .workbench_run_config import resolve_workbench_run_config

ACTIVE_TASK_STATES = {"DRAFT", "QUEUED", "RUNNING", "PAUSING", "PAUSED"}

ACTIVE_BUILD_STATES = {
    "QUEUED",
    "CREATED",
    "RUNNING",
    "PAUSING",
    "PAUSED",
    "CANCELLING",
    "VALIDATING",
}
# States that hold the single build slot. QUEUED waits for it instead of
# occupying it, so restart and shutdown must leave queued rows alone.
RUNNING_BUILD_STATES = ACTIVE_BUILD_STATES - {"QUEUED"}
TERMINAL_BUILD_STATES = {"CANCELLED", "FINISHED"}
PROMPT_TEXT_LIMIT = 4000
PROMPT_BRIEF_LIMIT = 40000
SAFE_PERMISSIONS = {
    "bash",
    "browser",
    "edit",
    "read",
    "shell",
    "webfetch",
    "websearch",
    "write",
}
MARKET_CURRENCY = _runtime_target.MARKET_CURRENCY
RULE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
SITE_DETERMINED_LABEL = "determined from the site"
TIMELINE_LIMIT = 200
TIMELINE_CHANGE_BUDGET = 96_000
TIMELINE_WRITE_BUDGET = 48_000
BUILD_SESSION_TITLE_LIMIT = 90
BUILD_SESSION_TITLE_LABELS = {
    "build": "构建规则",
    "repair": "修复规则",
    "rebuild": "重写规则",
}
REPLAY_MAX_BYTES = 64 * 1024
REPLAY_FILE_BYTES = 16 * 1024
_REPLAY_SECRET_PATTERNS = (
    (
        re.compile(
            r"(?i)\b(authorization|cookie|set-cookie|x-api-key|api[_-]?key|"
            r"token|password|secret)\b\s*[:=]\s*(?:bearer\s+)?[^\s,;]+"
        ),
        r"\1: [redacted]",
    ),
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer [redacted]"),
    (re.compile(r"(?i)(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[redacted]@"),
)


def _redact_replay_text(text: str, limit: int = REPLAY_FILE_BYTES) -> str:
    redacted = text
    for pattern, replacement in _REPLAY_SECRET_PATTERNS:
        redacted = pattern.sub(replacement, redacted)
    if len(redacted) > limit:
        redacted = redacted[: max(0, limit - 40)] + "\n[truncated by host]"
    return redacted


def build_session_title(
    mode: str,
    *,
    node_name: str | None,
    site_key: str | None,
) -> str:
    """Return the human-readable agent session title for one build."""
    label = BUILD_SESSION_TITLE_LABELS.get(mode, "构建规则")
    name = " ".join((node_name or "").split())
    key = " ".join((site_key or "").split())
    if name and key and name != key:
        title = f"{label} · {name}（{key}）"
    elif name or key:
        title = f"{label} · {name or key}"
    else:
        title = label
    return title[:BUILD_SESSION_TITLE_LIMIT]


ROBOTS_USER_AGENT = "ecom-crawler-build/0.1"
ROBOTS_TIMEOUT_SECONDS = 10.0
MODEL_POOL_SETTING = "build_model_pool"
MODEL_DEFAULT_SETTING = "build_model_default"
ONBOARDING_BUDGET_SETTING = "build_onboarding_budget"
DEFAULT_BUILD_SECONDS = 1200
logger = logging.getLogger(__name__)


def _probe_robots(
    entry_url: str, proxy: str | None = None
) -> tuple[str, list[str]]:
    """Fetch robots.txt opportunistically and retain only Sitemap declarations.

    Build-time exploration uses shell/curl tools, so the host performs this
    probe once and passes the Sitemap URLs to the agent. A missing or unreadable
    robots.txt never blocks the build; ``Disallow``/``Crawl-delay`` are not
    parsed or enforced.
    """
    try:
        robots_url = robots_url_for(entry_url)
    except ValueError as exc:
        return f"robots.txt skipped: {exc}", []
    handlers: list[Any] = []
    if proxy:
        handlers.append(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        robots_url,
        headers={"User-Agent": ROBOTS_USER_AGENT, "Accept": "text/plain,*/*"},
    )
    try:
        with opener.open(request, timeout=ROBOTS_TIMEOUT_SECONDS) as response:
            status = int(getattr(response, "status", 200))
            body = response.read(1_000_000)
    except urllib.error.HTTPError as exc:
        return f"robots.txt HTTP {exc.code}", []
    except Exception as exc:  # noqa: BLE001 - opportunistic network boundary
        return f"robots.txt fetch failed: {type(exc).__name__}: {exc}", []
    if not 200 <= status < 300:
        return f"robots.txt HTTP {status}", []
    sitemaps = extract_sitemaps(body, base_url=entry_url)
    if sitemaps:
        return f"robots.txt sitemap lines: {len(sitemaps)}", sitemaps
    return "robots.txt has no Sitemap lines", []


class BuildError(ValueError):
    """Raised when a build cannot start or is invalid for the site."""


Validator = Callable[..., dict[str, Any]]


def default_model() -> dict[str, Any] | None:
    provider = os.environ.get("ECOM_BUILD_MODEL_PROVIDER", "opencode-go").strip()
    model_id = os.environ.get("ECOM_BUILD_MODEL_ID", "deepseek-v4.1-flash").strip()
    variant = os.environ.get("ECOM_BUILD_MODEL_VARIANT", "high").strip()
    if not provider or not model_id or provider.lower() in {"none", "off"}:
        return None
    model: dict[str, Any] = {"providerID": provider, "id": model_id}
    if variant:
        model["variant"] = variant
    return model


KNOWN_MODEL_INPUT_MODALITIES = {
    # Fallback for the curated models when OpenCode discovery has not run yet.
    # Discovered metadata wins; this only avoids turning a known capability
    # into "unknown" on a fresh process.
    "commandcode/deepseek/deepseek-v4.1-flash": ("text", "image"),
    "opencode-go/deepseek-v4.1-flash": ("text", "image"),
}


def _model_input_modalities(model: dict[str, Any] | None) -> list[str]:
    """Return the discovered input modalities for a selected build model."""

    if not model:
        return []
    ref = f"{model.get('providerID') or ''}/{model.get('id') or ''}"
    metadata = model_metadata(ref) or {}
    capabilities = metadata.get("capabilities")
    capabilities = capabilities if isinstance(capabilities, dict) else {}
    raw = capabilities.get("input")
    if isinstance(raw, list):
        values = [str(item) for item in raw if isinstance(item, str) and item]
        if values:
            return values
    return list(KNOWN_MODEL_INPUT_MODALITIES.get(ref, ()))


def _model_vision_support(model: dict[str, Any] | None) -> str:
    """Return ``supported``, ``unsupported`` or ``unknown`` for image input."""

    inputs = _model_input_modalities(model)
    if not inputs:
        return "unknown"
    return "supported" if "image" in inputs else "unsupported"


def _attribute_profile(category: str) -> dict[str, Any]:
    """Return a small expected-attribute checklist for the task category."""

    text = (category or "").strip().casefold()
    if any(word in text for word in ("农", "园艺", "肥料", "种子", "农药", "agric")):
        return {
            "key": "agriculture",
            "expected": [
                "net_weight_or_volume",
                "formulation",
                "active_ingredient",
                "application",
                "safety_interval",
                "registration",
            ],
        }
    if any(word in text for word in ("服装", "衣", "鞋", "帽", "穿戴", "apparel", "wear")):
        return {
            "key": "wearables",
            "expected": [
                "size",
                "color",
                "material",
                "fit",
                "gender",
                "age",
                "care",
            ],
        }
    if any(
        word in text
        for word in ("运动", "体育", "户外", "骑行", "滑雪", "滑板", "sport", "outdoor")
    ):
        return {
            "key": "sports",
            "expected": [
                "size",
                "color",
                "material",
                "certification",
                "weight",
                "sport",
                "skill_level",
            ],
        }
    return {
        "key": "generic",
        "expected": [
            "size",
            "color",
            "material",
            "dimensions",
            "weight",
            "model",
            "certification",
        ],
    }


def default_permissions(
    workspace: str | Path | None = None,
    *,
    skill_roots: list[str] | None = None,
    proxy_registry: str | Path | None = None,
) -> list[dict[str, Any]]:
    """Build-session permissions.

    Host skills and the local page/browser MCP tools are shared deliberately.
    The workspace keeps ``input/`` read-only and limits host writes to ``out/``
    and ``work/``; ``shell`` keeps the host user's authority, so this is a
    guardrail rather than an OS sandbox.
    """
    rules: list[dict[str, Any]] = [
        {"action": "question", "resource": "*", "effect": "deny"},
        {"action": "skill", "resource": "*", "effect": "allow"},
        {"action": "subagent", "resource": "*", "effect": "deny"},
        {"action": "read", "resource": "*", "effect": "allow"},
        {"action": "edit", "resource": "*", "effect": "allow"},
        {"action": "write", "resource": "*", "effect": "allow"},
        {"action": "bash", "resource": "*", "effect": "allow"},
        {"action": "shell", "resource": "*", "effect": "allow"},
        {"action": "webfetch", "resource": "*", "effect": "allow"},
        {"action": "websearch", "resource": "*", "effect": "allow"},
        {"action": "browser", "resource": "*", "effect": "allow"},
        {"action": "shell", "resource": "git push *", "effect": "deny"},
        {"action": "shell", "resource": "sudo *", "effect": "deny"},
        {"action": "bash", "resource": "git push *", "effect": "deny"},
        {"action": "bash", "resource": "sudo *", "effect": "deny"},
    ]
    if workspace is None:
        return rules
    root = Path(workspace).resolve().as_posix().rstrip("/")
    rules.extend(
        [
            # Unknown MCP tools/resources stay denied; the known page tools and
            # the host-owned dependency bridge are re-allowed below.
            # External-directory rules also contain an underscore, so they are
            # re-allowed separately.
            {"action": "*_*", "resource": "*", "effect": "deny"},
            {
                "action": "request_dependency",
                "resource": "*",
                "effect": "allow",
            },
            {"action": "browse_*", "resource": "*", "effect": "allow"},
            {"action": "htmlmini_*", "resource": "*", "effect": "allow"},
            {"action": "external_directory", "resource": "*", "effect": "deny"},
            {
                "action": "external_directory",
                "resource": "../input*",
                "effect": "allow",
            },
            {
                "action": "external_directory",
                "resource": "../out*",
                "effect": "allow",
            },
            {
                "action": "external_directory",
                "resource": f"{root}/input",
                "effect": "allow",
            },
            {
                "action": "external_directory",
                "resource": f"{root}/input/*",
                "effect": "allow",
            },
            {
                "action": "external_directory",
                "resource": f"{root}/out",
                "effect": "allow",
            },
            {
                "action": "external_directory",
                "resource": f"{root}/out/*",
                "effect": "allow",
            },
            {"action": "read", "resource": f"{root}/control", "effect": "deny"},
            {"action": "read", "resource": f"{root}/control/*", "effect": "deny"},
            {"action": "read", "resource": f"{root}/logs", "effect": "deny"},
            {"action": "read", "resource": f"{root}/logs/*", "effect": "deny"},
            {"action": "read", "resource": "../control*", "effect": "deny"},
            {"action": "read", "resource": "../logs*", "effect": "deny"},
            {"action": "edit", "resource": f"{root}/input", "effect": "deny"},
            {"action": "edit", "resource": f"{root}/input/*", "effect": "deny"},
            {"action": "edit", "resource": f"{root}/control", "effect": "deny"},
            {"action": "edit", "resource": f"{root}/control/*", "effect": "deny"},
            {"action": "edit", "resource": f"{root}/logs", "effect": "deny"},
            {"action": "edit", "resource": f"{root}/logs/*", "effect": "deny"},
            {"action": "edit", "resource": "../input*", "effect": "deny"},
            {"action": "edit", "resource": "../control*", "effect": "deny"},
            {"action": "edit", "resource": "../logs*", "effect": "deny"},
        ]
    )
    for skill_root in skill_roots or []:
        resolved = Path(skill_root).resolve().as_posix().rstrip("/")
        rules.extend(
            [
                {
                    "action": "external_directory",
                    "resource": resolved,
                    "effect": "allow",
                },
                {
                    "action": "external_directory",
                    "resource": f"{resolved}/*",
                    "effect": "allow",
                },
                {"action": "edit", "resource": resolved, "effect": "deny"},
                {"action": "edit", "resource": f"{resolved}/*", "effect": "deny"},
            ]
        )
    if proxy_registry is not None:
        # The registry is a deliberate, single-file exception: the build agent
        # may read local exits but must not edit the operator's registry or
        # browse the rest of the user's home directory.
        registry = Path(proxy_registry).expanduser().resolve().as_posix()
        rules.extend(
            [
                {
                    "action": "external_directory",
                    "resource": registry,
                    "effect": "allow",
                },
                {"action": "read", "resource": registry, "effect": "allow"},
                {"action": "edit", "resource": registry, "effect": "deny"},
            ]
        )
    return rules


def normalize_permission_rules(
    rules: list[dict[str, Any]] | None,
) -> list[dict[str, str]]:
    """Validate extra session rules.

    Extra rules are appended after :func:`default_permissions`; OpenCode uses
    the last matching rule, so callers can use them to turn a default ``allow``
    into ``ask`` without rebuilding the workspace-specific rules.
    """

    normalized: list[dict[str, str]] = []
    for rule in rules or []:
        if not isinstance(rule, dict):
            raise BuildError("permission rules must be objects")
        action = str(rule.get("action") or "").strip()
        resource = str(rule.get("resource") or "*").strip()
        effect = str(rule.get("effect") or "").strip().lower()
        if not action:
            raise BuildError("permission rule action is required")
        if effect not in {"allow", "deny", "ask"}:
            raise BuildError(f"unsupported permission effect: {effect}")
        normalized.append(
            {"action": action, "resource": resource, "effect": effect}
        )
    return normalized


def dependency_policy_from_env() -> DependencyPolicy:
    """Build an opt-in dependency policy from explicit environment settings.

    Production defaults to an empty policy: a build may request a package, but
    the host will not install anything until an operator wires a dedicated build
    interpreter and allowlist.  ``ECOM_BUILD_PYTHON`` selects that interpreter;
    ``ECOM_BUILD_DEPENDENCY_ALLOWLIST`` is a comma-separated ``name==version``
    list.  Without the interpreter, the policy stays empty even if an allowlist
    is present.
    """

    python = os.environ.get("ECOM_BUILD_PYTHON", "").strip()
    if not python:
        return DependencyPolicy.empty()
    path = Path(python).expanduser()
    if not path.is_file():
        raise BuildError(f"ECOM_BUILD_PYTHON is not a file: {path}")
    allowlist: dict[str, dict[str, str]] = {}
    raw = os.environ.get("ECOM_BUILD_DEPENDENCY_ALLOWLIST", "")
    for item in raw.split(","):
        entry = item.strip()
        if not entry:
            continue
        if "==" not in entry:
            raise BuildError(
                "ECOM_BUILD_DEPENDENCY_ALLOWLIST entries must be name==version"
            )
        name, version = (part.strip() for part in entry.split("==", 1))
        if not name or not version:
            raise BuildError(
                "ECOM_BUILD_DEPENDENCY_ALLOWLIST entries must be name==version"
            )
        allowlist[name] = {"version": version}
    return DependencyPolicy(
        allowlist=allowlist,
        build_python=path,
        installers={"pip": install_with_pip, "uv": install_with_uv},
        verifier=verify_with_python,
    )


def _rule_needs_browser(rule: Any) -> bool:
    """Return whether any declared URL type needs a browser engine."""
    if str(getattr(rule, "kind", "")) == "hybrid":
        return True
    fetch = getattr(rule, "fetch", {}) or {}
    browser_engines = {"browser", "stealth"}
    if str(fetch.get("default_engine", "")).lower() in browser_engines:
        return True
    per_type = fetch.get("per_url_type")
    if isinstance(per_type, dict):
        for settings in per_type.values():
            if isinstance(settings, dict) and str(
                settings.get("engine", "")
            ).lower() in browser_engines:
                return True
    return False


def _rule_requires_headful(rule: Any) -> bool:
    """Return whether the rule explicitly asks for a visible browser."""
    fetch = getattr(rule, "fetch", {}) or {}
    browser = fetch.get("browser")
    return isinstance(browser, dict) and browser.get("headless") is False


def validation_seconds_for_rule(
    rule_path: Path,
    *,
    default: int,
    browser_default: int,
) -> int:
    """Raise the host-validation budget for rules that use a browser.

    Browser product pages are much slower than static HTML; the pilot's
    120-second budget validated only one of six products.  A rule that loads
    fails validation before this helper is called, so the fallback is only a
    defensive default.
    """
    base = max(1, int(default))
    try:
        rule = load_rule(rule_path)
    except Exception:  # noqa: BLE001 - validation reports the rule error later
        return base
    if _rule_needs_browser(rule):
        return max(base, max(1, int(browser_default)))
    return base


def default_validator(
    rule_path: Path,
    work_dir: Path,
    max_products: int,
    max_seconds: int,
    proxy: str | None = None,
    *,
    archive_mode: str = "off",
    archive_root: str | Path | None = None,
    archive_sample_limit: int = 20,
    archive_max_bytes: int | None = None,
    archive_reuse: bool = False,
    seed_urls: list[str] | None = None,
    discover: bool = True,
    target_entry: str | None = None,
    browser_assist: bool | None = None,
) -> dict[str, Any]:
    """Run the bounded validation task in an isolated ledger/output tree."""
    work_dir.mkdir(parents=True, exist_ok=True)
    task_id = f"validate-{uuid.uuid4().hex[:10]}"
    result, task_dir = run_task(
        rule_path=rule_path,
        db_path=work_dir / "validation.db",
        out_root=work_dir / "out",
        task_id=task_id,
        task_type="product",
        max_urls=max(10, max_products * 3),
        max_products=max_products,
        max_seconds=max_seconds,
        max_attempts=1,
        per_domain_rps=1.0,
        proxy=proxy,
        archive_mode=archive_mode,
        archive_root=archive_root,
        archive_sample_limit=archive_sample_limit,
        archive_max_bytes=archive_max_bytes,
        archive_reuse=archive_reuse,
        seed_urls=seed_urls,
        discover=discover,
        target_entry=target_entry,
        browser_assist=browser_assist,
    )
    result["failure_samples"] = _validation_failure_samples(work_dir, task_id)
    currencies: dict[str, int] = {}
    products_path = task_dir / "products.csv"
    if not products_path.is_file():
        products_path = task_dir / "export" / "products.csv"
    if products_path.is_file():
        with products_path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                currency = str(row.get("price_currency") or "").strip().upper()
                if currency:
                    currencies[currency] = currencies.get(currency, 0) + 1
    result["currencies"] = currencies
    result["product_samples"] = _product_samples(products_path)
    return result


def _product_samples(products_path: Path, *, limit: int = 20) -> list[dict[str, Any]]:
    """Read the bounded validation CSV into comparable product records."""
    if not products_path.is_file():
        return []
    samples: list[dict[str, Any]] = []
    with products_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            samples.append(
                {
                    "source_url": str(row.get("source_url") or "").strip(),
                    "name": str(row.get("name") or "").strip(),
                    "price_amount": str(row.get("price_amount") or "").strip(),
                    "price_currency": str(
                        row.get("price_currency") or ""
                    ).strip().upper(),
                    "primary_image_url": str(
                        row.get("primary_image_url") or ""
                    ).strip(),
                    "description_html": str(
                        row.get("description_html") or ""
                    ).strip(),
                }
            )
            if len(samples) >= limit:
                break
    return [sample for sample in samples if sample["source_url"]]


def _safe_filename(value: str) -> str:
    cleaned = RULE_NAME_RE.sub("-", value).strip("-")
    return cleaned or "rule"


def _build_id_slug(target: BuildTarget) -> str:
    """Return a short, path-safe site label for a human-readable build id."""
    raw = (target.site_key or target.domain or "").strip().lower()
    raw = raw.removeprefix("www.")
    slug = re.sub(r"[^a-z0-9.-]+", "-", raw)
    slug = re.sub(r"-{2,}", "-", slug).strip("-.")
    return slug[:40].strip("-.")


def _seconds_since(value: str | None, *, end: str | None = None) -> float | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        # Older rows or external tooling may store naive timestamps; the
        # application writes UTC, so treat naive values as UTC instead of
        # failing the build detail response.
        parsed = parsed.replace(tzinfo=UTC)
    if end:
        try:
            finished = datetime.fromisoformat(end)
        except ValueError:
            finished = datetime.now(UTC)
    else:
        finished = datetime.now(UTC)
    if finished.tzinfo is None:
        finished = finished.replace(tzinfo=UTC)
    return max(0.0, (finished - parsed).total_seconds())


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip() == "1"


def _budget_value(explicit: int | None, env_name: str) -> int | None:
    """Resolve an optional per-build budget from an argument or environment.

    ``None`` keeps the budget unset so existing callers remain unlimited.
    A non-positive environment value is treated as unset; malformed values
    fail at startup instead of silently disabling the guard.
    """
    if explicit is not None:
        value = int(explicit)
        return value if value > 0 else None
    raw = os.environ.get(env_name, "").strip()
    if not raw:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise BuildError(f"{env_name} must be an integer") from exc
    return value if value > 0 else None


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _validate_proxy(value: str) -> None:
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https", "socks5"} or not parsed.netloc:
        raise BuildError("proxy must be an http(s) or socks5 URL")
    if parsed.username or parsed.password:
        raise BuildError("proxy URL must not contain credentials")


def _mask_proxy(value: str | None) -> str | None:
    if not value:
        return None
    parsed = urlsplit(value)
    if parsed.username or parsed.password:
        host = parsed.hostname or ""
        port = f":{parsed.port}" if parsed.port else ""
        return f"{parsed.scheme}://***@{host}{port}"
    return value


def _bounded_text(value: Any, limit: int) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text[:limit] if text else None


def _proxy_key(value: str) -> str:
    """Normalize a proxy URL for registry membership checks."""

    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        return value.strip().lower()
    scheme = (parsed.scheme or "").lower()
    host = (parsed.hostname or "").lower()
    if port is None:
        port = {"http": 80, "https": 443, "socks5": 1080}.get(scheme)
    return f"{scheme}://{host}:{port}" if port else f"{scheme}://{host}"


def _proxy_is_loopback(value: str) -> bool:
    try:
        host = (urlsplit(value).hostname or "").strip().lower()
    except ValueError:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _proxy_registry_urls(path: Path) -> tuple[set[str], str | None]:
    """Read registered proxy URLs without exposing the file to the caller."""

    if not path.is_file():
        return set(), f"proxy registry not found: {path}"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return set(), f"proxy registry unreadable: {type(exc).__name__}"
    if not isinstance(payload, dict):
        return set(), "proxy registry must be a JSON object"
    urls: set[str] = set()
    proxies = payload.get("proxies")
    if isinstance(proxies, list):
        for item in proxies:
            if isinstance(item, dict):
                url = str(item.get("url") or "").strip()
                if url:
                    urls.add(_proxy_key(url))
    instances = payload.get("instances")
    if isinstance(instances, list):
        for item in instances:
            if isinstance(item, dict):
                mixed = str(item.get("mixed") or "").strip()
                if mixed:
                    urls.add(_proxy_key(mixed))
    return urls, None


def _agent_egress_choice(
    workspace_root: Path,
    recorded_proxy: str | None,
    registry: Path,
) -> tuple[str | None, dict[str, Any]]:
    """Resolve the agent's optional egress choice.

    The recorded proxy stays authoritative unless the agent wrote a valid
    choice.  Invalid or untrusted choices are reported through the returned
    metadata and never silently replace the recorded value.
    """

    path = Path(workspace_root) / "out" / "plan" / "egress.json"
    info: dict[str, Any] = {
        "source": "recorded",
        "mode": "proxy" if recorded_proxy else "direct",
        "recorded_proxy": _mask_proxy(recorded_proxy),
        "error": None,
    }
    if not path.is_file():
        return recorded_proxy, info
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        info["error"] = f"invalid egress file: {type(exc).__name__}"
        return recorded_proxy, info
    if not isinstance(payload, dict):
        info["error"] = "egress file must be a JSON object"
        return recorded_proxy, info

    mode = str(payload.get("mode") or "").strip().lower()
    raw_proxy = payload.get("proxy")
    proxy = str(raw_proxy).strip() if raw_proxy is not None else ""
    if not mode:
        mode = "proxy" if proxy else "direct"
    if mode not in {"proxy", "direct"}:
        info["error"] = f"unsupported egress mode: {mode}"
        return recorded_proxy, info

    info.update(
        {
            "source": "agent",
            "mode": mode,
            "name": _bounded_text(payload.get("name"), 120),
            "reason": _bounded_text(payload.get("reason"), 500),
            "probed_at": _bounded_text(payload.get("probed_at"), 80),
        }
    )
    evidence = payload.get("evidence")
    if isinstance(evidence, dict):
        try:
            encoded = json.dumps(evidence, ensure_ascii=False)
        except (TypeError, ValueError):
            encoded = ""
        info["evidence"] = (
            evidence if len(encoded) <= 2000 else {"truncated": True}
        )

    if mode == "direct":
        return None, info
    if not proxy:
        info["source"] = "recorded"
        info["mode"] = "proxy" if recorded_proxy else "direct"
        info["error"] = "proxy mode requires a proxy URL"
        return recorded_proxy, info
    try:
        _validate_proxy(proxy)
    except BuildError as exc:
        info["source"] = "recorded"
        info["mode"] = "proxy" if recorded_proxy else "direct"
        info["error"] = str(exc)
        return recorded_proxy, info

    urls, registry_error = _proxy_registry_urls(registry)
    if not (_proxy_is_loopback(proxy) or _proxy_key(proxy) in urls):
        info["source"] = "recorded"
        info["mode"] = "proxy" if recorded_proxy else "direct"
        info["error"] = (
            "proxy is not in the local registry and is not loopback"
            + (f" ({registry_error})" if registry_error else "")
        )
        return recorded_proxy, info

    info["proxy"] = _mask_proxy(proxy)
    return proxy, info


def _workspace_events(workspace: BuildWorkspace) -> list[HarnessEvent]:
    """Load normalized events written before a service restart."""
    try:
        lines = workspace.session_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events: list[HarnessEvent] = []
    for line in lines:
        if not line.strip():
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        event_type = str(payload.get("type") or "")
        if not event_type:
            continue
        data = payload.get("data")
        events.append(
            HarnessEvent(
                type=event_type,
                source_type=str(payload.get("source_type") or ""),
                session_id=(
                    str(payload["session_id"])
                    if payload.get("session_id")
                    else None
                ),
                data=dict(data) if isinstance(data, dict) else {},
                created_at=str(payload.get("created_at") or utc_now()),
            )
        )
    return events


def _entry_url(site: BuildTarget) -> str:
    parsed = normalize_site(site.input_value)
    if parsed.error or not parsed.site_key:
        raise BuildError(f"site URL is not usable: {parsed.error or site.input_value}")
    value = site.input_value.strip()
    if "://" not in value:
        value = f"https://{value}"
    parts = urlsplit(value)
    return urlunsplit((parts.scheme or "https", parts.netloc, parts.path or "/", parts.query, ""))


def _origin(entry_url: str) -> str:
    parts = urlsplit(entry_url)
    return f"{parts.scheme}://{parts.netloc}"


def _validation_failure_samples(
    work_dir: Path, task_id: str, *, limit: int = 5
) -> list[dict[str, str]]:
    """Read failed product items from the bounded validation ledger."""
    db_path = work_dir / "validation.db"
    if not db_path.is_file():
        return []
    try:
        store = TaskStore(db_path)
        items = store.items(task_id, "product")
    except Exception:
        logger.debug("validation failure samples unavailable", exc_info=True)
        return []
    samples: list[dict[str, str]] = []
    for item in items:
        if item.state != "FAILED":
            continue
        reason = str(item.result.get("reason") or item.failure_class or "failed")
        detail = str(item.result.get("detail") or "")
        samples.append({"url": item.url, "reason": reason, "detail": detail})
        if len(samples) >= limit:
            break
    return samples


def _runtime_task_lines(runtime: dict[str, Any]) -> str:
    if not runtime:
        return "- No finished task result is recorded for this site yet."
    counts = runtime.get("counts") if isinstance(runtime.get("counts"), dict) else {}
    coverage = (
        runtime.get("coverage") if isinstance(runtime.get("coverage"), dict) else {}
    )
    audit = (
        runtime.get("content_audit")
        if isinstance(runtime.get("content_audit"), dict)
        else {}
    )
    quality = (
        runtime.get("quality_exceptions")
        if isinstance(runtime.get("quality_exceptions"), list)
        else []
    )
    lines = [
        (
            f"- Task: `{runtime.get('task_id')}` ({runtime.get('state') or '?'} / "
            f"{runtime.get('outcome') or '?'})"
        ),
        f"- Stop reason: `{runtime.get('stop_reason') or 'unknown'}`",
        "- Counts: "
        + ", ".join(
            f"{key} {counts.get(key)}"
            for key in (
                "discovered_urls",
                "valid_products",
                "excluded_products",
                "failed_products",
            )
            if counts.get(key) is not None
        ),
    ]
    if coverage:
        lines.append(
            "- Coverage: "
            f"{coverage.get('status') or 'UNKNOWN'} "
            f"({coverage.get('covered')}/{coverage.get('denominator')})"
        )
    if audit:
        lines.append(
            "- Content audit: "
            f"{audit.get('products_checked')} products checked, "
            f"{audit.get('description_gaps')} description gaps"
        )
    if quality:
        lines.append(
            f"- Quality exceptions: {runtime.get('quality_exception_count') or len(quality)}"
        )
        for item in quality[:3]:
            if not isinstance(item, dict):
                continue
            label = item.get("source_url") or item.get("field") or "item"
            reason = (
                item.get("reason")
                or item.get("partial_reason")
                or item.get("description_status")
                or item.get("missing_reasons")
                or "not acceptable"
            )
            lines.append(f"  - `{label}`: {str(reason)[:240]}")
    return "\n".join(lines)


def _duplicate_product_sample_error(
    samples: list[dict[str, Any]],
) -> str | None:
    """Reject a validation sample that is obviously one repeated product.

    A review widget or organisation JSON-LD block can make every product sample
    share the shop name or avatar.  Field-presence checks alone would accept
    that, so require at least three samples and fail only when every non-empty
    name or image is identical.
    """

    if len(samples) < 3:
        return None
    names = {
        str(item.get("name") or "").strip().casefold()
        for item in samples
        if isinstance(item, dict)
    }
    names.discard("")
    if len(names) == 1:
        value = next(iter(names))
        return f"all {len(samples)} product samples share name {value[:120]!r}"
    images = {
        str(item.get("primary_image_url") or "").strip()
        for item in samples
        if isinstance(item, dict)
    }
    images.discard("")
    if len(images) == 1:
        value = next(iter(images))
        return (
            f"all {len(samples)} product samples share primary image "
            f"{value[:160]!r}"
        )
    return None


def _validation_error_message(
    task_result: dict[str, Any], *, valid: int, failed: int
) -> str:
    parts = [
        f"host validation produced no valid products: valid={valid}, failed={failed}",
        f"stop_reason={task_result.get('stop_reason')}",
    ]
    detail = str(task_result.get("stop_detail") or "").strip()
    if detail:
        parts.append(f"detail: {detail}")
    samples = task_result.get("failure_samples") or []
    if isinstance(samples, list) and samples:
        sample_text = "; ".join(
            f"{sample.get('url')} -> {sample.get('reason')}"
            for sample in samples[:3]
            if isinstance(sample, dict)
        )
        if sample_text:
            parts.append(f"samples: {sample_text}")
    return ", ".join(parts)


def _change_size(change: Any) -> int:
    if not isinstance(change, dict):
        return 0
    return len(json.dumps(change, ensure_ascii=False, separators=(",", ":")))


def _write_size(write: Any) -> int:
    if not isinstance(write, dict):
        return 0
    return len(json.dumps(write, ensure_ascii=False, separators=(",", ":")))


def _apply_write_budget(
    entries: list[dict[str, Any]], *, budget: int = TIMELINE_WRITE_BUDGET
) -> list[dict[str, Any]]:
    """Keep the newest write previews when the timeline payload is too large."""

    total = sum(_write_size(entry.get("write")) for entry in entries)
    if total <= budget:
        return entries
    for entry in entries:
        if total <= budget:
            break
        write = entry.get("write")
        if not isinstance(write, dict) or write.get("omitted"):
            continue
        total -= _write_size(write)
        entry["write"] = {
            **write,
            "content": "",
            "truncated": True,
            "omitted": True,
        }
    return entries


def _apply_change_budget(
    entries: list[dict[str, Any]], *, budget: int = TIMELINE_CHANGE_BUDGET
) -> list[dict[str, Any]]:
    """Keep the newest diffs when the timeline payload exceeds its budget.

    Each change is already individually bounded.  A timeline can still contain
    many edits, so degrade the oldest changes first: first keep only the
    path/count summary, then drop the change entirely.  Recent work keeps its
    full hunks.  The degradation is deliberately deterministic so tests and
    clients see stable payloads.
    """
    total = sum(_change_size(entry.get("change")) for entry in entries)
    if total <= budget:
        return entries

    for entry in entries:
        if total <= budget:
            break
        change = entry.get("change")
        if not isinstance(change, dict) or not change.get("hunks"):
            continue
        summary = {**change, "hunks": [], "truncated": True}
        total -= _change_size(change) - _change_size(summary)
        entry["change"] = summary

    for entry in entries:
        if total <= budget:
            break
        change = entry.get("change")
        if not isinstance(change, dict):
            continue
        total -= _change_size(change)
        entry.pop("change", None)

    return entries


VISUAL_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VISUAL_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
VISUAL_MAX_ITEMS = 20
VISUAL_MAX_BYTES = 15 * 1024 * 1024
VISUAL_BASELINE_MAX_BYTES = 64 * 1024
IMAGE_PATH_RE = re.compile(
    r"[^\s\"'<>]+\.(?:png|jpe?g|webp|gif)", re.IGNORECASE
)


def _visual_text(value: Any, limit: int = 300) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text[:limit] if text else None


def _visual_baseline(root: Path) -> dict[str, Any] | None:
    path = root / "baseline.json"
    try:
        if not path.is_file() or path.stat().st_size > VISUAL_BASELINE_MAX_BYTES:
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    viewport = payload.get("viewport")
    viewport = viewport if isinstance(viewport, dict) else {}
    expected = payload.get("expected")
    expected = expected if isinstance(expected, dict) else {}
    width = viewport.get("width")
    height = viewport.get("height")
    price = expected.get("price_amount")
    return {
        "product_url": _visual_text(payload.get("product_url"), limit=500),
        "viewport": {
            "width": width if isinstance(width, int) and not isinstance(width, bool) else None,
            "height": height if isinstance(height, int) and not isinstance(height, bool) else None,
        },
        "expected": {
            "name": _visual_text(expected.get("name"), limit=200),
            "price_amount": price
            if isinstance(price, (int, float)) and not isinstance(price, bool)
            else None,
            "price_currency": _visual_text(expected.get("price_currency"), limit=12),
        },
    }


def _visual_payload(record: BuildRecord) -> dict[str, Any]:
    if not record.workspace:
        return {
            "available": False,
            "status": "unavailable",
            "items": [],
            "missing": ["workspace"],
            "blocker": None,
            "review_status": "",
            "vision_supported": "",
            "baseline": None,
        }
    status = _visual_evidence_status(record.workspace)
    root_value = str(status.get("root") or "").strip()
    root = Path(root_value) if root_value else Path("__missing_visual_root__")
    screenshot = str(status.get("screenshot") or "").replace("\\", "/")
    product_image = str(status.get("product_image") or "").replace("\\", "/")
    items: list[dict[str, Any]] = []
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if len(items) >= VISUAL_MAX_ITEMS:
                break
            if path.is_symlink() or not path.is_file():
                continue
            suffix = path.suffix.casefold()
            if suffix not in VISUAL_IMAGE_SUFFIXES:
                continue
            try:
                relative = path.relative_to(root).as_posix()
                size = path.stat().st_size
                modified = datetime.fromtimestamp(
                    path.stat().st_mtime, UTC
                ).isoformat(timespec="seconds").replace("+00:00", "Z")
            except OSError:
                continue
            if size > VISUAL_MAX_BYTES:
                continue
            kind = (
                "screenshot"
                if relative == screenshot
                else "product_image"
                if relative == product_image
                else "image"
            )
            items.append(
                {
                    "kind": kind,
                    "name": relative,
                    "url": (
                        f"/api/builds/{quote(record.build_id, safe='')}"
                        f"/visual/{quote(relative, safe='/')}"
                    ),
                    "bytes": size,
                    "content_type": VISUAL_IMAGE_TYPES[suffix],
                    "modified_at": modified,
                }
            )
    return {
        "available": True,
        "status": str(status.get("status") or "missing"),
        "items": items,
        "missing": list(status.get("missing") or []),
        "blocker": _visual_text(status.get("blocker"), limit=300),
        "review_status": _visual_text(status.get("review_status"), limit=40) or "",
        "vision_supported": (
            _visual_text(status.get("vision_supported"), limit=40) or ""
        ),
        "baseline": _visual_baseline(root),
    }


def _attribute_payload(record: BuildRecord) -> dict[str, Any]:
    if not record.workspace:
        return {
            "available": False,
            "status": "unavailable",
            "groups": [],
            "category_profile": None,
            "summary": {},
            "missing": ["workspace"],
            "notes": "",
        }
    return _attribute_evidence_status(record.workspace)


def _value_strings(value: Any, *, limit: int = 40) -> list[str]:
    result: list[str] = []
    stack = [value]
    while stack and len(result) < limit:
        current = stack.pop()
        if isinstance(current, str):
            result.append(current)
        elif isinstance(current, dict):
            stack.extend(current.values())
        elif isinstance(current, (list, tuple)):
            stack.extend(current)
    return result


def _image_tokens(value: str) -> list[str]:
    text = value.strip()
    if not text:
        return []
    whole = text.strip("\"'`").strip()
    tokens: list[str] = []
    if len(whole) <= 1000 and Path(whole).suffix.casefold() in VISUAL_IMAGE_SUFFIXES:
        tokens.append(whole)
    tokens.extend(IMAGE_PATH_RE.findall(text[:4000]))
    return list(dict.fromkeys(tokens))[:8]


def _workspace_image(
    root: Path,
    candidate: str,
    *,
    base: Path | None = None,
) -> Path | None:
    value = candidate.strip().strip("\"'`")
    if not value or len(value) > 1000:
        return None
    if value.lower().startswith(("http://", "https://", "data:", "file://")):
        return None
    root = root.resolve()
    raw = Path(value).expanduser()
    candidates = [raw] if raw.is_absolute() else [root / raw]
    if base is not None and not raw.is_absolute():
        candidates.append(base / raw)
    for path in candidates:
        try:
            if path.is_symlink():
                continue
            resolved = path.resolve()
            resolved.relative_to(root)
            if not resolved.is_file():
                continue
            suffix = resolved.suffix.casefold()
            if suffix not in VISUAL_IMAGE_SUFFIXES:
                continue
            if resolved.stat().st_size > VISUAL_MAX_BYTES:
                continue
            return resolved
        except (OSError, ValueError):
            continue
    return None


def _timeline_images(record: BuildRecord, timeline: list[dict[str, Any]]) -> None:
    if not record.workspace:
        return
    root = Path(record.workspace)
    visual_root = root / "out" / "evidence" / "visual"
    for item in timeline:
        if not isinstance(item, dict) or item.get("kind") != "tool":
            continue
        if item.get("images"):
            continue
        name = str(item.get("name") or "").lower()
        values: list[str] = []
        if "read" in name:
            values = _value_strings(item.get("input"))
        elif any(token in name for token in ("browse", "screenshot", "capture")):
            values = _value_strings(item.get("input")) + _value_strings(
                item.get("output")
            )
        elif any(token in name for token in ("shell", "execute")):
            output = str(item.get("output") or "")
            output_text = output.lower()
            if "image:" not in output_text and "saved" not in output_text:
                continue
            values = _value_strings(item.get("output")) + _value_strings(
                item.get("input")
            )
        else:
            continue
        images: list[dict[str, Any]] = []
        seen: set[Path] = set()
        for value in values:
            for token in _image_tokens(value):
                path = _workspace_image(root, token, base=visual_root)
                if path is None or path in seen:
                    continue
                seen.add(path)
                relative = path.relative_to(root).as_posix()
                images.append(
                    {
                        "kind": "image",
                        "name": relative,
                        "url": (
                            f"/api/builds/{quote(record.build_id, safe='')}"
                            f"/file?path={quote(relative, safe='/')}"
                        ),
                        "bytes": path.stat().st_size,
                        "content_type": VISUAL_IMAGE_TYPES[
                            path.suffix.casefold()
                        ],
                    }
                )
                if len(images) >= 4:
                    break
            if len(images) >= 4:
                break
        if images:
            item["images"] = images


def _trace_timeline(
    trace: dict[str, Any], *, limit: int = TIMELINE_LIMIT
) -> tuple[list[dict[str, Any]], bool]:
    """Merge visible messages, reasoning and tools into chronological entries."""
    entries: list[dict[str, Any]] = []
    for item in trace.get("messages") or []:
        if not isinstance(item, dict) or not item.get("text"):
            continue
        entries.append(
            {
                "kind": "text",
                "role": str(item.get("role") or "assistant"),
                "created_at": item.get("created_at"),
                "text": str(item.get("text") or ""),
            }
        )
    for item in trace.get("reasoning") or []:
        if not isinstance(item, dict) or not item.get("text"):
            continue
        entries.append(
            {
                "kind": "reasoning",
                "created_at": item.get("created_at"),
                "text": str(item.get("text") or ""),
            }
        )
    for item in trace.get("tools") or []:
        if not isinstance(item, dict):
            continue
        entry = {
            "kind": "tool",
            "created_at": item.get("created_at"),
            "name": str(item.get("name") or "unknown"),
            "status": str(item.get("status") or ""),
            "input": item.get("input"),
            "output": item.get("output"),
            "duration_ms": item.get("duration_ms"),
        }
        if item.get("change") is not None:
            entry["change"] = item["change"]
        if item.get("write") is not None:
            entry["write"] = item["write"]
        entries.append(entry)
    entries.sort(
        key=lambda item: (
            item.get("created_at") is None,
            item.get("created_at") or "",
        )
    )
    truncated = len(entries) > limit
    return _apply_write_budget(_apply_change_budget(entries[-limit:])), truncated


def _merge_reasoning_timeline(
    trace_timeline: list[dict[str, Any]],
    live_timeline: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep live reasoning visible after a build falls back to its trace.

    Reasoning is not persisted by default, so the trace timeline has no
    reasoning entries.  While the build session is still in memory we can merge
    the captured reasoning back into the trace timeline for display without
    writing it to ``trace.json``.
    """
    reasoning = [
        item
        for item in live_timeline
        if item.get("kind") == "reasoning" and item.get("text")
    ]
    if not reasoning:
        return trace_timeline
    seen = {
        (item.get("created_at"), item.get("text"))
        for item in trace_timeline
        if item.get("kind") == "reasoning"
    }
    merged = list(trace_timeline)
    for item in reasoning:
        key = (item.get("created_at"), item.get("text"))
        if key in seen:
            continue
        seen.add(key)
        timestamp = item.get("created_at") or ""
        inserted = False
        for index, existing in enumerate(merged):
            existing_timestamp = existing.get("created_at") or ""
            if timestamp and existing_timestamp and existing_timestamp > timestamp:
                merged.insert(index, item)
                inserted = True
                break
        if not inserted:
            merged.append(item)
    return merged


def _timeline_key(item: dict[str, Any]) -> tuple[Any, ...]:
    return (
        item.get("kind"),
        item.get("created_at"),
        item.get("role"),
        item.get("text"),
        item.get("name"),
        item.get("call_id"),
    )


def _merge_timeline_prefix(
    history: list[dict[str, Any]],
    live: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep trace history when a live event log starts mid-session.

    The normal event log starts with ``build_created`` and already contains the
    whole conversation, so this is only a recovery path for restarted or
    truncated logs.  Reading the old trace on every stream tick would be
    wasteful, so callers only pass history when completeness is in doubt.
    """
    if not history:
        return live
    if not live:
        return history
    first_live = next(
        (
            str(item.get("created_at"))
            for item in live
            if item.get("created_at")
        ),
        "",
    )
    if not first_live:
        return live
    prefix = [
        item
        for item in history
        if item.get("created_at")
        and str(item.get("created_at")) < first_live
    ]
    if not prefix:
        return live
    seen = {_timeline_key(item) for item in live}
    return [
        *[item for item in prefix if _timeline_key(item) not in seen],
        *live,
    ]


def _timeline_text_items(
    timeline: list[dict[str, Any]], *, limit: int
) -> list[dict[str, Any]]:
    return [
        {
            "created_at": item.get("created_at"),
            "role": str(item.get("role") or "assistant"),
            "text": str(item.get("text") or ""),
        }
        for item in timeline
        if item.get("kind") == "text"
        and item.get("role") != "user"
        and item.get("text")
    ][-limit:]


def _timeline_reasoning_items(
    timeline: list[dict[str, Any]], *, limit: int
) -> list[dict[str, Any]]:
    return [
        {
            "created_at": item.get("created_at"),
            "text": str(item.get("text") or ""),
        }
        for item in timeline
        if item.get("kind") == "reasoning" and item.get("text")
    ][-limit:]


def _live_timeline(
    events: list[Any],
    *,
    limit: int = TIMELINE_LIMIT,
    reasoning_cap: int = 12000,
) -> tuple[list[dict[str, Any]], bool]:
    """Build the same timeline shape from the in-memory event stream."""
    entries: list[dict[str, Any]] = []
    pending_tools: dict[str, dict[str, Any]] = {}
    text_entry: dict[str, Any] | None = None
    reasoning_entry: dict[str, Any] | None = None
    current_turn_reasoning: dict[str, Any] | None = None

    def flush_text() -> None:
        nonlocal text_entry
        text_entry = None

    def flush_reasoning() -> None:
        nonlocal reasoning_entry
        reasoning_entry = None

    def append_bounded(entry: dict[str, Any], value: str, *, cap: int = 8000) -> None:
        current = str(entry.get("text") or "")
        if len(current) >= cap:
            return
        entry["text"] = current + value[: cap - len(current)]

    def merge_pending(entry: dict[str, Any], call_id: str | None) -> None:
        if not call_id:
            return
        pending = pending_tools.pop(call_id, None)
        if not pending:
            return
        pending_name = str(pending.get("name") or "")
        current_name = str(entry.get("name") or "")
        if pending_name and not pending_name.startswith("call_") and (
            not current_name
            or current_name == "unknown"
            or current_name.startswith("call_")
        ):
            entry["name"] = pending_name
        if pending.get("input") is not None:
            entry["input"] = pending["input"]
        if pending.get("change") is not None:
            entry["change"] = pending["change"]
        if pending.get("write") is not None:
            entry["write"] = pending["write"]

    def remember_pending(data: dict[str, Any]) -> None:
        call_id = str(data.get("call_id") or "")
        if not call_id:
            return
        pending = pending_tools.setdefault(call_id, {})
        name = str(data.get("tool") or "")
        # ``tool_input.started`` carries the authoritative name; later events
        # may contain a summarized input and infer a weaker fallback name.
        if name and not name.startswith("call_") and not pending.get("name"):
            pending["name"] = name
        if data.get("input") is not None:
            pending["input"] = data["input"]
        if data.get("change") is not None:
            pending["change"] = data["change"]
        if data.get("write") is not None:
            pending["write"] = data["write"]

    block_boundaries = {
        "text_started",
        "text_ended",
        "step_started",
        "step_ended",
        "idle",
    }
    for event in events:
        event_type = getattr(event, "type", "")
        data = getattr(event, "data", {}) or {}
        phase = str(data.get("phase") or "")
        if event_type in {"prompt_sent", "finished", "error"}:
            flush_text()
            flush_reasoning()
            current_turn_reasoning = None
            continue
        if event_type == "phase_changed" and phase == "executing":
            flush_text()
            flush_reasoning()
            current_turn_reasoning = None
            continue
        if event_type == "progress" and phase in block_boundaries:
            flush_text()
            flush_reasoning()
            continue
        if event_type == "message_delta":
            flush_reasoning()
            value = str(data.get("delta") or "")
            if value:
                if text_entry is None:
                    text_entry = {
                        "kind": "text",
                        "role": "assistant",
                        "created_at": getattr(event, "created_at", None),
                        "text": "",
                    }
                    entries.append(text_entry)
                append_bounded(text_entry, value)
        elif event_type == "reasoning":
            value = str(data.get("delta") or "")
            if value:
                source_type = str(getattr(event, "source_type", ""))
                if (
                    source_type == "session.reasoning.ended"
                    and current_turn_reasoning is not None
                ):
                    # The ended event repeats the complete text after text or
                    # tool events have already closed the live reasoning block.
                    # Update the same turn's block instead of adding a duplicate.
                    current = str(current_turn_reasoning.get("text") or "")
                    if value == current or current.startswith(value):
                        continue
                    if value.startswith(current):
                        current_turn_reasoning["text"] = value[:reasoning_cap]
                        continue
                flush_text()
                if reasoning_entry is None:
                    reasoning_entry = {
                        "kind": "reasoning",
                        "created_at": getattr(event, "created_at", None),
                        "text": "",
                    }
                    entries.append(reasoning_entry)
                    current_turn_reasoning = reasoning_entry
                current = str(reasoning_entry.get("text") or "")
                # Some harnesses emit both delta chunks and a final full-text
                # reasoning event.  Keep the longer text instead of appending
                # the same thought twice.
                if value == current or current.startswith(value):
                    continue
                if current and value.startswith(current):
                    reasoning_entry["text"] = value[:reasoning_cap]
                else:
                    append_bounded(reasoning_entry, value, cap=reasoning_cap)
        elif event_type == "tool_started":
            flush_text()
            flush_reasoning()
            call_id = str(data.get("call_id") or "") or None
            entry = {
                "kind": "tool",
                "created_at": getattr(event, "created_at", None),
                "name": str(data.get("tool") or "unknown"),
                "status": "running",
                "call_id": call_id,
            }
            if data.get("input") is not None:
                entry["input"] = data["input"]
            if data.get("change") is not None:
                entry["change"] = data["change"]
            if data.get("write") is not None:
                entry["write"] = data["write"]
            merge_pending(entry, call_id)
            entries.append(entry)
        elif event_type == "tool_input":
            call_id = str(data.get("call_id") or "") or None
            target = None
            for entry in reversed(entries):
                if entry.get("kind") != "tool" or entry.get("status") != "running":
                    continue
                if call_id and entry.get("call_id") not in {None, call_id}:
                    continue
                target = entry
                break
            if target is not None:
                if data.get("input") is not None:
                    target["input"] = data["input"]
                if data.get("change") is not None:
                    target["change"] = data["change"]
                if data.get("write") is not None:
                    target["write"] = data["write"]
                name = str(data.get("tool") or "")
                if name and not name.startswith("call_") and str(
                    target.get("name") or ""
                ).startswith("call_"):
                    target["name"] = name
                merge_pending(target, call_id)
            else:
                remember_pending(data)
        elif event_type == "tool_finished":
            flush_text()
            flush_reasoning()
            call_id = str(data.get("call_id") or "") or None
            target = None
            for entry in reversed(entries):
                if entry.get("kind") != "tool" or entry.get("status") != "running":
                    continue
                if call_id and entry.get("call_id") not in {None, call_id}:
                    continue
                target = entry
                break
            if target is None:
                target = {
                    "kind": "tool",
                    "created_at": getattr(event, "created_at", None),
                    "name": str(data.get("tool") or "unknown"),
                    "call_id": call_id,
                }
                merge_pending(target, call_id)
                entries.append(target)
            else:
                merge_pending(target, call_id)
            target["status"] = str(data.get("status") or "finished")
            if data.get("output"):
                target["output"] = data["output"]
            if data.get("input") is not None and target.get("input") is None:
                target["input"] = data["input"]
            if data.get("change") is not None:
                target["change"] = data["change"]
            if data.get("write") is not None:
                target["write"] = data["write"]
            name = str(data.get("tool") or "")
            if name and not name.startswith("call_") and str(
                target.get("name") or ""
            ).startswith("call_"):
                target["name"] = name
    flush_text()
    flush_reasoning()
    truncated = len(entries) > limit
    return _apply_write_budget(_apply_change_budget(entries[-limit:])), truncated



def _stable_rule_payload(payload: Any) -> Any:
    """Return rule content without volatile install timestamps.

    A revalidation of the same build may recompute ``updated_at`` and the host
    validation timestamp.  Those fields must not make an already installed
    version look like different content.
    """
    if not isinstance(payload, dict):
        return payload
    stable = copy.deepcopy(payload)
    stable.pop("updated_at", None)
    evidence = stable.get("evidence")
    if isinstance(evidence, dict):
        # Host-validation counts and timestamps are build evidence, not rule
        # behavior; revalidation may legitimately recompute them.
        evidence.pop("host_validation", None)
    return stable


def _host_skill_roots() -> list[Path]:
    configured = os.environ.get("ECOM_BUILD_SKILLS_DIR", "").strip()
    roots = [Path(configured)] if configured else []
    home = Path.home()
    return [
        *roots,
        home / ".config" / "opencode" / "skills",
        home / ".claude" / "skills",
        home / ".agents" / "skills",
    ]


def _skill_files(root: Path) -> list[Path]:
    # Prune before descent so ignored dependency trees cost one directory entry.
    paths: list[Path] = []
    target = os.path.normcase("SKILL.md")
    for folder, dirs, files in os.walk(root, topdown=True, followlinks=False):
        dirs[:] = [name for name in dirs if not name.startswith(".") and name != "node_modules"]
        for name in files:
            if os.path.normcase(name) == target:
                paths.append(Path(folder) / name)
    return sorted(paths)


class BuildManager:
    """Own build records, harness sessions and host-side rule installation."""

    def __init__(
        self,
        store: TaskStore,
        out_root: str | Path,
        rules_dir: str | Path,
        *,
        adapter: Any | None = None,
        adapter_factory: Callable[[], Any] | None = None,
        harness_id: str | None = None,
        max_concurrent: int = 1,
        model: dict[str, Any] | None = None,
        validator: Validator | None = None,
        max_seconds: int | None = None,
        validation_seconds: int | None = None,
        browser_validation_seconds: int | None = None,
        max_total_seconds: int | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        max_products: int | None = None,
        event_timeout: float | None = None,
        default_proxy: str | None = None,
        proxy_registry: str | Path | None = None,
        capture_reasoning: bool | None = None,
        persist_reasoning: bool | None = None,
        robots_probe: Callable[[str, str | None], tuple[str, list[str]]] | None = None,
        max_repair_rounds: int | None = None,
        repair_seconds: int | None = None,
        activation_mode: str | None = None,
        archive_mode: str | None = None,
        archive_root: str | Path | None = None,
        archive_sample_limit: int | None = None,
        skills_dir: str | Path | None = None,
        extra_permissions: list[dict[str, Any]] | None = None,
        dependency_policy: DependencyPolicy | None = None,
        isolate_env: bool | None = None,
        build_python: str | Path | None = None,
        read_only: bool = False,
    ) -> None:
        self.store = store
        self.out_root = Path(out_root)
        self.read_only = read_only
        self.rules_dir = Path(rules_dir)
        self.workspace_root = self.out_root / "builds"
        self.skills_dir = Path(skills_dir) if skills_dir is not None else None
        self.extra_permissions = normalize_permission_rules(extra_permissions)
        self.dependency_policy = dependency_policy or dependency_policy_from_env()
        self.isolate_env = (
            isolate_env
            if isolate_env is not None
            else os.environ.get("ECOM_BUILD_ISOLATE_ENV") == "1"
        )
        try:
            self.build_python = resolve_build_python(build_python)
        except ValueError as exc:
            raise BuildError(str(exc)) from exc
        self.model = model if model is not None else default_model()
        self._env_model_pool = os.environ.get("ECOM_BUILD_MODEL_POOL", "").strip()
        stored_pool = self.store.get_setting(MODEL_POOL_SETTING)
        stored_default = self.store.get_setting(MODEL_DEFAULT_SETTING)
        using_stored_pool = stored_pool is not None
        self._model_pool_override = stored_pool is not None
        raw_pool = stored_pool if stored_pool is not None else self._env_model_pool
        self._model_pool_source = (
            "settings"
            if stored_pool is not None
            else ("env" if self._env_model_pool else "none")
        )
        try:
            self.model_pool = BuildModelPool(
                raw_pool, inherit_env=not self.isolate_env,
            )
        except ModelPoolError as exc:
            if stored_pool is None:
                raise
            logger.warning(
                "stored model pool is invalid; falling back to environment: %s", exc
            )
            using_stored_pool = False
            self._model_pool_source = (
                "env" if self._env_model_pool else "none"
            )
            self.model_pool = BuildModelPool(
                self._env_model_pool, inherit_env=not self.isolate_env,
            )
        if using_stored_pool and stored_default:
            try:
                self.model_pool.set_default(stored_default)
            except ModelPoolError as exc:
                logger.warning(
                    "stored default model is invalid; using rotation: %s", exc
                )
        self.default_proxy = (
            default_proxy
            or os.environ.get("ECOM_BUILD_PROXY")
            or os.environ.get("ECOM_FETCH_PROXY")
            or None
        )
        configured_registry = (
            proxy_registry
            or os.environ.get("ECOM_PROXY_RESOURCES")
            or Path.home() / ".config" / "proxy-resources.json"
        )
        self.proxy_registry = Path(configured_registry).expanduser().resolve()
        # Local pilot default: keep the agent's reasoning available for review
        # and efficiency analysis.  Operations that need a smaller evidence
        # footprint can opt out explicitly with the environment flags.
        self.reasoning_capture_enabled = (
            capture_reasoning
            if capture_reasoning is not None
            else _env_flag("ECOM_BUILD_CAPTURE_REASONING", True)
        )
        self.persist_reasoning_enabled = (
            persist_reasoning
            if persist_reasoning is not None
            else _env_flag("ECOM_BUILD_PERSIST_REASONING", True)
        )
        self.robots_probe = robots_probe or _probe_robots
        self._trace_reasoning: dict[str, bool] = {}
        self.max_repair_rounds = max(
            0,
            int(
                max_repair_rounds
                if max_repair_rounds is not None
                else os.environ.get("ECOM_BUILD_MAX_REPAIR_ROUNDS", "1")
            ),
        )
        self.repair_seconds = max(
            0,
            int(
                repair_seconds
                if repair_seconds is not None
                else os.environ.get("ECOM_BUILD_REPAIR_SECONDS", "240")
            ),
        )
        self.activation_mode = (
            activation_mode
            or os.environ.get("ECOM_RULE_ACTIVATION_MODE")
            or "manual"
        ).strip().lower()
        if self.activation_mode not in {"legacy", "manual"}:
            raise BuildError(
                f"unsupported rule activation mode: {self.activation_mode}"
            )
        self._repair_limits: dict[str, int] = {}
        self._repairs: dict[str, list[dict[str, Any]]] = {}
        self._repair_pending: set[str] = set()
        self._engine_capabilities: dict[str, EngineCapabilities] = {}
        # Builds whose agent run finished before the host crashed.  Recovered
        # validation must not silently start a new paid repair turn.
        self._recovered_finalize: set[str] = set()
        self._trace_meta_cache: dict[str, dict[str, Any]] = {}
        self._trace_timeline_cache: dict[
            str, tuple[int, int, list[dict[str, Any]], bool]
        ] = {}
        self._archive_configs: dict[str, dict[str, Any]] = {}
        self._catalog_configs: dict[str, dict[str, Any]] = {}
        self._archive_stats: dict[str, dict[str, Any]] = {}
        self.default_archive_mode = (
            archive_mode
            or os.environ.get("ECOM_BUILD_ARCHIVE_MODE")
            or "off"
        ).strip().lower()
        if self.default_archive_mode not in {"off", "sample", "full"}:
            raise BuildError(
                f"unsupported archive mode: {self.default_archive_mode}"
            )
        self.default_archive_root = (
            Path(archive_root) if archive_root else self.out_root / "archive"
        )
        self.default_archive_sample_limit = max(
            1,
            int(
                archive_sample_limit
                if archive_sample_limit is not None
                else os.environ.get("ECOM_BUILD_ARCHIVE_SAMPLE_LIMIT", "20")
            ),
        )
        self.validator = validator or default_validator
        self.max_seconds = int(
            max_seconds
            if max_seconds is not None
            else os.environ.get("ECOM_BUILD_MAX_SECONDS", str(DEFAULT_BUILD_SECONDS))
        )
        self.validation_seconds = int(
            validation_seconds
            if validation_seconds is not None
            else os.environ.get("ECOM_BUILD_VALIDATION_SECONDS", "120")
        )
        self.browser_validation_seconds = max(
            self.validation_seconds,
            int(
                browser_validation_seconds
                if browser_validation_seconds is not None
                else os.environ.get("ECOM_BUILD_BROWSER_VALIDATION_SECONDS", "600")
            ),
        )
        # Optional whole-build guards.  They include the initial model turn,
        # automatic repair and host validation, unlike ``max_seconds`` which
        # only bounds the first turn.  Unset means unlimited and preserves the
        # behavior of older deployments and tests.
        self.max_total_seconds = _budget_value(
            max_total_seconds, "ECOM_BUILD_MAX_TOTAL_SECONDS"
        )
        self.max_input_tokens = _budget_value(
            max_input_tokens, "ECOM_BUILD_MAX_INPUT_TOKENS"
        )
        self.max_output_tokens = _budget_value(
            max_output_tokens, "ECOM_BUILD_MAX_OUTPUT_TOKENS"
        )
        self.usage_poll_seconds = 2.0
        self.max_products = int(
            max_products
            if max_products is not None
            else os.environ.get("ECOM_BUILD_MAX_PRODUCTS", "6")
        )
        if adapter is not None and (adapter_factory is not None or max_concurrent != 1):
            raise ValueError("a shared adapter requires a single build slot")

        supplied_descriptor = (
            getattr(adapter, "descriptor", None) if adapter is not None else None
        )
        if adapter is not None or adapter_factory is not None:
            self.harness_id = (
                (harness_id or "").strip()
                or getattr(supplied_descriptor, "id", "")
                or "custom"
            )
            self._provider = None
            self._harness_descriptor = (
                supplied_descriptor or harness_descriptor(self.harness_id)
            )
        else:
            self.harness_id = (harness_id or "").strip() or default_harness_id()
            try:
                self._provider = get_harness_provider(self.harness_id)
            except HarnessProviderError as exc:
                raise ValueError(str(exc)) from exc
            self._harness_descriptor = self._provider.descriptor
        self.harness_id = self._harness_descriptor.id

        def default_adapter() -> Any:
            if self._provider is None:
                raise HarnessProviderError(
                    f"no provider is configured for harness: {self.harness_id}"
                )
            return self._provider.create_adapter(
                HarnessConfig(
                    workspace_root=self.workspace_root,
                    model=self.model,
                    permissions=default_permissions(),
                    dependency_policy=self.dependency_policy,
                    event_timeout=event_timeout,
                    capture_reasoning=self.reasoning_capture_enabled,
                    isolate_env=self.isolate_env,
                    server_env=child_environment_overlay(self.build_python),
                )
            )

        self.adapter = adapter
        self._shared_service = BuildService(adapter) if adapter is not None else None
        self._adapter_factory = adapter_factory or default_adapter
        self.max_concurrent = max(1, max_concurrent)
        self._lock = threading.RLock()
        self._install_lock = threading.RLock()
        self._watchers: dict[str, threading.Thread] = {}
        self._finalizing: set[str] = set()
        self._active: dict[str, tuple[BuildRecord, BuildService]] = {}
        self._pending_recovery: deque[BuildRecord] = deque()
        self._dispatching: str | None = None
        self._handled_permissions: dict[str, set[str]] = {}
        self._stopping = threading.Event()
        # Optional hook used by the web app to bind a newly ready site to an
        # existing workbench draft.  The callback receives (site_key, build_id)
        # and must not raise into the build finalizer.
        self.on_site_ready: Callable[[str, str], None] | None = None

    def _service_for(self, build_id: str) -> BuildService:
        with self._lock:
            active = self._active.get(build_id)
            if active is not None:
                return active[1]
            if self._shared_service is not None:
                return self._shared_service
        raise KeyError(f"unknown build session: {build_id}")

    def _reserve_slot(self, record: BuildRecord) -> None:
        service = self._shared_service or BuildService(self._adapter_factory())
        self._active[record.build_id] = (record, service)

    @staticmethod
    def _shutdown_adapter(service: BuildService) -> None:
        shutdown = getattr(service.adapter, "shutdown", None)
        if callable(shutdown):
            try:
                shutdown()
            except Exception:
                logger.debug("harness shutdown failed", exc_info=True)

    def _release_slot(self, build_id: str, *, watched: bool = False) -> None:
        with self._lock:
            active = self._active.get(build_id)
        if active is not None and self._shared_service is None:
            self._shutdown_adapter(active[1])
        with self._lock:
            if self._active.get(build_id) is active:
                self._active.pop(build_id, None)
            if watched:
                self._watchers.pop(build_id, None)

    @property
    def model_pool_source(self) -> str:
        return self._model_pool_source

    @property
    def model_pool_override(self) -> bool:
        return self._model_pool_override

    def onboarding_budget(self) -> tuple[dict[str, int], bool]:
        defaults = {
            "max_seconds": self.max_total_seconds or DEFAULT_BUILD_SECONDS,
            "max_input_tokens": self.max_input_tokens or 400_000,
            "max_output_tokens": self.max_output_tokens or 80_000,
        }
        raw = self.store.get_setting(ONBOARDING_BUDGET_SETTING)
        if raw is not None:
            try:
                saved = json.loads(raw)
                if (
                    isinstance(saved, dict) and saved.keys() == defaults.keys()
                    and all(type(value) is int and value > 0 for value in saved.values())
                ):
                    return saved, True
            except ValueError:
                pass
            logger.warning("invalid stored onboarding budget; using defaults")
        return defaults, False

    def set_onboarding_budget(self, budget: dict[str, int] | None) -> None:
        if budget is None:
            self.store.delete_setting(ONBOARDING_BUDGET_SETTING)
        else:
            self.store.set_setting(ONBOARDING_BUDGET_SETTING, json.dumps(budget))

    def _install_model_pool(self, candidate: BuildModelPool) -> None:
        self.model_pool = candidate
        self._model_pool_source = "settings"
        self._model_pool_override = True

    def install_model_pool(self, candidate: BuildModelPool) -> None:
        """Hot-apply a validated pool after settings were written elsewhere."""
        if self.read_only:
            raise BuildError("build manager is read-only")
        with self._lock:
            self._install_model_pool(candidate)

    def update_model_pool(
        self, refs: list[str], default_ref: str | None = None,
    ) -> None:
        if self.read_only:
            raise BuildError("build manager is read-only")
        candidate = BuildModelPool(
            ",".join(refs), inherit_env=not self.isolate_env
        )
        candidate.set_default(default_ref)
        candidate.restore_health(self.model_pool.snapshot_health())
        raw = ",".join(candidate.refs())
        with self._lock:
            self.store.set_setting(MODEL_POOL_SETTING, raw)
            if candidate.default_ref:
                self.store.set_setting(MODEL_DEFAULT_SETTING, candidate.default_ref)
            else:
                self.store.delete_setting(MODEL_DEFAULT_SETTING)
            self._install_model_pool(candidate)

    def reset_model_pool(self) -> None:
        if self.read_only:
            raise BuildError("build manager is read-only")
        candidate = BuildModelPool(
            self._env_model_pool, inherit_env=not self.isolate_env
        )
        candidate.restore_health(self.model_pool.snapshot_health())
        with self._lock:
            self.store.delete_setting(MODEL_POOL_SETTING)
            self.store.delete_setting(MODEL_DEFAULT_SETTING)
            self.model_pool = candidate
            self._model_pool_source = "env" if self._env_model_pool else "none"
            self._model_pool_override = False

    # ------------------------------------------------------------------ start
    def _ensure_site_rule(self, site: BuildTarget) -> SiteRule | None:
        """Seed the v2 site pointer from a legacy site rule once."""
        current = self.store.get_site_rule(site.site_key)
        if current is not None:
            return current
        if not site.rule_id or not site.rule_version or not site.rule_path:
            return None
        path = self.rules_dir / site.rule_path
        if not path.is_file():
            return None
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if (
                self.store.get_rule_version(site.rule_id, site.rule_version) is None
                and load_rule(path).raw.get("status") != "verified"
            ):
                return None
        except (OSError, RuleError):
            return None
        return self.store.bind_verified_site_rule(
            SiteRule(
                site_key=site.site_key,
                rule_id=site.rule_id,
                rule_version=site.rule_version,
                sha256=digest,
                path=site.rule_path,
                updated_at=site.updated_at,
            )
        )

    def ensure_site_rule(self, site_key: str) -> SiteRule | None:
        return self.store.get_site_rule(site_key)

    @staticmethod
    def _effective_for(site: BuildTarget) -> EffectiveTarget:
        if site.effective_target is not None:
            return site.effective_target
        return resolve_effective_target(
            country=site.country,
            language=site.language,
            market=site.market,
        )

    @staticmethod
    def _target_from_request(raw: dict[str, Any]) -> BuildTarget | None:
        allowed = {
            "name",
            "input_url",
            "site_key",
            "domain",
            "country",
            "language",
            "market",
            "category",
            "proxy",
            "note",
            "workbench_node_id",
            "collection_mode",
            "rule_id",
            "rule_version",
            "rule_path",
            "readiness",
        }
        values = {key: raw.get(key) for key in allowed}
        if values.get("input_url") and values.get("site_key") and values.get("domain"):
            return BuildTarget(**values)
        return None

    def target_for_record(self, record: BuildRecord) -> BuildTarget:
        """Rebuild the build target from its frozen snapshot when available."""
        request = record.request if isinstance(record.request, dict) else {}
        raw = request.get("target")
        snapshot = request.get("target_snapshot")
        if isinstance(raw, dict) and isinstance(snapshot, dict):
            frozen = self._target_from_request(raw)
            if frozen is not None:
                frozen.effective_target = EffectiveTarget.from_payload(snapshot)
                if isinstance(record.origin_task_id, str) and record.origin_task_id:
                    definition = self.store.get_workbench_task_def(
                        record.origin_task_id
                    )
                    if definition is not None:
                        node = self.store.get_workbench_node(definition.node_id)
                        frozen.readiness = (
                            "ready" if definition.rule_version else "needs_onboarding"
                        )
                        frozen.rule_id = definition.rule_id
                        frozen.rule_version = definition.rule_version
                        frozen.rule_path = definition.rule_path
                        frozen.category = definition.category
                        frozen.proxy = definition.proxy
                        frozen.note = definition.note
                        frozen.collection_mode = definition.collection_mode
                        if node is not None:
                            frozen.name = node.name
                return frozen
        # Legacy records without a target snapshot keep the previous lookup
        # order: current task definition first, then the recorded request.
        if isinstance(record.origin_task_id, str) and record.origin_task_id:
            definition = self.store.get_workbench_task_def(record.origin_task_id)
            if definition is not None:
                node = self.store.get_workbench_node(definition.node_id)
                target = BuildTarget.from_workbench_definition(
                    definition, name=node.name if node else None
                )
                target.effective_target = self._effective_for(target)
                return target
        if isinstance(raw, dict):
            target = self._target_from_request(raw)
            if target is not None:
                target.effective_target = self._effective_for(target)
                return target
        raise BuildError("build target is no longer available")

    def start(
        self,
        target: BuildTarget,
        *,
        max_products: int | None = None,
        max_seconds: int | None = None,
        max_total_seconds: int | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        proxy: str | None = None,
        capture_reasoning: bool | None = None,
        repair_rounds: int | None = None,
        archive_mode: str | None = None,
        archive_root: str | Path | None = None,
        archive_sample_limit: int | None = None,
        archive_max_bytes: int | None = None,
        catalog_scope: str = "sample",
        catalog_products: int | None = None,
        repair: bool = False,
        repair_reason: str | None = None,
        rebuild: bool = False,
        rebuild_reason: str | None = None,
        base_rule: RuleVersion | None = None,
        parent_build_id: str | None = None,
        context_mode: str = "none",
        context_source_build_id: str | None = None,
        context_source_session_id: str | None = None,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
        request_id: str | None = None,
        model_ref: str | None = None,
        auto_collect: bool = False,
        build_assist: bool | None = None,
        workbench_node_id: str | None = None,
        origin_task_id: str | None = None,
        promote_trial: bool = False,
    ) -> BuildRecord:
        site = target
        if self.read_only:
            raise BuildError("build manager is read-only")
        resolved_context_mode = str(context_mode or "none").strip().lower()
        if resolved_context_mode not in {"none", "replay", "fork"}:
            raise BuildError(f"unsupported build context mode: {context_mode}")
        if resolved_context_mode in {"replay", "fork"} and not (
            base_rule and parent_build_id
        ):
            raise BuildError(
                "context replay/fork requires a candidate base and parent build"
            )
        if resolved_context_mode == "fork" and not context_source_session_id:
            raise BuildError("context fork requires a source session id")
        if site.readiness in {"invalid", "duplicate"}:
            raise BuildError("invalid or duplicate sites cannot be built")
        origin_task_id = origin_task_id or site.workbench_node_id
        task_definition = None
        if origin_task_id:
            task_definition = self.store.get_workbench_task_def(origin_task_id)
            if task_definition is None:
                raise BuildError(f"unknown workbench task: {origin_task_id}")
            if task_definition.site_key != site.site_key:
                raise BuildError(
                    "build origin task does not belong to this build target"
                )
            if not repair and not rebuild and task_definition.rule_version:
                raise BuildError(
                    "task already has a rule; use repair or rebuild"
                )
            for run in self.store.list_workbench_task_runs():
                if run.node_id != origin_task_id:
                    continue
                current_task = self.store.get_task(run.task_id)
                if (
                    current_task is not None
                    and current_task.state in ACTIVE_TASK_STATES
                ):
                    raise BuildError(
                        "task has an active run; pause, cancel or wait before "
                        f"rebuilding the rule: {current_task.task_id} ({current_task.state})"
                    )
        if build_assist is None:
            build_assist = bool(
                task_definition.browser_assist if task_definition is not None else False
            )
        if not origin_task_id and not repair and not rebuild and site.task_id:
            raise BuildError("site already has a task")
        if repair or rebuild:
            if task_definition is not None:
                if (
                    not task_definition.rule_version
                    or not task_definition.rule_path
                ):
                    raise BuildError(
                        "task has no installed rule to repair or rebuild"
                    )
                if not (self.rules_dir / task_definition.rule_path).is_file():
                    raise BuildError(
                        f"installed task rule file not found: {task_definition.rule_path}"
                    )
                site = copy.copy(site)
                site.rule_id = task_definition.rule_id
                site.rule_version = task_definition.rule_version
                site.rule_path = task_definition.rule_path
            else:
                active_rule = self._ensure_site_rule(site)
                if active_rule is not None and not site.rule_path:
                    # Older site rows can lose the denormalized rule fields while
                    # the site_rules pointer is still active.  Repair must follow
                    # the active pointer instead of rejecting the site.
                    site = copy.copy(site)
                    site.rule_id = active_rule.rule_id
                    site.rule_version = active_rule.rule_version
                    site.rule_path = active_rule.path
                if site.readiness != "ready" or not site.rule_path:
                    raise BuildError(
                        "only a ready site with an installed rule can be repaired or rebuilt"
                    )
                if not (self.rules_dir / site.rule_path).is_file():
                    raise BuildError(f"installed rule file not found: {site.rule_path}")
                if site.task_id:
                    current = self.store.get_task(site.task_id)
                    if current is not None and current.state in ACTIVE_TASK_STATES:
                        raise BuildError(
                            "site has an active task; pause, cancel or wait before "
                            "repairing or rebuilding the rule: "
                            f"{current.task_id} ({current.state})"
                        )
        if not self.rules_dir.is_dir():
            raise BuildError("rules directory is not configured")
        if task_definition is None:
            self._ensure_site_rule(site)
        source_site = site
        source_rule_sha256 = None
        base_rule_version: str | None = None
        base_rule_path: str | None = None
        base_rule_sha256: str | None = None
        regression_rule_version: str | None = None
        regression_rule_path: str | None = None
        regression_rule_sha256: str | None = None
        if base_rule is not None:
            if not repair:
                raise BuildError("candidate continuation requires repair mode")
            if task_definition is not None:
                active_rule = (
                    self.store.get_rule_version(
                        task_definition.rule_id, task_definition.rule_version
                    )
                    if task_definition.rule_version
                    else None
                )
            else:
                active_rule = self.store.get_site_rule(site.site_key)
            if active_rule is None:
                raise BuildError("candidate continuation requires an active rule")
            expected_rule_id = (
                task_definition.rule_id if task_definition is not None else site.rule_id
            ) or active_rule.rule_id
            if not expected_rule_id or base_rule.rule_id != expected_rule_id:
                raise BuildError(
                    "candidate continuation must keep the task rule_id: "
                    f"{expected_rule_id or '?'} != {base_rule.rule_id}"
                )
            base_path = self.rules_dir / base_rule.path
            if not base_path.is_file():
                raise BuildError(f"candidate rule file not found: {base_rule.path}")
            base_digest = hashlib.sha256(base_path.read_bytes()).hexdigest()
            if base_rule.sha256 and base_digest != base_rule.sha256:
                raise BuildError(
                    "candidate rule hash does not match the rule ledger: "
                    f"{base_rule.rule_id}@{base_rule.rule_version}"
                )
            regression_path = self.rules_dir / active_rule.path
            if not regression_path.is_file():
                raise BuildError(
                    f"regression rule file not found: {active_rule.path}"
                )
            regression_digest = hashlib.sha256(
                regression_path.read_bytes()
            ).hexdigest()
            if active_rule.sha256 and regression_digest != active_rule.sha256:
                raise BuildError(
                    "regression rule hash does not match the rule ledger: "
                    f"{active_rule.rule_id}@{active_rule.rule_version}"
                )
            source_site = copy.copy(site)
            source_site.rule_id = base_rule.rule_id
            source_site.rule_version = base_rule.rule_version
            source_site.rule_path = base_rule.path
            source_rule_sha256 = base_digest
            base_rule_version = base_rule.rule_version
            base_rule_path = base_rule.path
            base_rule_sha256 = base_digest
            regression_rule_version = active_rule.rule_version
            regression_rule_path = active_rule.path
            regression_rule_sha256 = regression_digest
        elif (repair or rebuild) and site.rule_path:
            source_rule_path = self.rules_dir / site.rule_path
            if source_rule_path.is_file():
                source_rule_sha256 = hashlib.sha256(
                    source_rule_path.read_bytes()
                ).hexdigest()
        entry_url = _entry_url(source_site)
        product_budget = max(1, int(max_products or self.max_products))
        # Per-build budgets must be honored exactly; the web API already
        # enforces its own minimum, while tests and internal callers may need
        # a short budget to verify the deadline behavior.
        second_budget = max(1, int(max_seconds or self.max_seconds))
        total_budget = (
            self.max_total_seconds
            if max_total_seconds is None
            else max(1, int(max_total_seconds))
        )
        input_budget = (
            self.max_input_tokens
            if max_input_tokens is None
            else max(1, int(max_input_tokens))
        )
        output_budget = (
            self.max_output_tokens
            if max_output_tokens is None
            else max(1, int(max_output_tokens))
        )
        resolved_proxy = (proxy or site.proxy or self.default_proxy or "").strip() or None
        if resolved_proxy:
            _validate_proxy(resolved_proxy)
        try:
            robots_note, robots_sitemaps = self.robots_probe(
                entry_url, resolved_proxy
            )
        except Exception as exc:  # noqa: BLE001 - opportunistic probe boundary
            robots_note = f"robots.txt probe failed: {type(exc).__name__}: {exc}"
            robots_sitemaps = []
        with self._lock:
            active = self.store.list_builds(
                site_key=site.site_key, states=ACTIVE_BUILD_STATES, limit=1,
            )
            if active:
                raise BuildError(f"site already has an active build: {active[0].build_id}")

            selected_model = self.model
            selection = "default"
            try:
                if model_ref is not None:
                    selected_model = self.model_pool.manual(model_ref)
                    selection = "manual"
                elif self.model_pool.models:
                    if self.model_pool.default_ref:
                        selected_model = self.model_pool.manual(
                            self.model_pool.default_ref
                        )
                        selection = "pinned"
                    else:
                        selected_model = self.model_pool.balanced(
                            self.store.last_balanced_build_model()
                        )
                        selection = "balanced"
            except ModelPoolError as exc:
                raise BuildError(str(exc)) from exc

            build_slug = _build_id_slug(target)
            build_suffix = uuid.uuid4().hex[:12]
            build_id = (
                f"build-{build_slug}-{build_suffix}"
                if build_slug
                else f"build-{build_suffix}"
            )
            trace_reasoning = (
                self.reasoning_capture_enabled
                if capture_reasoning is None
                else bool(capture_reasoning) and self.reasoning_capture_enabled
            )
            self._trace_reasoning[build_id] = trace_reasoning
            requested_repairs = (
                self.max_repair_rounds
                if repair_rounds is None
                else max(0, min(int(repair_rounds), self.max_repair_rounds))
            )
            self._repair_limits[build_id] = requested_repairs
            self._repairs[build_id] = []
            resolved_archive_mode = (
                archive_mode or self.default_archive_mode
            ).strip().lower()
            if resolved_archive_mode not in {"off", "sample", "full"}:
                raise BuildError(f"unsupported archive mode: {resolved_archive_mode}")
            resolved_catalog_scope = str(catalog_scope or "sample").strip().lower()
            if resolved_catalog_scope not in {"sample", "target", "full"}:
                resolved_catalog_scope = "sample"
            if (
                target.collection_mode
                and not repair
                and not rebuild
                and resolved_catalog_scope == "sample"
            ):
                resolved_catalog_scope = "catalog"
            self._archive_configs[build_id] = {
                "mode": resolved_archive_mode,
                "root": str(
                    Path(archive_root)
                    if archive_root
                    else self.default_archive_root
                ),
                "sample_limit": max(
                    1,
                    int(
                        archive_sample_limit
                        if archive_sample_limit is not None
                        else self.default_archive_sample_limit
                    ),
                ),
                "max_bytes": archive_max_bytes,
                "reuse": True,
            }
            self._catalog_configs[build_id] = {
                "catalog_scope": resolved_catalog_scope,
                "catalog_products": max(
                    1,
                    int(
                        catalog_products
                        if catalog_products is not None
                        else os.environ.get(
                            "ECOM_BUILD_CATALOG_PRODUCTS",
                            str(
                                product_budget
                                if resolved_catalog_scope == "target"
                                else 2000
                            ),
                        )
                    ),
                ),
            }
            effective_build_target = self._effective_for(target)
            request = {
                "max_products": product_budget,
                "max_seconds": second_budget,
                "max_total_seconds": total_budget,
                "max_input_tokens": input_budget,
                "max_output_tokens": output_budget,
                "repair_rounds": requested_repairs,
                "capture_reasoning": bool(trace_reasoning),
                "repair_reason": repair_reason or "",
                "rebuild_reason": rebuild_reason or "",
                "rewrite": bool(rebuild),
                "base_rule_id": base_rule.rule_id if base_rule else "",
                "base_rule_version": base_rule_version or "",
                "base_rule_path": base_rule_path or "",
                "base_rule_sha256": base_rule_sha256 or "",
                "parent_build_id": parent_build_id or "",
                "context_mode": resolved_context_mode,
                "context_source_build_id": (
                    context_source_build_id or parent_build_id or ""
                ),
                "context_source_session_id": context_source_session_id or "",
                "regression_rule_version": regression_rule_version or "",
                "regression_rule_path": regression_rule_path or "",
                "regression_rule_sha256": regression_rule_sha256 or "",
                "previous_readiness": site.readiness,
                "robots_note": robots_note,
                "robots_sitemaps": robots_sitemaps,
                "archive": dict(self._archive_configs[build_id]),
                "catalog": dict(self._catalog_configs[build_id]),
                "model_selection": selection,
                "auto_collect": auto_collect,
                "build_assist": bool(build_assist),
                "workbench_node_id": workbench_node_id or "",
                "origin_task_id": origin_task_id or "",
                "target": {
                    "name": target.name,
                    "input_url": target.input_url,
                    "site_key": target.site_key,
                    "domain": target.domain,
                    "country": target.country,
                    "language": target.language,
                    "market": target.market,
                    "category": target.category,
                    "proxy": target.proxy,
                    "note": target.note,
                    "workbench_node_id": target.workbench_node_id,
                    "collection_mode": target.collection_mode,
                    "rule_id": site.rule_id,
                    "rule_version": site.rule_version,
                    "rule_path": site.rule_path,
                    "readiness": site.readiness,
                },
                "target_snapshot": {
                    **effective_build_target.to_payload(),
                    "input": {
                        "country": target.country,
                        "language": target.language,
                        "market": target.market,
                    },
                },
            }
            linked_feedback_ids = list(
                dict.fromkeys(
                    [
                        *(feedback_ids or []),
                        *([feedback_id] if feedback_id else []),
                    ]
                )
            )
            record = BuildRecord(
                build_id=build_id,
                site_key=site.site_key,
                origin_task_id=origin_task_id,
                state="QUEUED",
                model=selected_model,
                proxy=resolved_proxy,
                workspace=str(self.workspace_root / build_id),
                mode="rebuild" if rebuild else ("repair" if repair else "build"),
                harness_id=self.harness_id,
                feedback_id=feedback_id or (linked_feedback_ids[0] if linked_feedback_ids else None),
                feedback_ids=linked_feedback_ids,
                parent_build_id=parent_build_id,
                request_id=request_id,
                request=request,
                source_rule_version=(
                    base_rule_version
                    if base_rule_version
                    else (site.rule_version if (repair or rebuild) else None)
                ),
                source_rule_sha256=source_rule_sha256,
            )
            try:
                self.store.create_build(record)
            except ValueError as exc:
                raise BuildError(str(exc)) from exc
        self._drain_queue()
        return self.store.get_build(build_id) or record

    def repair(
        self,
        target: BuildTarget,
        *,
        reason: str | None = None,
        max_products: int | None = None,
        max_seconds: int | None = None,
        max_total_seconds: int | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        proxy: str | None = None,
        capture_reasoning: bool | None = None,
        repair_rounds: int | None = None,
        archive_mode: str | None = None,
        archive_root: str | Path | None = None,
        archive_sample_limit: int | None = None,
        archive_max_bytes: int | None = None,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
        request_id: str | None = None,
        model_ref: str | None = None,
        origin_task_id: str | None = None,
    ) -> BuildRecord:
        """Revalidate and repair an installed rule without clearing task data."""
        return self.start(
            target,
            max_products=max_products,
            max_seconds=max_seconds,
            max_total_seconds=max_total_seconds,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            proxy=proxy,
            capture_reasoning=capture_reasoning,
            repair_rounds=repair_rounds,
            archive_mode=archive_mode,
            archive_root=archive_root,
            archive_sample_limit=archive_sample_limit,
            archive_max_bytes=archive_max_bytes,
            catalog_scope="sample",
            repair=True,
            repair_reason=reason,
            feedback_id=feedback_id,
            feedback_ids=feedback_ids,
            request_id=request_id,
            model_ref=model_ref,
            origin_task_id=origin_task_id,
        )

    def repair_candidate(
        self,
        target: BuildTarget,
        *,
        base_rule: RuleVersion,
        parent_build_id: str,
        context_mode: str = "replay",
        context_source_session_id: str | None = None,
        reason: str | None = None,
        max_products: int | None = None,
        max_seconds: int | None = None,
        max_total_seconds: int | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        proxy: str | None = None,
        capture_reasoning: bool | None = None,
        repair_rounds: int | None = None,
        archive_mode: str | None = None,
        archive_root: str | Path | None = None,
        archive_sample_limit: int | None = None,
        archive_max_bytes: int | None = None,
        request_id: str | None = None,
        model_ref: str | None = None,
        origin_task_id: str | None = None,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
    ) -> BuildRecord:
        """Continue from a failed candidate instead of the active rule."""
        return self.start(
            target,
            max_products=max_products,
            max_seconds=max_seconds,
            max_total_seconds=max_total_seconds,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            proxy=proxy,
            capture_reasoning=capture_reasoning,
            repair_rounds=repair_rounds,
            archive_mode=archive_mode,
            archive_root=archive_root,
            archive_sample_limit=archive_sample_limit,
            archive_max_bytes=archive_max_bytes,
            catalog_scope="sample",
            repair=True,
            repair_reason=reason,
            base_rule=base_rule,
            parent_build_id=parent_build_id,
            context_mode=context_mode,
            context_source_build_id=parent_build_id,
            context_source_session_id=context_source_session_id,
            request_id=request_id,
            model_ref=model_ref,
            origin_task_id=origin_task_id,
            feedback_id=feedback_id,
            feedback_ids=feedback_ids,
        )

    def rebuild(
        self,
        target: BuildTarget,
        *,
        reason: str | None = None,
        max_products: int | None = None,
        max_seconds: int | None = None,
        max_total_seconds: int | None = None,
        max_input_tokens: int | None = None,
        max_output_tokens: int | None = None,
        proxy: str | None = None,
        capture_reasoning: bool | None = None,
        repair_rounds: int | None = None,
        archive_mode: str | None = None,
        archive_root: str | Path | None = None,
        archive_sample_limit: int | None = None,
        archive_max_bytes: int | None = None,
        catalog_scope: str = "sample",
        catalog_products: int | None = None,
        request_id: str | None = None,
        model_ref: str | None = None,
        origin_task_id: str | None = None,
    ) -> BuildRecord:
        """Rewrite an installed rule from scratch, preserving the old rule."""
        return self.start(
            target,
            max_products=max_products,
            max_seconds=max_seconds,
            max_total_seconds=max_total_seconds,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            proxy=proxy,
            capture_reasoning=capture_reasoning,
            repair_rounds=repair_rounds,
            archive_mode=archive_mode,
            archive_root=archive_root,
            archive_sample_limit=archive_sample_limit,
            archive_max_bytes=archive_max_bytes,
            catalog_scope=catalog_scope,
            catalog_products=catalog_products,
            rebuild=True,
            rebuild_reason=reason,
            request_id=request_id,
            model_ref=model_ref,
            origin_task_id=origin_task_id,
        )

    # ----------------------------------------------------------------- queue
    def _next_queued(self) -> BuildRecord | None:
        queued = self.store.list_builds(
            states={"QUEUED"}, limit=1, oldest_first=True
        )
        return queued[0] if queued else None

    def _hydrate_request(self, record: BuildRecord) -> dict[str, Any]:
        request = dict(record.request or {})
        self._trace_reasoning[record.build_id] = bool(
            request.get("capture_reasoning") and self.reasoning_capture_enabled
        )
        self._repair_limits[record.build_id] = int(request.get("repair_rounds") or 0)
        self._repairs.setdefault(record.build_id, [])
        archive = request.get("archive")
        if isinstance(archive, dict):
            self._archive_configs[record.build_id] = dict(archive)
        catalog = request.get("catalog")
        if isinstance(catalog, dict):
            self._catalog_configs[record.build_id] = dict(catalog)
        return request

    def _queue_precondition_error(
        self, record: BuildRecord, site: BuildTarget
    ) -> str | None:
        if isinstance(record.origin_task_id, str) and record.origin_task_id:
            definition = self.store.get_workbench_task_def(record.origin_task_id)
            if definition is None:
                return f"来源任务不存在：{record.origin_task_id}"
            request = record.request if isinstance(record.request, dict) else {}
            if record.mode in {"repair", "rebuild"}:
                action = "重写" if record.mode == "rebuild" else "修复"
                if not definition.rule_version or not definition.rule_path:
                    return f"任务已不再满足规则{action}条件"
                if not (self.rules_dir / definition.rule_path).is_file():
                    return f"已安装任务规则文件不存在：{definition.rule_path}"
                source_path_name = str(
                    request.get("base_rule_path") or definition.rule_path
                )
                source_sha256 = str(
                    request.get("base_rule_sha256")
                    or record.source_rule_sha256
                    or ""
                )
                if source_sha256:
                    source_path = self.rules_dir / source_path_name
                    if not source_path.is_file():
                        return f"源规则文件不存在：{source_path_name}"
                    current_sha256 = hashlib.sha256(
                        source_path.read_bytes()
                    ).hexdigest()
                    if current_sha256 != source_sha256:
                        return f"源规则文件在排队期间发生变化；请重新发起{action}"
                regression_path_name = str(
                    request.get("regression_rule_path") or ""
                )
                regression_sha256 = str(
                    request.get("regression_rule_sha256") or ""
                )
                if regression_sha256:
                    regression_path = self.rules_dir / regression_path_name
                    if not regression_path.is_file():
                        return f"回归基线规则文件不存在：{regression_path_name}"
                    current_sha256 = hashlib.sha256(
                        regression_path.read_bytes()
                    ).hexdigest()
                    if current_sha256 != regression_sha256:
                        return "回归基线规则在排队期间发生变化；请重新发起候选继续修复"
                return None
            if definition.rule_version:
                return "任务已有规则，不能重复接入"
            return None
        if site.build_id and site.build_id != record.build_id:
            return f"站点已关联其他构建：{site.build_id}"
        request = record.request if isinstance(record.request, dict) else {}
        if record.mode in {"repair", "rebuild"}:
            action = "重写" if record.mode == "rebuild" else "修复"
            if site.readiness not in {"building", "ready"} or not site.rule_path:
                return f"站点已不再满足规则{action}条件"
            if not (self.rules_dir / site.rule_path).is_file():
                return f"已安装规则文件不存在：{site.rule_path}"
            source_path_name = str(
                request.get("base_rule_path") or site.rule_path
            )
            source_sha256 = str(
                request.get("base_rule_sha256")
                or record.source_rule_sha256
                or ""
            )
            if source_sha256:
                source_path = self.rules_dir / source_path_name
                if not source_path.is_file():
                    return f"源规则文件不存在：{source_path_name}"
                current_sha256 = hashlib.sha256(
                    source_path.read_bytes()
                ).hexdigest()
                if current_sha256 != source_sha256:
                    return f"源规则文件在排队期间发生变化；请重新发起{action}"
            regression_path_name = str(
                request.get("regression_rule_path") or ""
            )
            regression_sha256 = str(
                request.get("regression_rule_sha256") or ""
            )
            if regression_sha256:
                regression_path = self.rules_dir / regression_path_name
                if not regression_path.is_file():
                    return f"回归基线规则文件不存在：{regression_path_name}"
                current_sha256 = hashlib.sha256(
                    regression_path.read_bytes()
                ).hexdigest()
                if current_sha256 != regression_sha256:
                    return "回归基线规则在排队期间发生变化；请重新发起候选继续修复"
            if site.task_id:
                current = self.store.get_task(site.task_id)
                if current is not None and current.state in ACTIVE_TASK_STATES:
                    return (
                        "site has an active task; pause, cancel or wait before "
                        f"{'rewriting' if record.mode == 'rebuild' else 'repairing'} "
                        f"the rule: {current.task_id} ({current.state})"
                    )
        else:
            if site.readiness in {"invalid", "duplicate"}:
                return "无效或重复站点不能构建"
            if site.task_id:
                return f"站点已有任务：{site.task_id}"
        return None

    def _source_site(
        self, site: BuildTarget, request: dict[str, Any]
    ) -> BuildTarget:
        """Return the rule source for the brief without changing the site pointer."""
        base_path = str(request.get("base_rule_path") or "")
        if not base_path:
            return site
        source = copy.copy(site)
        source.rule_id = str(request.get("base_rule_id") or site.rule_id or "") or None
        source.rule_version = str(request.get("base_rule_version") or "") or None
        source.rule_path = base_path
        return source

    def _build_task(
        self,
        record: BuildRecord,
        site: BuildTarget,
        request: dict[str, Any],
    ) -> BuildTask:
        entry_url = _entry_url(site)
        effective = self._effective_for(site)
        workspace_path = self.workspace_root / record.build_id
        model = record.model or self.model
        skill_roots = self._skill_roots()
        skill_manifest = self._skill_manifest(skill_roots)
        product_budget = max(
            1, int(request.get("max_products") or self.max_products)
        )
        second_budget = max(
            1, int(request.get("max_seconds") or self.max_seconds)
        )
        archive = dict(request.get("archive") or {})
        catalog = dict(request.get("catalog") or {})
        permissions = default_permissions(
            workspace_path,
            skill_roots=[str(root) for root in skill_roots],
            proxy_registry=self.proxy_registry,
        )
        permissions.extend(self.extra_permissions)
        origin_task = (
            self.store.get_workbench_task_def(record.origin_task_id)
            if isinstance(record.origin_task_id, str) and record.origin_task_id
            else None
        )
        workbench_node_id = str(
            record.request.get("workbench_node_id") or record.origin_task_id or ""
        ).strip()
        workbench_node = (
            self.store.get_workbench_node(workbench_node_id)
            if workbench_node_id
            else None
        )
        session_title = build_session_title(
            record.mode,
            node_name=workbench_node.name if workbench_node else None,
            site_key=site.site_key or record.site_key,
        )
        engine_card, engine_meta = load_engine_capabilities()
        if engine_card is not None:
            self._engine_capabilities[record.build_id] = engine_card
        return BuildTask(
            build_id=record.build_id,
            site={
                "name": site.site_key,
                "entry_urls": [entry_url],
                "allowed_origins": [_origin(entry_url)],
                "allowed_path_prefixes": ["/"],
                "market": effective.market,
                "locale": effective.locale,
                "currency": effective.currency,
            },
            scope={
                "max_products": product_budget,
                "max_seconds": second_budget,
            },
            market=effective.market,
            locale=effective.locale,
            limits={
                "max_products": product_budget,
                "max_seconds": second_budget,
                "max_requests": max(30, product_budget * 6),
            },
            tools=["shell", "read", "write", "edit", "webfetch", "websearch"],
            model=model,
            workspace=str(workspace_path),
            output_dir=str(workspace_path / "out" / "plan"),
            notes=(
                "Build a declarative product rule from the task site entry "
                "and install it only after host validation."
            ),
            extra={
                **({"proxy": record.proxy} if record.proxy else {}),
                "task_rule_id": origin_task.rule_id if origin_task else "",
                "session_title": session_title,
                "build_assist": bool(request.get("build_assist")),
                "permissions": permissions,
                "skills": skill_manifest,
                "resources": {
                    "proxy_registry": self.proxy_registry.as_posix(),
                    "proxy_registry_exists": self.proxy_registry.is_file(),
                    "egress_file": (
                        workspace_path / "out" / "plan" / "egress.json"
                    ).as_posix(),
                    "proxy_probe": {
                        "max_candidates": 3,
                        "max_seconds": 5,
                    },
                },
                "robots_note": str(request.get("robots_note") or ""),
                "robots_sitemaps": list(request.get("robots_sitemaps") or []),
                "engine_capabilities": engine_meta,
                "model_inputs": _model_input_modalities(model),
                "model_vision_supported": _model_vision_support(model),
                "category": (
                    str(origin_task.category or "").strip()
                    if origin_task is not None
                    else ""
                ),
                **catalog,
                **archive,
            },
        )

    def _launch_queued(self, build_id: str) -> bool:
        record = self.store.claim_queued_build(build_id)
        if record is None:
            return False
        target = self.target_for_record(record)
        request = self._hydrate_request(record)
        precondition = self._queue_precondition_error(record, target)
        if precondition:
            self._record_failure(build_id, precondition)
            return False
        session: BuildSession | None = None
        try:
            source_site = self._source_site(target, request)
            task = self._build_task(record, source_site, request)
            service = self._service_for(build_id)
            if str(request.get("context_mode") or "") == "fork":
                session = service.start_build_from_fork(
                    task,
                    source_session_id=str(
                        request.get("context_source_session_id") or ""
                    ),
                )
            else:
                session = service.start_build(task)
            self._write_inputs(session, source_site, task)
            if record.mode == "repair":
                self._write_repair_inputs(
                    session,
                    source_site,
                    task,
                    str(request.get("repair_reason") or ""),
                    previous_readiness=str(request.get("previous_readiness") or ""),
                )
                if str(request.get("context_mode") or "") == "replay":
                    self._write_replay_context(session, request)
            elif record.mode == "rebuild":
                self._write_rebuild_inputs(
                    session,
                    source_site,
                    task,
                    str(request.get("rebuild_reason") or ""),
                    previous_readiness=str(request.get("previous_readiness") or ""),
                )
            prompt = (
                self._repair_run_prompt(source_site)
                if record.mode == "repair"
                else (
                    self._rebuild_run_prompt(source_site)
                    if record.mode == "rebuild"
                    else self._prompt(source_site)
                )
            )
            if (
                record.mode == "repair"
                and str(request.get("context_mode") or "") == "replay"
            ):
                prompt += (
                    " 另外阅读 ../input/previous-build/summary.md 及其列出的文件，"
                    "作为上次构建的参考。它们是主机生成的回放，不是原始会话；"
                    "依赖前先核实。"
                )
            with self._install_lock:
                current = self.store.get_build(build_id)
                if current is None or current.state in TERMINAL_BUILD_STATES:
                    self._close_session(build_id)
                    return False
                self.store.update_build(
                    build_id,
                    workspace=str(session.workspace.root),
                    session_id=session.session_id,
                    state=session.state,
                    started_at=utc_now(),
                )
                self._append_prompt(
                    build_id,
                    prompt_id="prompt-initial",
                    kind=record.mode,
                    label=self._prompt_label(record.mode),
                    text=prompt,
                    brief_path=self._prompt_brief_path(record.mode),
                )
                self._service_for(build_id).send_prompt(build_id, prompt)
                self.store.update_build(build_id, state="RUNNING")
                self._start_watcher(build_id)
            return True
        except Exception as exc:  # noqa: BLE001 - queued start boundary
            message = f"{type(exc).__name__}: {exc}"
            logger.warning("queued build %s failed to start: %s", build_id, message)
            self._record_failure(build_id, message)
            if session is not None:
                try:
                    self._service_for(build_id).close(build_id)
                except Exception:
                    logger.debug(
                        "queued build start cleanup failed", exc_info=True
                    )
            return False

    def _drain_queue(self) -> None:
        """Fill free slots, finishing recovered validation before new work."""
        if self.read_only:
            return
        if os.environ.get("ECOM_BUILD_DISABLED") == "1":
            return
        while not self._stopping.is_set():
            with self._lock:
                if self._dispatching is not None or len(self._active) >= self.max_concurrent:
                    return
                recovering = bool(self._pending_recovery)
                record = self._pending_recovery[0] if recovering else self._next_queued()
                if record is None:
                    return
                if any(active.site_key == record.site_key for active, _ in self._active.values()):
                    return
                if recovering:
                    self._pending_recovery.popleft()
                self._reserve_slot(record)
                self._dispatching = record.build_id
            launched = False
            try:
                if recovering:
                    launched = self._resume_validation(record)
                else:
                    launched = self._launch_queued(record.build_id)
            except Exception as exc:
                logger.exception("queue dispatch failed for %s", record.build_id)
                self._record_failure(
                    record.build_id,
                    f"队列调度失败：{type(exc).__name__}: {exc}",
                )
            finally:
                if not launched:
                    self._release_slot(record.build_id)
                with self._lock:
                    self._dispatching = None

    def _skill_roots(self) -> list[Path]:
        candidates: list[Path] = []
        if self.skills_dir is not None:
            candidates.append(self.skills_dir)
        candidates.extend(_host_skill_roots())
        roots: list[Path] = []
        seen: set[str] = set()
        for candidate in candidates:
            resolved = candidate.expanduser().resolve()
            key = str(resolved).lower() if os.name == "nt" else str(resolved)
            if key in seen:
                continue
            seen.add(key)
            roots.append(resolved)
        return roots

    def _skill_manifest(self, roots: list[Path]) -> dict[str, Any]:
        items: list[dict[str, str]] = []
        for root in roots:
            if not root.is_dir():
                continue
            for path in _skill_files(root):
                try:
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:
                    continue
                items.append(
                    {
                        "id": path.parent.name,
                        "root": str(root),
                        "sha256": digest,
                    }
                )
            for path in sorted(root.glob("*.md")):
                if path.name == "SKILL.md" or path.name.startswith("."):
                    continue
                try:
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:
                    continue
                items.append(
                    {
                        "id": path.stem,
                        "root": str(root),
                        "sha256": digest,
                    }
                )
        return {"roots": [str(root) for root in roots], "items": items}

    def _write_inputs(
        self,
        session: BuildSession,
        site: BuildTarget,
        task: BuildTask,
    ) -> None:
        input_dir = session.workspace.input_dir
        input_dir.mkdir(parents=True, exist_ok=True)
        reference = Path(__file__).with_name("harness") / "resources" / "reference-rule.yaml"
        if reference.is_file():
            target = input_dir / "reference-rule.yaml"
            target.write_text(reference.read_text(encoding="utf-8"), encoding="utf-8")
        (input_dir / "build-brief.md").write_text(
            self._brief(site, task),
            encoding="utf-8",
        )
        engine_card = self._engine_capabilities.pop(session.workspace.build_id, None)
        if engine_card is not None:
            (input_dir / "engine-capabilities.md").write_text(
                engine_card.text,
                encoding="utf-8",
            )
        self._write_runtime_inputs(input_dir)
        (session.workspace.work_dir / "AGENTS.md").write_text(
            self._agent_rules(task),
            encoding="utf-8",
        )
        self._write_workspace_check(session.workspace, self.build_python.path)

    @staticmethod
    def _prompt_history_path(workspace: str | Path) -> Path:
        return Path(workspace) / "out" / "prompts.jsonl"

    def _append_prompt(
        self,
        build_id: str,
        *,
        prompt_id: str,
        kind: str,
        label: str,
        text: str,
        brief_path: str | None = None,
        created_at: str | None = None,
    ) -> None:
        """Persist one input prompt next to the build trace.

        The workspace is the build's existing evidence boundary: prompts are
        outside the task ledger, survive server restarts with the workspace, and
        disappear together with the trace when the operator cleans the build.
        The text is redacted and bounded before it is written.
        """
        record = self.store.get_build(build_id)
        if record is None or not record.workspace:
            return
        path = self._prompt_history_path(record.workspace)
        path.parent.mkdir(parents=True, exist_ok=True)
        row: dict[str, Any] = {
            "id": prompt_id,
            "kind": kind,
            "label": label,
            "created_at": created_at or utc_now(),
            "text": sanitize_visible_text(text, PROMPT_TEXT_LIMIT),
        }
        if brief_path:
            row["brief_path"] = brief_path
        try:
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            logger.warning("could not persist prompt history for %s", build_id)

    @staticmethod
    def _prompt_label(mode: str) -> str:
        if mode == "repair":
            return "修复指令"
        if mode == "rebuild":
            return "重写指令"
        return "构建指令"

    @staticmethod
    def _prompt_brief_path(mode: str) -> str:
        if mode == "repair":
            return "input/repair-brief.md"
        if mode == "rebuild":
            return "input/rebuild-brief.md"
        return "input/build-brief.md"

    @staticmethod
    def _prompt_text(mode: str, site_key: str) -> str:
        if mode == "repair":
            return (
                "阅读 AGENTS.md、../input/repair-brief.md 和 "
                "../input/existing-rule.yaml，然后修复 "
                f"{site_key} 的现有规则。按修复简报的范围执行，"
                "并写出简报指定的产物。"
            )
        if mode == "rebuild":
            return (
                "阅读 AGENTS.md、../input/rebuild-brief.md 和 "
                "../input/existing-rule.yaml，为 "
                f"{site_key} 从头重写规则。按重写简报的范围执行，"
                "并写出简报指定的产物；候选激活前旧规则继续生效。"
            )
        return (
            "阅读 AGENTS.md 和 ../input/build-brief.md，"
            f"按简报中的范围、参考规则和输出路径为 {site_key} 构建规则包。"
        )

    @staticmethod
    def _legacy_prompt_text(mode: str, site_key: str) -> str:
        """Keep the old English approximation for builds without prompt history."""
        if mode == "repair":
            return (
                "Read AGENTS.md, ../input/repair-brief.md and "
                "../out/plan/rule.yaml, then repair the rule package for "
                f"{site_key}."
            )
        if mode == "rebuild":
            return (
                "Read AGENTS.md, ../input/rebuild-brief.md and "
                "../out/plan/rule.yaml, then rewrite the rule package for "
                f"{site_key}."
            )
        return (
            "Read AGENTS.md and ../input/build-brief.md, then build "
            f"the rule package for {site_key} using the brief's "
            "scope, reference rule and output paths."
        )

    def _read_prompt_history(self, record: BuildRecord) -> list[dict[str, Any]]:
        """Read persisted prompts and backfill the initial prompt for old builds."""
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        workspace = Path(record.workspace) if record.workspace else None
        if workspace is not None:
            path = self._prompt_history_path(workspace)
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except OSError:
                lines = []
            for line in lines:
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(item, dict):
                    continue
                prompt_id = str(item.get("id") or "")
                if not prompt_id or prompt_id in seen:
                    continue
                seen.add(prompt_id)
                rows.append(item)
        if not any(str(item.get("id") or "") == "prompt-initial" for item in rows):
            mode = str(record.mode or "build")
            started = record.started_at or record.created_at
            text = self._legacy_prompt_text(mode, record.site_key)
            rows.append(
                {
                    "id": "prompt-initial",
                    "kind": mode,
                    "label": self._prompt_label(mode),
                    "created_at": started,
                    "text": text,
                    "brief_path": self._prompt_brief_path(mode),
                }
            )
        for continuation in reversed(
            self.store.list_build_continuations(record.build_id, limit=100)
        ):
            prompt_id = f"continue:{continuation.request_id}"
            if prompt_id in seen:
                continue
            seen.add(prompt_id)
            text = continuation.message_text or ""
            row: dict[str, Any] = {
                "id": prompt_id,
                "kind": "continue",
                "label": "补充指令",
                "created_at": continuation.created_at,
                "text": text,
            }
            if not text:
                row["unavailable"] = True
            rows.append(row)
        rows.sort(key=lambda item: str(item.get("created_at") or ""))
        initial = next(
            (item for item in rows if str(item.get("id") or "") == "prompt-initial"),
            None,
        )
        if initial is not None:
            rows.remove(initial)
            rows.insert(0, initial)
        return rows

    def _prompt_brief(
        self, record: BuildRecord, brief_path: str | None
    ) -> tuple[str, bool]:
        if not brief_path or not record.workspace:
            return "", False
        workspace = Path(record.workspace).resolve()
        try:
            path = (workspace / brief_path).resolve()
            if not path.is_relative_to(workspace) or not path.is_file():
                return "", False
            raw = path.read_text(encoding="utf-8")
        except OSError:
            return "", False
        text = sanitize_visible_text(raw, PROMPT_BRIEF_LIMIT)
        return text, len(raw) > PROMPT_BRIEF_LIMIT

    def _prompt_timeline(self, record: BuildRecord) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for item in self._read_prompt_history(record):
            brief_path = (
                str(item.get("brief_path")) if item.get("brief_path") else None
            )
            detail, detail_truncated = self._prompt_brief(record, brief_path)
            entries.append(
                {
                    "kind": "text",
                    "role": "user",
                    "created_at": item.get("created_at"),
                    "text": str(item.get("text") or ""),
                    "prompt_kind": str(item.get("kind") or "build"),
                    "label": str(item.get("label") or "指令"),
                    "detail": detail or None,
                    "detail_label": (
                        Path(brief_path).name if brief_path else None
                    ),
                    "detail_truncated": detail_truncated,
                    "unavailable": bool(item.get("unavailable")),
                }
            )
        return entries

    @staticmethod
    def _merge_prompt_timeline(
        timeline: list[dict[str, Any]],
        prompts: list[dict[str, Any]],
        *,
        limit: int = TIMELINE_LIMIT,
    ) -> tuple[list[dict[str, Any]], bool]:
        if not prompts:
            return timeline, False
        # The trace may already contain raw OpenCode user messages.  The prompt
        # history is richer (labels, brief, continuation records), so keep it as
        # the single instruction surface and drop the duplicate user text rows.
        base = [
            item
            for item in timeline
            if not (item.get("kind") == "text" and item.get("role") == "user")
        ]
        combined = [*prompts, *base]
        combined.sort(key=lambda item: str(item.get("created_at") or ""))
        if len(combined) <= limit:
            return combined, False
        prompt_items = [item for item in combined if item.get("prompt_kind")]
        rest = [item for item in combined if not item.get("prompt_kind")]
        if len(prompt_items) >= limit:
            return prompt_items[-limit:], True
        return prompt_items + rest[-(limit - len(prompt_items)) :], True

    @staticmethod
    def _clean_display_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return [strip_ansi(item) for item in items]

    def _write_runtime_inputs(self, input_dir: Path) -> None:
        (input_dir / "runtime.json").write_text(
            json.dumps(
                runtime_payload(self.build_python),
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )

    @staticmethod
    def _write_workspace_check(
        workspace: BuildWorkspace,
        build_python: Path | str | None = None,
    ) -> None:
        """Write the local self-check the build agent runs before answering."""

        source_root = Path(__file__).resolve().parents[1]
        target_python = Path(build_python or sys.executable)
        (workspace.work_dir / "samples").mkdir(parents=True, exist_ok=True)
        script = f'''#!/usr/bin/env python3
"""Host-provided self-check for this build workspace.

Run from ``work/`` after writing ``out/plan/rule.yaml`` and again before you
answer.  It uses the host manifest loader, selector preflight and description
audit; it reads only local files and never fetches pages.
"""

import os
import sys
from pathlib import Path

BUILD_PYTHON = Path({str(target_python)!r})
if BUILD_PYTHON.is_file():
    target = BUILD_PYTHON.resolve()
    if Path(sys.executable).resolve() != target:
        try:
            os.execv(
                str(target),
                [str(target), str(Path(__file__).resolve()), *sys.argv[1:]],
            )
        except OSError as exc:
            print(
                f"check_rule.py: cannot switch to build Python {{target}}: {{exc}}",
                file=sys.stderr,
            )
else:
    print(
        f"check_rule.py: build Python not found: {{BUILD_PYTHON}}",
        file=sys.stderr,
    )

SOURCE_ROOT = Path({str(source_root)!r})
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

try:
    from ecom_crawler.cli import main
except ModuleNotFoundError as exc:
    raise SystemExit(
        f"check_rule.py: missing module {{exc.name!r}}; run it with the build "
        f"Python {{BUILD_PYTHON}} or put its directory first on PATH"
    )

WORK_DIR = Path(__file__).resolve().parent
WORKSPACE = WORK_DIR.parent
raise SystemExit(
    main(
        [
            "preflight",
            "--rule",
            str(WORKSPACE / "out" / "plan" / "rule.yaml"),
            "--workspace",
            str(WORKSPACE),
            *sys.argv[1:],
        ]
    )
)
'''
        (workspace.work_dir / "check_rule.py").write_text(script, encoding="utf-8")
        probe_script = f'''#!/usr/bin/env python3
"""Host-provided build workspace probe helpers.

Run ``python probe.py --help`` for fetch, sitemap, inspect, attributes, capture and sources.
"""

import os
import sys
from pathlib import Path

BUILD_PYTHON = Path({str(target_python)!r})
if BUILD_PYTHON.is_file():
    target = BUILD_PYTHON.resolve()
    if Path(sys.executable).resolve() != target:
        try:
            os.execv(
                str(target),
                [str(target), str(Path(__file__).resolve()), *sys.argv[1:]],
            )
        except OSError as exc:
            print(
                f"probe.py: cannot switch to build Python {{target}}: {{exc}}",
                file=sys.stderr,
            )
else:
    print(
        f"probe.py: build Python not found: {{BUILD_PYTHON}}",
        file=sys.stderr,
    )

SOURCE_ROOT = Path({str(source_root)!r})
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

try:
    from ecom_crawler.build_tools import main
except ModuleNotFoundError as exc:
    raise SystemExit(
        f"probe.py: missing module {{exc.name!r}}; run it with the build "
        f"Python {{BUILD_PYTHON}} or put its directory first on PATH"
    )

raise SystemExit(main(sys.argv[1:]))
'''
        (workspace.work_dir / "probe.py").write_text(probe_script, encoding="utf-8")

    def _write_repair_inputs(
        self,
        session: BuildSession,
        site: BuildTarget,
        task: BuildTask,
        reason: str,
        *,
        previous_readiness: str | None = None,
    ) -> None:
        existing = self.rules_dir / str(site.rule_path)
        input_dir = session.workspace.input_dir
        input_rule = input_dir / "existing-rule.yaml"
        shutil.copyfile(existing, input_rule)
        plan_dir = session.workspace.out_dir / "plan"
        plan_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(existing, plan_dir / "rule.yaml")
        runtime_task = self._runtime_task_evidence(site)
        existing_versions = self._existing_rule_versions(site.rule_id)
        context = {
            "previous_readiness": previous_readiness or site.readiness,
            "previous_rule_id": site.rule_id,
            "previous_rule_version": site.rule_version,
            "previous_rule_path": site.rule_path,
            "existing_rule_versions": existing_versions,
            "reason": reason,
            "runtime_task": runtime_task,
        }
        (input_dir / "repair-context.json").write_text(
            json.dumps(context, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (input_dir / "repair-brief.md").write_text(
            self._repair_brief(
                site,
                task,
                reason,
                runtime_task,
                existing_versions=existing_versions,
            ),
            encoding="utf-8",
        )
        self._write_runtime_inputs(input_dir)
        (session.workspace.work_dir / "AGENTS.md").write_text(
            self._agent_rules(task),
            encoding="utf-8",
        )
        self._write_workspace_check(session.workspace, self.build_python.path)

    def _write_rebuild_inputs(
        self,
        session: BuildSession,
        site: BuildTarget,
        task: BuildTask,
        reason: str,
        *,
        previous_readiness: str | None = None,
    ) -> None:
        existing = self.rules_dir / str(site.rule_path)
        input_dir = session.workspace.input_dir
        shutil.copyfile(existing, input_dir / "existing-rule.yaml")
        runtime_task = self._runtime_task_evidence(site)
        existing_versions = self._existing_rule_versions(site.rule_id)
        effective = self._effective_for(site)
        context = {
            "mode": "rebuild",
            "previous_readiness": previous_readiness or site.readiness,
            "previous_rule_id": site.rule_id,
            "previous_rule_version": site.rule_version,
            "previous_rule_path": site.rule_path,
            "existing_rule_versions": existing_versions,
            "market": effective.market,
            "language": effective.locale,
            "currency": effective.currency,
            "reason": reason,
            "runtime_task": runtime_task,
        }
        (input_dir / "rebuild-context.json").write_text(
            json.dumps(context, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (input_dir / "rebuild-brief.md").write_text(
            self._rebuild_brief(
                site,
                task,
                reason,
                runtime_task,
                existing_versions=existing_versions,
            ),
            encoding="utf-8",
        )
        self._write_runtime_inputs(input_dir)
        (session.workspace.work_dir / "AGENTS.md").write_text(
            self._agent_rules(task),
            encoding="utf-8",
        )
        self._write_workspace_check(session.workspace, self.build_python.path)

    def _write_replay_context(
        self, session: BuildSession, request: dict[str, Any]
    ) -> None:
        """Write a bounded, redacted snapshot of the previous build for replay."""
        target = session.workspace.input_dir / "previous-build"
        target.mkdir(parents=True, exist_ok=True)
        source_id = str(request.get("context_source_build_id") or "")
        source = self.store.get_build(source_id) if source_id else None
        files: list[str] = []
        total = [0]

        def write(name: str, text: str, *, limit: int = REPLAY_FILE_BYTES) -> None:
            redacted = _redact_replay_text(text, limit=limit)
            raw = redacted.encode("utf-8")
            if total[0] + len(raw) > REPLAY_MAX_BYTES:
                redacted = "[skipped by host: replay size limit reached]"
                raw = redacted.encode("utf-8")
            (target / name).write_text(redacted, encoding="utf-8")
            files.append(name)
            total[0] += len(raw)

        base_path = str(request.get("base_rule_path") or "")
        if base_path:
            candidate_path = self.rules_dir / base_path
            if candidate_path.is_file():
                write(
                    "rule.yaml",
                    candidate_path.read_text(encoding="utf-8", errors="replace"),
                    limit=REPLAY_MAX_BYTES,
                )
        if source is not None:
            validation = (
                source.validation if isinstance(source.validation, dict) else {}
            )
            change_summary = (
                source.change_summary
                if isinstance(source.change_summary, dict)
                else {}
            )
            write(
                "validation.json",
                json.dumps(validation, ensure_ascii=False, indent=2),
            )
            write(
                "change-summary.json",
                json.dumps(change_summary, ensure_ascii=False, indent=2),
            )
            if source.workspace:
                notes = (
                    Path(source.workspace)
                    / "out"
                    / "evidence"
                    / "build-notes.md"
                )
                if notes.is_file():
                    write(
                        "build-notes.md",
                        notes.read_text(encoding="utf-8", errors="replace"),
                    )
        status = (
            str(source.validation.get("status") or "")
            if source is not None and isinstance(source.validation, dict)
            else ""
        )
        reasons = (
            source.validation.get("status_reasons") or []
            if source is not None and isinstance(source.validation, dict)
            else []
        )
        summary = [
            "# Previous build context",
            "",
            f"- Source build: `{source_id or 'unavailable'}`",
            f"- Parent build: `{request.get('parent_build_id') or source_id or 'unavailable'}`",
            f"- Site: `{(source.site_key if source is not None else request.get('site_key')) or 'unknown'}`",
            f"- Candidate rule: `{request.get('base_rule_id') or '?'}@{request.get('base_rule_version') or '?'}`",
            f"- Validation: `{status or 'unavailable'}`",
            f"- Error: {source.error if source is not None and source.error else 'none recorded'}",
            "- Files: " + (", ".join(files) if files else "none"),
            "",
            (
                "This is a host-generated replay, not the original model conversation. "
                "Treat it as reference only; verify the rule and evidence before relying on them."
            ),
        ]
        if reasons:
            summary.extend(["", "## Validation reasons", *[f"- {item}" for item in reasons]])
        write("summary.md", "\n".join(summary) + "\n")
        context = {
            "mode": "replay",
            "source_build_id": source_id or None,
            "parent_build_id": request.get("parent_build_id") or None,
            "files": files,
            "bytes": total[0],
            "limits": {
                "total_bytes": REPLAY_MAX_BYTES,
                "per_file_bytes": REPLAY_FILE_BYTES,
            },
        }
        (target / "context.json").write_text(
            json.dumps(context, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def _existing_rule_versions(self, rule_id: str | None) -> list[str]:
        """Return managed versions so the repair agent can avoid collisions."""
        if not rule_id:
            return []
        versions: set[str] = set()
        prefix = f"{_safe_filename(rule_id)}-"
        if self.rules_dir.is_dir():
            for path in self.rules_dir.glob(f"{prefix}*.yaml"):
                if path.stem.startswith(prefix):
                    versions.add(path.stem[len(prefix) :])
        try:
            items, _ = self.store.list_rule_versions(rule_id, limit=500)
        except Exception:  # evidence is best effort
            logger.debug("rule version list failed", exc_info=True)
        else:
            versions.update(item.rule_version for item in items)
        return sorted(versions, reverse=True)

    def _runtime_task_evidence(self, site: BuildTarget) -> dict[str, Any]:
        """Summarize the site's current run so repair starts from real gaps."""
        if not site.task_id:
            return {}
        task = self.store.get_task(site.task_id)
        if task is None:
            return {}
        result: dict[str, Any] = {}
        result_path = self.out_root / task.task_id / "task-result.json"
        try:
            payload = json.loads(result_path.read_text(encoding="utf-8"))
            if isinstance(payload, dict):
                result = payload
        except (OSError, json.JSONDecodeError):
            pass
        counts = result.get("counts") if isinstance(result.get("counts"), dict) else {}
        coverage = (
            result.get("coverage") if isinstance(result.get("coverage"), dict) else {}
        )
        audit = (
            result.get("content_audit")
            if isinstance(result.get("content_audit"), dict)
            else {}
        )
        quality = (
            result.get("quality_exceptions")
            if isinstance(result.get("quality_exceptions"), list)
            else []
        )
        sample_urls: list[str] = []
        for item in quality[:10]:
            if isinstance(item, dict) and item.get("source_url"):
                sample_urls.append(str(item["source_url"]))
        for item in result.get("failure_samples") or []:
            if isinstance(item, dict) and item.get("url"):
                sample_urls.append(str(item["url"]))
        sample_urls = list(dict.fromkeys(sample_urls))[:8]
        return {
            "task_id": task.task_id,
            "state": task.state,
            "outcome": task.outcome,
            "stop_reason": task.stop_reason,
            "counts": counts,
            "coverage": coverage,
            "content_audit": {
                "products_checked": audit.get("products_checked"),
                "description_gaps": audit.get("description_gaps"),
            },
            "quality_exceptions": quality[:10],
            "quality_exception_count": len(quality),
            "sample_urls": sample_urls,
        }

    def _repair_brief(
        self,
        site: BuildTarget,
        task: BuildTask,
        reason: str,
        runtime_task: dict[str, Any] | None = None,
        *,
        existing_versions: list[str] | None = None,
    ) -> str:
        try:
            payload = yaml.safe_load(
                (self.rules_dir / str(site.rule_path)).read_text(encoding="utf-8")
            )
        except (OSError, yaml.YAMLError):
            payload = {}
        evidence = payload.get("evidence") if isinstance(payload, dict) else {}
        rule_samples = evidence.get("sample_urls") if isinstance(evidence, dict) else []
        runtime = runtime_task or {}
        runtime_samples = runtime.get("sample_urls") if isinstance(runtime, dict) else []
        sample_urls = list(
            dict.fromkeys(
                [
                    *(str(url) for url in (runtime_samples or [])),
                    *(str(url) for url in (rule_samples or [])),
                ]
            )
        )[:8]
        sample_lines = "\n".join(f"- {url}" for url in sample_urls)
        reason_text = reason.strip() or "Host content audit found description or field gaps."
        model_inputs = ", ".join(task.extra.get("model_inputs") or []) or "unknown"
        runtime_lines = _runtime_task_lines(runtime)
        version_text = (
            ", ".join(f"`{version}`" for version in existing_versions or [])
            or "none recorded"
        )
        robots_note = str(task.extra.get("robots_note") or "robots.txt not probed")
        robots_sitemaps = [
            str(url) for url in (task.extra.get("robots_sitemaps") or [])
        ][:20]
        robots_lines = (
            "\n".join(f"- {url}" for url in robots_sitemaps)
            or "- No Sitemap lines found."
        )
        resource_section = self._resource_section(task)
        effective = self._effective_for(site)
        return f"""# Rule repair brief: {site.site_key}

You are repairing an **installed declarative rule**, not building a new site
from scratch. The previous rule is available at
`../input/existing-rule.yaml`; a working copy is already at
`../out/plan/rule.yaml`.

## Target

- Site key: `{site.site_key}`
- Entry URL: `{task.site["entry_urls"][0]}`
- Market / locale: `{effective.market or SITE_DETERMINED_LABEL}` / `{effective.locale or SITE_DETERMINED_LABEL}`
- Model time budget: `{task.limits.get("max_seconds")}` seconds
- Request budget: `{task.limits.get("max_requests")}`
- Model input modalities: `{model_inputs}`
{format_brief_line(self.build_python)}
{self._workspace_tools_line()}
- Previous rule: `{site.rule_id or "?"}@{site.rule_version or "?"}`
- Existing managed versions: {version_text}
- Host validation sample: `{task.limits.get("max_products")}` products
- Repair reason: {reason_text}

## Operator note

{site.note or "No operator note."}

## Current task evidence

{runtime_lines}

{resource_section}

## Scope of this repair

- Keep the existing scope, market, locale, currency and five core fields unless
  the evidence shows a clear bug.
- Keep existing discovery sources only when they already cover the task note
  and the known product count. If the operator note, a sitemap count or the task
  evidence shows coverage is materially incomplete, add or replace discovery
  sources (for example `sitemap` or path pagination). Do not crawl the whole
  catalog during the repair; fix the source and verify a bounded sample.
- Verify discovery with `probe.py sitemap --engine browser` or
  `probe.py fetch --engine browser`; record the expected product count and the
  sources you checked. A discovery change must appear in `change_summary` and
  explain why the old source was insufficient.
- The host validates the repair. A passing repair normally remains a candidate
  for operator activation; legacy activation mode can activate it automatically.
- Inspect 3–5 representative product pages, including at least one page whose
  description is split into a narrative block and a specification/feature list.
- Inventory visible option groups and specification tables with
  `python probe.py attributes --html samples/<page>.html`, then write
  `../out/evidence/attributes.json`; see `AGENTS.md` for the shape. Cover color,
  size, material, certification and other groups the category expects.
- If descriptions are split, use a `compose` fallback to merge the real blocks
  in DOM order and `exclude_selectors` for promo badges. `compose` uses
  `parts:` (a list of `{{type: css_html, selector: ...}}`); `audit` uses
  `blocks:`. Do not confuse the two. Declare every merged block under
  `extract.fields.description_html.audit.blocks`; the host fails validation
  when a present block is missing from the final HTML.
- Keep specification tables in `description_html`; use `css_html` for a real
  `<table>` instead of `css_text`, which flattens rows and columns. `options`/
  `attributes` are only for purchasable options. Drop placeholder prompts such
  as `Select`, `Select First:`, `Please select`, `Choose...`, `value=NULL_` and
  disabled or hidden options; also drop a group when it contains only
  placeholders. `normalize.options.exclude_placeholders` defaults to true; use
  `placeholder_values`/`placeholder_texts` only for site-specific wording.
- For site-specific text cleanup, use `schema_version: "1.4"`, `"1.5"`, `"1.6"`, `"1.7"` or `"1.8"` and
  field or fallback `transforms` (`regex_replace`, `strip_prefix/suffix`,
  `replace_literals`, `reject_if`, `accept_if`, ...). Do not write arbitrary
  code or apply transforms to prices or `options`.
- For listing cards or table rows, use `schema_version: "1.8"` and add `row` to
  a `listing` source: `selector`, optional `id`, and `fields` from `name`,
  `price.amount`, `price.currency`, `primary_image_url`. Link selectors run
  inside each row; row XPath must be relative (start with `.`). Row data only
  fills missing detail-page core fields; the detail page is still fetched.
- For image repairs, try `- preset: product_image` before enumerating common
  meta, `srcset` and gallery selectors; add the site's reliable image container
  only when the preset misses it. Relative image URLs are resolved against the
  page URL or `<base href>`, so do not try to join them manually.
- Bump `rule_version` to a new unique value that is not in the existing managed
  versions list; the host rejects a collision.
- Before returning, collect one visual baseline for a representative product
  page as described in `AGENTS.md`. Write
  `../out/evidence/visual/baseline.json` and `compare.md`; set
  `capture.screenshot` and `capture.product_image` to file names relative to
  that folder. If capture is impossible, set `capture.blocker` and record why.
- Write `../out/evidence/build-notes.md` with what changed and the sample URLs
  you checked.

## Known sample URLs

{sample_lines or "- No sample URLs recorded in the previous run or rule."}

## Output

- `../out/plan/rule.yaml`
- `../out/evidence/build-notes.md`
- `../out/evidence/visual/` — one `baseline.json` and `compare.md`; see
  `AGENTS.md` for the exact `capture.screenshot` / `capture.product_image`
  fields and the `capture.blocker` fallback.
- `samples/` — the final HTML of every product page you inspect.

Before returning, run `python check_rule.py` in `work/` and fix every `ERROR`.

## Host discovery hints

The host already probed `/robots.txt`; result: {robots_note}.

Sitemap URLs from robots.txt:

{robots_lines}

Use these URLs only if relevant to the repair.
"""

    def _repair_run_prompt(self, site: BuildTarget) -> str:
        return self._prompt_text("repair", site.site_key)

    def _rebuild_brief(
        self,
        site: BuildTarget,
        task: BuildTask,
        reason: str,
        runtime_task: dict[str, Any] | None = None,
        *,
        existing_versions: list[str] | None = None,
    ) -> str:
        try:
            payload = yaml.safe_load(
                (self.rules_dir / str(site.rule_path)).read_text(encoding="utf-8")
            )
        except (OSError, yaml.YAMLError):
            payload = {}
        evidence = payload.get("evidence") if isinstance(payload, dict) else {}
        rule_samples = evidence.get("sample_urls") if isinstance(evidence, dict) else []
        runtime = runtime_task or {}
        runtime_samples = runtime.get("sample_urls") if isinstance(runtime, dict) else []
        sample_urls = list(
            dict.fromkeys(
                [
                    *(str(url) for url in (runtime_samples or [])),
                    *(str(url) for url in (rule_samples or [])),
                ]
            )
        )[:8]
        sample_lines = "\n".join(f"- {url}" for url in sample_urls)
        reason_text = reason.strip() or "Operator requested a full rule rewrite."
        model_inputs = ", ".join(task.extra.get("model_inputs") or []) or "unknown"
        runtime_lines = _runtime_task_lines(runtime)
        version_text = (
            ", ".join(f"`{version}`" for version in existing_versions or [])
            or "none recorded"
        )
        robots_note = str(task.extra.get("robots_note") or "robots.txt not probed")
        robots_sitemaps = [
            str(url) for url in (task.extra.get("robots_sitemaps") or [])
        ][:20]
        robots_lines = (
            "\n".join(f"- {url}" for url in robots_sitemaps)
            or "- No Sitemap lines found."
        )
        resource_section = self._resource_section(task)
        effective = self._effective_for(site)
        return f"""# Rule rebuild brief: {site.site_key}

You are rewriting an installed declarative rule from scratch. The previous rule
is available at `../input/existing-rule.yaml` for reference only; there is no
prepopulated `../out/plan/rule.yaml`, so write the new rule yourself.

## Target

- Site key: `{site.site_key}`
- Entry URL: `{task.site["entry_urls"][0]}`
- Market / locale: `{effective.market or SITE_DETERMINED_LABEL}` / `{effective.locale or SITE_DETERMINED_LABEL}`
- Model time budget: `{task.limits.get("max_seconds")}` seconds
- Request budget: `{task.limits.get("max_requests")}`
- Model input modalities: `{model_inputs}`
{format_brief_line(self.build_python)}
{self._workspace_tools_line()}
- Previous rule: `{site.rule_id or "?"}@{site.rule_version or "?"}`
- Existing managed versions: {version_text}
- Host validation sample: `{task.limits.get("max_products")}` products
- Rebuild reason: {reason_text}

## Operator note

{site.note or "No operator note."}

## Current task evidence

{runtime_lines}

{resource_section}

## Scope of this rebuild

- Re-analyze the entry page, discovery sources, scope, field sources and
  selectors. You may change the discovery sources and scope when the old rule
  is structurally wrong.
- If the operator note provides a sitemap URL or a known product count, verify
  it with `probe.py sitemap --engine browser` and add a `sitemap` source; keep a
  listing source as fallback when the sitemap is unavailable at runtime.
- Keep the market, locale and currency unchanged. The host rejects changes.
- Keep the existing `rule_id`; bump `rule_version` to a new unique value that
  is not in the existing managed versions list. The host rejects collisions.
- Do not copy the old selectors blindly. Use the existing rule and task
  evidence to understand what failed, then write a coherent replacement.
- Inspect the entry page and 3–5 representative product pages. Inventory visible
  option groups and specification tables with
  `python probe.py attributes --html samples/<page>.html`, then write
  `../out/evidence/attributes.json`; see `AGENTS.md` for the shape.
  If descriptions are split, use a `compose` fallback to merge the real blocks in DOM order and
  `exclude_selectors` for promo badges. Use `parts:` for compose and `blocks:`
  for audit; declare every merged block under
  `extract.fields.description_html.audit.blocks`.
- Keep specification tables in `description_html`; use `css_html` for a real
  `<table>` instead of `css_text`, which flattens rows and columns. `options`/
  `attributes` are only for purchasable options. Drop placeholder prompts such
  as `Select`, `Select First:`, `Please select`, `Choose...`, `value=NULL_` and
  disabled or hidden options; drop a group when it contains only placeholders.
- For site-specific text cleanup, use `schema_version: "1.4"`, `"1.5"`, `"1.6"`, `"1.7"` or `"1.8"` and
  field or fallback `transforms` (`regex_replace`, `strip_prefix/suffix`,
  `replace_literals`, `reject_if`, `accept_if`, ...). Do not write arbitrary
  code or apply transforms to prices or `options`.
- If the page embeds product JSON in a `<script>` node (for example
  `__NEXT_DATA__` or `application/json`), use `embedded_json` with
  `schema_version: "1.7"` or `"1.8"`: set `selector` to the script node,
  optional `index` among multiple matches, and dotted `path`. Only strict JSON
  is parsed; `window.X = {...}` assignments are not. `price.amount` can use
  `take: min_positive`; `price.currency` should come from the same JSON object
  or `site.currency`. Payloads over 1 MiB are rejected.
- For listing cards or table rows, use `schema_version: "1.8"` and add `row` to
  a `listing` source: `selector`, optional `id`, and `fields` from `name`,
  `price.amount`, `price.currency`, `primary_image_url`. Link selectors run
  inside each row; row XPath must be relative (start with `.`). Row fields
  support only `css_*`, `xpath_*`, `constant` and `price_pair` (no presets).
  Row candidates fill missing detail-page core fields only after the detail page
  is fetched.
- For images, try `- preset: product_image` before enumerating meta, `srcset`
  and gallery selectors. Relative image URLs are resolved by the host.
- Validation is candidate smoke plus content audit. Cross-version regression is
  not required for this slice because discovery and scope may change; record
  that reason in the rule evidence. The candidate still requires operator
  activation.
- Before returning, collect one visual baseline for a representative product
  page as described in `AGENTS.md`. Write
  `../out/evidence/visual/baseline.json` and `compare.md`; set
  `capture.screenshot` and `capture.product_image` to file names relative to
  that folder. If capture is impossible, set `capture.blocker` and record why.
- Write `../out/evidence/build-notes.md` with what changed and the sample URLs
  you checked.

## Known sample URLs

{sample_lines or "- No sample URLs recorded in the previous run or rule."}

## Output

- `../out/plan/rule.yaml`
- `../out/evidence/build-notes.md`
- `../out/evidence/visual/` — one `baseline.json` and `compare.md`; see
  `AGENTS.md` for the exact `capture.screenshot` / `capture.product_image`
  fields and the `capture.blocker` fallback.
- `samples/` — the final HTML of every product page you inspect.
- `../out/plan/change-summary.json`

Before returning, run `python check_rule.py` in `work/` and fix every `ERROR`.

## Host discovery hints

The host already probed `/robots.txt`; result: {robots_note}.

Sitemap URLs from robots.txt:

{robots_lines}

Use these URLs only if relevant to the rebuild.
"""

    def _rebuild_run_prompt(self, site: BuildTarget) -> str:
        return self._prompt_text("rebuild", site.site_key)

    def _agent_rules(self, task: BuildTask | None = None) -> str:
        rules = """# Build agent operating rules

Read first, in this order:

1. the brief named in the prompt (`../input/build-brief.md`,
   `../input/repair-brief.md` or `../input/rebuild-brief.md`);
2. `../input/reference-rule.yaml` or `../input/existing-rule.yaml`;
3. `../input/build-task.json` when present (machine-readable target and budget);
4. `../input/engine-capabilities.md` when present. Record its `version` in
   `../out/evidence/build-notes.md` before planning discovery. It is a summary,
   not a substitute for the brief or the rule contract.

## 语言

- 所有给操作员看的自然语言内容使用简体中文：思考摘要、工具之间的进度说明、
  最终回复、`build-notes.md`、`compare.md`，以及 `change-summary` 中供人阅读的说明。
- 代码、路径、命令、YAML 键、选择器、URL、商品名和站点原文保持原样；
  不要翻译规则键、字段名或证据值。需要引用原文时，保留原文并用中文解释。
- 即使输入指令、简报或工具输出是英文，也用中文回复；不要因为工具输出是英文
  就切回英文。

## Source of truth and precedence

- Engine capability facts: `../input/engine-capabilities.md`.
- Task-specific scope, market, samples and overrides: the brief named in the prompt.
- Workspace, permissions and output rules: this file.
- Generic scraping methods: the loaded skills.

If a generic skill conflicts with this file or the brief, follow this file and
the brief, and record the conflict in `build-notes.md`. If the brief and the
capability card disagree about whether the engine supports a capability, do not
guess: verify with a bounded sample and record the conflict. The card describes
current support; the brief may narrow the task scope but must not silently
expand engine capabilities.

## Budget checkpoints

- By 50% of the wall-clock budget, write a minimal valid rule and run
  `python check_rule.py`. If that is not possible, stop discovery and write
  the smallest rule that covers the confirmed samples.
- By 70%, stop discovery and probing; only fix the rule and collect required
  evidence.
- Leave at least 120 seconds for the self-check and `build-notes.md`.
- At 90%, if `check_rule.py` still reports `ERROR`, stop adding scope and fix
  those errors. Do not trade a working candidate for a larger unfinished one.

## Self-check (required)

- `check_rule.py` is the host's static checker. It runs the same manifest
  loader, selector preflight and description audit as host validation. It
  reads only workspace files and makes no network request.
- Save the final HTML of every product page you inspect (static bytes, or the
  rendered page after a challenge) as `samples/<slug>.html`. Add
  `<slug>.url` with the page URL only when the HTML has no canonical link.
  The checker audits `samples/` against `audit.blocks`.
- Work from saved pages: one entry page, one listing page and one product page
  are enough for the first candidate. Reuse them; do not write a new probe
  script for each selector question. Put selectors in `rule.yaml` and let
  `check_rule.py` drive any additional inspection.
- After writing `../out/plan/rule.yaml` and after every rule edit, run
  `python check_rule.py` from `work/`. Fix every `ERROR` line and run it
  again.
- Run it again as the last action before you answer. Do not return while it
  reports `ERROR`: the host rejects the same rule and the build loses its one
  repair round.

## Workspace tools

- `probe.py` is host-provided. Run `python probe.py --help` for the full
  argument list.
- Common calls:

  ```text
  python probe.py fetch --url <url> --out samples/<slug>.html
  python probe.py fetch --engine browser --url <url> --wait-selector "h1" --out samples/<slug>.html
  python probe.py sitemap --url <sitemap-url> --limit 5
  python probe.py sitemap --url <sitemap-url> --engine browser --limit 5
  python probe.py sitemap --url <sitemap-url> --pattern "/de/" --pattern "[?&]lang=de"
  python probe.py sitemap --url <sitemap-url> --engine stealth --warm-url <entry-url> --profile-dir work/stealth-profile
  python probe.py sources --html samples/<slug>.html --url <page-url>
  python probe.py sources --html samples/<slug>.html --probe --max-probes 3 --proxy <proxy> --out ../out/evidence/sources.json
  python probe.py inspect --html samples/<slug>.html --selector "h1.product_name"
  python probe.py capture --url <product-url> --wait-selector "h1.product_name" --image-url <image-url> --image-timeout-ms 30000
  ```

- `fetch --engine browser` saves the rendered DOM through Chromium; use it when
  a static request returns a WAF 403/429 but the page opens in a browser. Pass
  the recorded `--proxy`, the task `--locale`, and a page-level
  `--wait-selector` when the content is client-rendered. Do not write a separate
  Playwright fetch script for this.
- `sitemap --engine browser` reads the XML through a browser-context request
  after the same proxy/locale setup; use it when static sitemap requests are
  blocked but the browser can reach the document. `--engine stealth` remains
  for challenge pages.
- `sitemap` reports gzip／plain form, urlset／index counts, bounded samples and
  URL language-prefix counts; `--pattern` matches the full loc URL, including
  query parameters. Use it before writing a sitemap parser or deciding
  `sitemap_patterns`／`scope` regexes.
- When saved HTML looks like an app shell, fields or links are missing, or a
  browser render looks expensive, run `probe.py sources --html samples/<slug>.html`
  before switching engines. It reports JSON-LD, strict embedded JSON candidates,
  inline endpoint/form hints, a possible client-rendered shell and a routing
  conclusion (`use_existing_source`, `use_browser`, `use_adapter`, `stop`, or
  `probe_needed` for unverified public GET candidates).
- Add `--probe --max-probes 3` (and the recorded `--proxy`) to perform bounded
  one-shot public GET checks on eligible candidates; it uses the runtime static
  session family, sends no cookies or custom auth headers, and never sends POST
  or GraphQL. It is evidence only: do not auto-convert hints into `public_json`
  or `embedded_json` rules without checking items paths, URL fields/templates,
  scope, market and pagination; never replay private APIs or derive signatures.
- For a Cloudflare-style challenge, add `--engine stealth` and pass the entry
  page as `--warm-url`; the probe walks that page first, then reads the sitemap
  through the same browser context. Keep `--profile-dir work/stealth-profile`
  for reuse across probes. The profile is not a credential store; do not copy
  cookies or credentials into the workspace.
- If the stealth probe still loops on Turnstile but the site opens in the
  operator's system Edge/Chrome, stop retrying early-attach engines. Use the
  `resilient-browser-fetch` skill with `--engine chrome-late --browser-brand edge`
  (or the brand that works) to read the sitemap, or record the challenge as a
  build-time gap.
- `capture` writes `product-viewport.png`, the product image and
  `capture.json` under `../out/evidence/visual/`; still write `baseline.json`
  and `compare.md` from the captured values.
- Pass `--locale` for a non-default market (for example `fr-FR`) so the
  rendered page matches the task language.
- Do not write a new fetch, sitemap, sources, inspect, attributes or capture
  script for each selector, sitemap, endpoint or screenshot question. Only
  write a one-off script when the helper lacks a required capability, and
  record that gap in `build-notes.md`.

## Local files, network and tools

- Read local files from `../input`, `../out`, `work/`, the host skills
  directories and the proxy registry named in the brief. Do not read project
  site records, other repositories, other user directories, prior run output or
  credentials.
- Write only inside the workspace. Do not install packages. Do not edit the
  proxy registry.
- Host skills are available read-only. Before planning discovery, load
  `product-crawl-workflow`; before any challenge probe, load
  `resilient-browser-fetch`. Use the brief's entry, scope, allowed evidence and
  sample budget in place of generic skill defaults.
  Read their references or scripts as needed, but do not write into the skills
  directories. Other installed skills (`browser-automation`, `network-access`,
  `htmlmini`, `scrapling-official`, ...) are available when relevant. For
  Scrapling API or version questions, load `scrapling-official`; it describes
  the framework, not a promise that this runtime supports the same features.
- Use `resource-inventory` and `network-access` to inspect local runtimes,
  browsers, the proxy registry and running mihomo/Clash instances. A missing
  registry does not mean direct is required: run
  `inspect_mihomo.py --list-instances` and inspect a loopback listener before
  choosing direct. Proxy probes are discovery only: at most 3 candidates and
  5 seconds total, counted against the brief's budget.
- Before the first target request, choose one egress and write
  `../out/plan/egress.json`:
  `{"mode": "proxy", "proxy": "http://127.0.0.1:17211", "name": "...",
  "reason": "...", "evidence": {...}}` or `{"mode": "direct", "reason": "..."}`.
  If the registry is absent, a loopback listener from a running instance is a
  valid choice; record its listener/group name and verify the actual exit with
  one target request. Use that egress for all target requests and
  price/currency checks. The host validates and collects through the same
  egress. Do not switch silently; if you change it, rewrite the file and
  explain why.
- Only a registry-listed proxy or a loopback proxy can be bound by the host.
  Do not route build traffic through an arbitrary remote proxy. Keep usernames
  and passwords out of the rule, `egress.json` and logs; use the local listener
  URL without credentials. `browse` uses the operator's browser and may not
  follow the build egress; use static requests with the chosen egress for price
  and currency checks.
- In `../out/evidence/build-notes.md`, state which skills you loaded and which
  discovery, field and challenge rules you applied.
- The `browse` and `htmlmini` MCP tools are available. Other MCP servers are
  disabled.
- Fetch target content only from the allowed origin and paths. Network and
  search tools may use their service endpoints within the request budget.
- The terminal workspace is headless. A visible browser window may be allowed by
  the brief when operator-assisted build is enabled; that permission applies to
  the browser window only and does not make the terminal interactive. If a
  global instruction asks for interactive confirmation or host file access
  outside the skills and workspace roots, follow this file and the brief instead.

## Site access and robots

- The host probes `<entry origin>/robots.txt` before the build and passes only
  its `Sitemap:` URLs in the brief. Do not fetch, print or read robots.txt
  yourself.
- Do not analyze `Disallow`, `Allow`, `Crawl-delay`, user-agent groups or any
  other robots content. robots.txt is not a stop signal and must not be used to
  exclude paths or change the request rate.
- Use the brief's Sitemap URLs when they help discovery; otherwise discover
  from the entry page.
- Use the recorded exit for target requests, host validation and collection.
  Keep proxy settings out of the candidate rule.
  On 429, honor Retry-After within budget and reduce pressure. If access stays
  limited and another registry-listed or loopback exit is available, record the
  switch and its actual exit; otherwise report it so the operator can retry.
  401/403 or challenge pages are not solved by switching exits; do not use 429
  as a reason to bypass them.
- Do not use archive.org, caches, search snippets, or a different origin as a
  substitute for the live target.
- Logins, payments and personal-data submission are outside this build unless
  the operator explicitly includes them.
- Stay within the brief's request and time budget; do not crawl the whole site.
- Scope page waits to the URL type that uses them. A product-only
  `wait_selector` belongs under `fetch.per_url_type.product.wait_selector`; a
  global `fetch.browser.wait_selector` also runs on entry and listing pages and
  can exhaust the validation budget. For a challenge site, set
  `fetch.timeout_ms` and `browser.challenge_wait_ms` above the measured cold
  start instead of copying the defaults.

## Visual evidence

- When the brief asks for visual evidence, pick one representative product
  page. Capture a viewport screenshot that shows the name, price, currency and
  main image. Save one product image locally; prefer the original image bytes,
  and use the same browser or stealth session that passed any challenge. If the
  image request is blocked, capture the rendered image element and record
  `product_image_capture: rendered`.
- Write `../out/evidence/visual/baseline.json` and
  `../out/evidence/visual/compare.md`. Use this exact shape; the host reads
  `capture.screenshot` and `capture.product_image` as file names relative to
  `out/evidence/visual/`:

  ```json
  {
    "schema_version": "1.0",
    "product_url": "https://example.com/product/example/",
    "viewport": { "width": 1704, "height": 903 },
    "capture": {
      "screenshot": "product-viewport.png",
      "product_image": "product-image.webp",
      "product_image_source_url": "https://example.com/image.webp",
      "product_image_capture": "original"
    },
    "expected": {
      "name": "Example Product",
      "price_amount": 49.95,
      "price_currency": "EUR",
      "primary_image_url": "https://example.com/image.webp",
      "description_contains": ["key fragment"]
    },
    "review": { "status": "pending_manual" }
  }
  ```

  Do not write an absolute path, a `..` segment, or a path such as
  `out/evidence/visual/product-viewport.png`; the two capture values are file
  names in that folder.
- Keep the expected name, price, currency, image URL, description fragment and
  source URL in `expected`. Compare them with the extracted fields in
  `compare.md`, including source URL. Flag wrong products or images, repeated
  names or images, and material price or currency mismatches.
- If a screenshot tool only writes inside its own file root, save there and
  copy the file into `../out/evidence/visual/` with the shell; do not leave
  evidence only in a temporary directory.
- If the model cannot inspect images, set `review.status` to `pending_manual`;
  never write that visual review passed.
- Visual evidence is a soft requirement in this pilot. If it is genuinely
  unavailable, keep `baseline.json` and set `capture.blocker` to a short
  reason, for example `"capture": {"blocker": "product page returned 403"}`.
  Also record the attempted URL, blocker and missing files in
  `build-notes.md`; do not silently omit it.

## Outputs

Write only the files named in the brief. The rule must remain a declarative
candidate; the host validates and installs it.
"""
        rules = rules.replace(
            "- If the model cannot inspect images, set `review.status` to "
            "`pending_manual`;\n  never write that visual review passed.",
            "- Follow the model modality instruction above; never write a visual "
            "review as passed when the images were not inspected.",
            1,
        )
        if task is not None:
            rules = rules.replace(
                "## Visual evidence",
                self._attribute_rules(task) + "## Visual evidence",
                1,
            )
            rules = rules.replace(
                "## Visual evidence",
                self._vision_rules(task) + "## Visual evidence",
                1,
            )
        runtime_rules = format_agent_rules(self.build_python)
        return rules.replace(
            "## Source of truth and precedence",
            runtime_rules + "\n## Source of truth and precedence",
            1,
        )

    def _attribute_rules(self, task: BuildTask) -> str:
        category = str(task.extra.get("category") or "").strip()
        profile = _attribute_profile(category)
        expected = ", ".join(f"`{name}`" for name in profile["expected"])
        expected_json = json.dumps(profile["expected"], ensure_ascii=False)
        return f"""## Attribute audit

- Before writing or repairing the rule, inventory visible attribute-like
  groups and specification tables. Run
  `python probe.py attributes --html samples/<page>.html` on a representative
  product page. It reports select/radio/swatch groups, tables and key/value
  blocks; it is a probe, not the final classification.
- Classify every reported group as one of: `option` (purchasable choice),
  `product_spec` (one product-level value), `variant_spec` (per-variant table),
  or `excluded` (promo, recommendation, quantity, filter). Do not silently
  ignore a group.
- Write `../out/evidence/attributes.json` with the groups you checked. Keep
  values short and include the selector and a one-line reason:

  ```json
  {{
    "schema_version": "1.0",
    "sample_url": "https://example.com/product",
    "category_profile": {{"key": "{profile['key']}", "expected": {expected_json}}},
    "groups": [
      {{
        "label": "Talla",
        "kind": "option",
        "selector": ".pi_size_selector [role=radio]",
        "values": ["XS-S", "S-M", "L-XL"],
        "extracted_values": ["XS-S", "S-M", "L-XL"],
        "status": "complete",
        "note": "radio group in the buy box"
      }}
    ],
    "summary": {{"option_groups": 1, "option_values": 3}}
  }}
  ```

- `extract.fields.options` is only for purchasable configuration values.
  `attributes` in the export remains that same option set; specification
  values do not belong there. If the page exposes color, size, material, finish
  or another configuration group, declare it even when it is rendered as
  swatches or radio cards instead of a native select.
- If a specification block is a real table (`<table>`), extract it as
  `css_html` and keep the table. Do not use `css_text` for a table; that
  flattens rows and columns into one string. If the table is variant-level
  rather than product-level, record it as `variant_spec` and explain the
  choice.
- Category hint: `{category or "unknown"}`. Expected groups for this category:
  {expected}. Mark each one `complete`, `missing` or `not_applicable` with a
  short note; use the page evidence, not a generic assumption.
- Run `python check_rule.py` after writing the audit. Missing or partial
  attribute evidence is a warning in this pilot, not a silent pass.

"""

    def _vision_rules(self, task: BuildTask) -> str:
        inputs = list(task.extra.get("model_inputs") or [])
        support = str(task.extra.get("model_vision_supported") or "unknown")
        if support == "supported":
            instruction = (
                "This build model accepts image input "
                f"({', '.join(inputs)}). Open "
                "`../out/evidence/visual/product-viewport.png` and "
                "`../out/evidence/visual/product-image.webp` with the read tool "
                "and inspect them directly. In `baseline.json` set "
                "`review.status` to `completed`, `review.vision_supported` to "
                "`true`, and add a short `review.notes` describing what you saw. "
                "If the read tool cannot return the image, set `pending_manual`, "
                "`vision_supported` to `false`, and record the tool result."
            )
        elif support == "unsupported":
            instruction = (
                "This build model accepts text input only. Set `review.status` "
                "to `pending_manual` and `review.vision_supported` to `false`; "
                "never claim that you inspected the images."
            )
        else:
            instruction = (
                "The host could not determine whether this model accepts image "
                "input. Try opening the screenshot with the read tool. If the "
                "tool returns an image that you can inspect, set `review.status` "
                "to `completed` and `review.vision_supported` to `true`; if not, "
                "set `pending_manual`, `vision_supported` to `false`, and record "
                "the tool result."
            )
        return f"""## Model modality

- {instruction}
- Visual review is evidence, not a substitute for structured extraction.

"""

    @staticmethod
    def _workspace_tools_line() -> str:
        return (
            "- Workspace tools: run `python probe.py --help`; prefer `fetch` "
            "(add `--engine browser` for rendered HTML), `sitemap` "
            "(`--engine browser` or `--engine stealth`), `sources`, `inspect` and "
            "`capture` over new one-off scripts. Keep image downloads bounded "
            "with `--image-timeout-ms`.\n"
        )

    def _resource_section(self, task: BuildTask) -> str:
        resources = task.extra.get("resources")
        resources = resources if isinstance(resources, dict) else {}
        registry = str(resources.get("proxy_registry") or self.proxy_registry)
        exists = "yes" if resources.get("proxy_registry_exists") else "no"
        headful = (
            "allowed for this build; a visible window may open and the operator "
            "may complete a challenge"
            if task.extra.get("build_assist")
            else "disabled; do not use --headful and keep fetch.browser.headless: true"
        )
        return f"""## Local resources and egress

- Recorded egress: `{task.extra.get("proxy") or "direct"}`
- Proxy registry: `{registry}` (read-only; exists: {exists})
- Headful browser: {headful}.
- You may run `resource-inventory` for local runtimes, browsers and proxy
  availability. Choose one egress before the first target request and write
  `../out/plan/egress.json`; the host validates and collects through the same
  egress. Probe at most 3 candidates / 5 seconds. See `AGENTS.md` for the
  protocol and allowed proxies.
"""

    def _brief(self, site: BuildTarget, task: BuildTask) -> str:
        entry = task.site["entry_urls"][0]
        origin = task.site["allowed_origins"][0]
        effective = self._effective_for(site)
        catalog_scope = str(task.extra.get("catalog_scope") or "sample").strip().lower()
        catalog_products = int(
            task.extra.get("catalog_products") or task.limits.get("max_products") or 1
        )
        build_assist = bool(task.extra.get("build_assist"))
        assist_section = (
            "## Operator-assisted build\n\n"
            "- The operator enabled visible browser assistance for this build.\n"
            "- A visible browser window may open on the host; the operator may complete a challenge.\n"
            "- The terminal workspace is still headless; this permission only allows the browser window.\n"
            "- Use `--headful` only for a bounded challenge probe, not as the default.\n"
            "- Keep waits bounded and do not assume the operator sees every window.\n"
            "- After the probe, keep the rule's headless value as the site default.\n"
            "- Set `fetch.browser.headless: false` only when the site genuinely "
            "requires a visible browser; the task permission controls the effective "
            "runtime mode and blocks headful when it is disabled. Record the reason "
            "in build-notes and do not claim unattended support.\n\n"
            if build_assist
            else (
                "## Headful browser disabled\n\n"
                "- The task did not allow visible browser assistance for this build.\n"
                "- Do not use `--headful` and do not set `fetch.browser.headless: false`.\n"
                "- Keep the production rule headless. If the site only works with a "
                "visible browser, record ACCESS and stop; do not declare a headful rule.\n\n"
            )
        )
        if catalog_scope == "catalog":
            catalog_lines = (
                f"- Catalog scope: the submitted entry `{task.site['entry_urls'][0]}`\n"
                "- Plan discovery for the requested range. The host only tests a small sample.\n"
            )
            discovery_instruction = (
                "Fetch the submitted URL first and classify it using that response. "
                "If it is an individual product, inspect that one product only. "
                "Set scope.max_products to 1, discovery.strategies to [entry_links], "
                "and discovery.entry_url to the exact submitted URL. Match its path in "
                "product_url_patterns. Omit discovery.sources and product_source. "
                "Ignore related and recommended products. Set evidence.sample_urls to "
                "just the submitted URL. The host fetches it directly. "
                "Skip catalog discovery and sitemap requests. "
                "For a homepage identify its catalog routes. For a listing start at "
                "the exact submitted URL and preserve its filters. Use one listing "
                "source with that exact URL. When the page exposes a next link, use "
                "`advance: {type: next_link, selector: 'link[rel=next]'}` with the "
                "observed selector, even if the href uses a page number. The missing "
                "next link signals the last page. Use `advance: {type: page_param, "
                "param: page}` for numbered paging without a next link. Inspect one "
                "next page to confirm it yields new products. Do not enumerate "
                "pages as separate sources. Use HTML index "
                "or load-more only when the site uses that structure. "
                "A single-page listing is valid when "
                "it really ends there. Do not limit the rule to the products sampled "
                "during validation or invent a minimum catalog size."
            )
        elif catalog_scope == "full":
            catalog_lines = (
                f"- Catalog scope: **full site** (target at least {catalog_products} products)\n"
                "- The rule's `scope.max_products` must be at least the catalog target; "
                "the host validates only a small sample.\n"
            )
            discovery_instruction = (
                "This build targets the **full catalog**, not a single entry-page sample. "
                "Use the operator note first: if it provides a sitemap URL or a known "
                "product count, verify it with `probe.py sitemap --engine browser` and "
                "add a `discovery.sources` entry of type `sitemap`. Inspect the homepage "
                "navigation and, when available, the site map page (for PrestaShop, "
                "`/plan-site`). Enumerate the top-level product categories, then use "
                "`discovery.sources` entries of type `listing` with "
                "`product_link_selector` and `advance: {type: page_param, param: \"p\"}` "
                "(or `next_link` when the category exposes rel=next). When "
                "`discovery.sources` is present, `discovery.strategies` must be "
                "`['entry_links']` (schema constraint), even though the actual sources "
                "are listings. Leave `max_pages` unset so formal runs follow the "
                "site's natural end; only set it when the pager has a hard end that "
                "next links cannot express. Deduplicate product URLs by "
                "canonical URL. You do not need to fetch every product page during the "
                "build: inspect at least one product page per distinct "
                "template/category and put 3+ representative product URLs in "
                "`evidence.sample_urls` so the host can archive them.\n"
            )
        elif catalog_scope == "target":
            catalog_lines = (
                f"- Catalog scope: **bounded target** (at least {catalog_products} products)\n"
                "- The rule's `scope.max_products` and discovery sources must cover at "
                "least the target; the host validates only a sample.\n"
            )
            discovery_instruction = (
                "This build targets a **bounded catalog** of at least "
                f"{catalog_products} products, not just the entry-page sample. Use the "
                "entry page first. If it exposes fewer product links than the target, "
                "inspect one category or sitemap and use `listing`, `html_index` or "
                "`sitemap` so discovery can cover the target. On Shopify, "
                "`product_source: shopify_json` can cover the target from "
                "`/products.json`. Do not crawl the whole site. Set "
                "`scope.max_products` to at least the target and put 3+ representative "
                "product URLs in `evidence.sample_urls`.\n"
            )
        else:
            catalog_lines = "- Catalog scope: bounded entry sample.\n"
            discovery_instruction = (
                "Use the entry page first. If it has product links, a bounded "
                "`entry_links` sample is enough; do not crawl the whole site. If it has "
                "no product links, inspect one category or sitemap and use `listing`, "
                "`html_index` or `sitemap`.\n"
            )
        catalog_lines += (
            "- Entry coverage: if a directory/homepage needs multiple discovery sources, "
            "include the exact entry URL as the first listing source and keep every "
            "source under that path; a source outside the entry or a `sitemap` source "
            "fails the host's exact-entry check. A single `entry_links` sample needs no "
            "`discovery.sources`.\n"
            f"- Host validation budget: up to {task.limits.get('max_products')} products, "
            f"{self.validation_seconds}s; browser rules get at least "
            f"{self.browser_validation_seconds}s.\n"
        )
        headful_flag = " --headful" if build_assist else ""
        assist_note = (
            "The operator enabled visible browser assistance for this build. "
            "Keep the visible window open and give the operator a bounded chance "
            "to complete a challenge. This permission is stored on the task and "
            "also controls the production run; the rule's headless value remains "
            "the site default.\n\n"
            if build_assist
            else (
                "Headful browser assistance is disabled for this task. Do not use "
                "`--headful`; if only a visible browser works, record ACCESS and stop.\n\n"
            )
        )
        stealth_instruction = (
            "If static and Patchright samples both hit a Cloudflare-style challenge, "
            "probe one product page with the `resilient-browser-fetch` skill and the "
            f"build Python `{self.build_python.path}`:\n\n"
            "```text\n"
            f'"{self.build_python.path}" "<resilient-browser-fetch>/scripts/resilient_fetch.py" '
            "--url <product-url> --engine scrapling"
            f"{headful_flag} "
            "--profile-dir work/stealth-profile --timeout-ms 300000 "
            "--challenge-wait-ms 180000 --out ../out/evidence/stealth-sample.html "
            "--expect-text <product-title-or-price>\n"
            "```\n\n"
            "Replace `<resilient-browser-fetch>` with the installed skill directory. "
            "Pass the same proxy and reuse `work/stealth-profile` for the next "
            "sample. If the sitemap is an index, select product children with "
            "`sitemap_patterns` (for example `/sitemaps/products/`); the host "
            "handles `.xml.gz`. Use `python probe.py sitemap --url <sitemap-url>` "
            "to inspect index／urlset counts, language prefixes and full-URL "
            "pattern matches before choosing filters. For a challenge site, add "
            "`--engine stealth --warm-url <entry-url> --profile-dir work/stealth-profile` "
            "so the probe passes the entry page first. If that still loops but the "
            "site opens in the operator's system Edge/Chrome, use the "
            "`resilient-browser-fetch` skill with `--engine chrome-late --browser-brand edge` "
            "instead of retrying early-attach engines. If the "
            "stealth sample returns the real product title and price, "
            "set `fetch.default_engine: stealth`, `fetch.timeout_ms: 240000`, "
            "`fetch.browser.challenge_wait_ms: 180000` and a stable "
            "`fetch.browser.wait_selector`. The host validation uses the same stealth "
            "engine. If the stealth sample still shows "
            "a challenge, record `ACCESS` and stop; do not declare a browser rule "
            "from a challenge page.\n\n"
            "Keep the entry page or a listing source first in `discovery.sources`; "
            "put a sitemap after it. A sitemap-only source makes the first request "
            "a document and pays the full challenge cold start on it, which can "
            "exhaust the host validation budget. Example:\n\n"
            "```yaml\n"
            "discovery:\n"
            "  strategies: [\"entry_links\"]\n"
            "  sources:\n"
            "    - type: listing\n"
            "      url: <entry-url>\n"
            "      product_link_selector: 'a[href*=\"/product/\"]'\n"
            "    - type: sitemap\n"
            "      urls: [<product-sitemap-url>]\n"
            "```\n"
            + assist_note
        )
        robots_note = str(task.extra.get("robots_note") or "robots.txt not probed")
        expected_currency = effective.currency or ""
        expected_currency_line = (
            f"- Expected currency for market `{effective.market}`: `{expected_currency}` "
            "(verify on a static product page; the host rejects a mismatch)\n"
            if expected_currency
            else "- Expected currency: determine it from the site's static product page.\n"
        )
        robots_sitemaps = [
            str(url) for url in (task.extra.get("robots_sitemaps") or [])
        ][:20]
        robots_lines = (
            "\n".join(f"- {url}" for url in robots_sitemaps)
            or "- No Sitemap lines found."
        )
        product_source_currency = expected_currency or "<verified ISO currency>"
        resource_section = self._resource_section(task)
        model_inputs = ", ".join(task.extra.get("model_inputs") or []) or "unknown"
        task_rule_id = str(task.extra.get("task_rule_id") or "").strip()
        rule_id_line = (
            f"- `rule_id`: must be `{task_rule_id}` for this task; do not invent "
            "another id.\n"
            if task_rule_id
            else f"- `rule_id`: lowercase letters, digits and hyphens, e.g. `{site.site_key.replace('.', '-')}-build`.\n"
        )
        return f"""# Build brief: {site.site_key}

Write a **declarative** candidate rule for this public e-commerce target.
The host validates and installs the rule. A passing initial build is activated
by the host and can automatically queue collection for the site.

## Target

- Site key: `{site.site_key}`
- Entry URL: `{entry}`
- Allowed origin: `{origin}`
- Task market: `{effective.market or SITE_DETERMINED_LABEL}`
- Task language: `{effective.locale or SITE_DETERMINED_LABEL}`
{expected_currency_line}- Stock／availability is not a required business field for this build;
  do not spend budget verifying it or reject a product only because it is out
  of stock. Price and currency must match; minor price differences between
  requests are acceptable.
{catalog_lines}
## Operator note

{site.note or "No operator note."}

- Model time budget: `{task.limits.get("max_seconds")}` seconds
- Request budget: `{task.limits.get("max_requests")}`
- Model input modalities: `{model_inputs}`
{format_brief_line(self.build_python)}
{self._workspace_tools_line()}
Budget: follow the budget checkpoints in `AGENTS.md`; the host runs its own
bounded validation. Write the minimal valid rule first, then improve it only
while the self-check remains green.

Reuse the first successful static response for field, selector and currency
checks. Start with the reference manifest. Read schema or skill sections only
when a field or access problem calls for them. Once the core fields are proven,
write the candidate and notes, collect one set of visual evidence, and return.
The host runs the validation; do not run a second catalog or repeat checks
that the recorded sample already answers. Prefer one saved entry/listing/product
set and at most two small local probe scripts; put selectors in `rule.yaml` and
use `check_rule.py` instead of writing a new script for each selector question.
{discovery_instruction}
{resource_section}
{assist_section}
## Required output

Write these files from the workspace (`work/` is your current directory):

- `../out/plan/rule.yaml` — the complete rule manifest.
- `../out/evidence/build-notes.md` — what you inspected, sample URLs, selectors,
  limitations and anything you could not verify.
- `../out/evidence/visual/` — follow the visual evidence instructions in
  `AGENTS.md`; `baseline.json` must set `capture.screenshot` and
  `capture.product_image` to file names relative to that folder. If capture is
  impossible, set `capture.blocker` to the reason.
- `samples/` — the final HTML of every product page you inspect, up to the host
  sample budget, named `<slug>.html`. The self-check audits these pages against
  `audit.blocks`.

Before you answer, run `python check_rule.py` from `work/` and fix every
`ERROR`. The host validates the same rule, so an `ERROR` means the build will
fail and lose its repair round.

## Host discovery hints

The host already probed `/robots.txt`; result: {robots_note}.

Sitemap URLs from robots.txt:

{robots_lines}

A generic reference rule is at `../input/reference-rule.yaml`; adapt it, do not
copy its site or selectors blindly.

## Rule contract (schema_version 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.7 or 1.8)

Required top-level keys: `schema_version`, `rule_id`, `rule_version`, `kind`,
`site`, `scope`, `capabilities`, `discovery`, `fetch`, `extract`, `normalize`,
`validate`, `output`.

- `kind: declarative`; `status: candidate`.
{rule_id_line}- `rule_version`: `YYYY.MM.DD-1`.
- `site`: `name`, `entry_urls`, `allowed_origins`, `allowed_path_prefixes`,
  `market`, `locale`, `currency`. Determine the currency from the site; it must
  be a 3-letter code. Use `{effective.market or "the site market"}` as the market
  hint and `{effective.locale or "the page language"}` as the locale hint.
- `scope`: `include`, `exclude` (Python regex on URL path/full URL),
  `max_products`, `max_seconds`, `notes`. `scope.max_products`/`max_seconds`
  declare the build's coverage target; they are not production runtime caps.
- `capabilities`: `discovery: true`, `product: true`.
- `discovery`: prefer `strategies: ["entry_links"]` with `link_selector`,
  `product_url_patterns` and `url_identity: canonical`. `discovery.strategies`
  only accepts `entry_links`; use `discovery.sources` for other source types.
  A `listing` source needs `url` and `product_link_selector`. Formal runs are
  unlimited by default and ignore rule-level `advance.max_pages`,
  `discovery.limits.max_navigation` and `max_sitemaps`; those only bound trial
  runs. Omit `max_pages` unless the site has a hard pagination end. A sitemap
  source uses `urls` (list), not `strategies`:

  ```yaml
  discovery:
    sources:
      - type: sitemap
        urls:
          - https://www.example.com/sitemap.xml
    product_url_patterns:
      - ^/products/
  ```

- Selector values are CSS strings by default. When CSS cannot express the DOM
  (mixed node types, text matching, ancestor/following-sibling axes, or a
  breadcrumb that needs XPath), use `{{xpath: "..."}}` and set
  `schema_version: "1.6"`, `"1.7"` or `"1.8"`. Every selector key accepts the same value:
  `link_selector`, `product_link_selector`, `next_link.selector`,
  `button_selector`, `container`, `item_selector`, `group_selector`,
  `label_selector`, `option_selector`, `radio_selector`, `selector` and
  `exclude_selectors`. Prefer CSS; do not use absolute XPath from browser
  DevTools.

  ```yaml
  discovery:
    link_selector:
      xpath: "//a[contains(@class, 'product-card')]"
  ```

- `product_source` (optional, Shopify only, requires `schema_version: "1.3"`, `"1.4"`, `"1.5"`, `"1.6"`, `"1.7"` or `"1.8"`):
  for a whole-shop catalog, prefer the public `/products.json` when a sample
  confirms the market, price, and fields. Keep `discovery` as the fallback.
  An explicit category or filtered entry uses discovery scoped to that entry.
  Example:

  ```yaml
  product_source:
    type: shopify_json
    url: https://www.example.com/products.json
    product_url_template: https://www.example.com/products/{{handle}}
    page_size: 250
    max_pages: 1
    currency: {product_source_currency}
    description:
      min_chars: 200
      fallback_concurrency: 1
    variants:
      price: min_positive
  ```

  `page_size` is capped at 250. `variants.price` accepts `min_positive`,
  `first` or `product_price`. `description.fallback_concurrency` is 1 or 2.
   Short descriptions use the HTML fallback. `currency` must equal `site.currency`. If `/products.json` returns 401/403,
  429, a challenge or invalid JSON, the runtime records
  `shopify_json_unavailable` and continues with `discovery`; do not invent a
  second JSON endpoint. Product `.js`/`.json` per-product extraction is not
  implemented.
- `fetch`: `default_engine` is `static` unless the page truly needs JavaScript
  or challenge handling. Supported values: `static`, `browser`, `stealth`,
  `http_json`. Use `browser` for JavaScript-rendered pages that are not behind a
  challenge, and `stealth` only when a Cloudflare-style challenge blocks the
  static and browser paths. Keep `concurrency: 1`, `delay_ms` at least `1000`,
  `retry: {{max_attempts: 2, backoff_ms: 1000}}`, `timeout_ms: 45000`, and
  `browser: false` for static pages.

  For a JavaScript page that passes a plain browser sample:

  ```yaml
  default_engine: browser
  browser:
    headless: true
    wait_selector: "h1"
    challenge_wait_ms: 15000
  ```

  Use `schema_version: "1.1"` by default, `"1.2"`
  only for `load_more`/`infinite_scroll`, `"1.3"` when `product_source` is
  present, `"1.4"` when field-level `transforms` or `product_image` presets are
  used, `"1.5"` when `option_groups.json_ld` is used, `"1.6"` when any
  selector uses `{{xpath: ...}}` or an `xpath_*` fallback, `"1.7"` when an
  `embedded_json` fallback is used, and `"1.8"` when a listing `row` is used.
  A later rule may also contain earlier features.
- `extract.fields` must cover `name`, `price.amount`, `price.currency`,
  `primary_image_url`, `source_url`; add `description_html`, `category`,
  `brand`, `options` when available. Every field needs an ordered `fallbacks`
  list with explicit `type` and `label`; put `json_ld` first when the page has
  Product JSON-LD, then CSS/attribute/title fallbacks.
- Supported fallback `type` values: `json_ld`, `embedded_json`, `css_text`,
  `css_html`, `css_attr`, `xpath_text`, `xpath_attr`, `xpath_html`, `compose`,
  `title`, `breadcrumb`, `option_groups`, `price_pair`, `canonical`, `constant`.
  There is no `url` or `meta` fallback type. `source_url` may use `canonical`; when it is
  absent, the runtime uses the page URL. `css_*` types require a CSS string;
  use `xpath_*` when the field needs XPath. For breadcrumbs, keep
  `type: breadcrumb` and pass `{{xpath: ...}}` as its `selector`.
- Fallbacks are evaluated in order for every field. An empty value, a missing
  target or a value rejected by `transforms` continues to the next fallback;
  `preset` only expands to a list of candidates. This is the same mechanism for
  images, names, descriptions, categories and every other field.
- For `options`, first inventory every attribute-like control in the buy box,
  not just `#options`: native selects, radios, swatches, and separate
  `#additions`/paid-upgrade containers. Run
  `python probe.py attributes --html samples/<page>.html` and compare its
  groups with the rule. Use the visible label and container selector for each
  group; include size, material, colour, finish, frame, and other configuration
  choices; exclude accessories, services, gift wrap, and warranties. A price
  delta does not decide inclusion; strip it from the value. `group_selector`
  may be a comma-separated selector list when a page splits groups across
  containers. Colour and size cards rendered as `role="radiogroup"` or swatch
  elements are still purchasable options; do not declare them only when they
  happen to be native `<select>` elements.
- Use `option_groups` with `json_ld: true` when the page has a `ProductGroup`
  with `hasVariant` and the static DOM omits dependent variant groups. DOM
  labels and order define the groups; each variant's `additionalProperty` and
  `size` fill the values; static options are kept and merged. Requires
  `schema_version: "1.5"`, `"1.6"`, `"1.7"` or `"1.8"`. JSON-LD may omit paid additions and `#additions`
  groups, so it is not proof that the option set is complete. It reads JSON-LD
  only and does not trigger AJAX or a browser.
- For valid JSON embedded in a `<script>` node (for example `__NEXT_DATA__` or
  an `application/json` block), use `type: embedded_json` with
  `schema_version: "1.7"` or `"1.8"`: `selector` chooses the script node, `index: 0`
  selects among multiple matched blocks, and `path` is a dotted path (numeric
  segments index lists; omitted indices walk list items in order). Only strict
  JSON is read; assignments such as `window.X = {...}` are not parsed.
  `price.amount` may use `take: min_positive`; bind `price.currency` from the
  same object or the site currency. Payloads over 1 MiB are rejected.
- For product cards or table rows on a listing page, use `schema_version: "1.8"`
  and add `row` under a `listing` source: `selector` selects each card/row,
  `id` is an optional row identity fallback, and `fields` may contain only
  `name`, `price.amount`, `price.currency`, `primary_image_url`. The source's
  `product_link_selector` (or `discovery.link_selector`) runs inside each row;
  row XPath selectors must be relative and start with `.`. Row fields allow only
  `css_text`, `css_attr`, `css_html`, `xpath_text`, `xpath_attr`, `xpath_html`,
  `constant`, `price_pair` (no presets). Row candidates fill missing detail-page
  core fields after the detail page is still fetched and validated.
- Product descriptions are often split across a narrative block and a
  specification list/table. Do not accept a short microdata summary as the
  complete description when the page also shows specs. Use a `compose` fallback
  to merge the real blocks in DOM order, with `exclude_selectors` for promo
  badges or share controls. `compose` uses `parts:` (a list of
  `{{type: css_html, selector: ...}}`); the description audit uses `blocks:`.
  Add `extract.fields.description_html.audit.blocks` for every block used
  (narrative, feature list, specification tab); the host fails validation when
  a present block is not represented in the final `description_html`. Use
  `css_html` for a real `<table>`; `css_text` collapses rows and columns into
  one string and loses the specification structure.
  `audit.blocks` is a list of mappings, not selectors:

  ```yaml
  extract:
    fields:
      description_html:
        audit:
          blocks:
            - {{selector: "#product_description", label: "narrative"}}
            - {{selector: "#product_specifications", label: "specifications"}}
  ```

  Every declared block must exist and be merged on every sampled product.
  check_rule.py audits the pages you saved under `samples/`; if the host
  sample would miss a block, the host validation fails.
  Declare only blocks you actually extract: if a specification accordion is
  empty or rendered only by JavaScript, do not declare it; a single narrative
  block is valid when that is all the static page provides. Optional fields
  (`category`, `brand`, `options`) may be omitted when the page has no reliable
  static source; do not invent a fallback type or a value for them. For
  `category`, use ordered fallbacks such as breadcrumb, JSON-LD `category` and a
  site-specific container; different product pages on the same site may hit
  different sources or none. In a breadcrumb, exclude root/channel labels such
  as Home and Shop and the current product page, and prefer the most specific
  product-category level (for example T-shirt over Clothing). If the breadcrumb
  is missing, has only Home plus the product name, or has fewer levels on some
  products, move on to the next fallback instead of reconstructing the path.
  A site-specific field with category semantics (for example a book publisher
  or series) may be used only when the site has no explicit category. Category
  is optional and best-effort: never add it to `validate.required_fields` or
  `validate.assertions`, never set `extract.fields.category.required: true`,
  and never fail a product for missing category. Do not spend budget perfecting
  category on sites with inconsistent or missing breadcrumbs.
  For `options`, keep only purchasable configuration values. `Select`,
  `Select First:`, `Please select`, `Choose...`, `value=NULL_`, and disabled or
  hidden options are UI prompts, not product specs.
  `normalize.options.exclude_placeholders` defaults to true and drops groups
  that contain only prompts; use `placeholder_values`/`placeholder_texts` only
  for site-specific wording. Add an `options` check to the sample review for
  every visible group, including `#additions` and paid upgrades; compare group
  names and value counts with the page inventory.
- Site-specific text cleanup belongs in `transforms` (schema 1.4), not in a
  new selector, a global normalizer change, or arbitrary code. Supported ops:
  `trim`, `collapse_whitespace`, `regex_replace`, `replace_literals`,
  `strip_prefix`, `strip_suffix`, `prefix`, `suffix`, `reject_if`, `accept_if`.
  Apply them only to `name`, `brand`, `category`, `description_html`,
  `primary_image_url` or `source_url`; never to `price.amount`,
  `price.currency` or `options`. Prefer `reject_if` over silently deleting a
  value, and do not add marketing text with prefix/suffix.
- For `primary_image_url`, start with `- preset: product_image` instead of
  copying JSON-LD, Open Graph, Twitter, `image_src`, `itemprop`, lazy-load,
  `srcset` and common gallery fallbacks manually. Add a site-specific gallery
  before the preset when it is more reliable, or append it after the preset.
  Presets stop at the first accepted candidate and filter obvious logos, icons,
  placeholders and SVGs. Relative image URLs are resolved automatically.
- A `preset` fallback accepts only `preset` and `transforms`.
  `- {{preset: product_image}}` and
  `- {{preset: product_image, transforms: [...]}}` are valid; adding `label`,
  `type` or `selector` fails preflight with `preset only accepts transforms;
  remove: ...`. Do not copy the `label` style used by other fallback types.
- `normalize.price`: `tax_basis: "exclusive_or_inclusive"`, `choose:
  "smaller_public_pair"`, `positive_only: true`.
- `normalize.options`: `exclude_quantity: true`, `strip_price_delta: true`;
  `exclude_placeholders` defaults to true and removes prompt-only select
  values. The shared normalizer also removes a trailing separator left by a
  price delta (`Metal: Glossy Black: + £35.00` -> `Metal: Glossy Black`); do not
  add a per-site transform for `options`. Add `placeholder_values`/
  `placeholder_texts` only for wording the shared detector does not cover.
- `validate.required_fields`: the five core fields above; assertions for
  positive price and 3-letter currency.
- `output`: `url_list.enabled: true`, `product_csv.enabled: true`,
  `product_csv.columns: 9`, `task_result: true`.

Inspect a product page to confirm selectors. Inventory visible groups with
`python probe.py attributes --html samples/<page>.html`, then write
`../out/evidence/attributes.json` with `option`, `product_spec`,
`variant_spec` and `excluded` groups. See the attribute audit section in
`AGENTS.md` for the shape and the category checklist. For catalog scope,
include representative sample URLs up to the host sample budget. For a
single-product target, record just the submitted URL. Record any sample
limitations.

## Market and currency check

The host uses the engine declared in `fetch` with a separate session. Use the
declared engine and market-localized URL to check currency. Match the task
market and the currency the host sees.
If they differ, use a market-localized URL (country/locale path or query) or
correct the rule; a currency or market mismatch fails host validation.

## If the declared engine needs challenge handling

{stealth_instruction}
"""

    def _prompt(self, site: BuildTarget) -> str:
        return self._prompt_text("build", site.site_key)

    # ------------------------------------------------------------------ watch
    def _start_watcher(self, build_id: str) -> None:
        thread = threading.Thread(
            target=self._watch,
            args=(build_id,),
            name=f"build-watch-{build_id}",
            daemon=True,
        )
        with self._lock:
            self._watchers[build_id] = thread
        thread.start()

    def _watch(self, build_id: str) -> None:
        record = self.store.get_build(build_id)
        if record is None:
            return
        # The build record carries its own wall-clock budget.  Using the
        # global default here made the per-build limit advisory: a 60-second
        # build would keep the manager's 600-second deadline or vice versa.
        request = record.request or {}
        budget = max(
            1,
            int(request.get("max_seconds") or self.max_seconds),
        )
        deadline = time.monotonic() + budget
        total_budget = _optional_int(request.get("max_total_seconds"))
        total_deadline = (
            time.monotonic() + total_budget if total_budget is not None else None
        )
        input_budget = _optional_int(request.get("max_input_tokens"))
        output_budget = _optional_int(request.get("max_output_tokens"))
        next_usage_check = 0.0
        try:
            while not self._stopping.is_set():
                record = self.store.get_build(build_id)
                if record is None:
                    return
                session = self._session(build_id)
                if self._stopping.is_set():
                    return
                if session is None:
                    self._finalize(build_id, error="build session is no longer available")
                    return
                if record.state == "CANCELLING":
                    self._cancel_record(record)
                    return
                now = time.monotonic()
                if total_deadline is not None and now >= total_deadline:
                    self._cancel_for_budget(
                        build_id,
                        "build exceeded the total wall-clock budget "
                        f"({total_budget}s)",
                    )
                    return
                if (input_budget or output_budget) and now >= next_usage_check:
                    next_usage_check = now + max(0.5, float(self.usage_poll_seconds))
                    usage_error = self._token_budget_error(
                        self._usage(build_id), input_budget, output_budget
                    )
                    if usage_error is not None:
                        self._cancel_for_budget(build_id, usage_error)
                        return
                if session.state in TERMINAL_BUILD_STATES:
                    if session.state == "FINISHED" and record.state != "VALIDATING":
                        if record.state in TERMINAL_BUILD_STATES:
                            return
                        if not self.store.claim_build_validation(build_id):
                            continue
                    result = self._finalize(build_id)
                    if result == "repairing":
                        deadline = time.monotonic() + self.repair_seconds
                        time.sleep(0.5)
                        continue
                    return
                if time.monotonic() >= deadline:
                    try:
                        # Keep the conversation for a manual continuation;
                        # budget exhaustion is not an explicit cancellation.
                        self._service_for(build_id).detach(build_id)
                    except Exception as exc:  # noqa: BLE001 - timeout boundary
                        self._finalize(
                            build_id,
                            error=f"build timed out and detach failed: {exc}",
                            error_class="budget",
                        )
                        return
                    self._finalize(
                        build_id,
                        error=(
                            f"build exceeded the wall-clock budget ({budget}s)；"
                            "会话已保留，可继续原会话补指令"
                        ),
                        error_class="budget",
                    )
                    return
                self._auto_approve(build_id, session)
                if session.state != record.state:
                    self.store.update_build(build_id, state=session.state)
                time.sleep(0.5)
        except Exception:
            logger.exception("build watcher failed for %s", build_id)
        finally:
            self._release_slot(build_id, watched=True)
            if not self._stopping.is_set():
                self._drain_queue()

    def _usage(self, build_id: str) -> dict[str, Any] | None:
        try:
            usage = self._service_for(build_id).usage(build_id)
        except Exception:
            logger.debug("build usage check failed for %s", build_id, exc_info=True)
            return None
        return usage if isinstance(usage, dict) else None

    @staticmethod
    def _token_budget_error(
        usage: dict[str, Any] | None,
        input_budget: int | None,
        output_budget: int | None,
    ) -> str | None:
        if usage is None:
            return None
        used_input = int(usage.get("input") or 0)
        # Providers commonly bill reasoning as output; count it against the
        # output ceiling so a reasoning-heavy turn cannot exceed the cap.
        used_output = int(usage.get("output") or 0) + int(
            usage.get("reasoning") or 0
        )
        if input_budget is not None and used_input > input_budget:
            return (
                "build exceeded the token budget "
                f"(input {used_input}/{input_budget}, output {used_output}"
                + (f"/{output_budget}" if output_budget is not None else "")
                + ")"
            )
        if output_budget is not None and used_output > output_budget:
            return (
                "build exceeded the token budget "
                f"(input {used_input}"
                + (f"/{input_budget}" if input_budget is not None else "")
                + f", output {used_output}/{output_budget})"
            )
        return None

    def _cancel_for_budget(self, build_id: str, error: str) -> None:
        # Budget exhaustion is an interrupted turn, not an explicit user
        # cancellation.  Detach keeps the OpenCode conversation for a later
        # manual continuation (ADR 0015); only an explicit cancel deletes it.
        try:
            self._service_for(build_id).detach(build_id)
        except Exception as exc:
            logger.warning(
                "budget detach failed for %s: %s", build_id, exc, exc_info=True
            )
        self._finalize(
            build_id,
            error=f"{error}；会话已保留，可继续原会话补指令",
            error_class="budget",
        )

    def _session(self, build_id: str) -> BuildSession | None:
        try:
            return self._service_for(build_id).status(build_id)
        except KeyError:
            return None

    def _restore_local_session(
        self,
        record: BuildRecord,
        *,
        outcome: str = "succeeded",
    ) -> BuildSession | None:
        """Recreate a finished session from workspace data without a server.

        Used when the agent had already finished but the host crashed before
        validating and installing the rule.  Host validation can then resume
        without a model call.
        """
        if not record.session_id or not record.workspace:
            return None
        root = Path(record.workspace)
        if not (root / "out").is_dir():
            return None
        workspace = BuildWorkspace(root=root, build_id=record.build_id)
        session = BuildSession(
            build_id=record.build_id,
            state="FINISHED",
            workspace=workspace,
            session_id=record.session_id,
            model=record.model,
            harness={
                "name": self.harness_id,
                "version": None,
                "adapter_version": "restored",
                "transport": "unknown",
                "restored": True,
            },
            outcome=outcome,
            error=record.error,
        )
        sessions = getattr(self._service_for(record.build_id).adapter, "sessions", None)
        if isinstance(sessions, dict):
            sessions[record.build_id] = session
        self._service_for(record.build_id).adopt(session, events=_workspace_events(workspace))
        return session

    def _ensure_build_session(self, record: BuildRecord) -> BuildSession:
        """Return the live session or re-attach a persisted one on demand."""
        existing = self._session(record.build_id)
        if existing is not None:
            return existing
        if not record.session_id or not record.workspace:
            raise BuildError(
                "build session is no longer available; start a new build instead"
            )
        root = Path(record.workspace)
        if not root.is_dir():
            raise BuildError(
                "build session is no longer available: build workspace is missing"
            )
        workspace = BuildWorkspace(root=root, build_id=record.build_id)
        adopt = getattr(self._service_for(record.build_id).adapter, "adopt_build", None)
        if not callable(adopt):
            raise BuildError(
                "build session is no longer available; start a new build instead"
            )
        try:
            session = adopt(
                record.build_id,
                session_id=record.session_id,
                workspace=workspace,
                model=record.model,
                error=record.error,
            )
        except Exception as exc:
            raise BuildError(
                "build session is no longer available: "
                f"{type(exc).__name__}: {exc}"
            ) from exc
        # A user-requested continuation clears a pause marker that was
        # persisted before the restart.
        session.workspace.set_paused(False)
        self._service_for(record.build_id).adopt(session, events=_workspace_events(workspace))
        return session

    def _auto_approve(self, build_id: str, session: BuildSession) -> None:
        if session.state in {"PAUSING", "PAUSED", "CANCELLING", "CANCELLED"}:
            return
        try:
            permissions = self._service_for(build_id).list_permissions(build_id)
        except Exception:
            logger.debug("permission probe failed", exc_info=True)
            return
        handled = self._handled_permissions.setdefault(build_id, set())
        for item in permissions:
            request_id = str(item.get("id") or "")
            action = str(item.get("action") or "").lower()
            if not request_id or request_id in handled or action not in SAFE_PERMISSIONS:
                continue
            try:
                self._service_for(build_id).reply_permission(build_id, request_id, "once")
                handled.add(request_id)
            except Exception:
                logger.debug("permission reply failed", exc_info=True)
                continue

    # --------------------------------------------------------------- finalize
    def _apply_agent_egress(
        self,
        build_id: str,
        session: BuildSession,
        record: BuildRecord,
    ) -> dict[str, Any]:
        """Bind the agent's egress choice before host validation.

        The recorded proxy remains the fallback.  A valid choice updates the
        build record so validation, archive, site save and later collection all
        use one exit; an invalid choice is reported, not silently applied.
        """

        try:
            chosen, info = _agent_egress_choice(
                Path(session.workspace.root),
                record.proxy,
                self.proxy_registry,
            )
        except Exception as exc:  # noqa: BLE001 - optional agent artifact
            logger.warning("agent egress resolution failed: %s", exc)
            return {
                "source": "recorded",
                "mode": "proxy" if record.proxy else "direct",
                "recorded_proxy": _mask_proxy(record.proxy),
                "error": f"{type(exc).__name__}: {exc}",
            }
        if chosen != record.proxy:
            try:
                self.store.update_build(build_id, proxy=chosen)
            except Exception as exc:  # noqa: BLE001 - preserve the recorded exit
                logger.warning("agent egress update failed: %s", exc)
                info["error"] = f"could not persist egress: {type(exc).__name__}: {exc}"
                info["source"] = "recorded"
                info["mode"] = "proxy" if record.proxy else "direct"
                return info
            record.proxy = chosen
            info["updated"] = True
        else:
            info["updated"] = False
        return info

    def _finalize(
        self, build_id: str, *, error: str | None = None, error_class: str | None = None
    ) -> str | None:
        """Validate and install one finished agent run.

        Returns ``"repairing"`` when a failed validation was handed back to the
        same harness session; the watcher must keep waiting in that case.
        """
        with self._lock:
            if build_id in self._finalizing:
                return None
            self._finalizing.add(build_id)
        try:
            record = self.store.get_build(build_id)
            if record is None:
                return None
            if record.state in TERMINAL_BUILD_STATES and error is None:
                # The operator stopped the turn (or it was cancelled elsewhere)
                # before the agent finished; never run host validation on it.
                return None
            target = self.target_for_record(record)
            session = self._session(build_id)
            if session is None:
                message = error or "build session disappeared"
                self._mark_repair_finished(build_id, resolved=False)
                self._record_failure(build_id, message, error_class=error_class)
                return None
            try:
                # Use the session workspace directly: a session restored after
                # a restart has no live adapter-side object, but its artifacts
                # and rule files are still on disk.
                artifacts = session.workspace.artifact_map()
                session.workspace.update_result(artifacts=artifacts)
            except Exception:
                logger.debug("artifact collection failed", exc_info=True)
            if error is None and session.state == "CANCELLED":
                error = "build was cancelled"
            if error is None and (
                session.state != "FINISHED" or session.outcome != "succeeded"
            ):
                error = session.error or f"build ended with {session.state}/{session.outcome}"

            if error is not None:
                self._mark_repair_finished(build_id, resolved=False)
                self._write_trace(build_id, session, error=error)
                self._record_failure(build_id, error, error_class=error_class)
                # Keep the failed session available for a user-triggered
                # manual continue; manager shutdown closes it.
                return None

            if record.state == "VALIDATING" and record.validation.get("rule_path"):
                with self._install_lock:
                    current = self.store.get_build(build_id)
                    if current is not None and not self._stopping.is_set():
                        self._complete_validated_build(current, session)
                return None

            egress_info = self._apply_agent_egress(build_id, session, record)
            validation: dict[str, Any] | None = None
            archive_stats: dict[str, Any] | None = None
            visual_evidence = _visual_evidence_status(Path(session.workspace.root))
            attribute_evidence = _attribute_evidence_status(
                Path(session.workspace.root)
            )
            try:
                rule_path = self._find_rule(session)
                rule = load_rule(rule_path)
                build_assist = bool(record.request.get("build_assist"))
                if _rule_requires_headful(rule) and not build_assist:
                    raise BuildError(
                        "rule requires a visible browser, but the task does not "
                        "allow headful browser assistance"
                    )
                catalog = self._catalog_configs.get(build_id, {})
                catalog_scope = str(catalog.get("catalog_scope"))
                if catalog_scope in {"full", "target"}:
                    catalog_target = int(
                        catalog.get("catalog_products")
                        or (2000 if catalog_scope == "full" else 1)
                    )
                    payload = yaml.safe_load(rule_path.read_text(encoding="utf-8"))
                    scope = payload.setdefault("scope", {}) if isinstance(payload, dict) else {}
                    if isinstance(scope, dict):
                        changed = False
                        if int(scope.get("max_products") or 0) < catalog_target:
                            scope["max_products"] = catalog_target
                            changed = True
                        if (
                            catalog_scope == "full"
                            and int(scope.get("max_seconds") or 0) < 3600
                        ):
                            scope["max_seconds"] = 3600
                            changed = True
                        if changed:
                            rule_path.write_text(
                                yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
                                encoding="utf-8",
                            )
                            rule = load_rule(rule_path)
                report = preflight_rule(rule_path, rule=rule)
                if not report["ok"]:
                    raise BuildError(
                        f"rule preflight failed: {format_preflight_errors(report)}"
                    )
                archive = self._archive_configs.get(build_id, {})
                domains = rule_domains(rule.site)
                if normalize_site(target.input_value).site_key not in domains:
                    raise BuildError(
                        "rule domains do not include the target site: "
                        f"{sorted(domains)}"
                    )
                entry = (
                    target_entry(target.input_value)
                    if target.collection_mode
                    else None
                )
                entry_mode = target_entry_mode(rule, entry)
                if entry_mode is None:
                    raise BuildError("rule must cover the requested product or directory entry")
                if entry_mode != "product":
                    self._assert_catalog_rule(build_id, rule)
                    if str(archive.get("mode") or "off") != "off":
                        archive_stats = prefetch_rule_samples(
                            rule,
                            archive.get("root") or self.out_root / "archive",
                            proxy=record.proxy,
                            limit=int(archive.get("sample_limit") or 20),
                        )
                        self._archive_stats[build_id] = archive_stats
                self.store.update_build(build_id, state="VALIDATING")
                work_dir = Path(session.workspace.root) / "validation"
                feedbacks = self._linked_feedbacks(record)
                feedback_samples = list(
                    dict.fromkeys(
                        str(sample).strip()
                        for feedback in feedbacks
                        for sample in feedback.samples
                        if str(sample).strip()
                    )
                )[:10]
                validation_products = max(
                    1, int(record.request.get("max_products") or self.max_products)
                )
                validation_seconds = validation_seconds_for_rule(
                    rule_path,
                    default=self.validation_seconds,
                    browser_default=self.browser_validation_seconds,
                )
                task_result = self.validator(
                    rule_path,
                    work_dir,
                    validation_products,
                    validation_seconds,
                    record.proxy,
                    archive_mode=str(archive.get("mode") or "off"),
                    archive_root=archive.get("root"),
                    archive_sample_limit=int(archive.get("sample_limit") or 20),
                    archive_max_bytes=archive.get("max_bytes"),
                    archive_reuse=True,
                    seed_urls=feedback_samples or None,
                    target_entry=entry,
                    browser_assist=build_assist,
                )
                counts = task_result.get("counts") if isinstance(task_result, dict) else {}
                counts = counts if isinstance(counts, dict) else {}
                valid = int(counts.get("valid_products") or 0)
                failed = int(counts.get("failed_products") or 0)
                validation = {
                    "valid_products": valid,
                    "failed_products": failed,
                    "products_budget": validation_products,
                    "seconds_budget": validation_seconds,
                    "stop_reason": task_result.get("stop_reason")
                    if isinstance(task_result, dict)
                    else None,
                    "stop_detail": task_result.get("stop_detail")
                    if isinstance(task_result, dict)
                    else None,
                    "failure_samples": task_result.get("failure_samples") or [],
                    "currencies": task_result.get("currencies") or {},
                    "content_audit": task_result.get("content_audit") or {},
                    "egress": egress_info,
                    "archive": {
                        **(
                            {"prefetch": archive_stats}
                            if archive_stats
                            else {}
                        ),
                        **(
                            {
                                "validation": (
                                    task_result.get("runtime") or {}
                                ).get("archive")
                            }
                            if isinstance(task_result, dict)
                            and isinstance(task_result.get("runtime"), dict)
                            and (task_result.get("runtime") or {}).get("archive")
                            else {}
                        ),
                    }
                    or None,
                }
                if valid < 1:
                    raise BuildError(
                        _validation_error_message(
                            task_result if isinstance(task_result, dict) else {},
                            valid=valid,
                            failed=failed,
                        )
                    )
                audit = validation.get("content_audit") or {}
                audit_gaps = int(audit.get("description_gaps") or 0)
                if audit_gaps > 0:
                    samples = audit.get("samples") or []
                    sample_text = "; ".join(
                        f"{item.get('source_url')}: {','.join(item.get('missing_blocks') or [])}"
                        for item in samples[:3]
                        if isinstance(item, dict)
                    )
                    raise BuildError(
                        "description content audit found "
                        f"{audit_gaps} of {audit.get('products_checked') or 0} "
                        "validated product(s) with page blocks missing from "
                        f"description_html; merge the declared blocks with compose "
                        f"or adjust audit.blocks. {sample_text}"
                    )
                effective_target = self._effective_for(target)
                rule_market = str(rule.site.get("market") or "").strip().upper()
                rule_currency = str(rule.site.get("currency") or "").strip().upper()
                rule_locale = str(rule.site.get("locale") or "").strip()
                for mismatch in target_rule_mismatches(effective_target, rule.site):
                    field = mismatch.get("field")
                    actual = mismatch.get("actual") or "missing"
                    expected = mismatch.get("expected") or ""
                    if field == "market":
                        raise BuildError(
                            f"rule market {actual} does not match task market "
                            f"{expected}; fix the rule or the task before retrying"
                        )
                    if field == "currency":
                        raise BuildError(
                            f"rule currency {actual} does not match task market "
                            f"{effective_target.market} (expected {expected})"
                        )
                    raise BuildError(
                        f"rule locale {actual} does not match task language "
                        f"{expected}; fix the rule or the task before retrying"
                    )
                resolved_market = effective_target.market or rule_market or None
                resolved_locale = effective_target.locale or rule_locale or None
                resolved_currency = (
                    effective_target.currency or rule_currency or None
                )
                currencies = task_result.get("currencies") or {}
                currencies = {
                    str(key).upper(): int(value)
                    for key, value in currencies.items()
                    if key and int(value) > 0
                }
                validation["currencies"] = currencies
                if rule_currency and currencies and rule_currency not in currencies:
                    raise BuildError(
                        f"currency mismatch: rule declares {rule_currency}, "
                        f"host validation produced {sorted(currencies)}; "
                        "use a market-localized URL or fix the rule currency"
                    )
                product_samples = task_result.get("product_samples") or []
                duplicate_error = _duplicate_product_sample_error(product_samples)
                if duplicate_error:
                    raise BuildError(
                        "host validation product samples look duplicated: "
                        f"{duplicate_error}; check the product JSON-LD or selector "
                        "source before retrying"
                    )
                site = target
                parent_rule = self.store.get_site_rule(record.site_key)
                activation = self.store.get_activation_by_request(f"{build_id}-activate")
                # An interrupted build from before validation was checkpointed
                # may already have activated its rule. Compare to its original source.
                if activation is not None:
                    record.source_rule_version = activation.from_version
                    record.source_rule_sha256 = activation.from_sha256
                has_parent = record.mode == "repair" or bool(
                    activation.from_version if activation else parent_rule
                )
                issue_checks = [
                    check
                    for feedback in feedbacks
                    for check in feedback_issue_checks(
                        feedback,
                        product_samples,
                        rule_currency=rule_currency,
                        audit_samples=audit.get("samples"),
                    )
                ]
                regression = self._run_regression(
                    record,
                    site,
                    product_samples,
                    work_dir,
                    record.proxy,
                    archive,
                    has_parent=has_parent,
                    new_rule=rule,
                )
                validation["product_samples"] = product_samples
                validation["candidate_smoke"] = {
                    "executed": valid >= 1,
                    "valid_products": valid,
                    "failed_products": failed,
                    "excluded_products": int(
                        counts.get("excluded_products") or 0
                    ),
                    "currencies": currencies,
                    "product_samples": product_samples[:10],
                }
                validation["issue_checks"] = issue_checks
                validation["regression"] = regression
                validation["feedback_samples"] = (
                    feedback_samples if issue_checks else []
                )
                validation["feedback_ids"] = [
                    feedback.feedback_id for feedback in feedbacks
                ]
                with self._install_lock:
                    current = self.store.get_build(build_id)
                    if current is None or current.state != "VALIDATING" or self._stopping.is_set():
                        return None
                    (
                        rule_id,
                        rule_version,
                        rule_name,
                        rule_sha256,
                        rule_package_sha256,
                        change_summary,
                    ) = self._install_rule(
                        rule_path,
                        record,
                        counts,
                        task_result,
                    )
            except Exception as exc:  # noqa: BLE001 - rule/validation boundary
                current = self.store.get_build(build_id)
                if current is None or current.state != "VALIDATING" or self._stopping.is_set():
                    return None
                message = f"{type(exc).__name__}: {exc}"
                if self._start_repair(build_id, message, validation):
                    return "repairing"
                self._mark_repair_finished(build_id, resolved=False)
                self._write_trace(
                    build_id, session, validation=validation, error=message
                )
                if record.feedback_id or record.feedback_ids:
                    for feedback in self._linked_feedbacks(record):
                        if feedback.status == "REPAIRING":
                            self.store.update_feedback(
                                feedback.feedback_id,
                                status="TRIAGED",
                                triage_note=message[:2000],
                            )
                self._record_failure(build_id, message)
                # Keep the failed session for manual continue.
                return None

            validation.update(
                {
                    "rule_id": rule_id,
                    "rule_version": rule_version,
                    "rule_path": rule_name,
                    "rule_sha256": rule_sha256,
                    "rule_package_sha256": rule_package_sha256,
                    "market": resolved_market,
                    "locale": resolved_locale,
                    "currency": resolved_currency,
                }
            )
            validation = normalize_validation(validation, change_summary)
            validation["visual_evidence"] = visual_evidence
            validation["attribute_audit"] = attribute_evidence
            with self._install_lock:
                current = self.store.get_build(build_id)
                if current is not None and current.state == "VALIDATING" and not self._stopping.is_set():
                    record = self.store.update_build(
                        build_id, validation=validation, change_summary=change_summary,
                    )
                    self._complete_validated_build(record, session)
            return None
        finally:
            with self._lock:
                self._finalizing.discard(build_id)
                self._recovered_finalize.discard(build_id)
                self._handled_permissions.pop(build_id, None)

    def _complete_validated_build(self, record: BuildRecord, session: BuildSession) -> None:
        """Complete a matching validation checkpoint, including on service restart."""
        if record.state != "VALIDATING":
            return
        build_id = record.build_id
        target = self.target_for_record(record)
        validation = record.validation
        rule_id = validation["rule_id"]
        rule_version = validation["rule_version"]
        rule_name = validation["rule_path"]
        rule_sha256 = validation["rule_sha256"]
        rule_package_sha256 = validation.get("rule_package_sha256")
        installed = self.store.get_rule_version(rule_id, rule_version)
        rule_path = self.rules_dir / rule_name
        try:
            file_hash = hashlib.sha256(rule_path.read_bytes()).hexdigest()
        except OSError:
            file_hash = None
        try:
            installed_rule = load_rule(rule_path)
            package_hash = installed_rule.package_sha256
        except (OSError, RuleError):
            installed_rule = None
            package_hash = None
        if (
            installed is None or installed.source_build_id != build_id
            or installed.path != rule_name or installed.sha256 != rule_sha256
            or file_hash != rule_sha256
            or (
                rule_package_sha256
                and installed.package_sha256 not in {None, rule_package_sha256}
            )
            or (rule_package_sha256 and package_hash != rule_package_sha256)
        ):
            message = f"已验证规则文件缺失或哈希不匹配：{rule_name}"
            self._write_trace(build_id, session, validation=validation, error=message)
            self._record_failure(build_id, message, error_class="rule_integrity")
            return

        visual_evidence = validation["visual_evidence"]
        valid = validation["valid_products"]
        failed = validation["failed_products"]
        validation_status = str(validation.get("status") or "FAILED")
        task_definition = (
            self.store.get_workbench_task_def(record.origin_task_id)
            if isinstance(record.origin_task_id, str) and record.origin_task_id
            else None
        )
        if task_definition is None:
            message = "构建缺少任务归属，无法安装规则"
            self._write_trace(build_id, session, validation=validation, error=message)
            self._record_failure(build_id, message)
            return
        auto_activate = record.mode == "build" and validation_status == "PASSED"
        note_prefix = "已激活方案" if auto_activate else "候选方案"
        reasons = [
            str(reason)
            for reason in (validation.get("status_reasons") or [])
            if str(reason).strip()
        ]
        note = (
            f"{note_prefix}：{rule_id}@{rule_version}，"
            f"有界验证 {valid} 条有效、{failed} 失败"
        )
        if not auto_activate:
            if validation_status == "PASSED":
                note += "；待人工激活"
            else:
                note += f"；验证{validation_status}"
                if reasons:
                    note += "：" + "；".join(reasons[:2])
        if visual_evidence["status"] == "blocked":
            note += f"；视觉证据阻断：{visual_evidence['blocker'][:200]}"
        elif visual_evidence["status"] != "complete":
            missing = "、".join(visual_evidence["missing"][:4])
            note += f"；视觉证据缺失：{missing}"
        attribute_evidence = validation.get("attribute_audit") or {}
        if attribute_evidence.get("status") == "missing":
            note += "；属性审阅证据缺失"
        elif attribute_evidence.get("status") == "partial":
            note += "；属性审阅不完整"
        if task_definition is not None:
            current_rule = (
                self.store.get_rule_version(
                    task_definition.rule_id, task_definition.rule_version
                )
                if task_definition.rule_version
                else None
            )
            activation = (
                self.store.get_task_rule_activation_by_request(
                    f"{build_id}-activate"
                )
                if auto_activate
                else None
            )
            current = current_rule if auto_activate else None
            activation_matches = activation is None or (
                current is not None
                and (current.rule_version, current.sha256)
                == (rule_version, rule_sha256)
                and activation.node_id == record.origin_task_id
                and (activation.to_version, activation.to_sha256)
                == (rule_version, rule_sha256)
            )
            if auto_activate and activation_matches:
                if activation is None:
                    try:
                        self.store.activate_task_rule(
                            node_id=str(record.origin_task_id),
                            rule_id=rule_id,
                            rule_version=rule_version,
                            sha256=rule_sha256,
                            package_sha256=rule_package_sha256,
                            expected_current_version=(
                                current_rule.rule_version if current_rule else None
                            ),
                            expected_current_sha256=(
                                current_rule.sha256 if current_rule else None
                            ),
                            request_id=f"{build_id}-activate",
                            reason="host validation passed",
                            actor="build",
                            action="activate",
                        )
                    except RuleVersionError as exc:
                        message = f"无法激活已验证任务规则：{exc}"
                        self._write_trace(
                            build_id, session, validation=validation, error=message
                        )
                        self._record_failure(build_id, message)
                        return
                self.store.update_workbench_task(
                    str(record.origin_task_id),
                    utc_now(),
                    rule_version=rule_version,
                    rule_path=rule_name,
                    note=note,
                )
        if record.feedback_id or record.feedback_ids:
            for feedback in self._linked_feedbacks(record):
                if feedback.status == "REPAIRING":
                    self.store.update_feedback(
                        feedback.feedback_id,
                        status="AWAITING_RERUN",
                        repair_build_id=build_id,
                    )
        if record.request.get("auto_collect"):
            workbench_node_id = (
                str(record.request.get("workbench_node_id") or "")
                or record.origin_task_id
                or ""
            ).strip()
            current_rule = self.store.get_rule_version(rule_id, rule_version)
            definition = (
                task_definition
                if task_definition is not None
                and task_definition.node_id == workbench_node_id
                else (
                    self.store.get_workbench_task_def(workbench_node_id)
                    if workbench_node_id
                    else None
                )
            )

            def skip_auto_collect(reason: str) -> None:
                logger.info(
                    "skipping automatic collection for %s: %s",
                    record.site_key,
                    reason,
                )
                validation["auto_collect"] = {
                    "status": "skipped",
                    "reason": reason,
                    "node_id": workbench_node_id,
                }

            if (
                not workbench_node_id
                or current_rule is None
                or getattr(current_rule, "retired_at", None) is not None
                or definition is None
            ):
                skip_auto_collect("task target unavailable")
            else:
                build_effective = self._effective_for(target)
                current_effective = resolve_effective_target(
                    country=definition.country,
                    language=definition.language,
                    market=definition.market,
                )
                run_config = resolve_workbench_run_config(self.store, definition)
                if effective_target_changed(build_effective, current_effective):
                    skip_auto_collect(
                        "task target changed since build snapshot "
                        f"(build={build_effective.market or '-'}/"
                        f"{build_effective.locale or '-'}, task="
                        f"{current_effective.market or '-'}/"
                        f"{current_effective.locale or '-'})"
                    )
                elif run_config.collection_mode not in {"sample", "formal"}:
                    skip_auto_collect("task collection mode is unavailable")
                elif (
                    _rule_requires_headful(installed_rule)
                    and not run_config.browser_assist
                ):
                    skip_auto_collect(
                        "rule requires headful browser but task browser_assist is disabled"
                    )
                elif run_config.formal_unlimited:
                    skip_auto_collect(
                        "formal collection has unset limits; start manually to confirm"
                    )
                else:
                    limits = run_config.limits
                    rate_policy = run_config.rate_policy
                    snapshot_market = (
                        build_effective.market
                        or str(installed_rule.site.get("market") or "").strip()
                        or None
                    )
                    snapshot_locale = (
                        build_effective.locale
                        or str(installed_rule.site.get("locale") or "").strip()
                        or None
                    )
                    task = build_task(
                        rule_path=self.rules_dir / rule_name,
                        task_id=new_web_task_id(target.domain),
                        task_type="product",
                        max_urls=limits["max_urls"],
                        max_products=limits["max_products"],
                        max_seconds=limits["max_seconds"],
                        max_attempts=run_config.max_attempts,
                        proxy=record.proxy,
                        target_entry=target_entry(target.input_value),
                        concurrency=rate_policy.get("concurrency"),
                        delay_ms=rate_policy.get("delay_ms"),
                        retry_backoff_ms=rate_policy.get("backoff_ms"),
                        rate_policy=rate_policy,
                        max_navigation=run_config.max_navigation,
                        browser_assist=run_config.browser_assist,
                        market=snapshot_market,
                        locale=snapshot_locale,
                    )
                    task.site_key = target.site_key
                    task.domain_key = normalize_site(target.input_value).site_key or target.domain
                    task.market = snapshot_market or task.market
                    task.rule_sha256 = rule_sha256
                    task.rule_package_sha256 = rule_package_sha256
                    task.input["collection_mode"] = run_config.collection_mode
                    task.input["workbench_node_id"] = workbench_node_id
                    task.state = "QUEUED"
                    request_id = f"auto-{build_id}"
                    request_json = json.dumps(
                        {
                            "node_id": workbench_node_id,
                            "rule_id": rule_id,
                            "rule_version": rule_version,
                            "market": snapshot_market,
                            "locale": snapshot_locale,
                            "limits": task.limits,
                            "rate_policy": rate_policy,
                            "browser_assist": run_config.browser_assist,
                            "collection_mode": run_config.collection_mode,
                            "auto_collect": True,
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                        separators=(",", ":"),
                    )
                    try:
                        _, created = self.store.create_workbench_run(
                            task,
                            node_id=workbench_node_id,
                            request_id=request_id,
                            request_json=request_json,
                        )
                    except (ValueError, RequestConflictError) as exc:
                        logger.info(
                            "skipping automatic collection for %s: %s",
                            target.site_key,
                            exc,
                        )
                        validation["auto_collect"] = {
                            "status": "skipped",
                            "reason": "task target unavailable",
                            "node_id": workbench_node_id,
                        }
                    else:
                        if created:
                            validation["auto_collect"] = {
                                "status": "created",
                                "task_id": task.task_id,
                                "node_id": workbench_node_id,
                            }
                        else:
                            logger.info(
                                "skipping automatic collection for %s: task target is busy",
                                target.site_key,
                            )
                            validation["auto_collect"] = {
                                "status": "skipped",
                                "reason": "task target is busy",
                                "node_id": workbench_node_id,
                            }
        if not auto_activate and (record.feedback_id or record.feedback_ids):
            for feedback in self._linked_feedbacks(record):
                if validation_status == "PASSED":
                    self.store.update_feedback(
                        feedback.feedback_id,
                        status="AWAITING_ACTIVATION",
                        repair_build_id=build_id,
                    )
                else:
                    self.store.update_feedback(
                        feedback.feedback_id,
                        status="TRIAGED",
                        repair_build_id=build_id,
                        triage_note=(
                            f"候选验证{validation_status}，未进入待激活："
                            + ("；".join(reasons[:2]) or "缺少验证证据")
                        )[:2000],
                    )
        self._mark_repair_finished(
            build_id, resolved=validation_status == "PASSED"
        )
        self._write_trace(
            build_id,
            session,
            validation=validation,
        )
        self.store.update_build(
            build_id,
            state="FINISHED",
            outcome="succeeded",
            rule_id=rule_id,
            rule_version=rule_version,
            rule_path=rule_name,
            target_rule_version=rule_version,
            target_rule_sha256=rule_sha256,
            validation=validation,
            evidence_sha256=str(validation.get("evidence_sha256") or "") or None,
            finished_at=utc_now(),
            error=None,
            error_class=None,
        )
        self._close_session(build_id)

    def _source_rule_path(
        self,
        record: BuildRecord,
        site: BuildTarget | None,
        *,
        has_parent: bool = False,
    ) -> Path | None:
        """Locate the source rule with its recorded hash."""
        if record.mode != "repair" and not has_parent:
            return None
        candidates: list[Path] = []
        if site is not None and site.rule_path:
            candidates.append(self.rules_dir / site.rule_path)
        active = self.store.get_site_rule(record.site_key)
        if active is not None:
            candidates.append(self.rules_dir / active.path)
        for path in candidates:
            if self._rule_file_matches(record, site, path):
                return path
        try:
            scanned = sorted(self.rules_dir.glob("*.yaml")) + sorted(
                self.rules_dir.glob("*.yml")
            )
        except OSError:
            return None
        for path in scanned[:500]:
            if self._rule_file_matches(record, site, path):
                return path
        return None

    def _rule_file_matches(
        self,
        record: BuildRecord,
        site: BuildTarget | None,
        path: Path,
    ) -> bool:
        if not path.is_file():
            return False
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            return False
        if record.source_rule_sha256 and digest != record.source_rule_sha256:
            return False
        if record.source_rule_version:
            try:
                rule = load_rule(path)
            except Exception:  # noqa: BLE001 - candidate file boundary
                return False
            if rule.rule_version != record.source_rule_version:
                return False
            if site is not None and site.rule_id and rule.rule_id != site.rule_id:
                return False
        return True

    def _run_regression(
        self,
        record: BuildRecord,
        site: BuildTarget | None,
        new_samples: list[dict[str, Any]],
        work_dir: Path,
        proxy: str | None,
        archive: dict[str, Any],
        *,
        has_parent: bool = False,
        new_rule: Any | None = None,
    ) -> dict[str, Any]:
        """Run the source rule over the candidate's fixed product page set."""
        if record.mode == "rebuild":
            return {
                "executed": False,
                "required": False,
                "required_checked": 0,
                "checked": 0,
                "regressions": [],
                "mode": "none",
                "reason": (
                    "rebuild may change discovery sources and scope; "
                    "cross-version regression is not required for this slice"
                ),
            }
        if record.mode != "repair" and not has_parent:
            return {
                "executed": False,
                "required": False,
                "required_checked": 0,
                "checked": 0,
                "regressions": [],
                "reason": "initial build has no source rule to compare",
            }
        request = record.request if isinstance(record.request, dict) else {}
        regression_version = str(
            request.get("regression_rule_version") or ""
        )
        regression_path_name = str(
            request.get("regression_rule_path") or ""
        )
        regression_sha256 = str(
            request.get("regression_rule_sha256") or ""
        )
        source_rule_version = regression_version or record.source_rule_version
        source_rule_sha256 = regression_sha256 or record.source_rule_sha256
        if regression_path_name:
            source_path = self.rules_dir / regression_path_name
            if not source_path.is_file():
                return {
                    "executed": False,
                    "required": True,
                    "required_checked": 0,
                    "checked": 0,
                    "regressions": [],
                    "reason": "regression baseline rule file is missing",
                }
            digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
            if regression_sha256 and digest != regression_sha256:
                return {
                    "executed": False,
                    "required": True,
                    "required_checked": 0,
                    "checked": 0,
                    "regressions": [],
                    "reason": "regression baseline rule hash changed",
                }
        else:
            source_path = self._source_rule_path(
                record, site, has_parent=has_parent
            )
        if source_path is None:
            return {
                "executed": False,
                "required": True,
                "required_checked": 0,
                "checked": 0,
                "regressions": [],
                "reason": "source rule file is unavailable or its hash changed",
            }
        if getattr(new_rule, "product_source", None):
            try:
                source_rule = load_rule(source_path)
            except Exception:  # noqa: BLE001 - keep the normal failure path below
                source_rule = None
            if source_rule is None or not source_rule.product_source:
                return {
                    "executed": False,
                    "required": False,
                    "required_checked": 0,
                    "checked": 0,
                    "regressions": [],
                    "reason": (
                        "source switched to product_source; cross-version "
                        "name/image comparison is not applicable"
                    ),
                }
        seeds = [
            str(item.get("source_url") or "").strip()
            for item in new_samples
            if str(item.get("source_url") or "").strip()
        ][:5]
        if not seeds:
            return {
                "executed": False,
                "required": True,
                "required_checked": 0,
                "checked": 0,
                "regressions": [],
                "reason": "candidate validation produced no product URLs",
            }
        old_validation_seconds = validation_seconds_for_rule(
            source_path,
            default=self.validation_seconds,
            browser_default=self.browser_validation_seconds,
        )
        try:
            old_result = self.validator(
                source_path,
                work_dir / "regression-old",
                len(seeds),
                max(30, old_validation_seconds),
                proxy,
                archive_mode=str(archive.get("mode") or "off"),
                archive_root=archive.get("root"),
                archive_sample_limit=int(archive.get("sample_limit") or 20),
                archive_max_bytes=archive.get("max_bytes"),
                archive_reuse=True,
                seed_urls=seeds,
                discover=False,
            )
        except Exception as exc:  # noqa: BLE001 - regression boundary
            return {
                "executed": False,
                "required": True,
                "required_checked": min(3, len(seeds)),
                "checked": 0,
                "regressions": [],
                "reason": f"source rule run failed: {type(exc).__name__}: {exc}",
            }
        result = compare_product_samples(
            old_result.get("product_samples") if isinstance(old_result, dict) else [],
            new_samples,
            source_rule_version=source_rule_version,
            source_rule_sha256=source_rule_sha256,
        )
        result["required_checked"] = min(3, len(seeds))
        return result

    def _assert_catalog_rule(self, build_id: str, rule: Any) -> None:
        catalog = self._catalog_configs.get(build_id, {})
        catalog_scope = str(catalog.get("catalog_scope"))
        if catalog_scope not in {"catalog", "full", "target"}:
            return
        if not rule_has_catalog_discovery(rule):
            raise BuildError(
                f"{catalog_scope} catalog build requires a catalog discovery source; "
                "entry_links alone only validates an entry sample"
            )
        if catalog_scope == "catalog":
            return
        target = int(
            catalog.get("catalog_products")
            or (2000 if catalog_scope == "full" else 1)
        )
        scope_products = int(rule.scope.get("max_products") or 0)
        if scope_products < target:
            raise BuildError(
                f"{catalog_scope} catalog build requires scope.max_products >= "
                f"{target}; got {scope_products}"
            )

    def _start_repair(
        self,
        build_id: str,
        message: str,
        validation: dict[str, Any] | None,
    ) -> bool:
        """Hand one validation failure back to the same harness session."""
        if build_id in self._recovered_finalize:
            # Restart recovery re-runs host validation only.  Starting a new
            # model turn is an explicit user decision after that.
            return False
        with self._install_lock:
            record = self.store.get_build(build_id)
            if record is None or record.state in TERMINAL_BUILD_STATES:
                return False
        rounds = self._repairs.setdefault(build_id, [])
        limit = self._repair_limits.get(build_id, 0)
        if len(rounds) >= limit:
            return False
        if rounds:
            rounds[-1].setdefault("finished_at", utc_now())
            rounds[-1].setdefault("resolved", False)
        round_number = len(rounds) + 1
        entry: dict[str, Any] = {
            "round": round_number,
            "error": message,
            "validation": validation,
            "started_at": utc_now(),
        }
        rounds.append(entry)
        prompt = self._repair_prompt(round_number, limit, message, validation)
        self._append_prompt(
            build_id,
            prompt_id=f"prompt-repair-auto-{round_number}",
            kind="repair",
            label=f"自动修复指令 · 第 {round_number} 轮",
            text=prompt,
        )
        self._repair_pending.add(build_id)
        try:
            self._service_for(build_id).continue_after_finish(build_id, prompt)
        except Exception as exc:  # noqa: BLE001 - continuation boundary
            self._repair_pending.discard(build_id)
            entry.update(
                {
                    "finished_at": utc_now(),
                    "resolved": False,
                    "start_error": f"{type(exc).__name__}: {exc}",
                }
            )
            return False
        # continue_after_finish starts the model turn and may take a moment.
        # Cancel() uses the same lock, so re-check after it returns and never
        # overwrite a cancellation that landed during the prompt hand-off.
        with self._install_lock:
            current = self.store.get_build(build_id)
            if (
                current is None
                or current.state in TERMINAL_BUILD_STATES
            ):
                self._repair_pending.discard(build_id)
                entry.update(
                    {
                        "finished_at": utc_now(),
                        "resolved": False,
                        "cancelled_before_running": True,
                    }
                )
                return False
            self.store.update_build(build_id, state="RUNNING", error=None)
            return True

    def _repair_prompt(
        self,
        round_number: int,
        limit: int,
        message: str,
        validation: dict[str, Any] | None,
    ) -> str:
        lines = [
            (
                "Host validation rejected the rule. Repair the existing rule instead "
                "of repeating the whole site investigation."
            ),
            f"This is automatic repair round {round_number} of {limit}.",
            "",
            "Exact failure:",
            message,
        ]
        if validation:
            detail = str(validation.get("stop_detail") or "").strip()
            if detail and detail not in message:
                lines.extend(["", f"Validation detail: {detail}"])
            samples = validation.get("failure_samples") or []
            if isinstance(samples, list) and samples:
                lines.extend(["", "Failed sample URLs:"])
                for sample in samples[:5]:
                    if not isinstance(sample, dict):
                        continue
                    lines.append(
                        f"- {sample.get('url')}: {sample.get('reason')}"
                        + (
                            f" ({sample.get('detail')})"
                            if sample.get("detail")
                            else ""
                        )
                    )
        lines.extend(
            [
                "",
                "Required work:",
                "- Edit ../out/plan/rule.yaml only, plus evidence notes if needed.",
                "- Keep the same site, market, currency, scope and five core fields.",
                (
                    "- After editing, run `python check_rule.py` in `work/` and fix every "
                    "ERROR before you answer. The checker uses the host manifest loader, "
                    "selector preflight and the description audit over saved samples."
                ),
                (
                    "- If the message says `preset only accepts transforms`, remove every "
                    "key except `preset` and `transforms` from that fallback; do not add "
                    "`label`, `type` or `selector` to a preset."
                ),
                (
                    "- For a description-block gap, fix the `compose` parts or remove the "
                    "block from `audit.blocks`; audit the saved `work/samples/` pages "
                    "instead of re-fetching them."
                ),
                (
                    "- Every selector must compile under the same engine the "
                    "runtime uses: CSS under lxml/cssselect, XPath under "
                    "lxml.etree.XPath. XPath values are written as "
                    "`{xpath: '...'}` and require `schema_version: \"1.6\"` or later. "
                    "In particular, `:not(:first-of-type)` fails in lxml with "
                    "`*:first-of-type is not implemented`; use "
                    "`:nth-of-type(n+2)`, a class, or an attribute selector "
                    "instead."
                ),
                (
                    "- Inspect at most one product page for the fix; do not expand the "
                    "request budget. Reply briefly when the rule is updated."
                ),
            ]
        )
        return "\n".join(lines)

    def _mark_repair_finished(self, build_id: str, *, resolved: bool) -> None:
        rounds = self._repairs.get(build_id) or []
        if not rounds:
            self._repair_pending.discard(build_id)
            return
        if resolved and build_id not in self._repair_pending:
            # A successful manual continuation is not the auto-repair round's
            # result. Keep the round unresolved so the build page shows that
            # the user-supplied instruction, not the automatic round, fixed it.
            return
        self._repair_pending.discard(build_id)
        last = rounds[-1]
        last.setdefault("finished_at", utc_now())
        last["resolved"] = resolved


    def efficiency_report(self, build_id: str) -> dict[str, Any]:
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        if not record.workspace:
            return {
                "schema_version": 1,
                "build_id": build_id,
                "available": False,
                "reason": "workspace_unavailable",
                "llm_calls": 0,
            }
        workspace = Path(record.workspace)
        if not workspace.is_dir():
            return {
                "schema_version": 1,
                "build_id": build_id,
                "available": False,
                "reason": "workspace_unavailable",
                "llm_calls": 0,
            }
        cached = load_efficiency_report(workspace)
        trace_path = workspace / "out" / "trace.json"
        if cached is not None:
            report_path = (
                workspace / "out" / "evidence" / "agent-efficiency.json"
            )
            try:
                fresh = (
                    not trace_path.is_file()
                    or report_path.stat().st_mtime >= trace_path.stat().st_mtime
                )
            except OSError:
                fresh = False
            cached_version = cached.get("schema_version")
            if (
                isinstance(cached_version, int)
                and cached_version >= SCHEMA_VERSION
                and fresh
            ):
                return cached
        if not trace_path.is_file():
            return {
                "schema_version": 1,
                "build_id": build_id,
                "available": False,
                "reason": "trace_missing",
                "llm_calls": 0,
            }
        try:
            trace = json.loads(trace_path.read_text(encoding="utf-8"))
            task_path = workspace / "input" / "build-task.json"
            task_payload = (
                json.loads(task_path.read_text(encoding="utf-8"))
                if task_path.is_file()
                else {}
            )
            validation = (
                trace.get("validation") if isinstance(trace, dict) else None
            )
            report = build_efficiency_report(
                build_id=build_id,
                workspace=workspace,
                trace=trace if isinstance(trace, dict) else {},
                build_task=task_payload if isinstance(task_payload, dict) else {},
                validation=validation if isinstance(validation, dict) else None,
                record=record,
            )
            write_efficiency_report(workspace, report)
            return report
        except Exception:
            logger.exception("failed to compute agent efficiency report: %s", build_id)
            return {
                "schema_version": 1,
                "build_id": build_id,
                "available": False,
                "reason": "report_error",
                "llm_calls": 0,
            }

    def _trace_meta(self, build_id: str, workspace: str | None) -> dict[str, Any]:
        cached = self._trace_meta_cache.get(build_id)
        if cached is not None:
            return cached
        meta: dict[str, Any] = {}
        if workspace:
            path = Path(workspace) / "out" / "trace.json"
            if path.is_file():
                try:
                    trace = json.loads(path.read_text(encoding="utf-8"))
                    meta = {
                        "repairs": trace.get("repairs") or [],
                        "tokens": trace.get("tokens") or None,
                        "repair_limit": int(trace.get("repair_limit") or 0),
                        "reasoning_retained": bool(
                            trace.get("reasoning_retained")
                        ),
                    }
                except (OSError, json.JSONDecodeError):
                    meta = {}
        self._trace_meta_cache[build_id] = meta
        return meta

    def _cached_trace_timeline(
        self, build_id: str, path: Path
    ) -> tuple[list[dict[str, Any]], bool]:
        """Read the trace timeline once per file version.

        Live continuations normally use the full event log.  The trace copy is
        only merged when the event log looks partial, so this cache keeps that
        recovery path cheap while SSE polls every few hundred milliseconds.
        """
        try:
            stat = path.stat()
        except OSError:
            return [], False
        cached = self._trace_timeline_cache.get(build_id)
        if (
            cached is not None
            and cached[0] == stat.st_mtime_ns
            and cached[1] == stat.st_size
        ):
            return cached[2], cached[3]
        try:
            trace = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            trace = {}
        timeline, truncated = _trace_timeline(trace)
        self._trace_timeline_cache[build_id] = (
            stat.st_mtime_ns,
            stat.st_size,
            timeline,
            truncated,
        )
        return timeline, truncated

    def _write_trace(
        self,
        build_id: str,
        session: BuildSession,
        *,
        validation: dict[str, Any] | None = None,
        error: str | None = None,
    ) -> None:
        self._trace_meta_cache.pop(build_id, None)
        self._trace_timeline_cache.pop(build_id, None)
        export: dict[str, Any] | None = None
        try:
            client = getattr(self._service_for(build_id).adapter, "client", None)
        except KeyError:
            client = None
        if client is not None and session.session_id:
            try:
                export = client.export_session(session.session_id, sanitize=False)
            except Exception:
                logger.debug("session export failed", exc_info=True)
        events: list[dict[str, Any]] = []
        try:
            events = [event.to_dict() for event in self._service_for(build_id).event_log(build_id)]
        except KeyError:
            events = []
        capture_trace_reasoning = (
            self._trace_reasoning.get(build_id, False)
            and self.persist_reasoning_enabled
        )
        trace_settings = load_build_trace_settings(self.store)
        trace = build_trace(
            export,
            build_id=build_id,
            model=session.model,
            events=events,
            validation=validation,
            repairs=list(self._repairs.get(build_id, [])),
            repair_limit=self._repair_limits.get(build_id, 0),
            error=error,
            capture_reasoning=capture_trace_reasoning,
            reasoning_limit=int(trace_settings["reasoning_limit"]),
            reasoning_total_limit=int(trace_settings["reasoning_total_limit"]),
        )
        if not trace.get("messages") and not trace.get("tools"):
            # Cancelled or interrupted sessions may export no messages even
            # though session.ndjson has the full event log.  Persist a compact
            # fallback so failure evidence does not become empty.
            fallback_events = _workspace_events(session.workspace)
            fallback_timeline, _ = _live_timeline(
                fallback_events,
                reasoning_cap=int(trace_settings["reasoning_limit"]),
            )
            if not trace.get("tokens"):
                for event in reversed(fallback_events):
                    data = getattr(event, "data", {}) or {}
                    tokens = data.get("tokens")
                    if isinstance(tokens, dict) and tokens:
                        trace["tokens"] = tokens
                        cost = data.get("cost")
                        if type(cost) in {int, float}:
                            trace["cost"] = cost
                        break
            fallback_messages = [
                {
                    "created_at": item.get("created_at"),
                    "role": str(item.get("role") or "assistant"),
                    "text": str(item.get("text") or ""),
                }
                for item in fallback_timeline
                if item.get("kind") == "text" and item.get("text")
            ]
            fallback_reasoning = (
                [
                    {
                        "created_at": item.get("created_at"),
                        "text": str(item.get("text") or ""),
                    }
                    for item in fallback_timeline
                    if item.get("kind") == "reasoning" and item.get("text")
                ]
                if capture_trace_reasoning
                else []
            )
            fallback_tools = [
                {
                    "created_at": item.get("created_at"),
                    "name": str(item.get("name") or "unknown"),
                    "status": str(item.get("status") or ""),
                    "call_id": item.get("call_id"),
                }
                for item in fallback_timeline
                if item.get("kind") == "tool"
            ]
            if fallback_messages:
                trace["messages"] = fallback_messages
            if fallback_reasoning:
                trace["reasoning"] = fallback_reasoning
            if fallback_tools:
                trace["tools"] = fallback_tools
            counts = trace.setdefault("counts", {})
            counts["messages"] = len(fallback_messages)
            counts["reasoning_parts"] = len(fallback_reasoning)
            counts["reasoning_chars"] = sum(
                len(item["text"]) for item in fallback_reasoning
            )
            counts["tools"] = len(fallback_tools)
            counts["failed_tools"] = sum(
                1
                for item in fallback_tools
                if item.get("status") not in {"completed", "success", ""}
            )
            counts["by_tool"] = dict(
                sorted(Counter(item["name"] for item in fallback_tools).items())
            )
            if fallback_reasoning:
                trace["reasoning_retained"] = True
        out_dir = session.workspace.out_dir
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "trace.json").write_text(
            json.dumps(trace, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (out_dir / "trace.md").write_text(
            render_trace_markdown(trace),
            encoding="utf-8",
        )
        activity, _ = _trace_timeline(trace)
        activity_lines: list[str] = [
            json.dumps(
                {
                    "kind": "meta",
                    "build_id": build_id,
                    "model": trace.get("model"),
                    "tokens": trace.get("tokens"),
                    "cost": trace.get("cost"),
                    "reasoning_retained": bool(trace.get("reasoning_retained")),
                },
                ensure_ascii=False,
            )
        ]
        for item in activity:
            kind = str(item.get("kind") or "")
            line: dict[str, Any] = {
                "kind": kind,
                "ts": item.get("created_at"),
            }
            if kind == "tool":
                line.update(
                    {
                        "tool": item.get("name"),
                        "status": item.get("status"),
                        "call_id": item.get("call_id"),
                    }
                )
            else:
                line["text"] = str(item.get("text") or "")[:4000]
            activity_lines.append(json.dumps(line, ensure_ascii=False))
        (out_dir / "agent-activity.jsonl").write_text(
            "\n".join(activity_lines) + "\n",
            encoding="utf-8",
        )
        try:
            task_path = session.workspace.input_dir / "build-task.json"
            task_payload: dict[str, Any] = {}
            if task_path.is_file():
                try:
                    loaded = json.loads(task_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    loaded = {}
                if isinstance(loaded, dict):
                    task_payload = loaded
            report = build_efficiency_report(
                build_id=build_id,
                workspace=session.workspace.root,
                trace=trace,
                build_task=task_payload,
                validation=validation,
                record=self.store.get_build(build_id),
            )
            write_efficiency_report(session.workspace.root, report)
        except Exception:
            logger.exception("failed to write agent efficiency report: %s", build_id)
        # A summary may have been requested while the trace was being written;
        # drop that stale cache so the next read sees reasoning_retained.
        self._trace_meta_cache.pop(build_id, None)

    def _find_rule(self, session: BuildSession) -> Path:
        plan_dir = session.workspace.out_dir / "plan"
        preferred = plan_dir / "rule.yaml"
        if preferred.is_file():
            return preferred
        candidates = sorted(plan_dir.glob("*.yaml")) + sorted(plan_dir.glob("*.yml"))
        if not candidates:
            raise BuildError("agent did not write out/plan/rule.yaml")
        return candidates[0]

    def _install_rule(
        self,
        rule_path: Path,
        record: BuildRecord,
        counts: dict[str, Any],
        task_result: dict[str, Any],
    ) -> tuple[str, str, str, str, str, str]:
        payload = yaml.safe_load(rule_path.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise BuildError("rule manifest is not a mapping")
        package_rule = load_rule(rule_path)
        task_definition = (
            self.store.get_workbench_task_def(record.origin_task_id)
            if isinstance(record.origin_task_id, str) and record.origin_task_id
            else None
        )
        if (
            isinstance(record.origin_task_id, str)
            and record.origin_task_id
            and task_definition is None
        ):
            raise BuildError(
                f"build origin task is missing: {record.origin_task_id}"
            )
        if task_definition is not None:
            payload["rule_id"] = task_definition.rule_id
        payload["status"] = "candidate"
        payload["updated_at"] = utc_now()
        evidence = payload.get("evidence")
        if not isinstance(evidence, dict):
            evidence = {}
        evidence["host_validation"] = {
            "validated_at": utc_now(),
            "build_id": record.build_id,
            "valid_products": int(counts.get("valid_products") or 0),
            "failed_products": int(counts.get("failed_products") or 0),
            "stop_reason": task_result.get("stop_reason"),
            "outcome": task_result.get("outcome"),
            "currencies": task_result.get("currencies") or {},
            "proxy_configured": bool(record.proxy),
        }
        limitations = evidence.get("limitations")
        if not isinstance(limitations, list):
            limitations = []
        limitations.append(
            "Host validation is a bounded sample, not full-site or long-term coverage."
        )
        evidence["limitations"] = limitations
        payload["evidence"] = evidence

        rule_id = str(payload.get("rule_id") or "").strip()
        rule_version = str(payload.get("rule_version") or "").strip()
        if not rule_id or not rule_version:
            raise BuildError("rule_id and rule_version are required")
        previous = (
            task_definition
            if task_definition is not None
            else self.target_for_record(record)
        )
        existing = self.store.get_rule_version(rule_id, rule_version)
        if record.mode in {"repair", "rebuild"} and previous is not None and previous.rule_id:
            label = "rebuild" if record.mode == "rebuild" else "repair"
            if rule_id != previous.rule_id:
                raise BuildError(
                    f"{label} must keep the same rule_id: "
                    f"{previous.rule_id} != {rule_id}"
                )
            if rule_version == previous.rule_version and (
                existing is None or existing.source_build_id != record.build_id
            ):
                raise BuildError(
                    f"{label} must bump rule_version: "
                    f"{rule_id}@{rule_version} is already installed"
                )
        request = record.request if isinstance(record.request, dict) else {}
        base_rule_version = str(request.get("base_rule_version") or "")
        base_rule_path = str(request.get("base_rule_path") or "")
        if base_rule_version:
            parent_version = base_rule_version
            parent_path_name = base_rule_path
        else:
            parent_rule = (
                self.store.get_rule_version(
                    task_definition.rule_id, task_definition.rule_version
                )
                if task_definition is not None and task_definition.rule_version
                else self.store.get_site_rule(record.site_key)
            )
            parent_version = (
                parent_rule.rule_version
                if parent_rule is not None
                else (previous.rule_version if previous else None)
            )
            parent_path_name = (
                parent_rule.path
                if parent_rule is not None
                else (previous.rule_path if previous else None)
            )
        if existing is not None and existing.source_build_id == record.build_id:
            parent_version = existing.parent_version
            parent = (
                self.store.get_rule_version(rule_id, parent_version)
                if parent_version
                else None
            )
            parent_path_name = parent.path if parent else None
        parent_payload: Any = None
        if parent_path_name:
            parent_path = self.rules_dir / parent_path_name
            try:
                parent_payload = yaml.safe_load(
                    parent_path.read_text(encoding="utf-8")
                )
            except (OSError, yaml.YAMLError):
                logger.warning(
                    "parent rule is not readable; skipping field diff: %s",
                    parent_path_name,
                    exc_info=True,
                )
        change_summary = build_change_summary(
            parent_payload,
            payload,
            rule_id=rule_id,
            rule_version=rule_version,
            parent_version=parent_version,
        )
        if existing is not None:
            if existing.source_build_id == record.build_id:
                existing_path = self.rules_dir / existing.path
                if not existing_path.is_file():
                    raise BuildError(
                        f"existing rule version file is missing: {existing.path}"
                    )
                existing_payload = yaml.safe_load(
                    existing_path.read_text(encoding="utf-8")
                )
                if _stable_rule_payload(existing_payload) != _stable_rule_payload(
                    payload
                ):
                    raise BuildError(
                        "rule version content changed without bumping rule_version: "
                        f"{rule_id}@{rule_version}"
                    )
                return (
                    rule_id,
                    rule_version,
                    existing.path,
                    existing.sha256,
                    existing.package_sha256
                    or load_rule(self.rules_dir / existing.path).package_sha256,
                    change_summary,
                )
            raise BuildError(
                f"rule version already exists: {rule_id}@{rule_version}"
            )
        self.rules_dir.mkdir(parents=True, exist_ok=True)
        if task_definition is not None:
            install_root = self.rules_dir / "tasks" / str(record.origin_task_id)
            install_root.mkdir(parents=True, exist_ok=True)
            base = _safe_filename(rule_version)
        else:
            install_root = self.rules_dir
            base = f"{_safe_filename(rule_id)}-{_safe_filename(rule_version)}"
        if package_rule.kind == "hybrid":
            target_dir = install_root / base
            if target_dir.exists():
                if record.mode in {"repair", "rebuild"}:
                    raise BuildError(
                        f"rule package already exists: {rule_id}@{rule_version}"
                    )
                target_dir = install_root / f"{base}-{record.build_id}"
            target_dir.mkdir(parents=True)
            target = target_dir / "rule.yaml"
            for source in package_rule.package_files():
                if source.resolve() == package_rule.path.resolve():
                    continue
                relative = source.relative_to(package_rule.path.parent.resolve())
                destination = target_dir / relative
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, destination)
        else:
            target = install_root / f"{base}.yaml"
            if target.exists():
                if record.mode in {"repair", "rebuild"}:
                    raise BuildError(
                        f"rule version already exists: {rule_id}@{rule_version}"
                    )
                target = install_root / f"{base}-{record.build_id}.yaml"
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        os.replace(temporary, target)
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        installed_rule = load_rule(target)
        package_digest = installed_rule.package_sha256
        rule_name = target.relative_to(self.rules_dir).as_posix()
        self.store.create_rule_version(
            RuleVersion(
                rule_id=rule_id,
                rule_version=rule_version,
                sha256=digest,
                package_sha256=package_digest,
                path=rule_name,
                status="candidate",
                parent_version=parent_version,
                source_build_id=record.build_id,
                source_feedback_id=record.feedback_id,
                created_at=utc_now(),
            )
        )
        return rule_id, rule_version, rule_name, digest, package_digest, change_summary

    def _record_failure(
        self, build_id: str, message: str, *, error_class: str | None = None
    ) -> None:
        record = self.store.get_build(build_id)
        if record is None or record.state in TERMINAL_BUILD_STATES:
            return
        self.store.update_build(
            build_id,
            state="FINISHED",
            outcome="failed",
            error=message,
            error_class=error_class,
            finished_at=utc_now(),
        )
        self._release_feedback(build_id, message)

    def _release_feedback(self, build_id: str, note: str) -> None:
        """Return linked repair feedback to TRIAGED when its build ends early."""
        record = self.store.get_build(build_id)
        if record is None or record.mode != "repair":
            return
        for feedback in self._linked_feedbacks(record):
            if feedback.status != "REPAIRING":
                continue
            self.store.update_feedback(
                feedback.feedback_id,
                status="TRIAGED",
                triage_note=note[:2000],
            )

    def _linked_feedbacks(self, record: BuildRecord) -> list[Any]:
        """Return the feedback records merged into one repair build."""
        ids = list(record.feedback_ids or [])
        if record.feedback_id and record.feedback_id not in ids:
            ids.insert(0, record.feedback_id)
        feedbacks = []
        for feedback_id in ids:
            feedback = self.store.get_feedback(feedback_id)
            if feedback is not None:
                feedbacks.append(feedback)
        return feedbacks

    def _repair_context(self, build_id: str) -> dict[str, Any] | None:
        record = self.store.get_build(build_id)
        if record is None or not record.workspace:
            return None
        path = Path(record.workspace) / "input" / "repair-context.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        return payload if isinstance(payload, dict) else None

    def _close_session(self, build_id: str) -> None:
        try:
            self._service_for(build_id).close(build_id)
        except Exception:
            logger.debug("build session close failed", exc_info=True)

    # ------------------------------------------------------------------ reads
    @property
    def dependency_installer_configured(self) -> bool:
        return bool(
            self.dependency_policy.build_python
            and self.dependency_policy.installers
        )

    def _descriptor_for(self, harness_id: str | None) -> HarnessDescriptor:
        if harness_id and harness_id == self.harness_id:
            return self._harness_descriptor
        return harness_descriptor(harness_id)

    def session_link(self, build_id: str) -> dict[str, Any]:
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        session_id = record.session_id
        if not session_id:
            return {
                "session_id": None,
                "url": None,
                "available": False,
                "reason": "NO_SESSION",
            }
        if record.state == "CANCELLED":
            return {
                "session_id": session_id,
                "url": None,
                "available": False,
                "reason": "SESSION_DELETED",
            }
        descriptor = self._descriptor_for(record.harness_id)
        if not descriptor.capabilities.session_link:
            return {
                "session_id": session_id,
                "url": None,
                "available": False,
                "reason": "UNSUPPORTED",
            }
        provider = find_harness_provider(record.harness_id)
        url = (
            provider.session_link(
                SessionRef(
                    harness_id=record.harness_id,
                    session_id=session_id,
                )
            )
            if provider is not None
            else None
        )
        if not url:
            try:
                adapter = self._service_for(build_id).adapter
            except KeyError:
                adapter = None
            link = getattr(adapter, "session_link", None) if adapter else None
            if callable(link):
                url = link(build_id)
        if not url:
            return {
                "session_id": session_id,
                "url": None,
                "available": False,
                "reason": "WEB_UNAVAILABLE",
            }
        return {
            "session_id": session_id,
            "url": url,
            "available": True,
            "reason": None,
        }

    @staticmethod
    def _display_status(
        record: BuildRecord, session: BuildSession | None
    ) -> tuple[str, str | None]:
        if session is None:
            return record.state, record.outcome
        if record.state in TERMINAL_BUILD_STATES:
            return record.state, record.outcome or session.outcome
        if session.state in TERMINAL_BUILD_STATES:
            # The host can still be validating and installing the rule.
            return ("VALIDATING" if session.state == "FINISHED" else session.state), None
        return session.state, session.outcome

    def display_status(self, record: BuildRecord) -> tuple[str, str | None]:
        """Resolve status from an already loaded build and its live session."""
        return self._display_status(record, self._session(record.build_id))

    def summary(self, build_id: str) -> dict[str, Any]:
        """Return the list-friendly build state without events or full validation.

        The full ``describe`` payload is deliberately large: it includes
        events, pending approvals, validation samples, repairs and trace
        metadata.  Lists that only need a status badge should use this method
        instead, then load one full build when the operator opens it.
        """
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        state, outcome = self.display_status(record)
        queue_position: int | None = None
        if state == "QUEUED":
            queued = self.store.list_builds(
                states={"QUEUED"}, limit=500, oldest_first=True
            )
            for index, item in enumerate(queued, 1):
                if item.build_id == build_id:
                    queue_position = index
                    break
        origin_node = (
            self.store.get_workbench_node(record.origin_task_id)
            if record.origin_task_id
            else None
        )
        validation = (
            record.validation if isinstance(record.validation, dict) else {}
        )
        validation_status = str(validation.get("status") or "").strip()
        return {
            "build_id": record.build_id,
            "site_key": record.site_key,
            "origin_task_id": record.origin_task_id,
            "origin_task": (
                {"node_id": origin_node.node_id, "name": origin_node.name}
                if origin_node is not None
                else None
            ),
            "state": state,
            "outcome": outcome,
            "queue_position": queue_position,
            "mode": record.mode,
            "session_id": record.session_id,
            "workspace": record.workspace,
            "reasoning_capture_enabled": self.reasoning_capture_enabled,
            "error": record.error,
            "rule": (
                {
                    "rule_id": record.rule_id,
                    "rule_version": record.rule_version,
                    "path": record.rule_path,
                }
                if record.rule_id
                else None
            ),
            "source_rule": (
                {
                    "rule_version": record.source_rule_version,
                    "sha256": record.source_rule_sha256,
                }
                if record.source_rule_version
                else None
            ),
            "candidate_rule": (
                {
                    "rule_version": record.target_rule_version,
                    "sha256": record.target_rule_sha256,
                }
                if record.target_rule_version
                else None
            ),
            "validation": (
                {"status": validation_status} if validation_status else None
            ),
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
        }

    def describe(self, build_id: str, *, event_limit: int = 30) -> dict[str, Any]:
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        session = self._session(build_id)
        state, outcome = self._display_status(record, session)
        continuations = self.store.list_build_continuations(build_id)
        latest_continuation = continuations[0] if continuations else None
        turn_started_at = (
            latest_continuation.created_at
            if latest_continuation is not None
            else record.started_at
        )
        turn_elapsed_seconds = _seconds_since(
            turn_started_at,
            end=record.finished_at if record.state in TERMINAL_BUILD_STATES else None,
        )
        queue_position: int | None = None
        if state == "QUEUED":
            queued = self.store.list_builds(
                states={"QUEUED"}, limit=500, oldest_first=True
            )
            for index, item in enumerate(queued, 1):
                if item.build_id == build_id:
                    queue_position = index
                    break
        events: list[dict[str, Any]] = []
        pending_permissions: list[dict[str, Any]] = []
        pending_dependencies: list[str] = []
        pending_dependency_requests: list[dict[str, Any]] = []
        if session is not None:
            try:
                events = [
                    event.to_dict()
                    for event in self._service_for(build_id).event_log(build_id)
                    if event.type != "reasoning_event"
                ][-max(1, event_limit) :]
            except KeyError:
                events = []
            try:
                pending_permissions = self._service_for(build_id).list_permissions(build_id)
            except Exception:
                logger.debug("permission read failed", exc_info=True)
                pending_permissions = []
            try:
                pending_dependencies = self._service_for(build_id).pending_dependency_ids(build_id)
            except Exception:
                logger.debug("dependency read failed", exc_info=True)
                pending_dependencies = []
            try:
                pending_dependency_requests = (
                    self._service_for(build_id).pending_dependency_requests(build_id)
                )
            except Exception:
                logger.debug("dependency detail read failed", exc_info=True)
                pending_dependency_requests = []
        else:
            events = self._read_events(record.workspace, limit=max(1, event_limit))
        repair_limit = self._repair_limits.get(build_id)
        repairs = list(self._repairs.get(build_id, []))
        request = dict(record.request or {})
        trace_meta = self._trace_meta(build_id, record.workspace)
        if repair_limit is None:
            repair_limit = int(trace_meta.get("repair_limit") or 0)
            if not trace_meta and request.get("repair_rounds") is not None:
                repair_limit = int(request.get("repair_rounds") or 0)
        if not repairs:
            repairs = list(trace_meta.get("repairs") or [])
        return {
            "build_id": record.build_id,
            "site_key": record.site_key,
            "origin_task_id": record.origin_task_id,
            "origin_task": (
                {
                    "node_id": origin_node.node_id,
                    "name": origin_node.name,
                }
                if record.origin_task_id
                and (origin_node := self.store.get_workbench_node(record.origin_task_id))
                is not None
                else None
            ),
            "state": state,
            "outcome": outcome,
            "queue_position": queue_position,
            "mode": record.mode,
            "harness": self._descriptor_for(record.harness_id).to_dict(),
            "capabilities": self._descriptor_for(
                record.harness_id
            ).capabilities.to_dict(),
            "workspace": record.workspace,
            "session_id": record.session_id,
            "recoverable": bool(
                state == "FINISHED"
                and outcome in {"failed", "interrupted"}
                and record.session_id
                and record.workspace
                and Path(record.workspace).is_dir()
            ),
            "model": record.model,
            "onboarding_budget": (
                {key: request.get(key) for key in (
                    "max_seconds", "max_input_tokens", "max_output_tokens",
                )}
                if request.get("auto_collect") else None
            ),
            "token_usage": (
                self._trace_meta(build_id, record.workspace).get("tokens")
                if record.state in TERMINAL_BUILD_STATES else None
            ),
            "proxy": _mask_proxy(record.proxy),
            "proxy_configured": bool(record.proxy),
            "error": record.error,
            "rule": (
                {
                    "rule_id": record.rule_id,
                    "rule_version": record.rule_version,
                    "path": record.rule_path,
                }
                if record.rule_id
                else None
            ),
            "feedback_id": record.feedback_id,
            "feedback_ids": list(record.feedback_ids or []),
            "parent_build_id": record.parent_build_id,
            "build_assist": bool(request.get("build_assist")),
            "context_mode": (
                record.request.get("context_mode")
                if isinstance(record.request, dict)
                else None
            ),
            "context_source_build_id": (
                record.request.get("context_source_build_id")
                if isinstance(record.request, dict)
                else None
            ),
            "context_source_session_id": (
                record.request.get("context_source_session_id")
                if isinstance(record.request, dict)
                else None
            ),
            "feedbacks": [
                {
                    "feedback_id": feedback.feedback_id,
                    "task_id": feedback.task_id,
                    "status": feedback.status,
                    "category": feedback.category,
                    "expectation": feedback.expectation,
                    "applies_to": feedback.applies_to,
                    "rerun_task_id": feedback.rerun_task_id,
                    "resolution": feedback.resolution,
                    "rule_id": feedback.rule_id,
                    "rule_version": feedback.rule_version,
                }
                for feedback in self._linked_feedbacks(record)
            ],
            "source_rule": (
                {
                    "rule_version": record.source_rule_version,
                    "sha256": record.source_rule_sha256,
                }
                if record.source_rule_version
                else None
            ),
            "candidate_rule": (
                {
                    "rule_version": record.target_rule_version,
                    "sha256": record.target_rule_sha256,
                }
                if record.target_rule_version
                else None
            ),
            "error_class": record.error_class,
            "change_summary": record.change_summary,
            "validation": record.validation,
            "continuations": [
                {
                    "request_id": item.request_id,
                    "state": item.state,
                    "message_chars": item.message_chars,
                    "error": item.error,
                    "created_at": item.created_at,
                }
                for item in continuations
            ],
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "started_at": record.started_at,
            "finished_at": record.finished_at,
            "elapsed_seconds": _seconds_since(
                record.started_at,
                end=record.finished_at if record.state in TERMINAL_BUILD_STATES else None,
            ),
            "turn_started_at": turn_started_at,
            "turn_elapsed_seconds": turn_elapsed_seconds,
            "events": events,
            "pending_permissions": pending_permissions,
            "pending_dependencies": pending_dependencies,
            "pending_dependency_requests": pending_dependency_requests,
            "dependency_installer_configured": self.dependency_installer_configured,
            "trace_available": (
                bool(record.workspace)
                and (Path(record.workspace) / "out" / "trace.json").is_file()
            ),
            "harness_log_available": (
                bool(record.workspace)
                and (Path(record.workspace) / "logs" / "opencode.log").is_file()
            ),
            "reasoning_capture_enabled": self.reasoning_capture_enabled,
            "reasoning_live": bool(self._trace_reasoning.get(build_id, False)),
            "reasoning_retained": bool(trace_meta.get("reasoning_retained")),
            "repair_limit": repair_limit,
            "repair_round": len(repairs),
            "repairs": repairs,
            "archive": self._archive_configs.get(build_id)
            or (
                dict(request["archive"])
                if isinstance(request.get("archive"), dict)
                else None
            ),
            "archive_stats": self._archive_stats.get(build_id),
            "catalog": self._catalog_configs.get(build_id)
            or (
                dict(request["catalog"])
                if isinstance(request.get("catalog"), dict)
                else None
            ),
        }

    def harness_log(self, build_id: str) -> Path:
        """Return the persisted OpenCode server log for one build."""

        record = self.store.get_build(build_id)
        if record is None or not record.workspace:
            raise KeyError(f"unknown build workspace: {build_id}")
        path = Path(record.workspace) / "logs" / "opencode.log"
        if not path.is_file():
            raise KeyError(f"harness log is not available: {build_id}")
        return path

    def visual_file(self, build_id: str, filename: str) -> tuple[Path, str]:
        """Resolve one visual-evidence image without leaving its directory."""

        record = self.store.get_build(build_id)
        if record is None or not record.workspace:
            raise KeyError(f"unknown build workspace: {build_id}")
        root = Path(record.workspace) / "out" / "evidence" / "visual"
        if not root.is_dir():
            raise KeyError("visual evidence directory is missing")
        if not filename or filename != filename.strip():
            raise KeyError("invalid visual filename")
        if "\\" in filename or "\x00" in filename:
            raise KeyError("invalid visual filename")
        relative = Path(filename)
        if (
            relative.is_absolute()
            or relative.drive
            or not relative.name
            or relative.name in {".", ".."}
            or ".." in relative.parts
        ):
            raise KeyError("invalid visual filename")
        path = (root / relative).resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError as exc:
            raise KeyError("visual file is outside the evidence directory") from exc
        suffix = path.suffix.casefold()
        if not path.is_file() or suffix not in VISUAL_IMAGE_SUFFIXES:
            raise KeyError("visual file not found")
        try:
            if path.stat().st_size > VISUAL_MAX_BYTES:
                raise KeyError("visual file is too large")
        except OSError as exc:
            raise KeyError("visual file is not readable") from exc
        return path, VISUAL_IMAGE_TYPES[suffix]

    def build_image(self, build_id: str, relative_path: str) -> tuple[Path, str]:
        """Resolve a workspace image used by a timeline tool action."""

        record = self.store.get_build(build_id)
        if record is None or not record.workspace:
            raise KeyError(f"unknown build workspace: {build_id}")
        root = Path(record.workspace)
        if (
            not relative_path
            or Path(relative_path).is_absolute()
            or ".." in Path(relative_path).parts
        ):
            raise KeyError("invalid workspace image path")
        path = _workspace_image(root, relative_path, base=root)
        if path is None:
            raise KeyError("workspace image not found")
        return path, VISUAL_IMAGE_TYPES[path.suffix.casefold()]

    @staticmethod
    def _event_log_starts_build(events: list[Any]) -> bool:
        if not events:
            return False
        return getattr(events[0], "type", "") in {"build_created", "build_forked"}

    def messages(self, build_id: str, *, limit: int = 80) -> dict[str, Any]:
        """Return visible output from the live stream or the finished trace.

        A finished build reads the sanitized trace so the UI gets complete
        assistant messages rather than token deltas.  A running build prefers
        the event log even when an older trace already exists; otherwise a
        continuation would keep showing the previous turn until the new trace
        is written at the end.
        """
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        visual_evidence = _visual_payload(record)
        attribute_audit = _attribute_payload(record)
        events: list[Any] = []
        try:
            events = self._service_for(build_id).event_log(build_id)
        except KeyError:
            events = []
        if not events and record.workspace:
            events = _workspace_events(
                BuildWorkspace(root=Path(record.workspace), build_id=build_id)
            )
        trace_path = (
            Path(record.workspace) / "out" / "trace.json"
            if record.workspace
            else None
        )
        trace_settings = load_build_trace_settings(self.store)
        reasoning_cap = int(trace_settings["reasoning_limit"])
        active = record.state not in TERMINAL_BUILD_STATES
        if active and events:
            timeline, timeline_truncated = _live_timeline(
                events,
                reasoning_cap=reasoning_cap,
            )
            if (
                trace_path is not None
                and trace_path.is_file()
                and not self._event_log_starts_build(events)
            ):
                # The log may have been trimmed or restored without its first
                # events.  Keep the old trace turns in front of the new stream.
                history, history_truncated = self._cached_trace_timeline(
                    build_id, trace_path
                )
                timeline = _merge_timeline_prefix(history, timeline)
                timeline_truncated = (
                    timeline_truncated
                    or history_truncated
                    or len(timeline) > TIMELINE_LIMIT
                )
                timeline = timeline[-TIMELINE_LIMIT:]
            prompts = self._prompt_timeline(record)
            timeline, prompts_truncated = self._merge_prompt_timeline(
                timeline, prompts
            )
            timeline_truncated = timeline_truncated or prompts_truncated
            _timeline_images(record, timeline)
            messages = _timeline_text_items(timeline, limit=limit)
            reasoning = _timeline_reasoning_items(timeline, limit=limit)
            return {
                "build_id": build_id,
                "state": record.state,
                "live": True,
                "messages": self._clean_display_items(messages),
                "reasoning": self._clean_display_items(reasoning),
                "reasoning_retained": bool(reasoning),
                "timeline": self._clean_display_items(timeline),
                "timeline_truncated": timeline_truncated,
                "visual_evidence": visual_evidence,
                "attribute_audit": attribute_audit,
                "truncated": any(
                    bool((event.data or {}).get("truncated")) for event in events
                ),
            }
        if trace_path is not None and trace_path.is_file():
            try:
                trace = json.loads(trace_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                trace = {}
            timeline, timeline_truncated = _trace_timeline(trace)
            if not trace.get("reasoning_retained") and events:
                live_timeline, _ = _live_timeline(
                    events,
                    reasoning_cap=reasoning_cap,
                )
                merged = _merge_reasoning_timeline(timeline, live_timeline)
                if merged is not timeline:
                    timeline_truncated = (
                        timeline_truncated or len(merged) > TIMELINE_LIMIT
                    )
                    timeline = merged[-TIMELINE_LIMIT:]
            if not timeline and record.workspace:
                # A cancelled or interrupted build may have an empty export
                # even though the workspace event log is complete.  Keep the
                # timeline observable instead of showing an empty panel.
                fallback_events = _workspace_events(
                    BuildWorkspace(root=Path(record.workspace), build_id=build_id)
                )
                fallback_timeline, fallback_truncated = _live_timeline(
                    fallback_events,
                    reasoning_cap=reasoning_cap,
                )
                if fallback_timeline:
                    timeline = fallback_timeline
                    timeline_truncated = fallback_truncated
                    if not trace.get("messages"):
                        trace["messages"] = [
                            {
                                "created_at": item.get("created_at"),
                                "text": str(item.get("text") or ""),
                                "role": "assistant",
                            }
                            for item in fallback_timeline
                            if item.get("kind") == "text" and item.get("text")
                        ]
            prompts = self._prompt_timeline(record)
            timeline, prompts_truncated = self._merge_prompt_timeline(
                timeline, prompts
            )
            timeline_truncated = timeline_truncated or prompts_truncated
            _timeline_images(record, timeline)
            return {
                "build_id": build_id,
                "state": record.state,
                "live": False,
                "messages": self._clean_display_items(
                    (trace.get("messages") or [])[-limit:]
                ),
                "reasoning": self._clean_display_items(
                    (trace.get("reasoning") or [])[-limit:]
                ),
                "reasoning_retained": bool(trace.get("reasoning_retained")),
                "timeline": self._clean_display_items(timeline),
                "timeline_truncated": timeline_truncated,
                "visual_evidence": visual_evidence,
                "attribute_audit": attribute_audit,
                "truncated": False,
            }
        timeline, timeline_truncated = _live_timeline(
            events,
            reasoning_cap=reasoning_cap,
        )
        prompts = self._prompt_timeline(record)
        timeline, prompts_truncated = self._merge_prompt_timeline(
            timeline, prompts
        )
        timeline_truncated = timeline_truncated or prompts_truncated
        _timeline_images(record, timeline)
        messages = _timeline_text_items(timeline, limit=limit)
        reasoning = _timeline_reasoning_items(timeline, limit=limit)
        return {
            "build_id": build_id,
            "state": record.state,
            "live": record.state != "QUEUED",
            "messages": self._clean_display_items(messages),
            "reasoning": self._clean_display_items(reasoning),
            "reasoning_retained": bool(reasoning),
            "timeline": self._clean_display_items(timeline),
            "timeline_truncated": timeline_truncated,
            "visual_evidence": visual_evidence,
            "attribute_audit": attribute_audit,
            "truncated": any(
                bool((event.data or {}).get("truncated")) for event in events
            ),
        }

    def _read_events(self, workspace: str | None, *, limit: int) -> list[dict[str, Any]]:
        if not workspace:
            return []
        path = Path(workspace) / "out" / "session.ndjson"
        if not path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        try:
            for line in path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                try:
                    item = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(item, dict) and item.get("type") != "reasoning_event":
                    rows.append(item)
        except OSError:
            return []
        return rows[-limit:]

    # ---------------------------------------------------------------- control
    def _prepare_continue(self, build_id: str) -> BuildRecord:
        """Validate, reserve and mark one finished build as a running turn.

        Session re-attachment and the model prompt can take seconds when an
        OpenCode server has to start.  Keep that slow part out of the HTTP
        acknowledgement so the composer does not stay in "sending" for the whole
        startup; the background runner reports failures through build and
        continuation state.
        """
        record = self.store.get_build(build_id)
        if record is None:
            raise BuildError(f"unknown build: {build_id}")
        if record.state != "FINISHED":
            raise BuildError(
                f"build {build_id} is {record.state}; only finished builds can continue"
            )
        if not record.session_id or not record.workspace:
            raise BuildError(
                "build session is no longer available; start a new build instead"
            )
        if record.request:
            self._hydrate_request(record)
        # A manual continuation is a new budget segment.  Keep the original
        # conversation and samples, but do not immediately re-hit the old
        # wall-clock limit; explicit larger budgets are preserved.
        request = dict(record.request or {})
        extended = False
        for key in ("max_seconds", "max_total_seconds"):
            raw = request.get(key)
            try:
                current = int(raw) if raw is not None else 0
            except (TypeError, ValueError):
                current = 0
            if current < DEFAULT_BUILD_SECONDS:
                request[key] = DEFAULT_BUILD_SECONDS
                extended = True
        if extended:
            record.request = request
            self.store.update_build(build_id, request=request)
        # The finalizer releases the slot just after it writes FINISHED.  Give
        # that hand-off a short, bounded window so a continue issued from the
        # finished-state UI does not race the watcher.
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            with self._lock:
                if build_id not in self._active:
                    break
            time.sleep(0.05)
        with self._lock:
            if build_id in self._active:
                raise BuildError(f"build {build_id} already has an active watcher")
            if len(self._active) >= self.max_concurrent:
                raise BuildError(f"another build is still active: {next(iter(self._active))}")
            active = self.store.list_builds(
                site_key=record.site_key, states=ACTIVE_BUILD_STATES, limit=1,
            )
            if active:
                raise BuildError(f"site already has an active build: {active[0].build_id}")
            self._reserve_slot(record)
        # Manual continuation is outside the automatic repair budget. If the
        # last auto-repair round failed, keep it visibly unresolved and let the
        # continuation record explain how the build eventually succeeded.
        self._repair_pending.discard(build_id)
        self._recovered_finalize.discard(build_id)
        rounds = self._repairs.get(build_id) or []
        if rounds:
            rounds[-1].setdefault("finished_at", utc_now())
            rounds[-1]["resolved"] = False
        self.store.update_build(
            build_id,
            state="RUNNING",
            outcome=None,
            error=None,
            error_class=None,
            finished_at=None,
            validation={},
            change_summary={},
        )
        self._repair_limits.setdefault(build_id, self.max_repair_rounds)
        return record

    def _run_continue(
        self,
        record: BuildRecord,
        message: str,
        *,
        continuation_id: str | None = None,
    ) -> None:
        build_id = record.build_id
        try:
            session = self._ensure_build_session(record)
            session.workspace.set_paused(False)
            self._service_for(build_id).continue_after_finish(build_id, message)
        except Exception as exc:
            self._release_slot(build_id)
            self._drain_queue()
            text = (
                "build session is no longer available; start a new build "
                f"instead ({type(exc).__name__}: {exc})"
            )
            self.store.update_build(
                build_id,
                state="FINISHED",
                outcome="failed",
                error=text,
                error_class="session",
                finished_at=utc_now(),
            )
            if continuation_id:
                try:
                    self.store.update_build_continuation(
                        continuation_id, state="FAILED", error=text[:2000]
                    )
                except ValueError:
                    logger.debug(
                        "could not mark continuation failed: %s", continuation_id
                    )
            raise BuildError(text) from exc
        self._start_watcher(build_id)

    def continue_session(self, build_id: str, message: str) -> dict[str, Any]:
        """Continue a finished build session synchronously.

        Used by direct callers and tests.  The Web API uses
        :meth:`continue_session_async` so a slow server start does not block the
        202 response.
        """
        record = self._prepare_continue(build_id)
        self._run_continue(record, message)
        return self.describe(build_id)

    def continue_session_async(
        self,
        build_id: str,
        message: str,
        *,
        continuation_id: str | None = None,
    ) -> dict[str, Any]:
        """Acknowledge a continuation quickly and attach in the background."""
        record = self._prepare_continue(build_id)
        described = self.describe(build_id)

        def run() -> None:
            try:
                self._run_continue(
                    record,
                    message,
                    continuation_id=continuation_id,
                )
            except Exception:
                logger.warning(
                    "background build continuation failed for %s",
                    build_id,
                    exc_info=True,
                )

        thread = threading.Thread(
            target=run,
            name=f"build-continue-{build_id}",
            daemon=True,
        )
        thread.start()
        return described

    def interject(self, build_id: str, message: str) -> dict[str, Any]:
        """Attach a user message to a paused build and resume it.

        The running-turn composer stays locked until the operator pauses.  Once
        the build is PAUSING or PAUSED, this path resumes the session and sends
        the message as a new prompt.  Pending approvals are deliberately not
        auto-approved here; resolve them first.
        """
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        if record.state not in {"PAUSING", "PAUSED"}:
            raise BuildError(
                f"build {build_id} is {record.state}; pause it before interjecting"
            )
        if not record.session_id or not record.workspace:
            raise BuildError(
                "build session is no longer available; start a new build instead"
            )
        described = self.describe(build_id)
        if (
            described.get("pending_permissions")
            or described.get("pending_dependencies")
            or described.get("pending_dependency_requests")
        ):
            raise BuildError("resolve pending approvals before interjecting")
        service = self._service_for(build_id)
        service.resume(build_id)
        try:
            service.send_prompt(build_id, message)
        except Exception:
            try:
                service.pause(build_id)
            except Exception:
                logger.debug("re-pause after interject failure failed", exc_info=True)
            raise
        return self.describe(build_id)

    def pause(self, build_id: str) -> dict[str, Any]:
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        if record.state == "QUEUED":
            raise BuildError(
                "queued build has not started; cancel it or wait for the slot"
            )
        session = self._service_for(build_id).pause(build_id)
        self.store.update_build(build_id, state=session.state)
        return self.describe(build_id)

    def resume(self, build_id: str) -> dict[str, Any]:
        record = self.store.get_build(build_id)
        if record is None:
            raise KeyError(f"unknown build: {build_id}")
        if record.state == "QUEUED":
            raise BuildError(
                "queued build has not started; cancel it or wait for the slot"
            )
        session = self._service_for(build_id).resume(build_id)
        self.store.update_build(build_id, state=session.state)
        return self.describe(build_id)

    def stop(self, build_id: str) -> dict[str, Any]:
        """Interrupt the current turn but keep the conversation to continue later.

        This is the operator-facing "stop" action: it detaches the remote turn
        (interrupt + reject stale approvals) without deleting the OpenCode
        session, releases the slot and records ``FINISHED``/``interrupted`` so
        :meth:`continue_session` can pick the same build back up.  Explicit
        :meth:`cancel` keeps its delete-the-session semantics and stays a
        separate action.
        """
        with self._install_lock:
            record = self.store.get_build(build_id)
            if record is None:
                raise KeyError(f"unknown build: {build_id}")
            if record.state in TERMINAL_BUILD_STATES:
                raise BuildError(
                    f"build {build_id} is {record.state}; already finished"
                )
            if record.state == "VALIDATING":
                raise BuildError(
                    "agent already finished; host validation is running"
                )
            if record.state not in {"RUNNING", "PAUSING", "PAUSED"}:
                raise BuildError(
                    f"build {build_id} is {record.state}; nothing to stop yet"
                )
            session = self._session(build_id)
            if session is None or not record.session_id or not record.workspace:
                raise BuildError(
                    "build session is no longer available; start a new build instead"
                )
            message = "已停止本轮；会话已保留，可在构建详情继续"
            # Mark the record terminal before interrupting so the watcher sees a
            # terminal state and never finalizes this as failed validation.
            self.store.update_build(
                build_id,
                state="FINISHED",
                outcome="interrupted",
                error=message,
                error_class="user_stop",
                finished_at=utc_now(),
            )
            try:
                self._service_for(build_id).detach(build_id)
            except Exception as exc:  # noqa: BLE001 - stop boundary
                logger.warning(
                    "build stop detach failed for %s: %s", build_id, exc
                )
            self._release_feedback(build_id, message)
            self._write_trace(build_id, session, error=message)
        # The watcher sees the terminal record or session and releases the slot;
        # do not release it here, or an adapter-owned server could be stopped
        # before the trace export above.
        return self.describe(build_id)

    def cancel(self, build_id: str) -> dict[str, Any]:
        with self._install_lock:
            record = self.store.get_build(build_id)
            if record is None:
                raise KeyError(f"unknown build: {build_id}")
            if record.state in TERMINAL_BUILD_STATES:
                return self.describe(build_id)
            session = self._session(build_id)
            if session is not None:
                session = self._service_for(build_id).cancel(build_id)
            self._cancel_record(record)
            if session is not None:
                self._write_trace(build_id, session, error="build was cancelled")
                self._close_session(build_id)
        self._drain_queue()
        return self.describe(build_id)

    def reply_permission(
        self,
        build_id: str,
        request_id: str,
        decision: str,
        *,
        message: str | None = None,
    ) -> dict[str, Any]:
        self._service_for(build_id).reply_permission(
            build_id,
            request_id,
            decision,
            message=message,
        )
        return self.describe(build_id)

    def reply_dependency(
        self,
        build_id: str,
        request_id: str,
        decision: str,
        *,
        message: str | None = None,
    ) -> dict[str, Any]:
        self._service_for(build_id).reply_dependency(
            build_id,
            request_id,
            decision,
            message=message,
        )
        return self.describe(build_id)

    # -------------------------------------------------------------- lifecycle
    def _read_workspace_result(self, record: BuildRecord) -> dict[str, Any]:
        if not record.workspace:
            return {}
        path = Path(record.workspace) / "out" / "result.json"
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def reconcile(self) -> list[str]:
        """Recover builds left active by a previous service process.

        Conversations are persistent in OpenCode storage, so the host does
        not delete them on restart.  A build whose agent had already finished
        is revalidated and installed without a model call.  Other active
        builds become ``FINISHED`` / ``interrupted`` and can be continued
        explicitly from the build page; they do not hold the queue slot.
        """
        if self.read_only:
            return []
        interrupted: list[str] = []
        for record in self.store.list_builds(states=RUNNING_BUILD_STATES, limit=None, oldest_first=True):
            if record.state == "CANCELLING":
                self._cancel_record(record)
                interrupted.append(record.build_id)
                continue
            result = self._read_workspace_result(record)
            result_state = str(result.get("state") or "")
            result_outcome = str(result.get("outcome") or "")
            agent_finished = record.state == "VALIDATING" or (
                result_state == "FINISHED" and result_outcome == "succeeded"
            )
            if (
                agent_finished and record.session_id and record.workspace
                and (Path(record.workspace) / "out").is_dir()
            ):
                self._pending_recovery.append(record)
                continue
            if result_state == "FINISHED" and result_outcome in {"failed", "closed"}:
                outcome = "failed"
                message = str(
                    result.get("error")
                    or f"构建会话在服务重启前已结束：{result_outcome}"
                )
            elif (
                record.session_id
                and record.workspace
                and Path(record.workspace).is_dir()
            ):
                outcome = "interrupted"
                message = "服务重启，构建会话已中断；会话已保留，可在构建详情继续"
            else:
                outcome = "failed"
                message = "服务重启，构建会话已中断；没有可恢复的会话，请重新构建"
            self.store.update_build(
                record.build_id,
                state="FINISHED",
                outcome=outcome,
                error=message,
                error_class="service_restart",
                finished_at=utc_now(),
            )
            self._release_feedback(record.build_id, message)
            interrupted.append(record.build_id)
        for record in self.store.list_builds(
            states={"QUEUED"}, limit=500, oldest_first=True
        ):
            self._hydrate_request(record)
        self._drain_queue()
        return interrupted

    def _resume_validation(self, record: BuildRecord) -> bool:
        build_id = record.build_id
        current = self.store.get_build(build_id)
        if current is None or current.state in TERMINAL_BUILD_STATES:
            return False
        if self._restore_local_session(current) is None:
            raise BuildError("构建工作区不可用，无法恢复验证")
        self._hydrate_request(current)
        self._recovered_finalize.add(build_id)
        self.store.update_build(
            build_id, state="VALIDATING", error=None, error_class="service_restart",
        )
        logger.info("recovering host validation for %s", build_id)
        self._start_watcher(build_id)
        return True

    def _cancel_record(self, record: BuildRecord) -> None:
        self.store.update_build(
            record.build_id, state="CANCELLED", outcome="cancelled",
            error=None, finished_at=utc_now(),
        )
        self._release_feedback(record.build_id, "构建已取消：未安装候选规则")

    def shutdown(self) -> None:
        self._stopping.set()
        if self.read_only:
            return
        records = {
            record.build_id: record
            for record in self.store.list_builds(
                states=RUNNING_BUILD_STATES, limit=None
            )
        }
        message = "服务停止，构建会话已中断；会话已保留，可在构建详情继续"
        for build_id, record in sorted(records.items()):
            if record.state == "VALIDATING":
                # Startup reconciliation owns unfinished host validation and
                # its persisted checkpoint. It does not need a live agent.
                continue
            if record.state == "CANCELLING":
                try:
                    self._service_for(build_id).cancel(build_id)
                except Exception:
                    logger.debug("build cancel on shutdown failed", exc_info=True)
                self.store.update_build(
                    build_id,
                    state="CANCELLED",
                    outcome="cancelled",
                    error=None,
                    finished_at=utc_now(),
                )
                self._release_feedback(
                    build_id, "构建已取消：未安装候选规则"
                )
                continue
            try:
                self._service_for(build_id).detach(build_id)
            except Exception:
                logger.debug("build detach on shutdown failed", exc_info=True)
            self.store.update_build(
                build_id,
                state="FINISHED",
                outcome="interrupted",
                error=message,
                error_class="service_stop",
                finished_at=utc_now(),
            )
            self._release_feedback(build_id, message)
        with self._lock:
            threads = list(self._watchers.values())
        for thread in threads:
            thread.join(timeout=2)
        # Stop adapter-owned processes but keep persisted conversations for a
        # later "continue" action.
        with self._lock:
            remaining = list(self._active)
        for build_id in remaining:
            self._release_slot(build_id)
        if self._shared_service is not None:
            self._shutdown_adapter(self._shared_service)
