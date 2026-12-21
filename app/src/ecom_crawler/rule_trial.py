"""Evaluate a declared product rule against one saved HTML sample."""

from __future__ import annotations

import gzip
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .executor.errors import PlanError
from .executor.extract import (
    FieldDiagnostics,
    HtmlPage,
    RowDiagnostic,
    extract_product,
    extract_rows,
)
from .executor.runner import normalize_origin, normalize_url, validate_product
from .model import ContractError
from .runtime.browser import is_challenge_title
from .runtime.rule import RulePackage, load_rule

MAX_SAMPLE_BYTES = 4 * 1024 * 1024
MAX_PREVIEW_CHARS = 160
MAX_ROW_TRIAL_ROWS = 20
_SELECTED_STATUSES = {"selected", "selected_without_currency"}
_SECRET_MARKER = re.compile(
    r"""\b(?:authorization|cookie|password|passwd|secret|token|api[-_ ]?key)["']?\s*[:=]|\bbearer\s+""",
    re.IGNORECASE,
)
_EMBEDDED_URL = re.compile(r"https?://[^\s<>\u0022\u0027]+", re.IGNORECASE)


def _without_url_metadata(value: str) -> str:
    try:
        parsed = urlsplit(value)
    except ValueError:
        return "[hidden]"
    return parsed._replace(
        netloc=parsed.netloc.rsplit("@", 1)[-1], query="", fragment="",
    ).geturl()


def _preview(field_name: str, value: Any) -> str | int | float | None:
    if value is None or field_name == "description_html":
        return None
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if not isinstance(value, str) or "<" in value or ">" in value or _SECRET_MARKER.search(value):
        return None
    if field_name in {"source_url", "primary_image_url"}:
        value = _without_url_metadata(value)
    else:
        value = _EMBEDDED_URL.sub(lambda match: _without_url_metadata(match[0]), value)
    return value[:MAX_PREVIEW_CHARS] + ("…" if len(value) > MAX_PREVIEW_CHARS else "")


def validate_rule_sample_url(rule: RulePackage, url: str) -> None:
    try:
        parsed = urlsplit(url)
        _ = parsed.port
    except ValueError as exc:
        raise ContractError("sample URL is invalid") from exc
    if (
        len(url) > 2048 or any(char.isspace() for char in url)
        or parsed.scheme not in {"http", "https"} or not parsed.hostname
        or parsed.username is not None or parsed.password is not None
    ):
        raise ContractError("sample URL must be an absolute HTTP(S) URL without credentials")
    if (
        normalize_origin(url) not in {normalize_origin(origin) for origin in rule.site["allowed_origins"]}
        or not (parsed.path or "/").startswith(tuple(rule.site["allowed_path_prefixes"]))
    ):
        raise ContractError("sample URL is outside the rule's allowed origins or paths")


def inspect_rule_sample(
    rule_file: Path,
    html_file: Path,
    url: str,
    *,
    show_values: bool = False,
    scope: str = "product",
) -> dict[str, Any]:
    try:
        rule = load_rule(rule_file)
    except (OSError, UnicodeError) as exc:
        raise ContractError("could not read the rule as UTF-8 YAML") from exc
    validate_rule_sample_url(rule, url)
    try:
        if not html_file.is_file():
            raise ContractError("HTML sample must be a local file")
        with html_file.open("rb") as raw:
            if html_file.suffix.lower() == ".gz":
                with gzip.GzipFile(fileobj=raw) as handle:
                    body = handle.read(MAX_SAMPLE_BYTES + 1)
            else:
                body = raw.read(MAX_SAMPLE_BYTES + 1)
    except (OSError, EOFError) as exc:
        raise ContractError("could not read the HTML sample") from exc
    return inspect_rule_html(rule, body, url, show_values=show_values, scope=scope)


def inspect_rule_html(
    rule: RulePackage,
    body: bytes,
    url: str,
    *,
    show_values: bool = False,
    scope: str = "product",
) -> dict[str, Any]:
    if scope not in {"product", "rows"}:
        raise ContractError("rule-test scope must be product or rows")
    if rule.kind != "declarative" or (scope == "product" and rule.product_source):
        raise ContractError(
            "rule-test requires a declarative product rule with HTML field extraction"
        )
    rule.validate_task_type("product")
    validate_rule_sample_url(rule, url)
    if not body.strip():
        raise ContractError("HTML sample is empty")
    if len(body) > MAX_SAMPLE_BYTES:
        raise ContractError(f"HTML sample exceeds {MAX_SAMPLE_BYTES} bytes")

    if scope == "rows":
        return _inspect_rule_rows(rule, body, url, show_values=show_values)

    plan = rule.product_plan()
    page = HtmlPage(body, url)
    report: dict[str, Any] = {
        "rule_id": rule.rule_id,
        "rule_version": rule.rule_version,
        "url": _without_url_metadata(url),
        "sample_bytes": len(body),
        "fields": {},
    }
    title = page.first("title")
    if title is not None and is_challenge_title(title.text_content()):
        return {**report, "ok": False, "validation_reasons": ["challenge_page"]}
    diagnostics = FieldDiagnostics(show_values=show_values)
    try:
        product = extract_product(page, plan, diagnostics=diagnostics)
    except PlanError as exc:
        raise ContractError("rule extraction failed; check the rule's selectors with preflight") from exc
    reasons = validate_product(product, plan)
    report.update(ok=not reasons, validation_reasons=reasons)
    for field_name in plan["extract"]["fields"]:
        attempts = []
        for trace in diagnostics.candidates.get(field_name, []):
            detail = {
                "fallback_index": trace.fallback_index,
                "candidate_index": trace.candidate_index,
                "extractor": trace.extractor,
                "source": _preview("", trace.source),
                "matches": trace.matches,
                "status": trace.status,
            }
            if show_values:
                detail.update(before=_preview(field_name, trace.before), after=_preview(field_name, trace.after))
            attempts.append(detail)
        field_report: dict[str, Any] = {
            "source": _preview("", product.sources.get(field_name)),
            "candidates": attempts,
        }
        extras = product.extras.get(field_name, {})
        quote = extras.get("json_ld_quote") or extras.get("embedded_json_quote")
        if quote:
            field_report["quote_path"] = quote["path"]
            if show_values and quote.get("subject"):
                field_report["quote_subject"] = _preview("", quote["subject"])
        if show_values:
            field_report["value"] = _preview(field_name, product.values.get(field_name))
        report["fields"][field_name] = field_report
    return report


