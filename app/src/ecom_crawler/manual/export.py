"""Manual record snapshot, CSV/JSON rendering and result summaries (SPEC-127B T-04).

The formal ``manual`` run locks the compiled output columns in ``task.output``
when it starts.  Exports and the task data view render persisted ledger rows
through that snapshot instead of re-reading the rule file, so later rule edits
cannot change the columns of an existing run.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from ecom_crawler.executor.normalize import csv_safe

from .plan import ManualPlan

MANUAL_COUNT_KEYS = ("records", "pages", "matched", "duplicates", "conflicts")


def output_snapshot(plan: ManualPlan) -> dict[str, Any]:
    """Return the immutable output-column snapshot locked by a manual task."""
    return {
        "columns": list(plan.columns),
        "fields": [
            {
                "key": field.key,
                "label": field.label,
                "type": field.type,
                "required": field.required,
                "output": field.output,
            }
            for field in plan.fields
        ],
        "key_fields": list(plan.key_fields),
        "output_format": plan.output_format,
        "document_sha256": plan.document_sha256,
        "compiler_version": plan.compiler_version,
    }


def manual_snapshot(task: Any) -> dict[str, Any]:
    """Return the locked snapshot for a task, or an empty fallback."""
    output = getattr(task, "output", None)
    if isinstance(output, Mapping):
        snapshot = output.get("manual")
        if isinstance(snapshot, Mapping):
            return dict(snapshot)
    return {}


def snapshot_fields(snapshot: Mapping[str, Any]) -> list[dict[str, Any]]:
    fields = snapshot.get("fields")
    if isinstance(fields, list):
        return [dict(item) for item in fields if isinstance(item, Mapping)]
    return []


def snapshot_columns(snapshot: Mapping[str, Any]) -> list[str]:
    columns = snapshot.get("columns")
    if isinstance(columns, list):
        return [str(item) for item in columns]
    return [str(item.get("output") or "") for item in snapshot_fields(snapshot)]


def _record_values(record: Any) -> dict[str, Any]:
    if isinstance(record, Mapping):
        values = record.get("values")
        if isinstance(values, Mapping):
            return dict(values)
        return dict(record)
    return dict(record or {})


def output_row(
    snapshot: Mapping[str, Any], record: Any
) -> dict[str, Any]:
    """Map one stored record's field-key values to output column names."""
    values = _record_values(record)
    fields = snapshot_fields(snapshot)
    if fields:
        return {
            str(field.get("output") or field.get("key") or ""): values.get(
                str(field.get("key") or "")
            )
            for field in fields
        }
    return {str(key): value for key, value in values.items()}


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return csv_safe(str(value))


def render_manual_csv(
    snapshot: Mapping[str, Any], records: Iterable[Any]
) -> str:
    fields = snapshot_fields(snapshot)
    columns = [str(field.get("output") or field.get("key") or "") for field in fields]
    if not columns:
        columns = snapshot_columns(snapshot)
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(columns)
    for record in records:
        values = _record_values(record)
        if fields:
            writer.writerow(
                [_csv_cell(values.get(str(field.get("key") or ""))) for field in fields]
            )
        else:
            writer.writerow([_csv_cell(values.get(column)) for column in columns])
    return buffer.getvalue()


def render_manual_json(
    snapshot: Mapping[str, Any], records: Iterable[Any]
) -> str:
    payload = [output_row(snapshot, record) for record in records]
    for row in payload:
        for key, value in list(row.items()):
            if value is None:
                row[key] = None
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def count_issue_code(issues: Any, code: str) -> bool:
    if not isinstance(issues, list):
        return False
    for issue in issues:
        if isinstance(issue, Mapping) and str(issue.get("code") or "") == code:
            return True
    return False


def manual_counts(
    records: list[dict[str, Any]],
    *,
    pages: int = 0,
    matched: int = 0,
    duplicates: int = 0,
) -> dict[str, int]:
    return {
        "records": len(records),
        "pages": max(0, int(pages)),
        "matched": max(0, int(matched)),
        "duplicates": max(0, int(duplicates)),
        "conflicts": sum(
            1 for record in records if count_issue_code(record.get("issues"), "KEY_CONFLICT")
        ),
    }


def counts_from_counters(
    counters: Mapping[str, Any] | None,
) -> dict[str, int]:
    data = counters if isinstance(counters, Mapping) else {}
    return {
        key: max(0, int(data.get(key) or 0)) for key in MANUAL_COUNT_KEYS
    }


def build_manual_result(
    task: Any,
    *,
    state: str,
    outcome: str,
    stop_reason: str,
    stop_detail: str,
    stop_detail_code: str | None,
    finished_at: str,
    counts: Mapping[str, Any],
    snapshot: Mapping[str, Any],
    recovery: Mapping[str, Any] | None = None,
    stop_evidence: Mapping[str, Any] | None = None,
    runtime: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    partial_scope = outcome in {"PARTIAL", "CANCELLED"} or state == "CANCELLED"
    market = getattr(task, "market", None)
    input_data = getattr(task, "input", None)
    locale = (
        input_data.get("locale")
        if isinstance(input_data, Mapping)
        else None
    )
    return {
        "task_id": str(getattr(task, "task_id", "")),
        "task_type": "manual",
        "plan_id": str(getattr(task, "plan_id", "")),
        "plan_version": str(getattr(task, "plan_version", "")),
        "market": market,
        "locale": locale,
        "state": state,
        "outcome": outcome,
        "stop_reason": stop_reason,
        "stop_detail": stop_detail,
        "stop_detail_code": stop_detail_code,
        "stop_evidence": dict(stop_evidence or {}) or None,
        "partial_scope": partial_scope,
        "started_at": getattr(task, "started_at", None),
        "finished_at": finished_at,
        "counts": {key: int(value) for key, value in counts.items()},
        "columns": snapshot_columns(snapshot),
        "fields": snapshot_fields(snapshot),
        "key_fields": list(snapshot.get("key_fields") or []),
        "output_format": str(snapshot.get("output_format") or "csv"),
        "compiler_version": snapshot.get("compiler_version"),
        "document_sha256": snapshot.get("document_sha256"),
        "recovery": dict(recovery or {}),
        "coverage": {"status": "UNKNOWN"},
        "business_acceptance": {
            "status": "NOT_REVIEWED",
            "accepted_by": None,
            "accepted_at": None,
        },
        "quality_exceptions": [],
        "runtime": dict(runtime)
        if isinstance(runtime, Mapping)
        else {
            "executor": "manual-v1",
            "llm_calls": 0,
            "raw_pages_retained": False,
        },
    }


def write_manual_outputs(
    out_dir: Path,
    snapshot: Mapping[str, Any],
    records: Iterable[Any],
    result_payload: Mapping[str, Any],
    *,
    write_text: Any,
    write_json: Any,
) -> None:
    """Write the manual run deliverables through atomic helpers."""
    record_list = list(records)
    out_dir.mkdir(parents=True, exist_ok=True)
    write_text(out_dir / "records.csv", render_manual_csv(snapshot, record_list))
    write_text(out_dir / "records.json", render_manual_json(snapshot, record_list))
    write_json(out_dir / "task-result.json", dict(result_payload))


__all__ = [
    "MANUAL_COUNT_KEYS",
    "build_manual_result",
    "count_issue_code",
    "counts_from_counters",
    "manual_counts",
    "manual_snapshot",
    "output_row",
    "output_snapshot",
    "render_manual_csv",
    "render_manual_json",
    "snapshot_columns",
    "snapshot_fields",
    "write_manual_outputs",
]
