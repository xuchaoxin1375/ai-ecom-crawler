"""Declarative field extraction with the common e-commerce fallback order."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from typing import Any
from urllib.parse import ParseResult, urljoin, urlparse, urlunparse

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
MAX_EMBEDDED_JSON_BYTES = 1024 * 1024
EMBEDDED_JSON_CURRENCY_KEYS = (
    "priceCurrency",
    "currencyCode",
    "currency_code",
    "currency",
)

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
class CandidateTrace:
    fallback_index: int
    candidate_index: int
    extractor: str
    source: str
    matches: int | None = None
    status: str = "no_value"
    before: Any = None
    after: Any = None


@dataclass
class FieldDiagnostics:
    show_values: bool = False
    candidates: dict[str, list[CandidateTrace]] = field(default_factory=dict)


@dataclass
class FieldHit:
    value: Any
    source: str
    extra: dict[str, Any] = field(default_factory=dict)
    trace: CandidateTrace | None = field(default=None, repr=False, compare=False)

    def mark_selected(self) -> None:
        if self.trace is not None:
            self.trace.status = (
                "selected_without_currency" if self.trace.status == "no_compatible_currency" else "selected"
            )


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


@dataclass
class RowCandidate:
    row_index: int
    source_url: str
    identity: str = ""
    identity_source: str = ""
    values: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    extras: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_result(self) -> dict[str, Any]:
        return {
            "row_index": self.row_index,
            "id": self.identity,
            "id_source": self.identity_source,
            "values": dict(self.values),
            "sources": dict(self.sources),
            "extras": {
                key: dict(value) for key, value in self.extras.items()
            },
        }


@dataclass
class RowDiagnostic:
    row_index: int
    status: str
    link: str = ""
    identity: str = ""
    field_diagnostics: FieldDiagnostics = field(default_factory=FieldDiagnostics)
    values: dict[str, Any] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)


@dataclass
class RowExtraction:
    matched: int
    candidates: list[RowCandidate] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)
    diagnostics: list[RowDiagnostic] = field(default_factory=list)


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
        self.base_url = self._document_base_url()
        self._json_ld_cache: dict[
            tuple[str, ...], tuple[dict[str, Any] | None, dict[str, Any] | None]
        ] = {}
        self._embedded_json_cache: dict[str, tuple[str, Any]] = {}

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

    def json_ld_product(self, prefixes: tuple[str, ...] = ()) -> dict[str, Any] | None:
        return self._json_ld_subjects(prefixes)[0]

    def json_ld_group(self, prefixes: tuple[str, ...] = ()) -> dict[str, Any] | None:
        return self._json_ld_subjects(prefixes)[1]

    def _json_ld_subjects(
        self, prefixes: tuple[str, ...],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if prefixes not in self._json_ld_cache:
            self._json_ld_cache[prefixes] = self._select_json_ld_subjects(prefixes)
        return self._json_ld_cache[prefixes]

    def _select_json_ld_subjects(
        self, prefixes: tuple[str, ...],
    ) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        nodes = _iter_json_ld(self.tree)
        groups = [node for node in nodes if _json_ld_has_type(node, "ProductGroup")]
        products = [
            node for node in nodes if _json_ld_has_type(node, "Product")
            and not _json_ld_has_type(node, "ProductGroup")
            and bool(node.keys() - {"@id", "@type"})
        ]
        subjects = [*products, *groups]
        containers = [node for node in subjects if node.get("hasVariant")]
        canonical = self.first('link[rel~="canonical"]')
        page_url = self._json_ld_url(self.url)
        canonical_url = self._json_ld_url(canonical.get("href")) if canonical is not None else None
        if canonical_url is not None and (
            page_url is None
            or (canonical_url.scheme, canonical_url.netloc) != (page_url.scheme, page_url.netloc)
            or (prefixes and not canonical_url.path.startswith(prefixes))
        ):
            canonical_url = None
        page_urls = {url for url in (page_url, canonical_url) if url is not None}
        main_entities = [
            node.get("mainEntity")
            for node in nodes
            if node.get("mainEntity")
            and any(self._json_ld_url(node.get(key)) in page_urls for key in ("url", "@id"))
        ]

        ranked = []
        for node in subjects:
            association = self._json_ld_url(node.get("mainEntityOfPage"))
            url = self._json_ld_url(node.get("url"))
            identifier = self._json_ld_url(node.get("@id"))
            if association in page_urls or any(
                self._json_ld_refers_to(entity, node) for entity in main_entities
            ):
                rank = 4
            elif page_url is not None and url == page_url:
                rank = 3
            elif url in page_urls:
                rank = 2
            elif url is not None or association is not None:
                continue
            elif identifier is not None:
                if identifier not in page_urls:
                    continue
                rank = 1
            elif any(
                self._json_ld_related(container, node) for container in containers if container is not node
            ):
                continue
            else:
                rank = 0
            ranked.append((rank, node))

        best = max((rank for rank, _ in ranked), default=0)
        candidates = [node for rank, node in ranked if rank == best]
        if best == 0 and len(subjects) > 1:
            candidates = [
                node for node in candidates
                if node.get("offers") or node.get("hasVariant")
                or any(node.get(key) for key in PRODUCT_IDENTITY_KEYS)
            ]
        if len(candidates) != 1:
            # A group and its variants can legitimately share a page URL.
            candidates = [
                group for group in candidates
                if _json_ld_has_type(group, "ProductGroup")
                and all(
                    self._json_ld_related(group, node) for node in candidates if node is not group
                )
            ]
        if len(candidates) != 1:
            return None, None
        subject = candidates[0]
        if _json_ld_has_type(subject, "ProductGroup"):
            group = self._json_ld_group_with_variants(subject, products)
            return group, group
        related = [group for group in groups if self._json_ld_related(group, subject)]
        group = self._json_ld_group_with_variants(related[0], products) if len(related) == 1 else None
        return subject, group

    def _json_ld_url(self, value: Any, *, keep_fragment: bool = False) -> ParseResult | None:
        if isinstance(value, dict):
            value = value.get("@id") or value.get("url")
        if not isinstance(value, str) or not value.strip():
            return None
        try:
            parsed = urlparse(urljoin(self.base_url, value.strip()))
        except ValueError:
            return None
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return None
        return parsed._replace(
            netloc=parsed.netloc.lower(),
            path=parsed.path or "/",
            fragment=parsed.fragment if keep_fragment else "",
        )

    def _json_ld_refers_to(self, reference: Any, node: dict[str, Any]) -> bool:
        if reference is node:
            return True
        target_id = self._json_ld_url(node.get("@id"), keep_fragment=True)
        return target_id is not None and self._json_ld_url(
            reference, keep_fragment=True,
        ) == target_id

    def _json_ld_related(self, group: dict[str, Any], product: dict[str, Any]) -> bool:
        variants = group.get("hasVariant")
        if not isinstance(variants, list):
            variants = [variants]
        group_id = group.get("productGroupID")
        return (
            any(self._json_ld_refers_to(variant, product) for variant in variants)
            or self._json_ld_refers_to(product.get("isVariantOf"), group)
            or bool(group_id and group_id == product.get("inProductGroupWithID"))
        )

    def _json_ld_group_with_variants(
        self, group: dict[str, Any], products: list[dict[str, Any]],
    ) -> dict[str, Any]:
        raw = group.get("hasVariant", [])
        variants = raw if isinstance(raw, list) else [raw]
        expanded = []
        for variant in variants:
            # Resolve direct graph references. Keep inline data and unresolved
            # list positions so that indexed paths retain their meaning.
            if isinstance(variant, dict) and set(variant) <= {"@id", "@type"}:
                matches = [product for product in products if self._json_ld_refers_to(variant, product)]
                if len(matches) == 1:
                    variant = matches[0]
            expanded.append(variant)
        for product in products:
            if self._json_ld_related(group, product) and all(
                not self._json_ld_refers_to(variant, product) for variant in expanded
            ):
                expanded.append(product)
        return {**group, "hasVariant": expanded}


def _json_ld_has_type(node: dict[str, Any], expected: str) -> bool:
    types = node.get("@type")
    return expected == types if isinstance(types, str) else isinstance(types, list) and expected in types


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


def _json_path_entries(
    node: Any, parts: list[str], path: tuple[str | int, ...] = (),
) -> Iterator[tuple[Any, tuple[str | int, ...]]]:
    if isinstance(node, list):
        if parts and parts[0].isascii() and parts[0].isdigit() and len(parts[0]) < 20:
            index = int(parts[0])
            if index < len(node):
                yield from _json_path_entries(node[index], parts[1:], (*path, index))
        else:
            for index, item in enumerate(node):
                yield from _json_path_entries(item, parts, (*path, index))
    elif not parts:
        yield node, path
    elif isinstance(node, dict) and parts[0] in node:
        key = parts[0]
        yield from _json_path_entries(node[key], parts[1:], (*path, key))


def _resolve_json_path(node: Any, parts: list[str]) -> list[Any]:
    return [value for value, _ in _json_path_entries(node, parts)]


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


def _json_ld_option_values(
    page: HtmlPage, group_name: str, prefixes: tuple[str, ...],
) -> list[str]:
    """Collect one option group's values from ProductGroup variants."""
    group = page.json_ld_group(prefixes)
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


