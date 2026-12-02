"""CSS/XPath selector values shared by extraction and discovery.

A selector value is either a non-empty CSS selector string or a one-key
``{"xpath": "<expression>"}`` mapping.  Keeping the syntax explicit avoids
guessing from string prefixes and lets old CSS-only rules stay unchanged.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from lxml import etree

from .errors import PlanError

SelectorSyntax = str


def parse_selector(value: Any, path: str = "selector") -> tuple[SelectorSyntax, str]:
    """Return ``(syntax, expression)`` for one selector value."""
    if isinstance(value, str):
        expression = value.strip()
        if expression:
            return "css", expression
        raise PlanError(
            f"{path} must be a non-empty CSS selector or {{xpath: '...'}}"
        )
    if isinstance(value, Mapping):
        keys = set(value)
        expression = value.get("xpath")
        if (
            keys == {"xpath"}
            and isinstance(expression, str)
            and expression.strip()
        ):
            return "xpath", expression.strip()
        raise PlanError(
            f"{path} must be a non-empty CSS selector or {{xpath: '...'}}"
        )
    raise PlanError(
        f"{path} must be a non-empty CSS selector or {{xpath: '...'}}"
    )


def select_elements(
    element: etree._Element,
    value: Any,
    path: str = "selector",
) -> list[etree._Element]:
    """Run a selector value against *element* and return element results."""
    syntax, expression = parse_selector(value, path)
    try:
        if syntax == "css":
            result = element.cssselect(expression)
        else:
            result = element.xpath(expression)
    except Exception as exc:  # lxml/cssselect raises several parser errors
        label = "CSS" if syntax == "css" else "XPath"
        raise PlanError(
            f"invalid {label} selector {expression!r} at {path}: {exc}"
        ) from exc
    return [
        item for item in _as_result_list(result) if isinstance(item, etree._Element)
    ]


def select_values(
    element: etree._Element,
    value: Any,
    path: str = "selector",
) -> list[str]:
    """Return text values matched by a selector value.

    Elements contribute their text content.  XPath results that are already
    strings (for example ``text()`` or ``@href``) are used directly.
    """
    syntax, expression = parse_selector(value, path)
    try:
        result = (
            element.cssselect(expression)
            if syntax == "css"
            else element.xpath(expression)
        )
    except Exception as exc:  # lxml/cssselect raises several parser errors
        label = "CSS" if syntax == "css" else "XPath"
        raise PlanError(
            f"invalid {label} selector {expression!r} at {path}: {exc}"
        ) from exc
    return [
        text
        for item in _as_result_list(result)
        if (text := _result_text(item)) is not None
    ]


def xpath_values(
    element: etree._Element,
    expression: str,
    path: str = "xpath",
) -> list[Any]:
    """Evaluate one XPath expression and return its raw values."""
    try:
        return _as_result_list(element.xpath(expression))
    except Exception as exc:  # lxml raises XPathError and syntax errors
        raise PlanError(
            f"invalid XPath selector {expression!r} at {path}: {exc}"
        ) from exc


def to_playwright_selector(value: Any, path: str = "selector") -> str:
    """Convert a selector value to the Playwright selector string."""
    syntax, expression = parse_selector(value, path)
    return expression if syntax == "css" else f"xpath={expression}"


def _as_result_list(result: Any) -> list[Any]:
    if isinstance(result, list):
        return result
    return [result]


def _result_text(item: Any) -> str | None:
    if isinstance(item, etree._Element):
        return str(item.text_content())
    if isinstance(item, str):
        return item
    if isinstance(item, bool):
        return None
    if isinstance(item, (int, float)):
        return str(item)
    return None
