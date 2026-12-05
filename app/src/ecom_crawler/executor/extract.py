"""Declarative field extraction with the common e-commerce fallback order."""

from __future__ import annotations

import json
import re
import unicodedata
from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlparse

from lxml import etree
from lxml import html as lxml_html

from .errors import PlanError
from .normalize import (
    clean_description,
    clean_name,
    clean_text,
    first_srcset_url,
    inner_html,
    is_placeholder_option,
    normalize_currency,
    parse_number,
    serialize_option_groups,
    strip_site_suffix,
    text_to_html,
)
from .presets import expand_fallback
from .selector import select_elements, select_values, xpath_values
from .transforms import apply_transforms

JSON_LD_TYPE_XPATH = (
    '//script[translate(@type, "ABCDEFGHIJKLMNOPQRSTUVWXYZ", '
    '"abcdefghijklmnopqrstuvwxyz")="application/ld+json"]'
)

# A page can contain more than one Product JSON-LD block (for example a review
# widget that names the shop).  Prefer the block that looks like the real
# product offer; a bare name-only block is usually a widget or organisation.
PRODUCT_IDENTITY_KEYS = (
    "sku",
    "mpn",
    "gtin",
    "gtin8",
    "gtin12",
    "gtin13",
    "gtin14",
    "productID",
)


@dataclass
class FieldHit:
    value: Any
    source: str
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ExtractedProduct:
    values: dict[str, Any]
    sources: dict[str, str]
    extras: dict[str, dict[str, Any]]
    description_status: str
    partial_reason: str | None
    missing_reasons: dict[str, str]

    @property
    def price_amount(self) -> float | None:
        value = self.values.get("price.amount")
        return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None

    @property
    def price_currency(self) -> str:
        return str(self.values.get("price.currency", ""))


class HtmlPage:
    """Small wrapper around lxml with CSS/XPath selectors and JSON-LD helpers."""

    def __init__(self, body: bytes | str, url: str) -> None:
        self.url = url
        # Let lxml honour the document's declared charset (for example
        # iso-8859-1).  Forcing UTF-8 makes script/text access raise
        # UnicodeDecodeError on otherwise valid legacy pages.
        parser = lxml_html.HTMLParser(recover=True)
        try:
            payload = body.encode("utf-8") if isinstance(body, str) else body
            self.tree = lxml_html.document_fromstring(payload, parser=parser)
        except (etree.ParserError, ValueError):
            self.tree = lxml_html.document_fromstring("<html></html>", parser=parser)
        self._json_ld_product: dict[str, Any] | None | bool = False
        self._json_ld_group: dict[str, Any] | None | bool = False
        self.base_url = self._document_base_url()

    def _document_base_url(self) -> str:
        """Effective base for relative URL resolution, honouring ``<base href>``."""
        element = self.first("base[href]")
        href = clean_text(element.get("href")) if element is not None else ""
        if not href:
            return self.url
        candidate = urljoin(self.url, href)
        parsed = urlparse(candidate)
        if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
            return self.url
        return candidate

    def css(self, selector: str) -> list[etree._Element]:
        try:
            return self.tree.cssselect(selector)
        except Exception as exc:  # lxml/cssselect raises several parser errors
            raise PlanError(f"invalid CSS selector {selector!r}: {exc}") from exc

    def select(self, selector: Any, path: str = "selector") -> list[etree._Element]:
        """Run a CSS or XPath selector value against this page."""
        return select_elements(self.tree, selector, path)

    def first(self, selector: Any, path: str = "selector") -> etree._Element | None:
        elements = self.select(selector, path)
        return elements[0] if elements else None

    def values(self, selector: Any, path: str = "selector") -> list[str]:
        """Return text values for a CSS or XPath selector value."""
        return select_values(self.tree, selector, path)

    def xpath_values(self, expression: str, path: str = "xpath") -> list[Any]:
        """Evaluate one XPath expression against the document."""
        return xpath_values(self.tree, expression, path)

    def json_ld_product(self) -> dict[str, Any] | None:
        if self._json_ld_product is not False:
            return self._json_ld_product  # type: ignore[return-value]
        candidates: list[dict[str, Any]] = []
        for node in _iter_json_ld(self.tree):
            node_type = node.get("@type")
            types = [node_type] if isinstance(node_type, str) else node_type
            if isinstance(types, list) and "Product" in types:
                candidates.append(node)

        def product_rank(candidate: dict[str, Any]) -> tuple[int, int, int]:
            return (
                0 if "offers" in candidate else 1,
                0
                if any(key in candidate for key in PRODUCT_IDENTITY_KEYS)
                else 1,
                0 if "name" in candidate else 1,
            )

        product = min(candidates, key=product_rank, default=None)
        self._json_ld_product = product
        return product

    def json_ld_group(self) -> dict[str, Any] | None:
        """Return the ProductGroup node when it carries variant offers."""
        if self._json_ld_group is not False:
            return self._json_ld_group  # type: ignore[return-value]
        group: dict[str, Any] | None = None
        for node in _iter_json_ld(self.tree):
            node_type = node.get("@type")
            types = [node_type] if isinstance(node_type, str) else node_type
            if (
                isinstance(types, list)
                and "ProductGroup" in types
                and isinstance(node.get("hasVariant"), list)
            ):
                group = node
                break
        self._json_ld_group = group
        return group


