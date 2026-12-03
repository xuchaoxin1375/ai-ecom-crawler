from __future__ import annotations

from pathlib import Path
from typing import Any

from .models import Task
from .rule import RuleError, load_rule
from .store import TaskStore

SAMPLE_LIMIT_PER_SOURCE = 3
SAMPLE_LIMIT_TOTAL = 50


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _declared_payload(task: Task, missing: list[str]) -> dict[str, Any] | None:
    if not task.rule_path:
        missing.append("rule_snapshot")
        return None
    try:
        rule = load_rule(task.rule_path)
    except (OSError, RuleError):
        missing.append("rule_snapshot")
        return None
    notes = rule.discovery.get("notes")
    return {
        "entry_url": rule.entry_url,
        "rule_id": rule.rule_id,
        "rule_version": rule.rule_version,
        "sources": [dict(source) for source in rule.sources],
        "notes": str(notes) if isinstance(notes, str) and notes.strip() else None,
    }


def _navigation_variants(
    task: Task, store: TaskStore
) -> tuple[
    dict[str | None, dict[str, int]],
    dict[str | None, dict[str, int]],
    list[dict[str, Any]],
    list[str],
]:
    variants: dict[str | None, dict[str, int]] = {}
    aggregates: dict[str | None, dict[str, int]] = {}
    sitemaps: list[dict[str, Any]] = []
    missing: list[str] = []
    for item in store.items(task.task_id, "navigation"):
        source = item.discovered_from
        result = item.result if isinstance(item.result, dict) else {}
        source_variants = variants.setdefault(source, {})
        advance = result.get("advance")
        if isinstance(advance, dict) and advance.get("type"):
            variant = str(advance["type"])
            source_variants[variant] = source_variants.get(variant, 0) + 1
        elif result.get("sitemap_type"):
            variant = str(result["sitemap_type"])
            source_variants[variant] = source_variants.get(variant, 0) + 1
        elif isinstance(result.get("pagination"), dict):
            pagination_type = result["pagination"].get("type")
            if pagination_type and str(pagination_type) != "none":
                variant = str(pagination_type)
                source_variants[variant] = source_variants.get(variant, 0) + 1

        source_aggregates = aggregates.setdefault(source, {})
        for key in ("links", "added", "direct", "fallback", "skipped"):
            if key in result:
                source_aggregates[key] = source_aggregates.get(key, 0) + _as_int(
                    result.get(key)
                )
        if result.get("added_products"):
            source_aggregates["added"] = source_aggregates.get(
                "added", 0
            ) + _as_int(result.get("added_products"))

        if source == "sitemap":
            if (
                item.state == "DONE"
                and result.get("compressed") is None
                and "sitemap_compression" not in missing
            ):
                missing.append("sitemap_compression")
            if (
                item.state == "DONE"
                and result.get("origin") is None
                and "sitemap_origin" not in missing
            ):
                missing.append("sitemap_origin")
            sitemaps.append(
                {
                    "url": item.url,
                    "state": item.state,
                    "type": result.get("sitemap_type"),
                    "compressed": result.get("compressed"),
                    "compression": result.get("compression"),
                    "origin": result.get("origin"),
                    "content_encoding": result.get("content_encoding"),
                    "locations": result.get("locations"),
                    "children": result.get("children"),
                    "matched": result.get("matched"),
                    "product_candidates": result.get("product_candidates"),
                    "added": result.get("added"),
                    "excluded": result.get("excluded"),
                    "skipped": result.get("skipped"),
                }
            )
    return variants, aggregates, sitemaps, missing


def _declared_variants(
    declared: dict[str, Any] | None,
) -> dict[str, dict[str, int]]:
    variants: dict[str, dict[str, int]] = {}
    if not declared:
        return variants
    for source in declared.get("sources", []):
        if not isinstance(source, dict):
            continue
        source_type = str(source.get("type") or "")
        variant = ""
        advance = source.get("advance")
        if isinstance(advance, dict) and advance.get("type"):
            variant = str(advance["type"])
        pagination = source.get("pagination")
        if not variant and isinstance(pagination, dict) and pagination.get("type"):
            variant = str(pagination["type"])
        if source_type and variant and variant != "none":
            source_variants = variants.setdefault(source_type, {})
            source_variants[variant] = source_variants.get(variant, 0) + 1
    return variants


