"""Manual-v1 evaluation: row-scoped extraction, type parsing, keys and dedupe.

This module is the single evaluator for selector previews, page trials, paging
trials and formal ``manual`` runs. It reuses the existing HTML page wrapper,
row-scoped selector semantics, simple extractors and declarative transforms
instead of introducing a second preview extractor.
"""

from __future__ import annotations

import math
import re
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import urljoin, urlparse

from lxml import etree

from ecom_crawler.executor.extract import HtmlPage, ScopedHtmlPage
from ecom_crawler.executor.normalize import clean_text, first_srcset_url, inner_html
from ecom_crawler.executor.selector import select_elements
from ecom_crawler.executor.transforms import apply_transforms

from .plan import FieldPlan, ManualPlan, SourcePlan

_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?(?:Z|[+-]\d{2}:\d{2})?$"
)


@dataclass(frozen=True)
class EvaluationIssue:
    path: str
    code: str
    message: str
    severity: str = "warning"
    field: str | None = None
    row_index: int | None = None
    source_index: int | None = None
    raw_value: str | None = None
    matches: int | None = None
    details: dict[str, Any] | None = None


@dataclass(frozen=True)
class CellResult:
    field: str
    value: Any
    raw_value: str | None
    status: str
    source_index: int | None = None
    source_type: str | None = None
    matches: int | None = None
    issue_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class RowResult:
    row_index: int
    values: dict[str, Any]
    cells: dict[str, CellResult]
    key: dict[str, Any]
    key_complete: bool
    issue_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class EvaluationResult:
    rule_id: str | None
    columns: tuple[str, ...]
    field_keys: tuple[str, ...]
    key_fields: tuple[str, ...]
    rows: tuple[RowResult, ...]
    matched: int
    duplicates: int
    truncated: bool
    issues: tuple[EvaluationIssue, ...]
    document_sha256: str
    compiler_version: str

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def blockers(self) -> tuple[EvaluationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "blocker")

    @property
    def warnings(self) -> tuple[EvaluationIssue, ...]:
        return tuple(issue for issue in self.issues if issue.severity == "warning")


@dataclass(frozen=True)
class NextPage:
    url: str | None
    reason: str


