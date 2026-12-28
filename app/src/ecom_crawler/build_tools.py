"""Host-provided helpers for build workspaces.

The build agent runs this module through ``work/probe.py`` with the shared
crawl baseline.  Imports of requests/bs4/playwright stay inside commands so
``--help`` and path validation work on any interpreter.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import gzip
import hashlib
import html
import importlib
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from urllib.parse import urljoin, urlsplit

DEFAULT_VIEWPORT = "1704x903"
DEFAULT_CAPTURE_DIR = "../out/evidence/visual"
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
MAX_FETCH_BYTES = 20 * 1024 * 1024
MAX_SITEMAP_XML_BYTES = 50 * 1024 * 1024
DEFAULT_SITEMAP_SAMPLES = 10
MAX_SITEMAP_SAMPLES = 50
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif"}
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_VIEWPORT_RE = re.compile(r"^\s*(\d+)\s*[xX]\s*(\d+)\s*$")
_LANGUAGE_PREFIX_RE = re.compile(r"[A-Za-z]{2}(?:[-_][A-Za-z]{2})?")
_SECRET_RE = re.compile(
    r"(?i)(authorization|cookie|token|api[_-]?key|password)=([^\s;&]+)"
)


def parse_viewport(value: str) -> tuple[int, int]:
    """Parse ``WIDTHxHEIGHT`` and reject values outside a useful range."""

    match = _VIEWPORT_RE.match(value or "")
    if match is None:
        raise ValueError(f"viewport must look like 1704x903, got {value!r}")
    width, height = (int(match.group(1)), int(match.group(2)))
    if not (320 <= width <= 10000 and 240 <= height <= 10000):
        raise ValueError(f"viewport out of range: {width}x{height}")
    return width, height


def safe_output_name(value: str, *, default: str | None = None) -> str:
    """Return a single file name that cannot escape its output directory."""

    name = (value or default or "").strip()
    if not name:
        raise ValueError("output file name is required")
    path = Path(name)
    if (
        path.is_absolute()
        or path.name != name
        or name in {".", ".."}
        or ".." in path.parts
        or "/" in name
        or "\\" in name
    ):
        raise ValueError(f"output file name must be a simple name, got {value!r}")
    return name


def suffix_for_content_type(content_type: str | None, url: str = "") -> str:
    """Map an image response to a host-supported file suffix."""

    normalized = (content_type or "").split(";", 1)[0].strip().lower()
    mapping = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "image/avif": ".avif",
    }
    if normalized in mapping:
        return mapping[normalized]
    suffix = Path(urlsplit(url).path).suffix.lower()
    if suffix in IMAGE_SUFFIXES:
        return suffix
    raise ValueError(
        f"unsupported image content type {content_type!r}; pass --image-url or "
        "use an element screenshot"
    )


def image_file_name(stem: str, suffix: str) -> str:
    """Build ``product-image.jpg`` from a stem and a detected suffix."""

    safe_stem = safe_output_name(stem, default="product-image")
    current = Path(safe_stem).suffix.lower()
    if current in IMAGE_SUFFIXES:
        safe_stem = safe_stem[: -len(current)]
    return f"{safe_stem}{suffix}"


def read_title(data: bytes, encoding: str | None = None) -> str:
    """Extract a bounded HTML title without requiring a parser."""

    text = data.decode(encoding or "utf-8", "replace")
    match = _TITLE_RE.search(text)
    if match is None:
        return ""
    title = re.sub(r"<[^>]+>", " ", match.group(1))
    return " ".join(html.unescape(title).split())[:300]


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def redact_text(value: str) -> str:
    return _SECRET_RE.sub(r"\1=[redacted]", value)


def _print_json(payload: dict[str, Any]) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _require(module: str, purpose: str) -> Any:
    try:
        return importlib.import_module(module)
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            f"{purpose} requires the {module!r} module; run this command with the "
            "build Python recorded in ../input/runtime.json"
        ) from exc


def _header_pairs(values: list[str] | None) -> dict[str, str]:
    headers: dict[str, str] = {}
    for raw in values or []:
        if ":" not in raw:
            raise ValueError(f"header must look like Name: value, got {raw!r}")
        name, value = raw.split(":", 1)
        name = name.strip()
        if not name:
            raise ValueError(f"header name is empty: {raw!r}")
        headers[name] = value.strip()
    return headers


def _output_path(value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def cmd_fetch(args: argparse.Namespace) -> int:
    if getattr(args, "engine", "static") == "browser":
        return _cmd_fetch_browser(args)
    requests = _require("requests", "fetch")
    session = requests.Session()
    headers = {"User-Agent": args.user_agent, **_header_pairs(args.header)}
    proxies = {"http": args.proxy, "https": args.proxy} if args.proxy else None
    try:
        response = session.get(
            args.url,
            headers=headers,
            proxies=proxies,
            timeout=args.timeout,
            allow_redirects=True,
        )
    except requests.RequestException as exc:
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "url": args.url,
                "error": redact_text(f"{type(exc).__name__}: {exc}"),
            }
        )
        return 2

    data = response.content
    if len(data) > args.max_bytes:
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "url": args.url,
                "status": response.status_code,
                "error": f"response exceeds --max-bytes ({len(data)} > {args.max_bytes})",
            }
        )
        return 2

    out = _output_path(args.out)
    try:
        _write_bytes(out, data)
    except OSError as exc:
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "url": args.url,
                "error": f"cannot write {out}: {exc}",
            }
        )
        return 2

    ok = 200 <= response.status_code < 400
    _print_json(
        {
            "ok": ok,
            "command": "fetch",
            "url": args.url,
            "final_url": response.url,
            "status": response.status_code,
            "content_type": response.headers.get("content-type"),
            "bytes": len(data),
            "sha256": sha256_hex(data),
            "title": read_title(data, response.encoding),
            "out": str(out),
        }
    )
    return 0 if ok else 1


def _cmd_fetch_browser(args: argparse.Namespace) -> int:
    """Fetch the rendered DOM through Chromium when static requests are blocked."""
    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError:
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "engine": "browser",
                "url": args.url,
                "error": "playwright is not installed in the build Python",
            }
        )
        return 2

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context_kwargs: dict[str, Any] = {"user_agent": args.user_agent}
            if args.proxy:
                context_kwargs["proxy"] = {"server": args.proxy}
            if args.locale:
                context_kwargs["locale"] = args.locale
            context = browser.new_context(**context_kwargs)
            if args.header:
                context.set_extra_http_headers(_header_pairs(args.header))
            page = context.new_page()
            response = page.goto(
                args.url,
                wait_until="domcontentloaded",
                timeout=args.timeout_ms,
            )
            if args.wait_selector:
                page.wait_for_selector(
                    args.wait_selector, timeout=args.timeout_ms
                )
            if args.settle_ms > 0:
                page.wait_for_timeout(args.settle_ms)
            body = page.content().encode("utf-8")
            status = response.status if response is not None else None
            final_url = page.url
            content_type = (
                response.headers.get("content-type") if response is not None else None
            )
            title = page.title()
            context.close()
            browser.close()
    except Exception as exc:  # noqa: BLE001 - report a stable build error
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "engine": "browser",
                "url": args.url,
                "error": redact_text(f"{type(exc).__name__}: {exc}"),
            }
        )
        return 2

    if len(body) > args.max_bytes:
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "engine": "browser",
                "url": args.url,
                "status": status,
                "error": f"response exceeds --max-bytes ({len(body)} > {args.max_bytes})",
            }
        )
        return 2
    out = _output_path(args.out)
    try:
        _write_bytes(out, body)
    except OSError as exc:
        _print_json(
            {
                "ok": False,
                "command": "fetch",
                "engine": "browser",
                "url": args.url,
                "error": f"cannot write {out}: {exc}",
            }
        )
        return 2

    ok = status is None or 200 <= status < 400
    _print_json(
        {
            "ok": ok,
            "command": "fetch",
            "engine": "browser",
            "url": args.url,
            "final_url": final_url,
            "status": status,
            "content_type": content_type,
            "bytes": len(body),
            "sha256": sha256_hex(body),
            "title": title,
            "out": str(out),
        }
    )
    return 0 if ok else 1


def _browser_document(args: argparse.Namespace) -> SimpleNamespace:
    """Fetch a raw document (for example sitemap XML) in a browser context."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        context_kwargs: dict[str, Any] = {"user_agent": args.user_agent}
        if args.proxy:
            context_kwargs["proxy"] = {"server": args.proxy}
        if getattr(args, "locale", None):
            context_kwargs["locale"] = args.locale
        context = browser.new_context(**context_kwargs)
        if getattr(args, "header", None):
            context.set_extra_http_headers(_header_pairs(args.header))
        page = context.new_page()
        is_gzip = urlsplit(args.url).path.lower().endswith(".gz")
        if is_gzip:
            response = context.request.get(args.url, timeout=args.timeout_ms)
            body = response.body()
            result = SimpleNamespace(
                content=body,
                status_code=response.status,
                headers=response.headers,
                url=response.url,
            )
        else:
            try:
                navigation = page.goto(
                    args.url,
                    wait_until="domcontentloaded",
                    timeout=args.timeout_ms,
                )
                body = navigation.body() if navigation is not None else b""
                result = SimpleNamespace(
                    content=body,
                    status_code=(
                        navigation.status if navigation is not None else 0
                    ),
                    headers=(
                        navigation.headers if navigation is not None else {}
                    ),
                    url=page.url,
                )
            except Exception:  # noqa: BLE001 - navigation fallback
                response = context.request.get(
                    args.url, timeout=args.timeout_ms
                )
                result = SimpleNamespace(
                    content=response.body(),
                    status_code=response.status,
                    headers=response.headers,
                    url=response.url,
                )
        context.close()
        browser.close()
    return result


