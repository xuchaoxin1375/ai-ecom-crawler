"""Original-page preview: bounded fetch, frame-policy check and HTML sanitizer.

The workbench needs to show a source page next to the captured fields.  A
plain iframe cannot reuse the task proxy and many stores refuse to be framed,
so this module fetches one HTML page through the selected egress, checks the
site's framing headers, and returns a sanitized document that the UI can render
in a sandboxed iframe.
"""

from __future__ import annotations

import gzip
import hashlib
import html
import json
import logging
import re
import zlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx2
from lxml import etree
from lxml import html as lxml_html

from .image_proxy import (
    ImageProxyConfigError,
    ProxyAttempt,
    validate_proxy_url,
)
from .net_guard import PublicUrlError, validate_public_http_url
from .runtime.archive import archive_host, archive_url_key

MAX_PAGE_URL_LENGTH = 2048
MAX_PAGE_BYTES = 4 * 1024 * 1024
MAX_ARCHIVE_BYTES = 4 * 1024 * 1024
PAGE_TIMEOUT_SECONDS = 20.0
PAGE_CONNECT_TIMEOUT_SECONDS = 10.0
MAX_PAGE_REDIRECTS = 3
PAGE_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36 ecom-crawler-page-preview"
)
HTML_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_REDIRECT_LIMIT_MESSAGE = "网页重定向次数过多"
_SAFE_URL_PREFIXES = ("javascript:", "vbscript:", "data:text/html", "data:application/xhtml")
_REMOVED_TAGS = ("script", "base")
_REPLACED_TAGS = {"iframe", "frame", "frameset", "object", "embed", "applet"}
_REMOVED_ATTRIBUTES = {"srcdoc", "formaction", "autofocus"}

logger = logging.getLogger(__name__)


class PagePreviewError(RuntimeError):
    """The source page could not be fetched or prepared for preview."""

    def __init__(self, message: str, *, attempts: list[str] | None = None) -> None:
        super().__init__(message)
        self.attempts = attempts or []


class PagePreviewUrlError(PagePreviewError):
    """The target URL is not an allowed public HTTP(S) page URL."""


class PagePreviewTypeError(PagePreviewError):
    """The target responded with a document that is not HTML."""


class PagePreviewTooLargeError(PagePreviewError):
    """The page or archived snapshot exceeds the preview size limit."""


@dataclass(frozen=True)
class PageFetch:
    """One successful HTML response from the original site."""

    status: int
    final_url: str
    headers: Mapping[str, str]
    body: bytes
    content_type: str


@dataclass(frozen=True)
class ArchivedPage:
    """One archived HTML snapshot for the requested URL."""

    body: bytes
    final_url: str
    status: int
    content_type: str
    fetched_at: str
    task_id: str | None
    path: str
    sha256: str | None = None


def validate_page_url(value: str) -> str:
    try:
        return validate_public_http_url(
            value,
            subject="网页 URL",
            max_length=MAX_PAGE_URL_LENGTH,
        )
    except PublicUrlError as exc:
        raise PagePreviewUrlError(str(exc)) from exc


def _is_html(content_type: str, body: bytes) -> bool:
    normalized = (content_type or "").split(";")[0].strip().lower()
    if normalized in HTML_CONTENT_TYPES:
        return True
    if normalized and normalized != "text/plain":
        return False
    head = body[:2048].lstrip().lower()
    return (
        head.startswith(b"<!doctype html")
        or b"<html" in head
        or b"<body" in head
    )