def evaluate_page(
    plan: ManualPlan,
    html: bytes | str | HtmlPage,
    url: str | None = None,
    *,
    max_rows: int | None = None,
) -> EvaluationResult:
    """Evaluate one HTML page with the compiled plan.

    ``max_rows`` bounds the number of matched rows actually evaluated; matched
    count still reflects all selector matches and ``truncated`` is set when the
    limit cut evaluation short.
    """
    if max_rows is not None and (
        isinstance(max_rows, bool) or not isinstance(max_rows, int) or max_rows < 1
    ):
        raise ValueError("max_rows must be a positive integer or None")
    if isinstance(html, HtmlPage):
        page = html
    else:
        if not url:
            raise ValueError("url is required when html is raw bytes/str")
        page = HtmlPage(html, url)

    issues: list[EvaluationIssue] = []
    if not plan.fields:
        issues.append(
            EvaluationIssue(
                path="fields",
                code="REQUIRED",
                message="at least one output field is required",
                severity="blocker",
            )
        )
    if plan.record_selector is None:
        issues.append(
            EvaluationIssue(
                path="record.selector",
                code="REQUIRED",
                message="record.selector is required to evaluate rows",
                severity="blocker",
            )
        )
        return _result(plan, (), 0, 0, False, issues)

    row_elements = page.select(plan.record_selector, "record.selector")
    matched = len(row_elements)
    selected = row_elements[:max_rows] if max_rows is not None else row_elements
    truncated = max_rows is not None and matched > max_rows
    if matched == 0:
        issues.append(
            EvaluationIssue(
                path="record.selector",
                code="NO_ROWS",
                message="record.selector matched no rows",
                severity="blocker",
                details={"matched": 0},
            )
        )
        return _result(plan, (), 0, 0, truncated, issues)

    raw_rows: list[tuple[RowResult, list[EvaluationIssue], tuple | None, tuple | None]] = []
    for row_index, row_element in enumerate(selected):
        scoped = ScopedHtmlPage(page, row_element)
        values: dict[str, Any] = {}
        cells: dict[str, CellResult] = {}
        row_issues: list[EvaluationIssue] = []
        for field_plan in plan.fields:
            cell, cell_issues = _evaluate_field(
                scoped, page, field_plan, row_index
            )
            cells[field_plan.key] = cell
            values[field_plan.key] = cell.value
            row_issues.extend(cell_issues)
        key_values = {key: values.get(key) for key in plan.key_fields}
        key_complete = bool(plan.key_fields) and all(
            not _is_missing(key_values.get(key)) for key in plan.key_fields
        )
        key_token: tuple | None = None
        output_token: tuple | None = None
        if key_complete:
            key_token = tuple(
                _token((key_values[key], plan.field(key).type if plan.field(key) else ""))
                for key in plan.key_fields
            )
            output_token = tuple(
                _token((values.get(fp.key), fp.type)) for fp in plan.fields
            )
        row_codes = _unique_codes(issue.code for issue in row_issues)
        if plan.key_fields and not key_complete:
            missing = [
                key for key in plan.key_fields if _is_missing(key_values.get(key))
            ]
            row_issue = EvaluationIssue(
                path=f"rows.{row_index}.key",
                code="KEY_MISSING",
                message=f"key fields missing for row {row_index}: {', '.join(missing)}",
                severity="warning",
                row_index=row_index,
                details={"missing": missing},
            )
            row_issues.append(row_issue)
            row_codes = _unique_codes((*row_codes, "KEY_MISSING"))
        row = RowResult(
            row_index=row_index,
            values=values,
            cells=cells,
            key=key_values,
            key_complete=key_complete,
            issue_codes=row_codes,
        )
        raw_rows.append((row, row_issues, key_token, output_token))

    kept: list[RowResult] = []
    kept_issues: list[list[EvaluationIssue]] = []
    groups: dict[tuple, list[int]] = {}
    group_tokens: dict[tuple, dict[tuple, int]] = {}
    duplicates = 0
    for row, row_issues, key_token, output_token in raw_rows:
        if key_token is not None and output_token is not None:
            existing_group = groups.get(key_token)
            if existing_group is not None:
                token_map = group_tokens[key_token]
                if output_token in token_map:
                    duplicates += 1
                    continue
                conflict_code = "KEY_CONFLICT"
                for kept_index in existing_group:
                    kept_row = kept[kept_index]
                    if conflict_code in kept_row.issue_codes:
                        continue
                    kept[kept_index] = _add_row_code(kept_row, conflict_code)
                    kept_issues[kept_index].append(
                        EvaluationIssue(
                            path=f"rows.{kept_row.row_index}.key",
                            code=conflict_code,
                            message=(
                                "same key has different output values; rows were kept"
                            ),
                            severity="warning",
                            row_index=kept_row.row_index,
                            details={"key": row.key},
                        )
                    )
                row = _add_row_code(row, conflict_code)
                row_issues.append(
                    EvaluationIssue(
                        path=f"rows.{row.row_index}.key",
                        code=conflict_code,
                        message="same key has different output values; rows were kept",
                        severity="warning",
                        row_index=row.row_index,
                        details={"key": row.key},
                    )
                )
                token_map[output_token] = len(kept)
                existing_group.append(len(kept))
            else:
                groups[key_token] = [len(kept)]
                group_tokens[key_token] = {output_token: len(kept)}
        kept.append(row)
        kept_issues.append(row_issues)

    for kept_row, row_issues in zip(kept, kept_issues, strict=True):
        issues.extend(row_issues)

    total_rows = len(kept)
    if total_rows:
        for field_plan in plan.fields:
            if not field_plan.required:
                continue
            missing_count = sum(
                1
                for row in kept
                if _is_missing(row.values.get(field_plan.key))
            )
            if missing_count == 0:
                continue
            all_missing = missing_count == total_rows
            issues.append(
                EvaluationIssue(
                    path=f"fields.{field_plan.key}",
                    code="REQUIRED_FIELD_MISSING",
                    message=(
                        f"required field {field_plan.key!r} is missing in all "
                        f"{total_rows} row(s)"
                        if all_missing
                        else f"required field {field_plan.key!r} is missing in "
                        f"{missing_count} of {total_rows} row(s)"
                    ),
                    severity="blocker" if all_missing else "warning",
                    field=field_plan.key,
                    details={
                        "missing": missing_count,
                        "rows": total_rows,
                        "all_missing": all_missing,
                    },
                )
            )

    return _result(plan, kept, matched, duplicates, truncated, issues)


def _result(
    plan: ManualPlan,
    rows: list[RowResult] | tuple[RowResult, ...],
    matched: int,
    duplicates: int,
    truncated: bool,
    issues: list[EvaluationIssue],
) -> EvaluationResult:
    return EvaluationResult(
        rule_id=plan.rule_id,
        columns=plan.columns,
        field_keys=plan.field_keys,
        key_fields=plan.key_fields,
        rows=tuple(rows),
        matched=matched,
        duplicates=duplicates,
        truncated=truncated,
        issues=tuple(issues),
        document_sha256=plan.document_sha256,
        compiler_version=plan.compiler_version,
    )