def _iter_json_ld(tree: etree._Element) -> list[dict[str, Any]]:
    nodes: list[dict[str, Any]] = []
    for script in tree.xpath(JSON_LD_TYPE_XPATH):
        raw = script.text or ""
        if not raw.strip():
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        _walk_json(data, nodes)
    return nodes


def _walk_json(node: Any, out: list[dict[str, Any]]) -> None:
    if isinstance(node, dict):
        out.append(node)
        for value in node.values():
            if isinstance(value, (dict, list)):
                _walk_json(value, out)
    elif isinstance(node, list):
        for item in node:
            _walk_json(item, out)


def _resolve_json_path(node: Any, parts: list[str]) -> list[Any]:
    if not parts:
        if isinstance(node, list):
            resolved: list[Any] = []
            for item in node:
                resolved.extend(_resolve_json_path(item, []))
            return resolved
        return [node]
    key = parts[0]
    if isinstance(node, dict):
        if key not in node:
            return []
        return _resolve_json_path(node[key], parts[1:])
    if isinstance(node, list):
        if key.isdigit():
            index = int(key)
            if index < len(node):
                return _resolve_json_path(node[index], parts[1:])
            return []
        resolved = []
        for item in node:
            resolved.extend(_resolve_json_path(item, parts))
        return resolved
    return []


def _json_text(value: Any) -> str:
    if isinstance(value, bool):
        return ""
    if isinstance(value, str):
        return clean_text(value)
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, dict):
        for key in ("name", "url", "contentUrl", "@id", "value", "price"):
            if key in value:
                text = _json_text(value[key])
                if text:
                    return text
    if isinstance(value, list):
        for item in value:
            text = _json_text(item)
            if text:
                return text
    return ""


def _json_ld_option_values(page: HtmlPage, group_name: str) -> list[str]:
    """Collect one option group's values from ProductGroup variants."""
    group = page.json_ld_group()
    if group is None:
        return []
    variants = group.get("hasVariant")
    if not isinstance(variants, list):
        return []
    key = clean_text(group_name).casefold()
    values: list[str] = []
    seen: set[str] = set()
    for variant in variants:
        if not isinstance(variant, dict):
            continue
        if key in {"size", "sizes"}:
            value = _json_text(variant.get("size"))
        else:
            value = ""
            properties = variant.get("additionalProperty")
            if isinstance(properties, dict):
                properties = [properties]
            if isinstance(properties, list):
                for prop in properties:
                    if not isinstance(prop, dict):
                        continue
                    if clean_text(prop.get("name")).casefold() != key:
                        continue
                    value = _json_text(prop.get("value"))
                    if value:
                        break
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            values.append(value)
    return values


def _json_numbers(values: list[Any], locale: str) -> list[float]:
    numbers: list[float] = []
    for value in values:
        if isinstance(value, dict):
            numbers.extend(_json_numbers(list(value.values()), locale))
        elif isinstance(value, list):
            numbers.extend(_json_numbers(value, locale))
        else:
            number = parse_number(value, locale=locale, machine=True)
            if number is not None:
                numbers.append(number)
    return numbers


