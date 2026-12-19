"""Feedback view helpers: validation, payloads, bundles and build targets."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from ..runtime.models import BuildTarget, QualityFeedback
from ..runtime.store import TaskStore
from ..runtime.target import normalize_site
from .schemas import FeedbackRecord, FeedbackRuleRef


def _valid_http_url(value: str) -> bool:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return parsed.scheme in {"http", "https"} and bool(parsed.netloc)


def _rule_sha256(rules_dir: Path | None, rule_path: str | None) -> str | None:
    if rules_dir is None or not rule_path:
        return None
    root = rules_dir.resolve()
    path = (rules_dir / rule_path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _feedback_payload(
    feedback: QualityFeedback, *, active_repair_build_id: str | None = None
) -> FeedbackRecord:
    return FeedbackRecord(
        feedback_id=feedback.feedback_id,
        task_id=feedback.task_id,
        site_key=feedback.site_key,
        category=feedback.category,
        samples=list(feedback.samples),
        expectation=feedback.expectation,
        note=feedback.note,
        scope=feedback.scope,
        applies_to=feedback.applies_to,
        status=feedback.status,
        triage=feedback.triage,
        triage_note=feedback.triage_note,
        triage_source=feedback.triage_source,
        duplicate_of=feedback.duplicate_of,
        repair_build_id=feedback.repair_build_id,
        rerun_task_id=feedback.rerun_task_id,
        resolution=feedback.resolution,
        resolution_note=feedback.resolution_note,
        created_by=feedback.created_by,
        resolved_by=feedback.resolved_by,
        created_at=feedback.created_at,
        updated_at=feedback.updated_at,
        closed_at=feedback.closed_at,
        rule=(
            FeedbackRuleRef(
                rule_id=feedback.rule_id,
                rule_version=feedback.rule_version,
                sha256=feedback.rule_sha256,
            )
            if feedback.rule_id
            else None
        ),
        active_repair_build_id=active_repair_build_id,
    )


def _feedback_payloads(
    store: TaskStore, items: list[QualityFeedback]
) -> list[FeedbackRecord]:
    active_by_site: dict[str | None, str | None] = {}
    payloads = []
    for item in items:
        if item.site_key not in active_by_site:
            active_by_site[item.site_key] = store.find_active_repair_build(item.site_key)
        payloads.append(
            _feedback_payload(
                item,
                active_repair_build_id=active_by_site[item.site_key],
            )
        )
    return payloads


def _feedback_bundle(
    store: TaskStore, feedback_ids: list[str]
) -> dict[str, Any]:
    """Validate a merge request and return eligible records plus blockers."""
    items: list[QualityFeedback] = []
    blockers: list[dict[str, str]] = []
    seen: set[str] = set()
    reference: QualityFeedback | None = None
    for feedback_id in feedback_ids:
        if feedback_id in seen:
            continue
        seen.add(feedback_id)
        feedback = store.get_feedback(feedback_id)
        if feedback is None:
            blockers.append({"feedback_id": feedback_id, "reason": "反馈不存在"})
            continue
        if feedback.status not in {"OPEN", "TRIAGED"}:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": f"状态为 {feedback.status}，只有未启动的反馈可以合并修复",
                }
            )
            continue
        if feedback.triage not in {None, "RULE_REPAIR"}:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": f"分诊结论为 {feedback.triage}，不能进入规则修复",
                }
            )
            continue
        if feedback.category in {"ACCESS_RUNTIME", "BUSINESS_EXPECTATION"}:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": "访问运行或业务预期类反馈不走规则修复",
                }
            )
            continue
        if not feedback.site_key:
            blockers.append(
                {
                    "feedback_id": feedback_id,
                    "reason": "反馈没有站点，无法发起修复构建",
                }
            )
            continue
        if reference is None:
            reference = feedback
        else:
            if feedback.site_key != reference.site_key:
                blockers.append(
                    {
                        "feedback_id": feedback_id,
                        "reason": f"属于其他站点：{feedback.site_key}",
                    }
                )
                continue
            if (feedback.rule_id, feedback.rule_version) != (
                reference.rule_id,
                reference.rule_version,
            ):
                blockers.append(
                    {
                        "feedback_id": feedback_id,
                        "reason": "规则版本与本次合并的基准反馈不同",
                    }
                )
                continue
        items.append(feedback)
    site_key = reference.site_key if reference else None
    rule = (
        FeedbackRuleRef(
            rule_id=reference.rule_id,
            rule_version=reference.rule_version,
            sha256=reference.rule_sha256,
        )
        if reference and reference.rule_id
        else None
    )
    return {
        "can_repair": bool(items) and not blockers,
        "site_key": site_key,
        "rule": rule,
        "items": items,
        "blockers": blockers,
    }


def _feedback_target(store: TaskStore, feedback: QualityFeedback) -> BuildTarget:
    """Rebuild the build target for a feedback record from its task."""

    run = store.get_workbench_run(feedback.task_id)
    if run is not None:
        definition = store.get_workbench_task_def(run.node_id)
        if definition is not None and definition.site_key == feedback.site_key:
            node = store.get_workbench_node(definition.node_id)
            return BuildTarget.from_workbench_definition(
                definition, name=node.name if node else None
            )
    source = store.get_task(feedback.task_id)
    site_key = (feedback.site_key or "").strip()
    input_url = ""
    if source is not None:
        input_url = str(
            source.input.get("input_url")
            or source.input.get("target_entry")
            or source.input.get("sample_url")
            or ""
        ).strip()
    if not input_url and site_key:
        input_url = f"https://{site_key.removeprefix('www.')}/"
    parsed = normalize_site(input_url)
    domain = parsed.domain or (site_key or parsed.site_key or "")
    if not input_url or not site_key or not domain:
        raise ValueError("feedback has no site target")
    return BuildTarget(
        name=site_key,
        input_url=input_url,
        site_key=site_key,
        domain=domain,
        country=str(source.input.get("country") or "").strip() or None if source else None,
        language=str(source.input.get("language") or "").strip() or None if source else None,
        market=source.market if source is not None else None,
        category=str(source.input.get("category") or "").strip() or None if source else None,
        proxy=str(source.input.get("proxy") or "").strip() or None if source else None,
        note=None,
        readiness="ready",
    )
