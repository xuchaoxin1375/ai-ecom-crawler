"""Static sample fetching, scope checks and preview sanitisation.

The manual collector reuses the existing runtime fetch engines (Scrapling's
``FetcherSession`` for ``static`` and ``BrowserFetcher`` for ``browser``)
instead of introducing a second network stack.  This module only adds the
manual-specific boundaries: task-site scope checks, challenge/login detection,
size/type limits and a stricter preview sanitiser for the ``srcDoc`` iframe.
"""

from __future__ import annotations

import hashlib
import html
import json
import logging
import os
import re
import shutil
import tempfile
import uuid
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit

from lxml import etree
from lxml import html as lxml_html
from scrapling.fetchers import FetcherSession

from ecom_crawler.executor.errors import PlanError
from ecom_crawler.executor.extract import HtmlPage, ScopedHtmlPage
from ecom_crawler.executor.normalize import clean_text, first_srcset_url
from ecom_crawler.executor.selector import parse_selector, select_elements
from ecom_crawler.net_guard import PublicUrlError, validate_public_http_url
from ecom_crawler.runtime.browser import (
    CHALLENGE_TITLE_MARKERS,
    BrowserConfig,
    BrowserFetcher,
    is_challenge_title,
)
from ecom_crawler.runtime.fetcher import DomainLimiter, ScraplingFetcher
from ecom_crawler.runtime.models import FetchResult

MAX_SAMPLE_URL_LENGTH = 2048
MAX_SAMPLE_BYTES = 4 * 1024 * 1024
SAMPLE_TIMEOUT_SECONDS = 20.0
PREVIEW_VIEWPORT_WIDTH = 1280
MAX_SAMPLES_PER_DRAFT = 5
MAX_SELECTOR_ROWS = 10
MAX_SAMPLE_VALUE_CHARS = 1000
MAX_INLINE_STYLESHEETS = 3
MAX_STYLESHEET_BYTES = 512 * 1024
MAX_STYLESHEET_TOTAL_BYTES = 1024 * 1024
STYLESHEET_TIMEOUT_SECONDS = 10.0
SAMPLE_ENGINES = frozenset({"static", "browser"})
HTML_CONTENT_TYPES = {"text/html", "application/xhtml+xml"}
logger = logging.getLogger(__name__)

_REMOVED_TAGS = (
    "script",
    "base",
    "iframe",
    "frame",
    "frameset",
    "object",
    "embed",
    "applet",
)
_REMOVED_ATTRIBUTES = {
    "srcdoc",
    "formaction",
    "autofocus",
    "action",
    "method",
    "enctype",
    "target",
    "ping",
    "form",
    "novalidate",
}
_URL_ATTRIBUTES = {"href", "src", "xlink:href", "background", "poster"}
_UNSAFE_URL_PREFIXES = (
    "javascript:",
    "vbscript:",
    "file:",
)
_SAFE_DATA_IMAGE_PREFIXES = (
    "data:image/png",
    "data:image/jpeg",
    "data:image/jpg",
    "data:image/gif",
    "data:image/webp",
    "data:image/avif",
)
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.DOTALL | re.IGNORECASE)
_PASSWORD_INPUT_RE = re.compile(
    rb"<input\b[^>]*\btype\s*=\s*[\"']?password\b", re.IGNORECASE
)
_LOGIN_TITLE_MARKERS = (
    "login",
    "log in",
    "sign in",
    "signin",
    "登录",
    "登入",
    "connexion",
    "anmelden",
    "iniciar sesión",
)
_STYLE_IMPORT_RE = re.compile(r"@import\b[^;]*;?", re.IGNORECASE)
_STYLE_FONT_FACE_RE = re.compile(r"@font-face\s*\{[^}]*\}", re.IGNORECASE | re.DOTALL)
_PREVIEW_BASE_STYLE = (
    "html{background:#fff;}"
    "body{margin:12px;font-family:system-ui,-apple-system,'Segoe UI',sans-serif;"
    "font-size:14px;line-height:1.5;color:#1f2933;}"
    "img{max-width:100%;height:auto;}"
    "table{border-collapse:collapse;}"
    "th,td{padding:4px 8px;border:1px solid #d9dee3;}"
)


