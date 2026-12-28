"""Rule version and site rule persistence methods for TaskStore."""

from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .models import (
    RuleActivation,
    RuleVersion,
    SiteRule,
    Task,
    TaskRuleActivation,
    WorkbenchTaskDef,
    json_dumps,
    utc_now,
)
from .store_base import (
    RuleActivationConflictError,
    RuleVersionError,
    _rule_activation_from_row,
    _rule_cleanup_blockers,
    _rule_cleanup_from_row,
    _rule_version_from_row,
    _site_rule_from_row,
    _task_from_row,
    _task_rule_activation_from_row,
    _workbench_task_def_from_row,
)


def _activation_baseline(
    connection: sqlite3.Connection, target: RuleVersion
) -> tuple[str | None, str | None]:
    """Return the active rule version/hash a candidate was validated against."""
    regression_version: str | None = None
    regression_sha256: str | None = None
    if target.source_build_id:
        row = connection.execute(
            "SELECT request_json FROM builds WHERE build_id = ?",
            (target.source_build_id,),
        ).fetchone()
        if row is not None:
            try:
                request = json.loads(str(row["request_json"] or "{}"))
            except (TypeError, ValueError):
                request = {}
            if isinstance(request, dict):
                regression_version = (
                    str(request.get("regression_rule_version") or "").strip()
                    or None
                )
                regression_sha256 = (
                    str(request.get("regression_rule_sha256") or "").strip()
                    or None
                )
    return regression_version or target.parent_version, regression_sha256


def _advance_task_activation_feedback(
    connection: sqlite3.Connection,
    *,
    node_id: str,
    site_key: str,
    target: RuleVersion,
    feedback_id: str | None,
    feedback_ids: list[str] | None,
    now: str,
) -> None:
    """Move linked feedback awaiting activation to awaiting rerun in-transaction."""
    linked: list[str] = []
    for candidate in [
        feedback_id,
        *(feedback_ids or []),
        target.source_feedback_id,
    ]:
        if candidate and candidate not in linked:
            linked.append(candidate)
    if target.source_build_id:
        build_row = connection.execute(
            "SELECT feedback_id, feedback_ids_json FROM builds WHERE build_id = ?",
            (target.source_build_id,),
        ).fetchone()
        if build_row is not None:
            build_links: list[str] = []
            if build_row["feedback_id"]:
                build_links.append(str(build_row["feedback_id"]))
            try:
                stored_ids = json.loads(str(build_row["feedback_ids_json"] or "[]"))
            except (TypeError, ValueError):
                stored_ids = []
            if isinstance(stored_ids, list):
                build_links.extend(str(item) for item in stored_ids if item)
            for candidate in build_links:
                if candidate not in linked:
                    linked.append(candidate)
    for linked_id in linked:
        row = connection.execute(
            "SELECT feedback_id, site_key, status, task_id, repair_build_id "
            "FROM quality_feedback WHERE feedback_id = ?",
            (linked_id,),
        ).fetchone()
        if row is None:
            continue
        if str(row["site_key"] or "") != site_key:
            raise RuleVersionError("feedback does not belong to the activated task")
        mapped = connection.execute(
            "SELECT node_id FROM workbench_task_runs WHERE task_id = ?",
            (row["task_id"],),
        ).fetchone()
        if mapped is not None and str(mapped["node_id"]) != node_id:
            raise RuleVersionError("feedback belongs to another workbench task")
        if (
            linked_id == feedback_id
            and target.source_build_id
            and row["repair_build_id"]
            and str(row["repair_build_id"]) != target.source_build_id
        ):
            raise RuleVersionError(
                "feedback does not belong to this candidate build"
            )
        if row["status"] == "AWAITING_ACTIVATION":
            connection.execute(
                "UPDATE quality_feedback SET status = 'AWAITING_RERUN', updated_at = ? "
                "WHERE feedback_id = ? AND status = 'AWAITING_ACTIVATION'",
                (now, linked_id),
            )