@dataclass
class _JsonLdQuote:
    amount: float
    currency: str
    path: tuple[str | int, ...]
    unit: dict[str, str]
    basis: str


def _quote_context(
    subject: dict[str, Any], path: tuple[str | int, ...],
) -> Iterator[dict[str, Any]]:
    above: list[dict[str, Any]] = []
    node: Any = subject
    for key in path:
        if isinstance(node, dict):
            above.append(node)
        node = node[key]
    if isinstance(node, dict):
        above.append(node)
    yield from reversed(above)


def _quote_regions(value: Any) -> set[str]:
    regions = value if isinstance(value, list) else [value]
    return {
        clean_text(region.get("addressCountry") or region.get("identifier")).upper()
        if isinstance(region, dict) else clean_text(region).upper()
        for region in regions
    }


def _quote_allows_market(entry: dict[str, Any], market: str) -> bool:
    if entry.get("eligibleRegion") and market not in _quote_regions(entry["eligibleRegion"]):
        return False
    if entry.get("ineligibleRegion"):
        excluded = _quote_regions(entry["ineligibleRegion"])
        return bool(market and market not in excluded and all(
            re.fullmatch(r"[A-Z]{2}", code) for code in excluded
        ))
    return True


def _quote_is_current_price(entry: dict[str, Any]) -> bool:
    price_type = _json_text(entry.get("priceType")).rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return price_type not in {
        "ListPrice", "MSRP", "MinimumAdvertisedPrice", "SRP", "StrikethroughPrice",
    } and not any(
        _json_ld_has_type(entry, kind)
        for kind in ("DeliveryChargeSpecification", "PaymentChargeSpecification")
    )


def _quote_unit(context: list[dict[str, Any]]) -> dict[str, str]:
    for entry in context:
        quantity = entry.get("referenceQuantity")
        unit = {
            key: _json_text(entry[key]) for key in ("unitText", "unitCode") if entry.get(key)
        }
        if isinstance(quantity, dict):
            for key in ("value", "unitText", "unitCode"):
                if key in quantity:
                    unit[key] = _json_text(quantity[key])
        if unit:
            return unit
    return {}