def _site_names(page: HtmlPage, plan: dict[str, Any]) -> list[str]:
    names: list[str] = []
    element = page.first('meta[property="og:site_name"]')
    if element is not None:
        names.append(clean_text(element.get("content")))
    names.append(clean_text(plan["site"].get("name")))
    return [name for name in dict.fromkeys(names) if name]


def extract_field(
    page: HtmlPage,
    field_name: str,
    spec: dict[str, Any],
    plan: dict[str, Any],
) -> FieldHit | None:
    field_transforms = spec.get("transforms") or []
    for fallback in spec["fallbacks"]:
        for candidate in expand_fallback(fallback):
            hit = _run_extractor(page, field_name, candidate, plan)
            if hit is None:
                continue
            transforms = [*(candidate.get("transforms") or []), *field_transforms]
            if transforms:
                result = apply_transforms(
                    hit.value,
                    transforms,
                    path=f"extract.fields.{field_name}.transforms",
                )
                if result is None:
                    continue
                extra = dict(hit.extra)
                extra["transforms"] = list(result.applied)
                hit = FieldHit(result.value, hit.source, extra)
            if _has_value(hit.value):
                return hit
    return None


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _run_extractor(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
) -> FieldHit | None:
    extractor_type = fallback["type"]
    label = str(fallback.get("label") or extractor_type)
    if extractor_type == "json_ld":
        return _extract_json_ld(page, field_name, fallback, plan, label)
    if extractor_type == "css_text":
        return _extract_css_text(page, field_name, fallback, plan, label)
    if extractor_type == "css_attr":
        return _extract_css_attr(page, fallback, label)
    if extractor_type == "css_html":
        return _extract_css_html(page, fallback, label)
    if extractor_type == "xpath_text":
        return _extract_xpath_text(page, field_name, fallback, plan, label)
    if extractor_type == "xpath_attr":
        return _extract_xpath_attr(page, fallback, label)
    if extractor_type == "xpath_html":
        return _extract_xpath_html(page, fallback, label)
    if extractor_type == "compose":
        return _extract_compose(page, field_name, fallback, plan, label)
    if extractor_type == "title":
        title = page.first("title")
        if title is None:
            return None
        text = strip_site_suffix(clean_text(title.text_content()), _site_names(page, plan))
        return FieldHit(text, label) if text else None
    if extractor_type == "breadcrumb":
        return _extract_breadcrumb(page, field_name, fallback, label)
    if extractor_type == "option_groups":
        return _extract_option_groups(page, fallback, label, plan)
    if extractor_type == "price_pair":
        return _extract_price_pair(page, fallback, plan, label)
    if extractor_type == "canonical":
        element = page.first('link[rel~="canonical"]')
        href = element.get("href") if element is not None else ""
        value = urljoin(page.base_url, clean_text(href)) if href else page.url
        return FieldHit(value, label)
    if extractor_type == "constant":
        return FieldHit(fallback["value"], label)
    raise PlanError(f"unsupported extractor type: {extractor_type!r}")


def _extract_json_ld(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
) -> FieldHit | None:
    product = page.json_ld_product()
    if product is None:
        return None
    path = str(fallback["path"])
    node = product
    if path.startswith("hasVariant"):
        group = page.json_ld_group()
        if group is not None:
            node = group
    values = _resolve_json_path(node, path.split("."))
    if not values:
        return None
    take = fallback.get("take")
    if field_name == "price.amount" or take in {"min_positive", "first_positive"}:
        numbers = _json_numbers(values, plan["site"].get("locale", ""))
        if not numbers:
            return None
        positive = [number for number in numbers if number > 0]
        if take == "first_positive":
            if not positive:
                return None
            amount = positive[0]
        else:
            amount = min(numbers)
        return FieldHit(
            amount,
            label,
            {"basis": fallback.get("tax_basis", "unspecified"), "machine": True},
        )
    if field_name == "description_html":
        raw = _json_text(values)
        if not raw:
            return None
        return FieldHit(
            clean_description(raw),
            label,
            {"description_status": fallback.get("description_status", "complete")},
        )
    if field_name == "options":
        return None
    text = _json_text(values)
    return FieldHit(text, label) if text else None


