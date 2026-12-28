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

from .sampling import (
    MAX_SAMPLE_BYTES,
    MAX_SAMPLES_PER_DRAFT,
    PREVIEW_VIEWPORT_WIDTH,
    SAMPLE_ENGINES,
    SampleError,
    SelectorValidationError,
    challenge_suspected,
    check_selector,
    compute_target_fingerprint,
    delete_sample_file,
    fetch_sample_page,
    is_html_response,
    login_suspected,
    read_sample_file,
    sample_relative_path,
    sample_storage_root,
    sanitize_sample_html,
    scope_from_target,
    validate_sample_url,
    write_sample_file,
)
from .schema import (
    SCHEMA_VERSION,
    ManualSchemaError,
    SchemaIssue,
    empty_v1_document,
    load_document,
    validate_document,
)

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


class ManualPublishBlocked(ValueError):
    def __init__(self, issues: list[SchemaIssue]) -> None:
        self.issues: tuple[SchemaIssue, ...] = tuple(issues)
        super().__init__("; ".join(str(i) for i in self.issues[:5]))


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

    # -- publish -------------------------------------------------------------
    def publish_draft(self, draft_id: str, *, note: str = "") -> dict[str, Any]:
        """Create a candidate rule version from the draft (never activates it).

        Blockers are publish-level schema issues. Trial-evidence blockers
        (required field missed in the latest sample trial) arrive with T-03 and
        are merged into the same issue list then.
        """
        draft = self._require_raw_draft(draft_id)
        self._reject_legacy(draft)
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
            if existing.sha256 == digest and existing.status in {
                "candidate",
                "active",
                "superseded",
            }:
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
        final_url = str(getattr(result, "url", "") or requested_url).strip()
        try:
            final_url = validate_sample_url(final_url, scope)
        except SampleError as exc:
            exc.details.setdefault("stage", "final_url")
            raise
        status = int(getattr(result, "status", 0) or 0)
        meta = result.meta if isinstance(result.meta, dict) else {}
        content_type_header = str(meta.get("content_type") or "")
        content_type = content_type_header.split(";")[0].strip().lower()
        body = bytes(getattr(result, "body", b"") or b"")
        error_text = str(getattr(result, "error", "") or "")

        if error_text or status == 0:
            lowered_error = error_text.lower()
            if "timeout" in lowered_error or "timed out" in lowered_error:
                reason = "timeout"
            elif status == 0:
                reason = "network_error"
            else:
                reason = "fetch_error"
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "样本抓取失败",
                status_code=502,
                details={
                    "reason": reason,
                    "http_status": status,
                    "engine": engine,
                },
            )
        if challenge_suspected(result):
            raise SampleError(
                "SAMPLE_BLOCKED",
                "样本页面需要人工验证或属于挑战页",
                status_code=409,
                details={
                    "reason": "challenge",
                    "http_status": status,
                    "engine": engine,
                },
            )
        if login_suspected(result):
            raise SampleError(
                "SAMPLE_BLOCKED",
                "样本页面要求登录，无法作为公开样本",
                status_code=409,
                details={
                    "reason": "login",
                    "http_status": status,
                    "engine": engine,
                },
            )
        if status < 200 or status >= 300:
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "样本抓取失败",
                status_code=502,
                details={
                    "reason": "http_status",
                    "http_status": status,
                    "engine": engine,
                },
            )
        if not body:
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "样本抓取失败",
                status_code=502,
                details={"reason": "empty_body", "http_status": status, "engine": engine},
            )
        if len(body) > MAX_SAMPLE_BYTES:
            raise SampleError(
                "SAMPLE_TOO_LARGE",
                "样本页面超过大小上限",
                status_code=413,
                details={
                    "reason": "response_too_large",
                    "bytes": len(body),
                    "max_bytes": MAX_SAMPLE_BYTES,
                },
            )
        if not is_html_response(content_type_header, body):
            raise SampleError(
                "SAMPLE_UNSUPPORTED_TYPE",
                "样本页面不是 HTML",
                status_code=415,
                details={
                    "reason": "unsupported_content_type",
                    "content_type": content_type or "unknown",
                    "engine": engine,
                },
            )
        preview_html, title = sanitize_sample_html(body, base_url=final_url)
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
        except OSError as exc:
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


def public_draft(draft: dict[str, Any]) -> dict[str, Any]:
    """JSON-safe copy (issues tuples etc. never leak into draft payloads)."""
    return dict(draft)


def issues_payload(issues: Any) -> list[dict[str, Any]]:
    return [asdict(issue) for issue in issues]