def build_discovery_payload(
    task: Task, store: TaskStore, task_dir: Path
) -> dict[str, Any]:
    """Project declared discovery plans and observed evidence for one run.

    The projection is read-only and never infers missing runtime facts.  Large
    runs are aggregated in SQLite; only navigation rows are loaded to read
    advance/sitemap variants, and samples are capped per source.
    """

    missing: list[str] = []
    declared = _declared_payload(task, missing)
    declared_variants = _declared_variants(declared)
    counts = store.discovery_counts(task.task_id)
    total_rows = sum(row["count"] for row in counts)
    evidence: dict[str, Any] = {
        "items_file": (task_dir / "items.jsonl").is_file(),
        "requests_file": (task_dir / "requests.ndjson").is_file(),
        "missing": missing,
    }

    if total_rows == 0:
        if task.details_cleared_at or "process.products" in (
            task.cleared_components or {}
        ):
            reason = "details_cleared"
            message = "工作项数据已清理，无法还原采集路径"
        elif task.state in {"DRAFT", "QUEUED"} and not task.started_at:
            reason = "not_started"
            message = "运行尚未开始"
        else:
            reason = "no_items"
            message = "运行还没有产生工作项"
        evidence["reason"] = reason
        evidence["message"] = message
        # Do not return a zero-filled observed block that looks complete.
        return {
            "task_id": task.task_id,
            "task_type": task.task_type,
            "available": False,
            "declared": declared,
            "observed": None,
            "evidence": evidence,
        }

    variants, aggregates, sitemaps, navigation_missing = _navigation_variants(
        task, store
    )
    for key in navigation_missing:
        if key not in missing:
            missing.append(key)

    sources: dict[str | None, dict[str, Any]] = {}
    totals = {
        "navigation_items": 0,
        "product_urls": 0,
        "processed": 0,
        "valid": 0,
        "excluded": 0,
        "failed": 0,
        "pending": 0,
    }
    for row in counts:
        source = row["source"]
        source_entry = sources.setdefault(
            source,
            {
                "source": source,
                "navigation_items": 0,
                "product_urls": 0,
                "states": {},
                "variants": dict(variants.get(source, {})),
            },
        )
        item_type = str(row["item_type"])
        state = str(row["state"])
        count = int(row["count"])
        if item_type == "navigation":
            source_entry["navigation_items"] += count
            totals["navigation_items"] += count
            continue
        source_entry["product_urls"] += count
        source_entry["states"][state] = source_entry["states"].get(state, 0) + count
        totals["product_urls"] += count
        if state == "DONE":
            totals["valid"] += count
            totals["processed"] += count
        elif state == "EXCLUDED":
            totals["excluded"] += count
            totals["processed"] += count
        elif state == "FAILED":
            totals["failed"] += count
            totals["processed"] += count
        elif state in {"PENDING", "IN_FLIGHT"}:
            totals["pending"] += count

    for source, source_entry in sources.items():
        source_entry.update(aggregates.get(source, {}))
        if source in declared_variants:
            source_entry["declared_variants"] = declared_variants[str(source)]
        if source == "listing":
            source_entry["pages"] = source_entry["navigation_items"]
        if not source_entry.get("variants"):
            source_entry.pop("variants", None)

    ordered_sources = sorted(
        sources.values(),
        key=lambda entry: (
            -int(entry.get("product_urls") or 0),
            -int(entry.get("navigation_items") or 0),
            str(entry.get("source") or ""),
        ),
    )

    samples: list[dict[str, Any]] = []
    for entry in ordered_sources:
        if len(samples) >= SAMPLE_LIMIT_TOTAL:
            break
        source = entry.get("source")
        for item in store.discovery_samples(
            task.task_id, source, SAMPLE_LIMIT_PER_SOURCE
        ):
            if len(samples) >= SAMPLE_LIMIT_TOTAL:
                break
            samples.append(
                {
                    "url": item.url,
                    "source": item.discovered_from,
                    "parent_url": item.parent_url,
                    "item_type": item.item_type,
                    "state": item.state,
                }
            )

    evidence["missing"] = missing
    return {
        "task_id": task.task_id,
        "task_type": task.task_type,
        "available": True,
        "declared": declared,
        "observed": {
            "sources": ordered_sources,
            "totals": totals,
            "sitemaps": sitemaps,
            "samples": samples,
        },
        "evidence": evidence,
    }
