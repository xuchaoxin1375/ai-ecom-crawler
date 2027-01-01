"""Task endpoints: listing, creation, inspection, control, events and export."""

import asyncio
import io
import json
import logging
import time
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse

from ..bridge import normalize_quality_exception_statuses
from ..collection_policy import default_rate_overrides, load_collection_policy
from ..execution import build_task, new_web_task_id
from ..image_proxy import (
    ImageProxyError,
    ImageProxyUrlError,
    fetch_image_with_attempts,
    image_proxy_attempts,
    load_image_proxy,
)
from ..manual.export import (
    manual_snapshot,
    output_row,
    render_manual_csv,
    render_manual_json,
    snapshot_columns,
)
from ..model import ContractError
from ..page_preview import (
    PagePreviewError,
    PagePreviewTooLargeError,
    PagePreviewTypeError,
    PagePreviewUrlError,
    archive_payload,
    fetch_page_with_attempts,
    frame_block_reason,
    load_archived_page,
    preview_timestamp,
    read_archive_meta,
    resolve_archive_root,
    sanitize_page_html,
    validate_page_url,
)
from ..proxy.models import ProxyError
from ..rate_policy import load_policies, normalize_domain
from ..rule_trial import inspect_rule_html, validate_rule_sample_url
from ..runtime.analysis import (
    analysis_etag,
    analysis_fingerprint,
    build_analysis_cached,
)
from ..runtime.discovery import build_discovery_payload
from ..runtime.models import Task, utc_now
from ..runtime.request_log import (
    MAX_FILTER_BYTES,
    RequestFilterError,
    enrich_event_items,
    parse_request_filters,
    read_request_page,
    request_log_etag,
    request_log_fingerprint,
)
from ..runtime.rule import RuleError, load_rule
from ..runtime.store import (
    RequestConflictError,
    TaskNotFoundError,
    TaskStore,
    TaskTransitionError,
)
from .schemas import BulkTaskControlRequest, CreateTaskRequest, TaskRuleTestRequest
from .task_views import (
    _compact_csv_match,
    _compact_item_match,
    _counts,
    _csv_facets,
    _current_task_result,
    _directory_open_supported,
    _event_log_page,
    _is_loopback_client,
    _item_lookup_keys,
    _item_payload,
    _item_url_values,
    _lookup_url_keys,
    _lookup_url_variants,
    _missing_flags,
    _open_directory_in_file_manager,
    _parse_missing_filters,
    _product_row_index,
    _read_jsonl_records,
    _read_task_products,
    _render_products_csv,
    _retired_site_rule,
    _row_search_haystack,
    _rule_entries,
    _safe_artifact_name,
    _safe_filename,
    _search_text,
    _sort_csv_rows,
    _sse,
    _summary,
    _task_output_dir,
    _task_sort_value,
    _task_workbench_context,
    _url_lookup_status,
    _utc_datetime,
)

logger = logging.getLogger(__name__)

CSV_SORT_FIELDS = frozenset({"source", "name", "price_amount", "brand", "category"})

EXPORT_FILES = (
    "products.csv",
    "task-result.json",
    "records.jsonl",
    "diagnostics/excluded.jsonl",
    "diagnostics/failed.jsonl",
)


def _error(
    code: str,
    message: str,
    status_code: int,
    details: dict[str, Any] | None = None,
) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message, "details": details or {}},
    )


def _task_export_files(root: Path, task_id: str) -> list[tuple[str, Path]]:
    run_dir = (root / task_id).resolve()
    files = []
    for name in EXPORT_FILES:
        path = (run_dir / name).resolve()
        if path.is_relative_to(run_dir) and path.is_file():
            files.append((name, path))
    return files


def _manual_csv_preview(
    store: TaskStore,
    task: Task,
    *,
    q: str | None,
    sort: str | None,
    order: str,
    limit: int,
    offset: int,
) -> dict[str, Any]:
    snapshot = manual_snapshot(task)
    columns = snapshot_columns(snapshot)
    rows: list[dict[str, Any]] = []
    if not task.results_cleared_at and snapshot:
        for record in store.list_manual_records(task.task_id):
            mapped = output_row(snapshot, record)
            rows.append(
                {
                    column: ("" if mapped.get(column) is None else mapped.get(column))
                    for column in columns
                }
            )
    needle = _search_text((q or "").strip())
    filtered = rows
    if needle:
        filtered = [
            row
            for row in rows
            if needle
            in _search_text(" \n ".join(str(row.get(column) or "") for column in columns))
        ]
    if sort and sort in columns:
        def sort_key(row: dict[str, Any]) -> tuple[bool, str]:
            value = row.get(sort)
            text = "" if value is None else str(value)
            return (text == "", _search_text(text))

        filtered = sorted(
            filtered,
            key=sort_key,
            reverse=order == "desc",
        )
    return {
        "task_id": task.task_id,
        "state": task.state,
        "live": task.state not in {"FINISHED", "CANCELLED"},
        "columns": columns,
        "rows": filtered[offset : offset + limit],
        "total": len(rows),
        "matched_total": len(filtered),
        "source": None if task.results_cleared_at else "manual_records",
        "facets": {
            "missing_image": 0,
            "missing_price": 0,
            "missing_description": 0,
        },
    }