def _evaluate_field(
    scoped: ScopedHtmlPage,
    page: HtmlPage,
    field_plan: FieldPlan,
    row_index: int,
) -> tuple[CellResult, list[EvaluationIssue]]:
    path = f"rows.{row_index}.fields.{field_plan.key}"
    issues: list[EvaluationIssue] = []
    if not field_plan.sources:
        return (
            CellResult(
                field=field_plan.key,
                value=None,
                raw_value=None,
                status="missing",
            ),
            issues,
        )
    for source_index, source in enumerate(field_plan.sources):
        raw_value, matches = _extract_source(scoped, page, source)
        if raw_value is None or not raw_value.strip():
            continue
        transforms = [deepcopy(item) for item in field_plan.transforms]
        result = apply_transforms(
            raw_value,
            transforms,
            path=f"fields.{field_plan.key}.transforms",
        )
        if result is None or not result.value.strip():
            issues.append(
                EvaluationIssue(
                    path=path,
                    code="TRANSFORM_REJECTED",
                    message=(
                        f"transform chain rejected or emptied source {source_index} for "
                        f"field {field_plan.key!r}"
                    ),
                    severity="warning",
                    field=field_plan.key,
                    row_index=row_index,
                    source_index=source_index,
                    raw_value=raw_value,
                    matches=matches,
                )
            )
            continue
        if matches is not None and matches > 1:
            issues.append(
                EvaluationIssue(
                    path=path,
                    code="MULTI_MATCH",
                    message=(
                        f"source {source_index} for field {field_plan.key!r} matched "
                        f"{matches} elements; the first was used"
                    ),
                    severity="warning",
                    field=field_plan.key,
                    row_index=row_index,
                    source_index=source_index,
                    matches=matches,
                )
            )
        ok, typed_value = _coerce_value(field_plan.type, result.value, page.url)
        if not ok:
            issues.append(
                EvaluationIssue(
                    path=path,
                    code="TYPE_MISMATCH",
                    message=(
                        f"value {result.value!r} is not a valid {field_plan.type} "
                        f"for field {field_plan.key!r}"
                    ),
                    severity="warning",
                    field=field_plan.key,
                    row_index=row_index,
                    source_index=source_index,
                    raw_value=result.value,
                    matches=matches,
                    details={"expected_type": field_plan.type},
                )
            )
            cell = CellResult(
                field=field_plan.key,
                value=None,
                raw_value=result.value,
                status="type_mismatch",
                source_index=source_index,
                source_type=source.type,
                matches=matches,
                issue_codes=_issue_codes_for(issues, row_index, field_plan.key),
            )
            return cell, issues
        cell = CellResult(
            field=field_plan.key,
            value=typed_value,
            raw_value=result.value,
            status="ok",
            source_index=source_index,
            source_type=source.type,
            matches=matches,
            issue_codes=_issue_codes_for(issues, row_index, field_plan.key),
        )
        return cell, issues
    cell = CellResult(
        field=field_plan.key,
        value=None,
        raw_value=None,
        status="missing",
        issue_codes=_issue_codes_for(issues, row_index, field_plan.key),
    )
    return cell, issues


def _issue_codes_for(
    issues: list[EvaluationIssue], row_index: int, field_key: str
) -> tuple[str, ...]:
    return _unique_codes(
        issue.code
        for issue in issues
        if issue.row_index == row_index and issue.field == field_key
    )