def _json_ld_quote(
    node: dict[str, Any], path: str, fallback: dict[str, Any], site: dict[str, Any],
    trace: CandidateTrace | None = None,
) -> _JsonLdQuote | None:
    market = clean_text(site.get("market")).upper()
    target = normalize_currency(site.get("currency"))
    options: list[_JsonLdQuote] = []
    currencies: set[str] = set()
    entries = list(_json_path_entries(node, path.split(".")))
    eligible_entries = 0
    if trace is not None:
        trace.matches = len(entries)
    for value, actual_path in entries:
        context = list(_quote_context(node, actual_path))
        if not all(
            _quote_allows_market(entry, market) and _quote_is_current_price(entry)
            for entry in context
        ):
            continue
        if trace is not None:
            eligible_entries += 1
        currency = next(
            (normalize_currency(entry["priceCurrency"]) for entry in context if entry.get("priceCurrency")),
            "",
        )
        if not currency and "hasVariant" in actual_path:
            parent_offer = node.get("offers")
            if isinstance(parent_offer, dict) and not (
                {"price", "lowPrice", "highPrice", "priceSpecification", "offers"} & parent_offer.keys()
            ) and not ({"eligibleRegion", "ineligibleRegion"} & parent_offer.keys()):
                currency = normalize_currency(parent_offer.get("priceCurrency"))
        if currency:
            currencies.add(currency)
        if not isinstance(value, (str, int, float)):
            continue
        number = parse_number(value, locale=site.get("locale", ""), machine=True)
        if number is None:
            continue
        basis = fallback.get("tax_basis", "unspecified")
        if basis == "unspecified":
            included = next(
                (entry["valueAddedTaxIncluded"] for entry in context if "valueAddedTaxIncluded" in entry),
                None,
            )
            if isinstance(included, bool):
                basis = "inclusive" if included else "exclusive"
        options.append(_JsonLdQuote(number, currency, actual_path, _quote_unit(context), basis))

    if trace is not None and entries and not eligible_entries:
        trace.status = "no_eligible_offer"
    if not target and len(currencies) > 1:
        if trace is not None:
            trace.status = "ambiguous_offer_currency"
        return None
    if currencies:
        currency = target or next(iter(currencies))
        options = [quote for quote in options if quote.currency == currency]
        if not options and target and target not in currencies and trace is not None:
            trace.status = "offer_currency_mismatch"
    elif len(entries) > 1:
        if trace is not None and eligible_entries:
            trace.status = "unbound_offer_currency"
        return None
    if not options:
        if trace is not None and eligible_entries and trace.status == "no_value":
            trace.status = "no_positive_offer"
        return None
    if fallback.get("take") == "first_positive":
        return options[0]
    if any(quote.unit != options[0].unit for quote in options[1:]):
        if trace is not None:
            trace.status = "incomparable_offer_units"
        return None
    return min(options, key=lambda quote: quote.amount)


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
    *,
    diagnostics: FieldDiagnostics | None = None,
) -> FieldHit | None:
    if field_name in {"price.amount", "price.currency"}:
        fields = {**plan.get("extract", {}).get("fields", {}), field_name: spec}
        prices = _extract_price_fields(page, fields, plan, diagnostics)
        for hit in prices.values():
            hit.mark_selected()
        return prices.get(field_name)
    hit = next(_field_hits(page, field_name, spec, plan, diagnostics=diagnostics), None)
    if hit is not None:
        hit.mark_selected()
    return hit


def _field_hits(
    page: HtmlPage,
    field_name: str,
    spec: dict[str, Any],
    plan: dict[str, Any],
    amount_hit: FieldHit | None = None,
    diagnostics: FieldDiagnostics | None = None,
) -> Iterator[FieldHit]:
    field_transforms = spec.get("transforms") or []
    capture_values = diagnostics is not None and diagnostics.show_values
    for fallback_index, fallback in enumerate(spec["fallbacks"]):
        for candidate_index, candidate in enumerate(expand_fallback(fallback)):
            trace = None
            if diagnostics is not None:
                kind = candidate["type"]
                trace = CandidateTrace(fallback_index, candidate_index, kind, _source_label(candidate))
                diagnostics.candidates.setdefault(field_name, []).append(trace)
            hit = _run_extractor(page, field_name, candidate, plan, amount_hit, trace)
            if hit is None:
                if trace is not None and trace.matches == 0 and trace.status == "no_value":
                    trace.status = "no_match"
                continue
            if trace is not None and capture_values:
                trace.before = hit.value
            transforms = [*(candidate.get("transforms") or []), *field_transforms]
            if transforms:
                result = apply_transforms(
                    hit.value,
                    transforms,
                    path=f"extract.fields.{field_name}.transforms",
                )
                if result is None:
                    if trace is not None:
                        trace.status = "transform_rejected"
                    continue
                extra = dict(hit.extra)
                extra["transforms"] = list(result.applied)
                hit = FieldHit(result.value, hit.source, extra)
            if trace is not None:
                if capture_values:
                    trace.after = hit.value
                hit.trace = trace
            if _has_value(hit.value):
                if trace is not None:
                    trace.status = "not_selected"
                yield hit


