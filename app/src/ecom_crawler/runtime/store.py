"""SQLite task ledger for the R06 runtime prototype."""

from __future__ import annotations

import json
import logging
import sqlite3
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .cleanup import PROCESS_COMPONENTS, RESULT_COMPONENTS
from .models import (
    BuildContinuation,
    BuildRecord,
    Lease,
    QualityFeedback,
    Task,
    WorkItem,
    json_dumps,
    json_loads,
    utc_now,
)
from .store_base import (
    ACTIVE_BUILD_STATES,
    CONTENT_RESET_TABLES,
    SCHEMA,
    SCHEMA_VERSION,
    TASK_COLUMNS,
    BuildContinuationConflictError,
    BuildDeleteError,
    CleanupError,
    FeedbackNotFoundError,
    FeedbackRequestConflictError,
    FeedbackTransitionError,
    LeaseLostError,
    RequestConflictError,
    RuleActivationConflictError,
    RuleActivationNotFoundError,
    RuleVersionError,
    SiteRuleNotFoundError,
    TaskNotFoundError,
    TaskTransitionError,
    TrashConflictError,
    TrashError,
    _backup_sqlite_connection,
    _build_continuation_from_row,
    _build_from_row,
    _feedback_from_row,
    _item_from_row,
    _lease_valid,
    _reconcile_items,
    _reject_in_flight,
    _require_lease,
    _task_from_row,
    _task_state,
    backup_ledger,
)
from .store_cleanup import CleanupStoreMixin
from .store_rules import RuleStoreMixin
from .store_workbench import WorkbenchStoreMixin

logger = logging.getLogger(__name__)

__all__ = [
    "ACTIVE_BUILD_STATES",
    "SCHEMA_VERSION",
    "BuildContinuationConflictError",
    "BuildDeleteError",
    "CleanupError",
    "FeedbackNotFoundError",
    "FeedbackRequestConflictError",
    "FeedbackTransitionError",
    "LeaseLostError",
    "RequestConflictError",
    "RuleActivationConflictError",
    "RuleActivationNotFoundError",
    "RuleVersionError",
    "SiteRuleNotFoundError",
    "TaskNotFoundError",
    "TaskStore",
    "TaskTransitionError",
    "TrashConflictError",
    "TrashError",
    "backup_ledger",
]


