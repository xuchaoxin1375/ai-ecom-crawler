"""Workbench cleanup, data cleanup and trash persistence methods for TaskStore."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .cleanup import COMPONENTS, PROCESS_COMPONENTS, level_components
from .models import (
    TERMINAL_TASK_STATES,
    Task,
    json_dumps,
    json_loads,
    utc_now,
)
from .store_base import (
    ACTIVE_BUILD_STATES,
    CleanupError,
    RuleVersionError,
    TaskNotFoundError,
    TrashConflictError,
    TrashError,
    _data_cleanup_from_row,
    _task_from_row,
    _trash_from_row,
)


class CleanupStoreMixin:
    def _cleanup_references(
        self,
        connection: sqlite3.Connection,
        task_ids: list[str],
    ) -> list[str]:
        unique_ids = sorted({str(task_id) for task_id in task_ids if task_id})
        if not unique_ids:
            return []
        placeholders = ", ".join("?" for _ in unique_ids)
        feedback_rows = connection.execute(
            f"SELECT feedback_id FROM quality_feedback "
            f"WHERE task_id IN ({placeholders}) "
            f"OR rerun_task_id IN ({placeholders})",
            [*unique_ids, *unique_ids],
        ).fetchall()
        return [str(row["feedback_id"]) for row in feedback_rows]

    def _cleanup_active_builds(
        self,
        connection: sqlite3.Connection,
        feedback_ids: list[str],
    ) -> list[dict[str, str]]:
        wanted = {str(item) for item in feedback_ids if item}
        if not wanted:
            return []
        states = sorted(ACTIVE_BUILD_STATES)
        placeholders = ", ".join("?" for _ in states)
        rows = connection.execute(
            f"SELECT build_id, state, feedback_id, feedback_ids_json FROM builds "
            f"WHERE state IN ({placeholders})",
            states,
        ).fetchall()
        builds: list[dict[str, str]] = []
        for row in rows:
            linked = set(json_loads(row["feedback_ids_json"], []))
            if row["feedback_id"]:
                linked.add(str(row["feedback_id"]))
            if linked & wanted:
                builds.append(
                    {
                        "build_id": str(row["build_id"]),
                        "state": str(row["state"]),
                    }
                )
        return builds

    def cleanup_run_preview(self, task_id: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if task is None:
            raise TaskNotFoundError(f"unknown task: {task_id}")
        with self._connect() as connection:
            feedback_ids = self._cleanup_references(connection, [task_id])
            active_builds = self._cleanup_active_builds(connection, feedback_ids)
        blockers: list[str] = []
        if task.state not in TERMINAL_TASK_STATES:
            blockers.append(
                f"运行状态为 {task.state}，只有已结束的运行可以清理或删除"
            )
        details_blockers = list(blockers)
        build_blockers: list[str] = []
        if active_builds:
            build_blockers.append(
                "有进行中的构建引用关联验收反馈: "
                + ", ".join(item["build_id"] for item in active_builds)
            )
        blockers = [*blockers, *build_blockers]
        result_blockers = [*blockers]
        delete_blockers = [*blockers]
        return {
            "task_id": task.task_id,
            "plan_id": task.plan_id,
            "plan_version": task.plan_version,
            "state": task.state,
            "outcome": task.outcome,
            "archived": task.archived_at is not None,
            "counts": dict(task.counters),
            "created_at": task.created_at,
            "started_at": task.started_at,
            "finished_at": task.finished_at,
            "details_cleared_at": task.details_cleared_at,
            "results_cleared_at": task.results_cleared_at,
            "cleared_components": task.cleared_components,
            "feedback_ids": feedback_ids,
            "feedback_count": len(feedback_ids),
            "active_builds": active_builds,
            "blockers": blockers,
            "details_blockers": details_blockers,
            "result_blockers": result_blockers,
            "delete_blockers": delete_blockers,
            "can_clean_details": not details_blockers,
            "can_clean_results": not result_blockers,
            "can_purge": not delete_blockers,
        }

    def cleanup_definition_preview(self, node_id: str) -> dict[str, Any]:
        node = self.get_workbench_node(node_id)
        if node is None:
            raise KeyError(f"unknown workbench node: {node_id}")
        if node.node_type != "task":
            raise ValueError("only task nodes can be cleaned")
        with self._connect() as connection:
            run_rows = connection.execute(
                "SELECT task_id FROM workbench_task_runs WHERE node_id = ? "
                "ORDER BY created_at, task_id",
                (node_id,),
            ).fetchall()
            task_ids = [str(row["task_id"]) for row in run_rows]
            feedback_ids = self._cleanup_references(connection, task_ids)
            active_builds = self._cleanup_active_builds(connection, feedback_ids)
        runs: list[dict[str, Any]] = []
        active: list[str] = []
        for task_id in task_ids:
            task = self.get_task(task_id)
            if task is None:
                continue
            with self._connect() as connection:
                run_feedback = self._cleanup_references(connection, [task_id])
            if task.state not in TERMINAL_TASK_STATES:
                active.append(task_id)
            runs.append(
                {
                    "task_id": task.task_id,
                    "plan_id": task.plan_id,
                    "plan_version": task.plan_version,
                    "state": task.state,
                    "outcome": task.outcome,
                    "archived": task.archived_at is not None,
                    "counts": dict(task.counters),
                    "created_at": task.created_at,
                    "started_at": task.started_at,
                    "finished_at": task.finished_at,
                    "details_cleared_at": task.details_cleared_at,
                    "results_cleared_at": task.results_cleared_at,
                    "cleared_components": task.cleared_components,
                    "feedback_count": len(run_feedback),
                }
            )
        blockers = []
        if active:
            blockers.append(
                "任务下仍有未结束运行，请先取消或等待结束: " + ", ".join(active)
            )
        details_blockers = list(blockers)
        build_blockers: list[str] = []
        if active_builds:
            build_blockers.append(
                "有进行中的构建引用关联验收反馈: "
                + ", ".join(item["build_id"] for item in active_builds)
            )
        result_blockers = [*blockers, *build_blockers]
        delete_blockers = [*blockers, *build_blockers]
        return {
            "node_id": node.node_id,
            "name": node.name,
            "task_ids": task_ids,
            "runs": runs,
            "run_count": len(runs),
            "active_count": len(active),
            "feedback_ids": feedback_ids,
            "feedback_count": len(feedback_ids),
            "active_builds": active_builds,
            "blockers": blockers,
            "details_blockers": details_blockers,
            "result_blockers": result_blockers,
            "delete_blockers": delete_blockers,
            "can_remove_task": not details_blockers,
            "can_clean_details": not details_blockers,
            "can_clean_results": not result_blockers,
            "can_delete": not delete_blockers,
            "can_purge_runs": not delete_blockers,
        }

    def _workbench_subtree_task_nodes(
        self, connection: sqlite3.Connection, node_id: str
    ) -> list[tuple[str, str]]:
        rows = connection.execute(
            "SELECT node_id, node_type, parent_id, name FROM workbench_nodes"
        ).fetchall()
        children: dict[str | None, list[sqlite3.Row]] = {}
        for row in rows:
            children.setdefault(row["parent_id"], []).append(row)
        tasks: list[tuple[str, str]] = []
        pending = list(children.get(node_id, []))
        seen_groups = {node_id}
        while pending:
            child = pending.pop()
            child_id = str(child["node_id"])
            if child["node_type"] == "task":
                tasks.append((child_id, str(child["name"])))
            elif child["node_type"] == "group" and child_id not in seen_groups:
                seen_groups.add(child_id)
                pending.extend(children.get(child_id, []))
        tasks.sort(key=lambda item: (item[1].casefold(), item[0]))
        return tasks

    def cleanup_group_preview(self, node_id: str) -> dict[str, Any]:
        node = self.get_workbench_node(node_id)
        if node is None:
            raise KeyError(f"unknown workbench node: {node_id}")
        if node.node_type != "group":
            raise ValueError("only group nodes can be cleaned as subtrees")
        with self._connect() as connection:
            task_nodes = self._workbench_subtree_task_nodes(connection, node_id)
            task_node_ids = [task_node_id for task_node_id, _ in task_nodes]
            run_rows = []
            if task_node_ids:
                placeholders = ", ".join("?" for _ in task_node_ids)
                run_rows = connection.execute(
                    f"SELECT task_id, node_id FROM workbench_task_runs "
                    f"WHERE node_id IN ({placeholders}) "
                    f"ORDER BY created_at, task_id",
                    task_node_ids,
                ).fetchall()
            task_ids = [str(row["task_id"]) for row in run_rows]
            tasks: dict[str, Task] = {}
            feedback_by_task: dict[str, set[str]] = {
                task_id: set() for task_id in task_ids
            }
            if task_ids:
                placeholders = ", ".join("?" for _ in task_ids)
                for row in connection.execute(
                    f"SELECT * FROM tasks WHERE task_id IN ({placeholders})",
                    task_ids,
                ):
                    task = _task_from_row(row)
                    tasks[task.task_id] = task
                for row in connection.execute(
                    f"SELECT feedback_id, task_id, rerun_task_id "
                    f"FROM quality_feedback "
                    f"WHERE task_id IN ({placeholders}) "
                    f"OR rerun_task_id IN ({placeholders})",
                    [*task_ids, *task_ids],
                ):
                    feedback_id = str(row["feedback_id"])
                    for key in (row["task_id"], row["rerun_task_id"]):
                        if key in feedback_by_task:
                            feedback_by_task[str(key)].add(feedback_id)
            feedback_ids = self._cleanup_references(connection, task_ids)
            active_builds = self._cleanup_active_builds(connection, feedback_ids)
        names = dict(task_nodes)
        runs: list[dict[str, Any]] = []
        active: list[str] = []
        for row in run_rows:
            task_id = str(row["task_id"])
            task = tasks.get(task_id)
            if task is None:
                continue
            if task.state not in TERMINAL_TASK_STATES:
                active.append(task_id)
            runs.append(
                {
                    "task_id": task.task_id,
                    "node_id": str(row["node_id"]),
                    "node_name": names.get(str(row["node_id"])),
                    "plan_id": task.plan_id,
                    "plan_version": task.plan_version,
                    "state": task.state,
                    "outcome": task.outcome,
                    "archived": task.archived_at is not None,
                    "counts": dict(task.counters),
                    "created_at": task.created_at,
                    "started_at": task.started_at,
                    "finished_at": task.finished_at,
                    "details_cleared_at": task.details_cleared_at,
                    "results_cleared_at": task.results_cleared_at,
                    "cleared_components": task.cleared_components,
                    "feedback_count": len(feedback_by_task.get(task_id, set())),
                }
            )
        blockers: list[str] = []
        if not task_node_ids:
            blockers.append("目录下没有任务")
        if active:
            blockers.append(
                "目录下仍有未结束运行，请先取消或等待结束: "
                + ", ".join(active)
            )
        details_blockers = list(blockers)
        build_blockers: list[str] = []
        if active_builds:
            build_blockers.append(
                "有进行中的构建引用关联验收反馈: "
                + ", ".join(item["build_id"] for item in active_builds)
            )
        result_blockers = [*blockers, *build_blockers]
        delete_blockers = [*blockers, *build_blockers]
        return {
            "node_id": node.node_id,
            "name": node.name,
            "node_ids": task_node_ids,
            "task_count": len(task_node_ids),
            "task_ids": task_ids,
            "runs": runs,
            "run_count": len(runs),
            "active_count": len(active),
            "feedback_ids": feedback_ids,
            "feedback_count": len(feedback_ids),
            "active_builds": active_builds,
            "blockers": blockers,
            "details_blockers": details_blockers,
            "result_blockers": result_blockers,
            "delete_blockers": delete_blockers,
            "can_remove_task": not details_blockers,
            "can_clean_details": not details_blockers,
            "can_clean_results": not result_blockers,
            "can_delete": not delete_blockers,
            "can_purge_runs": not delete_blockers,
        }

    def _detach_feedback_from_builds(
        self,
        connection: sqlite3.Connection,
        feedback_ids: list[str],
    ) -> None:
        wanted = {str(item) for item in feedback_ids if item}
        if not wanted:
            return
        rows = connection.execute(
            "SELECT build_id, feedback_id, feedback_ids_json FROM builds"
        ).fetchall()
        for row in rows:
            changed = False
            if row["feedback_id"] in wanted:
                connection.execute(
                    "UPDATE builds SET feedback_id = NULL WHERE build_id = ?",
                    (row["build_id"],),
                )
                changed = True
            linked = [
                str(item)
                for item in json_loads(row["feedback_ids_json"], [])
                if str(item) not in wanted
            ]
            if len(linked) != len(json_loads(row["feedback_ids_json"], [])):
                connection.execute(
                    "UPDATE builds SET feedback_ids_json = ? WHERE build_id = ?",
                    (json.dumps(linked, ensure_ascii=False), row["build_id"]),
                )
                changed = True
            if changed:
                connection.execute(
                    "UPDATE builds SET updated_at = ? WHERE build_id = ?",
                    (utc_now(), row["build_id"]),
                )
        placeholders = ", ".join("?" for _ in wanted)
        connection.execute(
            f"UPDATE quality_feedback SET duplicate_of = NULL "
            f"WHERE duplicate_of IN ({placeholders})",
            sorted(wanted),
        )
        connection.execute(
            f"UPDATE rule_versions SET source_feedback_id = NULL "
            f"WHERE source_feedback_id IN ({placeholders})",
            sorted(wanted),
        )

    def _purge_task_rows(
        self,
        connection: sqlite3.Connection,
        task_id: str,
        *,
        purge_feedback: bool,
    ) -> dict[str, Any]:
        return_row = connection.execute(
            "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone()
        if return_row is None:
            raise TaskNotFoundError(f"unknown task: {task_id}")
        task = _task_from_row(return_row)
        if task.state not in TERMINAL_TASK_STATES:
            raise CleanupError(
                f"run {task_id} is {task.state}; only terminal runs can be removed"
            )
        feedback_ids = self._cleanup_references(connection, [task_id])
        active_builds = self._cleanup_active_builds(connection, feedback_ids)
        if active_builds:
            raise CleanupError(
                "run still has active build references: "
                + ", ".join(item["build_id"] for item in active_builds)
            )
        if feedback_ids and not purge_feedback:
            raise CleanupError(
                f"run {task_id} still has {len(feedback_ids)} feedback record(s); "
                "confirm purging them first"
            )
        summary = {
            "task_id": task.task_id,
            "state": task.state,
            "outcome": task.outcome,
            "plan_id": task.plan_id,
            "plan_version": task.plan_version,
            "counts": dict(task.counters),
            "started_at": task.started_at,
            "finished_at": task.finished_at,
        }
        if feedback_ids:
            self._detach_feedback_from_builds(connection, feedback_ids)
            placeholders = ", ".join("?" for _ in feedback_ids)
            connection.execute(
                f"DELETE FROM quality_feedback "
                f"WHERE feedback_id IN ({placeholders})",
                feedback_ids,
            )
        connection.execute(
            "DELETE FROM workbench_task_runs WHERE task_id = ?", (task_id,)
        )
        connection.execute(
            "DELETE FROM workbench_recent_dismissals WHERE task_id = ?", (task_id,)
        )
        connection.execute("DELETE FROM task_requests WHERE task_id = ?", (task_id,))
        connection.execute("DELETE FROM task_items WHERE task_id = ?", (task_id,))
        connection.execute(
            "DELETE FROM manual_records WHERE task_id = ?", (task_id,)
        )
        connection.execute("DELETE FROM task_resources WHERE task_id = ?", (task_id,))
        connection.execute("DELETE FROM tasks WHERE task_id = ?", (task_id,))
        return {
            "task_id": task_id,
            "feedback_deleted": len(feedback_ids),
            "summary": summary,
        }

    def purge_run(
        self,
        task_id: str,
        *,
        purge_feedback: bool = False,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                result = self._purge_task_rows(
                    connection,
                    task_id,
                    purge_feedback=purge_feedback,
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return result

    def _delete_workbench_task_nodes(
        self,
        connection: sqlite3.Connection,
        node_ids: list[str],
        *,
        purge_runs: bool,
        purge_feedback: bool = False,
    ) -> dict[str, Any]:
        unique_node_ids = list(dict.fromkeys(node_ids))
        if not unique_node_ids:
            return {
                "task_ids": [],
                "purged": [],
                "feedback_count": 0,
            }
        placeholders = ", ".join("?" for _ in unique_node_ids)
        run_rows = connection.execute(
            f"SELECT task_id FROM workbench_task_runs "
            f"WHERE node_id IN ({placeholders}) "
            f"ORDER BY created_at, task_id",
            unique_node_ids,
        ).fetchall()
        task_ids = [str(row["task_id"]) for row in run_rows]
        tasks = [
            _task_from_row(row)
            for row in (
                connection.execute(
                    "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
                ).fetchone()
                for task_id in task_ids
            )
            if row is not None
        ]
        active = [
            task.task_id
            for task in tasks
            if task.state not in TERMINAL_TASK_STATES
        ]
        if active:
            raise CleanupError(
                "task still has active runs: " + ", ".join(active)
            )
        feedback_ids = self._cleanup_references(connection, task_ids)
        if purge_runs:
            active_builds = self._cleanup_active_builds(
                connection, feedback_ids
            )
            if active_builds:
                raise CleanupError(
                    "task still has active build references: "
                    + ", ".join(item["build_id"] for item in active_builds)
                )
        if purge_runs and feedback_ids and not purge_feedback:
            raise CleanupError(
                f"task still has {len(feedback_ids)} feedback record(s); "
                "confirm purging them first"
            )
        purged: list[dict[str, Any]] = []
        if purge_runs:
            for task in tasks:
                purged.append(
                    self._purge_task_rows(
                        connection,
                        task.task_id,
                        purge_feedback=purge_feedback,
                    )
                )
        connection.execute(
            f"DELETE FROM workbench_task_runs WHERE node_id IN ({placeholders})",
            unique_node_ids,
        )
        connection.execute(
            f"DELETE FROM workbench_task_defs WHERE node_id IN ({placeholders})",
            unique_node_ids,
        )
        connection.execute(
            f"DELETE FROM workbench_nodes WHERE node_id IN ({placeholders})",
            unique_node_ids,
        )
        return {
            "task_ids": task_ids,
            "purged": purged,
            "feedback_count": len(feedback_ids),
        }

    def delete_workbench_task_definition(
        self,
        node_id: str,
        *,
        purge_runs: bool,
        purge_feedback: bool = False,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                node = connection.execute(
                    "SELECT * FROM workbench_nodes WHERE node_id = ?", (node_id,)
                ).fetchone()
                if node is None:
                    raise KeyError(f"unknown workbench node: {node_id}")
                if node["node_type"] != "task":
                    raise ValueError("only task nodes can be deleted")
                result = self._delete_workbench_task_nodes(
                    connection,
                    [node_id],
                    purge_runs=purge_runs,
                    purge_feedback=purge_feedback,
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {"node_id": node_id, **result}

    def delete_workbench_group_task_definitions(
        self,
        node_id: str,
        *,
        purge_runs: bool,
        purge_feedback: bool = False,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                node = connection.execute(
                    "SELECT * FROM workbench_nodes WHERE node_id = ?", (node_id,)
                ).fetchone()
                if node is None:
                    raise KeyError(f"unknown workbench node: {node_id}")
                if node["node_type"] != "group":
                    raise ValueError("only group nodes can be cleaned as subtrees")
                task_nodes = self._workbench_subtree_task_nodes(
                    connection, node_id
                )
                node_ids = [task_node_id for task_node_id, _ in task_nodes]
                result = self._delete_workbench_task_nodes(
                    connection,
                    node_ids,
                    purge_runs=purge_runs,
                    purge_feedback=purge_feedback,
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {"node_id": node_id, "node_ids": node_ids, **result}

    def mark_task_cleanup(
        self, task_ids: list[str], *, level: str
    ) -> list[str]:
        if level not in {"details", "results", "results_only"}:
            raise ValueError(f"unsupported cleanup marker level: {level}")
        return self.mark_task_components(
            task_ids, components=list(level_components(level))
        )

    def mark_task_components(
        self, task_ids: list[str], *, components: list[str]
    ) -> list[str]:
        """Record cleared components and remove their ledger-side rows."""

        unique_ids = sorted({str(task_id) for task_id in task_ids if task_id})
        wanted = [
            component
            for component in dict.fromkeys(components)
            if component in COMPONENTS
        ]
        if not unique_ids or not wanted:
            return []
        now = utc_now()
        existing_ids: list[str] = []
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                placeholders = ", ".join("?" for _ in unique_ids)
                rows = {
                    str(row["task_id"]): row
                    for row in connection.execute(
                        f"SELECT task_id, details_cleared_at, results_cleared_at, "
                        f"cleared_components_json FROM tasks "
                        f"WHERE task_id IN ({placeholders})",
                        unique_ids,
                    )
                }
                for task_id in unique_ids:
                    row = rows.get(task_id)
                    if row is None:
                        continue
                    mapping = json_loads(row["cleared_components_json"], {})
                    if not isinstance(mapping, dict):
                        mapping = {}
                    process_touched = any(
                        component in PROCESS_COMPONENTS for component in wanted
                    )
                    for component in wanted:
                        mapping.setdefault(component, now)
                        if component == "process.products":
                            connection.execute(
                                "DELETE FROM task_items WHERE task_id = ?",
                                (task_id,),
                            )
                        elif component == "process.requests":
                            connection.execute(
                                "DELETE FROM task_requests WHERE task_id = ?",
                                (task_id,),
                            )
                        elif component == "feedback":
                            feedback_ids = self._cleanup_references(
                                connection, [task_id]
                            )
                            active_builds = self._cleanup_active_builds(
                                connection, feedback_ids
                            )
                            if active_builds:
                                raise CleanupError(
                                    "run still has active build references: "
                                    + ", ".join(
                                        item["build_id"] for item in active_builds
                                    )
                                )
                            if feedback_ids:
                                self._detach_feedback_from_builds(
                                    connection, feedback_ids
                                )
                                feedback_placeholders = ", ".join(
                                    "?" for _ in feedback_ids
                                )
                                connection.execute(
                                    f"DELETE FROM quality_feedback "
                                    f"WHERE feedback_id IN ({feedback_placeholders})",
                                    feedback_ids,
                                )
                    if process_touched:
                        connection.execute(
                            "DELETE FROM task_resources WHERE task_id = ?",
                            (task_id,),
                        )
                    all_process = all(
                        component in mapping for component in PROCESS_COMPONENTS
                    )
                    results_touched = any(
                        component in mapping
                        for component in ("results.csv", "results.records")
                    )
                    details_cleared_at = row["details_cleared_at"] or (
                        now if all_process else None
                    )
                    results_cleared_at = row["results_cleared_at"] or (
                        now if results_touched else None
                    )
                    if results_touched:
                        connection.execute(
                            "DELETE FROM manual_records WHERE task_id = ?",
                            (task_id,),
                        )
                    connection.execute(
                        "UPDATE tasks SET cleared_components_json = ?, "
                        "details_cleared_at = ?, results_cleared_at = ?, "
                        "updated_at = ? WHERE task_id = ?",
                        (
                            json_dumps(mapping),
                            details_cleared_at,
                            results_cleared_at,
                            now,
                            task_id,
                        ),
                    )
                    existing_ids.append(task_id)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return existing_ids


    def get_data_cleanup_by_request(self, request_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM data_cleanups WHERE request_id = ?", (request_id,)
            ).fetchone()
        return _data_cleanup_from_row(row) if row is not None else None

    def start_data_cleanup(
        self,
        *,
        request_id: str,
        target_type: str,
        target_id: str,
        level: str,
        task_ids: list[str],
        feedback_ids: list[str],
        summary: dict[str, Any] | None = None,
        disposition: str | None = None,
        trash_ids: list[str] | None = None,
        components: list[str] | None = None,
        preset: str | None = None,
    ) -> dict[str, Any]:
        if not request_id:
            raise ValueError("request_id is required")
        cleanup_id = f"cln-{uuid.uuid4().hex[:12]}"
        now = utc_now()
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO data_cleanups (
                        cleanup_id, request_id, target_type, target_id, level,
                        components_json, preset, task_ids_json, feedback_ids_json,
                        summary_json, bytes, files, status, residual_paths_json,
                        error, disposition, trash_ids_json, created_at, finished_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 'RUNNING', '[]',
                              NULL, ?, ?, ?, NULL)
                    """,
                    (
                        cleanup_id,
                        request_id,
                        target_type,
                        target_id,
                        level,
                        json.dumps(
                            sorted(set(components or [])), ensure_ascii=False
                        ),
                        preset,
                        json.dumps(sorted(set(task_ids)), ensure_ascii=False),
                        json.dumps(sorted(set(feedback_ids)), ensure_ascii=False),
                        json.dumps(summary or {}, ensure_ascii=False),
                        disposition,
                        json.dumps(sorted(set(trash_ids or [])), ensure_ascii=False),
                        now,
                    ),
                )
        except sqlite3.IntegrityError:
            existing = self.get_data_cleanup_by_request(request_id)
            if existing is None:
                raise
            return existing
        current = self.get_data_cleanup_by_request(request_id)
        if current is None:
            raise RuntimeError(f"cleanup audit was not persisted: {request_id}")
        return current

    def finish_data_cleanup(
        self,
        request_id: str,
        *,
        status: str,
        bytes: int = 0,
        files: int = 0,
        residual_paths: list[str] | None = None,
        error: str | None = None,
        trash_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        if status not in {"DONE", "PARTIAL", "FAILED"}:
            raise ValueError(f"unsupported cleanup status: {status}")
        now = utc_now()
        with self._connect() as connection:
            result = connection.execute(
                """
                UPDATE data_cleanups
                SET status = ?, bytes = ?, files = ?, residual_paths_json = ?,
                    error = ?, finished_at = ?,
                    trash_ids_json = COALESCE(?, trash_ids_json)
                WHERE request_id = ?
                """,
                (
                    status,
                    max(0, int(bytes)),
                    max(0, int(files)),
                    json.dumps(sorted(set(residual_paths or [])), ensure_ascii=False),
                    error,
                    now,
                    (
                        json.dumps(sorted(set(trash_ids)), ensure_ascii=False)
                        if trash_ids is not None
                        else None
                    ),
                    request_id,
                ),
            )
            if result.rowcount == 0:
                raise KeyError(f"unknown cleanup request: {request_id}")
        current = self.get_data_cleanup_by_request(request_id)
        if current is None:
            raise RuntimeError(f"cleanup audit disappeared: {request_id}")
        return current

    def list_data_cleanups(self, *, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM data_cleanups ORDER BY created_at DESC LIMIT ?",
                (max(1, min(int(limit), 200)),),
            ).fetchall()
        return [_data_cleanup_from_row(row) for row in rows]

    def create_trash_item(
        self,
        *,
        request_id: str,
        kind: str,
        label: str,
        payload: dict[str, Any],
        files_path: str | None,
        bytes_count: int,
        process_bytes: int,
        expires_at: str,
    ) -> dict[str, Any]:
        if not request_id:
            raise ValueError("request_id is required")
        if kind not in {"run", "task", "task_config", "rule_version"}:
            raise ValueError(f"unsupported trash kind: {kind}")
        now = utc_now()
        trash_id = f"tr-{uuid.uuid4().hex[:12]}"
        try:
            with self._connect() as connection:
                connection.execute(
                    """
                    INSERT INTO trash_items (
                        trash_id, request_id, kind, label, payload_version,
                        payload_json, files_path, bytes, process_bytes, status,
                        error, created_at, expires_at, restored_at, purged_at
                    ) VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?, 'PREPARING', NULL, ?, ?,
                              NULL, NULL)
                    """,
                    (
                        trash_id,
                        request_id,
                        kind,
                        label,
                        json_dumps(payload),
                        files_path,
                        max(0, int(bytes_count)),
                        max(0, int(process_bytes)),
                        now,
                        expires_at,
                    ),
                )
        except sqlite3.IntegrityError:
            existing = self.get_trash_item_by_request(request_id)
            if existing is None:
                raise
            return existing
        current = self.get_trash_item(trash_id)
        if current is None:
            raise RuntimeError(f"trash item was not persisted: {trash_id}")
        return current

    def update_trash_item(
        self,
        trash_id: str,
        *,
        status: str | None = None,
        error: str | None = None,
        files_path: str | None = None,
        bytes_count: int | None = None,
        process_bytes: int | None = None,
        restored_at: str | None = None,
        purged_at: str | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        allowed = {
            "status": status,
            "error": error,
            "files_path": files_path,
            "bytes": bytes_count,
            "process_bytes": process_bytes,
            "restored_at": restored_at,
            "purged_at": purged_at,
            "payload_json": json_dumps(payload) if payload is not None else None,
        }
        updates = {key: value for key, value in allowed.items() if value is not None}
        if not updates:
            return self.get_trash_item(trash_id) or {}
        assignments = ", ".join(f"{key} = ?" for key in updates)
        with self._connect() as connection:
            result = connection.execute(
                f"UPDATE trash_items SET {assignments} WHERE trash_id = ?",
                [*updates.values(), trash_id],
            )
            if result.rowcount == 0:
                raise KeyError(f"unknown trash item: {trash_id}")
        current = self.get_trash_item(trash_id)
        if current is None:
            raise RuntimeError(f"trash item disappeared: {trash_id}")
        return current

    def get_trash_item(self, trash_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM trash_items WHERE trash_id = ?", (trash_id,)
            ).fetchone()
        return _trash_from_row(row) if row is not None else None

    def get_trash_item_by_request(self, request_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM trash_items WHERE request_id = ?", (request_id,)
            ).fetchone()
        return _trash_from_row(row) if row is not None else None

    def list_trash_items(
        self,
        *,
        kinds: list[str] | None = None,
        statuses: list[str] | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        values: list[Any] = []
        if kinds:
            placeholders = ", ".join("?" for _ in kinds)
            clauses.append(f"kind IN ({placeholders})")
            values.extend(kinds)
        if statuses:
            placeholders = ", ".join("?" for _ in statuses)
            clauses.append(f"status IN ({placeholders})")
            values.extend(statuses)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        values.append(max(1, min(int(limit), 500)))
        with self._connect() as connection:
            rows = connection.execute(
                f"SELECT * FROM trash_items {where} "
                f"ORDER BY created_at DESC LIMIT ?",
                values,
            ).fetchall()
        return [_trash_from_row(row) for row in rows]

    def list_expired_trash(
        self, *, now: str | None = None, limit: int = 5
    ) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM trash_items WHERE status = 'READY' "
                "AND expires_at <= ? ORDER BY expires_at LIMIT ?",
                (now or utc_now(), max(1, min(int(limit), 50))),
            ).fetchall()
        return [_trash_from_row(row) for row in rows]

    def trash_summary(self) -> dict[str, Any]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT status, COUNT(*) AS items, "
                "COALESCE(SUM(bytes), 0) AS bytes, "
                "COALESCE(SUM(process_bytes), 0) AS process_bytes "
                "FROM trash_items GROUP BY status"
            ).fetchall()
            next_row = connection.execute(
                "SELECT MIN(expires_at) AS expires_at FROM trash_items "
                "WHERE status = 'READY'"
            ).fetchone()
        by_status = {
            str(row["status"]): {
                "items": int(row["items"] or 0),
                "bytes": int(row["bytes"] or 0),
                "process_bytes": int(row["process_bytes"] or 0),
            }
            for row in rows
        }
        active = by_status.get("READY", {"items": 0, "bytes": 0})
        failed = by_status.get("FAILED", {"items": 0, "bytes": 0})
        return {
            "items": active["items"],
            "bytes": active["bytes"],
            "failed_items": failed["items"],
            "failed_bytes": failed["bytes"],
            "next_expires_at": next_row["expires_at"] if next_row else None,
            "by_status": by_status,
        }

    def build_run_trash_payload(
        self, task_id: str, *, details_cleared: bool = False
    ) -> dict[str, Any]:
        with self._connect() as connection:
            task_row = connection.execute(
                "SELECT * FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task_row is None:
                raise CleanupError(f"unknown task: {task_id}")
            link_rows = connection.execute(
                "SELECT * FROM workbench_task_runs WHERE task_id = ?", (task_id,)
            ).fetchall()
            feedback_rows = self._trash_feedback_rows(connection, [task_id])
            dismissal_rows = connection.execute(
                "SELECT * FROM workbench_recent_dismissals WHERE task_id = ?",
                (task_id,),
            ).fetchall()
        task = dict(task_row)
        if details_cleared and not task.get("details_cleared_at"):
            task["details_cleared_at"] = utc_now()
        return {
            "task": task,
            "run_links": [dict(row) for row in link_rows],
            "feedback": feedback_rows,
            "dismissals": [dict(row) for row in dismissal_rows],
        }

    def build_task_trash_payload(
        self,
        node_id: str,
        *,
        purge_runs: bool,
        details_cleared: dict[str, bool] | None = None,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            node_row = connection.execute(
                "SELECT * FROM workbench_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if node_row is None or node_row["node_type"] != "task":
                raise CleanupError(f"unknown task node: {node_id}")
            definition_row = connection.execute(
                "SELECT * FROM workbench_task_defs WHERE node_id = ?", (node_id,)
            ).fetchone()
            link_rows = connection.execute(
                "SELECT * FROM workbench_task_runs WHERE node_id = ? ORDER BY created_at",
                (node_id,),
            ).fetchall()
            task_ids = [str(row["task_id"]) for row in link_rows]
            task_rows = []
            if task_ids:
                placeholders = ", ".join("?" for _ in task_ids)
                task_rows = [
                    dict(row)
                    for row in connection.execute(
                        f"SELECT * FROM tasks WHERE task_id IN ({placeholders})",
                        task_ids,
                    ).fetchall()
                ]
            feedback_rows = self._trash_feedback_rows(connection, task_ids)
            dismissal_rows: list[dict[str, Any]] = []
            if task_ids:
                placeholders = ", ".join("?" for _ in task_ids)
                dismissal_rows = [
                    dict(row)
                    for row in connection.execute(
                        f"SELECT * FROM workbench_recent_dismissals "
                        f"WHERE task_id IN ({placeholders})",
                        task_ids,
                    ).fetchall()
                ]
        cleared = details_cleared or {}
        for task in task_rows:
            if cleared.get(str(task["task_id"])) and not task.get("details_cleared_at"):
                task["details_cleared_at"] = utc_now()
        return {
            "node": dict(node_row),
            "definition": dict(definition_row) if definition_row is not None else None,
            "run_links": [dict(row) for row in link_rows],
            "tasks": task_rows if purge_runs else [],
            "feedback": feedback_rows if purge_runs else [],
            "dismissals": dismissal_rows if purge_runs else [],
            "purge_runs": bool(purge_runs),
        }

    def build_task_config_trash_payload(self, node_id: str) -> dict[str, Any]:
        payload = self.build_task_trash_payload(node_id, purge_runs=False)
        payload["purge_runs"] = False
        return payload

    def build_rule_trash_payload(
        self, rule_id: str, rule_version: str
    ) -> dict[str, Any]:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                (rule_id, rule_version),
            ).fetchone()
        if row is None:
            raise RuleVersionError(f"unknown rule version: {rule_id}@{rule_version}")
        return {"version": dict(row)}

    def restore_trash_item(self, trash_id: str) -> dict[str, Any]:
        item = self.get_trash_item(trash_id)
        if item is None:
            raise TrashError(f"unknown trash item: {trash_id}")
        if item["payload_version"] != 1:
            raise TrashError("回收站条目版本过旧，不能还原")
        if item["status"] != "READY":
            raise TrashError(f"回收站条目状态为 {item['status']}，不能还原")
        payload = item["payload"]
        warnings: list[str] = []
        restored: dict[str, Any] = {}
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                if item["kind"] == "run":
                    restored = self._restore_run_payload(
                        connection, payload, warnings
                    )
                elif item["kind"] == "task":
                    restored = self._restore_task_payload(
                        connection, payload, warnings
                    )
                elif item["kind"] == "task_config":
                    restored = self._restore_task_config_payload(
                        connection, payload, warnings
                    )
                elif item["kind"] == "rule_version":
                    restored = self._restore_rule_payload(connection, payload)
                else:
                    raise TrashError(f"unsupported trash kind: {item['kind']}")
                connection.execute(
                    "UPDATE trash_items SET status = 'RESTORED', restored_at = ?, "
                    "error = NULL WHERE trash_id = ?",
                    (utc_now(), trash_id),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return {
            "trash_id": trash_id,
            "kind": item["kind"],
            "restored": restored,
            "warnings": warnings,
        }

    def mark_trash_purged(
        self, trash_id: str, *, error: str | None = None
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as connection:
            result = connection.execute(
                "UPDATE trash_items SET status = 'PURGED', purged_at = ?, "
                "payload_json = '{}', files_path = NULL, bytes = 0, "
                "process_bytes = 0, error = ? WHERE trash_id = ?",
                (now, error, trash_id),
            )
            if result.rowcount == 0:
                raise KeyError(f"unknown trash item: {trash_id}")
        current = self.get_trash_item(trash_id)
        if current is None:
            raise RuntimeError(f"trash item disappeared: {trash_id}")
        return current

    def mark_trash_failed(self, trash_id: str, error: str) -> dict[str, Any]:
        return self.update_trash_item(
            trash_id,
            status="FAILED",
            error=error[:2000],
        )

    def _trash_feedback_rows(
        self, connection: sqlite3.Connection, task_ids: list[str]
    ) -> list[dict[str, Any]]:
        unique_ids = sorted({str(task_id) for task_id in task_ids if task_id})
        if not unique_ids:
            return []
        placeholders = ", ".join("?" for _ in unique_ids)
        rows = connection.execute(
            f"SELECT * FROM quality_feedback "
            f"WHERE task_id IN ({placeholders}) "
            f"OR rerun_task_id IN ({placeholders})",
            [*unique_ids, *unique_ids],
        ).fetchall()
        return [dict(row) for row in rows]

    def _restore_run_payload(
        self,
        connection: sqlite3.Connection,
        payload: dict[str, Any],
        warnings: list[str],
    ) -> dict[str, Any]:
        task = payload.get("task") or {}
        task_id = str(task.get("task_id") or "")
        if not task_id:
            raise TrashError("回收站条目缺少运行编号")
        if connection.execute(
            "SELECT 1 FROM tasks WHERE task_id = ?", (task_id,)
        ).fetchone():
            raise TrashConflictError(f"运行 {task_id} 已存在，不能还原")
        self._insert_snapshot_row(connection, "tasks", task)
        for link in payload.get("run_links") or []:
            node_id = str(link.get("node_id") or "")
            if not node_id:
                continue
            node = connection.execute(
                "SELECT node_type FROM workbench_nodes WHERE node_id = ?", (node_id,)
            ).fetchone()
            if node is None or node["node_type"] != "task":
                warnings.append(f"任务节点 {node_id} 已不存在，运行按未加入任务树还原")
                continue
            existing = connection.execute(
                "SELECT node_id FROM workbench_task_runs WHERE task_id = ?", (task_id,)
            ).fetchone()
            if existing is not None:
                raise TrashConflictError(f"运行 {task_id} 已有任务树映射")
            self._insert_snapshot_row(connection, "workbench_task_runs", link)
        self._restore_feedback_rows(connection, payload.get("feedback") or [])
        for dismissal in payload.get("dismissals") or []:
            connection.execute(
                "INSERT OR IGNORE INTO workbench_recent_dismissals (task_id, dismissed_at) "
                "VALUES (?, ?)",
                (dismissal.get("task_id"), dismissal.get("dismissed_at")),
            )
        return {"task_id": task_id}

    def _restore_task_payload(
        self,
        connection: sqlite3.Connection,
        payload: dict[str, Any],
        warnings: list[str],
    ) -> dict[str, Any]:
        node = payload.get("node") or {}
        node_id = str(node.get("node_id") or "")
        if not node_id:
            raise TrashError("回收站条目缺少任务节点")
        if connection.execute(
            "SELECT 1 FROM workbench_nodes WHERE node_id = ?", (node_id,)
        ).fetchone():
            raise TrashConflictError(f"任务节点 {node_id} 已存在，不能还原")
        parent_id = node.get("parent_id")
        if parent_id and not connection.execute(
            "SELECT 1 FROM workbench_nodes WHERE node_id = ?", (parent_id,)
        ).fetchone():
            node = {**node, "parent_id": None}
            warnings.append("原父目录已不存在，任务还原到根目录")
        conflict = connection.execute(
            "SELECT 1 FROM workbench_nodes WHERE parent_id IS ? AND name = ?",
            (node.get("parent_id"), node.get("name")),
        ).fetchone()
        if conflict:
            raise TrashConflictError(
                f"同一目录下已有名为「{node.get('name')}」的节点，请先改名或移动"
            )
        self._insert_snapshot_row(connection, "workbench_nodes", node)
        definition = payload.get("definition")
        if definition:
            self._insert_snapshot_row(connection, "workbench_task_defs", definition)
        for link in payload.get("run_links") or []:
            task_id = str(link.get("task_id") or "")
            if connection.execute(
                "SELECT 1 FROM workbench_task_runs WHERE task_id = ?", (task_id,)
            ).fetchone():
                raise TrashConflictError(f"运行 {task_id} 已有任务树映射")
            self._insert_snapshot_row(connection, "workbench_task_runs", link)
        for task in payload.get("tasks") or []:
            task_id = str(task.get("task_id") or "")
            if connection.execute(
                "SELECT 1 FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone():
                raise TrashConflictError(f"运行 {task_id} 已存在，不能还原")
            self._insert_snapshot_row(connection, "tasks", task)
        self._restore_feedback_rows(connection, payload.get("feedback") or [])
        for dismissal in payload.get("dismissals") or []:
            connection.execute(
                "INSERT OR IGNORE INTO workbench_recent_dismissals (task_id, dismissed_at) "
                "VALUES (?, ?)",
                (dismissal.get("task_id"), dismissal.get("dismissed_at")),
            )
        return {"node_id": node_id, "runs": len(payload.get("tasks") or [])}

    def _restore_task_config_payload(
        self,
        connection: sqlite3.Connection,
        payload: dict[str, Any],
        warnings: list[str],
    ) -> dict[str, Any]:
        node = payload.get("node") or {}
        node_id = str(node.get("node_id") or "")
        if not node_id:
            raise TrashError("回收站条目缺少任务节点")
        if connection.execute(
            "SELECT 1 FROM workbench_nodes WHERE node_id = ?", (node_id,)
        ).fetchone():
            raise TrashConflictError(f"任务节点 {node_id} 已存在，不能还原")
        parent_id = node.get("parent_id")
        if parent_id and not connection.execute(
            "SELECT 1 FROM workbench_nodes WHERE node_id = ?", (parent_id,)
        ).fetchone():
            node = {**node, "parent_id": None}
            warnings.append("原父目录已不存在，任务还原到根目录")
        conflict = connection.execute(
            "SELECT 1 FROM workbench_nodes WHERE parent_id IS ? AND name = ?",
            (node.get("parent_id"), node.get("name")),
        ).fetchone()
        if conflict:
            raise TrashConflictError(
                f"同一目录下已有名为「{node.get('name')}」的节点，请先改名或移动"
            )
        self._insert_snapshot_row(connection, "workbench_nodes", node)
        definition = payload.get("definition")
        if definition:
            self._insert_snapshot_row(connection, "workbench_task_defs", definition)
        restored_links = 0
        for link in payload.get("run_links") or []:
            task_id = str(link.get("task_id") or "")
            if not connection.execute(
                "SELECT 1 FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone():
                warnings.append(f"运行 {task_id} 已不存在，未挂回任务")
                continue
            if connection.execute(
                "SELECT 1 FROM workbench_task_runs WHERE task_id = ?", (task_id,)
            ).fetchone():
                warnings.append(f"运行 {task_id} 已有任务树映射，未重复挂回")
                continue
            self._insert_snapshot_row(connection, "workbench_task_runs", link)
            restored_links += 1
        return {"node_id": node_id, "runs": restored_links}

    def _restore_rule_payload(
        self,
        connection: sqlite3.Connection,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        version = payload.get("version") or {}
        rule_id = str(version.get("rule_id") or "")
        rule_version = str(version.get("rule_version") or "")
        if not rule_id or not rule_version:
            raise TrashError("回收站条目缺少规则版本")
        if connection.execute(
            "SELECT 1 FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
            (rule_id, rule_version),
        ).fetchone():
            raise TrashConflictError(f"规则版本 {rule_id}@{rule_version} 已存在")
        self._insert_snapshot_row(connection, "rule_versions", version)
        return {"rule_id": rule_id, "rule_version": rule_version}

    def _restore_feedback_rows(
        self, connection: sqlite3.Connection, feedback: list[dict[str, Any]]
    ) -> None:
        for row in feedback:
            feedback_id = str(row.get("feedback_id") or "")
            if connection.execute(
                "SELECT 1 FROM quality_feedback WHERE feedback_id = ?", (feedback_id,)
            ).fetchone():
                raise TrashConflictError(f"验收反馈 {feedback_id} 已存在，不能还原")
            self._insert_snapshot_row(connection, "quality_feedback", row)

    def _insert_snapshot_row(
        self,
        connection: sqlite3.Connection,
        table: str,
        row: dict[str, Any],
    ) -> None:
        if not row:
            return
        columns = list(row.keys())
        placeholders = ", ".join("?" for _ in columns)
        column_sql = ", ".join(columns)
        connection.execute(
            f"INSERT INTO {table} ({column_sql}) VALUES ({placeholders})",
            [row[column] for column in columns],
        )
