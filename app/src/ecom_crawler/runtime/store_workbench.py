"""Workbench node, task definition and run persistence methods for TaskStore."""

from __future__ import annotations

import sqlite3
from typing import Any

from .models import (
    TERMINAL_TASK_STATES,
    BuildRecord,
    RuleVersion,
    Task,
    WorkbenchNode,
    WorkbenchRun,
    WorkbenchTaskDef,
    json_dumps,
    utc_now,
)
from .store_base import (
    ACTIVE_BUILD_STATES,
    RequestConflictError,
    TaskNotFoundError,
    _rule_version_from_row,
    _task_from_row,
    _workbench_node_from_row,
    _workbench_task_def_from_row,
)


class WorkbenchStoreMixin:
    def list_workbench_nodes(self) -> list[WorkbenchNode]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM workbench_nodes "
                "ORDER BY parent_id, sort_order, name COLLATE NOCASE, node_id"
            ).fetchall()
        return [_workbench_node_from_row(row) for row in rows]

    def get_workbench_node(self, node_id: str) -> WorkbenchNode | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM workbench_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
        return _workbench_node_from_row(row) if row else None

    def create_workbench_group(self, node: WorkbenchNode) -> WorkbenchNode:
        if node.node_type != "group":
            raise ValueError("only group nodes can be created here")
        with self._connect() as connection:
            try:
                connection.execute(
                    "INSERT INTO workbench_nodes (node_id, node_type, parent_id, name, "
                    "sort_order, created_at, updated_at) VALUES (?, 'group', ?, ?, ?, ?, ?)",
                    (
                        node.node_id,
                        node.parent_id,
                        node.name,
                        node.sort_order,
                        node.created_at,
                        node.updated_at,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"workbench node already exists: {node.node_id}") from exc
        created = self.get_workbench_node(node.node_id)
        if created is None:
            raise ValueError(f"unknown workbench node: {node.node_id}")
        return created

    def create_workbench_task(
        self, node: WorkbenchNode, definition: WorkbenchTaskDef
    ) -> WorkbenchNode:
        if node.node_type != "task":
            raise ValueError("task nodes require node_type=task")
        if definition.node_id != node.node_id:
            raise ValueError("task definition node_id must match the node")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                connection.execute(
                    "INSERT INTO workbench_nodes (node_id, node_type, parent_id, name, "
                    "sort_order, created_at, updated_at) VALUES (?, 'task', ?, ?, ?, ?, ?)",
                    (
                        node.node_id,
                        node.parent_id,
                        node.name,
                        node.sort_order,
                        node.created_at,
                        node.updated_at,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO workbench_task_defs (
                        node_id, input_url, domain, site_key,
                        country, language, market, category, task_type,
                        collection_mode, browser_assist, rule_id, rule_version, rule_path,
                        limits_json, proxy, note, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        definition.node_id,
                        definition.input_url,
                        definition.domain,
                        definition.site_key,
                        definition.country,
                        definition.language,
                        definition.market,
                        definition.category,
                        definition.task_type,
                        definition.collection_mode,
                        int(definition.browser_assist),
                        definition.rule_id,
                        definition.rule_version,
                        definition.rule_path,
                        json_dumps(definition.limits),
                        definition.proxy,
                        definition.note,
                        definition.created_at,
                        definition.updated_at,
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ValueError(f"workbench node already exists: {node.node_id}") from exc
            except Exception:
                connection.rollback()
                raise
        created = self.get_workbench_node(node.node_id)
        if created is None:
            raise ValueError(f"unknown workbench node: {node.node_id}")
        return created

    def clone_workbench_task(
        self,
        node: WorkbenchNode,
        definition: WorkbenchTaskDef,
        *,
        source_task: Task | None = None,
        copy_items_from: str | None = None,
        rule_version: RuleVersion | None = None,
    ) -> WorkbenchNode:
        """Create a task definition clone and optionally a copied historical run.

        The copied run is a data snapshot: task rows and work items are copied,
        while requests, leases and feedback references are not.
        Files are copied by the service layer before this transaction, so a
        failure here leaves no ledger-visible clone.
        """
        if node.node_type != "task":
            raise ValueError("task nodes require node_type=task")
        if definition.node_id != node.node_id:
            raise ValueError("task definition node_id must match the node")
        if source_task is not None and source_task.state not in TERMINAL_TASK_STATES:
            raise ValueError("cloned data run must be terminal")
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                connection.execute(
                    "INSERT INTO workbench_nodes (node_id, node_type, parent_id, name, "
                    "sort_order, created_at, updated_at) VALUES (?, 'task', ?, ?, ?, ?, ?)",
                    (
                        node.node_id,
                        node.parent_id,
                        node.name,
                        node.sort_order,
                        node.created_at,
                        node.updated_at,
                    ),
                )
                connection.execute(
                    """
                    INSERT INTO workbench_task_defs (
                        node_id, input_url, domain, site_key,
                        country, language, market, category, task_type,
                        collection_mode, browser_assist, rule_id, rule_version, rule_path,
                        limits_json, proxy, note, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        definition.node_id,
                        definition.input_url,
                        definition.domain,
                        definition.site_key,
                        definition.country,
                        definition.language,
                        definition.market,
                        definition.category,
                        definition.task_type,
                        definition.collection_mode,
                        int(definition.browser_assist),
                        definition.rule_id,
                        definition.rule_version,
                        definition.rule_path,
                        json_dumps(definition.limits),
                        definition.proxy,
                        definition.note,
                        definition.created_at,
                        definition.updated_at,
                    ),
                )
                if rule_version is not None:
                    connection.execute(
                        """
                        INSERT INTO rule_versions (
                            rule_id, rule_version, sha256, package_sha256,
                            parent_version, status, source_build_id,
                            source_feedback_id, path, created_at, activated_at,
                            activated_by, reviewed_by, reviewed_at, notes
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            rule_version.rule_id,
                            rule_version.rule_version,
                            rule_version.sha256,
                            rule_version.package_sha256,
                            rule_version.parent_version,
                            rule_version.status,
                            rule_version.source_build_id,
                            rule_version.source_feedback_id,
                            rule_version.path,
                            rule_version.created_at,
                            rule_version.activated_at,
                            rule_version.activated_by,
                            rule_version.reviewed_by,
                            rule_version.reviewed_at,
                            rule_version.notes,
                        ),
                    )
                if source_task is not None:
                    self._insert_task(connection, source_task)
                    connection.execute(
                        "INSERT INTO workbench_task_runs (node_id, task_id, created_at) "
                        "VALUES (?, ?, ?)",
                        (node.node_id, source_task.task_id, utc_now()),
                    )
                    connection.execute(
                        """
                        INSERT INTO task_items (
                            task_id, item_id, item_type, url, normalized_url, stage,
                            state, attempts, failure_class, parent_url,
                            discovered_from, result_json, updated_at
                        )
                        SELECT ?, item_id, item_type, url, normalized_url, stage,
                            state, attempts, failure_class, parent_url,
                            discovered_from, result_json, updated_at
                        FROM task_items WHERE task_id = ?
                        """,
                        (
                            source_task.task_id,
                            copy_items_from or source_task.task_id,
                        ),
                    )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ValueError(f"workbench clone already exists: {node.node_id}") from exc
            except Exception:
                connection.rollback()
                raise
        created = self.get_workbench_node(node.node_id)
        if created is None:
            raise ValueError(f"unknown workbench node: {node.node_id}")
        return created

    def rename_workbench_node(
        self, node_id: str, name: str, updated_at: str
    ) -> WorkbenchNode:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT node_id FROM workbench_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if row is None:
                raise KeyError(f"unknown workbench node: {node_id}")
            connection.execute(
                "UPDATE workbench_nodes SET name = ?, updated_at = ? WHERE node_id = ?",
                (name, updated_at, node_id),
            )
        updated = self.get_workbench_node(node_id)
        if updated is None:
            raise KeyError(f"unknown workbench node: {node_id}")
        return updated

    def update_workbench_task(
        self, node_id: str, updated_at: str, **fields: Any
    ) -> WorkbenchTaskDef:
        allowed = {
            "country",
            "language",
            "market",
            "category",
            "task_type",
            "collection_mode",
            "browser_assist",
            "rule_id",
            "rule_version",
            "rule_path",
            "dataset_reset_at",
            "limits",
            "proxy",
            "note",
            "name",
            "parent_id",
            "input_url",
            "domain",
            "site_key",
        }
        unknown = set(fields) - allowed
        if unknown:
            raise ValueError(f"unknown workbench task fields: {sorted(unknown)}")
        node_fields: dict[str, Any] = {}
        for key in ("name", "parent_id"):
            if key in fields:
                node_fields[key] = fields.pop(key)
        assignments = [
            f"{'limits_json' if key == 'limits' else key} = ?" for key in fields
        ]
        values: list[Any] = []
        for key, value in fields.items():
            values.append(json_dumps(value) if key == "limits" else value)
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                node_row = connection.execute(
                    "SELECT node_id, parent_id FROM workbench_nodes WHERE node_id = ?",
                    (node_id,),
                ).fetchone()
                if node_row is None:
                    raise KeyError(f"unknown workbench task: {node_id}")
                definition_row = connection.execute(
                    "SELECT node_id FROM workbench_task_defs WHERE node_id = ?",
                    (node_id,),
                ).fetchone()
                if definition_row is None:
                    raise KeyError(f"unknown workbench task: {node_id}")
                if (
                    "parent_id" in node_fields
                    and node_fields["parent_id"] != node_row["parent_id"]
                ):
                    self._move_workbench_node_in_connection(
                        connection,
                        node_id,
                        node_fields["parent_id"],
                        updated_at,
                    )
                if "name" in node_fields:
                    name = str(node_fields["name"] or "").strip()
                    if not name or any(ord(char) < 32 for char in name):
                        raise ValueError("name is invalid")
                    connection.execute(
                        "UPDATE workbench_nodes SET name = ?, updated_at = ? "
                        "WHERE node_id = ?",
                        (name, updated_at, node_id),
                    )
                if assignments:
                    connection.execute(
                        f"UPDATE workbench_task_defs SET {', '.join(assignments)}, "
                        "updated_at = ? WHERE node_id = ?",
                        [*values, updated_at, node_id],
                    )
                if assignments or "name" in node_fields:
                    connection.execute(
                        "UPDATE workbench_nodes SET updated_at = ? WHERE node_id = ?",
                        (updated_at, node_id),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        updated = self.get_workbench_task_def(node_id)
        if updated is None:
            raise KeyError(f"unknown workbench task: {node_id}")
        return updated

    def attach_workbench_run(
        self, node_id: str, task_id: str, created_at: str
    ) -> bool:
        """Map an existing run to a definition, rejecting cross-definition reuse."""
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                node = connection.execute(
                    "SELECT node_id FROM workbench_nodes WHERE node_id = ?", (node_id,)
                ).fetchone()
                definition = connection.execute(
                    "SELECT node_id FROM workbench_task_defs WHERE node_id = ?",
                    (node_id,),
                ).fetchone()
                if node is None or definition is None:
                    raise KeyError(f"unknown workbench task: {node_id}")
                task = connection.execute(
                    "SELECT task_id FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                if task is None:
                    raise KeyError(f"unknown task: {task_id}")
                existing = connection.execute(
                    "SELECT node_id FROM workbench_task_runs WHERE task_id = ?",
                    (task_id,),
                ).fetchone()
                if existing is not None:
                    if str(existing["node_id"]) == node_id:
                        connection.commit()
                        return False
                    raise ValueError(
                        f"task is already attached to {existing['node_id']}"
                    )
                connection.execute(
                    "INSERT INTO workbench_task_runs (node_id, task_id, created_at) "
                    "VALUES (?, ?, ?)",
                    (node_id, task_id, created_at),
                )
                connection.execute(
                    "UPDATE workbench_nodes SET updated_at = ? WHERE node_id = ?",
                    (created_at, node_id),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return True

    def _move_workbench_node_in_connection(
        self,
        connection: sqlite3.Connection,
        node_id: str,
        parent_id: str | None,
        updated_at: str,
        *,
        after_node_id: str | None = None,
        before_node_id: str | None = None,
    ) -> None:
        if after_node_id is not None and before_node_id is not None:
            raise ValueError("after_node_id and before_node_id are mutually exclusive")
        node = connection.execute(
            "SELECT node_id, node_type, parent_id FROM workbench_nodes "
            "WHERE node_id = ?",
            (node_id,),
        ).fetchone()
        if node is None:
            raise KeyError(f"unknown workbench node: {node_id}")
        if parent_id == node_id:
            raise ValueError("a node cannot be moved into itself")
        if parent_id is not None:
            parent = connection.execute(
                "SELECT node_id, node_type, parent_id FROM workbench_nodes "
                "WHERE node_id = ?",
                (parent_id,),
            ).fetchone()
            if parent is None:
                raise ValueError(f"unknown workbench parent: {parent_id}")
            if parent["node_type"] != "group":
                raise ValueError("workbench parent must be a group")
            cursor: str | None = parent_id
            seen: set[str] = set()
            while cursor is not None:
                if cursor == node_id:
                    raise ValueError("a node cannot be moved into its descendant")
                if cursor in seen:
                    break
                seen.add(cursor)
                row = connection.execute(
                    "SELECT parent_id FROM workbench_nodes WHERE node_id = ?",
                    (cursor,),
                ).fetchone()
                cursor = row["parent_id"] if row else None
        sibling_rows = connection.execute(
            "SELECT node_id FROM workbench_nodes "
            "WHERE parent_id IS ? AND node_id != ? "
            "ORDER BY sort_order, name COLLATE NOCASE, node_id",
            (parent_id, node_id),
        ).fetchall()
        sibling_ids = [str(row["node_id"]) for row in sibling_rows]
        if after_node_id is not None:
            if after_node_id == node_id:
                raise ValueError("after_node_id must not be the moved node")
            if after_node_id not in sibling_ids:
                raise ValueError("after_node_id must be a child of the target parent")
            index = sibling_ids.index(after_node_id) + 1
        elif before_node_id is not None:
            if before_node_id == node_id:
                raise ValueError("before_node_id must not be the moved node")
            if before_node_id not in sibling_ids:
                raise ValueError("before_node_id must be a child of the target parent")
            index = sibling_ids.index(before_node_id)
        else:
            index = len(sibling_ids)
        sibling_ids.insert(index, node_id)
        for order, sibling_id in enumerate(sibling_ids):
            connection.execute(
                "UPDATE workbench_nodes SET parent_id = ?, sort_order = ?, "
                "updated_at = ? WHERE node_id = ?",
                (parent_id, order, updated_at, sibling_id),
            )

    def move_workbench_node(
        self,
        node_id: str,
        parent_id: str | None,
        after_node_id: str | None,
        updated_at: str,
        before_node_id: str | None = None,
    ) -> WorkbenchNode:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                self._move_workbench_node_in_connection(
                    connection,
                    node_id,
                    parent_id,
                    updated_at,
                    after_node_id=after_node_id,
                    before_node_id=before_node_id,
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        moved = self.get_workbench_node(node_id)
        if moved is None:
            raise KeyError(f"unknown workbench node: {node_id}")
        return moved

    def dissolve_workbench_group(self, node_id: str, updated_at: str) -> int:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                group = connection.execute(
                    "SELECT node_id, node_type, parent_id, sort_order FROM workbench_nodes "
                    "WHERE node_id = ?",
                    (node_id,),
                ).fetchone()
                if group is None:
                    raise KeyError(f"unknown workbench node: {node_id}")
                if group["node_type"] != "group":
                    raise ValueError("only groups can be dissolved")
                parent_id = group["parent_id"]
                sibling_rows = connection.execute(
                    "SELECT node_id FROM workbench_nodes WHERE parent_id IS ? "
                    "ORDER BY sort_order, name COLLATE NOCASE, node_id",
                    (parent_id,),
                ).fetchall()
                sibling_ids = [str(row["node_id"]) for row in sibling_rows]
                group_index = sibling_ids.index(node_id)
                child_rows = connection.execute(
                    "SELECT node_id FROM workbench_nodes WHERE parent_id = ? "
                    "ORDER BY sort_order, name COLLATE NOCASE, node_id",
                    (node_id,),
                ).fetchall()
                child_ids = [str(row["node_id"]) for row in child_rows]
                remaining = [item for item in sibling_ids if item != node_id]
                combined = (
                    remaining[:group_index] + child_ids + remaining[group_index:]
                )
                for order, item_id in enumerate(combined):
                    if item_id in child_ids:
                        connection.execute(
                            "UPDATE workbench_nodes SET parent_id = ?, sort_order = ?, "
                            "updated_at = ? WHERE node_id = ?",
                            (parent_id, order, updated_at, item_id),
                        )
                    else:
                        connection.execute(
                            "UPDATE workbench_nodes SET sort_order = ? WHERE node_id = ?",
                            (order, item_id),
                        )
                connection.execute(
                    "DELETE FROM workbench_nodes WHERE node_id = ?", (node_id,)
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return len(child_ids)

    def list_workbench_task_defs(self) -> list[WorkbenchTaskDef]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM workbench_task_defs ORDER BY created_at, node_id"
            ).fetchall()
        return [_workbench_task_def_from_row(row) for row in rows]

    def get_workbench_task_def(self, node_id: str) -> WorkbenchTaskDef | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM workbench_task_defs WHERE node_id = ?", (node_id,)
            ).fetchone()
        return _workbench_task_def_from_row(row) if row else None

    def list_workbench_task_runs(self) -> list[WorkbenchRun]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM workbench_task_runs ORDER BY created_at, task_id"
            ).fetchall()
        return [
            WorkbenchRun(
                node_id=row["node_id"],
                task_id=row["task_id"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    def workbench_live_rows(self, node_id: str | None = None) -> list[sqlite3.Row]:
        """Read the current workbench state in one consistent SQLite snapshot."""
        node_filter = "AND n.node_id = ?" if node_id is not None else ""
        with self._connect() as connection:
            return connection.execute(
                f"""
                SELECT n.node_id, n.parent_id, n.updated_at AS node_updated_at,
                       p.task_id AS production_id, p.state AS production_state,
                       p.outcome AS production_outcome, p.updated_at AS production_updated_at,
                       s.task_id AS sample_id, s.state AS sample_state,
                       s.outcome AS sample_outcome, s.updated_at AS sample_updated_at,
                       b.build_id, b.site_key, b.state AS build_state,
                       b.outcome AS build_outcome, b.updated_at AS build_updated_at
                FROM workbench_nodes AS n
                LEFT JOIN workbench_task_defs AS d ON d.node_id = n.node_id
                LEFT JOIN tasks AS p ON p.task_id = (
                    SELECT r.task_id FROM workbench_task_runs AS r
                    JOIN tasks AS t ON t.task_id = r.task_id
                    WHERE r.node_id = n.node_id
                      AND NOT COALESCE(
                          CASE WHEN json_valid(t.input_json)
                               THEN json_extract(t.input_json, '$.sample_url') END NOT IN ('', 0),
                          0
                      )
                    ORDER BY r.created_at DESC, r.task_id DESC LIMIT 1
                )
                LEFT JOIN tasks AS s ON s.task_id = (
                    SELECT r.task_id FROM workbench_task_runs AS r
                    JOIN tasks AS t ON t.task_id = r.task_id
                    WHERE r.node_id = n.node_id
                      AND COALESCE(
                          CASE WHEN json_valid(t.input_json)
                               THEN json_extract(t.input_json, '$.sample_url') END NOT IN ('', 0),
                          0
                      )
                    ORDER BY r.created_at DESC, r.task_id DESC LIMIT 1
                )
                LEFT JOIN builds AS b ON b.rowid = (
                    SELECT candidate.rowid FROM builds AS candidate
                    WHERE candidate.origin_task_id = n.node_id
                      AND (d.node_id IS NULL OR candidate.site_key = d.site_key)
                    ORDER BY candidate.created_at DESC, candidate.rowid DESC LIMIT 1
                )
                WHERE n.node_type = 'task' {node_filter}
                ORDER BY n.parent_id, n.sort_order, n.name COLLATE NOCASE, n.node_id
                """,
                (node_id,) if node_id is not None else (),
            ).fetchall()

    def workbench_active_tasks(self, task_ids: list[str]) -> list[Task]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT t.* FROM workbench_task_runs AS r
                JOIN tasks AS t ON t.task_id = r.task_id
                WHERE r.task_id IN (SELECT value FROM json_each(?))
                  AND t.state IN ('QUEUED', 'RUNNING', 'PAUSING', 'CANCELLING')
                """,
                (json_dumps(task_ids),),
            ).fetchall()
        return [_task_from_row(row) for row in rows]

    def list_workbench_tree_runs(self) -> list[tuple[str, Task, int, int]]:
        """Keep the latest runs and the terminal formal runs used for data validity."""
        with self._connect() as connection:
            rows = connection.execute(
                """
                WITH history AS (
                    SELECT r.node_id, r.task_id, r.created_at,
                           t.state,
                           CASE WHEN json_valid(t.input_json) THEN t.input_json ELSE '{}' END
                               AS run_input
                    FROM workbench_task_runs AS r
                    JOIN tasks AS t ON t.task_id = r.task_id
                ), ranked AS (
                    SELECT node_id, task_id, created_at,
                           (state IN ('FINISHED', 'CANCELLED')
                            AND json_extract(run_input, '$.collection_mode') = 'formal'
                            AND coalesce(json_extract(run_input, '$.run_scope'), '')
                                NOT IN ('targeted', 'sample')) AS data_candidate,
                           count(*) OVER (PARTITION BY node_id) AS run_count,
                           sum(state IN ('QUEUED', 'RUNNING', 'PAUSING', 'PAUSED', 'CANCELLING'))
                               OVER (PARTITION BY node_id) AS running_count,
                           row_number() OVER (
                               PARTITION BY node_id, CASE json_type(run_input, '$.sample_url')
                                   WHEN 'object' THEN EXISTS (
                                       SELECT 1 FROM json_each(run_input, '$.sample_url')
                                   )
                                   WHEN 'array' THEN json_array_length(run_input, '$.sample_url') > 0
                                   ELSE coalesce(json_extract(run_input, '$.sample_url') NOT IN ('', 0), 0)
                               END
                               ORDER BY created_at DESC, task_id DESC
                           ) AS latest_rank
                    FROM history
                )
                SELECT r.node_id AS workbench_node, r.run_count, r.running_count, t.*
                FROM ranked AS r
                JOIN tasks AS t ON t.task_id = r.task_id
                WHERE r.latest_rank = 1 OR r.data_candidate
                ORDER BY r.created_at, r.task_id
                """
            ).fetchall()
        return [
            (row["workbench_node"], _task_from_row(row), row["run_count"], row["running_count"])
            for row in rows
        ]

    def list_workbench_tree_builds(self) -> list[BuildRecord]:
        """Read the latest build and any older builds that can lock its URL."""
        active = sorted(ACTIVE_BUILD_STATES)
        placeholders = ", ".join("?" for _ in active)
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT b.build_id, b.origin_task_id, b.site_key, b.state, b.outcome,
                       b.updated_at, b.rule_id, b.rule_version
                FROM workbench_task_defs AS d
                JOIN builds AS b ON b.rowid IN (
                    (SELECT rowid FROM builds
                     WHERE origin_task_id = d.node_id AND site_key = d.site_key
                     ORDER BY created_at DESC, rowid DESC LIMIT 1),
                    (SELECT rowid FROM builds
                     WHERE origin_task_id = d.node_id AND site_key = d.site_key
                       AND d.rule_version = '' AND state IN ({placeholders})
                     ORDER BY created_at DESC, rowid DESC LIMIT 1),
                    (SELECT rowid FROM builds
                     WHERE origin_task_id = d.node_id AND site_key = d.site_key
                       AND d.rule_version = '' AND state = 'FINISHED' AND outcome = 'succeeded'
                     ORDER BY created_at DESC, rowid DESC LIMIT 1)
                )
                ORDER BY b.created_at DESC, b.rowid DESC
                """,
                active,
            ).fetchall()
        return [BuildRecord(**dict(row)) for row in rows]

    def workbench_rule_facts(
        self, node_id: str | None = None
    ) -> dict[str, tuple[str | None, bool]]:
        """Return each task's active rule hash and validated candidate flag."""
        where = "WHERE d.node_id = ?" if node_id is not None else ""
        with self._connect() as connection:
            rows = connection.execute(
                f"""
                SELECT d.node_id, active.sha256, EXISTS (
                    SELECT 1 FROM (
                        SELECT status, rule_version, source_build_id FROM rule_versions
                        WHERE rule_id = d.rule_id
                        ORDER BY created_at DESC, rule_version DESC LIMIT 200
                    ) AS candidate
                    JOIN builds AS b ON b.build_id = candidate.source_build_id
                    WHERE candidate.status = 'candidate'
                      AND candidate.rule_version != d.rule_version
                      AND CASE WHEN json_valid(b.validation_json)
                               THEN json_extract(b.validation_json, '$.status') END = 'PASSED'
                ) AS pending
                FROM workbench_task_defs AS d
                LEFT JOIN rule_versions AS active
                  ON active.rule_id = d.rule_id AND active.rule_version = d.rule_version
                {where}
                """,
                (node_id,) if node_id is not None else (),
            ).fetchall()
        return {row["node_id"]: (row["sha256"], bool(row["pending"])) for row in rows}

    def workbench_active_rules(self, node_ids: list[str]) -> dict[str, RuleVersion]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT d.node_id AS workbench_node, v.* FROM workbench_task_defs AS d
                JOIN rule_versions AS v ON v.rule_id = d.rule_id AND v.rule_version = d.rule_version
                WHERE d.node_id IN (SELECT value FROM json_each(?))
                  AND d.rule_id != '' AND d.rule_version != ''
                """,
                (json_dumps(node_ids),),
            ).fetchall()
        return {row["workbench_node"]: _rule_version_from_row(row) for row in rows}

    def workbench_recent_page(
        self, scope: str, *, limit: int, offset: int
    ) -> tuple[list[Task], dict[str, int], int]:
        where = {
            "recent": "d.task_id IS NULL",
            "running": "d.task_id IS NULL AND t.state = 'RUNNING'",
            "removed": "d.task_id IS NOT NULL",
        }[scope]
        with self._connect() as connection:
            connection.execute("BEGIN")
            totals = connection.execute(
                """
                SELECT COUNT(*) FILTER (WHERE d.task_id IS NULL) AS recent,
                       COUNT(*) FILTER (WHERE d.task_id IS NULL AND t.state = 'RUNNING') AS running,
                       COUNT(*) FILTER (WHERE d.task_id IS NULL AND t.state = 'QUEUED') AS queued,
                       COUNT(*) FILTER (WHERE d.task_id IS NOT NULL) AS removed,
                       COUNT(*) FILTER (WHERE d.task_id IS NULL AND r.task_id IS NULL) AS unassigned
                FROM tasks AS t
                LEFT JOIN workbench_recent_dismissals AS d ON d.task_id = t.task_id
                LEFT JOIN workbench_task_runs AS r ON r.task_id = t.task_id
                WHERE t.archived_at IS NULL
                """
            ).fetchone()
            rows = connection.execute(
                f"""
                SELECT t.* FROM tasks AS t
                LEFT JOIN workbench_recent_dismissals AS d ON d.task_id = t.task_id
                WHERE t.archived_at IS NULL AND {where}
                ORDER BY COALESCE(NULLIF(t.started_at, ''), t.created_at) DESC,
                         t.created_at DESC, t.task_id DESC
                LIMIT ? OFFSET ?
                """,
                (limit, offset),
            ).fetchall()
        counts = {key: totals[key] for key in ("recent", "running", "queued", "removed")}
        return [_task_from_row(row) for row in rows], counts, totals["unassigned"]

    def workbench_run_nodes(self, task_ids: list[str]) -> dict[str, str]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT task_id, node_id FROM workbench_task_runs
                WHERE task_id IN (SELECT value FROM json_each(?))
                """,
                (json_dumps(task_ids),),
            ).fetchall()
        return {row["task_id"]: row["node_id"] for row in rows}

    def get_workbench_run(self, task_id: str) -> WorkbenchRun | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT node_id, task_id, created_at FROM workbench_task_runs "
                "WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        if row is None:
            return None
        return WorkbenchRun(
            node_id=str(row["node_id"]),
            task_id=str(row["task_id"]),
            created_at=str(row["created_at"]),
        )

    def _link_workbench_run(
        self,
        connection: sqlite3.Connection,
        node_id: str,
        task_id: str,
        created_at: str,
    ) -> bool:
        """Link a run to a task inside an existing transaction."""
        node = connection.execute(
            "SELECT node_type FROM workbench_nodes WHERE node_id = ?", (node_id,)
        ).fetchone()
        if node is None or node["node_type"] != "task":
            raise ValueError(f"unknown workbench task: {node_id}")
        existing = connection.execute(
            "SELECT node_id FROM workbench_task_runs WHERE task_id = ?", (task_id,)
        ).fetchone()
        if existing is not None:
            if str(existing["node_id"]) == node_id:
                return False
            raise ValueError(f"task is already attached to {existing['node_id']}")
        connection.execute(
            "INSERT INTO workbench_task_runs (node_id, task_id, created_at) "
            "VALUES (?, ?, ?)",
            (node_id, task_id, created_at),
        )
        connection.execute(
            "UPDATE workbench_nodes SET updated_at = ? WHERE node_id = ?",
            (created_at, node_id),
        )
        return True

    def create_workbench_run(
        self,
        task: Task,
        *,
        node_id: str,
        request_id: str,
        request_json: str,
    ) -> tuple[Task, bool]:
        """Insert a task run and its workbench definition mapping atomically."""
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
                    connection.commit()
                    existing = self.get_task(str(row["task_id"]))
                    if existing is None:
                        raise TaskNotFoundError(f"unknown task: {row['task_id']}")
                    return existing, False
                self._insert_task(connection, task)
                connection.execute(
                    "INSERT INTO task_requests (request_id, task_id, request_json, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (request_id, task.task_id, request_json, utc_now()),
                )
                connection.execute(
                    "INSERT INTO workbench_task_runs (node_id, task_id, created_at) "
                    "VALUES (?, ?, ?)",
                    (node_id, task.task_id, utc_now()),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise ValueError(f"task already exists: {task.task_id}") from exc
            except Exception:
                connection.rollback()
                raise
        return task, True

    def list_workbench_dismissals(self) -> set[str]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT task_id FROM workbench_recent_dismissals"
            ).fetchall()
        return {str(row["task_id"]) for row in rows}

    def dismiss_workbench_runs(self, task_ids: list[str]) -> int:
        unique_ids = list(dict.fromkeys(str(task_id) for task_id in task_ids))
        if not unique_ids:
            return 0
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                for task_id in unique_ids:
                    connection.execute(
                        "INSERT OR IGNORE INTO workbench_recent_dismissals "
                        "(task_id, dismissed_at) VALUES (?, ?)",
                        (task_id, now),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return len(unique_ids)

    def restore_workbench_runs(self, task_ids: list[str]) -> int:
        unique_ids = list(dict.fromkeys(str(task_id) for task_id in task_ids))
        if not unique_ids:
            return 0
        placeholders = ", ".join("?" for _ in unique_ids)
        with self._connect() as connection:
            cursor = connection.execute(
                f"DELETE FROM workbench_recent_dismissals WHERE task_id IN ({placeholders})",
                unique_ids,
            )
        return cursor.rowcount