class TaskStore(RuleStoreMixin, WorkbenchStoreMixin, CleanupStoreMixin):
    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        self.path = Path(path)
        self.read_only = read_only
        if read_only:
            if not self.path.is_file():
                raise FileNotFoundError(
                    f"read-only task ledger does not exist: {self.path}"
                )
        else:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if self.read_only:
            # mode=ro refuses writes even if a handler forgets to check the
            # flag; query_only is a second guard on the same connection.
            connection = sqlite3.connect(
                f"{self.path.resolve().as_uri()}?mode=ro",
                uri=True,
                timeout=30,
                isolation_level=None,
            )
        else:
            connection = sqlite3.connect(
                self.path, timeout=30, isolation_level=None
            )
        connection.row_factory = sqlite3.Row
        if not self.read_only:
            connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA busy_timeout=30000")
        if self.read_only:
            connection.execute("PRAGMA query_only=ON")
        try:
            yield connection
        finally:
            connection.close()

    def _init_schema(self) -> None:
        with self._connect() as connection:
            had_ledger_tables = (
                connection.execute(
                    "SELECT 1 FROM sqlite_master "
                    "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
                ).fetchone()
                is not None
            )
            current_version = int(
                connection.execute("PRAGMA user_version").fetchone()[0]
            )
            if current_version > SCHEMA_VERSION:
                raise RuntimeError(
                    f"task ledger schema version {current_version} is newer than "
                    f"this build supports ({SCHEMA_VERSION}): {self.path}"
                )
            if had_ledger_tables and current_version < SCHEMA_VERSION:
                stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
                backup_path = self.path.with_name(
                    f"{self.path.name}.pre-migration-{stamp}.bak"
                )
                suffix = 1
                while backup_path.exists():
                    backup_path = self.path.with_name(
                        f"{self.path.name}.pre-migration-{stamp}-{suffix}.bak"
                    )
                    suffix += 1
                _backup_sqlite_connection(connection, backup_path)
                logger.info("task ledger migration backup: %s", backup_path)
            connection.executescript(SCHEMA)
            if current_version >= SCHEMA_VERSION:
                return
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._apply_schema_migrations(connection)
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def _apply_schema_migrations(self, connection: sqlite3.Connection) -> None:
        # Formal tasks used to inherit the trial defaults when an older
        # build or edit path did not clear them.  Normalize only the exact
        # 100/20/180 triple; operator-entered limits stay intact.
        connection.execute(
            "UPDATE workbench_task_defs "
            "SET limits_json = json_remove(limits_json, "
            "'$.max_urls', '$.max_products', '$.max_seconds') "
            "WHERE collection_mode = 'formal' "
            "AND json_valid(limits_json) "
            "AND json_extract(limits_json, '$.max_urls') = 100 "
            "AND json_extract(limits_json, '$.max_products') = 20 "
            "AND json_extract(limits_json, '$.max_seconds') = 180"
        )
        connection.execute("DROP INDEX IF EXISTS idx_rule_versions_one_active")
        task_columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(tasks)")
        }
        if "plan_id" not in task_columns and "rule_id" in task_columns:
            connection.execute("ALTER TABLE tasks RENAME COLUMN rule_id TO plan_id")
            connection.execute(
                "ALTER TABLE tasks RENAME COLUMN rule_version TO plan_version"
            )
        for column in (
            "site_key",
            "domain_key",
            "market",
            "rule_path",
            "rule_sha256",
            "rule_package_sha256",
            "archived_at",
            "details_cleared_at",
            "results_cleared_at",
            "cleared_components_json",
        ):
            if column not in task_columns:
                connection.execute(f"ALTER TABLE tasks ADD COLUMN {column} TEXT")
        connection.execute(
            "UPDATE tasks SET cleared_components_json = '{}' "
            "WHERE cleared_components_json IS NULL OR cleared_components_json = ''"
        )
        for row in connection.execute(
            "SELECT task_id, details_cleared_at, results_cleared_at, "
            "cleared_components_json FROM tasks"
        ).fetchall():
            mapping = json_loads(row["cleared_components_json"], {})
            if not isinstance(mapping, dict):
                mapping = {}
            changed = False
            if row["details_cleared_at"]:
                for component in PROCESS_COMPONENTS:
                    if component not in mapping:
                        mapping[component] = row["details_cleared_at"]
                        changed = True
            if row["results_cleared_at"]:
                for component in RESULT_COMPONENTS:
                    if component not in mapping:
                        mapping[component] = row["results_cleared_at"]
                        changed = True
            if changed:
                connection.execute(
                    "UPDATE tasks SET cleared_components_json = ? WHERE task_id = ?",
                    (json_dumps(mapping), row["task_id"]),
                )
        connection.execute("DROP TABLE IF EXISTS batch_sites")
        connection.execute("DROP TABLE IF EXISTS batches")
        connection.execute("DROP TABLE IF EXISTS batch_folders")
        connection.execute("DROP TABLE IF EXISTS workbench_batch_imports")
        connection.execute("DROP INDEX IF EXISTS idx_tasks_batch")
        if "batch_id" in task_columns:
            connection.execute("ALTER TABLE tasks DROP COLUMN batch_id")
        workbench_def_columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(workbench_task_defs)"
            )
        }
        if "browser_assist" not in workbench_def_columns:
            connection.execute(
                "ALTER TABLE workbench_task_defs ADD COLUMN "
                "browser_assist INTEGER NOT NULL DEFAULT 0"
            )
        if "dataset_reset_at" not in workbench_def_columns:
            connection.execute(
                "ALTER TABLE workbench_task_defs ADD COLUMN "
                "dataset_reset_at TEXT"
            )
        if "batch_id" in workbench_def_columns:
            connection.execute("DROP INDEX IF EXISTS idx_workbench_task_defs_batch")
            connection.execute(
                "ALTER TABLE workbench_task_defs DROP COLUMN batch_id"
            )
        build_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(builds)")
        }
        if "batch_id" in build_columns:
            connection.execute("DROP INDEX IF EXISTS idx_builds_batch_site")
            connection.execute("ALTER TABLE builds DROP COLUMN batch_id")
        if "proxy" not in build_columns:
            connection.execute("ALTER TABLE builds ADD COLUMN proxy TEXT")
        if "mode" not in build_columns:
            connection.execute(
                "ALTER TABLE builds ADD COLUMN mode TEXT NOT NULL DEFAULT 'build'"
            )
        if "harness_id" not in build_columns:
            connection.execute(
                "ALTER TABLE builds ADD COLUMN harness_id TEXT NOT NULL "
                "DEFAULT 'opencode'"
            )
        for column in (
            "origin_task_id",
            "feedback_id",
            "parent_build_id",
            "request_id",
            "source_rule_version",
            "source_rule_sha256",
            "target_rule_version",
            "target_rule_sha256",
            "error_class",
            "evidence_sha256",
        ):
            if column not in build_columns:
                connection.execute(f"ALTER TABLE builds ADD COLUMN {column} TEXT")
        for column in ("request_json", "change_summary_json", "validation_json"):
            if column not in build_columns:
                connection.execute(
                    f"ALTER TABLE builds ADD COLUMN {column} TEXT NOT NULL DEFAULT '{{}}'"
                )
        if "feedback_ids_json" not in build_columns:
            connection.execute(
                "ALTER TABLE builds ADD COLUMN feedback_ids_json TEXT NOT NULL DEFAULT '[]'"
            )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_builds_request "
            "ON builds(request_id) WHERE request_id IS NOT NULL"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_builds_origin_task "
            "ON builds(origin_task_id, created_at DESC)"
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_builds_feedback "
            "ON builds(feedback_id, created_at DESC)"
        )
        continuation_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(build_continuations)")
        }
        if "message_text" not in continuation_columns:
            connection.execute(
                "ALTER TABLE build_continuations "
                "ADD COLUMN message_text TEXT NOT NULL DEFAULT ''"
            )
        site_rule_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(site_rules)")
        }
        for column in ("retired_at", "retired_by"):
            if column not in site_rule_columns:
                connection.execute(
                    f"ALTER TABLE site_rules ADD COLUMN {column} TEXT"
                )
        rule_version_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(rule_versions)")
        }
        if "package_sha256" not in rule_version_columns:
            connection.execute(
                "ALTER TABLE rule_versions ADD COLUMN package_sha256 TEXT"
            )
        feedback_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(quality_feedback)")
        }
        if "batch_id" in feedback_columns:
            connection.execute(
                "ALTER TABLE quality_feedback DROP COLUMN batch_id"
            )
        if "applies_to" not in feedback_columns:
            connection.execute(
                "ALTER TABLE quality_feedback "
                "ADD COLUMN applies_to TEXT NOT NULL DEFAULT 'CURRENT_RUN'"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_rule_sha "
            "ON tasks(rule_sha256)"
        )
        if "lease_owner" not in task_columns:
            connection.execute("ALTER TABLE tasks ADD COLUMN lease_owner TEXT")
        if "lease_token" not in task_columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN lease_token INTEGER NOT NULL DEFAULT 0"
            )
        if "lease_expires_at" not in task_columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN lease_expires_at REAL"
            )
        if "lease_heartbeat_at" not in task_columns:
            connection.execute(
                "ALTER TABLE tasks ADD COLUMN lease_heartbeat_at REAL"
            )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_tasks_lease "
            "ON tasks(state, lease_expires_at)"
        )
        item_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(task_items)")
        }
        if "failure_class" not in item_columns:
            connection.execute(
                "ALTER TABLE task_items ADD COLUMN failure_class TEXT"
            )
        resource_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(task_resources)")
        }
        if "lease_token" not in resource_columns:
            connection.execute(
                "ALTER TABLE task_resources ADD COLUMN lease_token INTEGER"
            )
        if "expires_at" not in resource_columns:
            connection.execute(
                "ALTER TABLE task_resources ADD COLUMN expires_at REAL"
            )
        cleanup_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(data_cleanups)")
        }
        if "disposition" not in cleanup_columns:
            connection.execute(
                "ALTER TABLE data_cleanups ADD COLUMN disposition TEXT"
            )
        if "trash_ids_json" not in cleanup_columns:
            connection.execute(
                "ALTER TABLE data_cleanups ADD COLUMN trash_ids_json TEXT "
                "NOT NULL DEFAULT '[]'"
            )
        if "components_json" not in cleanup_columns:
            connection.execute(
                "ALTER TABLE data_cleanups ADD COLUMN components_json TEXT "
                "NOT NULL DEFAULT '[]'"
            )
        if "preset" not in cleanup_columns:
            connection.execute("ALTER TABLE data_cleanups ADD COLUMN preset TEXT")
        rule_cleanup_columns = {
            row["name"]
            for row in connection.execute("PRAGMA table_info(rule_cleanups)")
        }
        if "disposition" not in rule_cleanup_columns:
            connection.execute(
                "ALTER TABLE rule_cleanups ADD COLUMN disposition TEXT"
            )
        if "trash_id" not in rule_cleanup_columns:
            connection.execute(
                "ALTER TABLE rule_cleanups ADD COLUMN trash_id TEXT"
            )
        connection.execute(
            "CREATE UNIQUE INDEX IF NOT EXISTS idx_task_resources_browser_slot "
            "ON task_resources(resource_id) WHERE kind = 'browser_slot'"
        )

    def _insert_task(self, connection: sqlite3.Connection, task: Task) -> None:
        connection.execute(
            """
            INSERT INTO tasks (
                task_id, plan_id, plan_version, task_type, state, outcome,
                stop_reason, site_key, domain_key, market, rule_path, rule_sha256,
                rule_package_sha256, archived_at, input_json, limits_json,
                output_json, counters_json, created_at, updated_at, started_at,
                finished_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task.task_id,
                task.plan_id,
                task.plan_version,
                task.task_type,
                task.state,
                task.outcome,
                task.stop_reason,
                task.site_key,
                task.domain_key,
                task.market,
                task.rule_path,
                task.rule_sha256,
                task.rule_package_sha256,
                task.archived_at,
                json_dumps(task.input),
                json_dumps(task.limits),
                json_dumps(task.output),
                json_dumps(task.counters),
                task.created_at,
                task.updated_at,
                task.started_at,
                task.finished_at,
            ),
        )

    def create_task(self, task: Task) -> None:
        with self._connect() as connection:
            try:
                self._insert_task(connection, task)
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"task already exists: {task.task_id}") from exc

    def create_task_idempotent(
        self,
        task: Task,
        request_id: str,
        request_json: str,
        *,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
        node_id: str | None = None,
    ) -> tuple[Task, bool]:
        """Insert a task once per request id; return (task, created).

        When ``node_id`` is set, the run and its workbench mapping are inserted
        in the same transaction, so a product-path run cannot be created
        without a task owner.
        """
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                row = connection.execute(
                    "SELECT task_id, request_json FROM task_requests WHERE request_id = ?",
                    (request_id,),
                ).fetchone()
                if row is not None:
                    if str(row["request_json"]) != request_json:
                        raise RequestConflictError(
                            f"request_id {request_id} was used with a different request"
                        )
                    task_id = str(row["task_id"])
                    connection.commit()
                    existing = self.get_task(task_id)
                    if existing is None:
                        raise TaskNotFoundError(f"unknown task: {task_id}")
                    return existing, False
                self._insert_task(connection, task)
                if node_id:
                    self._link_workbench_run(
                        connection, node_id, task.task_id, utc_now()
                    )
                linked_feedback_ids = list(
                    dict.fromkeys(
                        [
                            *([feedback_id] if feedback_id else []),
                            *(feedback_ids or []),
                        ]
                    )
                )
                if linked_feedback_ids:
                    for linked_feedback_id in linked_feedback_ids:
                        updated = connection.execute(
                            "UPDATE quality_feedback SET status = 'RERUN_PENDING', rerun_task_id = ?, "
                            "updated_at = ? WHERE feedback_id = ? AND status = 'AWAITING_RERUN'",
                            (task.task_id, utc_now(), linked_feedback_id),
                        )
                        if updated.rowcount != 1:
                            raise FeedbackTransitionError(
                                "feedback no longer awaits a rerun"
                            )
                connection.execute(
                    """
                    INSERT INTO task_requests (request_id, task_id, request_json, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (request_id, task.task_id, request_json, utc_now()),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ValueError(f"task already exists: {task.task_id}") from exc
            except Exception:
                connection.rollback()
                raise
        return task, True

    def get_task_request(self, request_id: str, request_json: str) -> Task | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT task_id, request_json FROM task_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        if row is None:
            return None
        if row["request_json"] != request_json:
            raise RequestConflictError(f"request_id {request_id} was used with a different request")
        return self.get_task(row["task_id"])

    def get_task(self, task_id: str) -> Task | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
        return _task_from_row(row) if row else None

    def list_tasks(self, states: set[str] | None = None) -> list[Task]:
        query = "SELECT * FROM tasks"
        params: list[Any] = []
        if states:
            placeholders = ", ".join("?" for _ in states)
            query += f" WHERE state IN ({placeholders})"
            params.extend(sorted(states))
        query += " ORDER BY created_at DESC, task_id DESC"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [_task_from_row(row) for row in rows]

    def task_state_counts(self) -> dict[str, int]:
        """Count tasks per state without loading task payloads."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT state, COUNT(*) AS count FROM tasks GROUP BY state"
            ).fetchall()
        return {str(row["state"]): int(row["count"]) for row in rows}

    def count_stale_leases(self, now: float) -> int:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT COUNT(*) AS count FROM tasks "
                "WHERE state IN ('RUNNING', 'PAUSING', 'CANCELLING') "
                "AND lease_expires_at IS NOT NULL AND lease_expires_at <= ?",
                (float(now),),
            ).fetchone()
        return int(row["count"] or 0)

    def update_task(
        self,
        task_id: str,
        *,
        lease: Lease | None = None,
        expected_state: str | None = None,
        publish: Callable[[], None] | None = None,
        **fields: Any,
    ) -> bool:
        unknown = set(fields) - TASK_COLUMNS
        if unknown:
            raise ValueError(f"unknown task fields: {sorted(unknown)}")
        assignments: list[str] = []
        values: list[Any] = []
        for key, value in fields.items():
            column = key
            if key in {"input", "limits", "output", "counters"}:
                column = f"{key}_json"
                value = json_dumps(value)
            assignments.append(f"{column} = ?")
            values.append(value)
        if "updated_at" not in fields:
            assignments.append("updated_at = ?")
            values.append(utc_now())
        values.append(task_id)
        statement = f"UPDATE tasks SET {', '.join(assignments)} WHERE task_id = ?"
        if expected_state is not None:
            statement += " AND state = ?"
            values.append(expected_state)
        if lease is None and publish is None:
            with self._connect() as connection:
                return connection.execute(statement, values).rowcount == 1
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                if lease is not None:
                    _require_lease(connection, lease)
                if connection.execute(statement, values).rowcount != 1:
                    connection.rollback()
                    return False
                if publish is not None:
                    publish()
                connection.commit()
                return True
            except Exception:
                connection.rollback()
                raise

    def claim_tasks(
        self,
        owner: str,
        limit: int,
        ttl_seconds: float,
    ) -> list[tuple[Task, Lease]]:
        """Atomically claim up to ``limit`` queued tasks for one worker.

        Call :meth:`settle_expired_tasks` first so abandoned ``RUNNING`` tasks
        are back in ``QUEUED``.  Each claim increments the task's fencing
        token, which invalidates every older lease.
        """
        if limit < 1:
            return []
        now = time.time()
        claimed_at = utc_now()
        expires_at = now + max(float(ttl_seconds), 0.1)
        claimed: list[tuple[Task, Lease]] = []
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                rows = connection.execute(
                    """
                    SELECT * FROM tasks
                    WHERE archived_at IS NULL
                      AND state = 'QUEUED'
                      AND (
                          lease_owner IS NULL
                          OR lease_expires_at IS NULL
                          OR lease_expires_at <= ?
                      )
                    ORDER BY created_at, task_id
                    LIMIT ?
                    """,
                    (now, limit),
                ).fetchall()
                for row in rows:
                    token = int(row["lease_token"] or 0) + 1
                    cursor = connection.execute(
                        """
                        UPDATE tasks
                        SET state = 'RUNNING',
                            lease_owner = ?,
                            lease_token = ?,
                            lease_expires_at = ?,
                            lease_heartbeat_at = ?,
                            started_at = COALESCE(started_at, ?),
                            updated_at = ?
                        WHERE task_id = ?
                          AND state = 'QUEUED'
                          AND (
                              lease_owner IS NULL
                              OR lease_expires_at IS NULL
                              OR lease_expires_at <= ?
                          )
                        """,
                        (
                            owner,
                            token,
                            expires_at,
                            now,
                            claimed_at,
                            claimed_at,
                            row["task_id"],
                            now,
                        ),
                    )
                    if cursor.rowcount != 1:
                        continue
                    fresh = connection.execute(
                        "SELECT * FROM tasks WHERE task_id = ?",
                        (row["task_id"],),
                    ).fetchone()
                    if fresh is None:
                        continue
                    claimed.append(
                        (
                            _task_from_row(fresh),
                            Lease(
                                task_id=str(row["task_id"]),
                                owner=owner,
                                token=token,
                                expires_at=expires_at,
                            ),
                        )
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return claimed

    def check_lease(self, lease: Lease) -> bool:
        with self._connect() as connection:
            return _lease_valid(connection, lease)

    def assert_lease(self, lease: Lease) -> None:
        if not self.check_lease(lease):
            raise LeaseLostError(
                f"lease for task {lease.task_id} is no longer owned by {lease.owner}"
            )

    def renew_lease(self, lease: Lease, ttl_seconds: float) -> bool:
        """Extend a lease; return False when the worker no longer owns it."""
        now = time.time()
        expires_at = now + max(float(ttl_seconds), 0.1)
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE tasks
                SET lease_expires_at = ?,
                    lease_heartbeat_at = ?
                WHERE task_id = ?
                  AND lease_owner = ?
                  AND lease_token = ?
                  AND lease_expires_at IS NOT NULL
                  AND lease_expires_at > ?
                  AND state IN ('RUNNING', 'PAUSING', 'CANCELLING')
                """,
                (
                    expires_at,
                    now,
                    lease.task_id,
                    lease.owner,
                    lease.token,
                    now,
                ),
            )
            return cursor.rowcount == 1

    def release_lease(self, lease: Lease) -> None:
        """Release a lease without resetting the task's fencing token."""
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE tasks
                SET lease_owner = NULL,
                    lease_expires_at = NULL,
                    lease_heartbeat_at = NULL,
                    updated_at = ?
                WHERE task_id = ?
                  AND lease_owner = ?
                  AND lease_token = ?
                """,
                (utc_now(), lease.task_id, lease.owner, lease.token),
            )

    def lease_info(self, task_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT lease_owner, lease_token, lease_expires_at, lease_heartbeat_at
                FROM tasks WHERE task_id = ?
                """,
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            "owner": row["lease_owner"],
            "token": int(row["lease_token"] or 0),
            "expires_at": row["lease_expires_at"],
            "heartbeat_at": row["lease_heartbeat_at"],
        }

    def request_start(self, task_id: str) -> Task:
        """Move a DRAFT task to QUEUED; repeated starts are idempotent."""
        return self._transition(
            task_id,
            action="start",
            allowed={"DRAFT"},
            idempotent={"QUEUED", "RUNNING", "CANCELLED", "FINISHED"},
            target="QUEUED",
        )

    def request_pause(self, task_id: str) -> Task:
        """Request a pause.

        A queued task has no in-flight items and pauses directly.  A running
        task first moves to PAUSING and settles to PAUSED after the runner
        drains in-flight work.
        """
        return self._transition(
            task_id,
            action="pause",
            allowed={"QUEUED", "RUNNING"},
            idempotent={"PAUSING", "PAUSED"},
            target={"QUEUED": "PAUSED", "RUNNING": "PAUSING"},
        )

    def request_resume(self, task_id: str) -> Task:
        """Requeue a PAUSED task; a running or queued task is returned as-is."""
        return self._transition(
            task_id,
            action="resume",
            allowed={"PAUSED"},
            idempotent={"QUEUED", "RUNNING"},
            target="QUEUED",
        )

    def continue_task(
        self,
        task_id: str,
        *,
        limits: dict[str, Any],
        input: dict[str, Any],
        reset_navigation: bool,
    ) -> Task:
        """Requeue a budget-exhausted task in place, keeping accepted work.

        Only ``FINISHED``, unarchived tasks can continue.  The caller has
        already decided whether pending work or a discovery truncation makes a
        continuation meaningful; this method additionally requires pending
        work unless navigation items are reset.
        """
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                row = connection.execute(
                    "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                if row is None:
                    raise TaskNotFoundError(f"unknown task: {task_id}")
                if row["archived_at"] is not None:
                    raise TaskTransitionError(
                        f"cannot continue archived task {task_id}"
                    )
                if row["state"] != "FINISHED":
                    raise TaskTransitionError(
                        f"cannot continue task {task_id} in state {row['state']}"
                    )
                if row["stop_reason"] != "BUDGET_EXHAUSTED":
                    raise TaskTransitionError(f"task {task_id} was not stopped by a budget")
                pending = connection.execute(
                    "SELECT COUNT(*) AS count FROM task_items "
                    "WHERE task_id = ? AND state IN ('PENDING', 'IN_FLIGHT')",
                    (task_id,),
                ).fetchone()
                if int(pending["count"]) == 0 and not reset_navigation:
                    raise TaskTransitionError(
                        f"task {task_id} has no pending work to continue"
                    )
                counters = json_loads(row["counters_json"], {}) or {}
                if not isinstance(counters, dict):
                    counters = {}
                counters.pop("discovery_limit", None)
                counters["run_seconds"] = 0
                counters["continued_at"] = now
                connection.execute(
                    """
                    UPDATE tasks
                    SET state = 'QUEUED', outcome = NULL, stop_reason = NULL,
                        finished_at = NULL, limits_json = ?, input_json = ?,
                        counters_json = ?, lease_owner = NULL,
                        lease_expires_at = NULL, lease_heartbeat_at = NULL,
                        updated_at = ?
                    WHERE task_id = ?
                    """,
                    (
                        json_dumps(limits),
                        json_dumps(input),
                        json_dumps(counters),
                        now,
                        task_id,
                    ),
                )
                if reset_navigation:
                    connection.execute(
                        """
                        UPDATE task_items
                        SET state = 'PENDING', attempts = 0,
                            failure_class = NULL, updated_at = ?
                        WHERE task_id = ? AND item_type = 'navigation'
                        """,
                        (now, task_id),
                    )
                connection.execute(
                    "DELETE FROM workbench_recent_dismissals WHERE task_id = ?",
                    (task_id,),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        task = self.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"unknown task: {task_id}")
        return task

    def request_cancel(self, task_id: str) -> Task:
        """Cancel a task; running work first moves to CANCELLING."""
        return self._transition(
            task_id,
            action="cancel",
            allowed={"DRAFT", "QUEUED", "RUNNING", "PAUSING", "PAUSED"},
            idempotent={"CANCELLING", "CANCELLED"},
            target={"RUNNING": "CANCELLING", "PAUSING": "CANCELLING"},
            default_target="CANCELLED",
            finalize_cancel=True,
        )

    def request_archive(self, task_id: str) -> Task:
        """Hide a terminal task in the recycle area; only visibility changes."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                row = connection.execute(
                    "SELECT state, archived_at FROM tasks WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
                if row is None:
                    raise TaskNotFoundError(f"unknown task: {task_id}")
                if row["archived_at"] is None:
                    if row["state"] not in {"FINISHED", "CANCELLED"}:
                        raise TaskTransitionError(
                            f"cannot archive task {task_id} in state {row['state']}"
                        )
                    connection.execute(
                        "UPDATE tasks SET archived_at = ?, updated_at = ? WHERE task_id = ?",
                        (utc_now(), utc_now(), task_id),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        task = self.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"unknown task: {task_id}")
        return task

    def request_restore(self, task_id: str) -> Task:
        """Restore an archived task to the normal list; no re-collection."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                row = connection.execute(
                    "SELECT archived_at FROM tasks WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
                if row is None:
                    raise TaskNotFoundError(f"unknown task: {task_id}")
                if row["archived_at"] is not None:
                    connection.execute(
                        "UPDATE tasks SET archived_at = NULL, updated_at = ? WHERE task_id = ?",
                        (utc_now(), task_id),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        task = self.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"unknown task: {task_id}")
        return task

    def _transition(
        self,
        task_id: str,
        *,
        action: str,
        allowed: set[str],
        idempotent: set[str],
        target: str | dict[str, str],
        default_target: str | None = None,
        finalize_cancel: bool = False,
    ) -> Task:
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                row = connection.execute(
                    "SELECT state FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                if row is None:
                    raise TaskNotFoundError(f"unknown task: {task_id}")
                state = str(row["state"])
                if state in idempotent:
                    connection.commit()
                elif state not in allowed:
                    raise TaskTransitionError(
                        f"cannot {action} task {task_id} in state {state}"
                    )
                else:
                    next_state = (
                        target.get(state, default_target)
                        if isinstance(target, dict)
                        else target
                    )
                    if not next_state:
                        raise TaskTransitionError(
                            f"cannot {action} task {task_id} in state {state}"
                        )
                    fields: dict[str, Any] = {
                        "state": next_state,
                        "updated_at": now,
                    }
                    if finalize_cancel and next_state == "CANCELLED":
                        fields.update(
                            outcome="CANCELLED",
                            stop_reason="USER_CANCELLED",
                            finished_at=now,
                        )
                    assignments = ", ".join(f"{key} = ?" for key in fields)
                    connection.execute(
                        f"UPDATE tasks SET {assignments} WHERE task_id = ?",
                        [*fields.values(), task_id],
                    )
                    connection.commit()
            except Exception:
                connection.rollback()
                raise
        task = self.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"unknown task: {task_id}")
        return task

    def add_item(self, item: WorkItem, *, lease: Lease | None = None) -> bool:
        values = (
            item.task_id,
            item.item_id,
            item.item_type,
            item.url,
            item.normalized_url,
            item.stage,
            item.state,
            item.attempts,
            item.failure_class,
            item.parent_url,
            item.discovered_from,
            json_dumps(item.result),
            item.updated_at,
        )
        statement = """
            INSERT OR IGNORE INTO task_items (
                task_id, item_id, item_type, url, normalized_url, stage,
                state, attempts, failure_class, parent_url, discovered_from,
                result_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """
        if lease is None:
            with self._connect() as connection:
                cursor = connection.execute(statement, values)
                return cursor.rowcount == 1
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                _require_lease(connection, lease)
                cursor = connection.execute(statement, values)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cursor.rowcount == 1

    def claim_items(
        self,
        task_id: str,
        limit: int,
        *,
        lease: Lease | None = None,
    ) -> list[WorkItem]:
        if limit < 1:
            return []
        claimed: list[WorkItem] = []
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                if lease is not None:
                    _require_lease(connection, lease)
                    if _task_state(connection, task_id) != "RUNNING":
                        connection.rollback()
                        return []
                rows = connection.execute(
                    """
                    SELECT * FROM task_items
                    WHERE task_id = ? AND state = 'PENDING'
                    ORDER BY rowid
                    LIMIT ?
                    """,
                    (task_id, limit),
                ).fetchall()
                now = utc_now()
                for row in rows:
                    cursor = connection.execute(
                        """
                        UPDATE task_items
                        SET state = 'IN_FLIGHT', attempts = attempts + 1, updated_at = ?
                        WHERE task_id = ? AND item_id = ? AND state = 'PENDING'
                        """,
                        (now, task_id, row["item_id"]),
                    )
                    if cursor.rowcount == 1:
                        item = _item_from_row(row, state="IN_FLIGHT")
                        item.attempts = int(row["attempts"]) + 1
                        claimed.append(item)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return claimed

    def mark_item(
        self,
        task_id: str,
        item_id: str,
        state: str,
        result: dict[str, Any] | None = None,
        *,
        failure_class: str | None = None,
        lease: Lease | None = None,
    ) -> str:
        values = (
            state,
            failure_class,
            json_dumps(result or {}),
            utc_now(),
            task_id,
            item_id,
        )
        statement = """
            UPDATE task_items
            SET state = ?, failure_class = ?, result_json = ?, updated_at = ?
            WHERE task_id = ? AND item_id = ?
        """
        if lease is None:
            with self._connect() as connection:
                connection.execute(statement, values)
            return state
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                _require_lease(connection, lease)
                if _task_state(connection, task_id) == "CANCELLING":
                    state = "FAILED"
                    cancelled = {"reason": "task_cancelled", "failure_class": "blocked"}
                    values = (state, "blocked", json_dumps(cancelled), *values[3:])
                connection.execute(statement, values)
                connection.commit()
                return state
            except Exception:
                connection.rollback()
                raise

    def reconcile_task(
        self,
        task_id: str,
        max_attempts: int,
        *,
        lease: Lease | None = None,
        cancel: bool = False,
    ) -> dict[str, int]:
        """Reset in-flight items after a crash; fail those out of attempts."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                if lease is not None:
                    _require_lease(connection, lease)
                now = utc_now()
                if cancel:
                    rejected = _reject_in_flight(connection, task_id, now)
                    result = {"in_flight": rejected, "reset": 0, "failed": rejected}
                else:
                    result = _reconcile_items(connection, task_id, max_attempts, now)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return result

    def settle_expired_tasks(self) -> dict[str, Any]:
        """Settle tasks whose lease expired, leaving live leases untouched.

        ``RUNNING`` returns to ``QUEUED`` and resets in-flight items;
        ``PAUSING`` settles to ``PAUSED`` after the same reset; ``CANCELLING``
        becomes ``CANCELLED`` and rejects in-flight results.  This is the
        cross-process counterpart of the old single-worker startup recovery.
        """
        now = time.time()
        now_iso = utc_now()
        task_ids: list[str] = []
        task_tokens: dict[str, int] = {}
        item_reports: dict[str, dict[str, int]] = {}
        requeued = 0
        paused = 0
        cancelled = 0
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                rows = connection.execute(
                    """
                    SELECT * FROM tasks
                    WHERE state IN ('RUNNING', 'PAUSING', 'CANCELLING')
                      AND (
                          lease_owner IS NULL
                          OR lease_expires_at IS NULL
                          OR lease_expires_at <= ?
                      )
                    """,
                    (now,),
                ).fetchall()
                for row in rows:
                    task_id = str(row["task_id"])
                    task_ids.append(task_id)
                    task_tokens[task_id] = int(row["lease_token"] or 0)
                    max_attempts = int(
                        json_loads(row["limits_json"], {}).get("max_attempts", 2)
                    )
                    if row["state"] == "RUNNING":
                        reconciled = _reconcile_items(
                            connection, task_id, max_attempts, now_iso
                        )
                        item_reports[task_id] = reconciled
                        connection.execute(
                            """
                            UPDATE tasks
                            SET state = 'QUEUED', outcome = NULL,
                                stop_reason = NULL, finished_at = NULL,
                                output_json = json_set(output_json, '$.recovered_at', ?,
                                    '$.recovery_takeover_in_flight', ?,
                                    '$.recovery_takeover_reset', ?,
                                    '$.recovery_takeover_failed', ?),
                                lease_owner = NULL, lease_expires_at = NULL,
                                lease_heartbeat_at = NULL, updated_at = ?
                            WHERE task_id = ?
                            """,
                            (
                                now_iso,
                                reconciled["in_flight"],
                                reconciled["reset"],
                                reconciled["failed"],
                                now_iso,
                                task_id,
                            ),
                        )
                        requeued += 1
                    elif row["state"] == "PAUSING":
                        reconciled = _reconcile_items(
                            connection, task_id, max_attempts, now_iso
                        )
                        item_reports[task_id] = reconciled
                        connection.execute(
                            """
                            UPDATE tasks
                            SET state = 'PAUSED',
                                output_json = json_set(output_json, '$.recovered_at', ?,
                                    '$.recovery_takeover_in_flight', ?,
                                    '$.recovery_takeover_reset', ?,
                                    '$.recovery_takeover_failed', ?),
                                lease_owner = NULL, lease_expires_at = NULL,
                                lease_heartbeat_at = NULL, updated_at = ?
                            WHERE task_id = ?
                            """,
                            (
                                now_iso,
                                reconciled["in_flight"],
                                reconciled["reset"],
                                reconciled["failed"],
                                now_iso,
                                task_id,
                            ),
                        )
                        paused += 1
                    else:
                        rejected = _reject_in_flight(connection, task_id, now_iso)
                        item_reports[task_id] = {
                            "in_flight": rejected,
                            "reset": 0,
                            "failed": rejected,
                        }
                        connection.execute(
                            """
                            UPDATE tasks
                            SET state = 'CANCELLED', outcome = 'CANCELLED',
                                stop_reason = 'USER_CANCELLED',
                                output_json = json_set(output_json, '$.recovered_at', ?,
                                    '$.recovery_export_pending', 1,
                                    '$.recovery_takeover_in_flight', ?,
                                    '$.recovery_takeover_reset', 0,
                                    '$.recovery_takeover_failed', ?),
                                finished_at = ?, updated_at = ?,
                                lease_owner = NULL, lease_expires_at = NULL,
                                lease_heartbeat_at = NULL
                            WHERE task_id = ?
                            """,
                            (now_iso, rejected, rejected, now_iso, now_iso, task_id),
                        )
                        cancelled += 1
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {
            "recovered": len(task_ids),
            "requeued": requeued,
            "paused": paused,
            "cancelled": cancelled,
            "task_ids": task_ids,
            "task_tokens": task_tokens,
            "items": item_reports,
        }

    def recover_orphaned_tasks(self) -> dict[str, Any]:
        """Backward-compatible alias for :meth:`settle_expired_tasks`."""
        return self.settle_expired_tasks()

    def cancelled_tasks_pending_export(self) -> list[Task]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE state = 'CANCELLED' "
                "AND json_extract(output_json, '$.recovery_export_pending') = 1"
            ).fetchall()
        return [_task_from_row(row) for row in rows]

    def reset_in_flight(self, task_id: str) -> int:
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE task_items
                SET state = 'PENDING', failure_class = NULL, updated_at = ?
                WHERE task_id = ? AND state = 'IN_FLIGHT'
                """,
                (utc_now(), task_id),
            )
            return cursor.rowcount

    def items(self, task_id: str, item_type: str | None = None) -> list[WorkItem]:
        query = "SELECT * FROM task_items WHERE task_id = ?"
        params: list[Any] = [task_id]
        if item_type:
            query += " AND item_type = ?"
            params.append(item_type)
        query += " ORDER BY rowid"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [_item_from_row(row) for row in rows]

    def item_counts(self, task_id: str, item_type: str | None = None) -> dict[str, int]:
        query = (
            "SELECT state, COUNT(*) AS count FROM task_items WHERE task_id = ?"
        )
        params: list[Any] = [task_id]
        if item_type:
            query += " AND item_type = ?"
            params.append(item_type)
        query += " GROUP BY state"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return {row["state"]: int(row["count"]) for row in rows}

    def count_items(self, task_id: str, item_type: str | None = None) -> int:
        return sum(self.item_counts(task_id, item_type).values())

    def item_counts_by_task(
        self, task_ids: list[str]
    ) -> dict[str, dict[str, dict[str, int]]]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT task_id, item_type, state, COUNT(*) AS count FROM task_items
                WHERE task_id IN (SELECT value FROM json_each(?))
                GROUP BY task_id, item_type, state
                """,
                (json_dumps(task_ids),),
            ).fetchall()
        counts: dict[str, dict[str, dict[str, int]]] = {}
        for row in rows:
            by_type = counts.setdefault(row["task_id"], {})
            by_type.setdefault(row["item_type"], {})[row["state"]] = row["count"]
        return counts

    def discovery_counts(self, task_id: str) -> list[dict[str, Any]]:
        """Aggregate discovery evidence without loading product rows."""
        query = """
            SELECT discovered_from AS source, item_type, state, COUNT(*) AS count
            FROM task_items
            WHERE task_id = ?
            GROUP BY discovered_from, item_type, state
        """
        with self._connect() as connection:
            rows = connection.execute(query, (task_id,)).fetchall()
        return [
            {
                "source": row["source"],
                "item_type": row["item_type"],
                "state": row["state"],
                "count": int(row["count"]),
            }
            for row in rows
        ]

    def item_source_counts(self, task_id: str, item_type: str) -> list[dict[str, Any]]:
        """Return the source facet for one item kind, ignoring pagination."""
        query = """
            SELECT discovered_from AS source, COUNT(*) AS count
            FROM task_items
            WHERE task_id = ? AND item_type = ?
            GROUP BY discovered_from
            ORDER BY count DESC, source
        """
        with self._connect() as connection:
            rows = connection.execute(query, (task_id, item_type)).fetchall()
        return [
            {"source": row["source"], "count": int(row["count"])} for row in rows
        ]

    def discovery_samples(
        self, task_id: str, source: str | None, limit: int = 3
    ) -> list[WorkItem]:
        """Return a bounded sample, preferring product items over navigation."""
        where = "task_id = ? AND discovered_from IS NULL"
        params: list[Any] = [task_id]
        if source is not None:
            where = "task_id = ? AND discovered_from = ?"
            params.append(source)
        query = f"""
            SELECT * FROM task_items
            WHERE {where}
            ORDER BY CASE item_type WHEN 'product' THEN 0 ELSE 1 END, rowid
            LIMIT ?
        """
        params.append(max(1, limit))
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [_item_from_row(row) for row in rows]

    def add_resource(
        self,
        task_id: str,
        resource_id: str,
        kind: str,
        *,
        pid: int | None = None,
        path: str | Path | None = None,
        lease_token: int | None = None,
    ) -> None:
        """Record a process or filesystem resource owned by a task.

        The browser adapter registers its process and profile directory here so
        normal completion and crash recovery can clean both up.  The optional
        lease token keeps a stale holder from deleting the resources of the
        worker that took the task over.
        """
        with self._connect() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO task_resources (
                    task_id, resource_id, kind, pid, path, lease_token, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    resource_id,
                    kind,
                    int(pid) if pid is not None else None,
                    str(path) if path is not None else None,
                    int(lease_token) if lease_token is not None else None,
                    utc_now(),
                ),
            )

    def claim_browser_slot(
        self,
        *,
        task_id: str,
        lease_token: int,
        limit: int,
        ttl_seconds: float,
    ) -> str | None:
        """Atomically claim one of ``limit`` browser slots across workers."""
        if limit <= 0:
            return None
        now = time.time()
        expires_at = now + max(float(ttl_seconds), 1.0)
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM task_resources "
                "WHERE kind = 'browser_slot' AND expires_at IS NOT NULL "
                "AND expires_at <= ?",
                (now,),
            )
            for index in range(limit):
                resource_id = f"browser-slot:{index}"
                cursor = connection.execute(
                    """
                    INSERT OR IGNORE INTO task_resources (
                        task_id, resource_id, kind, lease_token, expires_at, created_at
                    ) VALUES (?, ?, 'browser_slot', ?, ?, ?)
                    """,
                    (task_id, resource_id, int(lease_token), expires_at, utc_now()),
                )
                if cursor.rowcount:
                    return resource_id
        return None

    def renew_browser_slot(
        self, task_id: str, resource_id: str, *, ttl_seconds: float
    ) -> bool:
        expires_at = time.time() + max(float(ttl_seconds), 1.0)
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE task_resources SET expires_at = ? "
                "WHERE task_id = ? AND resource_id = ? AND kind = 'browser_slot'",
                (expires_at, task_id, resource_id),
            )
            return cursor.rowcount > 0

    def release_browser_slot(self, task_id: str, resource_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM task_resources "
                "WHERE task_id = ? AND resource_id = ? AND kind = 'browser_slot'",
                (task_id, resource_id),
            )

    def list_resources(
        self,
        task_id: str | None = None,
        *,
        lease_token: int | None = None,
    ) -> list[dict[str, Any]]:
        query = "SELECT * FROM task_resources"
        clauses: list[str] = []
        params: list[Any] = []
        if task_id is not None:
            clauses.append("task_id = ?")
            params.append(task_id)
        if lease_token is not None:
            clauses.append("lease_token = ?")
            params.append(int(lease_token))
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY created_at, resource_id"
        with self._connect() as connection:
            rows = connection.execute(query, params).fetchall()
        return [
            {
                "task_id": row["task_id"],
                "resource_id": row["resource_id"],
                "kind": row["kind"],
                "pid": row["pid"],
                "path": row["path"],
                "lease_token": row["lease_token"],
                "expires_at": row["expires_at"],
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def remove_resource(self, task_id: str, resource_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM task_resources WHERE task_id = ? AND resource_id = ?",
                (task_id, resource_id),
            )

    def clear_resources(self, task_id: str) -> None:
        with self._connect() as connection:
            connection.execute(
                "DELETE FROM task_resources WHERE task_id = ?", (task_id,)
            )












    # Cleanup and trash persistence methods live in store_cleanup.py.



















    def claim_queued_build(self, build_id: str) -> BuildRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "UPDATE builds SET state = 'CREATED', updated_at = ? "
                "WHERE build_id = ? AND state = 'QUEUED' RETURNING *",
                (utc_now(), build_id),
            ).fetchone()
        return _build_from_row(row) if row else None

    def claim_build_validation(self, build_id: str) -> bool:
        with self._connect() as connection:
            updated = connection.execute(
                """
                UPDATE builds SET state = 'VALIDATING', updated_at = ?
                WHERE build_id = ? AND state IN ('CREATED', 'RUNNING', 'PAUSING', 'PAUSED')
                """,
                (utc_now(), build_id),
            )
        return updated.rowcount == 1

    def create_build(self, build: BuildRecord) -> None:
        with self._connect() as connection, connection:
            try:
                connection.execute(
                    """
                    INSERT INTO builds (
                        build_id, site_key, origin_task_id, state, outcome,
                        workspace, session_id, model_json, proxy, error, rule_id,
                        rule_version, rule_path, mode, harness_id, feedback_id,
                        feedback_ids_json, parent_build_id, request_id,
                        request_json, source_rule_version, source_rule_sha256,
                        target_rule_version, target_rule_sha256, error_class,
                        change_summary_json, validation_json, evidence_sha256,
                        created_at, updated_at, started_at, finished_at
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        build.build_id,
                        build.site_key,
                        build.origin_task_id,
                        build.state,
                        build.outcome,
                        build.workspace,
                        build.session_id,
                        json_dumps(build.model or {}),
                        build.proxy,
                        build.error,
                        build.rule_id,
                        build.rule_version,
                        build.rule_path,
                        build.mode,
                        build.harness_id,
                        build.feedback_id,
                        json_dumps(build.feedback_ids or []),
                        build.parent_build_id,
                        build.request_id,
                        json_dumps(build.request or {}),
                        build.source_rule_version,
                        build.source_rule_sha256,
                        build.target_rule_version,
                        build.target_rule_sha256,
                        build.error_class,
                        json_dumps(build.change_summary or {}),
                        json_dumps(build.validation or {}),
                        build.evidence_sha256,
                        build.created_at,
                        build.updated_at,
                        build.started_at,
                        build.finished_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"build already exists: {build.build_id}") from exc

    def get_build_by_request_id(self, request_id: str) -> BuildRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM builds WHERE request_id = ?", (request_id,)
            ).fetchone()
        return _build_from_row(row) if row else None

    def get_build(self, build_id: str) -> BuildRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM builds WHERE build_id = ?", (build_id,)
            ).fetchone()
        return _build_from_row(row) if row else None

    def get_build_continuation(
        self, request_id: str
    ) -> BuildContinuation | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM build_continuations WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return _build_continuation_from_row(row) if row else None

    def list_build_continuations(
        self, build_id: str, *, limit: int = 20
    ) -> list[BuildContinuation]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM build_continuations
                WHERE build_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (build_id, max(1, int(limit))),
            ).fetchall()
        return [_build_continuation_from_row(row) for row in rows]

    def create_build_continuation(
        self, continuation: BuildContinuation
    ) -> BuildContinuation:
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO build_continuations (
                        request_id, build_id, message_sha256, message_chars,
                        message_text, state, error, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        continuation.request_id,
                        continuation.build_id,
                        continuation.message_sha256,
                        continuation.message_chars,
                        continuation.message_text,
                        continuation.state,
                        continuation.error,
                        continuation.created_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                existing = self.get_build_continuation(
                    continuation.request_id
                )
                if existing and (
                    existing.build_id == continuation.build_id
                    and existing.message_sha256 == continuation.message_sha256
                ):
                    return existing
                raise BuildContinuationConflictError(
                    f"continuation request_id already used: "
                    f"{continuation.request_id}"
                ) from exc
        created = self.get_build_continuation(continuation.request_id)
        if created is None:
            raise ValueError("build continuation insert was not visible")
        return created

    def update_build_continuation(
        self,
        request_id: str,
        *,
        state: str,
        error: str | None = None,
    ) -> BuildContinuation:
        if state not in {"ACCEPTED", "FAILED"}:
            raise ValueError(f"unsupported continuation state: {state!r}")
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE build_continuations
                SET state = ?, error = ?
                WHERE request_id = ?
                """,
                (state, error, request_id),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"unknown build continuation: {request_id}")
        updated = self.get_build_continuation(request_id)
        if updated is None:
            raise ValueError(f"unknown build continuation: {request_id}")
        return updated

    def list_builds(
        self,
        *,
        site_key: str | None = None,
        origin_task_id: str | None = None,
        feedback_id: str | None = None,
        states: set[str] | None = None,
        limit: int | None = 50,
        oldest_first: bool = False,
    ) -> list[BuildRecord]:
        query = "SELECT * FROM builds"
        clauses: list[str] = []
        values: list[Any] = []
        if site_key is not None:
            clauses.append("site_key = ?")
            values.append(site_key)
        if origin_task_id is not None:
            clauses.append("origin_task_id = ?")
            values.append(origin_task_id)
        if feedback_id is not None:
            clauses.append("feedback_id = ?")
            values.append(feedback_id)
        if states:
            placeholders = ", ".join("?" for _ in states)
            clauses.append(f"state IN ({placeholders})")
            values.extend(sorted(states))
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        if oldest_first:
            query += " ORDER BY rowid ASC"
        else:
            query += " ORDER BY created_at DESC, rowid DESC"
        if limit is not None:
            query += " LIMIT ?"
            values.append(max(1, int(limit)))
        with self._connect() as connection:
            rows = connection.execute(query, values).fetchall()
        return [_build_from_row(row) for row in rows]

    def build_state_counts(self, states: set[str] | None = None) -> dict[str, int]:
        """Count builds per state (optionally limited to a state set)."""
        query = "SELECT state, COUNT(*) AS count FROM builds"
        values: list[Any] = []
        if states:
            placeholders = ", ".join("?" for _ in states)
            query += f" WHERE state IN ({placeholders})"
            values.extend(sorted(states))
        query += " GROUP BY state"
        with self._connect() as connection:
            rows = connection.execute(query, values).fetchall()
        return {str(row["state"]): int(row["count"]) for row in rows}

    def build_delete_references(
        self, build_ids: list[str]
    ) -> dict[str, dict[str, list[dict[str, Any]]]]:
        """Return rule-version and feedback rows that point at these builds."""

        ids = sorted({item for item in build_ids if item})
        references: dict[str, dict[str, list[dict[str, Any]]]] = {
            build_id: {"rule_versions": [], "feedback": []} for build_id in ids
        }
        if not ids:
            return references
        placeholders = ", ".join("?" for _ in ids)
        with self._connect() as connection:
            for row in connection.execute(
                f"SELECT rule_id, rule_version, source_build_id FROM rule_versions "
                f"WHERE source_build_id IN ({placeholders}) "
                "ORDER BY rule_id, rule_version",
                ids,
            ):
                references[str(row["source_build_id"])]["rule_versions"].append(
                    {
                        "rule_id": str(row["rule_id"]),
                        "rule_version": str(row["rule_version"]),
                    }
                )
            for row in connection.execute(
                f"SELECT feedback_id, task_id, status, repair_build_id "
                f"FROM quality_feedback WHERE repair_build_id IN ({placeholders}) "
                "ORDER BY created_at DESC",
                ids,
            ):
                references[str(row["repair_build_id"])]["feedback"].append(
                    {
                        "feedback_id": str(row["feedback_id"]),
                        "task_id": str(row["task_id"]),
                        "status": str(row["status"]),
                    }
                )
        return references

    def build_continuation_counts(self, build_ids: list[str]) -> dict[str, int]:
        ids = sorted({item for item in build_ids if item})
        counts = {build_id: 0 for build_id in ids}
        if not ids:
            return counts
        placeholders = ", ".join("?" for _ in ids)
        with self._connect() as connection:
            for row in connection.execute(
                f"SELECT build_id, COUNT(*) AS total FROM build_continuations "
                f"WHERE build_id IN ({placeholders}) GROUP BY build_id",
                ids,
            ):
                counts[str(row["build_id"])] = int(row["total"])
        return counts

    def delete_builds(self, build_ids: list[str]) -> dict[str, Any]:
        """Delete terminal, unreferenced build rows and their continuations.

        Callers remove workspaces first.  This transaction refuses to delete an
        active build or one still referenced by a rule version or feedback row,
        so a stale preview cannot silently remove live audit links.
        """

        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        ids = sorted({item for item in build_ids if item})
        if not ids:
            raise ValueError("build_ids is required")
        placeholders = ", ".join("?" for _ in ids)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                rows = connection.execute(
                    f"SELECT build_id, state FROM builds WHERE build_id IN ({placeholders})",
                    ids,
                ).fetchall()
                states = {str(row["build_id"]): str(row["state"]) for row in rows}
                blockers: list[dict[str, Any]] = []
                missing = [build_id for build_id in ids if build_id not in states]
                for build_id in missing:
                    blockers.append(
                        {
                            "build_id": build_id,
                            "code": "BUILD_NOT_FOUND",
                            "message": "构建记录已不存在",
                        }
                    )
                for build_id in ids:
                    state = states.get(build_id)
                    if state is not None and state not in {"CANCELLED", "FINISHED"}:
                        blockers.append(
                            {
                                "build_id": build_id,
                                "code": "BUILD_ACTIVE",
                                "message": f"构建仍在进行（{state}）",
                            }
                        )
                references = self.build_delete_references(ids)
                for build_id in ids:
                    for rule in references[build_id]["rule_versions"]:
                        blockers.append(
                            {
                                "build_id": build_id,
                                "code": "BUILD_REFERENCED_BY_RULE",
                                "message": (
                                    "被规则版本 "
                                    f"{rule['rule_id']}@{rule['rule_version']} 引用"
                                ),
                            }
                        )
                    for feedback in references[build_id]["feedback"]:
                        blockers.append(
                            {
                                "build_id": build_id,
                                "code": "BUILD_REFERENCED_BY_FEEDBACK",
                                "message": (
                                    "被验收反馈 "
                                    f"{feedback['feedback_id']}（任务 {feedback['task_id']}）引用"
                                ),
                            }
                        )
                if blockers:
                    raise BuildDeleteError(
                        "构建记录仍有阻断项，不能删除", blockers=blockers
                    )
                connection.execute(
                    f"DELETE FROM build_continuations WHERE build_id IN ({placeholders})",
                    ids,
                )
                deleted = connection.execute(
                    f"DELETE FROM builds WHERE build_id IN ({placeholders})",
                    ids,
                ).rowcount
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {"deleted": int(deleted), "build_ids": ids}

    def last_balanced_build_model(self) -> str | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT model_json FROM builds "
                "WHERE json_extract(request_json, '$.model_selection') = 'balanced' "
                "ORDER BY rowid DESC LIMIT 1"
            ).fetchone()
        model = json_loads(row[0], {}) if row else {}
        if model.get("providerID") and model.get("id"):
            return f"{model['providerID']}/{model['id']}"
        return None

    def content_reset_counts(self) -> dict[str, int]:
        with self._connect() as connection:
            return {
                table: int(
                    connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                )
                for table in CONTENT_RESET_TABLES
            }

    def reset_content(self) -> dict[str, Any]:
        """Remove tasks, builds, rules and trash while keeping settings."""
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                deleted = {
                    table: int(
                        connection.execute(
                            f"SELECT COUNT(*) FROM {table}"
                        ).fetchone()[0]
                    )
                    for table in CONTENT_RESET_TABLES
                }
                for table in CONTENT_RESET_TABLES:
                    connection.execute(f"DELETE FROM {table}")
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {
            "deleted": deleted,
            "deleted_total": sum(deleted.values()),
        }

    def get_setting(self, key: str) -> str | None:
        try:
            with self._connect() as connection:
                row = connection.execute(
                    "SELECT value FROM app_settings WHERE key = ?", (key,)
                ).fetchone()
        except sqlite3.OperationalError as exc:
            # A read-only preview may open a ledger created before app_settings
            # existed; an absent table means no override, not a failed read.
            if "no such table" in str(exc):
                return None
            raise
        return str(row["value"]) if row is not None else None

    def set_setting(self, key: str, value: str) -> None:
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO app_settings (key, value, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET "
                "value = excluded.value, updated_at = excluded.updated_at",
                (key, value, utc_now()),
            )

    def delete_setting(self, key: str) -> None:
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        with self._connect() as connection:
            connection.execute("DELETE FROM app_settings WHERE key = ?", (key,))

    def apply_settings(self, changes: Mapping[str, str | None]) -> None:
        """Apply several setting values in one transaction.

        ``None`` deletes the key. The caller validates every value first; a
        failure here rolls back all keys so a settings import cannot leave a
        partially applied section behind.
        """
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        if not changes:
            return
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                for key, value in changes.items():
                    if value is None:
                        connection.execute(
                            "DELETE FROM app_settings WHERE key = ?", (key,)
                        )
                    else:
                        connection.execute(
                            "INSERT INTO app_settings (key, value, updated_at) "
                            "VALUES (?, ?, ?) "
                            "ON CONFLICT(key) DO UPDATE SET "
                            "value = excluded.value, "
                            "updated_at = excluded.updated_at",
                            (key, value, utc_now()),
                        )
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def update_build(self, build_id: str, **fields: Any) -> BuildRecord:
        allowed = {
            "state",
            "outcome",
            "workspace",
            "session_id",
            "model",
            "proxy",
            "error",
            "rule_id",
            "rule_version",
            "rule_path",
            "feedback_id",
            "request_id",
            "request",
            "source_rule_version",
            "source_rule_sha256",
            "target_rule_version",
            "target_rule_sha256",
            "error_class",
            "change_summary",
            "validation",
            "evidence_sha256",
            "started_at",
            "finished_at",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown build fields: {sorted(unknown)}")
        values: list[Any] = []
        assignments: list[str] = []
        for key, value in fields.items():
            if key == "model":
                assignments.append("model_json = ?")
                values.append(json_dumps(value or {}))
            elif key in {"change_summary", "validation"}:
                assignments.append(f"{key}_json = ?")
                values.append(json_dumps(value or {}))
            elif key == "request":
                assignments.append("request_json = ?")
                values.append(json_dumps(value or {}))
            else:
                assignments.append(f"{key} = ?")
                values.append(value)
        assignments.append("updated_at = ?")
        values.append(utc_now())
        values.append(build_id)
        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE builds SET {', '.join(assignments)} WHERE build_id = ?",
                values,
            )
            if cursor.rowcount != 1:
                raise ValueError(f"unknown build: {build_id}")
        build = self.get_build(build_id)
        if build is None:
            raise ValueError(f"unknown build: {build_id}")
        return build

    def create_feedback(
        self, feedback: QualityFeedback
    ) -> tuple[QualityFeedback, bool]:
        """Insert feedback once per request_id and return (record, created)."""
        with self._connect() as connection:
            try:
                connection.execute(
                    """
                    INSERT INTO quality_feedback (
                        feedback_id, request_id, task_id, site_key,
                        rule_id, rule_version, rule_sha256, category, samples_json,
                        expectation, note, scope, applies_to, status, triage,
                        triage_note, triage_source, duplicate_of, repair_build_id,
                        rerun_task_id, resolution, resolution_note, created_by,
                        resolved_by, created_at, updated_at, closed_at, request_json
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    """,
                    (
                        feedback.feedback_id,
                        feedback.request_id,
                        feedback.task_id,
                        feedback.site_key,
                        feedback.rule_id,
                        feedback.rule_version,
                        feedback.rule_sha256,
                        feedback.category,
                        json_dumps(feedback.samples),
                        feedback.expectation,
                        feedback.note,
                        feedback.scope,
                        feedback.applies_to,
                        feedback.status,
                        feedback.triage,
                        feedback.triage_note,
                        feedback.triage_source,
                        feedback.duplicate_of,
                        feedback.repair_build_id,
                        feedback.rerun_task_id,
                        feedback.resolution,
                        feedback.resolution_note,
                        feedback.created_by,
                        feedback.resolved_by,
                        feedback.created_at,
                        feedback.updated_at,
                        feedback.closed_at,
                        feedback.request_json,
                    ),
                )
            except sqlite3.IntegrityError:
                row = connection.execute(
                    "SELECT * FROM quality_feedback WHERE request_id = ?",
                    (feedback.request_id,),
                ).fetchone()
                if row is None:
                    raise
                existing = _feedback_from_row(row)
                if existing.request_json != feedback.request_json:
                    raise FeedbackRequestConflictError(
                        f"request_id {feedback.request_id!r} was used with a different body"
                    )
                return existing, False
        return feedback, True

    def get_feedback(self, feedback_id: str) -> QualityFeedback | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM quality_feedback WHERE feedback_id = ?",
                (feedback_id,),
            ).fetchone()
        return _feedback_from_row(row) if row else None

    def list_feedback(
        self,
        *,
        task_id: str | None = None,
        site_key: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[QualityFeedback], int]:
        clauses: list[str] = []
        values: list[Any] = []
        for column, value in (
            ("task_id", task_id),
            ("site_key", site_key),
            ("status", status),
        ):
            if value is not None:
                clauses.append(f"{column} = ?")
                values.append(value)
        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._connect() as connection:
            total = int(
                connection.execute(
                    f"SELECT COUNT(*) FROM quality_feedback{where}", values
                ).fetchone()[0]
            )
            rows = connection.execute(
                f"""
                SELECT * FROM quality_feedback{where}
                ORDER BY created_at DESC, feedback_id DESC
                LIMIT ? OFFSET ?
                """,
                (*values, max(1, int(limit)), max(0, int(offset))),
            ).fetchall()
        return [_feedback_from_row(row) for row in rows], total

    def feedback_summaries(self, task_ids: list[str]) -> dict[str, dict[str, Any]]:
        """Return open counts and the latest feedback for many tasks at once.

        The workbench recent list needs nothing more than this summary for each
        row; querying ``list_feedback`` per task creates a fresh SQLite
        connection and two statements per row on every poll.
        """

        ids = list(dict.fromkeys(task_id for task_id in task_ids if task_id))
        if not ids:
            return {}
        placeholders = ", ".join("?" for _ in ids)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT task_id, feedback_id, status
                FROM quality_feedback
                WHERE task_id IN ({placeholders})
                ORDER BY task_id, created_at DESC, feedback_id DESC
                """,
                ids,
            ).fetchall()
        summaries: dict[str, dict[str, Any]] = {}
        for row in rows:
            task_id = str(row["task_id"])
            summary = summaries.get(task_id)
            if summary is None:
                summary = {
                    "open": 0,
                    "latest_id": str(row["feedback_id"]),
                    "latest_status": str(row["status"]),
                }
                summaries[task_id] = summary
            if row["status"] not in {"RESOLVED", "WONTFIX"}:
                summary["open"] += 1
        return summaries

    def find_active_repair_build(self, site_key: str | None) -> str | None:
        """Return the newest repair build that has not reached a terminal state."""
        if not site_key:
            return None
        with self._connect() as connection:
            row = connection.execute(
                """
                SELECT build_id FROM builds
                WHERE site_key = ? AND mode = 'repair'
                    AND state NOT IN ('FINISHED', 'CANCELLED')
                ORDER BY created_at DESC LIMIT 1
                """,
                (site_key,),
            ).fetchone()
        return str(row["build_id"]) if row else None


    # -- manual drafts (SPEC-127 T-02) --------------------------------------
    # Drafts are working copies, not rule versions: they live in their own
    # table and only enter rule_versions when published as a candidate.
    @staticmethod
    def _manual_draft_from_row(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "draft_id": row["draft_id"],
            "node_id": row["node_id"],
            "rule_id": row["rule_id"],
            "base_version": row["base_version"],
            "document": json.loads(row["document_json"]),
            "revision": int(row["revision"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def create_manual_draft(
        self,
        *,
        draft_id: str,
        node_id: str,
        rule_id: str,
        base_version: str | None,
        document: dict[str, Any],
    ) -> dict[str, Any]:
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        now = utc_now()
        with self._connect() as connection:
            connection.execute(
                "INSERT INTO manual_drafts (draft_id, node_id, rule_id, base_version,"
                " document_json, revision, created_at, updated_at)"
                " VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
                (
                    draft_id,
                    node_id,
                    rule_id,
                    base_version,
                    json.dumps(document, ensure_ascii=False),
                    now,
                    now,
                ),
            )
        created = self.get_manual_draft(draft_id)
        if created is None:
            raise RuntimeError("manual draft insert was not visible")
        return created

    def get_manual_draft(self, draft_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM manual_drafts WHERE draft_id = ?", (draft_id,)
            ).fetchone()
        return self._manual_draft_from_row(row) if row else None

    def list_manual_drafts(self, node_id: str) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM manual_drafts WHERE node_id = ? ORDER BY updated_at DESC",
                (node_id,),
            ).fetchall()
        return [self._manual_draft_from_row(row) for row in rows]

    def update_manual_draft(
        self,
        draft_id: str,
        *,
        document: dict[str, Any],
        expected_revision: int,
    ) -> tuple[str, Any]:
        """Atomic revision-checked update.

        Returns ("ok", draft), ("conflict", current_revision), or ("missing", None).
        """
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        with self._connect() as connection:
            cursor = connection.execute(
                "UPDATE manual_drafts SET document_json = ?, revision = revision + 1,"
                " updated_at = ? WHERE draft_id = ? AND revision = ?",
                (
                    json.dumps(document, ensure_ascii=False),
                    utc_now(),
                    draft_id,
                    expected_revision,
                ),
            )
            if cursor.rowcount == 1:
                status: tuple[str, Any] = ("ok", None)
            else:
                row = connection.execute(
                    "SELECT revision FROM manual_drafts WHERE draft_id = ?", (draft_id,)
                ).fetchone()
                status = ("missing", None) if row is None else ("conflict", int(row["revision"]))
        if status[0] != "ok":
            return status
        draft = self.get_manual_draft(draft_id)
        return ("ok", draft)

    def delete_manual_draft(self, draft_id: str) -> bool:
        if self.read_only:
            raise RuntimeError("task ledger is read-only")
        with self._connect() as connection:
            cursor = connection.execute(
                "DELETE FROM manual_drafts WHERE draft_id = ?", (draft_id,)
            )
        return cursor.rowcount > 0



























    def update_feedback(self, feedback_id: str, **fields: Any) -> QualityFeedback:
        allowed = {
            "status",
            "triage",
            "triage_note",
            "triage_source",
            "repair_build_id",
            "rerun_task_id",
            "resolution",
            "resolution_note",
            "resolved_by",
            "closed_at",
            "updated_at",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown feedback fields: {sorted(unknown)}")
        fields.setdefault("updated_at", utc_now())
        assignments = ", ".join(f"{key} = ?" for key in fields)
        with self._connect() as connection:
            cursor = connection.execute(
                f"UPDATE quality_feedback SET {assignments} WHERE feedback_id = ?",
                (*fields.values(), feedback_id),
            )
            if cursor.rowcount != 1:
                raise FeedbackNotFoundError(f"unknown feedback: {feedback_id}")
        feedback = self.get_feedback(feedback_id)
        if feedback is None:
            raise FeedbackNotFoundError(f"unknown feedback: {feedback_id}")
        return feedback

    def reset_failed_rerun(
        self, feedback_ids: list[str], rerun_task_id: str
    ) -> list[str]:
        """Move feedbacks back to AWAITING_RERUN after a terminal failed rerun."""
        if not feedback_ids:
            return []
        placeholders = ",".join("?" for _ in feedback_ids)
        now = utc_now()
        with self._connect() as connection:
            updated = connection.execute(
                f"UPDATE quality_feedback SET status = 'AWAITING_RERUN', "
                f"rerun_task_id = NULL, updated_at = ? "
                f"WHERE feedback_id IN ({placeholders}) "
                f"AND status = 'RERUN_PENDING' AND rerun_task_id = ?",
                (now, *feedback_ids, rerun_task_id),
            )
            if updated.rowcount == 0:
                return []
        return list(feedback_ids)

    def adopt_feedback_result(
        self, feedback: QualityFeedback, *, note: str | None, actor: str
    ) -> QualityFeedback:
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            task = connection.execute(
                "SELECT state, outcome FROM tasks t WHERE task_id = ? AND site_key = ? "
                "AND NOT EXISTS (SELECT 1 FROM site_rules s WHERE s.site_key = t.site_key "
                "AND (s.rule_id != t.plan_id OR s.rule_version != t.plan_version OR s.sha256 != t.rule_sha256))",
                (feedback.rerun_task_id, feedback.site_key),
            ).fetchone()
            if task is None or task["state"] != "FINISHED" or task["outcome"] != "COMPLETED":
                raise FeedbackTransitionError("rerun must complete successfully before adoption")
            closed = connection.execute(
                "UPDATE quality_feedback SET status = 'RESOLVED', resolution = 'RESOLVED', "
                "resolution_note = ?, resolved_by = ?, closed_at = ?, updated_at = ? "
                "WHERE feedback_id = ? AND status = 'RERUN_PENDING' AND rerun_task_id = ?",
                (note, actor, now, now, feedback.feedback_id, feedback.rerun_task_id),
            )
            if closed.rowcount != 1:
                raise FeedbackTransitionError("feedback no longer awaits review")
            connection.commit()
        updated = self.get_feedback(feedback.feedback_id)
        assert updated is not None
        return updated

    def triage_feedback(
        self,
        feedback_id: str,
        *,
        triage: str,
        note: str | None = None,
        duplicate_of: str | None = None,
        actor: str = "local-user",
        triage_source: str = "api",
    ) -> QualityFeedback:
        now = utc_now()
        if triage == "DUPLICATE":
            status = "WONTFIX"
            resolution = "DUPLICATE"
            resolved_by = actor
            closed_at = now
        else:
            status = "TRIAGED"
            resolution = None
            resolved_by = None
            closed_at = None
        with self._connect() as connection:
            cursor = connection.execute(
                """
                UPDATE quality_feedback
                SET status = ?, triage = ?, triage_note = ?, triage_source = ?,
                    duplicate_of = ?, resolution = ?, resolved_by = ?,
                    closed_at = ?, updated_at = ?
                WHERE feedback_id = ? AND status IN ('OPEN', 'TRIAGED')
                """,
                (
                    status,
                    triage,
                    note,
                    triage_source,
                    duplicate_of if triage == "DUPLICATE" else None,
                    resolution,
                    resolved_by,
                    closed_at,
                    now,
                    feedback_id,
                ),
            )
            if cursor.rowcount != 1:
                exists = connection.execute(
                    "SELECT 1 FROM quality_feedback WHERE feedback_id = ?",
                    (feedback_id,),
                ).fetchone()
                if exists is None:
                    raise FeedbackNotFoundError(f"unknown feedback: {feedback_id}")
                raise FeedbackTransitionError(
                    f"feedback {feedback_id} is not open for triage"
                )
        feedback = self.get_feedback(feedback_id)
        if feedback is None:
            raise FeedbackNotFoundError(f"unknown feedback: {feedback_id}")
        return feedback