def _decompress_sitemap(
    body: bytes, limit: int
) -> tuple[bytes | None, str | None, str | None]:
    """Read a gzip sitemap without expanding it past ``limit`` bytes."""

    try:
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as handle:
            data = handle.read(limit + 1)
    except (OSError, EOFError, zlib.error) as exc:
        return None, "gzip_error", str(exc)
    if len(data) > limit:
        return None, "too_large", f"decompressed sitemap exceeds {limit} bytes"
    return data, None, None


def _local_name(tag: Any) -> str:
    return str(tag).rsplit("}", 1)[-1].lower()


def _url_language_prefix(url: str) -> str:
    first = urlsplit(url).path.strip("/").split("/", 1)[0]
    return first if _LANGUAGE_PREFIX_RE.fullmatch(first) else ""


class SitemapProbeError(RuntimeError):
    """A sitemap fetch failure with a stable reason for the build agent."""

    def __init__(
        self,
        reason: str,
        error: str,
        *,
        exit_code: int = 1,
        status: int | None = None,
        final_url: str | None = None,
        title: str | None = None,
    ) -> None:
        super().__init__(error)
        self.reason = reason
        self.error = error
        self.exit_code = exit_code
        self.status = status
        self.final_url = final_url
        self.title = title


def _is_challenge_body(body: bytes) -> bool:
    try:
        from ecom_crawler.runtime.browser import is_challenge_title
    except Exception:  # noqa: BLE001 - optional runtime import
        return False
    return is_challenge_title(read_title(body))


