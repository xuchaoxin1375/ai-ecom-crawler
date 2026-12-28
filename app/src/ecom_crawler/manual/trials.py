"""Manual-v1 trial evaluation, paging evidence and freshness helpers (SPEC-127B T-03).

The trial layer is deliberately side-effect free with respect to fetching: the
service injects a page fetcher that reuses the sample/runtime safety checks.
This module compiles nothing on its own; callers pass the same ``ManualPlan``
used by selector validation and formal runs, then ``run_trial`` evaluates the
initial sample plus bounded follow-up pages and returns a JSON-safe summary.
"""

from __future__ import annotations

import itertools
import json
import time
from collections.abc import Callable
from dataclasses import asdict
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import yaml

from ecom_crawler.executor.extract import HtmlPage

from .evaluate import EvaluationIssue, RowResult, evaluate_page, resolve_next_page
from .plan import ManualPlan, compile_plan_yaml
from .sampling import SampleError
from .schema import ManualSchemaError

MAX_TRIAL_PAGES = 3  # initial sample page plus at most two follow-up pages
MAX_TRIAL_ROWS = 100
MAX_TRIAL_SECONDS = 30.0

_FAILURE_DETAIL_KEYS = (
    "reason",
    "http_status",
    "engine",
    "content_type",
    "bytes",
    "max_bytes",
    "stage",
)


class ManualRulePackageError(ValueError):
    """A manual-v1 rule file cannot be verified for activation."""


def _issue_payload(issue: EvaluationIssue, page_index: int | None = None) -> dict[str, Any]:
    payload = asdict(issue)
    if page_index is None:
        payload.pop("page_index", None)
    else:
        payload["page_index"] = page_index
    return payload


def _make_issue(
    path: str,
    code: str,
    message: str,
    *,
    severity: str = "warning",
    page_index: int | None = None,
    field: str | None = None,
    row_index: int | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "path": path,
        "code": code,
        "message": message,
        "severity": severity,
        "field": field,
        "row_index": row_index,
        "source_index": None,
        "raw_value": None,
        "matches": None,
        "details": dict(details or {}),
        **({"page_index": page_index} if page_index is not None else {}),
    }


def _normalize_page_url(value: str) -> str:
    text = str(value or "").strip()
    try:
        parsed = urlsplit(text)
    except ValueError:
        return text
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path,
            parsed.query,
            "",
        )
    )


def _value_token(value: Any, field_type: str) -> Any:
    if field_type == "number" and isinstance(value, (int, float)) and not isinstance(
        value, bool
    ):
        return ["number", float(value)]
    return [field_type, value]


def _row_identity(plan: ManualPlan, row: RowResult) -> tuple[str | None, str | None]:
    if not row.key_complete or not plan.key_fields:
        return None, None
    key_tokens: list[Any] = []
    for key in plan.key_fields:
        field_plan = plan.field(key)
        key_tokens.append(
            _value_token(row.key.get(key), field_plan.type if field_plan else "")
        )
    output_tokens: list[Any] = [
        _value_token(row.values.get(field_plan.key), field_plan.type)
        for field_plan in plan.fields
    ]
    return (
        json.dumps(key_tokens, ensure_ascii=False, separators=(",", ":")),
        json.dumps(output_tokens, ensure_ascii=False, separators=(",", ":")),
    )


def _row_payload(
    row: RowResult,
    *,
    page_index: int,
    page_url: str,
    issue_codes: list[str],
) -> dict[str, Any]:
    cells: dict[str, Any] = {}
    for key, cell in row.cells.items():
        cells[key] = {
            "field": cell.field,
            "value": cell.value,
            "raw_value": cell.raw_value,
            "status": cell.status,
            "source_index": cell.source_index,
            "source_type": cell.source_type,
            "matches": cell.matches,
            "issue_codes": list(cell.issue_codes),
        }
    return {
        "row_index": row.row_index,
        "page_index": page_index,
        "page_url": page_url,
        "values": dict(row.values),
        "cells": cells,
        "key": dict(row.key),
        "key_complete": row.key_complete,
        "issue_codes": list(issue_codes),
    }


def _safe_failure_details(exc: SampleError) -> dict[str, Any]:
    return {
        key: exc.details[key]
        for key in _FAILURE_DETAIL_KEYS
        if key in exc.details and exc.details[key] is not None
    }


def _stop_from_sample_error(exc: SampleError) -> tuple[str, dict[str, Any]]:
    details = _safe_failure_details(exc)
    if exc.code == "SAMPLE_SCOPE_DENIED":
        stop_reason = "out_of_scope"
    elif exc.code == "SAMPLE_BLOCKED":
        stop_reason = "blocked"
    elif exc.code == "SAMPLE_TOO_LARGE":
        stop_reason = "too_large"
    elif exc.code == "SAMPLE_UNSUPPORTED_TYPE":
        stop_reason = "unsupported_type"
    elif exc.code == "SAMPLE_FETCH_FAILED":
        stop_reason = "fetch_failed"
    else:
        stop_reason = "fetch_failed"
    return stop_reason, details