def _extract_css_text(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
) -> FieldHit | None:
    element = page.first(fallback["selector"])
    if element is None:
        return None
    text = clean_text(element.text_content())
    if not text:
        return None
    if fallback.get("strip_site_suffix"):
        text = strip_site_suffix(text, _site_names(page, plan))
    extra: dict[str, Any] = {"machine": False}
    if field_name == "description_html":
        extra["description_status"] = fallback.get("description_status", "complete")
    return FieldHit(text, label, extra)


def _extract_css_attr(
    page: HtmlPage,
    fallback: dict[str, Any],
    label: str,
) -> FieldHit | None:
    element = page.first(fallback["selector"])
    if element is None:
        return None
    value = clean_text(element.get(fallback["attr"]))
    if not value:
        return None
    if fallback["attr"] in {"srcset", "data-srcset"}:
        value = first_srcset_url(value)
        if not value:
            return None
    if fallback.get("absolute") or fallback["attr"] in {"href", "src", "srcset", "data-srcset"}:
        value = urljoin(page.base_url, value)
    return FieldHit(value, label, {"machine": True})


def _extract_css_html(
    page: HtmlPage,
    fallback: dict[str, Any],
    label: str,
) -> FieldHit | None:
    element = page.first(fallback["selector"])
    if element is None:
        return None
    excluded = fallback.get("exclude_selectors") or []
    if excluded:
        element = deepcopy(element)
        for selector in excluded:
            for child in select_elements(
                element, selector, "extract.fields.css_html.exclude_selectors"
            ):
                child.drop_tree()
    raw = inner_html(element)
    if not raw.strip():
        return None
    return FieldHit(
        raw,
        label,
        {"description_status": fallback.get("description_status", "complete")},
    )


def _extract_xpath_text(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
) -> FieldHit | None:
    expression = str(fallback["xpath"])
    values = page.xpath_values(
        expression, f"extract.fields.{field_name}.fallbacks.xpath"
    )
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
        if not text:
            continue
        if fallback.get("strip_site_suffix"):
            text = strip_site_suffix(text, _site_names(page, plan))
        extra: dict[str, Any] = {"machine": False}
        if field_name == "description_html":
            extra["description_status"] = fallback.get(
                "description_status", "complete"
            )
        return FieldHit(text, label, extra)
    return None


def _extract_xpath_attr(
    page: HtmlPage,
    fallback: dict[str, Any],
    label: str,
) -> FieldHit | None:
    expression = str(fallback["xpath"])
    attr = str(fallback["attr"])
    values = page.xpath_values(expression, "extract.fields.xpath_attr")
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
        if fallback.get("absolute") or attr in {
            "href",
            "src",
            "srcset",
            "data-srcset",
        }:
            value = urljoin(page.base_url, value)
        return FieldHit(value, label, {"machine": True})
    return None


def _extract_xpath_html(
    page: HtmlPage,
    fallback: dict[str, Any],
    label: str,
) -> FieldHit | None:
    elements = page.select(
        {"xpath": str(fallback["xpath"])}, "extract.fields.xpath_html"
    )
    if not elements:
        return None
    element = deepcopy(elements[0])
    excluded = fallback.get("exclude_selectors") or []
    if excluded:
        for selector in excluded:
            for child in select_elements(
                element, selector, "extract.fields.xpath_html.exclude_selectors"
            ):
                child.drop_tree()
    raw = inner_html(element)
    if not raw.strip():
        return None
    return FieldHit(
        raw,
        label,
        {"description_status": fallback.get("description_status", "complete")},
    )