def _extract_price_fields(
    page: HtmlPage, fields: dict[str, Any], plan: dict[str, Any],
    diagnostics: FieldDiagnostics | None = None,
) -> dict[str, FieldHit]:
    amount = fields.get("price.amount", {"fallbacks": []})
    currency = fields.get("price.currency", {"fallbacks": []})
    first_amount = None
    for amount_hit in _field_hits(page, "price.amount", amount, plan, diagnostics=diagnostics):
        if "price.currency" not in fields:
            return {"price.amount": amount_hit}
        first_amount = first_amount or amount_hit
        quote = _field_quote(amount_hit.extra)
        expected = ""
        if quote:
            expected = quote["currency"] or normalize_currency(plan["site"].get("currency"))
        for currency_hit in _field_hits(page, "price.currency", currency, plan, amount_hit, diagnostics):
            if not expected or normalize_currency(currency_hit.value) == expected:
                return {"price.amount": amount_hit, "price.currency": currency_hit}
            if currency_hit.trace is not None:
                currency_hit.trace.status = "offer_currency_mismatch"
        if quote is None:
            return {"price.amount": amount_hit}
        if amount_hit.trace is not None:
            amount_hit.trace.status = "no_compatible_currency"
    if first_amount is not None:
        return {"price.amount": first_amount}
    currency_hit = next(_field_hits(page, "price.currency", currency, plan, diagnostics=diagnostics), None)
    return {"price.currency": currency_hit} if currency_hit is not None else {}


def _has_value(value: Any) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict)):
        return bool(value)
    return True


def _source_label(fallback: dict[str, Any]) -> str:
    return str(fallback.get("label") or fallback["type"])


def _field_quote(extra: dict[str, Any] | None) -> dict[str, Any] | None:
    if not extra:
        return None
    return extra.get("json_ld_quote") or extra.get("embedded_json_quote")


def _run_extractor(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    amount_hit: FieldHit | None = None,
    trace: CandidateTrace | None = None,
) -> FieldHit | None:
    extractor_type = fallback["type"]
    label = _source_label(fallback)
    if extractor_type == "json_ld":
        return _extract_json_ld(page, field_name, fallback, plan, label, amount_hit, trace)
    if extractor_type == "embedded_json":
        return _extract_embedded_json(page, field_name, fallback, plan, label, amount_hit, trace)
    if extractor_type == "css_text":
        return _extract_css_text(page, field_name, fallback, plan, label, trace)
    if extractor_type == "css_attr":
        return _extract_css_attr(page, fallback, label, trace)
    if extractor_type == "css_html":
        return _extract_css_html(page, fallback, label, trace)
    if extractor_type == "xpath_text":
        return _extract_xpath_text(page, field_name, fallback, plan, label, trace)
    if extractor_type == "xpath_attr":
        return _extract_xpath_attr(page, fallback, label, trace)
    if extractor_type == "xpath_html":
        return _extract_xpath_html(page, fallback, label, trace)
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
    amount_hit: FieldHit | None,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    prefixes = tuple(plan["site"].get("allowed_path_prefixes", []))
    product = page.json_ld_product(prefixes)
    if product is None:
        if trace is not None:
            trace.status = "json_ld_subject_unresolved"
        return None
    path = str(fallback["path"])
    parts = path.split(".")
    node = product
    if parts[0] == "hasVariant":
        group = page.json_ld_group(prefixes)
        if group is not None:
            node = group
    if field_name == "price.amount":
        quote = _json_ld_quote(node, path, fallback, plan["site"], trace)
        if quote is None:
            return None
        return FieldHit(quote.amount, label, {
            "basis": quote.basis,
            "machine": True,
            "json_ld_quote": {
                **asdict(quote),
                "subject": _json_text(node.get("@id") or node.get("sku") or node.get("url")),
            },
        })
    if field_name == "price.currency":
        return _extract_json_ld_currency(node, product, parts, plan, label, amount_hit, trace)
    values = _resolve_json_path(node, parts)
    if trace is not None:
        trace.matches = len(values)
    if not values:
        return None
    take = fallback.get("take")
    if take in {"min_positive", "first_positive"}:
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


