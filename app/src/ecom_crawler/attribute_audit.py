"""Inventory visible attribute groups and specification tables in saved HTML.

This module is a diagnostic aid for build agents, not a runtime extractor.  It
answers "what attribute-like controls and tables can the page expose?" so the
agent can compare that inventory with the rule's ``options`` and description
blocks.  The same helpers back ``probe.py attributes`` and the local workspace
audit.

The inventory intentionally stays conservative: it reports candidate groups and
tables, while the agent remains responsible for classifying a group as a
purchasable option, a product specification, a variant table, or an exclusion.
"""

from __future__ import annotations

import re
from typing import Any

from lxml import html as lxml_html
from lxml.html import HtmlElement

DEFAULT_CONTAINERS = (
    '//*[@id="product_info"]',
    '//*[@id="center_column"]',
    "//main",
    '//*[contains(@itemtype, "Product")]',
    '//*[contains(concat(" ", normalize-space(@class), " "), " product-detail ")]',
    "//body",
)
EXCLUDED_TAGS = {"header", "footer", "nav", "aside"}
EXCLUDED_MARKER_RE = re.compile(
    r"breadcrumb|product-list|products|related|reviews?|newsletter|cookie|"
    r"socialsharing|other-info|product-navigation|recommend|product_card|"
    r"upsell|cross-sell|bundle|frequently|cart|basket|checkout|quantity",
    re.IGNORECASE,
)
PLACEHOLDER_VALUES = {
    "",
    "-",
    "...",
    "select",
    "select first:",
    "please select",
    "choose...",
    "elegir",
    "seleccionar",
}
QUANTITY_RE = re.compile(
    r"quantity|qty|cantidad|quantit|menge|数量", re.IGNORECASE
)
NON_PRODUCT_RE = re.compile(
    r"sort|order by|currency|language|country|filter|page|view|moneda|idioma|"
    r"pa[ií]s|ordenar|filtrar|results per",
    re.IGNORECASE,
)
SPEC_HINT_RE = re.compile(
    r"spec|model|medici|talla|size|technical|feature|detalle|"
    r"caracter[ií]stica|规格|参数",
    re.IGNORECASE,
)
MAX_GROUPS = 40
MAX_VALUES = 60
MAX_TABLES = 20
MAX_ROWS = 80


def inventory_html(
    html: str,
    *,
    url: str = "",
    container_selector: str = "",
) -> dict[str, Any]:
    """Return option-like groups, tables and key/value blocks from one page."""

    tree = lxml_html.fromstring(html)
    root = _select_root(tree, container_selector)
    groups: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    for element in root.xpath(".//select"):
        if _is_excluded(element):
            continue
        _append_group(
            groups,
            seen,
            _label_for(element),
            "option",
            element,
            _values_from_select(element),
        )

    for element in root.xpath('.//*[@role="radiogroup"]'):
        if _is_excluded(element):
            continue
        _append_group(
            groups,
            seen,
            _label_for(element),
            "option",
            element,
            _values_from_roles(element, "radio"),
        )

    for element in root.xpath('.//*[@role="listbox"]'):
        if _is_excluded(element):
            continue
        _append_group(
            groups,
            seen,
            _label_for(element),
            "option",
            element,
            _values_from_roles(element, "option"),
        )

    for name, elements in _radio_groups(root).items():
        values = [
            _clean(
                element.get("aria-label")
                or element.get("data-label")
                or element.get("value")
                or ""
            )
            for element in elements
        ]
        _append_group(
            groups,
            seen,
            _label_for(elements[0]) or name,
            "option",
            elements[0],
            values,
        )

    tables = _tables(root)
    key_values = _key_value_blocks(root)
    return {
        "ok": True,
        "command": "attributes",
        "url": url,
        "container": _element_selector(root),
        "groups": groups[:MAX_GROUPS],
        "tables": tables[:MAX_TABLES],
        "key_values": key_values[:MAX_GROUPS],
        "summary": {
            "option_groups": len(groups),
            "option_values": sum(len(group["values"]) for group in groups),
            "tables": len(tables),
            "key_value_blocks": len(key_values),
        },
    }