def _extract_compose(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
) -> FieldHit | None:
    blocks: list[str] = []
    shared_excludes = list(fallback.get("exclude_selectors") or [])
    for part in fallback.get("parts") or []:
        part_spec = dict(part)
        if part_spec.get("type") in (None, ""):
            if part_spec.get("selector") is not None:
                part_spec["type"] = "css_html"
            elif part_spec.get("xpath") is not None:
                part_spec["type"] = "xpath_html"
            else:
                part_spec["type"] = ""
        if shared_excludes:
            part_spec["exclude_selectors"] = [
                *list(part.get("exclude_selectors") or []),
                *shared_excludes,
            ]
        hit = _run_extractor(page, field_name, part_spec, plan)
        if hit is None or not _has_value(hit.value):
            continue
        value = hit.value
        if not isinstance(value, str) or not value.strip():
            continue
        if part_spec["type"] in {"css_html", "xpath_html", "json_ld"}:
            blocks.append(value)
        else:
            blocks.append(text_to_html(value))
    if not blocks:
        return None
    merged = _merge_description_blocks(
        blocks,
        dedupe=bool(fallback.get("dedupe", True)),
        max_chars=int(fallback.get("max_chars", 50000)),
    )
    if not merged.strip():
        return None
    return FieldHit(
        merged,
        label,
        {
            "description_status": fallback.get("description_status", "complete"),
            "parts": len(blocks),
        },
    )


def _description_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"\s+", " ", text).strip()


def _normalized_for_match(value: str) -> str:
    text = unicodedata.normalize("NFKD", value)
    text = "".join(char for char in text if not unicodedata.combining(char))
    text = text.casefold()
    return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", text)


def _merge_description_blocks(
    blocks: list[str], *, dedupe: bool, max_chars: int
) -> str:
    """Merge HTML fragments in DOM order and drop duplicated/contained blocks."""
    prepared: list[tuple[str, str]] = []
    for block in blocks:
        text = _description_text(block)
        if not text:
            continue
        prepared.append((block, text))
    if dedupe:
        kept: list[tuple[str, str]] = []
        for block, text in prepared:
            normalized = _normalized_for_match(text)
            replaced = False
            for index, (existing_block, existing_text) in enumerate(kept):
                existing_norm = _normalized_for_match(existing_text)
                if normalized == existing_norm:
                    replaced = True
                    break
                if normalized and normalized in existing_norm:
                    replaced = True
                    break
                if existing_norm and existing_norm in normalized:
                    kept[index] = (block, text)
                    replaced = True
                    break
            if not replaced:
                kept.append((block, text))
        prepared = kept
    merged: list[str] = []
    total = 0
    for block, _text in prepared:
        if total and total + len(block) > max_chars:
            break
        merged.append(block)
        total += len(block)
    return "\n".join(merged).strip()


def _block_texts(element: etree._Element) -> list[str]:
    tag = str(element.tag).lower() if isinstance(element.tag, str) else ""
    if tag in {"ul", "ol"}:
        items = [
            re.sub(r"\s+", " ", item.text_content()).strip()
            for item in element.cssselect("li")
        ]
        return [item for item in items if item]
    text = re.sub(r"\s+", " ", element.text_content()).strip()
    return [text] if text else []


def _text_covered(block: str, description: str) -> bool:
    block_norm = _normalized_for_match(block)
    desc_norm = _normalized_for_match(description)
    if not block_norm:
        return True
    if block_norm in desc_norm:
        return True
    tokens = [token for token in re.findall(r"[0-9a-z\u4e00-\u9fff]{3,}", block.casefold())]
    if not tokens:
        return False
    present = sum(1 for token in tokens if token in desc_norm)
    return present / len(tokens) >= 0.8


def audit_description_blocks(
    page: HtmlPage,
    spec: dict[str, Any],
    description: str,
) -> dict[str, Any]:
    """Check whether declared page blocks are represented in the final HTML."""
    audit = spec.get("audit") if isinstance(spec, dict) else None
    if not isinstance(audit, dict):
        return {}
    default_min = int(audit.get("min_chars", 20))
    blocks: list[dict[str, Any]] = []
    missing: list[str] = []
    for index, block_spec in enumerate(audit.get("blocks") or []):
        if not isinstance(block_spec, dict):
            continue
        selector = block_spec.get("selector") or ""
        label = str(
            block_spec.get("label")
            or (selector if isinstance(selector, str) else "")
            or f"block_{index}"
        )
        min_chars = int(block_spec.get("min_chars", default_min))
        try:
            elements = page.select(
                selector,
                f"extract.fields.description_html.audit.blocks[{index}].selector",
            )
        except PlanError:
            blocks.append(
                {
                    "label": label,
                    "selector": selector,
                    "error": "invalid_selector",
                    "covered": False,
                }
            )
            missing.append(label)
            continue
        for element in elements:
            excluded = block_spec.get("exclude_selectors") or []
            if excluded:
                element = deepcopy(element)
                for exclude_selector in excluded:
                    for child in select_elements(
                        element,
                        exclude_selector,
                        f"extract.fields.description_html.audit.blocks[{index}]"
                        ".exclude_selectors",
                    ):
                        child.drop_tree()
            for text in _block_texts(element):
                if len(text) < min_chars:
                    continue
                covered = _text_covered(text, description)
                blocks.append(
                    {
                        "label": label,
                        "selector": selector,
                        "chars": len(text),
                        "covered": covered,
                    }
                )
                if not covered and label not in missing:
                    missing.append(label)
    if not blocks:
        return {"checked": 0, "missing_blocks": []}
    return {
        "checked": len(blocks),
        "missing_blocks": missing,
        "blocks": blocks,
    }