def _extract_json_ld_currency(
    node: dict[str, Any],
    product: dict[str, Any],
    parts: list[str],
    plan: dict[str, Any],
    label: str,
    amount_hit: FieldHit | None,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    values = _resolve_json_path(node, parts)
    if trace is not None:
        trace.matches = len(values)
    currencies = {normalize_currency(_json_text(value)) for value in values} - {""}
    quote = amount_hit.extra.get("json_ld_quote") if amount_hit else None
    if quote is not None:
        currency = quote["currency"]
        if not currency:
            return None
        # The amount path determines the offer (and variant) index. An old
        # currency path may contain a fixed index that served as a default.
        def branch(path: list[str] | tuple[str | int, ...]) -> list[str]:
            return [
                key for key in path[:-1]
                if isinstance(key, str) and not key.isdigit() and key != "priceSpecification"
            ]

        if (parts[-1] == "priceCurrency" and branch(parts) == branch(quote["path"])) or (
            currencies == {currency}
        ):
            return FieldHit(currency, label)
        return None

    # When a DOM amount wins, JSON-LD can still supply a store-wide currency
    # if the product's advertised offers agree. Do not guess from a first row.
    offered_currencies = {
        normalize_currency(_json_text(value))
        for subject in (node, product)
        for prefix in ("offers", "hasVariant.offers")
        for suffix in ("priceCurrency", "priceSpecification.priceCurrency")
        for value in _resolve_json_path(subject, f"{prefix}.{suffix}".split("."))
    } - {""}
    if len(currencies) != 1 or len(offered_currencies | currencies) != 1:
        if trace is not None and len(offered_currencies | currencies) > 1:
            trace.status = "ambiguous_offer_currency"
        return None
    currency = next(iter(currencies))
    target = normalize_currency(plan["site"].get("currency"))
    if target and currency != target:
        if trace is not None:
            trace.status = "offer_currency_mismatch"
        return None
    return FieldHit(currency, label)


def _reject_json_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant: {value}")


def _embedded_json_payload(page: HtmlPage, element: etree._Element) -> tuple[str, Any]:
    key = element.getroottree().getpath(element)
    cached = page._embedded_json_cache.get(key)
    if cached is not None:
        return cached
    raw = element.text or ""
    if not raw.strip():
        result = ("no_value", None)
    elif len(raw.encode("utf-8")) > MAX_EMBEDDED_JSON_BYTES:
        result = ("payload_too_large", None)
    else:
        try:
            data = json.loads(raw, parse_constant=_reject_json_constant)
        except (ValueError, RecursionError):
            result = ("invalid_json", None)
        else:
            result = ("", data)
    page._embedded_json_cache[key] = result
    return result


def _embedded_json_leaves(
    value: Any, path: tuple[str | int, ...],
) -> Iterator[tuple[Any, tuple[str | int, ...]]]:
    if isinstance(value, list):
        for index, item in enumerate(value):
            yield from _embedded_json_leaves(item, (*path, index))
    else:
        yield value, path


def _embedded_dict_ancestors(root: Any, path: tuple[str | int, ...]) -> list[dict[str, Any]]:
    node = root
    ancestors: list[dict[str, Any]] = []
    if isinstance(node, dict):
        ancestors.append(node)
    for key in path:
        in_dict = isinstance(node, dict) and key in node
        in_list = isinstance(node, list) and isinstance(key, int) and 0 <= key < len(node)
        if not (in_dict or in_list):
            break
        node = node[key]
        if isinstance(node, dict):
            ancestors.append(node)
    return ancestors


def _embedded_currency_for(root: Any, path: tuple[str | int, ...]) -> str:
    for entry in reversed(_embedded_dict_ancestors(root, path)):
        for key in EMBEDDED_JSON_CURRENCY_KEYS:
            if key not in entry:
                continue
            value = entry[key]
            if isinstance(value, str):
                currency = normalize_currency(value)
                if currency:
                    return currency
            elif isinstance(value, dict):
                for inner in ("code", "isoCode", "value"):
                    candidate = value.get(inner)
                    if isinstance(candidate, str):
                        currency = normalize_currency(candidate)
                        if currency:
                            return currency
    return ""


def _extract_embedded_json(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
    amount_hit: FieldHit | None,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    elements = page.select(
        fallback["selector"], f"extract.fields.{field_name}.fallbacks.selector"
    )
    if not elements:
        if trace is not None:
            trace.matches = 0
        return None
    index = int(fallback.get("index", 0))
    if index >= len(elements):
        if trace is not None:
            trace.matches = len(elements)
            trace.status = "index_out_of_range"
        return None
    element = elements[index]
    if not isinstance(element.tag, str) or element.tag.lower() != "script":
        if trace is not None:
            trace.matches = len(elements)
            trace.status = "not_script_node"
        return None
    status, data = _embedded_json_payload(page, element)
    if status:
        if trace is not None:
            trace.matches = len(elements)
            trace.status = status
        return None
    entries = list(_json_path_entries(data, str(fallback["path"]).split(".")))
    if not entries:
        if trace is not None:
            trace.matches = 0
            trace.status = "missing_path"
        return None
    candidates: list[tuple[Any, tuple[str | int, ...], str]] = []
    for value, actual_path in entries:
        for leaf, leaf_path in _embedded_json_leaves(value, actual_path):
            candidates.append((leaf, leaf_path, _embedded_currency_for(data, leaf_path)))
    if trace is not None:
        trace.matches = len(candidates) if candidates else len(entries)
    if not candidates:
        if trace is not None:
            trace.status = "no_value"
        return None
    if field_name == "price.amount":
        return _extract_embedded_amount(candidates, fallback, plan, label, trace)
    if field_name == "price.currency":
        return _extract_embedded_currency(candidates, plan, label, amount_hit, trace)
    return _extract_embedded_scalar(field_name, candidates, fallback, label, trace)


def _extract_embedded_amount(
    candidates: list[tuple[Any, tuple[str | int, ...], str]],
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    site = plan.get("site") or {}
    locale = str(site.get("locale") or "")
    target = normalize_currency(site.get("currency"))
    take = fallback.get("take", "first")
    options: list[tuple[float, str, tuple[str | int, ...]]] = []
    saw_wrong = False
    saw_invalid = False
    saw_mismatch = False
    for value, path, currency in candidates:
        if value is None:
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            saw_wrong = True
            continue
        if isinstance(value, float) and not math.isfinite(value):
            saw_wrong = True
            continue
        if isinstance(value, str) and not value.strip():
            continue
        amount = parse_number(value, locale=locale, machine=True)
        if amount is None:
            saw_invalid = True
            continue
        if target and currency and currency != target:
            saw_mismatch = True
            continue
        options.append((amount, currency, path))
    if not options:
        if trace is not None:
            if saw_wrong:
                trace.status = "wrong_type"
            elif saw_mismatch:
                trace.status = "offer_currency_mismatch"
            elif saw_invalid:
                trace.status = "invalid_value"
            else:
                trace.status = "no_value"
        return None
    currencies = {currency for _, currency, _ in options if currency}
    if not target and len(currencies) > 1:
        if trace is not None:
            trace.status = "ambiguous_offer_currency"
        return None
    if not target and currencies:
        only = next(iter(currencies))
        options = [item for item in options if item[1] == only]
    if take == "min_positive":
        chosen = min(options, key=lambda item: item[0])
    else:
        chosen = options[0]
    amount, currency, path = chosen
    basis = fallback.get("tax_basis", "unspecified")
    quote = {
        "currency": currency,
        "path": path,
        "basis": basis,
        "unit": {},
        "subject": "",
    }
    return FieldHit(
        amount,
        label,
        {"basis": basis, "machine": True, "embedded_json_quote": quote},
    )


def _extract_embedded_currency(
    candidates: list[tuple[Any, tuple[str | int, ...], str]],
    plan: dict[str, Any],
    label: str,
    amount_hit: FieldHit | None,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    site = plan.get("site") or {}
    quote = _field_quote(amount_hit.extra) if amount_hit is not None else None
    preferred = normalize_currency(quote.get("currency")) if quote else ""
    if not preferred:
        preferred = normalize_currency(site.get("currency"))
    currencies: list[str] = []
    saw_wrong = False
    for value, _path, _currency in candidates:
        if value is None:
            continue
        if not isinstance(value, str):
            saw_wrong = True
            continue
        currency = normalize_currency(value)
        if currency:
            currencies.append(currency)
    if preferred:
        if preferred in currencies:
            return FieldHit(preferred, label)
        if currencies:
            if trace is not None:
                trace.status = "offer_currency_mismatch"
            return None
    if len(set(currencies)) > 1:
        if trace is not None:
            trace.status = "ambiguous_offer_currency"
        return None
    if currencies:
        return FieldHit(currencies[0], label)
    if trace is not None:
        trace.status = "wrong_type" if saw_wrong else "no_value"
    return None


def _extract_embedded_scalar(
    field_name: str,
    candidates: list[tuple[Any, tuple[str | int, ...], str]],
    fallback: dict[str, Any],
    label: str,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    saw_wrong = False
    saw_invalid = False
    for value, _path, _currency in candidates:
        if value is None:
            continue
        if field_name == "description_html":
            if not isinstance(value, str):
                saw_wrong = True
                continue
            if not value.strip():
                continue
            cleaned = clean_description(value)
            if not cleaned:
                saw_invalid = True
                continue
            return FieldHit(
                cleaned,
                label,
                {"description_status": fallback.get("description_status", "complete")},
            )
        if field_name in {"primary_image_url", "source_url"}:
            if not isinstance(value, str):
                saw_wrong = True
                continue
            text = clean_text(value)
            if not text:
                continue
            return FieldHit(text, label)
        if isinstance(value, (bool, dict, list)):
            saw_wrong = True
            continue
        if isinstance(value, float) and not math.isfinite(value):
            saw_wrong = True
            continue
        if isinstance(value, str):
            text = clean_text(value)
        elif isinstance(value, (int, float)):
            text = str(value)
        else:
            saw_wrong = True
            continue
        if not text:
            continue
        return FieldHit(text, label)
    if trace is not None:
        if saw_wrong:
            trace.status = "wrong_type"
        elif saw_invalid:
            trace.status = "invalid_value"
        else:
            trace.status = "no_value"
    return None


def _first_match(
    page: HtmlPage, selector: Any, trace: CandidateTrace | None,
) -> etree._Element | None:
    elements = page.select(selector)
    if trace is not None:
        trace.matches = len(elements)
    return elements[0] if elements else None


def _extract_css_text(
    page: HtmlPage,
    field_name: str,
    fallback: dict[str, Any],
    plan: dict[str, Any],
    label: str,
    trace: CandidateTrace | None,
) -> FieldHit | None:
    element = _first_match(page, fallback["selector"], trace)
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
    trace: CandidateTrace | None,
) -> FieldHit | None:
    element = _first_match(page, fallback["selector"], trace)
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
    trace: CandidateTrace | None,
) -> FieldHit | None:
    element = _first_match(page, fallback["selector"], trace)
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
    trace: CandidateTrace | None,
) -> FieldHit | None:
    expression = str(fallback["xpath"])
    values = page.xpath_values(
        expression, f"extract.fields.{field_name}.fallbacks.xpath"
    )
    if trace is not None:
        trace.matches = len(values)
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
    trace: CandidateTrace | None,
) -> FieldHit | None:
    expression = str(fallback["xpath"])
    attr = str(fallback["attr"])
    values = page.xpath_values(expression, "extract.fields.xpath_attr")
    if trace is not None:
        trace.matches = len(values)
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
    trace: CandidateTrace | None,
) -> FieldHit | None:
    elements = page.select(
        {"xpath": str(fallback["xpath"])}, "extract.fields.xpath_html"
    )
    if trace is not None:
        trace.matches = len(elements)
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
            prefixes = tuple(plan["site"].get("allowed_path_prefixes", []))
            for value in _json_ld_option_values(page, name, prefixes):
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


