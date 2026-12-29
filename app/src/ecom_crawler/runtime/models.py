"""Serializable task, work item and fetch result models."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

TASK_TYPES = {"discovery", "product", "manual"}
TASK_STATES = {
    "DRAFT",
    "QUEUED",
    "RUNNING",
    "PAUSING",
    "PAUSED",
    "CANCELLING",
    "CANCELLED",
    "FINISHED",
}
TERMINAL_TASK_STATES = {"CANCELLED", "FINISHED"}
ITEM_TYPES = {"navigation", "product"}
ITEM_STATES = {"PENDING", "IN_FLIGHT", "DONE", "EXCLUDED", "FAILED"}
FAILURE_CLASSES = {"transient", "permanent", "blocked"}

# Trial runs stay bounded.  Formal collection uses task/run limits explicitly
# set by the operator and is unlimited by default.
SAMPLE_COLLECTION_LIMITS = {
    "max_urls": 100,
    "max_products": 20,
    "max_seconds": 180,
}


def is_legacy_sample_limits(limits: dict[str, Any]) -> bool:
    """Return True when a formal task still carries the old trial defaults.

    Only the exact trial triple is cleared; any operator-entered value is kept.
    """

    return all(limits.get(key) == value for key, value in SAMPLE_COLLECTION_LIMITS.items())


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def json_dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def json_loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return default


@dataclass
class Task:
    task_id: str
    plan_id: str
    plan_version: str
    task_type: str
    state: str = "DRAFT"
    outcome: str | None = None
    stop_reason: str | None = None
    input: dict[str, Any] = field(default_factory=dict)
    limits: dict[str, Any] = field(default_factory=dict)
    output: dict[str, Any] = field(default_factory=dict)
    counters: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    started_at: str | None = None
    finished_at: str | None = None
    site_key: str | None = None
    domain_key: str | None = None
    market: str | None = None
    rule_path: str | None = None
    rule_sha256: str | None = None
    rule_package_sha256: str | None = None
    archived_at: str | None = None
    details_cleared_at: str | None = None
    results_cleared_at: str | None = None
    cleared_components: dict[str, str] = field(default_factory=dict)
    lease_owner: str | None = None
    lease_token: int = 0
    lease_expires_at: float | None = None
    lease_heartbeat_at: float | None = None

    def __post_init__(self) -> None:
        if self.task_type not in TASK_TYPES:
            raise ValueError(f"unsupported task_type: {self.task_type!r}")
        if self.state not in TASK_STATES:
            raise ValueError(f"unsupported task state: {self.state!r}")


@dataclass(frozen=True)
class Lease:
    """A time-boxed task ownership token used to fence stale writers.

    ``token`` is monotonically increasing per task.  A worker must present the
    same owner and token for every write and renew before ``expires_at``; after
    a takeover both checks fail for the previous holder.
    """

    task_id: str
    owner: str
    token: int
    expires_at: float


@dataclass
class WorkbenchNode:
    """A directory or task-definition node in the task workbench tree."""

    node_id: str
    node_type: str
    name: str
    parent_id: str | None = None
    sort_order: int = 0
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass
class WorkbenchTaskDef:
    """Long-lived task definition owned by a workbench tree node.

    The definition is distinct from a Task run: starting it creates a normal
    Task and records the mapping in workbench_task_runs.  It owns the rule and
    all build inputs.
    """

    node_id: str
    input_url: str
    domain: str
    site_key: str
    rule_id: str
    rule_version: str
    rule_path: str
    dataset_reset_at: str | None = None
    task_type: str = "product"
    collection_mode: str = "sample"
    browser_assist: bool = False
    country: str | None = None
    language: str | None = None
    market: str | None = None
    category: str | None = None
    limits: dict[str, Any] = field(default_factory=dict)
    proxy: str | None = None
    note: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)


@dataclass
class WorkbenchRun:
    """Mapping from a workbench task definition to a Task run."""

    node_id: str
    task_id: str
    created_at: str = field(default_factory=utc_now)


@dataclass(frozen=True)
class EffectiveTarget:
    """Resolved target values used for build validation and run snapshots."""

    country: str | None = None
    market: str | None = None
    locale: str | None = None
    currency: str | None = None
    market_source: str = "site"
    locale_source: str = "site"

    @property
    def market_by_site(self) -> bool:
        return self.market_source == "site"

    @property
    def locale_by_site(self) -> bool:
        return self.locale_source == "site"

    def to_payload(self) -> dict[str, Any]:
        return {
            "country": self.country,
            "market": self.market,
            "locale": self.locale,
            "currency": self.currency,
            "market_source": self.market_source,
            "locale_source": self.locale_source,
            "market_by_site": self.market_by_site,
            "locale_by_site": self.locale_by_site,
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any] | None) -> EffectiveTarget:
        data = payload if isinstance(payload, dict) else {}

        def clean(key: str) -> str | None:
            value = data.get(key)
            if value is None:
                return None
            text = str(value).strip()
            return text or None

        market = clean("market")
        locale = clean("locale")
        return cls(
            country=clean("country"),
            market=market,
            locale=locale,
            currency=clean("currency"),
            market_source=str(
                data.get("market_source") or ("explicit" if market else "site")
            ),
            locale_source=str(
                data.get("locale_source") or ("explicit" if locale else "site")
            ),
        )


@dataclass
class BuildTarget:
    """Internal site context for one build.

    A target is owned by a workbench task node and is never persisted as a
    separate table.
    """

    name: str
    input_url: str
    site_key: str
    domain: str
    country: str | None = None
    language: str | None = None
    market: str | None = None
    category: str | None = None
    proxy: str | None = None
    note: str | None = None
    workbench_node_id: str | None = None
    collection_mode: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    rule_path: str | None = None
    readiness: str = "ready"
    task_id: str | None = None
    build_id: str | None = None
    updated_at: str = field(default_factory=utc_now)
    effective_target: EffectiveTarget | None = None

    @property
    def input_value(self) -> str:
        return self.input_url

    @classmethod
    def from_workbench_definition(
        cls, definition: WorkbenchTaskDef, *, name: str | None = None
    ) -> BuildTarget:
        return cls(
            name=name or definition.domain or definition.site_key,
            input_url=definition.input_url,
            site_key=definition.site_key,
            domain=definition.domain,
            country=definition.country,
            language=definition.language,
            market=definition.market,
            category=definition.category,
            proxy=definition.proxy,
            note=definition.note,
            workbench_node_id=definition.node_id,
            collection_mode=definition.collection_mode,
            rule_id=definition.rule_id,
            rule_version=definition.rule_version,
            rule_path=definition.rule_path,
            readiness="ready" if definition.rule_version else "needs_onboarding",
            updated_at=definition.updated_at,
        )


BUILD_STATES = {
    "QUEUED",
    "CREATED",
    "RUNNING",
    "PAUSING",
    "PAUSED",
    "CANCELLING",
    "CANCELLED",
    "VALIDATING",
    "FINISHED",
}

FEEDBACK_STATUSES = {
    "OPEN",
    "TRIAGED",
    "REPAIRING",
    "AWAITING_ACTIVATION",
    "AWAITING_RERUN",
    "RERUN_PENDING",
    "RESOLVED",
    "WONTFIX",
}

FEEDBACK_CATEGORIES = {
    "DISCOVERY",
    "IDENTITY",
    "PRICE_CURRENCY_UNIT",
    "DESCRIPTION",
    "BASIC_FIELDS",
    "ACCESS_RUNTIME",
    "BUSINESS_EXPECTATION",
    "OTHER",
}

FEEDBACK_TRIAGE = {"RULE_REPAIR", "RUNTIME", "BUSINESS", "DUPLICATE"}
FEEDBACK_RESOLUTIONS = {"RESOLVED", "WONTFIX", "DUPLICATE"}

RULE_VERSION_STATUSES = {"candidate", "active", "superseded", "rejected", "retired"}
RULE_ACTIONS = {"activate", "rollback", "retire", "restore"}


@dataclass
class BuildRecord:
    """A build-session record owned by a task or workbench node.

    Harness session state still lives in ``BuildService`` while the process is
    running; this ledger row is the durable view used by the API and restart
    reconciliation.  ``VALIDATING`` is host-side rule verification, not an
    OpenCode session state.
    """

    build_id: str
    site_key: str
    origin_task_id: str | None = None
    state: str = "CREATED"
    outcome: str | None = None
    workspace: str | None = None
    session_id: str | None = None
    model: dict[str, Any] | None = None
    proxy: str | None = None
    error: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    rule_path: str | None = None
    mode: str = "build"
    harness_id: str = "opencode"
    feedback_id: str | None = None
    feedback_ids: list[str] = field(default_factory=list)
    parent_build_id: str | None = None
    request_id: str | None = None
    request: dict[str, Any] = field(default_factory=dict)
    source_rule_version: str | None = None
    source_rule_sha256: str | None = None
    target_rule_version: str | None = None
    target_rule_sha256: str | None = None
    error_class: str | None = None
    change_summary: dict[str, Any] = field(default_factory=dict)
    validation: dict[str, Any] = field(default_factory=dict)
    evidence_sha256: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    started_at: str | None = None
    finished_at: str | None = None

    def __post_init__(self) -> None:
        if self.state not in BUILD_STATES:
            raise ValueError(f"unsupported build state: {self.state!r}")
        if self.mode not in {"build", "repair", "rebuild"}:
            raise ValueError(f"unsupported build mode: {self.mode!r}")


@dataclass
class QualityFeedback:
    """A user's recorded judgement that a task result is not acceptable."""

    feedback_id: str
    request_id: str
    task_id: str
    category: str
    expectation: str
    status: str = "OPEN"
    site_key: str | None = None
    rule_id: str | None = None
    rule_version: str | None = None
    rule_sha256: str | None = None
    samples: list[str] = field(default_factory=list)
    note: str | None = None
    scope: str = "Task-scoped review."
    applies_to: str = "CURRENT_RUN"
    triage: str | None = None
    triage_note: str | None = None
    triage_source: str | None = None
    duplicate_of: str | None = None
    repair_build_id: str | None = None
    rerun_task_id: str | None = None
    resolution: str | None = None
    resolution_note: str | None = None
    created_by: str = "local-user"
    resolved_by: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)
    closed_at: str | None = None
    request_json: str = ""

    def __post_init__(self) -> None:
        if self.status not in FEEDBACK_STATUSES:
            raise ValueError(f"unsupported feedback status: {self.status!r}")
        if self.category not in FEEDBACK_CATEGORIES:
            raise ValueError(f"unsupported feedback category: {self.category!r}")
        if self.triage is not None and self.triage not in FEEDBACK_TRIAGE:
            raise ValueError(f"unsupported feedback triage: {self.triage!r}")
        if self.resolution is not None and self.resolution not in FEEDBACK_RESOLUTIONS:
            raise ValueError(f"unsupported feedback resolution: {self.resolution!r}")
        if self.applies_to not in {"CURRENT_RUN", "NEXT_RUN"}:
            raise ValueError(f"unsupported feedback applies_to: {self.applies_to!r}")