def _manual_download_response(
    store: TaskStore,
    task: Task,
    kind: str,
) -> Response:
    if kind == "jsonl":
        raise _error(
            "DATA_NOT_AVAILABLE",
            "通用采集结果不提供 JSONL 原始数据；请使用 CSV 或 JSON 导出",
            409,
        )
    snapshot = manual_snapshot(task)
    if not snapshot or not snapshot_columns(snapshot):
        raise _error("DATA_NOT_AVAILABLE", "通用采集运行没有输出列快照", 409)
    records = store.list_manual_records(task.task_id)
    if kind == "json":
        content = render_manual_json(snapshot, records)
        media_type = "application/json"
        filename = _safe_artifact_name(task, "records", ".json")
    else:
        content = render_manual_csv(snapshot, records)
        media_type = "text/csv"
        filename = _safe_artifact_name(task, "records", ".csv")
    return Response(
        content=content.encode("utf-8"),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Cache-Control": "no-store",
        },
    )


def task_export_response(
    store: TaskStore,
    root: Path,
    task: Task,
    partial: bool,
    extra: dict[str, Any] | None = None,
) -> Response:
    task_id = task.task_id
    if task.output.get("recovery_export_pending"):
        raise _error("EXPORT_NOT_READY", "正在恢复已采数据，恢复完成后可导出", 409)
    if task.state not in {"FINISHED", "CANCELLED"} and not partial:
        raise _error("EXPORT_NOT_READY", "task is not finished; use partial=true", 409)
    run_dir = (root / task_id).resolve()
    if not run_dir.is_dir():
        raise _error("NOT_FOUND", f"no output directory for task: {task_id}", 404)
    buffer = io.BytesIO()
    written = 0
    summary = _summary(store, task, root)
    validity = summary["result_validity"]
    reason = summary["result_validity_reason"]
    rule_stale = (summary.get("rule") or {}).get("stale")
    warning_type: str | None = None
    warning: str | None = None
    if validity == "CURRENT":
        pass
    elif validity == "PARTIAL" and rule_stale is not True:
        warning_type = "PARTIAL_DATA"
        reason = "运行部分完成，结果包含部分失败或未完成项"
        warning = (
            f"结果有效性为 PARTIAL（部分数据）：{reason}；"
            "此包按部分结果导出，仅包含本次运行已采集的数据。"
        )
    else:
        warning_type = "HISTORICAL_REFERENCE"
        warning = (
            f"结果有效性为 {validity}：{reason}；"
            "此包仅用于历史对照，不代表站点当前生效规则下的结果。"
        )
    snapshot = manual_snapshot(task) if task.task_type == "manual" else {}
    if task.task_type == "manual":
        if validity == "CURRENT":
            pass
        elif validity in {"PARTIAL", "CANCELLED"}:
            warning_type = "PARTIAL_DATA"
            detail = str(summary.get("stop_detail") or "")
            if validity == "CANCELLED":
                reason = (
                    "运行已取消，仅包含已提交的部分记录；"
                    f"停止原因：{task.stop_reason or 'USER_CANCELLED'}"
                )
            else:
                reason = (
                    f"运行部分完成（{task.stop_reason or 'PARTIAL'}）："
                    f"{detail or summary['result_validity_reason']}"
                )
            warning = f"结果有效性为 {validity}（部分数据）：{reason}；此包仅包含部分记录。"
    export_payload: dict[str, Any] = {
        "exported_at": utc_now(),
        "task_id": task.task_id,
        "site_key": task.site_key,
        "rule_id": task.plan_id,
        "rule_version": task.plan_version,
        "rule_sha256": task.rule_sha256,
        "result_validity": validity,
        "result_validity_reason": reason,
        "warning_type": warning_type,
        "warning": warning,
    }
    if task.task_type == "manual":
        export_payload.update(
            {
                "task_type": "manual",
                "outcome": task.outcome,
                "stop_reason": task.stop_reason,
                "stop_detail": summary.get("stop_detail"),
                "partial_scope": (
                    validity in {"PARTIAL", "CANCELLED", "PURGED"}
                    or task.state not in {"FINISHED", "CANCELLED"}
                ),
                "columns": snapshot_columns(snapshot),
            }
        )
    if extra:
        export_payload.update(extra)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in _task_export_files(root, task_id):
            if name == "task-result.json":
                try:
                    payload = json.loads(path.read_text(encoding="utf-8-sig"))
                except (OSError, json.JSONDecodeError):
                    archive.write(path, arcname=name)
                else:
                    payload = normalize_quality_exception_statuses(payload)
                    archive.writestr(
                        name,
                        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    )
            else:
                archive.write(path, arcname=name)
            written += 1
        if (
            task.task_type == "manual"
            and snapshot
            and not task.results_cleared_at
        ):
            records = store.list_manual_records(task.task_id)
            archive.writestr("records.csv", render_manual_csv(snapshot, records))
            archive.writestr("records.json", render_manual_json(snapshot, records))
            written += 2
        archive.writestr(
            "export.json",
            json.dumps(export_payload, ensure_ascii=False, indent=2),
        )
    if written == 0:
        raise _error("NOT_FOUND", "no exportable files", 404)
    headers = {"Content-Disposition": f'attachment; filename="{_safe_filename(task)}"'}
    return Response(
        content=buffer.getvalue(),
        media_type="application/zip",
        headers=headers,
    )