def extract_product(
    page: HtmlPage, plan: dict[str, Any], *, diagnostics: FieldDiagnostics | None = None,
) -> ExtractedProduct:
    fields = plan["extract"]["fields"]
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    extras: dict[str, dict[str, Any]] = {}
    prices = _extract_price_fields(page, fields, plan, diagnostics)
    for field_name, spec in fields.items():
        if field_name in {"price.amount", "price.currency"}:
            hit = prices.get(field_name)
            if hit is not None:
                hit.mark_selected()
        else:
            hit = extract_field(page, field_name, spec, plan, diagnostics=diagnostics)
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


class ScopedHtmlPage:
    """View an HTML page through one row element for row-scoped extractors."""

    def __init__(self, page: HtmlPage, root: etree._Element) -> None:
        self.page = page
        self.root = root
        self.url = page.url
        self.base_url = page.base_url

    def select(self, selector: Any, path: str = "selector") -> list[etree._Element]:
        return select_elements(self.root, selector, path)

    def first(self, selector: Any, path: str = "selector") -> etree._Element | None:
        elements = self.select(selector, path)
        return elements[0] if elements else None

    def values(self, selector: Any, path: str = "selector") -> list[str]:
        return select_values(self.root, selector, path)

    def xpath_values(self, expression: str, path: str = "xpath") -> list[Any]:
        return xpath_values(self.root, expression, path)