@dataclass
class BuildContinuation:
    """An idempotent user request to continue one finished build session."""

    request_id: str
    build_id: str
    message_sha256: str
    message_chars: int
    message_text: str = ""
    state: str = "ACCEPTED"
    error: str | None = None
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.state not in {"ACCEPTED", "FAILED"}:
            raise ValueError(f"unsupported continuation state: {self.state!r}")


@dataclass
class RuleVersion:
    rule_id: str
    rule_version: str
    sha256: str
    path: str
    package_sha256: str | None = None
    status: str = "candidate"
    parent_version: str | None = None
    source_build_id: str | None = None
    source_feedback_id: str | None = None
    created_at: str = field(default_factory=utc_now)
    activated_at: str | None = None
    activated_by: str | None = None
    reviewed_by: str | None = None
    reviewed_at: str | None = None
    notes: str | None = None

    def __post_init__(self) -> None:
        if self.status not in RULE_VERSION_STATUSES:
            raise ValueError(f"unsupported rule version status: {self.status!r}")


@dataclass
class SiteRule:
    site_key: str
    rule_id: str
    rule_version: str
    sha256: str
    path: str
    retired_at: str | None = None
    retired_by: str | None = None
    updated_at: str = field(default_factory=utc_now)


@dataclass
class RuleActivation:
    activation_id: str
    request_id: str
    site_key: str
    rule_id: str
    action: str
    to_version: str
    to_sha256: str
    from_version: str | None = None
    from_sha256: str | None = None
    reason: str | None = None
    actor: str = "local-user"
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.action not in RULE_ACTIONS:
            raise ValueError(f"unsupported rule action: {self.action!r}")


