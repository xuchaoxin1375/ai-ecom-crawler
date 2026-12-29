"""Draft, sample and selector-check service for the manual collector (SPEC-127B T-02).

A draft binds to a task node and uses the task's existing ``task-<node_id>``
rule id. New drafts are ``manual-v1``; legacy ``manual-v0`` drafts remain
readable but cannot be updated or published. Samples are fetched once through
the existing runtime fetch engines and stored privately outside the task run
directories; selector checks evaluate a stored sample with the same manual
schema/compiler/extractor used by trials and formal runs.
"""

from __future__ import annotations

import hashlib
import logging
import os
import threading
import uuid
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ecom_crawler.runtime.models import RuleVersion, utc_now
from ecom_crawler.runtime.store import RuleVersionError, TaskStore
from ecom_crawler.workbench_run_config import resolve_workbench_run_config

from .plan import COMPILER_VERSION, compile_plan
from .sampling import (
    MAX_INLINE_STYLESHEETS,
    MAX_SAMPLES_PER_DRAFT,
    MAX_STYLESHEET_BYTES,
    MAX_STYLESHEET_TOTAL_BYTES,
    PREVIEW_VIEWPORT_WIDTH,
    SAMPLE_ENGINES,
    SAMPLE_TIMEOUT_SECONDS,
    STYLESHEET_TIMEOUT_SECONDS,
    SampleError,
    SelectorValidationError,
    check_selector,
    compute_target_fingerprint,
    delete_sample_file,
    extract_preview_title,
    extract_stylesheet_urls,
    fetch_sample_page,
    read_sample_file,
    read_sample_preview,
    sample_relative_path,
    sample_storage_root,
    sanitize_sample_html,
    scope_from_target,
    validate_fetched_page,
    validate_sample_url,
    write_sample_file,
    write_sample_preview,
)
from .schema import (
    SCHEMA_VERSION,
    ManualSchemaError,
    SchemaIssue,
    empty_v1_document,
    load_document,
    validate_document,
)
from .trials import manual_rule_schema_version, run_trial

logger = logging.getLogger(__name__)

ENABLED_SETTING_KEY = "manual_collector_enabled"


def manual_enabled(store: TaskStore) -> bool:
    return store.get_setting(ENABLED_SETTING_KEY) == "true"


class ManualNotFound(LookupError):
    pass


class ManualDraftLegacy(RuntimeError):
    def __init__(self, schema_version: str | None) -> None:
        self.schema_version = schema_version or "manual-v0"
        super().__init__(
            f"legacy manual draft ({self.schema_version}) is read-only; create a new manual-v1 draft"
        )


class ManualValidationError(ValueError):
    def __init__(self, issues: list[SchemaIssue]) -> None:
        self.issues: tuple[SchemaIssue, ...] = tuple(issues)
        super().__init__("; ".join(str(i) for i in self.issues[:5]))


class ManualRevisionConflict(RuntimeError):
    def __init__(self, current_revision: int) -> None:
        self.current_revision = current_revision
        super().__init__(f"draft revision conflict; current revision is {current_revision}")


class ManualTrialStale(RuntimeError):
    def __init__(
        self, message: str, *, details: dict[str, Any] | None = None
    ) -> None:
        self.details = dict(details or {})
        super().__init__(message)


class ManualPublishBlocked(ValueError):
    def __init__(
        self,
        issues: list[Any],
        *,
        blockers: list[Any] | None = None,
        warnings: list[Any] | None = None,
    ) -> None:
        self.issues: tuple[Any, ...] = tuple(issues)
        self.blockers: tuple[Any, ...] = tuple(
            blockers if blockers is not None else issues
        )
        self.warnings: tuple[Any, ...] = tuple(warnings or ())
        preview = "; ".join(_issue_text(issue) for issue in self.issues[:5])
        super().__init__(preview)


class ManualRulesUnavailable(RuntimeError):
    pass