def _normalize_row_origin(value: str) -> str:
    parsed = urlparse(value)
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}".rstrip("/")


def _normalize_row_url(value: str) -> str:
    parsed = urlparse(value)
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path or "/",
            parsed.params,
            parsed.query,
            "",
        )
    )


def _row_url_allowed(url: str, plan: dict[str, Any]) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    site = plan.get("site") or {}
    origins = {
        _normalize_row_origin(origin)
        for origin in site.get("allowed_origins", [])
    }
    if _normalize_row_origin(url) not in origins:
        return False
    prefixes = site.get("allowed_path_prefixes", [])
    if prefixes and not any(parsed.path.startswith(prefix) for prefix in prefixes):
        return False
    scope = plan.get("scope") or {}
    discovery = plan.get("discovery") or {}
    includes = [re.compile(pattern) for pattern in scope.get("include", [])]
    excludes = [re.compile(pattern) for pattern in scope.get("exclude", [])]
    patterns = [
        re.compile(pattern)
        for pattern in discovery.get("product_url_patterns", [])
    ]
    if includes and not any(pattern.search(parsed.path) for pattern in includes):
        return False
    if any(pattern.search(url) for pattern in excludes):
        return False
    return not (
        patterns and not any(pattern.search(parsed.path) for pattern in patterns)
    )


def _row_link(
    page: HtmlPage,
    row: etree._Element,
    selector: Any,
    plan: dict[str, Any],
) -> tuple[str, str]:
    elements = select_elements(
        row, selector, "discovery.sources[].product_link_selector"
    )
    saw_http = False
    saw_invalid = False
    for element in elements:
        href = element.get("href")
        if href is None:
            continue
        text = clean_text(href)
        if not text:
            continue
        try:
            absolute = urljoin(page.base_url, text)
            parsed = urlparse(absolute)
        except ValueError:
            saw_invalid = True
            continue
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            saw_invalid = True
            continue
        saw_http = True
        if _row_url_allowed(absolute, plan):
            return "candidate", _normalize_row_url(absolute)
    if saw_http:
        return "out_of_scope_link", ""
    if saw_invalid:
        return "invalid_link", ""
    return "missing_link", ""


@dataclass
class _RowPayload:
    values: dict[str, Any]
    sources: dict[str, str]
    extras: dict[str, dict[str, Any]]
    identity: str
    identity_source: str


def _extract_row_payload(
    page: HtmlPage,
    row: etree._Element,
    row_config: dict[str, Any],
    plan: dict[str, Any],
    *,
    diagnostics: FieldDiagnostics | None = None,
) -> _RowPayload:
    scoped = ScopedHtmlPage(page, row)
    fields = row_config.get("fields") or {}
    values: dict[str, Any] = {}
    sources: dict[str, str] = {}
    extras: dict[str, dict[str, Any]] = {}
    price_fields = {
        key: fields[key]
        for key in ("price.amount", "price.currency")
        if key in fields
    }
    price_hits: dict[str, FieldHit] = {}
    if price_fields:
        price_hits = _extract_price_fields(scoped, price_fields, plan, diagnostics)
        for hit in price_hits.values():
            hit.mark_selected()
    for field_name, spec in fields.items():
        if field_name in {"price.amount", "price.currency"}:
            continue
        hit = extract_field(
            scoped, field_name, spec, plan, diagnostics=diagnostics
        )
        if hit is not None and _has_value(hit.value):
            values[field_name] = hit.value
            sources[field_name] = hit.source
            extras[field_name] = dict(hit.extra)

    site = plan.get("site") or {}
    locale = str(site.get("locale") or "")
    amount_hit = price_hits.get("price.amount")
    currency_hit = price_hits.get("price.currency")
    amount: float | None = None
    if amount_hit is not None:
        raw_amount = amount_hit.value
        if isinstance(raw_amount, (int, float)) and not isinstance(raw_amount, bool):
            number = float(raw_amount)
            amount = number if math.isfinite(number) else None
        else:
            amount = parse_number(
                str(raw_amount),
                locale=locale,
                machine=bool(amount_hit.extra.get("machine", True)),
            )
        if (
            (amount is None or amount <= 0)
            and diagnostics is not None
            and amount_hit.trace is not None
        ):
            amount_hit.trace.status = "invalid_value"
    currency = ""
    if currency_hit is not None:
        currency = normalize_currency(currency_hit.value)
        if (
            not re.fullmatch(r"[A-Z]{3}", currency)
            and diagnostics is not None
            and currency_hit.trace is not None
        ):
            currency_hit.trace.status = "invalid_value"
    quote_complete = (
        amount is not None
        and amount > 0
        and bool(re.fullmatch(r"[A-Z]{3}", currency))
        and amount_hit is not None
        and currency_hit is not None
    )
    if quote_complete:
        values["price.amount"] = amount
        values["price.currency"] = currency
        sources["price.amount"] = amount_hit.source
        sources["price.currency"] = currency_hit.source
        extras["price.amount"] = dict(amount_hit.extra)
        extras["price.currency"] = dict(currency_hit.extra)
    elif (
        diagnostics is not None
        and amount_hit is not None
        and amount_hit.trace is not None
        and amount_hit.trace.status == "selected"
    ):
        amount_hit.trace.status = "selected_without_currency"

    if "name" in values:
        name = clean_name(
            str(values["name"]),
            page_url=page.url,
            site_names=_site_names(scoped, plan),
        )
        if name:
            values["name"] = name
        else:
            values.pop("name", None)
            sources.pop("name", None)
            extras.pop("name", None)
    if "primary_image_url" in values:
        image = clean_text(str(values["primary_image_url"]))
        if image:
            values["primary_image_url"] = urljoin(page.base_url, image)
        else:
            values.pop("primary_image_url", None)
            sources.pop("primary_image_url", None)
            extras.pop("primary_image_url", None)

    identity = ""
    identity_source = ""
    id_spec = row_config.get("id")
    if isinstance(id_spec, dict):
        id_hit = extract_field(
            scoped, "id", id_spec, plan, diagnostics=diagnostics
        )
        if id_hit is not None:
            identity = clean_text(str(id_hit.value))
            identity_source = id_hit.source if identity else ""
    return _RowPayload(
        values=values,
        sources=sources,
        extras=extras,
        identity=identity,
        identity_source=identity_source,
    )