def _stealth_page_fetch(
    session: Any, url: str, timeout_ms: int
) -> tuple[int, str, bytes, dict[str, Any]]:
    response = session.fetch(url, timeout=timeout_ms, solve_cloudflare=True)
    body = getattr(response, "body", b"") or b""
    if isinstance(body, str):
        body = body.encode("utf-8")
    return (
        int(getattr(response, "status", 0) or 0),
        str(getattr(response, "url", url)),
        bytes(body),
        getattr(response, "headers", {}) or {},
    )


def _stealth_context_fetch(
    session: Any, url: str, timeout_ms: int
) -> tuple[int, str, bytes, dict[str, Any]]:
    context = getattr(session, "context", None)
    request = getattr(context, "request", None) if context is not None else None
    if request is None:
        raise SitemapProbeError(
            "stealth_unavailable",
            "StealthySession has no context request API",
            exit_code=2,
        )
    response = request.get(
        url,
        timeout=timeout_ms,
        headers={"Accept": "*/*"},
    )
    body = response.body() or b""
    if isinstance(body, str):
        body = body.encode("utf-8")
    return (
        int(getattr(response, "status", 0) or 0),
        str(getattr(response, "url", url)),
        bytes(body),
        getattr(response, "headers", {}) or {},
    )


def _stealth_document_fetch(
    session: Any, url: str, timeout_ms: int, *, is_gz: bool
) -> tuple[int, str, bytes, dict[str, Any]]:
    try:
        result = _stealth_context_fetch(session, url, timeout_ms)
    except Exception as exc:
        if is_gz:
            raise SitemapProbeError(
                "stealth_request_error",
                f"context request failed for {url}: {type(exc).__name__}: {exc}",
            ) from exc
        return _stealth_page_fetch(session, url, timeout_ms)
    if _is_challenge_body(result[2]):
        if is_gz:
            raise SitemapProbeError(
                "challenge_unresolved",
                f"sitemap still returned a challenge for {result[1]}",
                status=result[0],
                final_url=result[1],
                title=read_title(result[2]),
            )
        return _stealth_page_fetch(session, url, timeout_ms)
    return result


def _stealth_fetch_sitemap(
    args: argparse.Namespace,
) -> tuple[Any, dict[str, Any]]:
    if args.header:
        raise SitemapProbeError(
            "unsupported_option",
            "--header is not supported with --engine stealth",
            exit_code=2,
        )
    try:
        from scrapling.fetchers import StealthySession
    except ImportError as exc:
        raise SitemapProbeError(
            "stealth_unavailable",
            f"Scrapling StealthySession is unavailable: {type(exc).__name__}: {exc}",
            exit_code=2,
        ) from exc

    profile_dir = str(Path(args.profile_dir or "stealth-profile").expanduser())
    warm_url = str(args.warm_url or "").strip() or None
    path = urlsplit(args.url).path.lower()
    if warm_url is None and path.endswith(".gz"):
        parsed = urlsplit(args.url)
        warm_url = f"{parsed.scheme}://{parsed.netloc}/"
    info: dict[str, Any] = {
        "engine": "stealth",
        "warm_url": warm_url,
        "profile_dir": profile_dir,
        "headful": bool(args.headful),
    }
    session = StealthySession(
        headless=not args.headful,
        real_chrome=bool(getattr(args, "real_chrome", False)),
        useragent=args.user_agent,
        locale=args.locale,
        proxy=args.proxy,
        user_data_dir=profile_dir,
        solve_cloudflare=True,
        retries=1,
    )
    try:
        session.start()
        if warm_url:
            status, final_url, body, _ = _stealth_page_fetch(
                session, warm_url, args.timeout_ms
            )
            info["warm_status"] = status
            if not 200 <= status < 400 or _is_challenge_body(body):
                raise SitemapProbeError(
                    "challenge_unresolved",
                    f"warm URL returned HTTP {status} for {final_url}",
                    status=status,
                    final_url=final_url,
                    title=read_title(body),
                )
            status, final_url, body, headers = _stealth_document_fetch(
                session,
                args.url,
                args.timeout_ms,
                is_gz=path.endswith(".gz"),
            )
            if _is_challenge_body(body):
                raise SitemapProbeError(
                    "challenge_unresolved",
                    f"sitemap still returned a challenge for {final_url}",
                    status=status,
                    final_url=final_url,
                    title=read_title(body),
                )
        else:
            status, final_url, body, headers = _stealth_page_fetch(
                session, args.url, args.timeout_ms
            )
            if _is_challenge_body(body):
                raise SitemapProbeError(
                    "challenge_unresolved",
                    f"sitemap returned a challenge for {final_url}",
                    status=status,
                    final_url=final_url,
                    title=read_title(body),
                )
        if not 200 <= status < 400:
            raise SitemapProbeError(
                "http_error",
                f"HTTP {status} for {final_url}",
                status=status,
                final_url=final_url,
            )
        return (
            SimpleNamespace(
                content=body,
                status_code=status,
                headers=headers,
                url=final_url,
                encoding=None,
            ),
            info,
        )
    finally:
        with contextlib.suppress(Exception):
            session.close()


