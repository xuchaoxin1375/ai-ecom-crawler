"""Shared schema, errors and row mapping helpers for the task ledger."""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path
from typing import Any

from .models import (
    BuildContinuation,
    BuildRecord,
    Lease,
    QualityFeedback,
    RuleActivation,
    RuleVersion,
    SiteRule,
    Task,
    TaskRuleActivation,
    WorkbenchNode,
    WorkbenchTaskDef,
    WorkItem,
    json_dumps,
    json_loads,
)

_UNSET = object()
# Increment when _apply_schema_migrations gains a step. Existing ledgers with an
# older user_version are backed up next to the database before migrating.
SCHEMA_VERSION = 1
CONTENT_RESET_TABLES = (
    "task_resources",
    "task_requests",
    "task_items",
    "tasks",
    "workbench_task_runs",
    "workbench_task_defs",
    "workbench_nodes",
    "workbench_recent_dismissals",
    "build_continuations",
    "builds",
    "quality_feedback",
    "rule_activations",
    "task_rule_activations",
    "rule_cleanups",
    "rule_versions",
    "site_rules",
    "data_cleanups",
    "trash_items",
    "manual_records",
    "manual_trials",
    "manual_samples",
    "manual_drafts",
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL,
    plan_version TEXT NOT NULL,
    task_type TEXT NOT NULL,
    state TEXT NOT NULL,
    outcome TEXT,
    stop_reason TEXT,
    site_key TEXT,
    domain_key TEXT,
    market TEXT,
    rule_path TEXT,
    rule_sha256 TEXT,
    rule_package_sha256 TEXT,
    archived_at TEXT,
    details_cleared_at TEXT,
    results_cleared_at TEXT,
    cleared_components_json TEXT NOT NULL DEFAULT '{}',
    lease_owner TEXT,
    lease_token INTEGER NOT NULL DEFAULT 0,
    lease_expires_at REAL,
    lease_heartbeat_at REAL,
    input_json TEXT NOT NULL,
    limits_json TEXT NOT NULL,
    output_json TEXT NOT NULL,
    counters_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS workbench_nodes (
    node_id TEXT PRIMARY KEY,
    node_type TEXT NOT NULL CHECK (node_type IN ('group', 'task')),
    parent_id TEXT,
    name TEXT NOT NULL,
    sort_order INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_workbench_nodes_parent
    ON workbench_nodes(parent_id, sort_order);

CREATE TABLE IF NOT EXISTS workbench_task_defs (
    node_id TEXT PRIMARY KEY,
    input_url TEXT NOT NULL,
    domain TEXT NOT NULL,
    site_key TEXT NOT NULL,
    country TEXT,
    language TEXT,
    market TEXT,
    category TEXT,
    task_type TEXT NOT NULL DEFAULT 'product',
    collection_mode TEXT NOT NULL DEFAULT 'sample',
    browser_assist INTEGER NOT NULL DEFAULT 0,
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    rule_path TEXT NOT NULL,
    dataset_reset_at TEXT,
    limits_json TEXT NOT NULL DEFAULT '{}',
    proxy TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS workbench_task_runs (
    node_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (node_id, task_id),
    UNIQUE (task_id)
);

CREATE INDEX IF NOT EXISTS idx_workbench_task_runs_node
    ON workbench_task_runs(node_id, created_at DESC);

CREATE TABLE IF NOT EXISTS workbench_recent_dismissals (
    task_id TEXT PRIMARY KEY,
    dismissed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS builds (
    build_id TEXT PRIMARY KEY,
    site_key TEXT NOT NULL,
    origin_task_id TEXT,
    state TEXT NOT NULL,
    outcome TEXT,
    workspace TEXT,
    session_id TEXT,
    model_json TEXT NOT NULL DEFAULT '{}',
    proxy TEXT,
    error TEXT,
    rule_id TEXT,
    rule_version TEXT,
    rule_path TEXT,
    mode TEXT NOT NULL DEFAULT 'build',
    harness_id TEXT NOT NULL DEFAULT 'opencode',
    feedback_id TEXT,
    feedback_ids_json TEXT NOT NULL DEFAULT '[]',
    parent_build_id TEXT,
    request_id TEXT,
    request_json TEXT NOT NULL DEFAULT '{}',
    source_rule_version TEXT,
    source_rule_sha256 TEXT,
    target_rule_version TEXT,
    target_rule_sha256 TEXT,
    error_class TEXT,
    change_summary_json TEXT NOT NULL DEFAULT '{}',
    validation_json TEXT NOT NULL DEFAULT '{}',
    evidence_sha256 TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS build_continuations (
    request_id TEXT PRIMARY KEY,
    build_id TEXT NOT NULL,
    message_sha256 TEXT NOT NULL,
    message_chars INTEGER NOT NULL,
    message_text TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL,
    error TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_build_continuations_build
    ON build_continuations(build_id, created_at);

CREATE TABLE IF NOT EXISTS quality_feedback (
    feedback_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    task_id TEXT NOT NULL,
    site_key TEXT,
    rule_id TEXT,
    rule_version TEXT,
    rule_sha256 TEXT,
    category TEXT NOT NULL,
    samples_json TEXT NOT NULL DEFAULT '[]',
    expectation TEXT NOT NULL,
    note TEXT,
    scope TEXT NOT NULL DEFAULT 'Task-scoped review.',
    applies_to TEXT NOT NULL DEFAULT 'CURRENT_RUN',
    status TEXT NOT NULL,
    triage TEXT,
    triage_note TEXT,
    triage_source TEXT,
    duplicate_of TEXT,
    repair_build_id TEXT,
    rerun_task_id TEXT,
    resolution TEXT,
    resolution_note TEXT,
    created_by TEXT NOT NULL DEFAULT 'local-user',
    resolved_by TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    closed_at TEXT,
    request_json TEXT NOT NULL DEFAULT '{}'
);

CREATE INDEX IF NOT EXISTS idx_quality_feedback_task
    ON quality_feedback(task_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_quality_feedback_site
    ON quality_feedback(site_key, status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_quality_feedback_status
    ON quality_feedback(status, created_at DESC);

CREATE TABLE IF NOT EXISTS rule_versions (
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    package_sha256 TEXT,
    parent_version TEXT,
    status TEXT NOT NULL,
    source_build_id TEXT,
    source_feedback_id TEXT,
    path TEXT NOT NULL,
    created_at TEXT NOT NULL,
    activated_at TEXT,
    activated_by TEXT,
    reviewed_by TEXT,
    reviewed_at TEXT,
    notes TEXT,
    PRIMARY KEY (rule_id, rule_version)
);

CREATE INDEX IF NOT EXISTS idx_rule_versions_status
    ON rule_versions(rule_id, status, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_rule_versions_hash
    ON rule_versions(rule_id, sha256);

CREATE TABLE IF NOT EXISTS site_rules (
    site_key TEXT PRIMARY KEY,
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    retired_at TEXT,
    retired_by TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_site_rules_rule
    ON site_rules(rule_id, rule_version);

CREATE TABLE IF NOT EXISTS rule_activations (
    activation_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    site_key TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    action TEXT NOT NULL,
    from_version TEXT,
    from_sha256 TEXT,
    to_version TEXT NOT NULL,
    to_sha256 TEXT NOT NULL,
    reason TEXT,
    actor TEXT NOT NULL DEFAULT 'local-user',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rule_activations_site
    ON rule_activations(site_key, created_at DESC);

CREATE TABLE IF NOT EXISTS task_rule_activations (
    activation_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    node_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    action TEXT NOT NULL,
    from_version TEXT,
    from_sha256 TEXT,
    to_version TEXT NOT NULL,
    to_sha256 TEXT NOT NULL,
    reason TEXT,
    actor TEXT NOT NULL DEFAULT 'local-user',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_task_rule_activations_node
    ON task_rule_activations(node_id, created_at DESC);

CREATE TABLE IF NOT EXISTS rule_cleanups (
    cleanup_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    rule_id TEXT NOT NULL,
    rule_version TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    path TEXT NOT NULL,
    bytes INTEGER NOT NULL DEFAULT 0,
    references_json TEXT NOT NULL DEFAULT '{}',
    actor TEXT NOT NULL,
    reason TEXT,
    file_removed INTEGER NOT NULL DEFAULT 0,
    residual_path TEXT,
    disposition TEXT,
    trash_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_rule_cleanups_rule
    ON rule_cleanups(rule_id, rule_version, created_at DESC);

CREATE TABLE IF NOT EXISTS data_cleanups (
    cleanup_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    level TEXT NOT NULL,
    components_json TEXT NOT NULL DEFAULT '[]',
    preset TEXT,
    task_ids_json TEXT NOT NULL DEFAULT '[]',
    feedback_ids_json TEXT NOT NULL DEFAULT '[]',
    summary_json TEXT NOT NULL DEFAULT '{}',
    bytes INTEGER NOT NULL DEFAULT 0,
    files INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL,
    residual_paths_json TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    disposition TEXT,
    trash_ids_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_data_cleanups_target
    ON data_cleanups(target_type, target_id, created_at DESC);

CREATE TABLE IF NOT EXISTS trash_items (
    trash_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,
    label TEXT NOT NULL,
    payload_version INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,
    files_path TEXT,
    bytes INTEGER NOT NULL DEFAULT 0,
    process_bytes INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'READY',
    error TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    restored_at TEXT,
    purged_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_trash_items_status
    ON trash_items(status, expires_at);

CREATE INDEX IF NOT EXISTS idx_trash_items_kind
    ON trash_items(kind, created_at DESC);

CREATE TABLE IF NOT EXISTS task_items (
    task_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    item_type TEXT NOT NULL,
    url TEXT NOT NULL,
    normalized_url TEXT NOT NULL,
    stage TEXT NOT NULL,
    state TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    failure_class TEXT,
    parent_url TEXT,
    discovered_from TEXT,
    result_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL,
    PRIMARY KEY (task_id, item_id),
    UNIQUE (task_id, item_type, normalized_url)
);

CREATE INDEX IF NOT EXISTS idx_task_items_state
    ON task_items(task_id, item_type, state);

CREATE TABLE IF NOT EXISTS task_requests (
    request_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    request_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS task_resources (
    task_id TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    pid INTEGER,
    path TEXT,
    lease_token INTEGER,
    expires_at REAL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (task_id, resource_id)
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS manual_drafts (
    draft_id TEXT PRIMARY KEY,
    node_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    base_version TEXT,
    document_json TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_manual_drafts_node
    ON manual_drafts(node_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS manual_samples (
    sample_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    requested_url TEXT NOT NULL,
    final_url TEXT NOT NULL,
    status INTEGER NOT NULL,
    engine TEXT NOT NULL,
    content_type TEXT NOT NULL,
    byte_size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    file_path TEXT NOT NULL,
    target_fingerprint TEXT NOT NULL,
    stale INTEGER NOT NULL DEFAULT 0,
    fetched_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_manual_samples_draft
    ON manual_samples(draft_id, created_at DESC);

CREATE TABLE IF NOT EXISTS manual_trials (
    trial_id TEXT PRIMARY KEY,
    draft_id TEXT NOT NULL,
    node_id TEXT NOT NULL,
    rule_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    document_sha256 TEXT NOT NULL,
    compiler_version TEXT NOT NULL,
    target_fingerprint TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    sample_sha256 TEXT NOT NULL,
    engine TEXT NOT NULL,
    verify_advance INTEGER NOT NULL DEFAULT 0,
    passed INTEGER NOT NULL DEFAULT 0,
    summary_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    published_rule_version TEXT,
    published_rule_sha256 TEXT,
    published_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_manual_trials_draft
    ON manual_trials(draft_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_manual_trials_rule
    ON manual_trials(rule_id, published_rule_version);

CREATE TABLE IF NOT EXISTS manual_records (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL,
    page_index INTEGER NOT NULL,
    page_url TEXT NOT NULL,
    requested_url TEXT NOT NULL DEFAULT '',
    http_status INTEGER,
    row_index INTEGER NOT NULL,
    row_key_json TEXT NOT NULL DEFAULT '{}',
    values_json TEXT NOT NULL DEFAULT '{}',
    issues_json TEXT NOT NULL DEFAULT '[]',
    key_hash TEXT,
    output_hash TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (task_id, page_index, row_index)
);

CREATE INDEX IF NOT EXISTS idx_manual_records_task
    ON manual_records(task_id, page_index, row_index);

CREATE INDEX IF NOT EXISTS idx_task_resources_task
    ON task_resources(task_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_task_resources_browser_slot
    ON task_resources(resource_id) WHERE kind = 'browser_slot';
"""

TASK_COLUMNS = {
    "state",
    "outcome",
    "stop_reason",
    "input",
    "limits",
    "output",
    "counters",
    "started_at",
    "finished_at",
    "site_key",
    "domain_key",
    "market",
    "rule_path",
    "rule_sha256",
    "rule_package_sha256",
    "archived_at",
    "updated_at",
}

ACTIVE_BUILD_STATES = {
    "QUEUED",
    "CREATED",
    "RUNNING",
    "PAUSING",
    "PAUSED",
    "CANCELLING",
    "VALIDATING",
}


class TaskNotFoundError(ValueError):
    """Raised when a control command targets an unknown task."""


class TaskTransitionError(ValueError):
    """Raised when a control command is invalid for the task's current state."""


class RequestConflictError(ValueError):
    """Raised when an idempotency key is reused with a different request."""


class LeaseLostError(ValueError):
    """Raised when a worker tries to write after its task lease expired or moved."""


class FeedbackNotFoundError(ValueError):
    """Raised when a feedback command targets an unknown feedback record."""


class FeedbackTransitionError(ValueError):
    """Raised when a feedback action is invalid for its current status."""


class FeedbackRequestConflictError(ValueError):
    """Raised when a feedback request_id is reused with a different body."""


class BuildContinuationConflictError(ValueError):
    """Raised when a continuation request_id is reused with different content."""


class RuleVersionError(ValueError):
    """Raised when a rule version cannot be created, activated or rolled back."""

class RuleActivationConflictError(RuleVersionError):
    """Raised when a rule activation request conflicts with current state."""


class SiteRuleNotFoundError(ValueError):
    """Raised when a site has no rule pointer and no candidates."""


class CleanupError(ValueError):
    """A cleanup request is blocked by task state or retained references."""


class BuildDeleteError(ValueError):
    """A build record cannot be deleted because it is active or referenced."""

    def __init__(
        self, message: str, *, blockers: list[dict[str, Any]] | None = None
    ) -> None:
        super().__init__(message)
        self.blockers = blockers or []


class TrashError(ValueError):
    """A trash item cannot be created, restored or purged."""


class TrashConflictError(TrashError):
    """Restoring a trash item would collide with live ledger rows or names."""


class RuleActivationNotFoundError(ValueError):
    """Raised when an activation audit record does not exist."""


def _backup_sqlite_connection(
    connection: sqlite3.Connection, destination: Path
) -> Path:
    """Write a consistent copy of ``connection`` to ``destination``."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    temporary.unlink(missing_ok=True)
    try:
        target = sqlite3.connect(str(temporary), timeout=30, isolation_level=None)
        try:
            connection.backup(target)
        finally:
            target.close()
        temporary.replace(destination)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    return destination


def backup_ledger(source: str | Path, destination: str | Path) -> Path:
    """Back up a SQLite ledger with the online backup API.

    Copying only the main database file can miss pages still in the WAL or
    catch a writer mid-commit; sqlite3's backup API handles both.
    """
    source_path = Path(source)
    if not source_path.is_file():
        raise FileNotFoundError(f"task ledger not found: {source_path}")
    connection = sqlite3.connect(
        str(source_path), timeout=30, isolation_level=None
    )
    try:
        return _backup_sqlite_connection(connection, Path(destination))
    finally:
        connection.close()


def _feedback_from_row(row: sqlite3.Row) -> QualityFeedback:
    samples = json_loads(row["samples_json"], [])
    if not isinstance(samples, list):
        samples = []
    return QualityFeedback(
        feedback_id=row["feedback_id"],
        request_id=row["request_id"],
        task_id=row["task_id"],
        site_key=row["site_key"],
        rule_id=row["rule_id"],
        rule_version=row["rule_version"],
        rule_sha256=row["rule_sha256"],
        category=row["category"],
        samples=[str(value) for value in samples],
        expectation=row["expectation"],
        note=row["note"],
        scope=row["scope"],
        applies_to=row["applies_to"] or "CURRENT_RUN",
        status=row["status"],
        triage=row["triage"],
        triage_note=row["triage_note"],
        triage_source=row["triage_source"],
        duplicate_of=row["duplicate_of"],
        repair_build_id=row["repair_build_id"],
        rerun_task_id=row["rerun_task_id"],
        resolution=row["resolution"],
        resolution_note=row["resolution_note"],
        created_by=row["created_by"],
        resolved_by=row["resolved_by"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        closed_at=row["closed_at"],
        request_json=row["request_json"],
    )


def _lease_valid(
    connection: sqlite3.Connection,
    lease: Lease,
    now: float | None = None,
) -> bool:
    current = time.time() if now is None else now
    row = connection.execute(
        """
        SELECT 1 FROM tasks
        WHERE task_id = ?
          AND lease_owner = ?
          AND lease_token = ?
          AND lease_expires_at IS NOT NULL
          AND lease_expires_at > ?
        """,
        (lease.task_id, lease.owner, lease.token, current),
    ).fetchone()
    return row is not None


def _task_state(connection: sqlite3.Connection, task_id: str) -> str | None:
    row = connection.execute("SELECT state FROM tasks WHERE task_id = ?", (task_id,)).fetchone()
    return str(row["state"]) if row else None


def _require_lease(
    connection: sqlite3.Connection,
    lease: Lease,
    now: float | None = None,
) -> None:
    if not _lease_valid(connection, lease, now):
        raise LeaseLostError(
            f"lease for task {lease.task_id} is no longer owned by {lease.owner}"
        )


def _reconcile_items(
    connection: sqlite3.Connection,
    task_id: str,
    max_attempts: int,
    now: str,
) -> dict[str, int]:
    max_attempts = max(int(max_attempts), 1)
    rows = connection.execute(
        """
        SELECT * FROM task_items
        WHERE task_id = ? AND state = 'IN_FLIGHT'
        """,
        (task_id,),
    ).fetchall()
    reset = 0
    failed = 0
    for row in rows:
        attempts = int(row["attempts"])
        if attempts >= max_attempts:
            result = {
                "reason": "attempts_exhausted",
                "failure_class": "transient",
                "attempts": attempts,
            }
            connection.execute(
                """
                UPDATE task_items
                SET state = 'FAILED', failure_class = 'transient',
                    result_json = ?, updated_at = ?
                WHERE task_id = ? AND item_id = ?
                """,
                (json_dumps(result), now, task_id, row["item_id"]),
            )
            failed += 1
        else:
            connection.execute(
                """
                UPDATE task_items
                SET state = 'PENDING', failure_class = NULL,
                    updated_at = ?
                WHERE task_id = ? AND item_id = ?
                """,
                (now, task_id, row["item_id"]),
            )
            reset += 1
    return {"in_flight": len(rows), "reset": reset, "failed": failed}


def _reject_in_flight(
    connection: sqlite3.Connection,
    task_id: str,
    now: str,
) -> int:
    result = {"reason": "task_cancelled", "failure_class": "blocked"}
    cursor = connection.execute(
        """
        UPDATE task_items
        SET state = 'FAILED', failure_class = 'blocked',
            result_json = ?, updated_at = ?
        WHERE task_id = ? AND state = 'IN_FLIGHT'
        """,
        (json_dumps(result), now, task_id),
    )
    return cursor.rowcount


def _workbench_node_from_row(row: sqlite3.Row) -> WorkbenchNode:
    return WorkbenchNode(
        node_id=row["node_id"],
        node_type=row["node_type"],
        name=row["name"],
        parent_id=row["parent_id"],
        sort_order=int(row["sort_order"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _workbench_task_def_from_row(row: sqlite3.Row) -> WorkbenchTaskDef:
    return WorkbenchTaskDef(
        node_id=row["node_id"],
        input_url=row["input_url"],
        domain=row["domain"],
        site_key=row["site_key"],
        country=row["country"],
        language=row["language"],
        market=row["market"],
        category=row["category"],
        task_type=row["task_type"],
        collection_mode=row["collection_mode"],
        browser_assist=bool(row["browser_assist"]),
        rule_id=row["rule_id"],
        rule_version=row["rule_version"],
        rule_path=row["rule_path"],
        dataset_reset_at=row["dataset_reset_at"],
        limits=json_loads(row["limits_json"], {}),
        proxy=row["proxy"],
        note=row["note"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _build_from_row(row: sqlite3.Row) -> BuildRecord:
    return BuildRecord(
        build_id=row["build_id"],
        site_key=row["site_key"],
        origin_task_id=dict(row).get("origin_task_id"),
        state=row["state"],
        outcome=row["outcome"],
        workspace=row["workspace"],
        session_id=row["session_id"],
        model=json_loads(row["model_json"], {}) or None,
        proxy=row["proxy"],
        error=row["error"],
        rule_id=row["rule_id"],
        rule_version=row["rule_version"],
        rule_path=row["rule_path"],
        mode=row["mode"],
        harness_id=dict(row).get("harness_id") or "opencode",
        feedback_id=row["feedback_id"],
        feedback_ids=[
            str(value)
            for value in (json_loads(row["feedback_ids_json"], []) or [])
            if str(value).strip()
        ],
        parent_build_id=dict(row).get("parent_build_id"),
        request_id=row["request_id"],
        request=json_loads(row["request_json"], {}),
        source_rule_version=row["source_rule_version"],
        source_rule_sha256=row["source_rule_sha256"],
        target_rule_version=row["target_rule_version"],
        target_rule_sha256=row["target_rule_sha256"],
        error_class=row["error_class"],
        change_summary=json_loads(row["change_summary_json"], {}),
        validation=json_loads(row["validation_json"], {}),
        evidence_sha256=row["evidence_sha256"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


def _build_continuation_from_row(row: sqlite3.Row) -> BuildContinuation:
    return BuildContinuation(
        request_id=row["request_id"],
        build_id=row["build_id"],
        message_sha256=row["message_sha256"],
        message_chars=row["message_chars"],
        message_text=row["message_text"] or "",
        state=row["state"],
        error=row["error"],
        created_at=row["created_at"],
    )


def _trash_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "trash_id": row["trash_id"],
        "request_id": row["request_id"],
        "kind": row["kind"],
        "label": row["label"],
        "payload_version": int(row["payload_version"] or 1),
        "payload": json_loads(row["payload_json"], {}),
        "files_path": row["files_path"],
        "bytes": int(row["bytes"] or 0),
        "process_bytes": int(row["process_bytes"] or 0),
        "status": row["status"],
        "error": row["error"],
        "created_at": row["created_at"],
        "expires_at": row["expires_at"],
        "restored_at": row["restored_at"],
        "purged_at": row["purged_at"],
    }


def _optional_row_value(row: sqlite3.Row, key: str) -> Any:
    try:
        return row[key]
    except IndexError:
        return None


def _data_cleanup_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "cleanup_id": row["cleanup_id"],
        "request_id": row["request_id"],
        "target_type": row["target_type"],
        "target_id": row["target_id"],
        "level": row["level"],
        "components": json_loads(
            _optional_row_value(row, "components_json") or "[]", []
        ),
        "preset": _optional_row_value(row, "preset"),
        "task_ids": json_loads(row["task_ids_json"], []),
        "feedback_ids": json_loads(row["feedback_ids_json"], []),
        "summary": json_loads(row["summary_json"], {}),
        "bytes": int(row["bytes"] or 0),
        "files": int(row["files"] or 0),
        "status": row["status"],
        "residual_paths": json_loads(row["residual_paths_json"], []),
        "error": row["error"],
        "disposition": _optional_row_value(row, "disposition"),
        "trash_ids": (
            json_loads(_optional_row_value(row, "trash_ids_json") or "[]", [])
        ),
        "created_at": row["created_at"],
        "finished_at": row["finished_at"],
    }


def _task_from_row(row: sqlite3.Row) -> Task:
    keys = row.keys()

    def optional(name: str) -> Any:
        return row[name] if name in keys else None

    return Task(
        task_id=row["task_id"],
        plan_id=row["plan_id"],
        plan_version=row["plan_version"],
        task_type=row["task_type"],
        state=row["state"],
        outcome=row["outcome"],
        stop_reason=row["stop_reason"],
        input=json_loads(row["input_json"], {}),
        limits=json_loads(row["limits_json"], {}),
        output=json_loads(row["output_json"], {}),
        counters=json_loads(row["counters_json"], {}),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        started_at=row["started_at"],
        finished_at=row["finished_at"],
        site_key=row["site_key"],
        domain_key=row["domain_key"],
        market=row["market"],
        rule_path=row["rule_path"],
        rule_sha256=row["rule_sha256"],
        rule_package_sha256=row["rule_package_sha256"],
        archived_at=row["archived_at"],
        details_cleared_at=optional("details_cleared_at"),
        results_cleared_at=optional("results_cleared_at"),
        cleared_components=json_loads(optional("cleared_components_json"), {}) or {},
        lease_owner=row["lease_owner"],
        lease_token=int(row["lease_token"] or 0),
        lease_expires_at=row["lease_expires_at"],
        lease_heartbeat_at=row["lease_heartbeat_at"],
    )


def _rule_version_from_row(row: sqlite3.Row) -> RuleVersion:
    return RuleVersion(
        rule_id=row["rule_id"],
        rule_version=row["rule_version"],
        sha256=row["sha256"],
        path=row["path"],
        package_sha256=row["package_sha256"],
        status=row["status"],
        parent_version=row["parent_version"],
        source_build_id=row["source_build_id"],
        source_feedback_id=row["source_feedback_id"],
        created_at=row["created_at"],
        activated_at=row["activated_at"],
        activated_by=row["activated_by"],
        reviewed_by=row["reviewed_by"],
        reviewed_at=row["reviewed_at"],
        notes=row["notes"],
    )


def _rule_cleanup_blockers(references: dict[str, Any]) -> list[str]:
    blockers: list[str] = []
    if references.get("tasks"):
        blockers.append(f"仍有 {references['tasks']} 个运行引用")
    if references.get("builds_active"):
        blockers.append(f"有 {references['builds_active']} 个进行中的构建引用")
    if references.get("feedback"):
        blockers.append(f"仍有 {references['feedback']} 条反馈引用")
    if references.get("site_rules"):
        blockers.append(f"仍是 {references['site_rules']} 个站点的当前规则")
    if references.get("workbench_defs"):
        blockers.append(f"仍有 {references['workbench_defs']} 个任务定义指向")
    return blockers


def _rule_cleanup_from_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "cleanup_id": row["cleanup_id"],
        "request_id": row["request_id"],
        "rule_id": row["rule_id"],
        "rule_version": row["rule_version"],
        "sha256": row["sha256"],
        "path": row["path"],
        "bytes": int(row["bytes"]),
        "references": json_loads(row["references_json"], {}),
        "actor": row["actor"],
        "reason": row["reason"],
        "file_removed": bool(row["file_removed"]),
        "residual_path": row["residual_path"],
        "disposition": _optional_row_value(row, "disposition"),
        "trash_id": _optional_row_value(row, "trash_id"),
        "created_at": row["created_at"],
    }


def _site_rule_from_row(row: sqlite3.Row) -> SiteRule:
    keys = row.keys()
    return SiteRule(
        site_key=row["site_key"],
        rule_id=row["rule_id"],
        rule_version=row["rule_version"],
        sha256=row["sha256"],
        path=row["path"],
        retired_at=row["retired_at"] if "retired_at" in keys else None,
        retired_by=row["retired_by"] if "retired_by" in keys else None,
        updated_at=row["updated_at"],
    )


def _rule_activation_from_row(row: sqlite3.Row) -> RuleActivation:
    return RuleActivation(
        activation_id=row["activation_id"],
        request_id=row["request_id"],
        site_key=row["site_key"],
        rule_id=row["rule_id"],
        action=row["action"],
        from_version=row["from_version"],
        from_sha256=row["from_sha256"],
        to_version=row["to_version"],
        to_sha256=row["to_sha256"],
        reason=row["reason"],
        actor=row["actor"],
        created_at=row["created_at"],
    )


def _task_rule_activation_from_row(row: sqlite3.Row) -> TaskRuleActivation:
    return TaskRuleActivation(
        activation_id=row["activation_id"],
        request_id=row["request_id"],
        node_id=row["node_id"],
        rule_id=row["rule_id"],
        action=row["action"],
        from_version=row["from_version"],
        from_sha256=row["from_sha256"],
        to_version=row["to_version"],
        to_sha256=row["to_sha256"],
        reason=row["reason"],
        actor=row["actor"],
        created_at=row["created_at"],
    )


def _item_from_row(row: sqlite3.Row, *, state: str | None = None) -> WorkItem:
    return WorkItem(
        task_id=row["task_id"],
        item_id=row["item_id"],
        item_type=row["item_type"],
        url=row["url"],
        normalized_url=row["normalized_url"],
        stage=row["stage"],
        state=state or row["state"],
        attempts=int(row["attempts"]),
        failure_class=row["failure_class"],
        parent_url=row["parent_url"],
        discovered_from=row["discovered_from"],
        result=json_loads(row["result_json"], {}),
        updated_at=row["updated_at"],
    )