def extract_rows(
    page: HtmlPage,
    row_config: dict[str, Any],
    plan: dict[str, Any],
    *,
    link_selector: Any,
    limit: int | None = None,
    collect_diagnostics: bool = False,
    show_values: bool = False,
) -> RowExtraction:
    """Extract one candidate per listing row using row-scoped selectors."""
    row_elements = page.select(
        row_config["selector"], "discovery.sources[].row.selector"
    )
    stats = {
        "matched": len(row_elements),
        "candidates": 0,
        "duplicate_link": 0,
        "missing_link": 0,
        "out_of_scope_link": 0,
        "invalid_link": 0,
    }
    result = RowExtraction(matched=len(row_elements), stats=stats)
    seen_links: set[str] = set()
    for index, row in enumerate(row_elements):
        if limit is not None and len(result.candidates) >= limit:
            break
        status, link = _row_link(page, row, link_selector, plan)
        if status != "candidate":
            stats[status] = int(stats.get(status, 0)) + 1
            if collect_diagnostics:
                result.diagnostics.append(
                    RowDiagnostic(row_index=index, status=status)
                )
            continue
        duplicate = link in seen_links
        row_diagnostics = FieldDiagnostics(show_values=show_values) if collect_diagnostics else None
        payload = (
            _extract_row_payload(
                page, row, row_config, plan, diagnostics=row_diagnostics
            )
            if (collect_diagnostics or not duplicate)
            else None
        )
        if duplicate:
            stats["duplicate_link"] += 1
            if collect_diagnostics and payload is not None:
                result.diagnostics.append(
                    RowDiagnostic(
                        row_index=index,
                        status="duplicate_link",
                        link=link,
                        identity=payload.identity,
                        field_diagnostics=row_diagnostics or FieldDiagnostics(),
                        values=dict(payload.values),
                        sources=dict(payload.sources),
                    )
                )
            continue
        seen_links.add(link)
        payload = payload or _extract_row_payload(page, row, row_config, plan)
        candidate = RowCandidate(
            row_index=index,
            source_url=link,
            identity=payload.identity,
            identity_source=payload.identity_source,
            values=dict(payload.values),
            sources=dict(payload.sources),
            extras={
                key: dict(value) for key, value in payload.extras.items()
            },
        )
        result.candidates.append(candidate)
        stats["candidates"] += 1
        if collect_diagnostics and row_diagnostics is not None:
            result.diagnostics.append(
                RowDiagnostic(
                    row_index=index,
                    status="candidate",
                    link=link,
                    identity=payload.identity,
                    field_diagnostics=row_diagnostics,
                    values=dict(payload.values),
                    sources=dict(payload.sources),
                )
            )
    return result


def apply_row_candidate(
    product: ExtractedProduct, candidate: dict[str, Any]
) -> tuple[ExtractedProduct, list[str]]:
    """Fill missing core product fields from a listing row candidate."""
    if not isinstance(candidate, dict):
        return product, []
    row_values = candidate.get("values")
    if not isinstance(row_values, dict):
        return product, []
    row_sources = candidate.get("sources")
    if not isinstance(row_sources, dict):
        row_sources = {}
    row_extras = candidate.get("extras")
    if not isinstance(row_extras, dict):
        row_extras = {}
    values = dict(product.values)
    sources = dict(product.sources)
    extras = {
        key: dict(value) if isinstance(value, dict) else value
        for key, value in product.extras.items()
    }
    used: list[str] = []

    def take_row_field(field_name: str, row_value: Any) -> None:
        values[field_name] = row_value
        label = str(row_sources.get(field_name) or "candidate")
        sources[field_name] = f"row:{label}"
        extra = row_extras.get(field_name)
        extras[field_name] = dict(extra) if isinstance(extra, dict) else {}
        used.append(field_name)

    for field_name in ("name", "primary_image_url"):
        if _has_value(values.get(field_name)):
            continue
        candidate_value = row_values.get(field_name)
        if _has_value(candidate_value):
            take_row_field(field_name, candidate_value)

    detail_amount = values.get("price.amount")
    detail_currency = str(values.get("price.currency") or "")
    detail_quote_present = detail_amount is not None and bool(detail_currency)
    if not detail_quote_present:
        row_amount = row_values.get("price.amount")
        row_currency = normalize_currency(row_values.get("price.currency"))
        row_quote_valid = (
            isinstance(row_amount, (int, float))
            and not isinstance(row_amount, bool)
            and math.isfinite(float(row_amount))
            and float(row_amount) > 0
            and bool(re.fullmatch(r"[A-Z]{3}", row_currency))
        )
        if row_quote_valid:
            take_row_field("price.amount", float(row_amount))
            take_row_field("price.currency", row_currency)
    return (
        ExtractedProduct(
            values=values,
            sources=sources,
            extras=extras,
            description_status=product.description_status,
            partial_reason=product.partial_reason,
            missing_reasons=dict(product.missing_reasons),
        ),
        used,
    )


def html_from_text(value: str) -> str:
    """Kept as a named helper for tests and future extractors."""
    return text_to_html(value)