def cmd_sitemap(args: argparse.Namespace) -> int:
    engine_info: dict[str, Any] = {"engine": "static"}
    if args.engine == "browser":
        try:
            response = _browser_document(args)
            engine_info = {"engine": "browser"}
        except Exception as exc:  # noqa: BLE001 - browser request boundary
            _print_json(
                {
                    "ok": False,
                    "command": "sitemap",
                    "url": args.url,
                    "engine": "browser",
                    "error": redact_text(f"{type(exc).__name__}: {exc}"),
                }
            )
            return 2
    elif args.engine == "stealth":
        try:
            response, engine_info = _stealth_fetch_sitemap(args)
        except SitemapProbeError as exc:
            _print_json(
                {
                    "ok": False,
                    "command": "sitemap",
                    "url": args.url,
                    "engine": "stealth",
                    "reason": exc.reason,
                    "error": redact_text(exc.error),
                    "status": exc.status,
                    "final_url": exc.final_url,
                    "title": exc.title,
                    "warm_url": args.warm_url,
                    "profile_dir": args.profile_dir,
                }
            )
            return exc.exit_code
    else:
        requests = _require("requests", "sitemap")
        session = requests.Session()
        headers = {"User-Agent": args.user_agent, **_header_pairs(args.header)}
        proxies = {"http": args.proxy, "https": args.proxy} if args.proxy else None
        try:
            response = session.get(
                args.url,
                headers=headers,
                proxies=proxies,
                timeout=args.timeout,
                allow_redirects=True,
            )
        except requests.RequestException as exc:
            _print_json(
                {
                    "ok": False,
                    "command": "sitemap",
                    "url": args.url,
                    "engine": "static",
                    "error": redact_text(f"{type(exc).__name__}: {exc}"),
                }
            )
            return 2

    body = response.content or b""
    status = int(getattr(response, "status_code", 0) or 0)
    response_headers = getattr(response, "headers", {}) or {}
    content_type = response_headers.get("content-type")
    content_encoding = response_headers.get("content-encoding")
    payload: dict[str, Any] = {
        "ok": False,
        "command": "sitemap",
        "url": args.url,
        "final_url": str(getattr(response, "url", args.url)),
        "status": status,
        "content_type": content_type,
        "content_encoding": content_encoding,
        "bytes": len(body),
        "sha256": sha256_hex(body),
        "compressed": body[:2] == b"\x1f\x8b",
        "compression": "gzip" if body[:2] == b"\x1f\x8b" else "none",
        **engine_info,
    }
    if len(body) > args.max_bytes:
        payload.update(
            reason="too_large",
            error=f"response exceeds --max-bytes ({len(body)} > {args.max_bytes})",
        )
        _print_json(payload)
        return 2
    if not 200 <= status < 400:
        payload.update(
            reason="http_error",
            error=f"HTTP {status} for {payload['final_url']}",
        )
        _print_json(payload)
        return 1

    if args.out:
        try:
            _write_bytes(_output_path(args.out), body)
        except OSError as exc:
            payload.update(reason="write_error", error=f"cannot write {args.out}: {exc}")
            _print_json(payload)
            return 2

    xml_body = body
    if payload["compressed"]:
        xml_body, reason, error = _decompress_sitemap(body, args.max_xml_bytes)
        if reason is not None:
            payload.update(reason=reason, error=error)
            _print_json(payload)
            return 1
    if len(xml_body) > args.max_xml_bytes:
        payload.update(
            reason="too_large",
            error=f"sitemap XML exceeds --max-xml-bytes ({len(xml_body)} > {args.max_xml_bytes})",
        )
        _print_json(payload)
        return 1
    if args.xml_out:
        try:
            _write_bytes(_output_path(args.xml_out), xml_body)
        except OSError as exc:
            payload.update(
                reason="write_error",
                error=f"cannot write {args.xml_out}: {exc}",
            )
            _print_json(payload)
            return 2

    payload["xml_bytes"] = len(xml_body)
    try:
        root = ET.fromstring(xml_body)
    except ET.ParseError as exc:
        payload.update(
            reason="not_xml",
            error=str(exc),
            title=read_title(xml_body, getattr(response, "encoding", None)),
        )
        _print_json(payload)
        return 1

    root_name = _local_name(root.tag)
    if root_name == "html":
        payload.update(
            reason="not_xml",
            error="response is an HTML document, not a sitemap",
            title=read_title(xml_body, getattr(response, "encoding", None)),
            root=root_name,
        )
        _print_json(payload)
        return 1
    if root_name not in {"sitemapindex", "urlset"}:
        payload.update(
            reason="unsupported_sitemap_root",
            error=f"unsupported sitemap root: {root_name or 'unknown'}",
            root=root_name or None,
        )
        _print_json(payload)
        return 1

    locations = [
        element.text.strip()
        for element in root.iter()
        if _local_name(element.tag) == "loc" and element.text
    ]
    try:
        patterns = [re.compile(pattern) for pattern in args.patterns]
    except re.error as exc:
        payload.update(reason="invalid_pattern", error=str(exc))
        _print_json(payload)
        return 2

    limit = max(1, min(int(args.limit), MAX_SITEMAP_SAMPLES))
    matched = (
        [url for url in locations if any(pattern.search(url) for pattern in patterns)]
        if patterns
        else []
    )
    samples_source = matched if patterns else locations
    samples = [redact_text(url) for url in samples_source[:limit]]
    language_counts = Counter(
        prefix for prefix in (_url_language_prefix(url) for url in locations) if prefix
    )
    payload.update(
        ok=True,
        sitemap_type="index" if root_name == "sitemapindex" else "urlset",
        locations=len(locations),
        limit=limit,
        samples=samples,
        samples_truncated=len(samples_source) > limit,
        language_prefixes=dict(sorted(language_counts.items())),
    )
    if root_name == "sitemapindex":
        payload["children"] = len(locations)
        payload["child_samples"] = samples
    if patterns:
        payload["matches"] = len(matched)
        payload["matched_samples"] = samples
        payload["pattern_counts"] = [
            {
                "pattern": raw,
                "matches": sum(1 for url in locations if pattern.search(url)),
            }
            for raw, pattern in zip(args.patterns, patterns, strict=True)
        ]
    _print_json(payload)
    return 0