def _extract_breadcrumb(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    label: str,
) -> FieldHit | None:
    texts = [
        clean_text(text)
        for text in page.values(
            fallback["selector"],
            f"extract.fields.{field_name}.fallbacks.breadcrumb",
        )
    ]
    texts = [text for text in texts if text]
    if fallback.get("drop_last"):
        texts = texts[:-1]
    excluded = {clean_text(value).casefold() for value in fallback.get("exclude", [])}
    texts = [text for text in texts if text.casefold() not in excluded]
    return FieldHit(texts[-1], label) if texts else None


def _option_group_attr_label(element: Any) -> str:
    """Read a group name from ARIA or data attributes when no text is visible."""

    for attr in ("aria-label", "data-label", "title", "data-name"):
        value = clean_text(element.get(attr) or "")
        if value:
            return value
    return ""


def _extract_option_groups(
    page: HtmlPage,
    fallback: dict[str, Any],
    label: str,
    plan: dict[str, Any],
) -> FieldHit | None:
    normalize = plan.get("normalize")
    option_settings = normalize.get("options") if isinstance(normalize, dict) else None
    if not isinstance(option_settings, dict):
        option_settings = {}
    exclude_placeholders = option_settings.get("exclude_placeholders", True) is not False
    placeholder_values = option_settings.get("placeholder_values") or []
    placeholder_texts = option_settings.get("placeholder_texts") or []
    if not isinstance(placeholder_values, list):
        placeholder_values = []
    if not isinstance(placeholder_texts, list):
        placeholder_texts = []

    groups: list[tuple[str, list[str]]] = []
    for group in page.select(
        fallback["group_selector"], "extract.fields.options.group_selector"
    ):
        label_element = select_elements(
            group,
            fallback.get("label_selector", "label"),
            "extract.fields.options.label_selector",
        )
        name = clean_text(label_element[0].text_content()) if label_element else ""
        if not name and label_element:
            name = _option_group_attr_label(label_element[0])
        if not name:
            name = _option_group_attr_label(group)
        if not name:
            name = clean_text(group.get("data-name"))
        values: list[str] = []
        for option in select_elements(
            group,
            fallback.get("option_selector", "select option"),
            "extract.fields.options.option_selector",
        ):
            if option.get("disabled") is not None or option.get("hidden") is not None:
                continue
            text = clean_text(option.text_content())
            if exclude_placeholders and is_placeholder_option(
                clean_text(option.get("value")),
                text,
                extra_values=placeholder_values,
                extra_texts=placeholder_texts,
            ):
                continue
            if text and text not in {"--", "-", "—"}:
                values.append(text)
        if not values:
            for radio in select_elements(
                group,
                fallback.get("radio_selector", 'input[type="radio"]'),
                "extract.fields.options.radio_selector",
            ):
                value = clean_text(radio.get("value") or radio.get("aria-label"))
                if exclude_placeholders and is_placeholder_option(
                    "",
                    value,
                    extra_values=placeholder_values,
                    extra_texts=placeholder_texts,
                ):
                    continue
                if value:
                    values.append(value)
        if fallback.get("json_ld"):
            seen_values = {value.casefold() for value in values}
            for value in _json_ld_option_values(page, name):
                if value.casefold() not in seen_values:
                    seen_values.add(value.casefold())
                    values.append(value)
        if name and values:
            groups.append((name, values))
    serialized = serialize_option_groups(
        groups,
        exclude_placeholders=exclude_placeholders,
        placeholder_texts=placeholder_texts,
    )
    return FieldHit(serialized, label) if serialized else None