@dataclass
class TaskRuleActivation:
    """One activation of a task-owned rule version."""

    activation_id: str
    request_id: str
    node_id: str
    rule_id: str
    action: str
    to_version: str
    to_sha256: str
    from_version: str | None = None
    from_sha256: str | None = None
    reason: str | None = None
    actor: str = "local-user"
    created_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.action not in {"activate", "rollback", "restore", "switch"}:
            raise ValueError(f"unsupported task rule action: {self.action!r}")


@dataclass
class WorkItem:
    task_id: str
    item_id: str
    item_type: str
    url: str
    normalized_url: str
    stage: str = "discover"
    state: str = "PENDING"
    attempts: int = 0
    failure_class: str | None = None
    parent_url: str | None = None
    discovered_from: str | None = None
    result: dict[str, Any] = field(default_factory=dict)
    updated_at: str = field(default_factory=utc_now)

    def __post_init__(self) -> None:
        if self.item_type not in ITEM_TYPES:
            raise ValueError(f"unsupported item_type: {self.item_type!r}")
        if self.state not in ITEM_STATES:
            raise ValueError(f"unsupported item state: {self.state!r}")
        if self.failure_class is not None and self.failure_class not in FAILURE_CLASSES:
            raise ValueError(f"unsupported failure_class: {self.failure_class!r}")


@dataclass
class FetchResult:
    status: int
    url: str
    body: bytes = b""
    error: str = ""
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300
