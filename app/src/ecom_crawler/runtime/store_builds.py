"""Build and build continuation persistence methods for TaskStore."""

from __future__ import annotations

import sqlite3
from typing import Any

from .models import (
    BuildContinuation,
    BuildRecord,
    json_dumps,
    json_loads,
    utc_now,
)
from .store_base import (
    CONTENT_RESET_TABLES,
    BuildContinuationConflictError,
    BuildDeleteError,
    _build_continuation_from_row,
    _build_from_row,
)


class BuildStoreMixin:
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