def compare_option_groups(
    inventory: dict[str, Any],
    options_value: str,
) -> list[dict[str, Any]]:
    """Compare visible option groups with the rule's serialized ``options``."""

    parsed = parse_option_groups(options_value)
    parsed_by_key = {_key(item["name"]): item for item in parsed}
    results: list[dict[str, Any]] = []
    for group in inventory.get("groups") or []:
        label = str(group.get("label") or "")
        if not label or QUANTITY_RE.search(label) or NON_PRODUCT_RE.search(label):
            continue
        values = [str(value) for value in group.get("values") or [] if value]
        if len(values) < 2:
            continue
        actual = parsed_by_key.get(_key(label))
        if actual is None:
            results.append(
                {
                    "group": label,
                    "status": "missing",
                    "visible_values": values,
                    "extracted_values": [],
                    "selector": group.get("selector"),
                }
            )
            continue
        actual_values = [str(value) for value in actual.get("values") or []]
        visible_keys = {_key(value) for value in values}
        actual_keys = {_key(value) for value in actual_values}
        missing = [value for value in values if _key(value) not in actual_keys]
        extra = [value for value in actual_values if _key(value) not in visible_keys]
        status = "partial" if missing or extra else "complete"
        results.append(
            {
                "group": label,
                "status": status,
                "visible_values": values,
                "extracted_values": actual_values,
                "missing_values": missing,
                "extra_values": extra,
                "selector": group.get("selector"),
            }
        )
    return results


def table_flattening_warnings(
    rule_payload: dict[str, Any],
    html: str,
) -> list[dict[str, Any]]:
    """Report text-only extraction of a block that contains a real table."""

    tree = lxml_html.fromstring(html)
    extract = rule_payload.get("extract")
    fields = extract.get("fields") if isinstance(extract, dict) else None
    description = fields.get("description_html") if isinstance(fields, dict) else None
    fallbacks = description.get("fallbacks") if isinstance(description, dict) else None
    if not isinstance(fallbacks, list):
        return []
    warnings: list[dict[str, Any]] = []
    for fallback in fallbacks:
        if not isinstance(fallback, dict) or fallback.get("type") != "compose":
            continue
        for part in fallback.get("parts") or []:
            if not isinstance(part, dict):
                continue
            if str(part.get("type") or "") not in {"css_text", "xpath_text"}:
                continue
            selector = str(part.get("selector") or "").strip()
            if not selector or selector.startswith("{{xpath:"):
                continue
            node = _select_simple(tree, selector)
            if node is None:
                continue
            table = node.xpath(".//table")
            if not table:
                continue
            rows = len(table[0].xpath(".//tr"))
            columns = max(
                (len(row.xpath("./td|./th")) for row in table[0].xpath(".//tr")),
                default=0,
            )
            if rows < 2 or columns < 2:
                continue
            warnings.append(
                {
                    "selector": selector,
                    "label": part.get("label") or "",
                    "rows": rows,
                    "columns": columns,
                    "message": (
                        "css_text flattens a real table; use css_html for the "
                        "block or move the table to a structured field"
                    ),
                }
            )
    return warnings


def parse_option_groups(value: str) -> list[dict[str, Any]]:
    """Parse the legacy ``Name#A|B~Name#C`` option string."""

    groups: list[dict[str, Any]] = []
    for raw_group in _split_escaped(value or "", "~"):
        if not raw_group:
            continue
        name, separator, raw_values = raw_group.partition("#")
        if not separator:
            continue
        name = _unescape(name).strip()
        if not name:
            continue
        values = [
            _unescape(item).strip()
            for item in _split_escaped(raw_values, "|")
            if _unescape(item).strip()
        ]
        if values:
            groups.append({"name": name, "values": values})
    return groups


