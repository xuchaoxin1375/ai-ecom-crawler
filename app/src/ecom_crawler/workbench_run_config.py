"""Shared workbench run limit, rate and browser permission resolution.

The start preview, manual start and first-onboarding automatic collection must
resolve the same effective values from one task definition. Keeping the merge
rules here prevents an automatic run from silently dropping task limits or the
task's headful browser permission.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from .collection_policy import (
    default_rate_overrides,
    formal_collection_limits,
    load_collection_policy,
)
from .rate_policy import load_policies, normalize_domain
from .runtime.models import WorkbenchTaskDef
from .runtime.store import TaskStore

START_LIMIT_KEYS = ("max_urls", "max_products", "max_seconds")
SAMPLE_BASE_LIMITS = {
    "max_urls": 100,
    "max_products": 20,
    "max_seconds": 180,
}


@dataclass(frozen=True)
class WorkbenchRunConfig:
    """Effective configuration shared by a workbench run creation path."""

    limits: dict[str, Any]
    limit_sources: dict[str, str]
    rate_policy: dict[str, Any]
    max_attempts: int
    max_navigation: int | None
    browser_assist: bool
    collection_mode: str

    @property
    def formal_unlimited(self) -> bool:
        return self.collection_mode == "formal" and any(
            self.limits.get(key) is None for key in START_LIMIT_KEYS
        )


def resolve_workbench_run_config(
    store: TaskStore,
    definition: WorkbenchTaskDef,
    *,
    sample_entry: str | None = None,
    seed_entries: Sequence[str] | None = None,
) -> WorkbenchRunConfig:
    """Resolve limits, rate policy and browser permission for one task.

    Task values win even when they are ``None`` (unlimited). Missing keys fall
    back to the collection-mode default. Targeted seed retries raise the three
    budget keys to at least the number of supplied URLs, matching the existing
    manual start behavior.
    """

    definition_limits = dict(definition.limits or {})
    if sample_entry:
        definition_limits["max_products"] = 1
    if seed_entries:
        definition_limits["max_products"] = max(
            int(definition_limits.get("max_products") or 0),
            len(seed_entries),
        )
        definition_limits["max_urls"] = max(
            int(definition_limits.get("max_urls") or 0),
            len(seed_entries),
        )
        definition_limits["max_seconds"] = max(
            int(definition_limits.get("max_seconds") or 0),
            min(3600, max(600, len(seed_entries) * 15)),
        )
    policy = load_collection_policy(store)
    if definition.collection_mode == "formal":
        base_limits = formal_collection_limits(policy)
    else:
        base_limits = dict(SAMPLE_BASE_LIMITS)
    limits: dict[str, Any] = {}
    limit_sources: dict[str, str] = {}
    for key in START_LIMIT_KEYS:
        if key in definition_limits:
            limits[key] = definition_limits[key]
            if sample_entry and key == "max_products":
                limit_sources[key] = "sample"
            elif seed_entries and key in {"max_products", "max_urls", "max_seconds"}:
                limit_sources[key] = "targeted"
            else:
                limit_sources[key] = "task"
        else:
            limits[key] = base_limits[key]
            limit_sources[key] = "default"
    rate_policy: dict[str, Any] = {
        **default_rate_overrides(policy),
        **load_policies(store).get(normalize_domain(definition.domain), {}),
    }
    raw_concurrency = definition_limits.get("concurrency")
    if isinstance(raw_concurrency, dict):
        raw_concurrency = raw_concurrency.get(
            "product", raw_concurrency.get("navigation")
        )
    if raw_concurrency is not None:
        rate_policy["concurrency"] = int(raw_concurrency)
    if definition_limits.get("per_domain_rps") is not None:
        rate_policy["per_domain_rps"] = float(definition_limits["per_domain_rps"])
    if definition_limits.get("delay_ms") is not None:
        rate_policy["delay_ms"] = int(definition_limits["delay_ms"])
    max_attempts = definition_limits.get("max_attempts")
    if max_attempts is None:
        max_attempts = rate_policy.get("max_attempts", 2)
    max_navigation = definition_limits.get("max_navigation")
    return WorkbenchRunConfig(
        limits=limits,
        limit_sources=limit_sources,
        rate_policy=rate_policy,
        max_attempts=int(max_attempts),
        max_navigation=int(max_navigation) if max_navigation is not None else None,
        browser_assist=bool(definition.browser_assist),
        collection_mode=str(definition.collection_mode or "sample"),
    )