class ManualDraftService:
    def __init__(
        self,
        store: TaskStore,
        rules_dir: Path | None,
        *,
        sample_root: str | Path | None = None,
        default_proxy: str | None = None,
        limiter: Any | None = None,
        max_concurrent_samples: int = 2,
    ) -> None:
        self.store = store
        self.rules_dir = Path(rules_dir).resolve() if rules_dir is not None else None
        data_root = Path(store.path).resolve().parent
        self.sample_root = (
            Path(sample_root).resolve()
            if sample_root is not None
            else sample_storage_root(data_root)
        )
        self.default_proxy = str(default_proxy or "").strip() or None
        self.limiter = limiter
        self._sample_slots = threading.BoundedSemaphore(
            max(1, int(max_concurrent_samples))
        )

    # -- binding -------------------------------------------------------------
    def _binding(self, node_id: str) -> tuple[str | None, str | None]:
        """Return (task rule_id, base version) for a node/task, or (None, None)."""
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

    def _target_context(self, node_id: str) -> dict[str, Any]:
        definition = self.store.get_workbench_task_def(node_id)
        if definition is not None:
            rate_policy = dict(resolve_workbench_run_config(self.store, definition).rate_policy)
            return {
                "node_id": node_id,
                "rule_id": definition.rule_id,
                "entry_url": definition.input_url,
                "domain": definition.domain,
                "site_key": definition.site_key,
                "country": definition.country,
                "language": definition.language,
                "market": definition.market,
                "category": definition.category,
                "proxy": definition.proxy or self.default_proxy,
                "browser_assist": bool(definition.browser_assist),
                "rate_policy": rate_policy,
            }
        task = self.store.get_task(node_id)
        if task is None:
            raise ManualNotFound(f"unknown task node: {node_id}")
        input_data = task.input if isinstance(task.input, dict) else {}
        raw_limits = task.limits if isinstance(task.limits, dict) else {}
        raw_rate = input_data.get("rate_policy") if isinstance(input_data.get("rate_policy"), dict) else {}
        rps = raw_rate.get("per_domain_rps")
        if rps is None:
            rps = raw_limits.get("per_domain_rps")
        delay_ms = raw_rate.get("delay_ms")
        if delay_ms is None:
            delay_ms = raw_limits.get("fetch_delay_ms")
        if delay_ms is None:
            delay_ms = raw_limits.get("delay_ms")
        entry_url = str(
            input_data.get("input_url")
            or input_data.get("target_entry")
            or ""
        ).strip()
        if not entry_url:
            entries = input_data.get("entry_urls") or input_data.get("seed_urls")
            if isinstance(entries, list) and entries:
                entry_url = str(entries[0] or "").strip()
        return {
            "node_id": task.task_id,
            "rule_id": task.plan_id,
            "entry_url": entry_url,
            "domain": task.domain_key,
            "site_key": task.site_key,
            "country": input_data.get("country"),
            "language": input_data.get("locale") or input_data.get("language"),
            "market": task.market or input_data.get("market"),
            "category": input_data.get("category"),
            "proxy": str(input_data.get("proxy") or self.default_proxy or "").strip() or None,
            "browser_assist": bool(input_data.get("browser_assist")),
            "rate_policy": {"per_domain_rps": rps, "delay_ms": delay_ms},
        }

    def _sample_target(
        self, node_id: str
    ) -> tuple[dict[str, Any], Any]:
        target = self._target_context(node_id)
        entry_url = str(target.get("entry_url") or "").strip()
        if not entry_url:
            raise SampleError(
                "SAMPLE_SCOPE_DENIED",
                "任务节点没有可用的入口地址",
                status_code=422,
                details={"reason": "missing_entry_url"},
            )
        scope = scope_from_target(
            entry_url=entry_url,
            domain=target.get("domain"),
            site_key=target.get("site_key"),
        )
        return target, scope

    def _safe_target(self, node_id: str) -> dict[str, Any] | None:
        try:
            return self._target_context(node_id)
        except ManualNotFound:
            return None

    # -- draft payload / legacy ---------------------------------------------
    @staticmethod
    def _is_legacy(draft: dict[str, Any]) -> bool:
        document = draft.get("document")
        return not isinstance(document, dict) or document.get("schema_version") != SCHEMA_VERSION

    @staticmethod
    def _decorate_draft(draft: dict[str, Any]) -> dict[str, Any]:
        payload = public_draft(draft)
        document = draft.get("document")
        schema_version = (
            document.get("schema_version") if isinstance(document, dict) else None
        )
        legacy = schema_version != SCHEMA_VERSION
        payload["schema_version"] = schema_version
        payload["legacy"] = legacy
        payload["read_only"] = legacy
        return payload

    def _require_raw_draft(self, draft_id: str) -> dict[str, Any]:
        draft = self.store.get_manual_draft(draft_id)
        if draft is None:
            raise ManualNotFound(f"unknown manual draft: {draft_id}")
        return draft

    @staticmethod
    def _reject_legacy(draft: dict[str, Any]) -> None:
        if ManualDraftService._is_legacy(draft):
            document = draft.get("document")
            schema_version = (
                document.get("schema_version") if isinstance(document, dict) else None
            )
            raise ManualDraftLegacy(schema_version)

    # -- drafts CRUD ----------------------------------------------------------
    def create_draft(self, node_id: str) -> dict[str, Any]:
        rule_id, base_version = self._require_binding(node_id)
        if not rule_id:
            raise ManualValidationError(
                [SchemaIssue("rule_id", "REQUIRED", "task rule_id is unavailable")]
            )
        try:
            document = load_document(empty_v1_document(rule_id=rule_id)).document
        except ManualSchemaError as exc:
            raise ManualValidationError(list(exc.issues)) from exc
        created = self.store.create_manual_draft(
            draft_id="md-" + uuid.uuid4().hex[:16],
            node_id=node_id,
            rule_id=rule_id,
            base_version=base_version,
            document=document,
        )
        return self._decorate_draft(created)

    def get_draft(self, draft_id: str) -> dict[str, Any]:
        draft = self._require_raw_draft(draft_id)
        payload = self._decorate_draft(draft)
        target = self._safe_target(draft["node_id"])
        payload["samples"] = [
            self._public_sample(sample, target=target)
            for sample in self.store.list_manual_samples(draft_id)
        ]
        latest_trial = self.store.get_latest_manual_trial(draft_id)
        if latest_trial is not None:
            trial_payload = self._trial_payload(latest_trial)
            stale_reasons = self._trial_stale_reasons(draft, latest_trial)
            trial_payload["stale"] = bool(stale_reasons)
            trial_payload["stale_reasons"] = stale_reasons
            payload["latest_trial"] = trial_payload
        else:
            payload["latest_trial"] = None
        return payload

    def list_drafts(self, node_id: str) -> list[dict[str, Any]]:
        self._require_binding(node_id)
        items: list[dict[str, Any]] = []
        for draft in self.store.list_manual_drafts(node_id):
            payload = {k: v for k, v in draft.items() if k != "document"}
            document = draft.get("document")
            schema_version = (
                document.get("schema_version") if isinstance(document, dict) else None
            )
            legacy = schema_version != SCHEMA_VERSION
            payload["schema_version"] = schema_version
            payload["legacy"] = legacy
            payload["read_only"] = legacy
            items.append(payload)
        return items

    def update_draft(
        self, draft_id: str, *, document: dict[str, Any], revision: int
    ) -> dict[str, Any]:
        draft = self._require_raw_draft(draft_id)
        self._reject_legacy(draft)
        if not isinstance(document, dict):
            raise ManualValidationError(
                [SchemaIssue("", "INVALID_VALUE", "document must be an object")]
            )
        if document.get("schema_version") != SCHEMA_VERSION:
            raise ManualValidationError(
                [
                    SchemaIssue(
                        "schema_version",
                        "INVALID_VALUE",
                        f"schema_version must be {SCHEMA_VERSION!r}",
                    )
                ]
            )
        claimed_rule_id = document.get("rule_id")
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
        try:
            normalized = load_document(document).document
        except ManualSchemaError as exc:
            raise ManualValidationError(list(exc.issues)) from exc
        normalized["rule_id"] = draft["rule_id"]
        status, payload = self.store.update_manual_draft(
            draft_id, document=normalized, expected_revision=revision
        )
        if status == "missing":
            raise ManualNotFound(f"unknown manual draft: {draft_id}")
        if status == "conflict":
            raise ManualRevisionConflict(int(payload))
        return self._decorate_draft(payload)

    def delete_draft(self, draft_id: str) -> None:
        self._require_raw_draft(draft_id)
        samples = self.store.list_manual_samples(draft_id)
        if not self.store.delete_manual_draft(draft_id):
            raise ManualNotFound(f"unknown manual draft: {draft_id}")
        for sample in samples:
            delete_sample_file(self.sample_root, str(sample.get("file_path") or ""))

    def _trial_stale_reasons(
        self, draft: dict[str, Any] | None, trial: dict[str, Any]
    ) -> list[dict[str, str]]:
        reasons: list[dict[str, str]] = []
        seen: set[str] = set()

        def add(code: str, message: str) -> None:
            if code not in seen:
                seen.add(code)
                reasons.append({"code": code, "message": message})

        if draft is None:
            add("DRAFT_MISSING", "草稿已删除")
            return reasons
        if draft.get("draft_id") != trial.get("draft_id"):
            add("DRAFT_MISMATCH", "试跑证据不属于当前草稿")
        if int(draft.get("revision") or 0) != int(trial.get("revision") or 0):
            add("REVISION_CHANGED", "草稿修订已变化，请重新试跑")
        document = draft.get("document")
        if (
            not isinstance(document, dict)
            or document.get("schema_version") != SCHEMA_VERSION
        ):
            add("DRAFT_LEGACY", "草稿不是 manual-v1")
            return reasons
        try:
            loaded = load_document(document)
        except ManualSchemaError:
            add("DOCUMENT_INVALID", "草稿文档无法解析")
            return reasons
        if loaded.sha256 != str(trial.get("document_sha256") or ""):
            add("DOCUMENT_CHANGED", "草稿文档已修改，请重新试跑")
        if str(trial.get("compiler_version") or "") != COMPILER_VERSION:
            add("COMPILER_CHANGED", "编译或提取器版本已变化")
        target = self._safe_target(str(draft.get("node_id") or ""))
        if target is None:
            add("TARGET_MISSING", "任务目标不存在")
        else:
            engine = str(
                (loaded.document.get("fetch") or {}).get("engine") or "static"
            )
            expected = compute_target_fingerprint(target, engine=engine)
            if expected != trial.get("target_fingerprint"):
                add("TARGET_CHANGED", "任务入口、站点范围、市场或出口配置已变化")
        sample = self.store.get_manual_sample(str(trial.get("sample_id") or ""))
        if sample is None or sample.get("draft_id") != draft.get("draft_id"):
            add("SAMPLE_MISSING", "试跑使用的样本已不存在")
            return reasons
        if bool(sample.get("stale")):
            add("SAMPLE_STALE", "试跑使用的样本已过期")
        if str(sample.get("sha256") or "") != str(
            trial.get("sample_sha256") or ""
        ):
            add("SAMPLE_CHANGED", "样本内容摘要已变化")
        if target is not None:
            sample_expected = compute_target_fingerprint(
                target, engine=str(sample.get("engine") or "static")
            )
            if sample_expected != sample.get("target_fingerprint"):
                add("SAMPLE_TARGET_CHANGED", "样本绑定的任务目标已变化")
        try:
            body = read_sample_file(
                self.sample_root, str(sample.get("file_path") or "")
            )
        except (FileNotFoundError, ValueError):
            add("SAMPLE_FILE_MISSING", "样本文件已过期或丢失")
        else:
            if hashlib.sha256(body).hexdigest() != str(sample.get("sha256") or ""):
                add("SAMPLE_FILE_CHANGED", "样本文件内容与记录不一致")
        return reasons

    @staticmethod
    def _dedupe_issues(issues: list[dict[str, Any]]) -> list[dict[str, Any]]:
        seen: set[tuple[Any, ...]] = set()
        result: list[dict[str, Any]] = []
        for issue in issues:
            key = (
                issue.get("path"),
                issue.get("code"),
                issue.get("page_index"),
                issue.get("row_index"),
                issue.get("field"),
                issue.get("message"),
            )
            if key in seen:
                continue
            seen.add(key)
            result.append(dict(issue))
        return result

    @staticmethod
    def _warning_summary(warnings: list[dict[str, Any]]) -> str:
        counts: dict[str, int] = {}
        messages: dict[str, str] = {}
        for issue in warnings:
            code = str(issue.get("code") or "WARNING")
            counts[code] = counts.get(code, 0) + 1
            messages.setdefault(code, str(issue.get("message") or code))
        return "; ".join(
            f"{code} x{count} ({messages.get(code, code)})"
            for code, count in counts.items()
        )

    @staticmethod
    def _trial_payload(trial: dict[str, Any]) -> dict[str, Any]:
        summary = (
            dict(trial.get("summary"))
            if isinstance(trial.get("summary"), dict)
            else {}
        )
        checks = summary.get("checks")
        if not isinstance(checks, dict):
            checks = {
                "blockers": list(summary.get("blockers") or []),
                "warnings": list(summary.get("warnings") or []),
                "passed": bool(summary.get("passed")),
                "matched": summary.get("matched", 0),
                "row_count": summary.get("row_count", 0),
            }
        payload: dict[str, Any] = {
            **summary,
            "trial_id": trial["trial_id"],
            "draft_id": trial["draft_id"],
            "node_id": trial["node_id"],
            "rule_id": trial["rule_id"],
            "revision": trial["revision"],
            "document_sha256": trial["document_sha256"],
            "compiler_version": trial["compiler_version"],
            "target_fingerprint": trial["target_fingerprint"],
            "sample_id": trial["sample_id"],
            "sample_sha256": trial["sample_sha256"],
            "engine": trial["engine"],
            "verify_advance": trial["verify_advance"],
            "passed": trial["passed"],
            "created_at": trial["created_at"],
            "published_rule_version": trial.get("published_rule_version"),
            "published_rule_sha256": trial.get("published_rule_sha256"),
            "stale": False,
            "checks": checks,
        }
        return payload

    def _trial_evidence_issues(
        self, draft: dict[str, Any], trial: dict[str, Any] | None, digest: str
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        blockers: list[dict[str, Any]] = []
        warnings: list[dict[str, Any]] = []
        if trial is None:
            blockers.append(
                _publish_issue(
                    "trial",
                    "TRIAL_REQUIRED",
                    "发布候选需要当前保存修订的可用试跑证据",
                )
            )
            return blockers, warnings
        reasons = self._trial_stale_reasons(draft, trial)
        if reasons:
            blockers.append(
                _publish_issue(
                    "trial",
                    "TRIAL_STALE",
                    "试跑证据已过期，请重新试跑并发布候选",
                    details={"reasons": reasons},
                )
            )
            return blockers, warnings
        summary = (
            trial.get("summary") if isinstance(trial.get("summary"), dict) else {}
        )
        evidence_issues = [
            dict(issue)
            for issue in (summary.get("issues") or [])
            if isinstance(issue, dict)
        ]
        for issue in evidence_issues:
            severity = issue.get("severity")
            if severity == "blocker":
                blockers.append(issue)
            elif severity == "warning":
                warnings.append(issue)
        if not summary.get("passed") and not any(
            issue.get("severity") == "blocker" for issue in evidence_issues
        ):
            blockers.append(
                _publish_issue("trial", "TRIAL_FAILED", "试跑未通过")
            )
        if int(summary.get("row_count") or 0) < 1 and not any(
            issue.get("code") == "NO_ROWS" for issue in blockers
        ):
            blockers.append(
                _publish_issue("rows", "ZERO_ROWS", "试跑没有产生任何行")
            )
        if str(trial.get("document_sha256") or "") != digest and not any(
            issue.get("code") == "TRIAL_STALE" for issue in blockers
        ):
            blockers.append(
                _publish_issue(
                    "trial",
                    "TRIAL_STALE",
                    "试跑文档摘要与当前候选不一致",
                    details={
                        "reasons": [
                            {
                                "code": "DOCUMENT_CHANGED",
                                "message": "试跑文档摘要与当前候选不一致",
                            }
                        ]
                    },
                )
            )
        advance = (
            summary.get("advance")
            if isinstance(summary.get("advance"), dict)
            else {}
        )
        if (
            advance.get("type") not in {None, "none"}
            and not advance.get("verified")
            and not any(
                str(issue.get("code") or "").startswith("ADVANCE_")
                for issue in blockers
            )
        ):
            blockers.append(
                _publish_issue("advance", "ADVANCE_FAILED", "翻页试跑未通过")
            )
        return self._dedupe_issues(blockers), self._dedupe_issues(warnings)

    # -- publish -------------------------------------------------------------
    def publish_draft(self, draft_id: str, *, note: str = "") -> dict[str, Any]:
        """Create a candidate rule version from the draft (never activates it)."""
        draft = self._require_raw_draft(draft_id)
        self._reject_legacy(draft)
        try:
            loaded = load_document(draft["document"], for_publish=True)
        except ManualSchemaError as exc:
            blockers = [_schema_publish_issue(issue) for issue in exc.issues]
            raise ManualPublishBlocked(
                blockers, blockers=blockers, warnings=[]
            ) from exc
        if self.rules_dir is None:
            raise ManualRulesUnavailable("rules directory is not configured")
        canonical = loaded.to_canonical_yaml()
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        rule_id = draft["rule_id"]

        trial = self.store.get_latest_manual_trial(draft_id)
        blockers, warnings = self._trial_evidence_issues(draft, trial, digest)
        if blockers:
            raise ManualPublishBlocked(
                [*blockers, *warnings], blockers=blockers, warnings=warnings
            )
        assert trial is not None

        existing_versions, _ = self.store.list_rule_versions(rule_id, limit=1000)
        for existing in existing_versions:
            if existing.sha256 == digest and existing.status in {
                "candidate",
                "active",
                "superseded",
            }:
                self.store.bind_manual_trial_to_rule(
                    trial["trial_id"],
                    rule_id=rule_id,
                    rule_version=existing.rule_version,
                    sha256=digest,
                )
                return {
                    "rule_version": existing.rule_version,
                    "sha256": digest,
                    "deduped": True,
                    "warnings": warnings,
                    "trial_id": trial["trial_id"],
                }

        rule_version = self._next_version_name([v.rule_version for v in existing_versions])
        self.rules_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{rule_id}-{rule_version}.yaml"
        target = self.rules_dir / filename
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_text(canonical, encoding="utf-8", newline="\n")
        os.replace(temporary, target)

        notes = note.strip()
        if warnings:
            warning_text = self._warning_summary(warnings)
            notes = f"{notes}\nwarnings: {warning_text}".strip()
        provenance = (
            f"manual draft {draft_id} revision {draft['revision']} "
            f"trial {trial['trial_id']}"
        )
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
                self.store.bind_manual_trial_to_rule(
                    trial["trial_id"],
                    rule_id=rule_id,
                    rule_version=existing.rule_version,
                    sha256=digest,
                )
                return {
                    "rule_version": existing.rule_version,
                    "sha256": digest,
                    "deduped": True,
                    "warnings": warnings,
                    "trial_id": trial["trial_id"],
                }
            raise
        self.store.bind_manual_trial_to_rule(
            trial["trial_id"],
            rule_id=rule_id,
            rule_version=created.rule_version,
            sha256=created.sha256,
        )
        return {
            "rule_version": created.rule_version,
            "sha256": created.sha256,
            "deduped": False,
            "warnings": warnings,
            "trial_id": trial["trial_id"],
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

    # -- samples -------------------------------------------------------------
    def _mark_previous_samples_stale(
        self,
        draft_id: str,
        error: SampleError,
        *,
        target: dict[str, Any] | None = None,
    ) -> None:
        latest = self.store.get_latest_manual_sample(draft_id)
        if latest is not None and not self.store.read_only:
            try:
                self.store.mark_manual_samples_stale(draft_id)
                latest["stale"] = True
            except Exception:
                logger.warning("failed to mark manual samples stale", exc_info=True)
        previous = (
            self._public_sample(latest, target=target) if latest is not None else None
        )
        error.details.setdefault("previous_sample", previous)
        if previous is not None:
            error.details.setdefault("previous_sample_id", previous["sample_id"])
            error.details.setdefault("previous_sample_stale", True)

    def _public_sample(
        self,
        sample: dict[str, Any],
        *,
        target: dict[str, Any] | None,
    ) -> dict[str, Any]:
        keys = (
            "sample_id",
            "draft_id",
            "node_id",
            "requested_url",
            "final_url",
            "status",
            "engine",
            "content_type",
            "byte_size",
            "sha256",
            "target_fingerprint",
            "fetched_at",
            "created_at",
        )
        payload = {key: sample.get(key) for key in keys}
        stale = bool(sample.get("stale"))
        if target is not None:
            try:
                expected = compute_target_fingerprint(
                    target, engine=str(sample.get("engine") or "static")
                )
            except Exception:  # noqa: BLE001 - defensive against corrupt rows
                expected = None
            if expected is not None and expected != sample.get("target_fingerprint"):
                stale = True
        payload["stale"] = stale
        return payload

    def _sample_preview_payload(
        self,
        sample: dict[str, Any],
        *,
        target: dict[str, Any] | None,
        body: bytes,
    ) -> dict[str, Any]:
        final_url = str(sample.get("final_url") or "")
        cached_html = None
        if self.sample_root is not None:
            cached_html = read_sample_preview(
                self.sample_root, str(sample.get("file_path") or "")
            )
        if cached_html is not None:
            preview_html = cached_html
            title = extract_preview_title(preview_html)
        else:
            preview_html, title = sanitize_sample_html(body, base_url=final_url)
        return {
            "sample": self._public_sample(sample, target=target),
            "preview_html": preview_html,
            "preview_title": title or "",
            "preview": {
                "base_url": final_url,
                "viewport_width": PREVIEW_VIEWPORT_WIDTH,
            },
        }

    def _fetch_inline_stylesheets(
        self,
        page: Any,
        *,
        target: dict[str, Any],
        scope: Any,
    ) -> dict[str, str]:
        """Fetch bounded same-site stylesheets through the task network.

        External stylesheets are never fetched by the user's browser. CSS is
        fetched with the task proxy, scope and rate limiter; failures are
        silently skipped and the preview still renders without that stylesheet.
        """
        urls = extract_stylesheet_urls(
            page.body, base_url=str(page.final_url or "")
        )
        styles: dict[str, str] = {}
        total_bytes = 0
        for url in urls:
            if len(styles) >= MAX_INLINE_STYLESHEETS:
                break
            try:
                validated_url = validate_sample_url(url, scope)
            except SampleError:
                continue
            if validated_url in styles:
                continue
            try:
                result = fetch_sample_page(
                    validated_url,
                    engine="static",
                    proxy=target.get("proxy"),
                    limiter=self.limiter,
                    delay_ms=self._configure_sample_rate(validated_url, target),
                    timeout_seconds=min(
                        SAMPLE_TIMEOUT_SECONDS, STYLESHEET_TIMEOUT_SECONDS
                    ),
                    store=self.store,
                    out_root=None,
                )
            except Exception:
                logger.debug("manual stylesheet fetch skipped", exc_info=True)
                continue
            if int(getattr(result, "status", 0) or 0) != 200:
                continue
            body = getattr(result, "body", b"") or b""
            if not body or len(body) > MAX_STYLESHEET_BYTES:
                continue
            if total_bytes + len(body) > MAX_STYLESHEET_TOTAL_BYTES:
                continue
            meta = getattr(result, "meta", None)
            content_type = (
                str(meta.get("content_type") or "").lower()
                if isinstance(meta, dict)
                else ""
            )
            if "html" in content_type:
                continue
            try:
                text = body.decode("utf-8")
            except UnicodeDecodeError:
                text = body.decode("latin-1", errors="replace")
            styles[validated_url] = text
            total_bytes += len(body)
        return styles

    def _configure_sample_rate(
        self, url: str, target: dict[str, Any]
    ) -> int:
        rate = target.get("rate_policy") if isinstance(target.get("rate_policy"), dict) else {}
        delay_ms = 0
        try:
            delay_ms = max(0, int(rate.get("delay_ms") or 0))
        except (TypeError, ValueError):
            delay_ms = 0
        if self.limiter is not None:
            raw_rps = rate.get("per_domain_rps")
            try:
                rps = float(raw_rps) if raw_rps is not None else None
            except (TypeError, ValueError):
                rps = None
            try:
                site = urlsplit(url).netloc.lower()
                if site:
                    self.limiter.configure(site, rps)
                for key in (target.get("domain"), target.get("site_key")):
                    text = str(key or "").strip().lower()
                    if text and text != site:
                        self.limiter.configure(text, rps)
            except Exception:
                logger.warning("failed to configure manual sample limiter", exc_info=True)
        return delay_ms

    def _require_sample_body(self, sample: dict[str, Any]) -> bytes:
        if self.sample_root is None:
            raise SampleError(
                "SAMPLE_STORAGE_FAILED",
                "样本存储目录不可用",
                status_code=500,
                details={"reason": "storage_unavailable"},
            )
        try:
            return read_sample_file(
                self.sample_root, str(sample.get("file_path") or "")
            )
        except (FileNotFoundError, ValueError):
            raise SampleError(
                "SAMPLE_EXPIRED",
                "样本文件已过期或不存在，请重新抓取样本",
                status_code=410,
                details={
                    "reason": "sample_file_missing",
                    "sample_id": sample.get("sample_id"),
                },
            ) from None

    def _persist_fetched_sample(
        self,
        draft: dict[str, Any],
        target: dict[str, Any],
        scope: Any,
        *,
        requested_url: str,
        result: Any,
        engine: str,
    ) -> dict[str, Any]:
        validated = validate_fetched_page(
            result, requested_url=requested_url, scope=scope, engine=engine
        )
        final_url = validated.final_url
        status = validated.status
        content_type = validated.content_type
        body = validated.body
        inline_styles = self._fetch_inline_stylesheets(
            validated, target=target, scope=scope
        )
        preview_html, title = sanitize_sample_html(
            body, base_url=final_url, inline_styles=inline_styles
        )
        if self.sample_root is None:
            raise SampleError(
                "SAMPLE_STORAGE_FAILED",
                "样本存储目录不可用",
                status_code=500,
                details={"reason": "storage_unavailable"},
            )
        sample_id = "ms-" + uuid.uuid4().hex[:16]
        relative_path = sample_relative_path(draft["draft_id"], sample_id)
        try:
            write_sample_file(self.sample_root, relative_path, body)
            write_sample_preview(self.sample_root, relative_path, preview_html)
        except OSError as exc:
            delete_sample_file(self.sample_root, relative_path)
            raise SampleError(
                "SAMPLE_STORAGE_FAILED",
                "样本保存失败",
                status_code=500,
                details={"reason": "storage_write_failed"},
            ) from exc
        sha256 = hashlib.sha256(body).hexdigest()
        fetched_at = utc_now()
        target_fingerprint = compute_target_fingerprint(target, engine=engine)
        try:
            sample = self.store.create_manual_sample(
                sample_id=sample_id,
                draft_id=draft["draft_id"],
                node_id=draft["node_id"],
                requested_url=requested_url,
                final_url=final_url,
                status=status,
                engine=engine,
                content_type=content_type or "text/html",
                byte_size=len(body),
                sha256=sha256,
                file_path=relative_path,
                target_fingerprint=target_fingerprint,
                fetched_at=fetched_at,
            )
        except Exception as exc:
            delete_sample_file(self.sample_root, relative_path)
            if isinstance(exc, SampleError):
                raise
            raise SampleError(
                "SAMPLE_STORAGE_FAILED",
                "样本记录保存失败",
                status_code=500,
                details={"reason": "metadata_write_failed"},
            ) from exc
        try:
            removed = self.store.prune_manual_samples(
                draft["draft_id"], keep=MAX_SAMPLES_PER_DRAFT
            )
            for old in removed:
                delete_sample_file(
                    self.sample_root, str(old.get("file_path") or "")
                )
        except Exception:
            logger.warning("manual sample retention cleanup failed", exc_info=True)
        return {
            "sample": self._public_sample(sample, target=target),
            "preview_html": preview_html,
            "preview_title": title or "",
            "preview": {
                "base_url": final_url,
                "viewport_width": PREVIEW_VIEWPORT_WIDTH,
            },
        }

    def create_sample(
        self,
        draft_id: str,
        *,
        url: str | None = None,
        engine: str | None = None,
    ) -> dict[str, Any]:
        draft = self._require_raw_draft(draft_id)
        self._reject_legacy(draft)
        document = draft["document"]
        default_engine = str(
            ((document.get("fetch") or {}).get("engine") if isinstance(document, dict) else None)
            or "static"
        ).strip().lower()
        normalized_engine = (
            str(engine).strip().lower()
            if engine is not None and str(engine).strip()
            else default_engine
        )
        if normalized_engine not in SAMPLE_ENGINES:
            raise SampleError(
                "SAMPLE_UNSUPPORTED_ENGINE",
                "不支持的样本抓取引擎",
                status_code=422,
                details={
                    "reason": "unsupported_engine",
                    "engine": normalized_engine,
                },
            )
        if not self._sample_slots.acquire(blocking=False):
            raise SampleError(
                "SAMPLE_BUSY",
                "样本抓取正忙，请稍后再试",
                status_code=429,
                details={"reason": "concurrency_limit"},
            )
        target: dict[str, Any] | None = None
        try:
            try:
                target, scope = self._sample_target(draft["node_id"])
                requested_url = (
                    str(url).strip()
                    if url is not None and str(url).strip()
                    else str(target.get("entry_url") or "").strip()
                )
                validated_url = validate_sample_url(requested_url, scope)
                delay_ms = self._configure_sample_rate(validated_url, target)
                result = fetch_sample_page(
                    validated_url,
                    engine=normalized_engine,
                    proxy=target.get("proxy"),
                    limiter=self.limiter,
                    delay_ms=delay_ms,
                    store=self.store,
                    out_root=None,
                )
                return self._persist_fetched_sample(
                    draft,
                    target,
                    scope,
                    requested_url=validated_url,
                    result=result,
                    engine=normalized_engine,
                )
            except SampleError as exc:
                self._mark_previous_samples_stale(
                    draft_id, exc, target=target
                )
                raise
            except Exception as exc:
                error = SampleError(
                    "SAMPLE_FETCH_FAILED",
                    "样本抓取失败",
                    status_code=502,
                    details={
                        "reason": "fetch_client_error",
                        "engine": normalized_engine,
                    },
                )
                self._mark_previous_samples_stale(
                    draft_id, error, target=target
                )
                raise error from exc
        finally:
            self._sample_slots.release()

    def list_samples(self, draft_id: str) -> list[dict[str, Any]]:
        draft = self._require_raw_draft(draft_id)
        target = self._safe_target(draft["node_id"])
        return [
            self._public_sample(sample, target=target)
            for sample in self.store.list_manual_samples(draft_id)
        ]

    def get_sample(self, draft_id: str, sample_id: str) -> dict[str, Any]:
        draft = self._require_raw_draft(draft_id)
        sample = self.store.get_manual_sample(sample_id)
        if sample is None or sample.get("draft_id") != draft_id:
            raise ManualNotFound(f"unknown manual sample: {sample_id}")
        target = self._safe_target(draft["node_id"])
        body = self._require_sample_body(sample)
        return self._sample_preview_payload(sample, target=target, body=body)

    def check_selector(
        self,
        draft_id: str,
        *,
        sample_id: str,
        scope: str,
        selector: Any,
        selector_type: str | None = None,
        row_selector: Any | None = None,
        attr: str | None = None,
    ) -> dict[str, Any]:
        draft = self._require_raw_draft(draft_id)
        sample = self.store.get_manual_sample(sample_id)
        if sample is None or sample.get("draft_id") != draft_id:
            raise ManualNotFound(f"unknown manual sample: {sample_id}")
        target = self._safe_target(draft["node_id"])
        body = self._require_sample_body(sample)
        normalized_selector = selector
        if selector_type == "xpath" and isinstance(selector, str):
            normalized_selector = {"xpath": selector}
        try:
            result = check_selector(
                html=body,
                url=str(sample.get("final_url") or ""),
                scope=scope,
                selector=normalized_selector,
                row_selector=row_selector,
                attr=attr,
            )
        except SelectorValidationError as exc:
            raise ManualValidationError(
                [SchemaIssue(exc.path, "INVALID_SELECTOR", exc.message)]
            ) from exc
        payload = self._public_sample(sample, target=target)
        result["selector"] = selector
        result["sample_id"] = sample_id
        result["sample_stale"] = payload["stale"]
        return result

    # -- trials --------------------------------------------------------------
    def create_trial(
        self,
        draft_id: str,
        *,
        revision: int,
        sample_id: str,
        verify_advance: bool = False,
    ) -> dict[str, Any]:
        draft = self._require_raw_draft(draft_id)
        self._reject_legacy(draft)
        if int(revision) != int(draft["revision"]):
            raise ManualTrialStale(
                "草稿修订已变化，请刷新草稿后重试",
                details={
                    "current_revision": draft["revision"],
                    "requested_revision": revision,
                },
            )
        target, scope = self._sample_target(draft["node_id"])
        sample = self.store.get_manual_sample(sample_id)
        if sample is None or sample.get("draft_id") != draft_id:
            raise ManualNotFound(f"unknown manual sample: {sample_id}")
        sample_payload = self._public_sample(sample, target=target)
        if sample_payload["stale"]:
            raise ManualTrialStale(
                "样本已过期，请重新抓取样本后再试跑",
                details={
                    "reason": "sample_stale",
                    "sample_id": sample_id,
                    "sample_stale": True,
                },
            )
        body = self._require_sample_body(sample)
        if hashlib.sha256(body).hexdigest() != str(sample.get("sha256") or ""):
            raise SampleError(
                "SAMPLE_EXPIRED",
                "样本文件已损坏，请重新抓取样本",
                status_code=410,
                details={
                    "reason": "sample_checksum_mismatch",
                    "sample_id": sample_id,
                },
            )
        try:
            loaded = load_document(draft["document"])
            plan = compile_plan(loaded)
        except ManualSchemaError as exc:
            raise ManualValidationError(list(exc.issues)) from exc

        def validate_next(url: str) -> str:
            return validate_sample_url(url, scope)

        def fetch_page(url: str, timeout_seconds: float) -> Any:
            delay_ms = self._configure_sample_rate(url, target)
            result = fetch_sample_page(
                url,
                engine=plan.fetch_engine,
                proxy=target.get("proxy"),
                limiter=self.limiter,
                delay_ms=delay_ms,
                timeout_seconds=timeout_seconds,
                store=self.store,
                out_root=None,
            )
            return validate_fetched_page(
                result,
                requested_url=url,
                scope=scope,
                engine=plan.fetch_engine,
            )

        summary = run_trial(
            plan,
            initial_html=body,
            initial_url=str(sample.get("final_url") or ""),
            fetch_page=fetch_page,
            verify_advance=bool(verify_advance),
            validate_next_url=validate_next,
        )
        summary["checks"] = {
            "blockers": list(summary.get("blockers") or []),
            "warnings": list(summary.get("warnings") or []),
            "passed": bool(summary.get("passed")),
            "matched": summary.get("matched", 0),
            "row_count": summary.get("row_count", 0),
        }
        target_fingerprint = compute_target_fingerprint(
            target, engine=plan.fetch_engine
        )
        trial = self.store.create_manual_trial(
            trial_id="mt-" + uuid.uuid4().hex[:16],
            draft_id=draft_id,
            node_id=draft["node_id"],
            rule_id=draft["rule_id"],
            revision=int(draft["revision"]),
            document_sha256=plan.document_sha256,
            compiler_version=plan.compiler_version,
            target_fingerprint=target_fingerprint,
            sample_id=sample_id,
            sample_sha256=str(sample.get("sha256") or ""),
            engine=plan.fetch_engine,
            verify_advance=bool(verify_advance),
            passed=bool(summary.get("passed")),
            summary=summary,
        )
        return self._trial_payload(trial)

    # -- manual candidate activation support ---------------------------------
    def is_manual_rule_version(self, target: RuleVersion) -> bool:
        if self.rules_dir is not None:
            path = (self.rules_dir / str(target.path)).resolve()
            if path.is_relative_to(self.rules_dir):
                try:
                    raw = path.read_bytes()
                except OSError:
                    raw = None
                if raw is not None:
                    schema = manual_rule_schema_version(raw)
                    if schema == SCHEMA_VERSION:
                        return True
                    if schema is not None:
                        return False
        return self.store.has_manual_rule_trials(
            target.rule_id, target.rule_version
        )

    def manual_activation_error(
        self, node_id: str, target: RuleVersion
    ) -> tuple[str, str] | None:
        trial = self.store.find_published_manual_trial(
            target.rule_id, target.rule_version, target.sha256
        )
        if trial is None:
            return (
                "EVIDENCE_STALE",
                "候选没有关联的试跑证据，请重新试跑并发布候选",
            )
        reasons: list[dict[str, str]] = []
        seen: set[str] = set()

        def add(code: str, message: str) -> None:
            if code not in seen:
                seen.add(code)
                reasons.append({"code": code, "message": message})

        if trial.get("node_id") != node_id:
            add("TASK_CHANGED", "试跑证据不属于当前任务节点")
        if str(trial.get("document_sha256") or "") != target.sha256:
            add("RULE_HASH_MISMATCH", "候选规则哈希与试跑证据不一致")
        draft = self.store.get_manual_draft(str(trial.get("draft_id") or ""))
        for reason in self._trial_stale_reasons(draft, trial):
            add(str(reason["code"]), str(reason["message"]))
        if draft is not None:
            if draft.get("node_id") != node_id:
                add("TASK_CHANGED", "试跑证据不属于当前任务节点")
            if draft.get("rule_id") != target.rule_id:
                add("RULE_ID_MISMATCH", "试跑证据不属于当前任务规则")
        summary = (
            trial.get("summary") if isinstance(trial.get("summary"), dict) else {}
        )
        if not trial.get("passed"):
            add("TRIAL_FAILED", "试跑未通过")
        blocker_codes = [
            str(issue.get("code") or "")
            for issue in (summary.get("issues") or [])
            if isinstance(issue, dict) and issue.get("severity") == "blocker"
        ]
        if blocker_codes:
            add("TRIAL_BLOCKED", "试跑证据存在阻断项：" + ", ".join(blocker_codes))
        advance = (
            summary.get("advance")
            if isinstance(summary.get("advance"), dict)
            else {}
        )
        if advance.get("type") not in {None, "none"} and not advance.get(
            "verified"
        ):
            add("ADVANCE_NOT_VERIFIED", "翻页试跑尚未验证通过")
        if reasons:
            return (
                "EVIDENCE_STALE",
                "试跑证据已过期或不满足激活条件："
                + "；".join(reason["message"] for reason in reasons),
            )
        return None

    def activation_check(
        self, node_id: str, target: RuleVersion
    ) -> tuple[bool, tuple[str, str] | None]:
        if not self.is_manual_rule_version(target):
            return False, None
        return True, self.manual_activation_error(node_id, target)


def _issue_text(issue: Any) -> str:
    if isinstance(issue, dict):
        path = str(issue.get("path") or "")
        code = str(issue.get("code") or "")
        message = str(issue.get("message") or "")
        return f"{path} [{code}] {message}" if path else f"[{code}] {message}"
    return str(issue)


def _publish_issue(
    path: str,
    code: str,
    message: str,
    *,
    severity: str = "blocker",
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "path": path,
        "code": code,
        "message": message,
        "severity": severity,
        "details": dict(details or {}),
    }


def _schema_publish_issue(issue: SchemaIssue) -> dict[str, Any]:
    return _publish_issue(issue.path, issue.code, issue.message, severity="blocker")


def public_draft(draft: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe copy (issues tuples etc. never leak into draft payloads)."""
    return dict(draft)


def issues_payload(issues: Any) -> list[dict[str, Any]]:
    return [dict(issue) if isinstance(issue, dict) else asdict(issue) for issue in issues]