def _row_field_report(
    field_name: str,
    diagnostic: RowDiagnostic,
    *,
    show_values: bool,
) -> dict[str, Any]:
    attempts = []
    selected_source: str | None = None
    selected_after: Any = None
    traces = diagnostic.field_diagnostics.candidates.get(field_name, [])
    for trace in traces:
        detail = {
            "fallback_index": trace.fallback_index,
            "candidate_index": trace.candidate_index,
            "extractor": trace.extractor,
            "source": _preview("", trace.source),
            "matches": trace.matches,
            "status": trace.status,
        }
        if show_values:
            detail.update(
                before=_preview(field_name, trace.before),
                after=_preview(field_name, trace.after),
            )
        if selected_source is None and trace.status in _SELECTED_STATUSES:
            selected_source = trace.source
            selected_after = trace.after
        attempts.append(detail)
    if selected_source is None:
        selected_source = diagnostic.sources.get(field_name)
    field_report: dict[str, Any] = {
        "source": _preview("", selected_source),
        "candidates": attempts,
    }
    if show_values:
        value = (
            diagnostic.identity
            if field_name == "id"
            else diagnostic.values.get(field_name)
        )
        if value is None:
            value = selected_after
        field_report["value"] = _preview(field_name, value)
    return field_report


def _select_row_source(
    rule: RulePackage, url: str
) -> tuple[int, dict[str, Any]]:
    candidates = [
        (index, dict(source))
        for index, source in enumerate(rule.sources)
        if source.get("type") == "listing"
        and isinstance(source.get("row"), dict)
    ]
    if not candidates:
        raise ContractError("rule has no listing row extraction configuration")
    normalized_url = normalize_url(url)
    for index, source in candidates:
        seed = str(source.get("url") or source.get("seed") or "")
        if seed and normalize_url(seed) == normalized_url:
            return index, source
    return candidates[0]


def _inspect_rule_rows(
    rule: RulePackage,
    body: bytes,
    url: str,
    *,
    show_values: bool,
) -> dict[str, Any]:
    source_index, source = _select_row_source(rule, url)
    row_config = source["row"]
    link_selector = (
        source.get("product_link_selector")
        or rule.discovery.get("link_selector")
        or ""
    )
    if not link_selector:
        raise ContractError("listing row source needs a product link selector")
    plan = rule.product_plan()
    page = HtmlPage(body, url)
    report: dict[str, Any] = {
        "rule_id": rule.rule_id,
        "rule_version": rule.rule_version,
        "url": _without_url_metadata(url),
        "sample_bytes": len(body),
        "scope": "rows",
        "source_index": source_index,
        "rows": {
            "matched": 0,
            "shown": 0,
            "truncated": False,
            "candidates": 0,
            "stats": {},
            "items": [],
        },
    }
    title = page.first("title")
    if title is not None and is_challenge_title(title.text_content()):
        return {**report, "ok": False, "validation_reasons": ["challenge_page"]}
    try:
        extracted = extract_rows(
            page,
            row_config,
            plan,
            link_selector=link_selector,
            collect_diagnostics=True,
            show_values=show_values,
        )
    except PlanError as exc:
        raise ContractError(
            "row extraction failed; check the row selectors with preflight"
        ) from exc

    field_names = list((row_config.get("fields") or {}).keys())
    if isinstance(row_config.get("id"), dict):
        field_names.append("id")
    items: list[dict[str, Any]] = []
    for diagnostic in extracted.diagnostics[:MAX_ROW_TRIAL_ROWS]:
        item: dict[str, Any] = {
            "row_index": diagnostic.row_index,
            "status": diagnostic.status,
            "fields": {},
        }
        if show_values:
            if diagnostic.link:
                item["url"] = _preview("source_url", diagnostic.link)
            if diagnostic.identity:
                item["id"] = _preview("", diagnostic.identity)
        if diagnostic.field_diagnostics.candidates:
            for field_name in field_names:
                item["fields"][field_name] = _row_field_report(
                    field_name, diagnostic, show_values=show_values
                )
        items.append(item)
    stats = {
        key: int(value)
        for key, value in extracted.stats.items()
        if key != "matched"
    }
    report["rows"] = {
        "matched": extracted.matched,
        "shown": len(items),
        "truncated": len(extracted.diagnostics) > len(items),
        "candidates": int(extracted.stats.get("candidates", 0)),
        "stats": stats,
        "items": items,
    }
    reasons: list[str] = []
    if extracted.matched == 0:
        reasons.append("no_rows_matched")
    elif int(extracted.stats.get("candidates", 0)) == 0:
        reasons.append("no_row_candidates")
    report.update(ok=not reasons, validation_reasons=reasons)
    return report