def cmd_inspect(args: argparse.Namespace) -> int:
    soup_module = _require("bs4", "inspect")
    path = Path(args.html).expanduser()
    if not path.is_file():
        _print_json(
            {
                "ok": False,
                "command": "inspect",
                "error": f"HTML file not found: {path}",
            }
        )
        return 2
    try:
        soup = soup_module.BeautifulSoup(path.read_bytes(), "lxml")
    except Exception as exc:  # noqa: BLE001 - parser error is user-facing
        _print_json(
            {
                "ok": False,
                "command": "inspect",
                "error": f"cannot parse {path}: {type(exc).__name__}: {exc}",
            }
        )
        return 2

    results: list[dict[str, Any]] = []
    for selector in args.selector:
        try:
            nodes = soup.select(selector)
        except Exception as exc:  # noqa: BLE001 - invalid selector is user-facing
            _print_json(
                {
                    "ok": False,
                    "command": "inspect",
                    "selector": selector,
                    "error": f"invalid selector: {type(exc).__name__}: {exc}",
                }
            )
            return 2
        limit = max(0, args.limit)
        matches: list[str] = []
        for node in nodes[:limit]:
            if args.attr:
                value = node.get(args.attr)
                if isinstance(value, (list, tuple)):
                    text = " ".join(str(part) for part in value)
                else:
                    text = str(value or "")
            else:
                text = node.get_text(" ", strip=True)
            matches.append(redact_text(text.strip())[: args.max_chars])
        results.append(
            {
                "selector": selector,
                "count": len(nodes),
                "matches": matches,
            }
        )

    _print_json({"ok": True, "command": "inspect", "html": str(path), "results": results})
    return 0


def cmd_attributes(args: argparse.Namespace) -> int:
    from .attribute_audit import inventory_html

    path = Path(args.html).expanduser()
    if not path.is_file():
        _print_json(
            {
                "ok": False,
                "command": "attributes",
                "error": f"HTML file not found: {path}",
            }
        )
        return 2
    try:
        body = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        _print_json(
            {
                "ok": False,
                "command": "attributes",
                "error": f"cannot read {path}: {exc}",
            }
        )
        return 2
    result = inventory_html(
        body,
        url=args.url or "",
        container_selector=args.container or "",
    )
    result["html"] = str(path)
    _print_json(result)
    return 0


_CHECK_LABEL_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _split_check_selector(raw: str) -> tuple[str, str]:
    """Accept ``label=selector`` but keep selectors containing ``=`` intact."""

    label, separator, selector = raw.partition("=")
    if separator and _CHECK_LABEL_RE.match(label.strip()):
        return label.strip(), selector.strip()
    value = raw.strip()
    return value, value