def register_task_routes(
    app: FastAPI,
    *,
    proxy: str | None,
    control: Callable[[str, str], dict[str, Any]],
    require_task: Callable[[str], Task],
    _proxy_gate_error: Callable[[str | None], ProxyError | None],
) -> None:
    store = app.state.store
    root = app.state.out_root
    rules = app.state.rules_dir

    @app.get("/api/rules")
    def list_rules() -> dict[str, Any]:
        return {
            "configured": rules is not None and rules.is_dir(),
            "items": _rule_entries(rules),
        }

    @app.get("/api/tasks")
    def list_tasks(
        state: Annotated[list[str] | None, Query()] = None,
        task_type: Annotated[str | None, Query()] = None,
        site_key: Annotated[str | None, Query(max_length=200)] = None,
        q: Annotated[str | None, Query(max_length=200)] = None,
        include_archived: Annotated[bool, Query()] = False,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        sort: Annotated[str | None, Query(max_length=40)] = None,
        order: Annotated[str, Query(pattern="^(asc|desc)$")] = "asc",
    ) -> dict[str, Any]:
        tasks = store.list_tasks(set(state) if state else None)
        tasks = [
            task
            for task in tasks
            if include_archived or task.archived_at is None
        ]
        if task_type:
            tasks = [task for task in tasks if task.task_type == task_type]
        if site_key:
            tasks = [
                task
                for task in tasks
                if (task.site_key or task.plan_id) == site_key
            ]
        if q:
            needle = q.strip().casefold()
            if needle:
                tasks = [
                    task
                    for task in tasks
                    if needle
                    in " ".join(
                        filter(
                            None,
                            [
                                task.task_id,
                                task.site_key,
                                task.plan_id,
                            ],
                        )
                    ).casefold()
                ]
        total = len(tasks)
        sort_keys = {"task", "state", "results", "coverage", "quality", "updated"}
        if sort in sort_keys:
            # Sorting by a computed field needs the summary for every task in
            # the filtered set; the task list is a local, bounded workspace.
            items = [_summary(store, task, root) for task in tasks]
            items.sort(
                key=lambda item: _task_sort_value(item, sort),
                reverse=order == "desc",
            )
            return {"total": total, "items": items[offset : offset + limit]}
        return {
            "total": total,
            "items": [_summary(store, task, root) for task in tasks[offset : offset + limit]],
        }

    @app.post("/api/tasks", status_code=201)
    def create_task(payload: CreateTaskRequest) -> JSONResponse:
        if rules is None or not rules.is_dir():
            raise _error("RULES_NOT_CONFIGURED", "serve --rules-dir is not set", 400)
        entries = _rule_entries(rules)
        matches = [
            entry
            for entry in entries
            if entry.get("rule_id") == payload.rule_id
            and entry.get("rule_version") == payload.rule_version
        ]
        if not matches:
            raise _error("NOT_FOUND", "rule package not found", 404)
        if len(matches) != 1 or not matches[0]["valid"]:
            raise _error("INVALID_RULE", "rule package is invalid or duplicated", 400)
        entry = matches[0]
        if payload.task_type not in entry["task_types"]:
            raise _error(
                "INVALID_TASK_TYPE",
                f"rule does not support {payload.task_type}",
                400,
            )
        try:
            rule = load_rule(rules / str(entry["path"]))
            collection_policy = load_collection_policy(store)
            rate_policy = {
                **default_rate_overrides(collection_policy),
                **load_policies(store).get(
                    normalize_domain(rule.entry_url),
                    {},
                ),
            }
            task = build_task(
                rule_path=rules / str(entry["path"]),
                task_id=new_web_task_id(rule.entry_url),
                task_type=payload.task_type,
                max_urls=payload.limits.max_urls,
                max_products=payload.limits.max_products,
                max_seconds=payload.limits.max_seconds,
                max_attempts=(
                    rate_policy["max_attempts"]
                    if rate_policy.get("max_attempts") is not None
                    else payload.limits.max_attempts
                ),
                proxy=payload.proxy,
                concurrency=rate_policy.get("concurrency"),
                delay_ms=rate_policy.get("delay_ms"),
                retry_backoff_ms=rate_policy.get("backoff_ms"),
                rate_policy=rate_policy,
            )
        except (RuleError, ContractError) as exc:
            raise _error("INVALID_RULE", str(exc), 400) from exc
        retired = _retired_site_rule(
            store, site_key=task.site_key, rule_id=task.plan_id
        )
        if retired is not None:
            raise _error(
                "SITE_RULE_RETIRED",
                f"站点规则已停用：{retired.rule_id}@{retired.rule_version}",
                409,
            )
        request_json = json.dumps(
            payload.model_dump(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        try:
            task, created = store.create_task_idempotent(
                task,
                payload.request_id,
                request_json,
            )
        except RequestConflictError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        except ValueError as exc:
            raise _error("CONFLICT", str(exc), 409) from exc
        return JSONResponse(
            status_code=201 if created else 200,
            content={"created": created, "task": _summary(store, task, root)},
        )

    @app.get("/api/tasks/{task_id}")
    def get_task(task_id: str) -> dict[str, Any]:
        task = require_task(task_id)
        payload = _summary(store, task, root)
        payload["workbench"] = _task_workbench_context(store, task)
        return payload

    @app.get("/api/tasks/{task_id}/analysis")
    def get_task_analysis(
        task_id: str,
        request: Request,
        window_seconds: Annotated[int | None, Query(ge=60, le=30 * 24 * 3600)] = None,
        bucket_seconds: Annotated[int | None, Query(ge=60, le=3600)] = None,
        start: Annotated[datetime | None, Query()] = None,
        end: Annotated[datetime | None, Query()] = None,
    ) -> Response:
        task = require_task(task_id)
        start = _utc_datetime(start)
        end = _utc_datetime(end)
        if start is not None and end is not None and start >= end:
            raise _error("INVALID_RANGE", "analysis start must be before end", 400)
        if start is not None or end is not None:
            window_seconds = None
        result = _current_task_result(task, root)
        counts = _counts(store, task, result)
        task_dir = root / task.task_id
        fingerprint = analysis_fingerprint(
            task,
            task_dir,
            counts=counts,
            window_seconds=window_seconds,
            bucket_seconds=bucket_seconds,
            start=start,
            end=end,
        )
        etag = analysis_etag(fingerprint)
        terminal = task.state in {"FINISHED", "CANCELLED"}
        headers = {
            "ETag": etag,
            "Cache-Control": "private, max-age=15" if terminal else "no-store",
        }
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        payload = build_analysis_cached(
            task,
            task_dir,
            counts=counts,
            result=result,
            window_seconds=window_seconds,
            bucket_seconds=bucket_seconds,
            start=start,
            end=end,
        )
        return JSONResponse(content=payload, headers=headers)

    @app.get("/api/tasks/{task_id}/discovery")
    def get_task_discovery(task_id: str) -> dict[str, Any]:
        task = require_task(task_id)
        return build_discovery_payload(task, store, root / task.task_id)

    @app.get("/api/tasks/{task_id}/requests")
    def list_task_requests(
        task_id: str,
        request: Request,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        level: Annotated[str, Query(pattern="^(all|errors|retry|429)$")] = "all",
        q: Annotated[str | None, Query(max_length=2048)] = None,
        filter: Annotated[str | None, Query(max_length=MAX_FILTER_BYTES)] = None,
        match: Annotated[str, Query(pattern="^(all|any)$")] = "all",
        order: Annotated[str, Query(pattern="^(desc|asc)$")] = "desc",
    ) -> Response:
        task = require_task(task_id)
        try:
            filters = parse_request_filters(filter)
        except RequestFilterError as exc:
            raise _error("INVALID_FILTER", str(exc), 400) from exc
        task_dir = root / task.task_id
        path = task_dir / "requests.ndjson"
        page = read_request_page(
            path,
            limit=limit,
            offset=offset,
            level=level,
            query=q,
            filters=filters,
            match=match,
            order=order,
        )
        if (
            page["reason"] == "legacy"
            and task.state in {"DRAFT", "QUEUED"}
            and not task.started_at
        ):
            page["reason"] = "not_started"
        fingerprint = request_log_fingerprint(
            path,
            limit=limit,
            offset=offset,
            level=level,
            query=q,
            filters=filter,
            match=match,
            order=order,
            state=task.state,
            updated_at=task.updated_at,
        )
        etag = request_log_etag(fingerprint)
        terminal = task.state in {"FINISHED", "CANCELLED"}
        headers = {
            "ETag": etag,
            "Cache-Control": "private, max-age=15" if terminal else "no-store",
        }
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        payload = {
            "task_id": task.task_id,
            "state": task.state,
            "live": not terminal,
            **page,
        }
        return JSONResponse(content=payload, headers=headers)

    @app.get("/api/tasks/{task_id}/csv")
    def preview_task_csv(
        task_id: str,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        q: Annotated[str | None, Query(max_length=200)] = None,
        field: Annotated[
            Literal[
                "all",
                "name",
                "source_url",
                "brand",
                "category",
                "description_html",
                "attributes",
            ],
            Query(),
        ] = "all",
        missing: Annotated[str | None, Query(max_length=60)] = None,
        sort: Annotated[str | None, Query(max_length=80)] = None,
        order: Annotated[Literal["asc", "desc"], Query()] = "asc",
    ) -> dict[str, Any]:
        task = require_task(task_id)
        if task.task_type == "manual":
            return _manual_csv_preview(
                store,
                task,
                q=q,
                sort=sort,
                order=order,
                limit=limit,
                offset=offset,
            )
        if sort is not None and sort not in CSV_SORT_FIELDS:
            raise _error(
                "INVALID_SORT",
                "不支持的排序字段",
                400,
            )
        columns, rows, source = _read_task_products(task, root)
        facets = _csv_facets(rows)
        try:
            missing_fields = _parse_missing_filters(missing)
        except ValueError as exc:
            raise _error("INVALID_MISSING_FILTER", str(exc), 400) from exc
        needle = _search_text((q or "").strip())
        filtered = rows
        if needle:
            filtered = [
                row
                for row in filtered
                if needle in _row_search_haystack(row, field)
            ]
        if missing_fields:
            filtered = [
                row
                for row in filtered
                if any(
                    _missing_flags(row)[name]
                    for name in missing_fields
                )
            ]
        filtered = _sort_csv_rows(filtered, sort or "source", order)
        return {
            "task_id": task.task_id,
            "state": task.state,
            "live": task.state not in {"FINISHED", "CANCELLED"},
            "columns": columns,
            "rows": filtered[offset : offset + limit],
            "total": len(rows),
            "matched_total": len(filtered),
            "source": source,
            "facets": facets,
        }

    @app.get("/api/tasks/{task_id}/url-status")
    def task_url_status(
        task_id: str,
        url: Annotated[str, Query(min_length=4, max_length=2048)],
    ) -> dict[str, Any]:
        task = require_task(task_id)
        try:
            normalized, url_keys = _lookup_url_variants(url)
        except ValueError as exc:
            raise _error("INVALID_URL", str(exc), 400) from exc
        terminal = task.state in {"FINISHED", "CANCELLED"}
        items_available = task.details_cleared_at is None
        items = store.items(task_id) if items_available else []
        item_matches: list[dict[str, Any]] = []
        matched_source_keys: set[str] = set()
        for item in items:
            if not _item_lookup_keys(item) & url_keys:
                continue
            item_matches.append(_compact_item_match(item))
            if item.item_type != "product" or item.state != "DONE":
                continue
            for value in _item_url_values(item):
                if value:
                    matched_source_keys.update(_lookup_url_keys(str(value)))
        csv_available = False
        source: str | None = None
        csv_matches: list[dict[str, Any]] = []
        if task.results_cleared_at is None:
            _, all_rows, source = _read_task_products(task, root)
            csv_available = source is not None
            if csv_available:
                csv_keys = url_keys | matched_source_keys
                for index, row in enumerate(all_rows):
                    row_keys = _lookup_url_keys(
                        str(row.get("source_url") or "")
                    )
                    if row_keys & csv_keys:
                        csv_matches.append(_compact_csv_match(row, index))
        status = _url_lookup_status(
            csv_matched=bool(csv_matches),
            item_matches=item_matches,
            csv_available=csv_available,
            items_available=items_available,
        )
        notes: list[str] = []
        if task.results_cleared_at:
            notes.append("results_cleared")
        if task.details_cleared_at:
            notes.append("details_cleared")
        if status == "done_without_row" and not terminal:
            notes.append("row_pending")
        if normalized != str(url or "").strip():
            notes.append("url_normalized")
        return {
            "task_id": task.task_id,
            "state": task.state,
            "live": not terminal,
            "url": str(url or "").strip(),
            "normalized_url": normalized,
            "status": status,
            "notes": notes,
            "csv": {
                "available": csv_available,
                "source": source,
                "match_total": len(csv_matches),
                "matches": csv_matches[:10],
            },
            "items": {
                "available": items_available,
                "match_total": len(item_matches),
                "matches": item_matches[:10],
            },
        }

    @app.get("/api/tasks/{task_id}/download/{kind}")
    def download_task_data(
        task_id: str,
        kind: Literal["csv", "json", "jsonl", "summary"],
    ) -> Response:
        task = require_task(task_id)
        task_dir = _task_output_dir(root, task_id)
        if task.results_cleared_at and kind in {"csv", "json", "jsonl"}:
            raise _error(
                "RESULTS_CLEARED",
                "采集结果已清理，CSV 和原始数据不可用；运行摘要仍可下载",
                409,
            )
        if task.output.get("recovery_export_pending") and kind in {"csv", "json", "jsonl"}:
            raise _error(
                "EXPORT_NOT_READY",
                "正在恢复已采数据，恢复完成后可下载",
                409,
            )
        if kind == "summary":
            if task.state not in {"FINISHED", "CANCELLED"}:
                raise _error("DATA_NOT_READY", "运行结束后才会生成运行摘要", 409)
            path = task_dir / "task-result.json"
            if not path.is_file():
                raise _error("NOT_FOUND", "运行摘要不存在", 404)
            return FileResponse(
                path,
                media_type="application/json",
                filename=_safe_artifact_name(task, "summary", ".json"),
                headers={"Cache-Control": "no-store"},
            )
        if task.task_type == "manual":
            if kind == "summary":
                raise _error("NOT_FOUND", "运行摘要不存在", 404)
            return _manual_download_response(store, task, kind)
        if kind == "json":
            raise _error(
                "DATA_NOT_AVAILABLE",
                "商品运行不提供 JSON 导出",
                409,
            )
        if kind == "jsonl":
            if task.task_type == "discovery":
                raise _error(
                    "DATA_NOT_AVAILABLE",
                    "发现型运行没有商品原始数据",
                    409,
                )
            path = task_dir / "products.jsonl"
            if not path.is_file():
                raise _error("NOT_FOUND", "还没有原始采集数据", 404)
            return FileResponse(
                path,
                media_type="application/x-ndjson",
                filename=_safe_artifact_name(task, "products", ".jsonl"),
                headers={"Cache-Control": "no-store"},
            )
        if task.task_type == "discovery":
            path = task_dir / "urls.csv"
            if not path.is_file():
                raise _error("NOT_FOUND", "发现型运行还没有 URL CSV", 404)
            return FileResponse(
                path,
                media_type="text/csv",
                filename=_safe_artifact_name(task, "urls", ".csv"),
                headers={"Cache-Control": "no-store"},
            )
        path = task_dir / "products.csv"
        if path.is_file():
            return FileResponse(
                path,
                media_type="text/csv",
                filename=_safe_artifact_name(task, "products", ".csv"),
                headers={"Cache-Control": "no-store"},
            )
        path = task_dir / "products.jsonl"
        if not path.is_file():
            raise _error("NOT_FOUND", "还没有可下载的采集数据", 404)
        content = _render_products_csv(_read_jsonl_records(path))
        return Response(
            content=content.encode("utf-8"),
            media_type="text/csv",
            headers={
                "Content-Disposition": (
                    f'attachment; filename="{_safe_artifact_name(task, "products", ".csv")}"'
                ),
                "Cache-Control": "no-store",
            },
        )

    @app.get("/api/tasks/{task_id}/data-directory")
    def get_task_data_directory(task_id: str, request: Request) -> dict[str, Any]:
        require_task(task_id)
        path = _task_output_dir(root, task_id)
        exists = path.is_dir()
        supported, reason = _directory_open_supported()
        local = _is_loopback_client(request)
        if not local:
            reason = "仅能在运行服务的主机上打开目录；可复制路径后在文件管理器中打开"
        elif not supported:
            reason = reason or "当前系统没有可用的目录打开程序"
        elif not exists:
            reason = "运行数据目录不存在；可能已被清理"
        else:
            reason = None
        return {
            "task_id": task_id,
            "path": str(path),
            "exists": exists,
            "openable": local and supported and exists,
            "reason": reason,
        }

    @app.post("/api/tasks/{task_id}/open-directory")
    def open_task_data_directory(task_id: str, request: Request) -> dict[str, Any]:
        require_task(task_id)
        path = _task_output_dir(root, task_id)
        if not _is_loopback_client(request):
            raise _error(
                "LOCAL_ONLY",
                "仅能在运行服务的主机上打开数据目录；可复制路径后在文件管理器中打开",
                403,
                {"path": str(path)},
            )
        supported, reason = _directory_open_supported()
        if not supported:
            raise _error(
                "OPEN_DIRECTORY_UNAVAILABLE",
                reason or "当前系统不能打开目录",
                501,
                {"path": str(path)},
            )
        if not path.is_dir():
            raise _error(
                "DATA_DIRECTORY_MISSING",
                "运行数据目录不存在；可能已被清理",
                404,
                {"path": str(path)},
            )
        try:
            _open_directory_in_file_manager(path)
        except OSError as exc:
            raise _error(
                "OPEN_DIRECTORY_FAILED",
                f"打开数据目录失败：{exc}",
                500,
                {"path": str(path)},
            ) from exc
        return {"opened": True, "path": str(path)}

    @app.get("/api/tasks/{task_id}/items")
    def list_items(
        task_id: str,
        kind: Annotated[str, Query(pattern="^(url|product)$")] = "product",
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
        state: Annotated[str | None, Query(max_length=20)] = None,
        order: Annotated[str, Query(pattern="^(asc|desc)$")] = "asc",
        include_description: bool = False,
        source_url: Annotated[str | None, Query(max_length=2048)] = None,
        source: Annotated[str | None, Query(max_length=100)] = None,
    ) -> dict[str, Any]:
        task = require_task(task_id)
        item_type = "navigation" if kind == "url" else "product"
        items = store.items(task_id, item_type)
        source_counts = store.item_source_counts(task_id, item_type)
        if source:
            items = [item for item in items if item.discovered_from == source]
        if source_url:
            wanted_keys = _lookup_url_keys(source_url)
            items = [
                item for item in items if _item_lookup_keys(item) & wanted_keys
            ]
        if state:
            wanted = state.strip().upper()
            items = [item for item in items if item.state == wanted]
        if order == "desc":
            items = list(reversed(items))
        product_index = (
            _product_row_index(task, root)
            if include_description and item_type == "product"
            else None
        )
        return {
            "total": len(items),
            "sources": source_counts,
            "items": [
                _item_payload(item, product_index)
                for item in items[offset : offset + limit]
            ],
        }

    @app.get("/api/media/image")
    def media_image(
        url: Annotated[str, Query(min_length=1, max_length=2048)],
        task_id: Annotated[str | None, Query(max_length=100)] = None,
    ) -> Response:
        task_proxy: str | None = None
        if task_id:
            task = require_task(task_id)
            task_proxy = str(task.input.get("proxy") or "").strip() or None
        setting = load_image_proxy(store)
        attempts = image_proxy_attempts(
            mode=str(setting["mode"]),
            task_proxy=task_proxy,
            service_proxy=proxy,
            system_proxy=setting.get("proxy"),
        )
        try:
            content, content_type = fetch_image_with_attempts(url, attempts)
        except ImageProxyUrlError as exc:
            raise _error("INVALID_IMAGE_URL", str(exc), 400) from exc
        except ImageProxyError as exc:
            logger.warning(
                "image proxy failed: task=%s host=%s attempts=%s",
                task_id or "none",
                urlsplit(url).hostname or "unknown",
                exc.attempts,
            )
            raise _error("IMAGE_FETCH_FAILED", str(exc), 502) from exc
        return Response(
            content=content,
            media_type=content_type,
            headers={
                "Cache-Control": "public, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/api/page-preview")
    def page_preview(
        request: Request,
        response: Response,
        url: Annotated[str, Query(min_length=1, max_length=2048)],
        task_id: Annotated[str | None, Query(max_length=100)] = None,
        source: Annotated[Literal["auto", "live", "archive"], Query()] = "auto",
    ) -> dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        task = require_task(task_id) if task_id else None
        try:
            validate_page_url(url)
        except PagePreviewUrlError as exc:
            raise _error("INVALID_PAGE_URL", str(exc), 400) from exc
        archive_root = (
            resolve_archive_root(task, root) if task is not None else root / "archive"
        )
        archive_meta = read_archive_meta(archive_root, url)
        archived = None
        if source in {"auto", "archive"}:
            try:
                archived = load_archived_page(archive_root, url)
            except PagePreviewTooLargeError as exc:
                if source == "archive":
                    raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
                archived = None
            if archived is None and source == "archive":
                raise _error(
                    "ARCHIVE_MISS",
                    "该 URL 没有可用的抓取时存档",
                    404,
                )
        if archived is not None:
            try:
                page_html, title = sanitize_page_html(
                    archived.body,
                    base_url=archived.final_url,
                )
            except PagePreviewTooLargeError as exc:
                raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
            return {
                "url": url,
                "final_url": archived.final_url,
                "title": title,
                "strategy": "source",
                "origin": "archive",
                "frame_allowed": False,
                "frame_block_reason": None,
                "http_status": archived.status,
                "content_type": archived.content_type or None,
                "proxy_route": None,
                "fetched_at": archived.fetched_at,
                "bytes": len(archived.body),
                "html": page_html,
                "archive_available": True,
                "archive": archive_payload(
                    {
                        "fetched_at": archived.fetched_at,
                        "status": archived.status,
                        "task_id": archived.task_id,
                        "sha256": archived.sha256,
                    }
                ),
            }

        setting = load_image_proxy(store)
        task_proxy = None
        if task is not None:
            task_proxy = str(task.input.get("proxy") or "").strip() or None
        attempts = image_proxy_attempts(
            mode=str(setting["mode"]),
            task_proxy=task_proxy,
            service_proxy=proxy,
            system_proxy=setting.get("proxy"),
        )
        try:
            page, attempt = fetch_page_with_attempts(url, attempts)
        except PagePreviewUrlError as exc:
            raise _error("INVALID_PAGE_URL", str(exc), 400) from exc
        except PagePreviewTypeError as exc:
            raise _error("PAGE_TYPE_UNSUPPORTED", str(exc), 415) from exc
        except PagePreviewTooLargeError as exc:
            raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
        except PagePreviewError as exc:
            logger.warning(
                "page preview failed: task=%s host=%s attempts=%s",
                task_id or "none",
                urlsplit(url).hostname or "unknown",
                exc.attempts,
            )
            raise _error("PAGE_FETCH_FAILED", str(exc), 502) from exc
        block = frame_block_reason(
            page.headers,
            frame_origin=str(request.base_url).rstrip("/"),
            page_url=page.final_url,
        )
        try:
            page_html, title = sanitize_page_html(page.body, base_url=page.final_url)
        except PagePreviewTooLargeError as exc:
            raise _error("PAGE_TOO_LARGE", str(exc), 413) from exc
        return {
            "url": url,
            "final_url": page.final_url,
            "title": title,
            "strategy": "frame" if block is None and attempt.proxy is None else "source",
            "origin": "live",
            "frame_allowed": block is None,
            "frame_block_reason": block,
            "http_status": page.status,
            "content_type": page.content_type or None,
            "proxy_route": attempt.source,
            "fetched_at": preview_timestamp(),
            "bytes": len(page.body),
            "html": page_html,
            "archive_available": archive_meta is not None,
            "archive": archive_payload(archive_meta),
        }

    @app.post("/api/tasks/{task_id}/rule-test")
    def test_task_rule(
        task_id: str, payload: TaskRuleTestRequest, response: Response,
    ) -> dict[str, Any]:
        task = require_task(task_id)
        if task.task_type != "product":
            raise _error("RULE_TEST_UNSUPPORTED", "请选择商品采集运行的原页归档。", 422)
        rule_path = task.input.get("rule_path") or task.rule_path
        expected_digest = task.rule_sha256 or task.rule_package_sha256
        if not isinstance(rule_path, str) or not rule_path or not expected_digest:
            raise _error("RULE_UNAVAILABLE", "这条运行记录缺少可核对的规则版本。", 409)
        # The manifest digest is checked while loading the exact bytes used by
        # the evaluator. Hybrid package digests are separate from manifest digests.
        try:
            rule = load_rule(rule_path, expected_manifest_sha256=expected_digest)
        except (RuleError, OSError, UnicodeError) as exc:
            raise _error("RULE_UNAVAILABLE", "运行绑定的规则文件已变更或无法读取。", 409) from exc
        if rule.kind != "declarative" or (
            payload.scope == "product" and rule.product_source
        ):
            raise _error("RULE_TEST_UNSUPPORTED", "此入口适用于使用 HTML 字段提取的声明式商品规则。", 422)
        if (rule.rule_id, rule.rule_version) != (task.plan_id, task.plan_version) or (
            task.rule_package_sha256 and task.rule_package_sha256 != expected_digest
        ):
            raise _error("RULE_UNAVAILABLE", "规则版本或摘要与该运行记录不一致。", 409)
        try:
            validate_rule_sample_url(rule, payload.url)
            archive = load_archived_page(
                resolve_archive_root(task, root), payload.url, expected_task_id=task_id,
            )
        except ContractError as exc:
            raise _error("RULE_TEST_SCOPE", "样本地址须位于规则允许的来源和路径内。", 400) from exc
        except PagePreviewTooLargeError as exc:
            raise _error("PAGE_TOO_LARGE", "归档页面超过试跑大小上限。", 413) from exc
        except (TypeError, ValueError, OverflowError) as exc:
            raise _error("ARCHIVE_UNAVAILABLE", "归档元数据无法读取。", 409) from exc
        if archive is None or (archive.fetched_at, archive.sha256) != (payload.fetched_at, payload.archive_sha256):
            raise _error("ARCHIVE_UNAVAILABLE", "当前运行的归档已失效，请刷新原页预览。", 409)
        if not 200 <= archive.status < 300:
            raise _error("ARCHIVE_HTTP_ERROR", f"归档的原页响应为 HTTP {archive.status}。", 422)
        try:
            validate_rule_sample_url(rule, archive.final_url)
        except ContractError as exc:
            raise _error("RULE_TEST_SCOPE", "归档的最终地址超出了规则范围。", 400) from exc
        try:
            report = inspect_rule_html(
                rule,
                archive.body,
                archive.final_url,
                show_values=payload.show_values,
                scope=payload.scope,
            )
        except (ContractError, RuleError) as exc:
            raise _error("RULE_TEST_FAILED", "该归档无法按绑定规则试跑，请检查规则包和样本。", 422) from exc
        response.headers["Cache-Control"] = "no-store"
        return {**report, "fetched_at": archive.fetched_at}

    @app.post("/api/tasks/{task_id}/start", status_code=202)
    def start_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "start")

    @app.post("/api/tasks/{task_id}/pause", status_code=202)
    def pause_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "pause")

    @app.post("/api/tasks/{task_id}/resume", status_code=202)
    def resume_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "resume")

    @app.post("/api/tasks/{task_id}/cancel", status_code=202)
    def cancel_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "cancel")

    @app.post("/api/tasks/{task_id}/archive", status_code=202)
    def archive_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "archive")

    @app.post("/api/tasks/{task_id}/restore", status_code=202)
    def restore_task(task_id: str) -> dict[str, Any]:
        return control(task_id, "restore")

    @app.post("/api/tasks/bulk/control", status_code=202)
    def bulk_task_control(payload: BulkTaskControlRequest) -> dict[str, Any]:
        task_ids = list(dict.fromkeys(item for item in payload.task_ids if item))
        if not task_ids:
            raise _error("INVALID_CONTROL_TARGET", "task_ids 不能为空", 400)
        items: list[dict[str, Any]] = []
        succeeded = 0
        skipped = 0
        failed = 0
        for task_id in task_ids:
            if payload.action == "resume":
                current = store.get_task(task_id)
                if current is not None and current.state == "PAUSED":
                    gate_error = _proxy_gate_error(current.input.get("proxy"))
                    if gate_error is not None:
                        failed += 1
                        items.append(
                            {
                                "task_id": task_id,
                                "ok": False,
                                "code": gate_error.code,
                                "message": gate_error.message,
                                "details": gate_error.details,
                            }
                        )
                        continue
            try:
                task = getattr(store, f"request_{payload.action}")(task_id)
            except TaskNotFoundError as exc:
                failed += 1
                items.append(
                    {
                        "task_id": task_id,
                        "ok": False,
                        "code": "NOT_FOUND",
                        "message": str(exc),
                    }
                )
                continue
            except TaskTransitionError as exc:
                skipped += 1
                items.append(
                    {
                        "task_id": task_id,
                        "ok": False,
                        "code": "INVALID_STATE",
                        "message": str(exc),
                    }
                )
                continue
            succeeded += 1
            items.append(
                {
                    "task_id": task.task_id,
                    "ok": True,
                    "state": task.state,
                    "outcome": task.outcome,
                    "archived_at": task.archived_at,
                    "updated_at": task.updated_at,
                }
            )
        return {
            "action": payload.action,
            "items": items,
            "succeeded": succeeded,
            "skipped": skipped,
            "failed": failed,
        }

    @app.get("/api/tasks/{task_id}/events")
    async def task_events(
        task_id: str,
        request: Request,
        after: Annotated[int | None, Query(ge=0)] = None,
    ) -> StreamingResponse:
        require_task(task_id)
        header_value = request.headers.get("last-event-id", "")
        try:
            header_after = int(header_value) if header_value.strip() else None
        except ValueError:
            header_after = None
        cursor = max(
            (value for value in (after, header_after) if value is not None),
            default=None,
        )

        async def stream() -> Any:
            yield _sse("snapshot", _summary(store, require_task(task_id), root))
            path = root / task_id / "events.ndjson"
            request_path = root / task_id / "requests.ndjson"
            if cursor is None:
                cursor_seq = _event_log_page(path, limit=1)["total"]
            else:
                cursor_seq = cursor
            last_heartbeat = time.monotonic()
            while True:
                page = _event_log_page(path, after=cursor_seq, limit=500)
                if page["total"] < cursor_seq:
                    cursor_seq = 0
                    yield _sse("reset", {"reason": "events_reset"})
                    continue
                for item in enrich_event_items(request_path, page["items"]):
                    yield _sse(
                        "update",
                        {key: value for key, value in item.items() if key != "seq"},
                        item["seq"],
                    )
                if page["newest_seq"] is not None:
                    cursor_seq = max(cursor_seq, int(page["newest_seq"]))
                current = store.get_task(task_id)
                if current is None:
                    break
                if current.state in {"FINISHED", "CANCELLED"}:
                    final = _event_log_page(path, after=cursor_seq, limit=500)
                    for item in enrich_event_items(request_path, final["items"]):
                        yield _sse(
                            "update",
                            {key: value for key, value in item.items() if key != "seq"},
                            item["seq"],
                        )
                    yield _sse("end", {"state": current.state})
                    break
                if time.monotonic() - last_heartbeat >= 15:
                    yield ": keep-alive\n\n"
                    last_heartbeat = time.monotonic()
                await asyncio.sleep(0.5)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/tasks/{task_id}/events/history")
    def task_events_history(
        task_id: str,
        tail: Annotated[int | None, Query(ge=1, le=500)] = None,
        limit: Annotated[int, Query(ge=1, le=1000)] = 500,
        before: Annotated[int | None, Query(ge=1)] = None,
        after: Annotated[int | None, Query(ge=0)] = None,
    ) -> dict[str, Any]:
        require_task(task_id)
        if before is not None and after is not None:
            raise _error(
                "BAD_REQUEST", "before and after cannot be used together", 400
            )
        page = _event_log_page(
            root / task_id / "events.ndjson",
            limit=limit,
            tail=tail,
            before=before,
            after=after,
        )
        page["items"] = enrich_event_items(
            root / task_id / "requests.ndjson", page["items"]
        )
        return page

    @app.get("/api/tasks/{task_id}/export")
    def export_task(task_id: str, partial: bool = False) -> Response:
        return task_export_response(store, root, require_task(task_id), partial)