def _fetched_page_values(fetched: Any, requested_url: str) -> tuple[str, bytes]:
    if hasattr(fetched, "final_url"):
        final_url = str(fetched.final_url or requested_url)
    else:
        final_url = str(fetched.url or requested_url)
    body = bytes(fetched.body or b"")
    return final_url.strip(), body


def run_trial(
    plan: ManualPlan,
    *,
    initial_html: bytes,
    initial_url: str,
    fetch_page: Callable[[str, float], Any] | None = None,
    verify_advance: bool = False,
    validate_next_url: Callable[[str], str] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Evaluate the initial sample and optionally follow bounded next pages.

    ``fetch_page(url, timeout_seconds)`` must perform the same scope, SSRF,
    challenge/login, size and HTML checks as sample fetching and either return
    an object with ``final_url``/``url`` and ``body`` or raise ``SampleError``.
    """
    started = clock()
    seen_urls = {_normalize_page_url(initial_url)}
    pages: list[dict[str, Any]] = []
    rows: list[dict[str, Any]] = []
    key_index: dict[str, dict[str, int]] = {}
    issues: list[dict[str, Any]] = []
    total_matched = 0
    total_duplicates = 0
    rows_truncated = False
    row_limit_hit = False
    limited = False
    natural_end = False
    stop_reason = ""
    stop_detail: dict[str, Any] | None = None
    current_html = initial_html
    current_url = initial_url
    current_page_number = (
        plan.advance.start if plan.advance.type == "page_param" else None
    )
    page_index = 0

    while True:
        page_index += 1
        result = evaluate_page(
            plan, current_html, current_url, max_rows=MAX_TRIAL_ROWS
        )
        total_matched += result.matched
        page_issues = [_issue_payload(issue, page_index) for issue in result.issues]
        if result.truncated:
            rows_truncated = True
            row_limit_hit = True

        if page_index > 1 and result.matched == 0:
            # An empty follow-up page is a candidate natural end, not a page
            # extraction failure; keep a warning so operators inspect advance.
            page_issues = [i for i in page_issues if i["code"] != "NO_ROWS"]
            page_issues.append(
                _make_issue(
                    "advance",
                    "PAGE_EMPTY",
                    "下一页没有匹配行，按自然结束候选停止；请检查翻页配置",
                    page_index=page_index,
                    details={"page_url": current_url},
                )
            )
            pages.append(
                {
                    "page_index": page_index,
                    "url": current_url,
                    "matched": 0,
                    "evaluated_rows": 0,
                    "added": 0,
                    "duplicates": 0,
                    "conflicts": 0,
                    "truncated": False,
                    "next_url": None,
                    "next_reason": "empty_page",
                    "issues_count": len(page_issues),
                }
            )
            issues.extend(page_issues)
            stop_reason = "empty_page"
            natural_end = True
            break

        page_added = 0
        page_duplicates = int(result.duplicates)
        page_row_payloads: list[dict[str, Any]] = []
        for row in result.rows:
            if len(rows) >= MAX_TRIAL_ROWS:
                rows_truncated = True
                row_limit_hit = True
                break
            key_token, output_token = _row_identity(plan, row)
            codes = list(row.issue_codes)
            if key_token is not None and output_token is not None:
                group = key_index.get(key_token)
                if group is None:
                    key_index[key_token] = {output_token: len(rows)}
                elif output_token in group:
                    page_duplicates += 1
                    continue
                else:
                    if "KEY_CONFLICT" not in codes:
                        codes.append("KEY_CONFLICT")
                    for existing_index in group.values():
                        existing_row = rows[existing_index]
                        if "KEY_CONFLICT" not in existing_row["issue_codes"]:
                            existing_row["issue_codes"].append("KEY_CONFLICT")
                    page_issues.append(
                        _make_issue(
                            f"rows.{row.row_index}.key",
                            "KEY_CONFLICT",
                            "same key has different output values across pages; rows were kept",
                            page_index=page_index,
                            row_index=row.row_index,
                            details={"key": dict(row.key)},
                        )
                    )
                    group[output_token] = len(rows)
            payload = _row_payload(
                row,
                page_index=page_index,
                page_url=current_url,
                issue_codes=codes,
            )
            rows.append(payload)
            page_row_payloads.append(payload)
            page_added += 1

        total_duplicates += page_duplicates
        page_conflicts = sum(
            1 for item in page_row_payloads if "KEY_CONFLICT" in item["issue_codes"]
        )
        pages.append(
            {
                "page_index": page_index,
                "url": current_url,
                "matched": result.matched,
                "evaluated_rows": result.row_count,
                "added": page_added,
                "duplicates": page_duplicates,
                "conflicts": page_conflicts,
                "truncated": bool(result.truncated),
                "issues_count": len(page_issues),
                "next_url": None,
                "next_reason": None,
            }
        )
        issues.extend(page_issues)

        if plan.advance.type == "none":
            stop_reason = "advance_none"
            natural_end = True
            pages[-1]["next_reason"] = "advance_none"
            break
        if page_index == 1 and result.matched == 0:
            stop_reason = "no_rows"
            pages[-1]["next_reason"] = "no_rows"
            break
        if page_index > 1 and page_added == 0:
            natural_end = True
            stop_reason = "no_new_rows"
            pages[-1]["next_reason"] = "no_new_rows"
            break
        if not verify_advance:
            stop_reason = "not_requested"
            pages[-1]["next_reason"] = "not_requested"
            break

        next_page = resolve_next_page(
            plan,
            HtmlPage(current_html, current_url),
            current_page_number=current_page_number,
        )
        next_url = next_page.url
        pages[-1]["next_reason"] = next_page.reason
        if next_url is None:
            if next_page.reason in {"no_next_link", "invalid_next_link"}:
                natural_end = True
                stop_reason = next_page.reason
            else:
                stop_reason = next_page.reason or "unsupported_advance"
            break

        normalized_next = _normalize_page_url(next_url)
        if normalized_next in seen_urls:
            natural_end = True
            stop_reason = "url_loop"
            pages[-1]["next_url"] = next_url
            break

        if validate_next_url is not None:
            try:
                next_url = validate_next_url(next_url)
            except SampleError as exc:
                stop_reason, stop_detail = _stop_from_sample_error(exc)
                if exc.code != "SAMPLE_SCOPE_DENIED":
                    stop_reason = "invalid_next_url"
                break
            except Exception:  # noqa: BLE001 - map any validator error to safe reason
                stop_reason = "invalid_next_url"
                stop_detail = {"reason": "next_url_validation_failed"}
                break
        pages[-1]["next_url"] = next_url

        if page_index >= MAX_TRIAL_PAGES:
            limited = True
            stop_reason = "page_limit"
            break
        if len(rows) >= MAX_TRIAL_ROWS or row_limit_hit:
            limited = True
            row_limit_hit = True
            stop_reason = "row_limit"
            break
        elapsed = clock() - started
        if elapsed >= MAX_TRIAL_SECONDS:
            limited = True
            stop_reason = "time_limit"
            break
        if fetch_page is None:
            stop_reason = "fetch_failed"
            stop_detail = {"reason": "fetch_unavailable"}
            break
        remaining = max(0.1, MAX_TRIAL_SECONDS - elapsed)
        try:
            fetched = fetch_page(next_url, remaining)
        except SampleError as exc:
            stop_reason, stop_detail = _stop_from_sample_error(exc)
            break
        except Exception:  # noqa: BLE001 - fetch adapter failure mapped safely
            stop_reason = "fetch_failed"
            stop_detail = {"reason": "fetch_client_error"}
            break
        final_url, body = _fetched_page_values(fetched, next_url)
        normalized_final = _normalize_page_url(final_url)
        if normalized_final in seen_urls:
            natural_end = True
            stop_reason = "url_loop"
            break
        seen_urls.add(normalized_final)
        current_html = body
        current_url = final_url
        if plan.advance.type == "page_param":
            assert current_page_number is not None
            current_page_number += 1

    if plan.advance.type == "none":
        verified = True
        if not stop_reason:
            stop_reason = "advance_none"
        natural_end = True
    else:
        if not verify_advance and stop_reason == "not_requested":
            verified = False
            issues.append(
                _make_issue(
                    "advance",
                    "ADVANCE_NOT_VERIFIED",
                    "翻页尚未验证；请执行翻页试跑后再发布",
                    severity="blocker",
                    details={"advance_type": plan.advance.type},
                )
            )
        elif verify_advance and (natural_end or limited):
            verified = True
            if limited:
                issues.append(
                    _make_issue(
                        "advance",
                        "ADVANCE_SAMPLE_LIMIT",
                        "翻页试跑达到样本上限，未验证到自然结束",
                        details={
                            "stop_reason": stop_reason,
                            "page_limit": MAX_TRIAL_PAGES,
                            "row_limit": MAX_TRIAL_ROWS,
                            "time_limit_seconds": MAX_TRIAL_SECONDS,
                        },
                    )
                )
            elif stop_reason == "no_next_link" and page_index == 1:
                issues.append(
                    _make_issue(
                        "advance",
                        "SINGLE_PAGE_RESULT",
                        "首页没有下一页，仅验证了单页结果；请检查翻页选择器",
                        details={"stop_reason": stop_reason},
                    )
                )
            elif stop_reason == "invalid_next_link":
                issues.append(
                    _make_issue(
                        "advance",
                        "NEXT_LINK_INVALID",
                        "下一页链接为空或不是 http(s) 地址，请检查翻页选择器",
                        details={"stop_reason": stop_reason},
                    )
                )
        else:
            verified = False
            issues.append(
                _make_issue(
                    "advance",
                    "ADVANCE_FAILED",
                    "翻页试跑未能验证下一页",
                    severity="blocker",
                    details={
                        "stop_reason": stop_reason,
                        **(stop_detail or {}),
                    },
                )
            )

    if rows_truncated and not (limited and stop_reason == "row_limit"):
        issues.append(
            _make_issue(
                "rows",
                "TRIAL_ROW_LIMIT",
                f"试跑行数达到上限 {MAX_TRIAL_ROWS}，后续行未展开",
                details={"row_limit": MAX_TRIAL_ROWS},
            )
        )

    transitions = [
        {
            "from_page_index": previous["page_index"],
            "from_url": previous["url"],
            "to_page_index": current["page_index"],
            "to_url": current["url"],
            "added": current["added"],
            "duplicates": current["duplicates"],
            "conflicts": current["conflicts"],
        }
        for previous, current in itertools.pairwise(pages)
    ]
    for page in pages:
        page["conflicts"] = sum(
            1
            for row in rows
            if row["page_index"] == page["page_index"]
            and "KEY_CONFLICT" in row["issue_codes"]
        )
    for transition in transitions:
        target_page = next(
            page
            for page in pages
            if page["page_index"] == transition["to_page_index"]
        )
        transition["conflicts"] = target_page["conflicts"]
    elapsed_ms = round(max(0.0, clock() - started) * 1000)
    advance_payload = {
        "type": plan.advance.type,
        "verify_requested": bool(verify_advance),
        "verified": bool(verified),
        "natural_end": bool(natural_end),
        "limited": bool(limited),
        "stop_reason": stop_reason or "unknown",
        "stop_detail": stop_detail,
        "pages_scanned": len(pages),
        "page_limit": MAX_TRIAL_PAGES,
        "row_limit": MAX_TRIAL_ROWS,
        "time_limit_seconds": MAX_TRIAL_SECONDS,
        "elapsed_ms": elapsed_ms,
        "transitions": transitions,
    }
    blockers = [issue for issue in issues if issue.get("severity") == "blocker"]
    warnings = [issue for issue in issues if issue.get("severity") == "warning"]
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
        "rows": rows,
        "row_count": len(rows),
        "matched": total_matched,
        "duplicates": total_duplicates,
        "conflicts": sum(page["conflicts"] for page in pages),
        "rows_truncated": bool(rows_truncated),
        "row_limit": MAX_TRIAL_ROWS,
        "pages": pages,
        "advance": advance_payload,
        "issues": issues,
        "blockers": blockers,
        "warnings": warnings,
        "passed": not blockers,
        "checks": {
            "blockers": blockers,
            "warnings": warnings,
            "passed": not blockers,
            "matched": total_matched,
            "row_count": len(rows),
        },
    }


def manual_rule_schema_version(raw: bytes | str) -> str | None:
    """Read only the schema marker from a rule file (None if not YAML/object)."""
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        parsed = yaml.safe_load(text)
    except (UnicodeDecodeError, yaml.YAMLError):
        return None
    if not isinstance(parsed, dict):
        return None
    value = parsed.get("schema_version")
    return str(value) if value is not None else None


def validate_manual_rule_package(
    raw: bytes | str,
    *,
    expected_sha256: str,
    expected_package_sha256: str | None = None,
) -> str:
    """Validate a stored manual-v1 rule file against ledger hashes."""
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw)
        plan = compile_plan_yaml(text, for_publish=True)
    except (UnicodeDecodeError, ManualSchemaError) as exc:
        raise ManualRulePackageError(
            f"manual rule file is invalid: {exc}"
        ) from exc
    digest = plan.document_sha256
    if digest != expected_sha256:
        raise ManualRulePackageError(
            "manual rule file hash does not match ledger"
        )
    if expected_package_sha256 is not None and digest != expected_package_sha256:
        raise ManualRulePackageError(
            "manual rule package hash does not match ledger"
        )
    return digest


__all__ = [
    "MAX_TRIAL_PAGES",
    "MAX_TRIAL_ROWS",
    "MAX_TRIAL_SECONDS",
    "ManualRulePackageError",
    "manual_rule_schema_version",
    "run_trial",
    "validate_manual_rule_package",
]