class SampleError(RuntimeError):
    """Structured sample failure surfaced through the API error envelope."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = int(status_code)
        self.details = dict(details or {})


class SelectorValidationError(ValueError):
    """An invalid selector-check input that maps to a 422 validation issue."""

    def __init__(self, path: str, message: str) -> None:
        self.path = path
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class TaskScope:
    """Task-site host scope for sample URLs (subdomains of the site key)."""

    entry_url: str
    allowed_bases: tuple[str, ...]

    def contains_host(self, hostname: str) -> bool:
        host = _normalize_host(hostname)
        if not host:
            return False
        for base in self.allowed_bases:
            if host == base or host.endswith("." + base):
                return True
        return False


def _normalize_host(value: Any) -> str:
    text = str(value or "").strip()
    if "://" in text:
        try:
            text = str(urlsplit(text).hostname or "")
        except ValueError:
            return ""
    return text.strip("[]").rstrip(".").lower()


def scope_from_target(
    *,
    entry_url: str,
    domain: str | None,
    site_key: str | None,
) -> TaskScope:
    bases: set[str] = set()
    for candidate in (domain, site_key):
        host = _normalize_host(candidate)
        if host:
            bases.add(host)
    try:
        entry_host = _normalize_host(urlsplit(str(entry_url or "")).hostname)
    except ValueError:
        entry_host = ""
    if entry_host:
        bases.add(entry_host)
    return TaskScope(entry_url=str(entry_url or ""), allowed_bases=tuple(sorted(bases)))


def validate_sample_url(value: str, scope: TaskScope) -> str:
    """Validate one requested/final sample URL against task scope and SSRF guards."""
    text = str(value or "").strip()
    if not text:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 不能为空",
            status_code=422,
            details={"reason": "missing_url"},
        )
    if len(text) > MAX_SAMPLE_URL_LENGTH:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 过长",
            status_code=422,
            details={"reason": "url_too_long"},
        )
    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 格式无效",
            status_code=422,
            details={"reason": "invalid_url"},
        ) from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 只支持 http 或 https",
            status_code=422,
            details={"reason": "unsupported_scheme"},
        )
    if parsed.username or parsed.password:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 不能包含账号或密码",
            status_code=422,
            details={"reason": "credentials_not_allowed"},
        )
    if not parsed.hostname:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 缺少主机名",
            status_code=422,
            details={"reason": "missing_host"},
        )
    try:
        port = parsed.port
    except ValueError as exc:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 端口无效",
            status_code=422,
            details={"reason": "invalid_port"},
        ) from exc
    if port is not None and not 1 <= port <= 65535:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 端口无效",
            status_code=422,
            details={"reason": "invalid_port"},
        )
    host = _normalize_host(parsed.hostname)
    if not scope.contains_host(host):
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            "样本 URL 不在任务站点范围内",
            status_code=422,
            details={"reason": "host_out_of_scope", "host": host},
        )
    try:
        validate_public_http_url(
            text,
            subject="样本 URL",
            max_length=MAX_SAMPLE_URL_LENGTH,
        )
    except PublicUrlError as exc:
        raise SampleError(
            "SAMPLE_SCOPE_DENIED",
            str(exc),
            status_code=422,
            details={"reason": "non_public_address", "host": host},
        ) from exc
    return text


def fetch_sample_page(
    url: str,
    *,
    engine: str,
    proxy: str | None = None,
    limiter: DomainLimiter | None = None,
    delay_ms: int = 0,
    timeout_seconds: float = SAMPLE_TIMEOUT_SECONDS,
    store: Any | None = None,
    out_root: Any | None = None,
) -> FetchResult:
    """Fetch one sample page through the existing runtime engine.

    Transport exceptions are converted to structured ``SampleError`` without
    echoing exception text, headers or credentials.
    """
    normalized_engine = str(engine or "static").strip().lower()
    timeout = max(float(timeout_seconds), 0.1)
    if normalized_engine == "static":
        manager = None
        fetcher = None
        try:
            manager = FetcherSession(
                impersonate="chrome",
                timeout=timeout,
                retries=1,
                proxy=proxy,
            )
            session = manager.__enter__()
            fetcher = ScraplingFetcher(
                session,
                limiter=limiter,
                timeout_ms=int(timeout * 1000),
                max_attempts=1,
                backoff_ms=0,
                delay_ms=max(0, int(delay_ms)),
                session_manager=manager,
                proxy=proxy,
            )
            return fetcher.get(url, item_type="manual_sample")
        except SampleError:
            raise
        except Exception as exc:
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "样本抓取失败",
                status_code=502,
                details={"reason": "fetch_client_error", "engine": "static"},
            ) from exc
        finally:
            if fetcher is not None:
                try:
                    fetcher.close()
                except Exception:
                    logger.debug("manual sample fetcher close failed", exc_info=True)
            elif manager is not None:
                try:
                    manager.__exit__(None, None, None)
                except Exception:
                    logger.debug("manual sample session close failed", exc_info=True)
    if normalized_engine == "browser":
        if store is None:
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "浏览器样本抓取不可用",
                status_code=502,
                details={"reason": "browser_unavailable", "engine": "browser"},
            )
        config = BrowserConfig.from_fetch(
            {
                "timeout_ms": int(timeout * 1000),
                "browser": {"timeout_ms": int(timeout * 1000)},
            }
        )
        if proxy:
            config = replace(
                config,
                launch=replace(config.launch, proxy=proxy),
            )
        task_id = f"manual-sample-{uuid.uuid4().hex[:16]}"
        temporary_root: tempfile.TemporaryDirectory[str] | None = None
        root = Path(out_root) if out_root is not None else None
        if root is None:
            temporary_root = tempfile.TemporaryDirectory(prefix="manual-sample-browser-")
            root = Path(temporary_root.name)
        fetcher = BrowserFetcher(
            store,
            task_id=task_id,
            out_root=root,
            config=config,
            limiter=limiter,
            max_attempts=1,
            backoff_ms=0,
        )
        try:
            return fetcher.get(url, item_type="manual_sample")
        except SampleError:
            raise
        except Exception as exc:
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "样本抓取失败",
                status_code=502,
                details={"reason": "browser_error", "engine": "browser"},
            ) from exc
        finally:
            try:
                fetcher.close()
            except Exception:
                logger.debug("manual sample browser close failed", exc_info=True)
            if temporary_root is not None:
                temporary_root.cleanup()
            else:
                shutil.rmtree(root / task_id, ignore_errors=True)
    raise SampleError(
        "SAMPLE_UNSUPPORTED_ENGINE",
        "不支持的样本抓取引擎",
        status_code=422,
        details={"reason": "unsupported_engine", "engine": normalized_engine},
    )


def extract_title(body: bytes) -> str:
    text = body.decode("utf-8", errors="replace")
    match = _TITLE_RE.search(text)
    if not match:
        return ""
    title = re.sub(r"<[^>]+>", " ", match.group(1))
    return re.sub(r"\s+", " ", html.unescape(title)).strip()[:200]


def is_html_response(content_type: str, body: bytes) -> bool:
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


def challenge_suspected(result: FetchResult) -> bool:
    meta = result.meta if isinstance(result.meta, dict) else {}
    if meta.get("challenge_suspected"):
        return True
    title = extract_title(result.body)
    if is_challenge_title(title):
        return True
    if int(result.status or 0) in {403, 429, 503}:
        head = result.body[:200_000].lower()
        if any(
            token
            in head
            for token in (
                b"challenge-platform",
                b"cf-chl",
                b"__cf_chl",
                b"cf-mitigated",
                b"px-captcha",
                b"press &amp; hold",
                b"press & hold",
            )
        ):
            return True
        for marker in CHALLENGE_TITLE_MARKERS:
            if marker.encode("utf-8") in head:
                return True
    return False


def login_suspected(result: FetchResult) -> bool:
    if not _PASSWORD_INPUT_RE.search(result.body[:400_000]):
        return False
    title = extract_title(result.body).lower()
    if int(result.status or 0) in {401, 403}:
        return True
    return any(marker in title for marker in _LOGIN_TITLE_MARKERS)


@dataclass(frozen=True)
class ValidatedFetchPage:
    """A fetched page that passed scope, status, size and HTML checks."""

    requested_url: str
    final_url: str
    status: int
    content_type_header: str
    content_type: str
    body: bytes
    meta: dict[str, Any]
    engine: str

    def as_fetch_result(self) -> FetchResult:
        return FetchResult(
            status=self.status,
            url=self.final_url,
            body=self.body,
            meta=dict(self.meta),
        )


def validate_fetched_page(
    result: Any,
    *,
    requested_url: str,
    scope: TaskScope,
    engine: str,
) -> ValidatedFetchPage:
    """Apply the shared sample/next-page checks to one fetch result.

    Error codes and details are intentionally limited to safe metadata; raw
    headers, cookies and transport exception text never leave this boundary.
    """
    final_url = str(getattr(result, "url", "") or requested_url).strip()
    try:
        final_url = validate_sample_url(final_url, scope)
    except SampleError as exc:
        exc.details.setdefault("stage", "final_url")
        raise
    status = int(getattr(result, "status", 0) or 0)
    meta = result.meta if isinstance(result.meta, dict) else {}
    content_type_header = str(meta.get("content_type") or "")
    content_type = content_type_header.split(";")[0].strip().lower()
    body = bytes(getattr(result, "body", b"") or b"")
    error_text = str(getattr(result, "error", "") or "")
    if error_text or status == 0:
        lowered_error = error_text.lower()
        if "timeout" in lowered_error or "timed out" in lowered_error:
            reason = "timeout"
        elif status == 0:
            reason = "network_error"
        else:
            reason = "fetch_error"
        raise SampleError(
            "SAMPLE_FETCH_FAILED",
            "样本抓取失败",
            status_code=502,
            details={
                "reason": reason,
                "http_status": status,
                "engine": engine,
            },
        )
    if challenge_suspected(result):
        raise SampleError(
            "SAMPLE_BLOCKED",
            "样本页面需要人工验证或属于挑战页",
            status_code=409,
            details={
                "reason": "challenge",
                "http_status": status,
                "engine": engine,
            },
        )
    if login_suspected(result):
        raise SampleError(
            "SAMPLE_BLOCKED",
            "样本页面要求登录，无法作为公开样本",
            status_code=409,
            details={
                "reason": "login",
                "http_status": status,
                "engine": engine,
            },
        )
    if status < 200 or status >= 300:
        raise SampleError(
            "SAMPLE_FETCH_FAILED",
            "样本抓取失败",
            status_code=502,
            details={
                "reason": "http_status",
                "http_status": status,
                "engine": engine,
            },
        )
    if not body:
        raise SampleError(
            "SAMPLE_FETCH_FAILED",
            "样本抓取失败",
            status_code=502,
            details={"reason": "empty_body", "http_status": status, "engine": engine},
        )
    if len(body) > MAX_SAMPLE_BYTES:
        raise SampleError(
            "SAMPLE_TOO_LARGE",
            "样本页面超过大小上限",
            status_code=413,
            details={
                "reason": "response_too_large",
                "bytes": len(body),
                "max_bytes": MAX_SAMPLE_BYTES,
            },
        )
    if not is_html_response(content_type_header, body):
        raise SampleError(
            "SAMPLE_UNSUPPORTED_TYPE",
            "样本页面不是 HTML",
            status_code=415,
            details={
                "reason": "unsupported_content_type",
                "content_type": content_type or "unknown",
                "engine": engine,
            },
        )
    return ValidatedFetchPage(
        requested_url=requested_url,
        final_url=final_url,
        status=status,
        content_type_header=content_type_header,
        content_type=content_type,
        body=body,
        meta=dict(meta),
        engine=engine,
    )


def _sanitize_style_text(text: str) -> str:
    cleaned = _STYLE_IMPORT_RE.sub("", text)
    return _STYLE_FONT_FACE_RE.sub("", cleaned)


def extract_stylesheet_urls(body: bytes | str, *, base_url: str) -> list[str]:
    """Return same-document linked stylesheet URLs in document order."""
    payload = body.encode("utf-8") if isinstance(body, str) else bytes(body)
    try:
        parser = lxml_html.HTMLParser(recover=True)
        document = lxml_html.document_fromstring(payload, parser=parser)
    except (etree.ParserError, ValueError):
        return []
    urls: list[str] = []
    for element in document.iter("link"):
        rel = str(element.get("rel") or "").lower().split()
        if "stylesheet" not in rel:
            continue
        href = str(element.get("href") or "").strip()
        if not href:
            continue
        resolved = urljoin(base_url, href)
        if not resolved.lower().startswith(("http://", "https://")):
            continue
        if resolved not in urls:
            urls.append(resolved)
        if len(urls) >= MAX_INLINE_STYLESHEETS:
            break
    return urls


def extract_preview_title(preview_html: str) -> str | None:
    match = _TITLE_RE.search(preview_html or "")
    if match is None:
        return None
    title = html.unescape(re.sub(r"\s+", " ", match.group(1))).strip()[:200]
    return title or None


def _safe_url(value: str) -> bool:
    text = str(value or "").strip()
    if not text:
        return True
    compact = re.sub(r"[\x00-\x20]+", "", text).lower()
    if compact.startswith(_UNSAFE_URL_PREFIXES):
        return False
    if compact.startswith("data:"):
        return compact.startswith(_SAFE_DATA_IMAGE_PREFIXES)
    return True


def _safe_url_set(value: str) -> bool:
    for part in str(value or "").split(","):
        candidate = part.strip().split(" ", 1)[0]
        if candidate and not _safe_url(candidate):
            return False
    return True


def _contains_script_expression(value: str) -> bool:
    lowered = value.lower()
    return (
        "expression(" in lowered
        or "javascript:" in lowered
        or "vbscript:" in lowered
    )


def sanitize_sample_html(
    body: bytes | str,
    *,
    base_url: str,
    inline_styles: dict[str, str] | None = None,
) -> tuple[str, str | None]:
    """Return safe preview HTML for the srcDoc iframe and the page title.

    Site scripts, active embeds, forms, redirects and unsafe URLs are removed;
    links keep their href so the selector extractor can still read it, while
    the front-end click handler and the sandbox block navigation. Linked
    stylesheets are never fetched by the browser: bounded same-site CSS may be
    inlined by the caller, otherwise external stylesheet links are removed so
    the preview renders without depending on the user's network.
    """
    payload = body.encode("utf-8") if isinstance(body, str) else bytes(body)
    try:
        parser = lxml_html.HTMLParser(recover=True)
        document = lxml_html.document_fromstring(payload, parser=parser)
    except (etree.ParserError, ValueError):
        return _plain_text_fallback(payload, base_url), None

    title_element = document.find(".//title")
    title_text = title_element.text if title_element is not None else ""
    title = re.sub(r"\s+", " ", title_text or "").strip()[:200] or None
    if title_element is not None and title:
        title_element.text = title
    for comment in list(document.xpath("//comment()")):
        try:
            comment.drop_tree()
        except (AttributeError, ValueError):
            continue

    etree.strip_elements(document, *_REMOVED_TAGS, with_tail=False)
    for element in list(document.iter()):
        if not isinstance(element.tag, str):
            continue
        tag = element.tag.lower()
        if tag == "form":
            element.tag = "div"
        elif tag == "meta":
            http_equiv = str(element.get("http-equiv") or "").strip().lower()
            charset = element.get("charset") is not None
            content_type_meta = (
                http_equiv == "content-type"
                and "charset" in str(element.get("content") or "").lower()
            )
            if (
                http_equiv in {"refresh", "content-security-policy"}
                or charset
                or content_type_meta
            ):
                element.drop_tree()
                continue
        elif tag == "link":
            # The preview must render without fetching origin CSS/fonts: external
            # stylesheets are render-blocking when the user's browser cannot reach
            # the site (and sandboxed font loads raise CORS errors in console).
            # Same-site CSS fetched through the task network is inlined instead.
            rel = str(element.get("rel") or "").lower().split()
            href = str(element.get("href") or "").strip()
            resolved = urljoin(base_url, href) if href else ""
            if (
                "stylesheet" in rel
                and inline_styles
                and resolved in inline_styles
                and element.getparent() is not None
            ):
                style_element = etree.Element("style")
                style_element.set("data-source", resolved)
                style_element.text = _sanitize_style_text(inline_styles[resolved])
                element.getparent().replace(element, style_element)
                continue
            element.drop_tree()
            continue
        elif tag == "style":
            text = element.text or ""
            cleaned = _sanitize_style_text(text)
            if cleaned != text:
                element.text = cleaned
        elif tag in {"input", "button"}:
            input_type = str(element.get("type") or "").strip().lower()
            if tag == "button" or input_type in {"submit", "reset", "image"}:
                element.set("type", "button")
        for attribute, value in list(element.attrib.items()):
            lowered = attribute.lower()
            if lowered.startswith("on") or lowered in _REMOVED_ATTRIBUTES:
                del element.attrib[attribute]
                continue
            if lowered in _URL_ATTRIBUTES:
                if not _safe_url(value):
                    del element.attrib[attribute]
                continue
            if lowered in {"srcset", "imagesrcset"}:
                if not _safe_url_set(value):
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
    referrer_meta = etree.Element("meta", name="referrer", content="no-referrer")
    csp_meta = etree.Element(
        "meta",
        attrib={
            "http-equiv": "Content-Security-Policy",
            "content": (
                "default-src 'none'; "
                "img-src http: https: data:; "
                "style-src 'unsafe-inline'; "
                "font-src 'none'; "
                "media-src http: https:; "
                "script-src 'none'; "
                "connect-src 'none'; "
                "frame-src 'none'; "
                "object-src 'none'; "
                "form-action 'none'; "
                "base-uri http: https:"
            ),
        },
    )
    base = etree.Element("base", href=base_url)
    base_style = etree.Element("style", attrib={"id": "ecom-preview-base"})
    base_style.text = _PREVIEW_BASE_STYLE
    head.insert(0, base)
    head.insert(0, csp_meta)
    head.insert(0, referrer_meta)
    head.insert(0, charset_meta)
    # Keep the neutral readability styles before any page inline styles so the
    # page's own inline CSS can still override them.
    head.insert(4, base_style)

    serialized = etree.tostring(
        document,
        encoding="unicode",
        method="html",
        doctype="<!DOCTYPE html>",
    )
    if len(serialized.encode("utf-8")) > MAX_SAMPLE_BYTES:
        raise SampleError(
            "SAMPLE_TOO_LARGE",
            "净化后的样本页面超过预览大小上限",
            status_code=413,
            details={"reason": "preview_too_large", "max_bytes": MAX_SAMPLE_BYTES},
        )
    return serialized, title


def _truncate_sample_value(value: str) -> str:
    return value[:MAX_SAMPLE_VALUE_CHARS]


def _attribute_value(page: HtmlPage, attr: str, value: str) -> str:
    text = value
    if attr in {"srcset", "data-srcset"}:
        text = first_srcset_url(text)
    if attr in {"href", "src", "srcset", "data-srcset"}:
        text = urljoin(page.base_url, text)
    return _truncate_sample_value(text)


def _validate_selector_shape(selector: Any, path: str) -> None:
    if isinstance(selector, str):
        limit = 1000
        if len(selector.strip()) > limit:
            raise SelectorValidationError(path, f"{path} exceeds {limit} characters")
    elif isinstance(selector, dict):
        xpath = selector.get("xpath")
        if isinstance(xpath, str) and len(xpath.strip()) > 2000:
            raise SelectorValidationError(path, f"{path} exceeds 2000 characters")


def _select_page(
    page: HtmlPage,
    selector: Any,
    path: str,
) -> list[etree._Element]:
    try:
        _validate_selector_shape(selector, path)
        parse_selector(selector, path)
        return select_elements(page.tree, selector, path)
    except PlanError as exc:
        raise SelectorValidationError(path, str(exc)) from exc


def _select_scoped(
    scoped: ScopedHtmlPage,
    selector: Any,
    path: str,
) -> list[etree._Element]:
    try:
        _validate_selector_shape(selector, path)
        parse_selector(selector, path)
        return select_elements(scoped.root, selector, path)
    except PlanError as exc:
        raise SelectorValidationError(path, str(exc)) from exc


def _extract_field_value(
    scoped: ScopedHtmlPage,
    page: HtmlPage,
    selector: Any,
    attr: str | None,
) -> tuple[int, str | None, list[str]]:
    try:
        _validate_selector_shape(selector, "selector")
        syntax, expression = parse_selector(selector, "selector")
    except PlanError as exc:
        raise SelectorValidationError("selector", str(exc)) from exc
    if syntax == "xpath":
        if not expression.startswith("."):
            raise SelectorValidationError(
                "selector",
                "field source xpath must be relative to the row and start with '.'",
            )
        try:
            values = scoped.xpath_values(expression, "selector")
        except PlanError as exc:
            raise SelectorValidationError("selector", str(exc)) from exc
        hits = len(values)
        if hits == 0:
            return 0, None, ["NO_MATCH"]
        codes = ["MULTI_MATCH"] if hits > 1 else []
        if attr:
            attribute_missing = False
            for item in values:
                if isinstance(item, etree._Element):
                    raw = item.get(attr)
                    if raw is None:
                        attribute_missing = True
                        continue
                elif isinstance(item, str):
                    raw = item
                elif isinstance(item, (int, float)) and not isinstance(item, bool):
                    raw = str(item)
                else:
                    continue
                text = clean_text(raw)
                if text:
                    return hits, _attribute_value(page, attr, text), codes
            codes.append("ATTRIBUTE_MISSING" if attribute_missing else "EMPTY_VALUE")
            return hits, None, codes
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
                return hits, _truncate_sample_value(text), codes
        codes.append("EMPTY_VALUE")
        return hits, None, codes

    elements = _select_scoped(scoped, selector, "selector")
    hits = len(elements)
    if hits == 0:
        return 0, None, ["NO_MATCH"]
    codes = ["MULTI_MATCH"] if hits > 1 else []
    first = elements[0]
    if attr:
        raw = first.get(attr)
        if raw is None:
            codes.append("ATTRIBUTE_MISSING")
            return hits, None, codes
        text = clean_text(raw)
        if not text:
            codes.append("EMPTY_VALUE")
            return hits, None, codes
        return hits, _attribute_value(page, attr, text), codes
    text = clean_text(first.text_content())
    if not text:
        codes.append("EMPTY_VALUE")
        return hits, None, codes
    return hits, _truncate_sample_value(text), codes


def _issue(code: str, message: str, rows: int | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "code": code,
        "message": message,
        "severity": "warning",
        "path": "record.selector" if code == "NO_ROWS" else "selector",
    }
    if rows is not None:
        payload["details"] = {"rows": rows}
    return payload


def _row_status(value: str | None, codes: list[str]) -> str:
    if value is not None:
        return "ok"
    if "NO_MATCH" in codes or "ATTRIBUTE_MISSING" in codes:
        return "missing"
    return "empty"


def check_selector(
    html: bytes | str,
    *,
    url: str,
    scope: str,
    selector: Any,
    row_selector: Any | None = None,
    attr: str | None = None,
) -> dict[str, Any]:
    """Re-check one row/field selector on a stored sample with the real extractor."""
    if scope not in {"row", "field"}:
        raise SelectorValidationError("scope", "scope must be 'row' or 'field'")
    normalized_attr = (attr or "").strip() or None
    if normalized_attr is not None and not re.match(
        r"^[a-zA-Z][a-zA-Z0-9_-]*$", normalized_attr
    ):
        raise SelectorValidationError("attr", "attr must be a valid attribute name")

    page = HtmlPage(html, url)
    rows: list[dict[str, Any]] = []
    matched = 0
    matched_rows = 0
    row_count = 0
    rows_truncated = False
    code_counts: dict[str, int] = {}

    if scope == "row":
        row_elements = _select_page(page, selector, "selector")
        matched = len(row_elements)
        row_count = matched
        matched_rows = matched
        rows_truncated = matched > MAX_SELECTOR_ROWS
        if matched == 0:
            code_counts["NO_ROWS"] = 1
        for index, element in enumerate(row_elements[:MAX_SELECTOR_ROWS]):
            codes: list[str] = []
            if normalized_attr:
                raw = element.get(normalized_attr)
                if raw is None:
                    codes.append("ATTRIBUTE_MISSING")
                    value = None
                else:
                    text = clean_text(raw)
                    if text:
                        value = _attribute_value(page, normalized_attr, text)
                    else:
                        value = None
                        codes.append("EMPTY_VALUE")
            else:
                text = clean_text(element.text_content())
                value = _truncate_sample_value(text) if text else None
                if not text:
                    codes.append("EMPTY_VALUE")
            for code in codes:
                code_counts[code] = code_counts.get(code, 0) + 1
            rows.append(
                {
                    "row_index": index + 1,
                    "matched": 1,
                    "matches": 1,
                    "value": value,
                    "issue_codes": codes,
                    "status": _row_status(value, codes),
                }
            )
    else:
        if row_selector is None:
            raise SelectorValidationError(
                "row_selector", "row_selector is required when scope is 'field'"
            )
        _validate_selector_shape(row_selector, "row_selector")
        row_elements = _select_page(page, row_selector, "row_selector")
        row_count = len(row_elements)
        rows_truncated = row_count > MAX_SELECTOR_ROWS
        if row_count == 0:
            code_counts["NO_ROWS"] = 1
        for index, row_element in enumerate(row_elements):
            scoped = ScopedHtmlPage(page, row_element)
            hits, value, codes = _extract_field_value(
                scoped, page, selector, normalized_attr
            )
            matched += hits
            if hits:
                matched_rows += 1
            for code in codes:
                code_counts[code] = code_counts.get(code, 0) + 1
            if index < MAX_SELECTOR_ROWS:
                rows.append(
                    {
                        "row_index": index + 1,
                        "matched": hits,
                        "matches": hits,
                        "value": value,
                        "issue_codes": codes,
                        "status": _row_status(value, codes),
                    }
                )

    order = ("NO_ROWS", "NO_MATCH", "ATTRIBUTE_MISSING", "EMPTY_VALUE", "MULTI_MATCH")
    messages = {
        "NO_ROWS": "row_selector matched no rows",
        "NO_MATCH": "selector matched no elements",
        "ATTRIBUTE_MISSING": "matched element has no such attribute",
        "EMPTY_VALUE": "matched element produced an empty value",
        "MULTI_MATCH": "selector matched more than one element; the first was used",
    }
    issues = [
        _issue(code, messages[code], code_counts[code])
        for code in order
        if code_counts.get(code)
    ]
    return {
        "scope": scope,
        "selector": selector,
        "row_selector": row_selector,
        "attr": normalized_attr,
        "valid": True,
        "matched": matched,
        "match_count": matched,
        "row_count": row_count,
        "matched_rows": matched_rows,
        "rows": rows,
        "rows_truncated": rows_truncated,
        "truncated": rows_truncated,
        "issues": issues,
    }


def _plain_text_fallback(body: bytes, base_url: str) -> str:
    text = body.decode("utf-8", errors="replace")
    return (
        "<!DOCTYPE html><html><head><meta charset=\"utf-8\">"
        "<meta name=\"referrer\" content=\"no-referrer\">"
        f"<base href=\"{html.escape(base_url, quote=True)}\"></head>"
        f"<body><pre>{html.escape(text)}</pre></body></html>"
    )


# -- private sample storage ---------------------------------------------------

SAMPLE_ROOT_DIRNAME = "manual_samples"


def sample_storage_root(out_root: str | Path) -> Path:
    return Path(out_root) / SAMPLE_ROOT_DIRNAME


def sample_relative_path(draft_id: str, sample_id: str) -> str:
    """Return the storage-relative path for one sample body."""
    return f"{draft_id}/{sample_id}.html"


def sample_preview_relative_path(relative_path: str) -> str:
    """Return the storage-relative path for the cached sanitized preview."""
    return f"{relative_path}.preview.html"


def write_sample_preview(
    root: str | Path, relative_path: str, preview_html: str
) -> Path:
    return write_sample_file(
        root,
        sample_preview_relative_path(relative_path),
        preview_html.encode("utf-8"),
    )


def read_sample_preview(root: str | Path, relative_path: str) -> str | None:
    try:
        body = read_sample_file(
            root, sample_preview_relative_path(relative_path)
        )
    except (FileNotFoundError, ValueError):
        return None
    return body.decode("utf-8", errors="replace")


def _resolve_sample_path(root: str | Path, relative_path: str) -> Path:
    base = Path(root).resolve()
    target = (base / str(relative_path)).resolve()
    if not target.is_relative_to(base):
        raise ValueError("sample path escapes storage root")
    return target


def write_sample_file(
    root: str | Path, relative_path: str, body: bytes
) -> Path:
    target = _resolve_sample_path(root, relative_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    for directory in (Path(root), target.parent):
        try:
            os.chmod(directory, 0o700)
        except OSError:
            logger.debug("manual sample directory chmod failed", exc_info=True)
    temporary = target.with_name(target.name + ".tmp-" + uuid.uuid4().hex[:8])
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
        mode = 0o600
        descriptor = os.open(temporary, flags, mode)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(body)
        os.replace(temporary, target)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    except Exception:
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return target


def read_sample_file(root: str | Path, relative_path: str) -> bytes:
    target = _resolve_sample_path(root, relative_path)
    return target.read_bytes()


def delete_sample_file(root: str | Path, relative_path: str) -> None:
    targets: list[Path] = []
    for candidate in (
        relative_path,
        sample_preview_relative_path(relative_path),
    ):
        try:
            targets.append(_resolve_sample_path(root, candidate))
        except ValueError:
            continue
    if not targets:
        return
    existed = False
    for target in targets:
        try:
            target.unlink()
            existed = True
        except FileNotFoundError:
            continue
        except OSError:
            continue
    if not existed:
        return
    parent = targets[0].parent
    try:
        if parent != Path(root).resolve() and not any(parent.iterdir()):
            parent.rmdir()
    except OSError:
        pass


# -- target fingerprint -------------------------------------------------------

_TARGET_FINGERPRINT_KEYS = (
    "node_id",
    "entry_url",
    "domain",
    "site_key",
    "country",
    "language",
    "market",
    "category",
    "proxy",
)


def compute_target_fingerprint(
    target: dict[str, Any], *, engine: str
) -> str:
    """Hash the stable task target plus engine used for a sample/evidence."""
    payload = {
        key: target.get(key)
        for key in _TARGET_FINGERPRINT_KEYS
        if key != "proxy"
    }
    proxy = str(target.get("proxy") or "")
    payload["proxy_sha256"] = (
        hashlib.sha256(proxy.encode("utf-8")).hexdigest() if proxy else ""
    )
    payload["engine"] = str(engine or "static")
    encoded = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()
