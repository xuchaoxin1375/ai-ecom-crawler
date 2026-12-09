"""Draft storage service for the generic manual collector (SPEC-127 T-02).

A draft binds to a task node but publishes under its own server-assigned
``manual-<node hash>`` rule_id, so manual candidates never mix into the
product rule_id ledger namespace. Publish delegates version creation to
``store.create_rule_version`` unchanged.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from ecom_crawler.runtime.models import RuleVersion
from ecom_crawler.runtime.store import RuleVersionError, TaskStore

from .schema import (
    PRESETS,
    ManualSchemaError,
    SchemaIssue,
    empty_document,
    load_document,
    validate_document,
)

ENABLED_SETTING_KEY = "manual_collector_enabled"


def manual_enabled(store: TaskStore) -> bool:
    return store.get_setting(ENABLED_SETTING_KEY) == "true"


class ManualNotFound(LookupError):
    pass


class ManualValidationError(ValueError):
    def __init__(self, issues: list[SchemaIssue]) -> None:
        self.issues: tuple[SchemaIssue, ...] = tuple(issues)
        super().__init__("; ".join(str(i) for i in self.issues[:5]))


class ManualRevisionConflict(RuntimeError):
    def __init__(self, current_revision: int) -> None:
        self.current_revision = current_revision
        super().__init__(f"draft revision conflict; current revision is {current_revision}")


class ManualPublishBlocked(ValueError):
    def __init__(self, issues: list[SchemaIssue]) -> None:
        self.issues: tuple[SchemaIssue, ...] = tuple(issues)
        super().__init__("; ".join(str(i) for i in self.issues[:5]))


class ManualRulesUnavailable(RuntimeError):
    pass


def _manual_rule_id(node_id: str) -> str:
    return "manual-" + hashlib.sha256(node_id.encode("utf-8")).hexdigest()[:12]


class ManualDraftService:
    def __init__(self, store: TaskStore, rules_dir: Path | None) -> None:
        self.store = store
        self.rules_dir = Path(rules_dir).resolve() if rules_dir is not None else None

    # -- binding -------------------------------------------------------------
    def _binding(self, node_id: str) -> tuple[str | None, str | None]:
        """Return (base rule_id, base version) for a node/task, or (None, None)."""
        definition = self.store.get_workbench_task_def(node_id)
        if definition is not None:
            return definition.rule_id, definition.rule_version
        task = self.store.get_task(node_id)
        if task is not None:
            return task.plan_id, task.plan_version
        return None, None

    def _require_binding(self, node_id: str) -> tuple[str | None, str | None]:
        base_rule_id, base_version = self._binding(node_id)
        if base_rule_id is None and self.store.get_task(node_id) is None:
            raise ManualNotFound(f"unknown task node: {node_id}")
        return base_rule_id, base_version

    # -- CRUD ------------------------------------------------------------------
    def create_draft(self, node_id: str, *, preset: str = "custom") -> dict[str, Any]:
        if preset not in PRESETS:
            raise ManualValidationError(
                [SchemaIssue("preset", "INVALID_VALUE", f"preset must be one of {sorted(PRESETS)}")]
            )
        _, base_version = self._require_binding(node_id)
        rule_id = _manual_rule_id(node_id)
        document = load_document(empty_document(preset=preset, rule_id=rule_id)).document
        return self.store.create_manual_draft(
            draft_id="md-" + uuid.uuid4().hex[:16],
            node_id=node_id,
            rule_id=rule_id,
            base_version=base_version,
            document=document,
        )

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        draft = self.store.get_manual_draft(draft_id)
        if draft is None:
            raise ManualNotFound(f"unknown manual draft: {draft_id}")
        return draft

    def list_drafts(self, node_id: str) -> list[dict[str, Any]]:
        self._require_binding(node_id)
        return [
            {k: v for k, v in draft.items() if k != "document"}
            for draft in self.store.list_manual_drafts(node_id)
        ]

    def update_draft(
        self, draft_id: str, *, document: dict[str, Any], revision: int
    ) -> dict[str, Any]:
        draft = self.get_draft(draft_id)
        claimed_rule_id = document.get("rule_id") if isinstance(document, dict) else None
        if claimed_rule_id is not None and claimed_rule_id != draft["rule_id"]:
            raise ManualValidationError(
                [
                    SchemaIssue(
                        "rule_id",
                        "INVALID_VALUE",
                        "rule_id is assigned by the server and cannot be changed",
                    )
                ]
            )
        issues = validate_document(document)
        if issues:
            raise ManualValidationError(issues)
        normalized = load_document(document).document
        normalized["rule_id"] = draft["rule_id"]
        status, payload = self.store.update_manual_draft(
            draft_id, document=normalized, expected_revision=revision
        )
        if status == "missing":
            raise ManualNotFound(f"unknown manual draft: {draft_id}")
        if status == "conflict":
            raise ManualRevisionConflict(int(payload))
        return payload

    def delete_draft(self, draft_id: str) -> None:
        if not self.store.delete_manual_draft(draft_id):
            raise ManualNotFound(f"unknown manual draft: {draft_id}")

    # -- publish -----------------------------------------------------------------
    def publish_draft(self, draft_id: str, *, note: str = "") -> dict[str, Any]:
        """Create a candidate rule version from the draft (never activates it).

        Blockers are publish-level schema issues. Sample-test-based blockers
        (required field missed in the latest test) arrive with T-03 and are
        merged into the same issue list then.
        """
        draft = self.get_draft(draft_id)
        try:
            loaded = load_document(draft["document"], for_publish=True)
        except ManualSchemaError as exc:
            raise ManualPublishBlocked(list(exc.issues)) from exc
        if self.rules_dir is None:
            raise ManualRulesUnavailable("rules directory is not configured")
        canonical = loaded.to_canonical_yaml()
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        rule_id = draft["rule_id"]

        existing_versions, _ = self.store.list_rule_versions(rule_id, limit=1000)
        for existing in existing_versions:
            if existing.sha256 == digest and existing.status in {"candidate", "active", "superseded"}:
                return {
                    "rule_version": existing.rule_version,
                    "sha256": digest,
                    "deduped": True,
                    "warnings": [],
                }

        rule_version = self._next_version_name([v.rule_version for v in existing_versions])
        self.rules_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{rule_id}-{rule_version}.yaml"
        target = self.rules_dir / filename
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(canonical, encoding="utf-8")
        os.replace(temporary, target)

        notes = note.strip()
        provenance = f"manual draft {draft_id}"
        if draft.get("base_version"):
            provenance += f" forked from {draft['base_version']}"
        notes = f"{notes}\n{provenance}".strip() if notes else provenance
        try:
            created = self.store.create_rule_version(
                RuleVersion(
                    rule_id=rule_id,
                    rule_version=rule_version,
                    sha256=digest,
                    package_sha256=digest,
                    path=filename,
                    status="candidate",
                    parent_version=None,
                    source_build_id=None,
                    notes=notes,
                )
            )
        except RuleVersionError:
            existing = self.store.get_rule_version(rule_id, rule_version)
            if existing is not None and existing.sha256 == digest:
                return {
                    "rule_version": existing.rule_version,
                    "sha256": digest,
                    "deduped": True,
                    "warnings": [],
                }
            raise
        return {
            "rule_version": created.rule_version,
            "sha256": created.sha256,
            "deduped": False,
            "warnings": [],
        }

    @staticmethod
    def _next_version_name(existing_names: list[str]) -> str:
        prefix = datetime.now().strftime("%Y.%m.%d")
        highest = 0
        for name in existing_names:
            head, _, tail = name.rpartition("-")
            if head == prefix and tail.isdigit():
                highest = max(highest, int(tail))
        return f"{prefix}-{highest + 1}"


def public_draft(draft: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe copy (issues tuples etc. never leak into draft payloads)."""
    return dict(draft)


def issues_payload(issues: Any) -> list[dict[str, Any]]:
    return [asdict(issue) for issue in issues]