def _image_selector_from_checks(values: list[str] | None) -> str | None:
    for raw in values or []:
        _, selector = _split_check_selector(raw)
        if selector.lower().startswith("img"):
            return selector
    return None


def _wait_for_visible_images(
    page: Any, timeout_ms: int, selector: str | None = None
) -> bool:
    """Wait until the relevant product image has decoded pixels."""

    try:
        if selector:
            page.wait_for_function(
                """(selector) => {
                  const img = document.querySelector(selector);
                  return !img ||
                    (img.naturalWidth > 0 && img.naturalHeight > 0);
                }""",
                arg=selector,
                timeout=min(timeout_ms, 15000),
            )
        else:
            page.wait_for_function(
                """() => {
                  const images = Array.from(document.images).filter((img) => {
                    const rect = img.getBoundingClientRect();
                    return rect.width >= 80 && rect.height >= 80 &&
                      rect.bottom > 0 && rect.top < window.innerHeight;
                  });
                  return images.every(
                    (img) => img.naturalWidth > 0 && img.naturalHeight > 0
                  );
                }""",
                timeout=min(timeout_ms, 15000),
            )
    except Exception:  # noqa: BLE001 - screenshot can still be useful
        return False
    return True


def _capture_boxes(page: Any, values: list[str] | None) -> dict[str, Any]:
    boxes: dict[str, Any] = {}
    for raw in values or []:
        label, selector = _split_check_selector(raw)
        try:
            element = page.query_selector(selector)
            boxes[label] = element.bounding_box() if element else None
        except Exception as exc:  # noqa: BLE001 - diagnostic only
            boxes[label] = {"error": f"{type(exc).__name__}: {exc}"}
    return boxes


def _capture_screenshot(context: Any, page: Any, path: Path, args: argparse.Namespace) -> str:
    cdp_error = ""
    try:
        cdp = context.new_cdp_session(page)
        payload = cdp.send(
            "Page.captureScreenshot",
            {"format": "png", "captureBeyondViewport": False},
        )
        path.write_bytes(base64.b64decode(payload["data"]))
        return "cdp"
    except Exception as exc:  # noqa: BLE001 - fallback is intentional
        cdp_error = f"{type(exc).__name__}: {exc}"
    try:
        page.screenshot(
            path=str(path),
            full_page=False,
            animations="disabled",
            timeout=args.screenshot_timeout_ms,
        )
        return "page"
    except Exception as exc:
        raise RuntimeError(
            f"screenshot failed; cdp={cdp_error or 'unsupported'}; "
            f"page={type(exc).__name__}: {exc}"
        ) from exc


def _capture_image(
    context: Any,
    page: Any,
    out_dir: Path,
    args: argparse.Namespace,
    warnings: list[str],
) -> dict[str, Any] | None:
    image_url = str(args.image_url or "").strip()
    if not image_url and args.image_selector:
        try:
            element = page.query_selector(args.image_selector)
            if element is not None:
                source = element.get_attribute("src") or element.get_attribute("data-src")
                if source:
                    image_url = urljoin(page.url, source)
        except Exception as exc:  # noqa: BLE001 - optional diagnostics
            warnings.append(f"image selector failed: {type(exc).__name__}: {exc}")

    if image_url:
        try:
            response = context.request.get(
                image_url, timeout=args.image_timeout_ms
            )
            if response.ok:
                body = response.body()
                suffix = suffix_for_content_type(
                    response.headers.get("content-type") or "",
                    image_url,
                )
                name = image_file_name(args.image_name, suffix)
                path = out_dir / name
                _write_bytes(path, body)
                return {
                    "file": name,
                    "source_url": redact_text(image_url),
                    "mode": "original",
                    "bytes": len(body),
                    "content_type": response.headers.get("content-type"),
                }
            warnings.append(
                f"image request returned {response.status}: {redact_text(image_url)}"
            )
        except Exception as exc:  # noqa: BLE001 - fall back to rendered element
            warnings.append(
                f"image download failed: {type(exc).__name__}: "
                f"{redact_text(str(exc))}"
            )

    if args.image_selector:
        try:
            element = page.query_selector(args.image_selector)
            if element is not None and element.bounding_box() is not None:
                name = image_file_name(args.image_name, ".png")
                path = out_dir / name
                element.screenshot(path=str(path), timeout=args.screenshot_timeout_ms)
                warnings.append("product image captured as rendered element")
                return {
                    "file": name,
                    "source_url": redact_text(image_url) if image_url else "",
                    "mode": "rendered",
                    "bytes": path.stat().st_size,
                    "content_type": "image/png",
                }
        except Exception as exc:  # noqa: BLE001 - report the missing image
            warnings.append(
                f"rendered image capture failed: {type(exc).__name__}: {exc}"
            )

    warnings.append("no product image captured; pass --image-url or --image-selector")
    return None


