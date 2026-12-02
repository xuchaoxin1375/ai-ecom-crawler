"""Static rule checks that do not need a network request.

The host used to detect an invalid selector only while extracting a real product
page.  ``lxml.cssselect`` accepts some selectors in its parser but fails later
when translating them to XPath (for example ``:not(:first-of-type)``), and the
bounded validation reports only ``plan_error`` for every page.  Compiling every
selector before the fetch makes that class of failure explicit and lets the
build agent repair it without spending the request budget.

``preflight_rule`` wraps the runtime loader and these selector checks into one
report shared by the build path, managed worker and ``preflight`` CLI.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml
from lxml import etree
from lxml.cssselect import CSSSelector

from ecom_crawler.executor.errors import PlanError
from ecom_crawler.executor.selector import parse_selector
from ecom_crawler.runtime.rule import RuleError, RulePackage, load_rule

# ``wait_selector`` is interpreted by Playwright, which supports a wider
# selector syntax than lxml; it must not be checked with the static extractor.
SKIP_SELECTOR_KEYS = {"wait_selector", "wait_selector_state"}
SELECTOR_LIST_KEYS = {"exclude_selectors"}
EXTRA_SELECTOR_KEYS = {"container"}
SUPPORTED_ENGINES = {"static", "browser", "stealth"}


def _selector_entries(value: Any, path: str) -> Iterator[tuple[str, str, str, str]]:
    """Yield ``(path, syntax, expression, error)`` for one selector value."""
    if isinstance(value, str):
        if value.strip():
            yield path, "css", value, ""
        else:
            yield path, "invalid", str(value), "selector must not be empty"
        return
    if isinstance(value, dict):
        try:
            syntax, expression = parse_selector(value, path)
        except PlanError as exc:
            yield path, "invalid", str(value), str(exc)
            return
        yield path, syntax, expression, ""
        return
    yield path, "invalid", str(value), "selector must be a string or {xpath: '...'}"


def iter_selectors(
    value: Any, path: str = ""
) -> Iterator[tuple[str, str, str, str]]:
    """Yield every CSS/XPath selector in a rule with its syntax and path."""
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            next_path = f"{path}.{key_text}" if path else key_text
            if key_text in SKIP_SELECTOR_KEYS:
                continue
            if key_text == "xpath":
                if isinstance(item, str) and item.strip():
                    yield next_path, "xpath", item, ""
                elif item is not None:
                    yield next_path, "invalid", str(item), "xpath must be a non-empty string"
                continue
            if (
                key_text == "selector"
                or key_text.endswith("_selector")
                or key_text in EXTRA_SELECTOR_KEYS
            ):
                yield from _selector_entries(item, next_path)
                continue
            if key_text in SELECTOR_LIST_KEYS:
                if isinstance(item, list):
                    for index, selector in enumerate(item):
                        yield from _selector_entries(
                            selector, f"{next_path}[{index}]"
                        )
                elif item is not None:
                    yield next_path, "invalid", str(item), "expected a list of selectors"
                continue
            yield from iter_selectors(item, next_path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_selectors(item, f"{path}[{index}]")


def iter_selector_skips(
    value: Any, path: str = ""
) -> Iterator[dict[str, str]]:
    """Yield browser-interpreted selectors that static checks do not compile."""
    if isinstance(value, dict):
        for key, item in value.items():
            key_text = str(key)
            next_path = f"{path}.{key_text}" if path else key_text
            if key_text in SKIP_SELECTOR_KEYS and isinstance(item, str) and item.strip():
                yield {
                    "path": next_path,
                    "selector": item,
                    "reason": "checked by the browser engine at runtime",
                }
                continue
            yield from iter_selector_skips(item, next_path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_selector_skips(item, f"{path}[{index}]")


def check_rule_selectors(rule: dict[str, Any]) -> list[dict[str, str]]:
    """Return every CSS/XPath selector that lxml cannot compile."""
    errors: list[dict[str, str]] = []
    for path, syntax, expression, error in iter_selectors(rule):
        if error:
            errors.append(
                {
                    "path": path,
                    "syntax": syntax,
                    "selector": expression,
                    "error": error,
                }
            )
            continue
        try:
            if syntax == "css":
                CSSSelector(expression)
            else:
                etree.XPath(expression)
        except Exception as exc:  # noqa: BLE001 - cssselect/lxml error boundary
            errors.append(
                {
                    "path": path,
                    "syntax": syntax,
                    "selector": expression,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
    return errors


def format_selector_errors(
    errors: list[dict[str, str]], *, limit: int = 5
) -> str:
    """Format selector errors for a build record and a repair prompt."""
    parts = [
        f"{item.get('path') or 'selector'} = {item.get('selector')!r} "
        f"({item.get('syntax', 'css')}: {item.get('error')})"
        for item in errors[:limit]
    ]
    suffix = f"; {len(errors) - limit} more" if len(errors) > limit else ""
    has_non_css = any(item.get("syntax", "css") != "css" for item in errors)
    label = "invalid selector(s)" if has_non_css else "invalid CSS selector(s)"
    return f"{label}: " + "; ".join(parts) + suffix


def _normalize_engine(value: Any) -> str:
    engine = str(value or "static").strip().lower()
    if engine == "http_json":
        return "static"
    return engine if engine in SUPPORTED_ENGINES else "static"


def _engine_summary(raw: dict[str, Any]) -> dict[str, Any]:
    kind = str(raw.get("kind") or "")
    fetch = raw.get("fetch") if isinstance(raw.get("fetch"), dict) else {}
    default = _normalize_engine(fetch.get("default_engine", "static"))
    overrides: dict[str, str] = {}
    per_type = fetch.get("per_url_type") if isinstance(fetch.get("per_url_type"), dict) else {}
    for item_type, settings in per_type.items():
        if isinstance(settings, dict) and settings.get("engine"):
            overrides[str(item_type)] = _normalize_engine(settings["engine"])
    product_source = raw.get("product_source")
    if isinstance(product_source, dict) and product_source:
        navigation = overrides.get("navigation", default)
        overrides["shopify_json"] = "static" if navigation == "browser" else navigation
    engines = sorted({default, *overrides.values()})
    if kind == "hybrid":
        engines = sorted({*engines, "adapter"})
    return {
        "default": "adapter" if kind == "hybrid" else default,
        "per_url_type": overrides,
        "engines": engines,
        "requires_browser": kind == "hybrid" or bool({"browser", "stealth"} & set(engines)),
        "requires_stealth": "stealth" in engines,
    }


def _field_entries(raw: dict[str, Any]) -> list[dict[str, Any]]:
    extract = raw.get("extract")
    fields = extract.get("fields") if isinstance(extract, dict) else None
    if not isinstance(fields, dict):
        return []
    entries: list[dict[str, Any]] = []
    for path, value in fields.items():
        if not isinstance(value, dict):
            continue
        fallbacks = value.get("fallbacks")
        fallback_types = [
            str(item.get("type"))
            for item in fallbacks or []
            if isinstance(item, dict) and item.get("type")
        ]
        entries.append(
            {
                "path": str(path),
                "required": bool(value.get("required")),
                "fallback_types": fallback_types,
            }
        )
    return entries


def preflight_rule(
    path: str | Path, *, rule: RulePackage | None = None
) -> dict[str, Any]:
    """Return a deterministic, network-free report for one rule package."""

    rule_path = Path(path).resolve()
    report: dict[str, Any] = {
        "ok": False,
        "path": str(rule_path),
        "rule_id": None,
        "rule_version": None,
        "schema_version": None,
        "kind": None,
        "market": None,
        "package": None,
        "engines": {},
        "fields": [],
        "selectors": {"checked": 0, "skipped": [], "errors": []},
        "errors": [],
        "warnings": [],
    }
    raw: dict[str, Any] = {}
    try:
        loaded = yaml.safe_load(rule_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            raw = loaded
    except (OSError, yaml.YAMLError) as exc:
        report["errors"].append(
            {
                "code": "RULE_UNREADABLE",
                "message": f"{type(exc).__name__}: {exc}",
            }
        )
        return report

    report.update(
        {
            "rule_id": raw.get("rule_id"),
            "rule_version": raw.get("rule_version"),
            "schema_version": str(raw.get("schema_version")) if raw.get("schema_version") else None,
            "kind": raw.get("kind"),
        }
    )
    site = raw.get("site") if isinstance(raw.get("site"), dict) else {}
    report["market"] = site.get("market")
    report["engines"] = _engine_summary(raw)
    report["fields"] = _field_entries(raw)

    selector_errors = check_rule_selectors(raw)
    skipped = list(iter_selector_skips(raw))
    report["selectors"] = {
        "checked": sum(1 for _ in iter_selectors(raw)),
        "skipped": skipped,
        "errors": selector_errors,
    }
    for item in selector_errors:
        report["errors"].append(
            {
                "code": "SELECTOR_INVALID",
                "path": item["path"],
                "syntax": item.get("syntax", "css"),
                "message": f"{item['selector']!r}: {item['error']}",
            }
        )

    if report["engines"].get("requires_browser") is False and skipped:
        report["warnings"].append(
            {
                "code": "WAIT_SELECTOR_WITHOUT_BROWSER",
                "message": "wait_selector is declared but no browser engine is configured",
                "paths": [item["path"] for item in skipped],
            }
        )

    try:
        loaded_rule = rule or load_rule(rule_path)
    except (RuleError, OSError) as exc:
        report["errors"].append(
            {"code": "RULE_INVALID", "message": f"{type(exc).__name__}: {exc}"}
        )
        return report

    report.update(
        {
            "rule_id": loaded_rule.rule_id,
            "rule_version": loaded_rule.rule_version,
            "schema_version": str(loaded_rule.raw.get("schema_version")),
            "kind": loaded_rule.kind,
            "market": loaded_rule.site.get("market"),
        }
    )
    try:
        report["package"] = {
            "sha256": loaded_rule.package_sha256,
            "files": loaded_rule.package_file_entries(),
        }
    except (OSError, RuleError) as exc:
        report["errors"].append(
            {
                "code": "PACKAGE_UNREADABLE",
                "message": f"{type(exc).__name__}: {exc}",
            }
        )
        return report
    report["ok"] = not report["errors"]
    return report


def format_preflight_errors(report: dict[str, Any], *, limit: int = 5) -> str:
    errors = report.get("errors") or []
    selector_errors = [item for item in errors if item.get("code") == "SELECTOR_INVALID"]
    other_errors = [item for item in errors if item.get("code") != "SELECTOR_INVALID"]

    def describe(items: list[dict[str, Any]]) -> str:
        parts: list[str] = []
        for item in items[:limit]:
            path = f"{item['path']}: " if item.get("path") else ""
            parts.append(f"{path}{item.get('message')}")
        suffix = f"; {len(items) - limit} more" if len(items) > limit else ""
        return "; ".join(parts) + suffix

    groups: list[str] = []
    if selector_errors:
        has_non_css = any(
            item.get("syntax", "css") != "css" for item in selector_errors
        )
        label = "invalid selector(s)" if has_non_css else "invalid CSS selector(s)"
        groups.append(f"{label}: {describe(selector_errors)}")
    if other_errors:
        groups.append(f"rule error(s): {describe(other_errors)}")
    return "; ".join(groups)
