"""Evaluate a declared product rule against one saved HTML sample."""

from __future__ import annotations

import gzip
import math
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .executor.errors import PlanError
from .executor.extract import FieldDiagnostics, HtmlPage, extract_product
from .executor.runner import normalize_origin, validate_product
from .model import ContractError
from .runtime.browser import is_challenge_title
from .runtime.rule import RulePackage, load_rule

MAX_SAMPLE_BYTES = 4 * 1024 * 1024
MAX_PREVIEW_CHARS = 160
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
    rule_file: Path, html_file: Path, url: str, *, show_values: bool = False,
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
    return inspect_rule_html(rule, body, url, show_values=show_values)


def inspect_rule_html(
    rule: RulePackage, body: bytes, url: str, *, show_values: bool = False,
) -> dict[str, Any]:
    if rule.kind != "declarative" or rule.product_source:
        raise ContractError("rule-test requires a declarative product rule with HTML field extraction")
    rule.validate_task_type("product")
    validate_rule_sample_url(rule, url)
    if not body.strip():
        raise ContractError("HTML sample is empty")
    if len(body) > MAX_SAMPLE_BYTES:
        raise ContractError(f"HTML sample exceeds {MAX_SAMPLE_BYTES} bytes")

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