def cmd_capture(args: argparse.Namespace) -> int:
    width, height = parse_viewport(args.viewport)
    screenshot_name = safe_output_name(
        args.screenshot_name, default="product-viewport.png"
    )
    if Path(screenshot_name).suffix.lower() not in IMAGE_SUFFIXES:
        screenshot_name += ".png"
    out_dir = _output_path(args.out)

    try:
        from playwright.sync_api import sync_playwright
    except ModuleNotFoundError:
        _print_json(
            {
                "ok": False,
                "command": "capture",
                "error": (
                    "capture requires playwright; run this command with the build "
                    "Python recorded in ../input/runtime.json"
                ),
            }
        )
        return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    blocked: dict[str, int] = {}
    target_origin = urlsplit(args.url).netloc
    screenshot_path = out_dir / screenshot_name

    try:
        with sync_playwright() as playwright:
            launch_args: dict[str, Any] = {"headless": not args.headful}
            if args.proxy:
                launch_args["proxy"] = {"server": args.proxy}
            browser = playwright.chromium.launch(**launch_args)
            try:
                context = browser.new_context(
                    viewport={"width": width, "height": height},
                    user_agent=args.user_agent,
                    locale=args.locale or None,
                    ignore_https_errors=args.ignore_https_errors,
                )
                page = context.new_page()
                page.set_default_timeout(args.timeout_ms)

                def route_handler(route: Any) -> None:
                    request = route.request
                    if request.resource_type == "font" and not args.allow_fonts:
                        blocked["font"] = blocked.get("font", 0) + 1
                        route.abort()
                        return
                    if (
                        args.block_third_party
                        and urlsplit(request.url).netloc != target_origin
                    ):
                        blocked["third_party"] = blocked.get("third_party", 0) + 1
                        route.abort()
                        return
                    route.continue_()

                page.route("**/*", route_handler)
                page.goto(args.url, wait_until="commit", timeout=args.timeout_ms)
                with contextlib.suppress(Exception):
                    page.wait_for_load_state(
                        "load", timeout=min(args.timeout_ms, 30000)
                    )
                if args.wait_selector:
                    page.wait_for_selector(args.wait_selector, timeout=args.timeout_ms)
                for selector in args.dismiss_selector:
                    with contextlib.suppress(Exception):
                        element = page.query_selector(selector)
                        if element is not None and element.is_visible():
                            element.click(timeout=3000)
                            page.wait_for_timeout(200)
                page.wait_for_timeout(args.settle_ms)
                page.evaluate("window.scrollTo(0, 0)")
                page.wait_for_timeout(200)
                wait_image = args.image_selector or _image_selector_from_checks(
                    args.check_selector
                )
                if not _wait_for_visible_images(page, args.timeout_ms, wait_image):
                    warnings.append(
                        "visible images did not finish loading before screenshot"
                    )

                boxes = _capture_boxes(page, args.check_selector)
                screenshot_mode = _capture_screenshot(
                    context, page, screenshot_path, args
                )
                product_image = _capture_image(
                    context, page, out_dir, args, warnings
                )
                payload = {
                    "ok": product_image is not None
                    or bool(args.allow_missing_image),
                    "command": "capture",
                    "url": args.url,
                    "final_url": page.url,
                    "title": page.title(),
                    "viewport": {"width": width, "height": height},
                    "screenshot": {
                        "file": screenshot_name,
                        "mode": screenshot_mode,
                        "bytes": screenshot_path.stat().st_size,
                    },
                    "product_image": product_image,
                    "boxes": boxes,
                    "blocked": blocked,
                    "warnings": warnings,
                    "completed_at": datetime.now(UTC).isoformat(),
                }
                (out_dir / "capture.json").write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
                _print_json(payload)
                return 0 if payload["ok"] else 1
            finally:
                browser.close()
    except SystemExit:
        raise
    except Exception as exc:  # noqa: BLE001 - report one actionable error
        _print_json(
            {
                "ok": False,
                "command": "capture",
                "url": args.url,
                "warnings": warnings,
                "blocked": blocked,
                "error": redact_text(f"{type(exc).__name__}: {exc}"),
            }
        )
        return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="probe.py",
        description=(
            "Host-provided build workspace helper for fetching samples, "
            "inspecting sitemaps and saved HTML, probing source candidates, "
            "inventorying attributes and capturing visual evidence."
        ),
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="show the full traceback for unexpected errors",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    fetch = subparsers.add_parser(
        "fetch",
        help="download one URL and save raw bytes or rendered HTML",
    )
    fetch.add_argument("--url", required=True)
    fetch.add_argument("--out", required=True, help="output HTML file")
    fetch.add_argument(
        "--engine",
        choices=["static", "browser"],
        default="static",
        help="static requests (default) or Chromium-rendered DOM",
    )
    fetch.add_argument(
        "--wait-selector",
        default=None,
        help="browser engine: wait for this selector before saving",
    )
    fetch.add_argument(
        "--settle-ms",
        type=int,
        default=1500,
        help="browser engine: extra wait after load (default 1500 ms)",
    )
    fetch.add_argument("--locale", default=None, help="browser locale, e.g. es-ES")
    fetch.add_argument("--timeout-ms", type=int, default=60000)
    fetch.add_argument("--proxy", default=None)
    fetch.add_argument("--timeout", type=float, default=45.0)
    fetch.add_argument("--max-bytes", type=int, default=MAX_FETCH_BYTES)
    fetch.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    fetch.add_argument(
        "--header",
        action="append",
        default=[],
        help="extra request header in 'Name: value' form; repeatable",
    )
    fetch.set_defaults(handler=cmd_fetch)

    sitemap = subparsers.add_parser(
        "sitemap", help="inspect a sitemap XML or .xml.gz without hand-written parsing"
    )
    sitemap.add_argument("--url", required=True)
    sitemap.add_argument(
        "--engine",
        choices=["static", "stealth", "browser"],
        default="static",
        help=(
            "static requests (default), Scrapling stealth for challenge sites, "
            "or Chromium browser context for WAF-blocked documents"
        ),
    )
    sitemap.add_argument(
        "--warm-url",
        default=None,
        help="page URL opened first to pass a challenge; defaults to the origin for .gz",
    )
    sitemap.add_argument(
        "--profile-dir",
        default="stealth-profile",
        help="persistent profile directory for --engine stealth (kept after the probe)",
    )
    sitemap.add_argument("--headful", action="store_true")
    sitemap.add_argument("--real-chrome", action="store_true")
    sitemap.add_argument("--timeout-ms", type=int, default=240000)
    sitemap.add_argument("--locale", default=None)
    sitemap.add_argument("--out", default=None, help="optional raw response file")
    sitemap.add_argument(
        "--xml-out", default=None, help="optional decompressed XML file"
    )
    sitemap.add_argument(
        "--pattern",
        action="append",
        default=[],
        dest="patterns",
        help="regex matched against each full loc URL; repeatable",
    )
    sitemap.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_SITEMAP_SAMPLES,
        help=f"samples per result (default {DEFAULT_SITEMAP_SAMPLES}, max {MAX_SITEMAP_SAMPLES})",
    )
    sitemap.add_argument("--max-bytes", type=int, default=MAX_FETCH_BYTES)
    sitemap.add_argument(
        "--max-xml-bytes", type=int, default=MAX_SITEMAP_XML_BYTES
    )
    sitemap.add_argument("--proxy", default=None)
    sitemap.add_argument("--timeout", type=float, default=45.0)
    sitemap.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    sitemap.add_argument(
        "--header",
        action="append",
        default=[],
        help="extra request header in 'Name: value' form; repeatable",
    )
    sitemap.set_defaults(handler=cmd_sitemap)

    inspect = subparsers.add_parser(
        "inspect", help="query a saved HTML page with CSS selectors"
    )
    inspect.add_argument("--html", required=True)
    inspect.add_argument(
        "--selector",
        action="append",
        required=True,
        help="CSS selector; repeatable",
    )
    inspect.add_argument("--attr", default=None, help="return this attribute instead of text")
    inspect.add_argument("--limit", type=int, default=5, help="matches per selector")
    inspect.add_argument("--max-chars", type=int, default=500)
    inspect.set_defaults(handler=cmd_inspect)

    attributes = subparsers.add_parser(
        "attributes",
        help="inventory visible option groups, tables and key/value specs in saved HTML",
    )
    attributes.add_argument("--html", required=True)
    attributes.add_argument("--url", default="", help="page URL for the report")
    attributes.add_argument(
        "--container",
        default="",
        help="CSS container selector; defaults to the product/main area",
    )
    attributes.set_defaults(handler=cmd_attributes)

    capture = subparsers.add_parser(
        "capture", help="capture a product screenshot and image with Playwright"
    )
    capture.add_argument("--url", required=True)
    capture.add_argument("--out", default=DEFAULT_CAPTURE_DIR)
    capture.add_argument("--viewport", default=DEFAULT_VIEWPORT)
    capture.add_argument("--wait-selector", default=None)
    capture.add_argument("--check-selector", action="append", default=[])
    capture.add_argument("--dismiss-selector", action="append", default=[])
    capture.add_argument("--image-url", default=None)
    capture.add_argument("--image-selector", default=None)
    capture.add_argument("--image-timeout-ms", type=int, default=30000)
    capture.add_argument("--screenshot-name", default="product-viewport.png")
    capture.add_argument("--image-name", default="product-image")
    capture.add_argument("--proxy", default=None)
    capture.add_argument("--locale", default=None)
    capture.add_argument("--user-agent", default=DEFAULT_USER_AGENT)
    capture.add_argument("--headful", action="store_true")
    capture.add_argument("--block-third-party", action="store_true")
    capture.add_argument("--allow-fonts", action="store_true")
    capture.add_argument("--ignore-https-errors", action="store_true")
    capture.add_argument("--allow-missing-image", action="store_true")
    capture.add_argument("--timeout-ms", type=int, default=90000)
    capture.add_argument("--screenshot-timeout-ms", type=int, default=15000)
    capture.add_argument("--settle-ms", type=int, default=1200)
    capture.set_defaults(handler=cmd_capture)

    from .build_source_probe import add_sources_parser

    add_sources_parser(subparsers)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        return 0
    except SystemExit:
        raise
    except Exception as exc:
        if args.debug:
            raise
        _print_json(
            {
                "ok": False,
                "command": args.command,
                "error": redact_text(f"{type(exc).__name__}: {exc}"),
            }
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