def fetch_page(
    url: str,
    *,
    proxy: str | None,
    timeout: float = PAGE_TIMEOUT_SECONDS,
    max_bytes: int = MAX_PAGE_BYTES,
) -> PageFetch:
    """Fetch one HTML page with redirect, size and content-type guards."""

    current = validate_page_url(url)
    if proxy:
        proxy = validate_proxy_url(proxy)
    request_timeout = httpx2.Timeout(
        timeout,
        connect=min(timeout, PAGE_CONNECT_TIMEOUT_SECONDS),
    )
    headers = {
        "User-Agent": PAGE_USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
    }
    # trust_env=False keeps a direct attempt genuinely direct and prevents a
    # shell HTTP(S)_PROXY from silently changing the selected egress.
    with httpx2.Client(
        proxy=proxy,
        timeout=request_timeout,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        for redirect in range(MAX_PAGE_REDIRECTS + 1):
            with client.stream("GET", current, headers=headers) as response:
                if response.status_code in _REDIRECT_STATUSES:
                    location = response.headers.get("location")
                    if not location:
                        raise PagePreviewError("网页重定向缺少目标地址")
                    if redirect >= MAX_PAGE_REDIRECTS:
                        raise PagePreviewError(_REDIRECT_LIMIT_MESSAGE)
                    current = validate_page_url(urljoin(current, location))
                    continue
                content_type = (
                    (response.headers.get("content-type") or "")
                    .split(";")[0]
                    .strip()
                    .lower()
                )
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > max_bytes:
                    raise PagePreviewTooLargeError("网页超过预览大小上限")
                content = bytearray()
                for chunk in response.iter_bytes():
                    content.extend(chunk)
                    if len(content) > max_bytes:
                        raise PagePreviewTooLargeError("网页超过预览大小上限")
                body = bytes(content)
                if not body:
                    raise PagePreviewError(
                        f"原站返回 HTTP {response.status_code} 且没有内容"
                    )
                if not _is_html(content_type, body):
                    raise PagePreviewTypeError(
                        "目标不是网页（Content-Type: "
                        f"{content_type or '未知'}）"
                    )
                return PageFetch(
                    status=response.status_code,
                    final_url=current,
                    headers=response.headers,
                    body=body,
                    content_type=content_type,
                )
    raise PagePreviewError(_REDIRECT_LIMIT_MESSAGE)


def fetch_page_with_attempts(
    url: str,
    attempts: list[ProxyAttempt],
    *,
    timeout: float = PAGE_TIMEOUT_SECONDS,
    max_bytes: int = MAX_PAGE_BYTES,
) -> tuple[PageFetch, ProxyAttempt]:
    """Try the selected routes in order and return the first usable page."""

    validate_page_url(url)
    errors: list[str] = []
    for attempt in attempts:
        try:
            return (
                fetch_page(
                    url,
                    proxy=attempt.proxy,
                    timeout=timeout,
                    max_bytes=max_bytes,
                ),
                attempt,
            )
        except (
            PagePreviewUrlError,
            PagePreviewTypeError,
            PagePreviewTooLargeError,
        ):
            # The target itself is invalid or unsupported; another egress
            # would repeat the same rejected request.
            raise
        except (
            ImageProxyConfigError,
            PagePreviewError,
            httpx2.HTTPError,
            OSError,
        ) as exc:
            marker = attempt.source if attempt.proxy is None else f"{attempt.source} proxy"
            errors.append(f"{marker}: {exc}")
            logger.info(
                "page preview attempt failed: route=%s proxy_host=%s host=%s error=%s",
                attempt.source,
                (urlsplit(attempt.proxy).hostname if attempt.proxy else None)
                or "direct",
                urlsplit(url).hostname or "unknown",
                exc,
            )
    raise PagePreviewError(
        "原网页抓取失败，请检查预览代理设置",
        attempts=errors,
    )


def _header_values(headers: Mapping[str, str], name: str) -> list[str]:
    get_list = getattr(headers, "get_list", None)
    if callable(get_list):
        return [str(item) for item in get_list(name)]
    value = headers.get(name)
    if value is None:
        # Plain dicts in tests and simple mappings may preserve header case.
        for key, candidate in headers.items():
            if str(key).lower() == name.lower() and candidate:
                return [str(candidate)]
        return []
    return [str(value)] if value else []


def _origin_parts(value: str) -> tuple[str, str, int] | None:
    parsed = urlsplit(value)
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"} or not parsed.hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None
    return scheme, parsed.hostname.lower(), port or (443 if scheme == "https" else 80)


def _valid_port(text: str) -> int | None:
    if text == "*":
        return -1
    if not text.isdigit():
        return None
    value = int(text)
    return value if 1 <= value <= 65535 else None


def _source_allows(source: str, origin: tuple[str, str, int], page_origin: tuple[str, str, int] | None) -> bool:
    scheme, host, port = origin
    text = source.strip()
    if not text:
        return False
    lowered = text.lower()
    if text == "*":
        return True
    if lowered == "'none'":
        return False
    if lowered == "'self'":
        return page_origin == origin
    if lowered.startswith("'"):
        return False
    if text.endswith(":") and text[:-1].lower() in {"http", "https"}:
        return text[:-1].lower() == scheme
    if "://" in text:
        source_scheme, text = text.split("://", 1)
        if source_scheme.lower() != scheme:
            return False
    for separator in ("/", "?", "#"):
        text = text.split(separator, 1)[0]
    if not text:
        return False
    source_port: int | None = None
    if text.startswith("["):
        end = text.find("]")
        if end == -1:
            return False
        source_host = text[1:end]
        rest = text[end + 1 :]
        if rest:
            if not rest.startswith(":"):
                return False
            source_port = _valid_port(rest[1:])
            if source_port is None:
                return False
    elif ":" in text:
        source_host, port_text = text.rsplit(":", 1)
        source_port = _valid_port(port_text)
        if source_port is None:
            return False
    else:
        source_host = text
    source_host = source_host.lower().strip("[]").rstrip(".")
    if source_host == "*":
        host_matches = True
    elif source_host.startswith("*."):
        suffix = source_host[2:]
        host_matches = host.endswith("." + suffix)
    else:
        host_matches = host == source_host
    if not host_matches:
        return False
    if source_port is None:
        default_port = 443 if scheme == "https" else 80
        return port == default_port
    if source_port == -1:
        return True
    return source_port == port


def _frame_ancestors_allow(
    sources: list[str],
    *,
    frame_origin: tuple[str, str, int],
    page_origin: tuple[str, str, int] | None,
) -> bool:
    if not sources:
        return False
    if len(sources) == 1 and sources[0].strip().lower() == "'none'":
        return False
    for source in sources:
        if source.strip().lower() == "'none'":
            continue
        if _source_allows(source, frame_origin, page_origin):
            return True
    return False


def frame_block_reason(
    headers: Mapping[str, str],
    *,
    frame_origin: str,
    page_url: str,
) -> str | None:
    """Return why the page cannot be framed, or None when framing is allowed."""

    for value in _header_values(headers, "x-frame-options"):
        for token in value.split(","):
            lowered = token.strip().lower()
            if lowered in {"deny", "sameorigin"} or lowered.startswith("allow-from"):
                return "x-frame-options"
    policies = [
        part
        for value in _header_values(headers, "content-security-policy")
        for part in value.split(",")
        if part.strip()
    ]
    if policies:
        origin = _origin_parts(frame_origin)
        page = _origin_parts(page_url)
        if origin is None:
            return "csp-frame-ancestors"
        for policy in policies:
            for directive in policy.split(";"):
                tokens = directive.strip().split()
                if not tokens or tokens[0].lower() != "frame-ancestors":
                    continue
                if not _frame_ancestors_allow(
                    tokens[1:],
                    frame_origin=origin,
                    page_origin=page,
                ):
                    return "csp-frame-ancestors"
    return None


def _safe_url(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    compact = re.sub(r"[\x00-\x20]+", "", text).lower()
    return not compact.startswith(_SAFE_URL_PREFIXES)


def _contains_script_expression(value: str) -> bool:
    lowered = value.lower()
    return "expression(" in lowered or "javascript:" in lowered or "vbscript:" in lowered


def sanitize_page_html(body: bytes, *, base_url: str) -> tuple[str, str | None]:
    """Strip active content and return (serialized HTML, page title)."""

    try:
        document = lxml_html.document_fromstring(body)
    except (etree.ParserError, ValueError):
        return _plain_text_fallback(body, base_url), None

    title_text = document.findtext(".//title")
    title = re.sub(r"\s+", " ", title_text or "").strip()[:200] or None

    etree.strip_elements(document, *_REMOVED_TAGS, with_tail=False)
    for element in list(document.iter()):
        if not isinstance(element.tag, str):
            continue
        tag = element.tag.lower()
        if tag in _REPLACED_TAGS:
            # A malformed page can nest the rest of the document under an
            # unclosed void tag such as <embed>. Keep the children and tail,
            # but replace the active wrapper and drop its loading attributes.
            element.tag = "span"
            element.attrib.clear()
            continue
        if tag == "meta":
            http_equiv = str(element.get("http-equiv") or "").strip().lower()
            charset = element.get("charset") is not None
            content_type_meta = (
                http_equiv == "content-type"
                and "charset" in str(element.get("content") or "").lower()
            )
            if http_equiv == "refresh" or http_equiv == "content-security-policy" or charset or content_type_meta:
                element.drop_tree()
                continue
        if tag == "link":
            rel = str(element.get("rel") or "").strip().lower()
            if rel in {"import", "import stylesheet"}:
                element.drop_tree()
                continue
        for attribute, value in list(element.attrib.items()):
            lowered = attribute.lower()
            if lowered.startswith("on"):
                del element.attrib[attribute]
                continue
            if lowered in _REMOVED_ATTRIBUTES:
                del element.attrib[attribute]
                continue
            if lowered in {"href", "src", "xlink:href", "action", "background"}:
                if not _safe_url(value):
                    del element.attrib[attribute]
                continue
            if lowered == "style" and _contains_script_expression(value):
                del element.attrib[attribute]

    head = document.find("head")
    if head is None:
        head = etree.Element("head")
        document.insert(0, head)
    for existing in list(head):
        if isinstance(existing.tag, str) and existing.tag.lower() == "base":
            head.remove(existing)
    charset_meta = etree.Element("meta", charset="utf-8")
    referrer_meta = etree.Element(
        "meta",
        name="referrer",
        content="no-referrer",
    )
    base = etree.Element("base", href=base_url)
    head.insert(0, base)
    head.insert(0, referrer_meta)
    head.insert(0, charset_meta)

    serialized = etree.tostring(
        document,
        encoding="unicode",
        method="html",
        doctype="<!DOCTYPE html>",
    )
    if len(serialized.encode("utf-8")) > MAX_PAGE_BYTES:
        raise PagePreviewTooLargeError("清洗后的网页超过预览大小上限")
    return serialized, title


def _plain_text_fallback(body: bytes, base_url: str) -> str:
    text = body.decode("utf-8", errors="replace")
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"referrer\" content=\"no-referrer\">"
        f"<base href=\"{html.escape(base_url, quote=True)}\"></head>"
        f"<body><pre>{html.escape(text)}</pre></body></html>"
    )


def archive_paths(root: str | Path, url: str) -> tuple[Path, Path]:
    directory = Path(root) / archive_host(url)
    key = archive_url_key(url)
    return directory / f"{key}.html.gz", directory / f"{key}.json"


def read_archive_meta(root: str | Path, url: str) -> dict[str, Any] | None:
    """Read snapshot metadata without decompressing the body."""

    body_path, meta_path = archive_paths(root, url)
    if not body_path.is_file() or not meta_path.is_file():
        return None
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    if not isinstance(meta, dict):
        return None
    content_type = str(meta.get("content_type") or "").split(";")[0].strip().lower()
    if content_type and content_type not in HTML_CONTENT_TYPES | {"text/plain"}:
        return None
    return meta


def load_archived_page(
    root: str | Path, url: str, *, expected_task_id: str | None = None,
) -> ArchivedPage | None:
    """Load one HTML snapshot, returning None for a missing or broken entry."""

    meta = read_archive_meta(root, url)
    if meta is None:
        return None
    recorded_digest = meta.get("sha256")
    if expected_task_id is not None and (
        meta.get("task_id") != expected_task_id
        or not isinstance(meta.get("url"), str)
        or archive_url_key(meta["url"]) != archive_url_key(url)
        or not recorded_digest
    ):
        return None
    body_path, _ = archive_paths(root, url)
    try:
        with gzip.open(body_path, "rb") as handle:
            body = handle.read(MAX_ARCHIVE_BYTES + 1)
    except (OSError, EOFError, zlib.error):
        return None
    if len(body) > MAX_ARCHIVE_BYTES:
        raise PagePreviewTooLargeError("存档网页超过预览大小上限")
    if not body:
        return None
    digest = recorded_digest if recorded_digest and hashlib.sha256(body).hexdigest() == recorded_digest else None
    if expected_task_id is not None and digest is None:
        return None
    content_type = str(meta.get("content_type") or "")
    if not _is_html(content_type, body):
        return None
    return ArchivedPage(
        body=body,
        final_url=str(meta.get("final_url") or url),
        status=int(meta.get("status") or 0),
        content_type=content_type,
        fetched_at=str(meta.get("fetched_at") or ""),
        task_id=str(meta["task_id"]) if meta.get("task_id") else None,
        path=str(body_path),
        sha256=digest,
    )


def resolve_archive_root(task: Any, out_root: str | Path) -> Path:
    """Return the archive root for one task, falling back to the service root."""

    payload = getattr(task, "input", None)
    if isinstance(payload, Mapping):
        archive = payload.get("archive")
        if isinstance(archive, Mapping) and archive.get("root"):
            return Path(str(archive["root"]))
    return Path(out_root) / "archive"


def archive_payload(meta: dict[str, Any] | None) -> dict[str, Any] | None:
    if not meta:
        return None
    return {
        "fetched_at": meta.get("fetched_at"),
        "status": int(meta.get("status") or 0),
        "task_id": meta.get("task_id"),
        "sha256": meta.get("sha256"),
    }


def preview_timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