class RuleStoreMixin:
    def create_rule_version(self, version: RuleVersion) -> RuleVersion:
        with self._connect() as connection:
            try:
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
                        version.rule_id,
                        version.rule_version,
                        version.sha256,
                        version.package_sha256,
                        version.parent_version,
                        version.status,
                        version.source_build_id,
                        version.source_feedback_id,
                        version.path,
                        version.created_at,
                        version.activated_at,
                        version.activated_by,
                        version.reviewed_by,
                        version.reviewed_at,
                        version.notes,
                    ),
                )
            except sqlite3.IntegrityError as exc:
                existing = self.get_rule_version(version.rule_id, version.rule_version)
                if existing and existing.sha256 == version.sha256:
                    return existing
                raise RuleVersionError(
                    f"rule version already exists with different content: "
                    f"{version.rule_id}@{version.rule_version}"
                ) from exc
        created = self.get_rule_version(version.rule_id, version.rule_version)
        if created is None:
            raise RuleVersionError("rule version insert was not visible")
        return created

    def get_rule_version(
        self, rule_id: str, rule_version: str
    ) -> RuleVersion | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                (rule_id, rule_version),
            ).fetchone()
        return _rule_version_from_row(row) if row else None

    def list_rule_versions(
        self,
        rule_id: str,
        *,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[RuleVersion], int]:
        where = " WHERE rule_id = ?"
        values: list[Any] = [rule_id]
        if status:
            where += " AND status = ?"
            values.append(status)
        with self._connect() as connection:
            total = int(
                connection.execute(
                    f"SELECT COUNT(*) FROM rule_versions{where}", values
                ).fetchone()[0]
            )
            rows = connection.execute(
                f"""
                SELECT * FROM rule_versions{where}
                ORDER BY created_at DESC, rule_version DESC
                LIMIT ? OFFSET ?
                """,
                (*values, max(1, int(limit)), max(0, int(offset))),
            ).fetchall()
        return [_rule_version_from_row(row) for row in rows], total

    def get_site_rule(self, site_key: str) -> SiteRule | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM site_rules WHERE site_key = ?", (site_key,)
            ).fetchone()
        return _site_rule_from_row(row) if row else None

    def list_site_rules(self) -> list[SiteRule]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM site_rules ORDER BY site_key"
            ).fetchall()
        return [_site_rule_from_row(row) for row in rows]

    def bind_verified_site_rule(self, rule: SiteRule) -> SiteRule | None:
        with self._connect() as connection, connection:
            connection.execute("BEGIN IMMEDIATE")
            current = connection.execute(
                "SELECT * FROM site_rules WHERE site_key = ?", (rule.site_key,)
            ).fetchone()
            if current is not None:
                return _site_rule_from_row(current)
            connection.execute(
                """
                INSERT INTO rule_versions (
                    rule_id, rule_version, sha256, path, status, created_at,
                    activated_at, activated_by
                ) VALUES (?, ?, ?, ?, 'active', ?, ?, 'legacy-migration')
                ON CONFLICT(rule_id, rule_version) DO NOTHING
                """,
                (rule.rule_id, rule.rule_version, rule.sha256, rule.path, rule.updated_at, rule.updated_at),
            )
            version = connection.execute(
                "SELECT sha256, status FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                (rule.rule_id, rule.rule_version),
            ).fetchone()
            if version["status"] != "active" or version["sha256"] != rule.sha256:
                return None
            connection.execute(
                """
                INSERT INTO site_rules (site_key, rule_id, rule_version, sha256, path, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (rule.site_key, rule.rule_id, rule.rule_version, rule.sha256, rule.path, rule.updated_at),
            )
        return rule

    def upsert_site_rule(self, site_rule: SiteRule) -> SiteRule:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO site_rules (
                    site_key, rule_id, rule_version, sha256, path,
                    retired_at, retired_by, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(site_key) DO UPDATE SET
                    rule_id = excluded.rule_id,
                    rule_version = excluded.rule_version,
                    sha256 = excluded.sha256,
                    path = excluded.path,
                    retired_at = excluded.retired_at,
                    retired_by = excluded.retired_by,
                    updated_at = excluded.updated_at
                """,
                (
                    site_rule.site_key,
                    site_rule.rule_id,
                    site_rule.rule_version,
                    site_rule.sha256,
                    site_rule.path,
                    site_rule.retired_at,
                    site_rule.retired_by,
                    site_rule.updated_at,
                ),
            )
        stored = self.get_site_rule(site_rule.site_key)
        if stored is None:
            raise RuleVersionError("site rule pointer was not written")
        return stored

    def list_candidate_rules(self, rule_id: str, site_key: str) -> list[RuleVersion]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT r.* FROM rule_versions r
                JOIN builds b ON b.build_id = r.source_build_id
                WHERE r.rule_id = ? AND r.status = 'candidate' AND b.site_key = ?
                ORDER BY r.created_at DESC, r.rule_version DESC LIMIT 200
                """,
                (rule_id, site_key),
            ).fetchall()
        return [_rule_version_from_row(row) for row in rows]

    def get_task_rule_activation_by_request(
        self, request_id: str
    ) -> TaskRuleActivation | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM task_rule_activations WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return _task_rule_activation_from_row(row) if row else None

    def list_task_rule_activations(
        self, node_id: str, *, limit: int = 50
    ) -> list[TaskRuleActivation]:
        with self._connect() as connection:
            rows = connection.execute(
                """
                SELECT * FROM task_rule_activations
                WHERE node_id = ?
                ORDER BY created_at DESC, rowid DESC
                LIMIT ?
                """,
                (node_id, max(1, int(limit))),
            ).fetchall()
        return [_task_rule_activation_from_row(row) for row in rows]

    def list_task_rule_versions(
        self, node_id: str, *, limit: int = 500
    ) -> tuple[list[RuleVersion], int]:
        definition = self.get_workbench_task_def(node_id)
        if definition is None:
            raise KeyError(f"unknown workbench task: {node_id}")
        if not definition.rule_id:
            return [], 0
        return self.list_rule_versions(definition.rule_id, limit=limit)

    def activate_task_rule(
        self,
        *,
        node_id: str,
        rule_id: str,
        rule_version: str,
        sha256: str,
        package_sha256: str | None = None,
        expected_current_version: str | None = None,
        expected_current_sha256: str | None = None,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
        request_id: str,
        reason: str | None = None,
        actor: str = "local-user",
        action: str = "activate",
    ) -> tuple[WorkbenchTaskDef, TaskRuleActivation]:
        if action not in {"activate", "rollback", "restore", "switch"}:
            raise RuleVersionError(f"unsupported task rule action: {action}")
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                definition_row = connection.execute(
                    "SELECT * FROM workbench_task_defs WHERE node_id = ?",
                    (node_id,),
                ).fetchone()
                if definition_row is None:
                    raise KeyError(f"unknown workbench task: {node_id}")
                if definition_row["rule_id"] != rule_id:
                    raise RuleVersionError(
                        "task rule id mismatch: "
                        f"{definition_row['rule_id']} != {rule_id}"
                    )
                target_row = connection.execute(
                    "SELECT * FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                    (rule_id, rule_version),
                ).fetchone()
                if target_row is None:
                    raise RuleVersionError(
                        f"unknown rule version: {rule_id}@{rule_version}"
                    )
                target = _rule_version_from_row(target_row)
                if target.sha256 != sha256:
                    raise RuleVersionError(
                        f"rule hash mismatch: {rule_id}@{rule_version}"
                    )
                if (
                    package_sha256 is not None
                    and target.package_sha256 is not None
                    and target.package_sha256 != package_sha256
                ):
                    raise RuleVersionError(
                        f"rule package hash mismatch: {rule_id}@{rule_version}"
                    )
                if action == "activate" and target.status not in {
                    "candidate",
                    "active",
                    "superseded",
                }:
                    raise RuleVersionError(
                        f"rule {rule_id}@{rule_version} is {target.status}"
                    )
                if target.source_build_id:
                    source_build = connection.execute(
                        "SELECT origin_task_id FROM builds WHERE build_id = ?",
                        (target.source_build_id,),
                    ).fetchone()
                    if (
                        source_build is None
                        or source_build["origin_task_id"] != node_id
                    ):
                        raise RuleVersionError(
                            "candidate build does not belong to this task: "
                            f"{target.source_build_id}"
                        )
                current_version = definition_row["rule_version"] or None
                current_sha256 = None
                if current_version:
                    current_row = connection.execute(
                        "SELECT sha256 FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                        (rule_id, current_version),
                    ).fetchone()
                    current_sha256 = (
                        current_row["sha256"] if current_row is not None else None
                    )
                if (
                    expected_current_version is not None
                    and current_version != expected_current_version
                ):
                    raise RuleActivationConflictError(
                        "expected task rule version does not match current pointer"
                    )
                if (
                    expected_current_sha256 is not None
                    and current_sha256 != expected_current_sha256
                ):
                    raise RuleActivationConflictError(
                        "expected task rule hash does not match current pointer"
                    )
                baseline_version, baseline_sha256 = _activation_baseline(
                    connection, target
                )
                if (
                    action == "activate"
                    and baseline_version
                    and current_version
                    and baseline_version != current_version
                ):
                    raise RuleActivationConflictError(
                        "candidate was validated against a different task rule version"
                    )
                if (
                    action == "activate"
                    and baseline_sha256
                    and current_sha256
                    and baseline_sha256 != current_sha256
                ):
                    raise RuleActivationConflictError(
                        "candidate was validated against a different task rule hash"
                    )
                if current_version == rule_version:
                    definition = _workbench_task_def_from_row(definition_row)
                    existing = connection.execute(
                        "SELECT * FROM task_rule_activations WHERE request_id = ?",
                        (request_id,),
                    ).fetchone()
                    if existing is not None:
                        return definition, _task_rule_activation_from_row(existing)
                    if action == "activate":
                        _advance_task_activation_feedback(
                            connection,
                            node_id=node_id,
                            site_key=str(definition_row["site_key"] or ""),
                            target=target,
                            feedback_id=feedback_id,
                            feedback_ids=feedback_ids,
                            now=now,
                        )
                    activation = TaskRuleActivation(
                        activation_id=f"tra-{uuid.uuid4().hex[:12]}",
                        request_id=request_id,
                        node_id=node_id,
                        rule_id=rule_id,
                        action=action,
                        from_version=current_version,
                        from_sha256=current_sha256,
                        to_version=rule_version,
                        to_sha256=target.sha256,
                        reason=reason,
                        actor=actor,
                        created_at=now,
                    )
                    connection.execute(
                        """
                        INSERT INTO task_rule_activations (
                            activation_id, request_id, node_id, rule_id, action,
                            from_version, from_sha256, to_version, to_sha256,
                            reason, actor, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            activation.activation_id,
                            activation.request_id,
                            activation.node_id,
                            activation.rule_id,
                            activation.action,
                            activation.from_version,
                            activation.from_sha256,
                            activation.to_version,
                            activation.to_sha256,
                            activation.reason,
                            activation.actor,
                            activation.created_at,
                        ),
                    )
                    connection.commit()
                    return definition, activation
                if current_version:
                    connection.execute(
                        """
                        UPDATE rule_versions SET status = 'superseded'
                        WHERE rule_id = ? AND rule_version = ? AND status = 'active'
                        """,
                        (rule_id, current_version),
                    )
                connection.execute(
                    """
                    UPDATE rule_versions
                    SET status = 'active',
                        activated_at = CASE WHEN status = 'active' THEN activated_at ELSE ? END,
                        activated_by = CASE WHEN status = 'active' THEN activated_by ELSE ? END
                    WHERE rule_id = ? AND rule_version = ?
                    """,
                    (now, actor, rule_id, rule_version),
                )
                if action == "activate":
                    connection.execute(
                        """
                        UPDATE rule_versions
                        SET status = 'superseded'
                        WHERE rule_id = ? AND status = 'candidate'
                          AND rule_version != ?
                        """,
                        (rule_id, rule_version),
                    )
                connection.execute(
                    """
                    UPDATE workbench_task_defs
                    SET rule_version = ?, rule_path = ?, updated_at = ?
                    WHERE node_id = ?
                    """,
                    (rule_version, target.path, now, node_id),
                )
                if action == "activate":
                    _advance_task_activation_feedback(
                        connection,
                        node_id=node_id,
                        site_key=str(definition_row["site_key"] or ""),
                        target=target,
                        feedback_id=feedback_id,
                        feedback_ids=feedback_ids,
                        now=now,
                    )
                activation = TaskRuleActivation(
                    activation_id=f"tra-{uuid.uuid4().hex[:12]}",
                    request_id=request_id,
                    node_id=node_id,
                    rule_id=rule_id,
                    action=action,
                    from_version=current_version,
                    from_sha256=current_sha256,
                    to_version=rule_version,
                    to_sha256=target.sha256,
                    reason=reason,
                    actor=actor,
                    created_at=now,
                )
                connection.execute(
                    """
                    INSERT INTO task_rule_activations (
                        activation_id, request_id, node_id, rule_id, action,
                        from_version, from_sha256, to_version, to_sha256,
                        reason, actor, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        activation.activation_id,
                        activation.request_id,
                        activation.node_id,
                        activation.rule_id,
                        activation.action,
                        activation.from_version,
                        activation.from_sha256,
                        activation.to_version,
                        activation.to_sha256,
                        activation.reason,
                        activation.actor,
                        activation.created_at,
                    ),
                )
                updated = connection.execute(
                    "SELECT * FROM workbench_task_defs WHERE node_id = ?",
                    (node_id,),
                ).fetchone()
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise RuleActivationConflictError(
                    f"task rule activation request already exists: {request_id}"
                ) from exc
            except Exception:
                connection.rollback()
                raise
        if updated is None:
            raise RuleVersionError("task rule pointer was not updated")
        return _workbench_task_def_from_row(updated), activation

    @staticmethod
    def _find_rollback_rule(
        connection: sqlite3.Connection, current: SiteRule, version: str | None,
    ) -> sqlite3.Row | None:
        return connection.execute(
            """
            SELECT r.* FROM rule_activations a
            JOIN rule_versions r ON r.rule_id = a.rule_id
                AND r.rule_version = a.from_version AND r.sha256 = a.from_sha256
            WHERE a.site_key = ? AND a.rule_id = ? AND r.rule_version != ?
              AND r.status IN ('active', 'superseded')
              AND (? IS NULL OR r.rule_version = ?)
            ORDER BY a.rowid DESC LIMIT 1
            """,
            (current.site_key, current.rule_id, current.rule_version, version, version),
        ).fetchone()

    def find_rollback_rule(
        self, current: SiteRule, version: str | None = None,
    ) -> RuleVersion | None:
        with self._connect() as connection:
            row = self._find_rollback_rule(connection, current, version)
        return _rule_version_from_row(row) if row else None

    def get_activation_by_request(
        self, request_id: str
    ) -> RuleActivation | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM rule_activations WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return _rule_activation_from_row(row) if row else None

    def activate_rule(
        self,
        *,
        site_key: str,
        rule_id: str,
        rule_version: str,
        sha256: str,
        package_sha256: str | None = None,
        expected_active_version: str | None = None,
        expected_active_sha256: str | None = None,
        feedback_id: str | None = None,
        feedback_ids: list[str] | None = None,
        request_id: str,
        reason: str | None = None,
        actor: str = "local-user",
        action: str = "activate",
    ) -> tuple[SiteRule, RuleActivation]:
        if action not in {"activate", "rollback"}:
            raise RuleVersionError(f"unsupported rule action: {action}")
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                target_row = connection.execute(
                    "SELECT * FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                    (rule_id, rule_version),
                ).fetchone()
                if target_row is None:
                    raise RuleVersionError(
                        f"unknown rule version: {rule_id}@{rule_version}"
                    )
                target = _rule_version_from_row(target_row)
                if target.sha256 != sha256:
                    raise RuleVersionError(
                        f"rule hash mismatch: {rule_id}@{rule_version}"
                    )
                if (
                    package_sha256 is not None
                    and target.package_sha256 is not None
                    and target.package_sha256 != package_sha256
                ):
                    raise RuleVersionError(
                        f"rule package hash mismatch: {rule_id}@{rule_version}"
                    )
                if action == "activate" and target.status != "candidate":
                    raise RuleVersionError(
                        f"rule {rule_id}@{rule_version} is {target.status}, "
                        "expected candidate"
                    )
                current_row = connection.execute(
                    "SELECT * FROM site_rules WHERE site_key = ?", (site_key,)
                ).fetchone()
                current = _site_rule_from_row(current_row) if current_row else None
                if expected_active_version is not None and (
                    current is None or current.rule_version != expected_active_version
                ):
                    raise RuleActivationConflictError(
                        "expected active version does not match current pointer"
                    )
                if expected_active_sha256 is not None and (
                    current is None or current.sha256 != expected_active_sha256
                ):
                    raise RuleActivationConflictError(
                        "expected active hash does not match current pointer"
                    )
                if current is not None and current.rule_id != rule_id:
                    raise RuleVersionError(
                        f"site rule_id mismatch: {current.rule_id} != {rule_id}"
                    )
                if action == "rollback":
                    if current is None or self._find_rollback_rule(connection, current, rule_version) is None:
                        raise RuleVersionError("rollback target was not used by this site")
                else:
                    if target.source_build_id and connection.execute(
                        "SELECT 1 FROM builds WHERE build_id = ? AND site_key = ?",
                        (target.source_build_id, site_key),
                    ).fetchone() is None:
                        raise RuleVersionError("candidate belongs to another site")
                    baseline_version, baseline_sha256 = _activation_baseline(
                        connection, target
                    )
                    if baseline_version and (
                        current is None or current.rule_version != baseline_version
                    ):
                        raise RuleActivationConflictError(
                            "candidate was validated against a different active version"
                        )
                    if (
                        baseline_sha256
                        and current is not None
                        and current.sha256
                        and baseline_sha256 != current.sha256
                    ):
                        raise RuleActivationConflictError(
                            "candidate was validated against a different active rule hash"
                        )
                if current is not None:
                    connection.execute(
                        """
                        UPDATE rule_versions SET status = 'superseded'
                        WHERE rule_id = ? AND rule_version = ? AND status = 'active'
                        AND NOT EXISTS (
                            SELECT 1 FROM site_rules s
                            WHERE s.rule_id = rule_versions.rule_id
                            AND s.rule_version = rule_versions.rule_version AND s.site_key != ?
                        )
                        """,
                        (current.rule_id, current.rule_version, site_key),
                    )
                connection.execute(
                    """
                    UPDATE rule_versions
                    SET status = 'active',
                        activated_at = CASE WHEN status = 'active' THEN activated_at ELSE ? END,
                        activated_by = CASE WHEN status = 'active' THEN activated_by ELSE ? END
                    WHERE rule_id = ? AND rule_version = ?
                    """,
                    (now, actor, rule_id, rule_version),
                )
                connection.execute(
                    """
                    INSERT INTO site_rules (
                        site_key, rule_id, rule_version, sha256, path,
                        retired_at, retired_by, updated_at
                    ) VALUES (?, ?, ?, ?, ?, NULL, NULL, ?)
                    ON CONFLICT(site_key) DO UPDATE SET
                        rule_id = excluded.rule_id,
                        rule_version = excluded.rule_version,
                        sha256 = excluded.sha256,
                        path = excluded.path,
                        retired_at = NULL,
                        retired_by = NULL,
                        updated_at = excluded.updated_at
                    """,
                    (site_key, rule_id, rule_version, sha256, target.path, now),
                )
                linked_feedback: list[str] = []
                if action == "activate":
                    for candidate in [
                        *(feedback_ids or []),
                        feedback_id,
                        target.source_feedback_id,
                    ]:
                        if candidate and candidate not in linked_feedback:
                            linked_feedback.append(candidate)
                for linked in linked_feedback:
                    feedback = connection.execute(
                        "SELECT * FROM quality_feedback WHERE feedback_id = ?",
                        (linked,),
                    ).fetchone()
                    if feedback is not None:
                        if feedback["site_key"] != site_key:
                            raise RuleVersionError(
                                "feedback does not belong to the activated site"
                            )
                        if feedback["status"] == "AWAITING_ACTIVATION":
                            connection.execute(
                                """
                                UPDATE quality_feedback
                                SET status = 'AWAITING_RERUN', updated_at = ?
                                WHERE feedback_id = ?
                                """,
                                (now, linked),
                            )
                activation = RuleActivation(
                    activation_id=f"act-{uuid.uuid4().hex[:12]}",
                    request_id=request_id,
                    site_key=site_key,
                    rule_id=rule_id,
                    action=action,
                    from_version=current.rule_version if current else None,
                    from_sha256=current.sha256 if current else None,
                    to_version=rule_version,
                    to_sha256=sha256,
                    reason=reason,
                    actor=actor,
                    created_at=now,
                )
                connection.execute(
                    """
                    INSERT INTO rule_activations (
                        activation_id, request_id, site_key, rule_id, action,
                        from_version, from_sha256, to_version, to_sha256,
                        reason, actor, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        activation.activation_id,
                        activation.request_id,
                        activation.site_key,
                        activation.rule_id,
                        activation.action,
                        activation.from_version,
                        activation.from_sha256,
                        activation.to_version,
                        activation.to_sha256,
                        activation.reason,
                        activation.actor,
                        activation.created_at,
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise RuleActivationConflictError(
                    "activation request already exists or rule state conflicts"
                ) from exc
            except Exception:
                connection.rollback()
                raise
        site_rule = self.get_site_rule(site_key)
        if site_rule is None:
            raise RuleVersionError("site rule pointer was not written")
        return site_rule, activation

    def retire_site_rule(
        self,
        *,
        site_key: str,
        request_id: str,
        expected_active_version: str | None = None,
        expected_active_sha256: str | None = None,
        reason: str | None = None,
        actor: str = "local-user",
    ) -> tuple[SiteRule, RuleActivation]:
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                existing_row = connection.execute(
                    "SELECT * FROM rule_activations WHERE request_id = ?",
                    (request_id,),
                ).fetchone()
                current_row = connection.execute(
                    "SELECT * FROM site_rules WHERE site_key = ?", (site_key,)
                ).fetchone()
                if current_row is None:
                    raise RuleVersionError(f"site has no active rule: {site_key}")
                current = _site_rule_from_row(current_row)
                if existing_row is not None:
                    existing = _rule_activation_from_row(existing_row)
                    if (
                        existing.site_key != site_key
                        or existing.action != "retire"
                        or existing.to_version != current.rule_version
                    ):
                        raise RuleActivationConflictError(
                            "retirement request already exists with different targets"
                        )
                    connection.commit()
                    return current, existing
                if current.retired_at is not None:
                    raise RuleVersionError(
                        f"site rule is already retired: {site_key}"
                    )
                if expected_active_version is not None and (
                    current.rule_version != expected_active_version
                ):
                    raise RuleActivationConflictError(
                        "expected active version does not match current pointer"
                    )
                if expected_active_sha256 is not None and (
                    current.sha256 != expected_active_sha256
                ):
                    raise RuleActivationConflictError(
                        "expected active hash does not match current pointer"
                    )
                connection.execute(
                    "UPDATE site_rules SET retired_at = ?, retired_by = ?, "
                    "updated_at = ? WHERE site_key = ?",
                    (now, actor, now, site_key),
                )
                connection.execute(
                    """
                    UPDATE rule_versions SET status = 'retired'
                    WHERE rule_id = ? AND rule_version = ? AND status != 'retired'
                    AND NOT EXISTS (
                        SELECT 1 FROM site_rules s
                        WHERE s.rule_id = rule_versions.rule_id
                        AND s.rule_version = rule_versions.rule_version
                        AND s.site_key != ? AND s.retired_at IS NULL
                    )
                    """,
                    (current.rule_id, current.rule_version, site_key),
                )
                activation = RuleActivation(
                    activation_id=f"act-{uuid.uuid4().hex[:12]}",
                    request_id=request_id,
                    site_key=site_key,
                    rule_id=current.rule_id,
                    action="retire",
                    from_version=current.rule_version,
                    from_sha256=current.sha256,
                    to_version=current.rule_version,
                    to_sha256=current.sha256,
                    reason=reason,
                    actor=actor,
                    created_at=now,
                )
                connection.execute(
                    """
                    INSERT INTO rule_activations (
                        activation_id, request_id, site_key, rule_id, action,
                        from_version, from_sha256, to_version, to_sha256,
                        reason, actor, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        activation.activation_id,
                        activation.request_id,
                        activation.site_key,
                        activation.rule_id,
                        activation.action,
                        activation.from_version,
                        activation.from_sha256,
                        activation.to_version,
                        activation.to_sha256,
                        activation.reason,
                        activation.actor,
                        activation.created_at,
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise RuleActivationConflictError(
                    "retirement request already exists"
                ) from exc
            except Exception:
                connection.rollback()
                raise
        updated = self.get_site_rule(site_key)
        if updated is None:
            raise RuleVersionError("site rule pointer disappeared after retirement")
        return updated, activation

    def restore_site_rule(
        self,
        *,
        site_key: str,
        request_id: str,
        expected_active_version: str | None = None,
        expected_active_sha256: str | None = None,
        reason: str | None = None,
        actor: str = "local-user",
    ) -> tuple[SiteRule, RuleActivation]:
        """Re-enable a retired site pointer without changing its rule version."""
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                existing_row = connection.execute(
                    "SELECT * FROM rule_activations WHERE request_id = ?",
                    (request_id,),
                ).fetchone()
                current_row = connection.execute(
                    "SELECT * FROM site_rules WHERE site_key = ?", (site_key,)
                ).fetchone()
                if current_row is None:
                    raise RuleVersionError(f"site has no active rule: {site_key}")
                current = _site_rule_from_row(current_row)
                if existing_row is not None:
                    existing = _rule_activation_from_row(existing_row)
                    if (
                        existing.site_key != site_key
                        or existing.action != "restore"
                        or existing.to_version != current.rule_version
                    ):
                        raise RuleActivationConflictError(
                            "restore request already exists with different targets"
                        )
                    connection.commit()
                    return current, existing
                if current.retired_at is None:
                    raise RuleVersionError(
                        f"site rule is not retired: {site_key}"
                    )
                if expected_active_version is not None and (
                    current.rule_version != expected_active_version
                ):
                    raise RuleActivationConflictError(
                        "expected active version does not match current pointer"
                    )
                if expected_active_sha256 is not None and (
                    current.sha256 != expected_active_sha256
                ):
                    raise RuleActivationConflictError(
                        "expected active hash does not match current pointer"
                    )
                connection.execute(
                    "UPDATE site_rules SET retired_at = NULL, retired_by = NULL, "
                    "updated_at = ? WHERE site_key = ?",
                    (now, site_key),
                )
                connection.execute(
                    "UPDATE rule_versions SET status = 'active' "
                    "WHERE rule_id = ? AND rule_version = ? AND status = 'retired'",
                    (current.rule_id, current.rule_version),
                )
                activation = RuleActivation(
                    activation_id=f"act-{uuid.uuid4().hex[:12]}",
                    request_id=request_id,
                    site_key=site_key,
                    rule_id=current.rule_id,
                    action="restore",
                    from_version=current.rule_version,
                    from_sha256=current.sha256,
                    to_version=current.rule_version,
                    to_sha256=current.sha256,
                    reason=reason,
                    actor=actor,
                    created_at=now,
                )
                connection.execute(
                    """
                    INSERT INTO rule_activations (
                        activation_id, request_id, site_key, rule_id, action,
                        from_version, from_sha256, to_version, to_sha256,
                        reason, actor, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        activation.activation_id,
                        activation.request_id,
                        activation.site_key,
                        activation.rule_id,
                        activation.action,
                        activation.from_version,
                        activation.from_sha256,
                        activation.to_version,
                        activation.to_sha256,
                        activation.reason,
                        activation.actor,
                        activation.created_at,
                    ),
                )
                connection.commit()
            except sqlite3.IntegrityError as exc:
                connection.rollback()
                raise RuleActivationConflictError(
                    "restore request already exists"
                ) from exc
            except Exception:
                connection.rollback()
                raise
        updated = self.get_site_rule(site_key)
        if updated is None:
            raise RuleVersionError("site rule pointer disappeared after restore")
        return updated, activation

    def reject_rule_version(
        self,
        rule_id: str,
        rule_version: str,
        *,
        reason: str | None = None,
        feedback_id: str | None = None,
        retry: bool = False,
        actor: str = "local-user",
    ) -> RuleVersion:
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                cursor = connection.execute(
                    """
                    UPDATE rule_versions SET status = 'rejected'
                    WHERE rule_id = ? AND rule_version = ? AND status = 'candidate'
                    """,
                    (rule_id, rule_version),
                )
                if cursor.rowcount != 1:
                    raise RuleVersionError(
                        f"rule {rule_id}@{rule_version} is not a candidate"
                    )
                if feedback_id:
                    feedback = connection.execute(
                        "SELECT * FROM quality_feedback WHERE feedback_id = ?",
                        (feedback_id,),
                    ).fetchone()
                    if feedback is None:
                        raise RuleVersionError(f"unknown feedback: {feedback_id}")
                    if feedback["status"] != "AWAITING_ACTIVATION":
                        raise RuleVersionError(
                            "feedback is not awaiting activation"
                        )
                    next_status = "TRIAGED" if retry else "WONTFIX"
                    connection.execute(
                        """
                        UPDATE quality_feedback
                        SET status = ?, resolution = ?, resolution_note = ?,
                            resolved_by = ?, closed_at = ?, updated_at = ?
                        WHERE feedback_id = ?
                        """,
                        (
                            next_status,
                            None if retry else "WONTFIX",
                            reason,
                            None if retry else actor,
                            None if retry else now,
                            now,
                            feedback_id,
                        ),
                    )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        updated = self.get_rule_version(rule_id, rule_version)
        if updated is None:
            raise RuleVersionError("rule version not found after reject")
        return updated

    @staticmethod
    def _rule_version_references(
        connection: sqlite3.Connection,
        rule_id: str,
        rule_version: str,
        sha256: str,
    ) -> dict[str, Any]:
        def count(sql: str, values: tuple[Any, ...]) -> int:
            return int(connection.execute(sql, values).fetchone()[0])

        tasks = count(
            "SELECT COUNT(*) FROM tasks WHERE "
            "(plan_id = ? AND plan_version = ?) OR rule_sha256 = ?",
            (rule_id, rule_version, sha256),
        )
        builds = count(
            "SELECT COUNT(*) FROM builds WHERE rule_id = ? AND "
            "(rule_version = ? OR source_rule_version = ? OR target_rule_version = ? "
            "OR source_rule_sha256 = ? OR target_rule_sha256 = ?)",
            (rule_id, rule_version, rule_version, rule_version, sha256, sha256),
        )
        builds_active = count(
            "SELECT COUNT(*) FROM builds WHERE rule_id = ? AND "
            "state NOT IN ('FINISHED', 'CANCELLED') AND "
            "(rule_version = ? OR source_rule_version = ? OR target_rule_version = ? "
            "OR source_rule_sha256 = ? OR target_rule_sha256 = ?)",
            (rule_id, rule_version, rule_version, rule_version, sha256, sha256),
        )
        feedback = count(
            "SELECT COUNT(*) FROM quality_feedback WHERE rule_id = ? AND "
            "(rule_version = ? OR rule_sha256 = ?)",
            (rule_id, rule_version, sha256),
        )
        site_rules = count(
            "SELECT COUNT(*) FROM site_rules WHERE rule_id = ? AND "
            "(rule_version = ? OR sha256 = ?)",
            (rule_id, rule_version, sha256),
        )
        workbench_defs = count(
            "SELECT COUNT(*) FROM workbench_task_defs WHERE rule_id = ? "
            "AND rule_version = ?",
            (rule_id, rule_version),
        )
        activations = count(
            "SELECT COUNT(*) FROM rule_activations WHERE rule_id = ? AND "
            "(from_version = ? OR to_version = ? OR from_sha256 = ? OR to_sha256 = ?)",
            (rule_id, rule_version, rule_version, sha256, sha256),
        )
        child_versions = count(
            "SELECT COUNT(*) FROM rule_versions WHERE rule_id = ? AND "
            "parent_version = ? AND rule_version != ?",
            (rule_id, rule_version, rule_version),
        )
        samples = {
            "tasks": [
                dict(row)
                for row in connection.execute(
                    "SELECT task_id FROM tasks WHERE "
                    "(plan_id = ? AND plan_version = ?) OR rule_sha256 = ? LIMIT 5",
                    (rule_id, rule_version, sha256),
                )
            ],
            "builds": [
                dict(row)
                for row in connection.execute(
                    "SELECT build_id, state FROM builds WHERE rule_id = ? AND "
                    "(rule_version = ? OR source_rule_version = ? OR target_rule_version = ? "
                    "OR source_rule_sha256 = ? OR target_rule_sha256 = ?) LIMIT 5",
                    (rule_id, rule_version, rule_version, rule_version, sha256, sha256),
                )
            ],
            "feedback": [
                dict(row)
                for row in connection.execute(
                    "SELECT feedback_id, status FROM quality_feedback WHERE rule_id = ? AND "
                    "(rule_version = ? OR rule_sha256 = ?) LIMIT 5",
                    (rule_id, rule_version, sha256),
                )
            ],
            "site_rules": [
                dict(row)
                for row in connection.execute(
                    "SELECT site_key FROM site_rules WHERE rule_id = ? AND "
                    "(rule_version = ? OR sha256 = ?) LIMIT 5",
                    (rule_id, rule_version, sha256),
                )
            ],
            "workbench_defs": [
                dict(row)
                for row in connection.execute(
                    "SELECT d.node_id, n.name FROM workbench_task_defs d "
                    "JOIN workbench_nodes n ON n.node_id = d.node_id "
                    "WHERE d.rule_id = ? AND d.rule_version = ? LIMIT 5",
                    (rule_id, rule_version),
                )
            ],
            "activations": [
                dict(row)
                for row in connection.execute(
                    "SELECT activation_id, action FROM rule_activations WHERE rule_id = ? AND "
                    "(from_version = ? OR to_version = ? OR from_sha256 = ? OR to_sha256 = ?) "
                    "LIMIT 5",
                    (rule_id, rule_version, rule_version, sha256, sha256),
                )
            ],
            "child_versions": [
                dict(row)
                for row in connection.execute(
                    "SELECT rule_version FROM rule_versions WHERE rule_id = ? AND "
                    "parent_version = ? AND rule_version != ? LIMIT 5",
                    (rule_id, rule_version, rule_version),
                )
            ],
        }
        return {
            "tasks": tasks,
            "builds": builds,
            "builds_active": builds_active,
            "feedback": feedback,
            "site_rules": site_rules,
            "workbench_defs": workbench_defs,
            "activations": activations,
            "child_versions": child_versions,
            "samples": samples,
        }

    def rule_version_references(
        self, rule_id: str, rule_version: str, sha256: str
    ) -> dict[str, Any]:
        with self._connect() as connection:
            return self._rule_version_references(
                connection, rule_id, rule_version, sha256
            )

    def list_rule_version_tasks(
        self, rule_id: str, rule_version: str, sha256: str
    ) -> list[Task]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM tasks WHERE "
                "(plan_id = ? AND plan_version = ?) OR rule_sha256 = ? "
                "ORDER BY created_at, task_id",
                (rule_id, rule_version, sha256),
            ).fetchall()
        return [_task_from_row(row) for row in rows]

    def list_rule_version_feedback(
        self, rule_id: str, rule_version: str, sha256: str
    ) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT feedback_id, task_id, rerun_task_id, status "
                "FROM quality_feedback WHERE rule_id = ? AND "
                "(rule_version = ? OR rule_sha256 = ?) "
                "ORDER BY created_at, feedback_id",
                (rule_id, rule_version, sha256),
            ).fetchall()
        return [dict(row) for row in rows]

    def get_rule_cleanup_by_request(self, request_id: str) -> dict[str, Any] | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM rule_cleanups WHERE request_id = ?", (request_id,)
            ).fetchone()
        return _rule_cleanup_from_row(row) if row else None

    def purge_rule_version(
        self,
        rule_id: str,
        rule_version: str,
        *,
        request_id: str,
        sha256: str,
        path: str = "",
        bytes_count: int = 0,
        references: dict[str, Any] | None = None,
        actor: str = "local-user",
        reason: str | None = None,
        disposition: str = "purge",
        trash_id: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                existing_row = connection.execute(
                    "SELECT * FROM rule_cleanups WHERE request_id = ?",
                    (request_id,),
                ).fetchone()
                if existing_row is not None:
                    existing = _rule_cleanup_from_row(existing_row)
                    if (
                        existing["rule_id"] != rule_id
                        or existing["rule_version"] != rule_version
                    ):
                        raise RuleVersionError(
                            "cleanup request already exists with different targets"
                        )
                    connection.commit()
                    return existing
                version_row = connection.execute(
                    "SELECT * FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                    (rule_id, rule_version),
                ).fetchone()
                if version_row is None:
                    raise RuleVersionError(
                        f"unknown rule version: {rule_id}@{rule_version}"
                    )
                version = _rule_version_from_row(version_row)
                if version.sha256 != sha256:
                    raise RuleVersionError("rule version hash does not match ledger")
                if version.status not in {
                    "candidate",
                    "rejected",
                    "superseded",
                    "retired",
                }:
                    raise RuleVersionError(
                        f"rule version is {version.status}; only candidate, rejected, "
                        "superseded or retired versions can be cleaned"
                    )
                current_refs = self._rule_version_references(
                    connection, rule_id, rule_version, sha256
                )
                blockers = _rule_cleanup_blockers(current_refs)
                if blockers:
                    raise RuleVersionError("; ".join(blockers))
                cleanup = {
                    "cleanup_id": f"rc-{uuid.uuid4().hex[:12]}",
                    "request_id": request_id,
                    "rule_id": rule_id,
                    "rule_version": rule_version,
                    "sha256": sha256,
                    "path": path or version.path,
                    "bytes": int(bytes_count),
                    "references": references or current_refs,
                    "actor": actor,
                    "reason": reason,
                    "file_removed": False,
                    "residual_path": None,
                    "disposition": disposition,
                    "trash_id": trash_id,
                    "created_at": now,
                }
                connection.execute(
                    """
                    INSERT INTO rule_cleanups (
                        cleanup_id, request_id, rule_id, rule_version, sha256,
                        path, bytes, references_json, actor, reason, file_removed,
                        residual_path, disposition, trash_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, ?)
                    """,
                    (
                        cleanup["cleanup_id"],
                        cleanup["request_id"],
                        cleanup["rule_id"],
                        cleanup["rule_version"],
                        cleanup["sha256"],
                        cleanup["path"],
                        cleanup["bytes"],
                        json_dumps(cleanup["references"]),
                        cleanup["actor"],
                        cleanup["reason"],
                        cleanup["disposition"],
                        cleanup["trash_id"],
                        cleanup["created_at"],
                    ),
                )
                connection.execute(
                    "DELETE FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                    (rule_id, rule_version),
                )
                connection.execute(
                    "DELETE FROM manual_trials WHERE rule_id = ?"
                    " AND published_rule_version = ?",
                    (rule_id, rule_version),
                )
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cleanup

    def purge_rule_versions(
        self,
        rule_id: str,
        versions: list[dict[str, Any]],
        *,
        request_id: str,
        disposition: str = "purge",
        actor: str = "local-user",
        reason: str | None = None,
    ) -> list[dict[str, Any]]:
        """Delete several rule versions and write per-version cleanup rows.

        The caller has already moved files into the trash when needed. This
        method re-checks every version inside one write transaction so a
        concurrent reference cannot slip between preview and deletion.
        """
        if not versions:
            raise RuleVersionError("no rule versions to clean")
        now = utc_now()
        cleanups: list[dict[str, Any]] = []
        with self._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            try:
                for item in versions:
                    rule_version = str(item.get("rule_version") or "")
                    sha256 = str(item.get("sha256") or "")
                    version_row = connection.execute(
                        "SELECT * FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                        (rule_id, rule_version),
                    ).fetchone()
                    if version_row is None:
                        raise RuleVersionError(
                            f"unknown rule version: {rule_id}@{rule_version}"
                        )
                    version = _rule_version_from_row(version_row)
                    if version.sha256 != sha256:
                        raise RuleVersionError(
                            f"规则文件哈希与账本不一致：{rule_id}@{rule_version}"
                        )
                    if version.status not in {
                        "candidate",
                        "rejected",
                        "superseded",
                        "retired",
                    }:
                        raise RuleVersionError(
                            f"规则版本 {rule_id}@{rule_version} 状态为 "
                            f"{version.status}，不能清理"
                        )
                    current_refs = self._rule_version_references(
                        connection, rule_id, rule_version, sha256
                    )
                    blockers = _rule_cleanup_blockers(current_refs)
                    if blockers:
                        raise RuleVersionError(
                            f"{rule_id}@{rule_version}：" + "；".join(blockers)
                        )
                    cleanup_request_id = f"{request_id}:v:{rule_version}"
                    existing_row = connection.execute(
                        "SELECT 1 FROM rule_cleanups WHERE request_id = ?",
                        (cleanup_request_id,),
                    ).fetchone()
                    if existing_row is not None:
                        raise RuleVersionError(
                            f"cleanup request already exists for {rule_id}@{rule_version}"
                        )
                    cleanup = {
                        "cleanup_id": f"rc-{uuid.uuid4().hex[:12]}",
                        "request_id": cleanup_request_id,
                        "rule_id": rule_id,
                        "rule_version": rule_version,
                        "sha256": sha256,
                        "path": str(item.get("path") or version.path),
                        "bytes": int(item.get("bytes") or 0),
                        "references": current_refs,
                        "actor": actor,
                        "reason": reason,
                        "file_removed": False,
                        "residual_path": None,
                        "disposition": disposition,
                        "trash_id": item.get("trash_id"),
                        "created_at": now,
                    }
                    connection.execute(
                        """
                        INSERT INTO rule_cleanups (
                            cleanup_id, request_id, rule_id, rule_version, sha256,
                            path, bytes, references_json, actor, reason, file_removed,
                            residual_path, disposition, trash_id, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?, ?, ?)
                        """,
                        (
                            cleanup["cleanup_id"],
                            cleanup["request_id"],
                            cleanup["rule_id"],
                            cleanup["rule_version"],
                            cleanup["sha256"],
                            cleanup["path"],
                            cleanup["bytes"],
                            json_dumps(cleanup["references"]),
                            cleanup["actor"],
                            cleanup["reason"],
                            cleanup["disposition"],
                            cleanup["trash_id"],
                            cleanup["created_at"],
                        ),
                    )
                    connection.execute(
                        "DELETE FROM rule_versions WHERE rule_id = ? AND rule_version = ?",
                        (rule_id, rule_version),
                    )
                    connection.execute(
                        "DELETE FROM manual_trials WHERE rule_id = ?"
                        " AND published_rule_version = ?",
                        (rule_id, rule_version),
                    )
                    cleanups.append(cleanup)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
        return cleanups

    def update_rule_cleanup_file(
        self,
        cleanup_id: str,
        *,
        file_removed: bool,
        residual_path: str | None,
    ) -> dict[str, Any]:
        with self._connect() as connection:
            connection.execute(
                "UPDATE rule_cleanups SET file_removed = ?, residual_path = ? "
                "WHERE cleanup_id = ?",
                (1 if file_removed else 0, residual_path, cleanup_id),
            )
            row = connection.execute(
                "SELECT * FROM rule_cleanups WHERE cleanup_id = ?", (cleanup_id,)
            ).fetchone()
        if row is None:
            raise RuleVersionError(f"unknown rule cleanup: {cleanup_id}")
        return _rule_cleanup_from_row(row)