def _select_root(tree: HtmlElement, selector: str) -> HtmlElement:
    candidates = [selector] if selector else list(DEFAULT_CONTAINERS)
    for candidate in candidates:
        if candidate.startswith("//"):
            nodes = tree.xpath(candidate)
        else:
            node = _select_simple(tree, candidate)
            nodes = [node] if node is not None else []
        if nodes:
            return nodes[0]
    return tree


def _select_simple(tree: HtmlElement, selector: str) -> HtmlElement | None:
    """Resolve the small CSS subset used by build briefs.

    Supported forms: ``#id``, ``.class``, ``tag`` and ``tag.class``.  A
    comma-separated list returns the first match in document order.
    """

    for candidate in selector.split(","):
        candidate = candidate.strip()
        if not candidate:
            continue
        if candidate.startswith("#"):
            expression = f'//*[@id="{_xpath_literal(candidate[1:])}"]'
        elif candidate.startswith("."):
            name = candidate[1:]
            expression = (
                "//*[contains(concat(' ', normalize-space(@class), ' '), "
                f"' {_xpath_literal(name)} ')]"
            )
        elif "." in candidate:
            tag, name = candidate.split(".", 1)
            expression = (
                f"//{tag}[contains(concat(' ', normalize-space(@class), ' '), "
                f"' {_xpath_literal(name)} ')]"
            )
        else:
            expression = f"//{candidate}"
        try:
            nodes = tree.xpath(expression)
        except Exception:  # noqa: BLE001 - a bad selector is reported elsewhere
            nodes = []
        if nodes:
            return nodes[0]
    return None


def _element_selector(element: HtmlElement) -> str:
    if element.get("id"):
        return f"#{element.get('id')}"
    classes = [str(item) for item in (element.get("class") or "").split() if item]
    if classes:
        return element.tag + "." + ".".join(classes[:3])
    return element.tag


def _is_excluded(element: HtmlElement) -> bool:
    current = element
    while current is not None:
        if isinstance(current.tag, str) and current.tag.lower() in EXCLUDED_TAGS:
            return True
        marker = " ".join(
            [
                str(current.get("id") or ""),
                *[str(item) for item in (current.get("class") or "").split()],
            ]
        )
        if marker and EXCLUDED_MARKER_RE.search(marker):
            return True
        current = current.getparent()
    return False


def _append_group(
    groups: list[dict[str, Any]],
    seen: set[tuple[str, str]],
    label: str,
    kind: str,
    element: HtmlElement,
    values: list[str],
) -> None:
    cleaned: list[str] = []
    seen_values: set[str] = set()
    for value in values:
        text = _clean(value)
        if not text or _key(text) in PLACEHOLDER_VALUES:
            continue
        marker = _key(text)
        if marker in seen_values:
            continue
        seen_values.add(marker)
        cleaned.append(text)
    if not label or len(cleaned) < 2:
        return
    marker = (_key(label), kind)
    if marker in seen:
        return
    seen.add(marker)
    groups.append(
        {
            "label": label,
            "kind": kind,
            "selector": _element_selector(element),
            "values": cleaned[:MAX_VALUES],
        }
    )


def _values_from_select(element: HtmlElement) -> list[str]:
    values = []
    for option in element.xpath(".//option"):
        if option.get("disabled") is not None or option.get("hidden") is not None:
            continue
        values.append(option.get("value") or _text(option))
    return values


def _values_from_roles(element: HtmlElement, role: str) -> list[str]:
    values = []
    for item in element.xpath(f'.//*[@role="{role}"]'):
        if item is element:
            continue
        if item.get("aria-disabled") == "true":
            continue
        values.append(
            item.get("aria-label")
            or item.get("data-value")
            or item.get("value")
            or _text(item)
        )
    return values


def _radio_groups(root: HtmlElement) -> dict[str, list[HtmlElement]]:
    result: dict[str, list[HtmlElement]] = {}
    for element in root.xpath('.//input[@type="radio"]'):
        name = str(element.get("name") or "").strip()
        if not name:
            continue
        result.setdefault(name, []).append(element)
    return {name: items for name, items in result.items() if len(items) >= 2}


