"""Feedback persistence methods for TaskStore."""

from __future__ import annotations

import sqlite3
from typing import Any

from .models import QualityFeedback, json_dumps, utc_now
from .store_base import (
    FeedbackNotFoundError,
    FeedbackRequestConflictError,
    FeedbackTransitionError,
    _feedback_from_row,
)


class FeedbackStoreMixin:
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
            try:
                original_map = connection.execute(
                    "SELECT node_id FROM workbench_task_runs WHERE task_id = ?",
                    (feedback.task_id,),
                ).fetchone()
                if original_map is not None:
                    node_id = str(original_map["node_id"])
                    rerun_map = connection.execute(
                        "SELECT node_id FROM workbench_task_runs WHERE task_id = ?",
                        (feedback.rerun_task_id,),
                    ).fetchone()
                    definition = connection.execute(
                        "SELECT site_key, rule_id, rule_version "
                        "FROM workbench_task_defs WHERE node_id = ?",
                        (node_id,),
                    ).fetchone()
                    current_rule = (
                        connection.execute(
                            "SELECT sha256 FROM rule_versions "
                            "WHERE rule_id = ? AND rule_version = ?",
                            (definition["rule_id"], definition["rule_version"]),
                        ).fetchone()
                        if definition is not None
                        and definition["rule_id"]
                        and definition["rule_version"]
                        else None
                    )
                    task = connection.execute(
                        "SELECT state, outcome, plan_id, plan_version, rule_sha256, "
                        "site_key FROM tasks WHERE task_id = ? AND site_key = ?",
                        (feedback.rerun_task_id, feedback.site_key),
                    ).fetchone()
                    if (
                        task is None
                        or task["state"] != "FINISHED"
                        or task["outcome"] != "COMPLETED"
                        or rerun_map is None
                        or str(rerun_map["node_id"]) != node_id
                        or definition is None
                        or str(definition["site_key"] or "")
                        != str(feedback.site_key or "")
                        or current_rule is None
                        or task["plan_id"] != definition["rule_id"]
                        or task["plan_version"] != definition["rule_version"]
                        or task["rule_sha256"] != current_rule["sha256"]
                    ):
                        raise FeedbackTransitionError(
                            "rerun must complete under the task's current rule "
                            "before adoption"
                        )
                else:
                    task = connection.execute(
                        "SELECT state, outcome FROM tasks t WHERE task_id = ? AND site_key = ? "
                        "AND NOT EXISTS (SELECT 1 FROM site_rules s WHERE s.site_key = t.site_key "
                        "AND (s.rule_id != t.plan_id OR s.rule_version != t.plan_version "
                        "OR s.sha256 != t.rule_sha256))",
                        (feedback.rerun_task_id, feedback.site_key),
                    ).fetchone()
                    if (
                        task is None
                        or task["state"] != "FINISHED"
                        or task["outcome"] != "COMPLETED"
                    ):
                        raise FeedbackTransitionError(
                            "rerun must complete successfully before adoption"
                        )
                closed = connection.execute(
                    "UPDATE quality_feedback SET status = 'RESOLVED', resolution = 'RESOLVED', "
                    "resolution_note = ?, resolved_by = ?, closed_at = ?, updated_at = ? "
                    "WHERE feedback_id = ? AND status = 'RERUN_PENDING' AND rerun_task_id = ?",
                    (note, actor, now, now, feedback.feedback_id, feedback.rerun_task_id),
                )
                if closed.rowcount != 1:
                    raise FeedbackTransitionError("feedback no longer awaits review")
                connection.commit()
            except Exception:
                connection.rollback()
                raise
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
