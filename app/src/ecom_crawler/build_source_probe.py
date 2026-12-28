"""Read-only build-time source/interface candidate probe for saved pages.

The probe inspects one saved HTML page offline, extracts evidence about
JSON-LD, embedded JSON, inline endpoint hints and forms, optionally performs
bounded read-only GET checks with the runtime's static session family, and
returns routing evidence for the build agent.  It never generates rules,
never sends cookies or custom auth headers, and never issues POST/GraphQL or
state-changing requests.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib
import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

DEFAULT_PROBE_TIMEOUT = 15.0
DEFAULT_MAX_PROBES = 3
MAX_PROBES = 5
DEFAULT_MAX_BYTES = 2 * 1024 * 1024
MAX_HTML_BYTES = 20 * 1024 * 1024
EMBEDDED_JSON_LIMIT = 1024 * 1024
MAX_CANDIDATES = 20
MAX_LIST_PATHS = 12
JSON_WALK_LIMIT = 1200

_SECRET_QUERY_NAMES = {
    "access_token",
    "apikey",
    "api_key",
    "auth",
    "authorization",
    "code",
    "cookie",
    "csrf",
    "id_token",
    "key",
    "password",
    "secret",
    "session",
    "sessionid",
    "sid",
    "sig",
    "signature",
    "token",
}
_DYNAMIC_QUERY_NAMES = {
    "access_token",
    "apikey",
    "api_key",
    "auth",
    "authorization",
    "csrf",
    "key",
    "nonce",
    "sig",
    "signature",
    "token",
}
_PAGE_PARAMS = {
    "page",
    "p",
    "paged",
    "pages",
    "page_no",
    "pageno",
    "page_num",
    "pagenum",
    "pg",
}
_OFFSET_PARAMS = {"offset", "skip", "start", "from"}
_LIMIT_PARAMS = {
    "limit",
    "per_page",
    "perpage",
    "page_size",
    "pagesize",
    "size",
    "count",
    "take",
    "rows",
    "num",
}
_CURSOR_PARAMS = {
    "cursor",
    "after",
    "page_token",
    "pagetoken",
    "next_cursor",
    "nextcursor",
    "end_cursor",
    "endcursor",
    "starting_after",
}
_TITLE_KEYS = {
    "name",
    "title",
    "product_name",
    "productname",
    "product_title",
    "producttitle",
    "item_name",
    "itemname",
    "display_name",
    "displayname",
}
_PRICE_KEYS = {
    "price",
    "regular_price",
    "regularprice",
    "sale_price",
    "saleprice",
    "price_amount",
    "priceamount",
    "final_price",
    "finalprice",
    "min_price",
    "minprice",
    "unit_price",
    "unitprice",
}
_CURRENCY_KEYS = {
    "currency",
    "price_currency",
    "pricecurrency",
    "currency_code",
    "currencycode",
}
_URL_KEYS = {
    "url",
    "link",
    "href",
    "product_url",
    "producturl",
    "permalink",
    "path",
    "uri",
}
_HANDLE_KEYS = {"handle", "slug"}
_SKU_KEYS = {
    "sku",
    "id",
    "product_id",
    "productid",
    "item_id",
    "itemid",
    "code",
    "gtin",
    "ean",
    "mpn",
}
_IMAGE_KEYS = {
    "image",
    "image_url",
    "imageurl",
    "images",
    "thumbnail",
    "img",
    "primary_image",
    "featured_image",
}
_DESC_KEYS = {
    "description",
    "description_html",
    "descriptionhtml",
    "desc",
    "body_html",
    "bodyhtml",
    "detail",
    "summary",
}
_TOTAL_KEYS = {
    "total",
    "total_count",
    "totalcount",
    "total_items",
    "totalitems",
    "count",
    "found",
    "numfound",
    "total_results",
    "totalresults",
}
_HAS_NEXT_KEYS = {
    "has_more",
    "hasmore",
    "has_next",
    "hasnext",
    "hasnextpage",
}
_NEXT_CURSOR_KEYS = {
    "next_cursor",
    "nextcursor",
    "next_page_token",
    "nextpagetoken",
    "endcursor",
    "end_cursor",
    "next_token",
    "nexttoken",
}
_NEXT_URL_KEYS = {
    "next",
    "next_url",
    "nexturl",
    "next_page_url",
    "nextpageurl",
}
_EMBEDDED_SCRIPT_IDS = {
    "__NEXT_DATA__",
    "__NUXT__",
    "__NUXT_DATA__",
    "__INITIAL_STATE__",
    "__APOLLO_STATE__",
    "__PRELOADED_STATE__",
    "__REDUX_STATE__",
}
_STATIC_SUFFIXES = {
    ".js",
    ".mjs",
    ".css",
    ".map",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".avif",
    ".svg",
    ".ico",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp4",
    ".webm",
}
_ENDPOINT_HINT_RE = re.compile(
    r"(/api(?:/|$)|/graphql(?:/|$)|\.json(?:$|[?#])|"
    r"/(?:products?|catalog|collections?|items|search|categor(?:y|ies)|list)(?=/|\?|$))",
    re.IGNORECASE,
)
_FETCH_CALL_RE = re.compile(r"""\bfetch\s*\(\s*["'`]([^"'`\s]{1,500})["'`]""")
_AXIOS_CALL_RE = re.compile(
    r"""\baxios\.(get|post|put|patch|delete)\s*\(\s*["']([^"']{1,500})["']""",
    re.IGNORECASE,
)
_XHR_OPEN_RE = re.compile(
    r"""\.open\s*\(\s*["'](GET|POST|PUT|PATCH|DELETE)["']\s*,\s*["']([^"']{1,500})["']""",
    re.IGNORECASE,
)
_QUOTED_URL_RE = re.compile(
    r"""["']((?:https?://|//|/)[^"'\s<>]{1,500})["']"""
)
_ASSIGNMENT_JSON_RE = re.compile(
    r"""\bwindow\.(__[A-Za-z0-9_]+__|[A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*[\{\[]"""
)
_CSS_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]*$")
_ATTR_SAFE_RE = re.compile(r"""^[^"\\\]]+$""")
_HIDDEN_TOKEN_RE = re.compile(
    r"(?i)(token|csrf|viewstate|eventvalidation|nonce|signature|secret|auth|session)"
)
_LOGIN_WORD_RE = re.compile(r"(?i)(\blog\s?in\b|\bsign\s?in\b|登录|登入|connexion)")
_PASSWORD_INPUT_RE = re.compile(r"""(?i)<input[^>]+type\s*=\s*["']?password""")
_CHALLENGE_TITLE_RE = re.compile(r"(?i)(just a moment|请稍候|checking your browser)")


def redact_url(url: str) -> str:
    """Mask userinfo and sensitive query values before putting a URL in output."""

    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    netloc = parts.netloc
    if "@" in netloc:
        netloc = "***@" + netloc.rsplit("@", 1)[1]
    query = parse_qsl(parts.query, keep_blank_values=True)
    masked: list[tuple[str, str]] = []
    for key, value in query:
        if key.strip().lower() in _SECRET_QUERY_NAMES:
            masked.append((key, "[redacted]"))
        else:
            masked.append((key, value))
    return urlunsplit(
        (parts.scheme, netloc, parts.path, urlencode(masked, doseq=True), "")
    )


def _require(module: str, purpose: str) -> Any:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            f"{purpose} requires the {module!r} module; run this command with "
            "the build Python recorded in ../input/runtime.json"
        ) from exc


def _normalized_key(key: Any) -> str:
    return str(key).strip().lower().replace("-", "_")


def _is_http_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in {"http", "https"} and bool(parts.netloc)


def _origin(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    return f"{parts.scheme.lower()}://{parts.netloc.lower()}"


def _strip_fragment(url: str) -> str:
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))


def _looks_like_static_asset(url: str) -> bool:
    try:
        path = urlsplit(url).path.lower()
    except ValueError:
        return False
    return any(path.endswith(suffix) for suffix in _STATIC_SUFFIXES)


def _templated_url(raw: str) -> bool:
    return any(marker in raw for marker in ("${", "{{", "<%", "%7b", "{id}"))


def _endpoint_hint(raw: str) -> bool:
    return bool(_ENDPOINT_HINT_RE.search(raw))


def _normalize_url(raw: str, page_url: str) -> str | None:
    value = raw.strip().strip("'\"")
    if not value or value.startswith(("#", "javascript:", "mailto:", "data:", "tel:")):
        return None
    if value.startswith("//"):
        scheme = urlsplit(page_url).scheme if page_url else "https"
        value = f"{scheme}:{value}"
    if page_url:
        value = urljoin(page_url, value)
    elif not _is_http_url(value):
        return None
    if not _is_http_url(value):
        return None
    return _strip_fragment(value)


def _url_likely_endpoint(raw: str) -> bool:
    value = raw.strip()
    if not value or len(value) > 600:
        return False
    if value.startswith(("#", "javascript:", "mailto:", "data:", "tel:")):
        return False
    if value.startswith(("http://", "https://", "//", "/", "./", "../", "?")):
        return True
    return "/" in value and _endpoint_hint(value)


def _query_params(url: str) -> list[str]:
    try:
        return [key for key, _ in parse_qsl(urlsplit(url).query, keep_blank_values=True)]
    except ValueError:
        return []


def _first_item_dict(items: Any) -> dict[str, Any] | None:
    if isinstance(items, list):
        for item in items[:5]:
            if isinstance(item, dict):
                return item
    return None


def _item_url_fields(item: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for key, value in item.items():
        name = str(key)
        if _normalized_key(name) not in _URL_KEYS:
            continue
        if isinstance(value, str) and value.strip():
            found.append(name)
        if len(found) >= 5:
            break
    return found


def _item_handle_fields(item: dict[str, Any]) -> list[str]:
    found: list[str] = []
    for key, value in item.items():
        name = str(key)
        if _normalized_key(name) in _HANDLE_KEYS and isinstance(value, str) and value.strip():
            found.append(name)
        if len(found) >= 3:
            break
    return found


def _field_hints(mapping: dict[str, Any]) -> dict[str, str]:
    hints: dict[str, str] = {}
    for key, value in mapping.items():
        name = str(key)
        norm = _normalized_key(name)
        if norm in _TITLE_KEYS and isinstance(value, (str, int, float)):
            hints.setdefault("name", name)
        elif norm in _PRICE_KEYS and isinstance(value, (str, int, float)):
            hints.setdefault("price.amount", name)
        elif norm in _CURRENCY_KEYS and isinstance(value, str):
            hints.setdefault("price.currency", name)
        elif norm in _SKU_KEYS and isinstance(value, (str, int, float)):
            hints.setdefault("sku", name)
        elif norm in _IMAGE_KEYS and isinstance(value, (str, list, dict)):
            hints.setdefault("primary_image_url", name)
        elif norm in _DESC_KEYS and isinstance(value, str):
            hints.setdefault("description_html", name)
        elif norm in {"offers", "offer", "price"} and isinstance(value, (dict, list)):
            offer = value if isinstance(value, dict) else _first_item_dict(value)
            if not isinstance(offer, dict):
                continue
            prefix = name if isinstance(value, dict) else f"{name}.0"
            if norm == "price":
                prefix = name
            for nested_key, nested_value in offer.items():
                nested_name = str(nested_key)
                nested_norm = _normalized_key(nested_name)
                nested_path = f"{prefix}.{nested_name}"
                if nested_norm in _PRICE_KEYS and isinstance(
                    nested_value, (str, int, float)
                ):
                    hints.setdefault("price.amount", nested_path)
                elif nested_norm in _CURRENCY_KEYS and isinstance(nested_value, str):
                    hints.setdefault("price.currency", nested_path)
                elif nested_norm == "amount" and isinstance(
                    nested_value, (str, int, float)
                ):
                    hints.setdefault("price.amount", nested_path)
    return hints


def _is_product_like(fields: dict[str, str]) -> bool:
    return "name" in fields and any(
        key in fields for key in ("price.amount", "sku", "primary_image_url")
    )


def _append_limited(target: list[Any], value: Any, limit: int = 5) -> None:
    if len(target) < limit and value not in target:
        target.append(value)


def analyze_json_payload(payload: Any) -> dict[str, Any]:
    """Return bounded structure and pagination hints without value dumps."""

    top_type = (
        "object"
        if isinstance(payload, dict)
        else "array"
        if isinstance(payload, list)
        else "scalar"
    )
    result: dict[str, Any] = {
        "top_level_type": top_type,
        "top_level_keys": (
            [str(key)[:80] for key in list(payload)[:30]] if isinstance(payload, dict) else []
        ),
        "top_level_length": len(payload) if isinstance(payload, list) else None,
        "list_paths": [],
        "product_objects": [],
        "pagination": {
            "total_paths": [],
            "has_next_paths": [],
            "next_cursor_paths": [],
            "next_url_paths": [],
        },
    }
    list_paths: list[dict[str, Any]] = result["list_paths"]
    product_objects: list[dict[str, Any]] = result["product_objects"]
    pagination: dict[str, list[str]] = result["pagination"]
    visited = 0

    def walk(value: Any, path: str, depth: int) -> None:
        nonlocal visited
        if visited >= JSON_WALK_LIMIT or depth > 5:
            return
        visited += 1
        if isinstance(value, dict):
            fields = _field_hints(value)
            if (
                _is_product_like(fields)
                and len(product_objects) < 5
                and path
            ):
                product_objects.append(
                    {
                        "path": path,
                        "fields": fields,
                        "keys": [str(key)[:80] for key in list(value)[:12]],
                    }
                )
                return
            for key, child in list(value.items())[:50]:
                if not isinstance(key, str) or not key or len(key) > 100:
                    continue
                child_path = f"{path}.{key}" if path else key
                norm = _normalized_key(key)
                if norm in _TOTAL_KEYS and (
                    isinstance(child, int)
                    and not isinstance(child, bool)
                    or isinstance(child, str)
                    and child.isdigit()
                ):
                    _append_limited(pagination["total_paths"], child_path)
                elif norm in _HAS_NEXT_KEYS and isinstance(child, bool):
                    _append_limited(pagination["has_next_paths"], child_path)
                elif (
                    norm in _NEXT_CURSOR_KEYS
                    and isinstance(child, str)
                    and child.strip()
                ):
                    _append_limited(pagination["next_cursor_paths"], child_path)
                elif (
                    norm in _NEXT_URL_KEYS
                    and isinstance(child, str)
                    and child.startswith(("http://", "https://", "/"))
                ):
                    _append_limited(pagination["next_url_paths"], child_path)
                walk(child, child_path, depth + 1)
        elif isinstance(value, list) and path and len(list_paths) < MAX_LIST_PATHS:
            first = value[0] if value else None
            entry: dict[str, Any] = {
                "path": path,
                "count": len(value),
                "item_type": (
                    "object"
                    if isinstance(first, dict)
                    else "string"
                    if isinstance(first, str)
                    else "empty"
                    if first is None
                    else "mixed"
                ),
                "item_keys": [],
                "product_like": False,
                "url_fields": [],
                "handle_fields": [],
            }
            if isinstance(first, dict):
                entry["item_keys"] = [
                    str(key)[:80] for key in list(first)[:12]
                ]
                fields = _field_hints(first)
                entry["product_like"] = _is_product_like(fields)
                entry["url_fields"] = _item_url_fields(first)
                entry["handle_fields"] = _item_handle_fields(first)
            elif isinstance(first, str):
                entry["string_items_look_like_urls"] = all(
                    isinstance(item, str)
                    and item.startswith(("http://", "https://", "/"))
                    for item in value[:5]
                    if item
                )
            list_paths.append(entry)

    walk(payload, "", 0)
    return result


def _json_ld_summary(payloads: list[Any]) -> dict[str, Any]:
    types: set[str] = set()
    product_like = False
    list_like = False
    for payload in payloads:
        nodes: list[Any] = []
        if isinstance(payload, dict):
            graph = payload.get("@graph")
            if isinstance(graph, list):
                nodes.extend(graph)
            nodes.append(payload)
        elif isinstance(payload, list):
            nodes.extend(payload)
        for node in nodes:
            if not isinstance(node, dict):
                continue
            raw_type = node.get("@type")
            if isinstance(raw_type, str):
                types.add(raw_type)
            elif isinstance(raw_type, list):
                for item in raw_type:
                    if isinstance(item, str):
                        types.add(item)
            if isinstance(node.get("itemListElement"), list):
                list_like = True
    lower = {item.casefold() for item in types}
    product_like = any(
        item in {"product", "productgroup", "individualproduct"}
        or item.endswith("product")
        for item in lower
    )
    list_like = list_like or bool(
        lower & {"itemlist", "collectionpage", "searchresultspage"}
    )
    return {
        "count": len(payloads),
        "types": sorted(types)[:20],
        "product_like": product_like,
        "list_like": list_like,
    }


def _selector_for_script(script: Any, counter: dict[str, int]) -> tuple[str, int]:
    ident = (script.get("id") or "").strip()
    script_type = (script.get("type") or "").strip()
    if ident and _CSS_IDENT_RE.match(ident):
        selector = f"script#{ident}"
    elif ident and _ATTR_SAFE_RE.match(ident):
        selector = f'script[id="{ident}"]'
    elif script_type and _ATTR_SAFE_RE.match(script_type):
        selector = f'script[type="{script_type}"]'
    else:
        selector = "script"
    index = counter.get(selector, 0)
    counter[selector] = index + 1
    return selector, index


def _is_embedded_json_script(script: Any) -> bool:
    ident = (script.get("id") or "").strip()
    script_type = (script.get("type") or "").strip().lower()
    if ident in _EMBEDDED_SCRIPT_IDS:
        return True
    return "json" in script_type and "ld+json" not in script_type


def _scan_endpoint_text(
    text: str, page_url: str
) -> list[tuple[str, str, str]]:
    """Return (method, raw_url, source) triples from inline script text."""

    del page_url
    found: list[tuple[str, str, str]] = []
    for match in _FETCH_CALL_RE.finditer(text):
        raw = match.group(1)
        offset = match.end()
        method = "GET"
        method_match = re.search(
            r"""method\s*:\s*["']([A-Za-z]+)["']""", text[offset : offset + 250]
        )
        if method_match:
            method = method_match.group(1).upper()
        found.append((method, raw, "inline_script"))
    for match in _AXIOS_CALL_RE.finditer(text):
        found.append((match.group(1).upper(), match.group(2), "inline_script"))
    for match in _XHR_OPEN_RE.finditer(text):
        found.append((match.group(1).upper(), match.group(2), "inline_script"))
    seen_raw = {raw for _, raw, _ in found}
    for match in _QUOTED_URL_RE.finditer(text):
        raw = match.group(1)
        if raw not in seen_raw and _endpoint_hint(raw):
            found.append(("GET", raw, "inline_script"))
    return found


def _candidate_public(candidate: dict[str, Any], page_url: str) -> dict[str, Any]:
    raw = str(candidate.get("_raw_url") or candidate.get("url") or "")
    resolved = bool(candidate.get("_resolved", False))
    origin = _origin(page_url) if page_url else ""
    same_origin = bool(origin and _origin(raw) == origin) if resolved else None
    query_names = _query_params(raw)
    templated = _templated_url(raw)
    signals: list[str] = []
    method = str(candidate.get("method") or "GET").upper()
    if method != "GET":
        signals.append(f"method_{method.lower()}")
    if templated:
        signals.append("templated_url")
    if any(name.strip().lower() in _DYNAMIC_QUERY_NAMES for name in query_names):
        signals.append("dynamic_query_token")
    if any(name.strip().lower() in _PAGE_PARAMS for name in query_names):
        signals.append("page_query_param")
    if any(name.strip().lower() in _OFFSET_PARAMS for name in query_names):
        signals.append("offset_query_param")
    if any(name.strip().lower() in _CURSOR_PARAMS for name in query_names):
        signals.append("cursor_query_param")
    if same_origin is False:
        signals.append("cross_origin")

    skip_reason = ""
    if not resolved:
        skip_reason = "page_url_missing"
    elif method != "GET":
        skip_reason = "method_not_get"
    elif templated:
        skip_reason = "templated_url"
    elif "dynamic_query_token" in signals:
        skip_reason = "dynamic_query_token"
    elif candidate.get("source") == "form":
        skip_reason = "form_submission"
    elif same_origin is False and candidate.get("source") != "explicit":
        skip_reason = "cross_origin"
    probeable = not skip_reason
    return {
        "method": method,
        "url": redact_url(raw),
        "source": candidate.get("source") or "inline_script",
        "resolved": resolved,
        "same_origin": same_origin,
        "templated": templated,
        "query_params": sorted(set(query_names)),
        "signals": sorted(set(signals)),
        "probeable": probeable,
        "probe_skip_reason": skip_reason,
        "probe_status": "not_requested",
        "form": candidate.get("form"),
    }


def _add_candidate(
    candidates: list[dict[str, Any]],
    seen: set[tuple[str, str]],
    *,
    method: str,
    raw_url: str,
    source: str,
    page_url: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    value = raw_url.strip()
    if not value or not _url_likely_endpoint(value):
        return None
    resolved_url = _normalize_url(value, page_url)
    templated = _templated_url(value)
    if resolved_url is None:
        if page_url or not value.startswith(("/", "./", "../", "?")):
            return None
        resolved_url = _strip_fragment(value)
        resolved = False
    else:
        resolved = True
    if not templated and _looks_like_static_asset(resolved_url):
        return None
    method = method.upper()
    key = (method, resolved_url)
    if key in seen:
        existing = next(
            (
                item
                for item in candidates
                if item.get("method") == method and item.get("url") == resolved_url
            ),
            None,
        )
        if existing is not None and source == "explicit":
            existing["source"] = source
            existing["_public"] = _candidate_public(existing, page_url)
        return existing
    if len(candidates) >= MAX_CANDIDATES:
        return None
    seen.add(key)
    payload = {
        "method": method,
        "url": resolved_url,
        "_raw_url": resolved_url,
        "_resolved": resolved,
        "source": source,
    }
    if extra:
        payload.update(extra)
    payload["_public"] = _candidate_public(payload, page_url)
    candidates.append(payload)
    return payload


def analyze_html(
    body: bytes,
    *,
    page_url: str = "",
    html_path: str = "",
) -> dict[str, Any]:
    """Inspect saved HTML offline and return document/signals/candidates."""

    lxml_html = _require("lxml.html", "sources")
    parser = lxml_html.HTMLParser(recover=True, remove_comments=True, no_network=True)
    try:
        tree = lxml_html.document_fromstring(body, parser=parser)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"cannot parse HTML: {type(exc).__name__}: {exc}") from exc

    warnings: list[str] = []
    title_nodes = tree.xpath("//title[1]")
    title = ""
    if title_nodes:
        title = " ".join(title_nodes[0].text_content().split())[:200]

    canonical = ""
    for link in tree.xpath("//link[@href]"):
        rels = (link.get("rel") or "").casefold().split()
        href = (link.get("href") or "").strip()
        if "canonical" in rels and href:
            canonical = href
            break
    og_url = ""
    for meta in tree.xpath("//meta[@content]"):
        if (meta.get("property") or "").casefold() == "og:url":
            og_url = (meta.get("content") or "").strip()
            break

    page_url_source = "arg" if page_url else ("canonical" if canonical else "og_url" if og_url else "none")
    if not page_url:
        if canonical and _is_http_url(canonical):
            page_url = canonical
        elif og_url and _is_http_url(og_url):
            page_url = og_url

    bodies = tree.xpath("//body")
    root = bodies[0] if bodies else tree
    text_chunks = root.xpath(
        ".//text()[not(ancestor::script or ancestor::style or ancestor::noscript "
        "or ancestor::template)]"
    )
    visible_text = " ".join(" ".join(chunk.split()) for chunk in text_chunks if chunk.strip())
    visible_chars = len(visible_text)

    anchors = [
        anchor
        for anchor in tree.xpath("//a[@href]")
        if (anchor.get("href") or "").strip()
        and not (anchor.get("href") or "").strip().startswith(("#", "javascript:", "mailto:"))
    ]
    scripts = tree.xpath("//script")
    script_selector_counter: dict[str, int] = {}
    json_ld_payloads: list[Any] = []
    json_ld_invalid = 0
    embedded_candidates: list[dict[str, Any]] = []
    embedded_invalid: list[dict[str, Any]] = []
    assignment_hints: list[str] = []
    candidates: list[dict[str, Any]] = []
    seen_candidates: set[tuple[str, str]] = set()

    for script in scripts:
        ident = (script.get("id") or "").strip()
        script_type = (script.get("type") or "").strip()
        text = script.text or ""
        selector, selector_index = _selector_for_script(script, script_selector_counter)
        lowered_type = script_type.lower()
        if "ld+json" in lowered_type:
            if text.strip():
                try:
                    json_ld_payloads.append(json.loads(text))
                except (ValueError, TypeError):
                    json_ld_invalid += 1
            continue
        if _is_embedded_json_script(script):
            raw_bytes = text.encode("utf-8", "replace")
            if not text.strip():
                embedded_invalid.append(
                    {"selector": selector, "index": selector_index, "reason": "empty"}
                )
                continue
            if len(raw_bytes) > EMBEDDED_JSON_LIMIT:
                embedded_invalid.append(
                    {
                        "selector": selector,
                        "index": selector_index,
                        "reason": "payload_too_large",
                        "bytes": len(raw_bytes),
                    }
                )
                continue
            try:
                payload = json.loads(text)
            except (ValueError, TypeError):
                embedded_invalid.append(
                    {
                        "selector": selector,
                        "index": selector_index,
                        "reason": "invalid_json",
                        "bytes": len(raw_bytes),
                    }
                )
                continue
            summary = analyze_json_payload(payload)
            embedded_candidates.append(
                {
                    "selector": selector,
                    "index": selector_index,
                    "id": ident or None,
                    "type": script_type or None,
                    "bytes": len(raw_bytes),
                    "parsed": True,
                    "top_level_type": summary["top_level_type"],
                    "top_level_keys": summary["top_level_keys"],
                    "list_paths": summary["list_paths"],
                    "product_objects": summary["product_objects"],
                    "pagination": summary["pagination"],
                    "product_like": bool(
                        summary["product_objects"]
                        or any(item["product_like"] for item in summary["list_paths"])
                    ),
                }
            )
            continue

        if not text:
            continue
        scan_text = text[:500_000]
        if len(text) > len(scan_text):
            warnings.append(f"inline script {selector} truncated for endpoint scan")
        for variable in _ASSIGNMENT_JSON_RE.findall(scan_text):
            label = f"window.{variable}"
            if label not in assignment_hints:
                assignment_hints.append(label)
        for method, raw_url, source in _scan_endpoint_text(scan_text, page_url):
            _add_candidate(
                candidates,
                seen_candidates,
                method=method,
                raw_url=raw_url,
                source=source,
                page_url=page_url,
            )

    for element in tree.iter():
        if not isinstance(element.tag, str):
            continue
        for attr_name, attr_value in element.attrib.items():
            if not attr_name.startswith("data-") or not attr_value:
                continue
            raw_value = attr_value.strip()
            if _url_likely_endpoint(raw_value) and _endpoint_hint(raw_value):
                _add_candidate(
                    candidates,
                    seen_candidates,
                    method="GET",
                    raw_url=raw_value,
                    source="data_attribute",
                    page_url=page_url,
                )
                continue
            for method, raw_url, source in _scan_endpoint_text(attr_value, page_url):
                _add_candidate(
                    candidates,
                    seen_candidates,
                    method=method,
                    raw_url=raw_url,
                    source="data_attribute",
                    page_url=page_url,
                )

    forms: list[dict[str, Any]] = []
    password_field = False
    for form in tree.xpath("//form")[:10]:
        method = (form.get("method") or "get").strip().upper() or "GET"
        action_raw = (form.get("action") or "").strip()
        hidden_names: list[str] = []
        has_password = False
        for control in form.xpath(".//input|.//select|.//textarea|.//button"):
            name = (control.get("name") or "").strip()
            if not name:
                continue
            input_type = (control.get("type") or "text").strip().lower()
            if input_type == "password":
                has_password = True
            if input_type == "hidden":
                hidden_names.append(name[:80])
        hidden_names = hidden_names[:20]
        dynamic_fields = [name for name in hidden_names if _HIDDEN_TOKEN_RE.search(name)]
        password_field = password_field or has_password
        forms.append(
            {
                "method": method,
                "action": redact_url(action_raw) if action_raw else None,
                "hidden_fields": hidden_names,
                "dynamic_fields": dynamic_fields,
                "password_field": has_password,
            }
        )
        if action_raw:
            _add_candidate(
                candidates,
                seen_candidates,
                method=method,
                raw_url=action_raw,
                source="form",
                page_url=page_url,
                extra={
                    "form": {
                        "hidden_fields": hidden_names,
                        "dynamic_fields": dynamic_fields,
                        "password_field": has_password,
                    }
                },
            )

    raw_bytes_count = len(body)
    shell_suspected = bool(
        scripts
        and (
            visible_chars < 80
            or (visible_chars < 300 and visible_chars < raw_bytes_count * 0.02)
        )
    )
    static_html_data = (not shell_suspected) and (
        visible_chars >= 80
        or (len(anchors) >= 3 and visible_chars >= 30)
    )
    try:
        from .build_tools import _is_challenge_body
    except Exception:  # noqa: BLE001 - optional helper
        _is_challenge_body = None  # type: ignore[assignment]
    challenge_suspected = False
    if _is_challenge_body is not None:
        challenge_suspected = bool(_is_challenge_body(body))
    if not challenge_suspected and _CHALLENGE_TITLE_RE.search(title):
        challenge_suspected = True

    return {
        "html": html_path,
        "page_url": page_url or None,
        "page_url_source": page_url_source,
        "title": title,
        "canonical": canonical or None,
        "document": {
            "bytes": raw_bytes_count,
            "visible_text_chars": visible_chars,
            "script_count": len(scripts),
            "anchor_count": len(anchors),
            "form_count": len(forms),
            "password_field": password_field,
            "shell_suspected": shell_suspected,
            "static_html_data": static_html_data,
            "challenge_suspected": challenge_suspected,
        },
        "signals": {
            "json_ld": _json_ld_summary(json_ld_payloads),
            "json_ld_invalid": json_ld_invalid,
            "embedded_json": embedded_candidates,
            "embedded_json_invalid": embedded_invalid[:5],
            "assignment_json_hints": assignment_hints[:5],
            "forms": forms,
        },
        "candidates": candidates,
        "warnings": warnings,
    }


def _parse_query_param(
    query_names: list[str], names: set[str], raw_url: str
) -> tuple[str, str] | None:
    lowered = {name.strip().lower(): name for name in query_names}
    for candidate in names:
        if candidate in lowered:
            actual = lowered[candidate]
            for key, value in parse_qsl(urlsplit(raw_url).query, keep_blank_values=True):
                if key == actual:
                    return actual, value
    return None


def _int_value(value: str) -> int | None:
    try:
        parsed = int(value.strip())
    except (ValueError, AttributeError):
        return None
    return parsed if parsed >= 0 else None


def infer_pagination(
    request_url: str,
    analysis: dict[str, Any],
    *,
    item_count: int | None = None,
) -> dict[str, Any]:
    """Infer a runtime-compatible public_json pagination hint from evidence."""

    query_names = _query_params(request_url)
    pagination = analysis.get("pagination") if isinstance(analysis, dict) else {}
    pagination = pagination if isinstance(pagination, dict) else {}
    total_paths = list(pagination.get("total_paths") or [])
    has_next_paths = list(pagination.get("has_next_paths") or [])
    next_cursor_paths = list(pagination.get("next_cursor_paths") or [])
    next_url_paths = list(pagination.get("next_url_paths") or [])

    evidence = {
        "query_params": sorted(set(query_names)),
        "total_paths": total_paths,
        "has_next_paths": has_next_paths,
        "next_cursor_paths": next_cursor_paths,
        "next_url_paths": next_url_paths,
    }
    cursor = _parse_query_param(query_names, _CURSOR_PARAMS, request_url)
    if next_cursor_paths and (cursor or not query_names):
        return {
            "pagination": {
                "type": "cursor",
                "cursor_param": cursor[0] if cursor else "cursor",
                "next_cursor_path": next_cursor_paths[0],
            },
            "evidence": evidence,
        }
    offset = _parse_query_param(query_names, _OFFSET_PARAMS, request_url)
    limit = _parse_query_param(query_names, _LIMIT_PARAMS, request_url)
    if offset or (limit and any(name in _OFFSET_PARAMS for name in query_names)):
        limit_value = _int_value(limit[1]) if limit else None
        page_size = limit_value if limit_value and limit_value >= 1 else (
            item_count if item_count and item_count >= 1 else 20
        )
        suggestion: dict[str, Any] = {
            "type": "offset",
            "offset_param": offset[0] if offset else "offset",
            "limit_param": limit[0] if limit else "limit",
            "page_size": page_size,
            "offset": _int_value(offset[1]) if offset else 0,
        }
        if total_paths:
            suggestion["total_path"] = total_paths[0]
        return {"pagination": suggestion, "evidence": evidence}
    page = _parse_query_param(query_names, _PAGE_PARAMS, request_url)
    if page:
        start = _int_value(page[1])
        return {
            "pagination": {
                "type": "page_param",
                "param": page[0],
                "start": start if start is not None else 1,
            },
            "evidence": evidence,
        }
    return {"pagination": {"type": "none"}, "evidence": evidence}


def public_json_hint(
    analysis: dict[str, Any], request_url: str
) -> dict[str, Any]:
    list_paths = [
        item
        for item in analysis.get("list_paths") or []
        if isinstance(item, dict) and item.get("path")
    ]
    chosen: dict[str, Any] | None = None
    for candidate in list_paths:
        if candidate.get("path") == "$":
            continue
        if candidate.get("product_like") and candidate.get("url_fields"):
            chosen = candidate
            break
    if chosen is None:
        for candidate in list_paths:
            if candidate.get("path") == "$":
                continue
            if candidate.get("product_like"):
                chosen = candidate
                break
    if chosen is None:
        for candidate in list_paths:
            if (
                candidate.get("path") != "$"
                and candidate.get("item_type") == "object"
                and int(candidate.get("count") or 0) > 0
            ):
                chosen = candidate
                break
    if chosen is None:
        return {
            "usable": False,
            "items_path": None,
            "url_field": None,
            "url_field_candidates": [],
            "handle_fields": [],
            "pagination": {"type": "none"},
            "pagination_evidence": {},
            "root_list": any(item.get("path") == "$" for item in list_paths),
        }
    pagination = infer_pagination(
        request_url, analysis, item_count=int(chosen.get("count") or 0)
    )
    url_fields = list(chosen.get("url_fields") or [])
    handle_fields = list(chosen.get("handle_fields") or [])
    return {
        "usable": True,
        "items_path": chosen.get("path"),
        "url_field": url_fields[0] if url_fields else None,
        "url_field_candidates": url_fields,
        "handle_fields": handle_fields,
        "pagination": pagination["pagination"],
        "pagination_evidence": pagination["evidence"],
        "root_list": False,
    }


def _header_value(headers: Any, name: str) -> str:
    if not headers:
        return ""
    try:
        items = headers.items()
    except AttributeError:
        return ""
    lowered = name.casefold()
    for key, value in items:
        if str(key).casefold() == lowered:
            return str(value)
    return ""


def _body_text(body: bytes, limit: int = 20000) -> str:
    return body[:limit].decode("utf-8", "replace")


def _looks_like_login(body: bytes) -> bool:
    text = _body_text(body, 8000)
    if _PASSWORD_INPUT_RE.search(text):
        return True
    title_match = re.search(r"(?is)<title[^>]*>(.*?)</title>", text)
    return bool(
        title_match
        and _LOGIN_WORD_RE.search(re.sub(r"<[^>]+>", " ", title_match.group(1)))
    )


def _looks_like_challenge(body: bytes, headers: Any) -> bool:
    mitigated = _header_value(headers, "cf-mitigated").casefold()
    if "challenge" in mitigated:
        return True
    if _CHALLENGE_TITLE_RE.search(_body_text(body, 4000)):
        return True
    try:
        from .build_tools import _is_challenge_body
    except Exception:  # noqa: BLE001 - optional helper
        return False
    return bool(_is_challenge_body(body))


def _probe_response(
    candidate: dict[str, Any],
    args: argparse.Namespace,
) -> dict[str, Any]:
    raw_url = str(candidate["_raw_url"])
    started = time.perf_counter()
    probe: dict[str, Any] = {
        "url": redact_url(raw_url),
        "method": "GET",
        "status": None,
        "final_url": None,
        "content_type": "",
        "bytes": 0,
        "elapsed_ms": 0,
        "result": "transport_error",
        "access": "transport_error",
        "error": "",
        "json": None,
        "public_json": None,
        "retry_after": None,
    }
    FetcherSession = _fetcher_session_class()
    try:
        with FetcherSession(
            impersonate="chrome",
            timeout=float(args.timeout),
            retries=0,
            proxy=args.proxy,
        ) as session:
            response = session.get(
                raw_url,
                timeout=float(args.timeout),
                retries=0,
                follow_redirects=True,
            )
    except Exception as exc:  # noqa: BLE001 - probe failure is evidence
        from .build_tools import redact_text

        probe["elapsed_ms"] = round((time.perf_counter() - started) * 1000, 1)
        probe["error"] = redact_text(f"{type(exc).__name__}: {exc}")[:400]
        return probe

    status = int(getattr(response, "status", 0) or 0)
    headers = getattr(response, "headers", {}) or {}
    body = getattr(response, "body", b"") or b""
    if isinstance(body, str):
        body = body.encode("utf-8", "replace")
    final_url = str(getattr(response, "url", raw_url) or raw_url)
    content_type = _header_value(headers, "content-type")
    probe.update(
        {
            "status": status,
            "final_url": redact_url(final_url),
            "content_type": content_type.split(";", 1)[0].strip().lower(),
            "bytes": len(body),
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }
    )
    retry_after = _header_value(headers, "retry-after")
    if retry_after:
        with contextlib.suppress(ValueError):
            probe["retry_after"] = max(0.0, float(retry_after))
    if _looks_like_challenge(body, headers):
        probe["result"] = "challenge"
        probe["access"] = "challenge"
        return probe
    if status == 429:
        probe["result"] = "rate_limited"
        probe["access"] = "rate_limited"
        return probe
    if status in {401, 403}:
        if status == 401 or _looks_like_login(body):
            probe["result"] = "auth_required"
            probe["access"] = "requires_auth"
        else:
            probe["result"] = "requires_headers_or_session"
            probe["access"] = "requires_headers_or_session"
        return probe
    if status == 0 or not (200 <= status < 300):
        probe["result"] = "http_error" if status else "transport_error"
        probe["access"] = "http_error"
        return probe
    if len(body) > args.max_bytes:
        probe["result"] = "too_large"
        probe["access"] = "too_large"
        return probe
    content_type_lower = content_type.casefold()
    stripped = body.lstrip()
    is_json_candidate = (
        "json" in content_type_lower
        or stripped.startswith((b"{", b"["))
    )
    if not is_json_candidate:
        if "html" in content_type_lower or stripped.startswith(b"<"):
            probe["result"] = "html_fallback"
            probe["access"] = "requires_auth" if _looks_like_login(body) else "public_html"
        else:
            probe["result"] = "not_json"
            probe["access"] = "public_non_json"
        return probe
    try:
        payload = json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        probe["result"] = "invalid_json"
        probe["access"] = "public_invalid_json"
        from .build_tools import redact_text

        probe["error"] = redact_text(str(exc))[:200]
        return probe
    analysis = analyze_json_payload(payload)
    hint = public_json_hint(analysis, raw_url)
    probe["result"] = "json"
    probe["access"] = "public"
    probe["json"] = {
        "top_level_type": analysis["top_level_type"],
        "top_level_keys": analysis["top_level_keys"],
        "top_level_length": analysis["top_level_length"],
        "list_paths": analysis["list_paths"],
        "product_objects": analysis["product_objects"],
        "pagination": analysis["pagination"],
    }
    probe["public_json"] = hint
    return probe


def _fetcher_session_class() -> Any:
    module = _require("scrapling.fetchers", "sources --probe")
    session_class = getattr(module, "FetcherSession", None)
    if session_class is None:
        raise RuntimeError("sources --probe requires scrapling.fetchers.FetcherSession")
    return session_class


def _recommendation(
    analysis: dict[str, Any],
    probes: list[dict[str, Any]],
    *,
    candidates: list[dict[str, Any]],
) -> dict[str, Any]:
    document = analysis["document"]
    signals = analysis["signals"]
    json_ld = signals["json_ld"]
    embedded = signals["embedded_json"]
    embedded_objects = [
        (item, obj)
        for item in embedded
        for obj in item.get("product_objects") or []
    ]
    embedded_product_lists = [
        (item, path)
        for item in embedded
        for path in item.get("list_paths") or []
        if path.get("product_like") and path.get("url_fields")
    ]
    existing_sources: list[str] = []
    if document["static_html_data"]:
        existing_sources.append("static_html")
    if json_ld["product_like"] or json_ld["list_like"]:
        existing_sources.append("json_ld")
    if embedded_objects or embedded_product_lists:
        existing_sources.append("embedded_json")

    usable_probes = [
        probe
        for probe in probes
        if probe.get("result") == "json"
        and isinstance(probe.get("public_json"), dict)
        and probe["public_json"].get("usable")
    ]
    if usable_probes:
        existing_sources.append("public_json")
        chosen = max(
            usable_probes,
            key=lambda probe: (
                probe["public_json"].get("pagination", {}).get("type") != "none"
            ),
        )
        hint = chosen["public_json"]
        pagination = hint.get("pagination") or {"type": "none"}
        reason = (
            "public_json_paginated"
            if pagination.get("type") != "none"
            else "public_json_single_page"
        )
        next_steps = [
            f"Use discovery source public_json with items_path={hint.get('items_path')!r}",
            f"Suggested pagination: {json.dumps(pagination, ensure_ascii=False)}",
        ]
        if hint.get("url_field"):
            next_steps.append(f"Use url_field={hint.get('url_field')!r}")
        elif hint.get("handle_fields"):
            next_steps.append(
                "No direct URL field; choose url_template using handle field "
                f"{hint['handle_fields'][0]!r} and record the URL pattern"
            )
        else:
            next_steps.append("No URL field found; define url_template or use browser")
        next_steps.append(
            "Verify items_path, url field/template, scope, market and pagination "
            "with a bounded rule before activation"
        )
        return {
            "action": "use_existing_source",
            "source": "public_json",
            "reason_codes": [reason],
            "existing_sources": sorted(set(existing_sources)),
            "summary": (
                f"Public GET JSON probe succeeded with items_path={hint.get('items_path')!r}."
            ),
            "next_steps": next_steps,
        }

    if embedded_objects:
        item, obj = embedded_objects[0]
        fields = obj.get("fields") or {}
        return {
            "action": "use_existing_source",
            "source": "embedded_json",
            "reason_codes": ["embedded_json_product_fields"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": (
                "Saved HTML embeds product JSON in a strict JSON script block; "
                "existing embedded_json field fallback can read it."
            ),
            "next_steps": [
                (
                    f"Use schema_version 1.7+ with embedded_json "
                    f"selector={item['selector']!r} index={item['index']} "
                    f"and path={obj['path']!r}"
                ),
                "Field path hints: " + json.dumps(fields, ensure_ascii=False),
                "This is field extraction; discovery still needs sitemap/listing links.",
            ],
        }
    if embedded_product_lists:
        item, list_path = embedded_product_lists[0]
        return {
            "action": "use_browser",
            "source": "browser",
            "reason_codes": ["embedded_json_list_discovery_unsupported"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": (
                "A product list is embedded in JSON, but discovery-side embedded_json "
                "is not supported by the runtime."
            ),
            "next_steps": [
                (
                    "Render the page with listing + browser engine, or evaluate a "
                    f"hybrid adapter (embedded selector {item['selector']!r}, "
                    f"list_path {list_path['path']!r})"
                ),
                "Product detail fields may still use embedded_json field fallback.",
            ],
        }
    if json_ld["product_like"]:
        return {
            "action": "use_existing_source",
            "source": "json_ld" if not document["static_html_data"] else "static_html",
            "reason_codes": ["json_ld_product_data"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": "Saved HTML contains Product JSON-LD.",
            "next_steps": [
                "Use schema_version 1.7+ json_ld field fallbacks for product fields",
                "Validate quote/currency binding and related-product blocks before activation",
            ],
        }
    if document["static_html_data"]:
        return {
            "action": "use_existing_source",
            "source": "static_html",
            "reason_codes": ["html_has_content"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": "Saved HTML already contains visible page content.",
            "next_steps": [
                "Use existing declarative listing/field extractors and probe.py inspect/attributes",
                "Do not switch to browser rendering unless selectors/fields remain incomplete",
            ],
        }

    probeable_candidates = [
        item for item in candidates if item["_public"].get("probeable")
    ]
    if probeable_candidates and not probes:
        urls = [item["_public"]["url"] for item in probeable_candidates[:3]]
        return {
            "action": "probe_needed",
            "source": "public_json",
            "reason_codes": ["public_json_candidates_unprobed"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": (
                f"Found {len(probeable_candidates)} public GET candidate(s); "
                "run with --probe before choosing a source."
            ),
            "next_steps": [
                "Re-run with --probe --max-probes 3 and the build --proxy",
                "Candidates: " + ", ".join(urls),
            ],
        }
    if probes:
        by_access = {probe.get("access") for probe in probes}
        if "requires_auth" in by_access:
            return {
                "action": "stop",
                "source": None,
                "reason_codes": ["access_boundary_auth_required"],
                "existing_sources": sorted(set(existing_sources)),
                "summary": (
                    "Probe hit login/401 protection; public sources must not bypass auth."
                ),
                "next_steps": ["Record the access boundary in build-notes.md and stop."],
            }
        if "challenge" in by_access:
            return {
                "action": "use_browser",
                "source": "browser",
                "reason_codes": ["challenge_requires_browser_or_stealth_path"],
                "existing_sources": sorted(set(existing_sources)),
                "summary": "Probe was challenged; follow bounded challenge handling.",
                "next_steps": [
                    "Use probe.py fetch --engine browser or the bounded stealth path per ADR 0022",
                    "Do not loop the same static probe; record requests and stop reason",
                ],
            }
        if "rate_limited" in by_access:
            return {
                "action": "stop",
                "source": None,
                "reason_codes": ["rate_limited"],
                "existing_sources": sorted(set(existing_sources)),
                "summary": "Probe received HTTP 429; do not retry immediately.",
                "next_steps": [
                    "Record Retry-After/requests in build-notes.md and stop or retry later within budget"
                ],
            }
        if "requires_headers_or_session" in by_access:
            return {
                "action": "use_adapter",
                "source": "hybrid_adapter",
                "reason_codes": ["endpoint_requires_headers_or_session"],
                "existing_sources": sorted(set(existing_sources)),
                "summary": (
                    "Public GET probe received 403; endpoint may need headers or "
                    "a session rather than a plain public GET."
                ),
                "next_steps": [
                    (
                        "Check whether the public page opens in browser; use "
                        "browser/adapter only within public scope"
                    ),
                    "Do not add Cookie/auth headers, replay private APIs or derive signatures",
                ],
            }

    if document["password_field"]:
        return {
            "action": "stop",
            "source": None,
            "reason_codes": ["access_boundary_login_form"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": "Saved page contains a password/login form; login is out of scope.",
            "next_steps": ["Record the access boundary in build-notes.md and stop."],
        }
    forms = signals.get("forms") or []
    if any(
        form.get("method") == "POST" or form.get("dynamic_fields") for form in forms
    ):
        return {
            "action": "use_adapter",
            "source": "hybrid_adapter",
            "reason_codes": ["session_form_or_dynamic_tokens"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": (
                "Only a POST/session form with dynamic fields was found; declarative "
                "sources do not support it."
            ),
            "next_steps": [
                (
                    "Evaluate form handling in browser or hybrid adapter; "
                    "do not put hidden/session tokens into declarative rules"
                )
            ],
        }
    if document.get("challenge_suspected"):
        return {
            "action": "use_browser",
            "source": "browser",
            "reason_codes": ["challenge_page"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": "Saved HTML looks like a challenge page.",
            "next_steps": [
                "Use a bounded browser/stealth path per ADR 0022 and record requests/stop reason"
            ],
        }
    if document["shell_suspected"]:
        return {
            "action": "use_browser",
            "source": "browser",
            "reason_codes": ["client_rendered_shell"],
            "existing_sources": sorted(set(existing_sources)),
            "summary": "The page looks like a client-rendered shell with no usable public data.",
            "next_steps": [
                "Run probe.py fetch --engine browser --wait-selector <selector> to inspect rendered DOM",
                "If rendered DOM is still empty, record a gap and stop",
            ],
        }
    return {
        "action": "stop",
        "source": None,
        "reason_codes": ["no_usable_public_data"],
        "existing_sources": sorted(set(existing_sources)),
        "summary": "No usable public data or supported source was found in the saved page.",
        "next_steps": ["Record the gap and stop; do not guess endpoints or add bypasses."],
    }


def _publicize(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: _publicize(item)
            for key, item in value.items()
            if not str(key).startswith("_")
        }
    if isinstance(value, list):
        return [_publicize(item) for item in value]
    return value


def cmd_sources(args: argparse.Namespace) -> int:
    from .build_tools import _print_json, _write_bytes, redact_text

    path = Path(args.html).expanduser()
    if not path.is_file():
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": f"HTML file not found: {path}",
            }
        )
        return 2
    if not 0 <= args.max_probes <= MAX_PROBES:
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": f"--max-probes must be between 0 and {MAX_PROBES}",
            }
        )
        return 2
    if args.timeout <= 0:
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": "--timeout must be positive",
            }
        )
        return 2
    if args.max_bytes <= 0:
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": "--max-bytes must be positive",
            }
        )
        return 2
    try:
        stat = path.stat()
    except OSError as exc:
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": f"cannot stat {path}: {exc}",
            }
        )
        return 2
    if stat.st_size > MAX_HTML_BYTES:
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": f"HTML exceeds {MAX_HTML_BYTES} bytes: {stat.st_size}",
            }
        )
        return 2
    body = path.read_bytes()
    if not body:
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": f"HTML file is empty: {path}",
            }
        )
        return 2
    page_url = str(args.url or "").strip()
    if page_url and not _is_http_url(page_url):
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": f"--url must be http(s): {page_url}",
            }
        )
        return 2
    sidecar_source = False
    if not page_url:
        sidecar = path.with_suffix(".url")
        if sidecar.is_file():
            with contextlib.suppress(OSError):
                for line in sidecar.read_text(encoding="utf-8").splitlines():
                    candidate_url = line.strip()
                    if _is_http_url(candidate_url):
                        page_url = candidate_url
                        sidecar_source = True
                        break
    # canonical/og:url are applied inside analyze_html when page_url is empty.
    try:
        analysis = analyze_html(body, page_url=page_url, html_path=str(path))
    except Exception as exc:  # noqa: BLE001 - user-facing parse error
        _print_json(
            {
                "ok": False,
                "command": "sources",
                "error": redact_text(f"{type(exc).__name__}: {exc}")[:400],
            }
        )
        return 2
    if sidecar_source and not args.url:
        analysis["page_url_source"] = "sidecar"
    resolved_page_url = analysis["page_url"] or ""
    candidates = analysis["candidates"]

    seen_explicit = {(item["method"], item["url"]) for item in candidates}
    for raw_url in args.candidate_url or []:
        if not _is_http_url(raw_url):
            _print_json(
                {
                    "ok": False,
                    "command": "sources",
                    "error": f"--candidate-url must be an absolute http(s) URL: {raw_url}",
                }
            )
            return 2
        _add_candidate(
            candidates,
            seen_explicit,
            method="GET",
            raw_url=raw_url,
            source="explicit",
            page_url=resolved_page_url,
        )

    for candidate in candidates:
        candidate["_public"] = _candidate_public(candidate, resolved_page_url)

    probes: list[dict[str, Any]] = []
    probe_error = ""
    performed = 0
    skipped_limit = 0
    eligible = sum(1 for candidate in candidates if candidate["_public"]["probeable"])
    if args.probe:
        to_probe: list[dict[str, Any]] = []
        for candidate in candidates:
            if not candidate["_public"]["probeable"]:
                candidate["_public"]["probe_status"] = "skipped_not_probeable"
                continue
            if performed + len(to_probe) >= args.max_probes:
                skipped_limit += 1
                candidate["_public"]["probe_status"] = "skipped_limit"
                continue
            to_probe.append(candidate)
        for candidate in to_probe:
            try:
                probe = _probe_response(candidate, args)
            except Exception as exc:  # noqa: BLE001 - dependency/session error
                probe_error = redact_text(f"{type(exc).__name__}: {exc}")[:400]
                _print_json(
                    {
                        "ok": False,
                        "command": "sources",
                        "error": probe_error,
                    }
                )
                return 2
            performed += 1
            candidate["_public"]["probe_status"] = "done"
            probes.append(probe)
    else:
        for candidate in candidates:
            candidate["_public"]["probe_status"] = (
                "not_requested"
                if candidate["_public"]["probeable"]
                else "skipped_not_probeable"
            )

    recommendation = _recommendation(
        analysis,
        probes,
        candidates=candidates,
    )
    report: dict[str, Any] = {
        "ok": True,
        "command": "sources",
        "html": str(path),
        "page_url": resolved_page_url or None,
        "page_url_source": analysis.get("page_url_source"),
        "title": analysis["title"],
        "document": analysis["document"],
        "signals": analysis["signals"],
        "candidates": [_publicize(item["_public"]) for item in candidates],
        "probe_budget": {
            "requested": bool(args.probe),
            "max_probes": args.max_probes,
            "eligible": eligible,
            "performed": performed,
            "skipped_limit": skipped_limit,
        },
        "probes": [_publicize(probe) for probe in probes],
        "recommendation": recommendation,
        "warnings": analysis["warnings"],
    }
    if args.out:
        try:
            out = _output_path(args.out)
            _write_bytes(
                out,
                json.dumps(report, ensure_ascii=False, indent=2).encode("utf-8"),
            )
            report["out"] = str(out)
        except (OSError, ValueError) as exc:
            _print_json(
                {
                    "ok": False,
                    "command": "sources",
                    "error": f"cannot write {args.out}: {exc}",
                }
            )
            return 2
    _print_json(report)
    return 0


def _output_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path


def add_sources_parser(subparsers: Any) -> None:
    sources = subparsers.add_parser(
        "sources",
        help=(
            "inspect saved HTML for JSON-LD, embedded JSON, endpoint and form "
            "candidates with an optional bounded public GET probe"
        ),
    )
    sources.add_argument("--html", required=True, help="saved HTML file")
    sources.add_argument(
        "--url",
        default="",
        help="page URL; defaults to <slug>.url sidecar, canonical or og:url",
    )
    sources.add_argument(
        "--probe",
        action="store_true",
        help=(
            "perform at most --max-probes read-only public GET checks on eligible "
            "candidates; no cookies, custom headers, POST or GraphQL"
        ),
    )
    sources.add_argument(
        "--candidate-url",
        action="append",
        default=[],
        help="explicit public GET URL to include as candidate; repeatable",
    )
    sources.add_argument(
        "--max-probes",
        type=int,
        default=DEFAULT_MAX_PROBES,
        help=f"probe request cap (0-{MAX_PROBES}, default {DEFAULT_MAX_PROBES})",
    )
    sources.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_PROBE_TIMEOUT,
        help=f"per-probe timeout seconds (default {DEFAULT_PROBE_TIMEOUT:g})",
    )
    sources.add_argument(
        "--max-bytes",
        type=int,
        default=DEFAULT_MAX_BYTES,
        help=f"probe response byte cap (default {DEFAULT_MAX_BYTES})",
    )
    sources.add_argument("--proxy", default=None, help="egress proxy URL for probes")
    sources.add_argument(
        "--out",
        default=None,
        help="optional path to write the JSON report (stdout still prints it)",
    )
    sources.set_defaults(handler=cmd_sources)