def _label_for(element: HtmlElement) -> str:
    for attr in ("aria-label", "data-label", "title"):
        value = _clean(element.get(attr) or "")
        if value:
            return value
    element_id = str(element.get("id") or "").strip()
    if element_id:
        labels = element.xpath(f'//label[@for="{_xpath_literal(element_id)}"]')
        if labels:
            return _clean(_text(labels[0]))
    name = _clean(element.get("name") or "")
    if name:
        return name.replace("_", " ").replace("-", " ").strip()
    labels = element.xpath(
        "preceding::label[1] | preceding::legend[1] | "
        "preceding::h2[1] | preceding::h3[1] | preceding::h4[1]"
    )
    if labels:
        value = _clean(_text(labels[-1]))
        if value and len(value) <= 80:
            return value.rstrip(":").strip()
    return ""


def _tables(root: HtmlElement) -> list[dict[str, Any]]:
    tables: list[dict[str, Any]] = []
    for table in root.xpath(".//table"):
        rows = table.xpath(".//tr")
        if len(rows) < 2:
            continue
        columns = max((len(row.xpath("./td|./th")) for row in rows), default=0)
        if columns < 2:
            continue
        header = [_clean(_text(cell)) for cell in rows[0].xpath("./td|./th")]
        sample = [_clean(_text(cell)) for cell in rows[1].xpath("./td|./th")]
        marker = " ".join(
            [
                str(table.get("id") or ""),
                " ".join(str(item) for item in (table.get("class") or "").split()),
                _clean(_text(table))[:120],
            ]
        )
        captions = table.xpath("./caption")
        tables.append(
            {
                "selector": _element_selector(table),
                "caption": _clean(_text(captions[0])) if captions else "",
                "rows": min(len(rows), MAX_ROWS),
                "columns": columns,
                "header": header[:12],
                "sample_row": sample[:12],
                "likely_spec": bool(SPEC_HINT_RE.search(marker)),
            }
        )
    return tables


def _key_value_blocks(root: HtmlElement) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    for container in root.xpath(
        './/*[contains(@id, "specification") or contains(@class, "specification") or self::dl]'
    ):
        if container.tag == "dl":
            pairs = []
            for term in container.xpath("./dt"):
                values = term.xpath("./following-sibling::dd[1]")
                if values:
                    pairs.append(
                        {
                            "label": _clean(_text(term)),
                            "value": _clean(_text(values[0])),
                        }
                    )
            if pairs:
                blocks.append(
                    {
                        "selector": _element_selector(container),
                        "kind": "definition_list",
                        "pairs": pairs[:MAX_VALUES],
                    }
                )
            continue
        pairs = []
        for row in container.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), " row ")]'):
            cells = row.xpath("./div")
            if len(cells) < 2:
                continue
            label = _clean(_text(cells[0])).rstrip(":")
            value = _clean(_text(cells[1]))
            if label and value:
                pairs.append({"label": label, "value": value})
        if pairs:
            blocks.append(
                {
                    "selector": _element_selector(container),
                    "kind": "key_value",
                    "pairs": pairs[:MAX_VALUES],
                }
            )
    return blocks


def _text(element: HtmlElement) -> str:
    return element.text_content()


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _key(value: str) -> str:
    return _clean(value).casefold().rstrip(":").strip()


def _xpath_literal(value: str) -> str:
    if '"' not in value:
        return value
    if "'" not in value:
        return value.replace('"', "'")
    return value.replace('"', "&quot;")


def _split_escaped(value: str, separator: str) -> list[str]:
    parts: list[str] = []
    current: list[str] = []
    escaped = False
    for char in value:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            current.append(char)
            escaped = True
        elif char == separator:
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    parts.append("".join(current))
    return parts


def _unescape(value: str) -> str:
    return re.sub(r"\\(.)", r"\1", value)