def _extract_price_pair(
    page: HtmlPage,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
) -> FieldHit | None:
    locale = plan["site"].get("locale", "")

    def read_side(side: dict[str, Any]) -> float | None:
        element = page.first(side["selector"])
        if element is None:
            return None
        return parse_number(element.get(side.get("attr", "content")), locale=locale, machine=True)

    gross = read_side(fallback["gross"])
    pretax = read_side(fallback["pretax"])
    candidates: list[tuple[float, str]] = []
    if gross is not None:
        candidates.append((gross, "inclusive"))
    if pretax is not None:
        candidates.append((pretax, "exclusive"))
    if not candidates:
        return None
    chosen, basis = min(candidates, key=lambda item: item[0])
    return FieldHit(
        chosen,
        label,
        {"displayed": gross, "pretax": pretax, "basis": basis, "machine": True},
    )


def extract_product(page: HtmlPage, plan: dict[str, Any]) -> ExtractedProduct:
    fields = plan["extract"]["fields"]
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    extras: dict[str, dict[str, Any]] = {}
    for field_name, spec in fields.items():
        hit = extract_field(page, field_name, spec, plan)
        if hit is None:
            continue
        values[field_name] = hit.value
        sources[field_name] = hit.source
        extras[field_name] = hit.extra

    raw_price = values.get("price.amount")
    price: float | None = None
    if isinstance(raw_price, (int, float)) and not isinstance(raw_price, bool):
        price = float(raw_price)
    elif raw_price is not None:
        price = parse_number(
            raw_price,
            locale=plan["site"].get("locale", ""),
            machine=bool(extras.get("price.amount", {}).get("machine", True)),
        )
    values["price.amount"] = price
    values["price.currency"] = normalize_currency(values.get("price.currency"))

    image = clean_text(values.get("primary_image_url"))
    values["primary_image_url"] = urljoin(page.base_url, image) if image else ""

    description_raw = values.get("description_html") or ""
    description = clean_description(str(description_raw)) if description_raw else ""
    status = "not_provided" if not description else extras.get("description_html", {}).get(
        "description_status", "complete"
    )
    if description and status == "not_provided":
        status = "complete"
    partial_reason = None
    if status == "partial":
        partial_reason = "Fallback description container used; the full description was not available."
    description_audit = audit_description_blocks(
        page, fields.get("description_html", {}), description
    )
    missing_blocks = list(description_audit.get("missing_blocks") or [])
    if missing_blocks and description:
        status = "partial"
        partial_reason = (
            "Description blocks were present on the page but not merged: "
            + ", ".join(missing_blocks)
        )
    if description_audit:
        extras.setdefault("description_html", {})["audit"] = description_audit
    values["description_html"] = description

    values["name"] = clean_name(
        str(values.get("name", "")),
        page_url=page.url,
        site_names=_site_names(page, plan),
    )
    source_url = clean_text(values.get("source_url")) or page.url
    values["source_url"] = urljoin(page.base_url, source_url)
    values["category"] = clean_text(values.get("category"))
    values["brand"] = clean_text(values.get("brand"))
    values["options"] = clean_text(values.get("options"))

    missing_reasons: dict[str, str] = {}
    if not values["brand"]:
        missing_reasons["brand"] = "NOT_PROVIDED"
    if not values["category"]:
        missing_reasons["category"] = "NOT_FOUND"
    if not description:
        missing_reasons["description_html"] = "NOT_PROVIDED"
    elif missing_blocks:
        missing_reasons["description_html"] = "DESCRIPTION_BLOCKS_MISSING"

    return ExtractedProduct(
        values=values,
        sources=sources,
        extras=extras,
        description_status=status,
        partial_reason=partial_reason,
        missing_reasons=missing_reasons,
    )


def html_from_text(value: str) -> str:
    """Kept as a named helper for tests and future extractors."""
    return text_to_html(value)