def _extract_source(
    scoped: ScopedHtmlPage, page: HtmlPage, source: SourcePlan
) -> tuple[str | None, int | None]:
    stype = source.type
    if stype == "css_text":
        elements = scoped.select(source.selector, "source.selector")
        matches = len(elements)
        if not elements:
            return None, matches
        return (clean_text(elements[0].text_content()) or None), matches
    if stype == "css_html":
        elements = scoped.select(source.selector, "source.selector")
        matches = len(elements)
        if not elements:
            return None, matches
        element = deepcopy(elements[0])
        _drop_excluded(element, source.exclude_selectors)
        raw = inner_html(element)
        return (raw if raw.strip() else None), matches
    if stype == "css_attr":
        elements = scoped.select(source.selector, "source.selector")
        matches = len(elements)
        if not elements:
            return None, matches
        attr = source.attr or ""
        value = clean_text(elements[0].get(attr))
        if not value:
            return None, matches
        if attr in {"srcset", "data-srcset"}:
            value = first_srcset_url(value)
            if not value:
                return None, matches
        if source.absolute or attr in {"href", "src", "srcset", "data-srcset"}:
            value = urljoin(page.base_url, value)
        return value, matches
    if stype == "xpath_text":
        values = scoped.xpath_values(source.xpath or "", "source.xpath")
        matches = len(values)
        for item in values:
            if isinstance(item, etree._Element):
                text = clean_text(item.text_content())
            elif isinstance(item, str):
                text = clean_text(item)
            elif isinstance(item, bool):
                continue
            elif isinstance(item, (int, float)):
                text = str(item)
            else:
                continue
            if text:
                return text, matches
        return None, matches
    if stype == "xpath_html":
        elements = scoped.select({"xpath": source.xpath or ""}, "source.xpath")
        matches = len(elements)
        if not elements:
            return None, matches
        element = deepcopy(elements[0])
        _drop_excluded(element, source.exclude_selectors)
        raw = inner_html(element)
        return (raw if raw.strip() else None), matches
    if stype == "xpath_attr":
        values = scoped.xpath_values(source.xpath or "", "source.xpath")
        matches = len(values)
        attr = source.attr or ""
        for item in values:
            if isinstance(item, etree._Element):
                value = item.get(attr)
            elif isinstance(item, str):
                value = item
            else:
                continue
            value = clean_text(value)
            if not value:
                continue
            if attr in {"srcset", "data-srcset"}:
                value = first_srcset_url(value)
                if not value:
                    continue
            if source.absolute or attr in {"href", "src", "srcset", "data-srcset"}:
                value = urljoin(page.base_url, value)
            return value, matches
        return None, matches
    if stype == "constant":
        value = source.value or ""
        return (value if value.strip() else None), 1
    raise ValueError(f"unsupported manual source type: {stype!r}")


def _drop_excluded(element: etree._Element, selectors: tuple[Any, ...]) -> None:
    for selector in selectors:
        for child in select_elements(element, selector, "source.exclude_selectors"):
            child.drop_tree()


def _coerce_value(field_type: str, raw: str, page_url: str) -> tuple[bool, Any]:
    text = raw.strip()
    if field_type in {"text", "html"}:
        return True, raw
    if field_type == "number":
        if not _NUMBER_RE.match(text):
            return False, None
        try:
            decimal_value = Decimal(text)
        except InvalidOperation:
            return False, None
        if not decimal_value.is_finite():
            return False, None
        if "." in text:
            number = float(text)
            if not math.isfinite(number):
                return False, None
            return True, number
        try:
            return True, int(text)
        except ValueError:
            return False, None
    if field_type == "date":
        if _DATE_RE.match(text):
            try:
                date.fromisoformat(text)
            except ValueError:
                return False, None
            return True, text
        if _DATETIME_RE.match(text):
            try:
                datetime.fromisoformat(text)
            except ValueError:
                return False, None
            return True, text
        return False, None
    if field_type == "url":
        candidate = urljoin(page_url, text)
        try:
            parsed = urlparse(candidate)
        except ValueError:
            return False, None
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            return False, None
        return True, candidate
    return False, None


def resolve_next_page(
    plan: ManualPlan,
    page: HtmlPage,
    *,
    current_page_number: int | None = None,
) -> NextPage:
    """Resolve the next page address for a compiled ``advance`` configuration."""
    advance = plan.advance
    if advance.type == "none":
        return NextPage(None, "advance_none")
    if advance.type == "page_param":
        return NextPage(
            plan.next_page_param_url(page.url, current_page_number),
            "page_param",
        )
    if advance.type == "next_link":
        if advance.selector is not None:
            elements = page.select(advance.selector, "advance.selector")
        elif advance.rel:
            token = advance.rel
            elements = page.select(
                f'a[rel~="{token}"], link[rel~="{token}"]', "advance.rel"
            )
        else:
            elements = []
        if not elements:
            return NextPage(None, "no_next_link")
        href = elements[0].get("href")
        href_text = clean_text(href)
        if not href_text:
            return NextPage(None, "no_next_link")
        absolute = urljoin(page.url, href_text)
        try:
            parsed = urlparse(absolute)
        except ValueError:
            return NextPage(None, "invalid_next_link")
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            return NextPage(None, "invalid_next_link")
        return NextPage(absolute, "next_link")
    return NextPage(None, "unsupported_advance")


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value == "")


def _token(value: tuple[Any, str]) -> tuple[str, Any]:
    raw, field_type = value
    if field_type == "number" and isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return ("number", float(raw))
    return (field_type, raw)


def _unique_codes(codes: Any) -> tuple[str, ...]:
    seen: list[str] = []
    for code in codes:
        if code not in seen:
            seen.append(code)
    return tuple(seen)


def _add_row_code(row: RowResult, code: str) -> RowResult:
    if code in row.issue_codes:
        return row
    return replace(row, issue_codes=(*row.issue_codes, code))
