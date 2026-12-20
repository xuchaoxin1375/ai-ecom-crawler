"""SPEC-167/168. Separate browser launch changes from cross-task reuse."""

from __future__ import annotations

import argparse
import asyncio
import json
import socket
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import psutil
import yaml
from patchright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
from ecom_crawler import execution
from ecom_crawler.executor.selector import to_playwright_selector
from ecom_crawler.runtime import browser, runner
from ecom_crawler.runtime import worker as worker_module
from ecom_crawler.runtime.fetcher import is_document_url
from ecom_crawler.runtime.models import FetchResult
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.telemetry import (
    RequestRecorder,
    request_proxy_label,
    utc_now_ms,
)
from tests import test_browser_actions as fixture
from tests.support import serve_http_fixture

TASK_PAGES = (
    ("reuse-a", "listing-a.html", "a", "set"),
    ("reuse-b", "listing-b.html", "b", "probe"),
    ("reuse-c", "listing-c.html", "c", "probe"),
)
REUSE = "async_actor"
FRESH = "async_fresh"
FULL_REUSE = "full_actor"
FULL_FRESH = "full_fresh"
STRATEGIES = ("baseline", FRESH, REUSE, FULL_FRESH, FULL_REUSE)


def elapsed(start: float) -> float:
    return round(1000 * (time.perf_counter() - start), 1)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def listing_html(name: str, mode: str) -> str:
    script = f"""<script src="/cached.js"></script>
<script>
(function () {{
  const task = {json.dumps(name)};
  const mode = {json.dumps(mode)};
  if (mode === 'set') {{
    document.cookie = 'owner=' + task + '; path=/';
    localStorage.setItem('owner', task);
    sessionStorage.setItem('owner', task);
  }}
  const params = new URLSearchParams();
  params.set('task', task);
  params.set('mode', mode);
  params.set('cookie', document.cookie);
  params.set('local', localStorage.getItem('owner') || '');
  params.set('session', sessionStorage.getItem('owner') || '');
  params.set('token', window.sharedToken || '');
  fetch('/state?' + params.toString(), {{keepalive: true}});
}})();
</script>
"""
    return fixture.LISTING_MORE_HTML.replace("<html><body>", "<html><body>\n" + script, 1)


@contextmanager
def server_context() -> Iterator[tuple[str, list[str], list[dict[str, str]], list[int]]]:
    requests: list[str] = []
    states: list[dict[str, str]] = []
    cache_hits = [0]

    class QuietServer(ThreadingHTTPServer):
        def handle_error(self, request: Any, client_address: Any) -> None:
            import sys as _sys

            if isinstance(_sys.exc_info()[1], ConnectionResetError):
                return
            super().handle_error(request, client_address)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            requests.append(self.path)
            parsed = urlsplit(self.path)
            path = parsed.path
            base = f"http://127.0.0.1:{self.server.server_port}"  # type: ignore[attr-defined]
            content_type = "text/html; charset=utf-8"
            extra_headers: list[tuple[str, str]] = []
            if path == "/listing-a.html":
                body = listing_html("a", "set").encode("utf-8")
            elif path == "/listing-b.html":
                body = listing_html("b", "probe").encode("utf-8")
            elif path == "/listing-c.html":
                body = listing_html("c", "probe").encode("utf-8")
            elif path == "/probe":
                body = b"<html><body>cache control</body></html>"
            elif path == "/cached.js":
                cache_hits[0] += 1
                body = f'window.sharedToken = "hit-{cache_hits[0]}";'.encode()
                content_type = "application/javascript"
                extra_headers.append(("Cache-Control", "public, max-age=3600"))
            elif path == "/state":
                query = parse_qs(parsed.query, keep_blank_values=True)
                states.append({key: values[0] for key, values in query.items()})
                body = b"ok"
                content_type = "text/plain"
            elif path.startswith("/p") and path.endswith(".html"):
                try:
                    index = int(path[2:-5])
                except ValueError:
                    index = 1
                body = fixture.product_html(index).replace(
                    "https://fixture.test", base
                ).encode("utf-8")
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for header, value in extra_headers:
                self.send_header(header, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = QuietServer(("127.0.0.1", 0), Handler)
    with serve_http_fixture(server):
        yield f"http://127.0.0.1:{server.server_address[1]}", requests, states, cache_hits


def make_rule(root: Path, base: str, page: str) -> Path:
    text = fixture.RULE_TEMPLATE.replace("__BASE__", base).replace(
        "listing-more.html", page
    )
    rule = yaml.safe_load(text)
    rule["discovery"]["sources"][0]["advance"]["settle_ms"] = 0
    path = root / f"rule-{page}.yaml"
    path.write_text(yaml.safe_dump(rule), encoding="utf-8")
    return path


def pool_config(base: str) -> browser.BrowserConfig:
    rule = yaml.safe_load(fixture.RULE_TEMPLATE.replace("__BASE__", base))
    return browser.BrowserConfig.from_fetch(rule["fetch"])


def actor_launch_args(config: browser.BrowserConfig) -> list[str]:
    args = [
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-background-networking",
        "--disable-default-apps",
        "--disable-sync",
        "--disable-component-update",
        "--disable-dev-shm-usage",
        "--metrics-recording-only",
        "--window-size=1280,900",
    ]
    if config.launch.locale:
        args.extend(
            [f"--lang={config.launch.locale}", f"--accept-lang={config.launch.locale}"]
        )
    if config.launch.user_agent:
        args.append(f"--user-agent={config.launch.user_agent}")
    args.extend(config.launch.extra_flags)
    return args


async def _block_heavy_resources(route: Any) -> None:
    if route.request.resource_type in {"image", "font", "media"}:
        await route.abort()
    else:
        await route.continue_()


class BrowserPoolFetcher:
    """Synchronous task-thread facade over an async browser-actor session."""

    engine = "browser"
    thread_affine = True

    def __init__(
        self,
        base: browser.BrowserFetcher,
        actor: AsyncBrowserActor,
        task_metrics: dict[str, Any],
    ) -> None:
        self.config = base.config
        self.limiter = base.limiter
        self.task_id = base.task_id
        self.max_attempts = base.max_attempts
        self.backoff_ms = base.backoff_ms
        self.recorder = base.recorder
        self.actor = actor
        self.task_metrics = task_metrics
        self.requests = 0
        self.retries = 0
        self._session: str | None = None
        self._launched = False

    @property
    def browser_launched(self) -> bool:
        return self._launched

    def describe(self) -> dict[str, Any]:
        return {
            "engine": "browser",
            "thread_affine": True,
            "engines_used": ["browser"] if self._launched else [],
            "browser_launched": self._launched,
            "browser_headless": self.config.launch.headless,
            "browser_binary": "chromium",
            "browser_version": self.actor.version,
            "browser_pid": self.actor.browser_pid,
            "browser_profile": self.config.profile_name,
        }

    def _ensure_session(self) -> str:
        if self._session is not None:
            return self._session
        started = time.perf_counter()
        self._session = self.actor.open_session(self.task_id, self.config.page)
        opened = elapsed(started)
        self.task_metrics["context_create_ms"].append(opened)
        self.task_metrics["launch_ms"].append(opened)
        self.task_metrics["navigation_start"] = time.perf_counter()
        self._launched = True
        return self._session

    def get(self, url: str, *, item_type: str | None = None) -> FetchResult:
        return self._fetch(url, item_type=item_type)

    def get_listing(
        self,
        url: str,
        *,
        advance: dict[str, Any],
        item_selector: Any | None = None,
        item_type: str | None = None,
    ) -> FetchResult:
        return self._fetch(
            url,
            item_type=item_type,
            advance=advance,
            item_selector=item_selector,
        )

    def _options_for(self, item_type: str | None) -> browser.PageOptions:
        if item_type and item_type in self.config.page_by_type:
            return self.config.page_by_type[item_type]
        return self.config.page

    def _fetch(
        self,
        url: str,
        *,
        item_type: str | None = None,
        advance: dict[str, Any] | None = None,
        item_selector: Any | None = None,
    ) -> FetchResult:
        options = self._options_for(item_type)
        session = self._ensure_session()
        last_error = ""
        last_duration_ms = 0.0
        for attempt in range(1, self.max_attempts + 1):
            if self.limiter is not None:
                self.limiter.wait(url)
            self.requests += 1
            if attempt > 1:
                self.retries += 1
            started_at = utc_now_ms()
            started = time.perf_counter()
            try:
                payload = self.actor.fetch(
                    session, url, options, advance, item_selector
                )
                duration_ms = round((time.monotonic() - started) * 1000, 1)
                if advance is not None:
                    advance_ms = float(payload.get("advance_ms", 0.0))
                    navigation_start = self.task_metrics.get("navigation_start")
                    if navigation_start is not None:
                        self.task_metrics["first_navigation_ms"].append(
                            round(elapsed(navigation_start) - advance_ms, 1)
                        )
                        self.task_metrics["navigation_start"] = None
                    self.task_metrics["advance_ms"].append(round(advance_ms, 1))
            except Exception as exc:  # noqa: BLE001 - transport boundary
                last_error = f"{type(exc).__name__}: {exc}"
                last_duration_ms = round((time.perf_counter() - started) * 1000, 1)
                self._record_request(
                    started_at,
                    url,
                    item_type,
                    attempt,
                    0,
                    started,
                    error=last_error,
                )
                if attempt < self.max_attempts:
                    time.sleep(min(self.backoff_ms / 1000 * (2 ** (attempt - 1)), 5.0))
                continue
            result = FetchResult(
                status=int(payload["status"]),
                url=str(payload["url"]),
                body=bytes(payload["body"]),
                meta={
                    "engine": "browser",
                    "duration_ms": duration_ms,
                    "proxy": request_proxy_label(self.config.launch.proxy),
                    **dict(payload.get("meta") or {}),
                },
            )
            self._record_request(
                started_at,
                url,
                item_type,
                attempt,
                result.status,
                started,
                bytes_=len(result.body or b""),
                error=result.error or "",
            )
            return result
        return FetchResult(
            status=0,
            url=url,
            error=last_error,
            meta={
                "engine": "browser",
                "duration_ms": last_duration_ms,
                "proxy": request_proxy_label(self.config.launch.proxy),
            },
        )

    def _record_request(
        self,
        started_at: str,
        url: str,
        item_type: str | None,
        attempt: int,
        status: int,
        started: float,
        *,
        bytes_: int = 0,
        error: str = "",
    ) -> None:
        if self.recorder is None:
            return
        payload: dict[str, Any] = {
            "ts": started_at,
            "attempt": attempt,
            "engine": self.engine,
            "proxy": request_proxy_label(self.config.launch.proxy),
            "url": url,
            "status": status,
            "duration_ms": round((time.monotonic() - started) * 1000, 1),
            "bytes": bytes_,
        }
        if item_type:
            payload["item_type"] = item_type
        if error:
            payload["error"] = error[:300]
        self.recorder.record(payload)

    def close(self) -> None:
        session, self._session = self._session, None
        if session is None:
            return
        started = time.perf_counter()
        closed = self.actor.close_session(session)
        total = elapsed(started)
        self.task_metrics["context_close_ms"].append(closed)
        self.task_metrics["close_ms"].append(total)
        self.actor.report["pool"]["context_close_ms"].append(closed)
        self.actor.report["contexts_closed"] += 1


class AsyncBrowserActor:
    """Own one asyncio loop, Playwright driver and browser on a dedicated thread."""

    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self._run_loop, name="browser-actor", daemon=True
        )
        self.thread.start()
        self.playwright: Any = None
        self.browser: Any = None
        self.version = ""
        self.browser_pid: int | None = None
        self.sessions: dict[str, dict[str, Any]] = {}
        self.next_session = 0
        self.closed = False
        self.leaked_closed = 0

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_forever()
        finally:
            self.loop.close()

    def call(self, coro: Any, timeout: float = 120.0) -> Any:
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout=timeout)

    def _record_browser(self) -> None:
        # Only the browser parent owns the profile. Renderer flags may repeat it.
        for proc in psutil.Process().children(recursive=True):
            try:
                args = proc.cmdline()
                if any(arg.startswith("--type=") for arg in args):
                    continue
                profile = next(
                    (arg.split("=", 1)[1] for arg in args if arg.startswith("--user-data-dir=")),
                    None,
                )
                if profile and "chrom" in proc.name().lower():
                    self.browser_pid = proc.pid
                    self.report["pool"]["profile_dirs"].append(profile)
                    self.report["binaries"].append([proc.exe(), self.version])
                    return
            except psutil.NoSuchProcess:
                continue
        raise AssertionError("could not identify actor browser and profile")

    def start(self, config: browser.BrowserConfig) -> None:
        started = time.perf_counter()
        timings = self.call(self._start_async(config))
        self.report["pool"]["launch_ms"].append(elapsed(started))
        self.report["pool"]["playwright_start_ms"].append(timings["playwright_start_ms"])
        self.report["pool"]["browser_launch_ms"].append(timings["browser_launch_ms"])
        self._record_browser()

    async def _start_async(self, config: browser.BrowserConfig) -> dict[str, float]:
        started = time.perf_counter()
        self.playwright = await async_playwright().start()
        started_browser = time.perf_counter()
        kwargs: dict[str, Any] = {
            "headless": config.launch.headless,
            "args": actor_launch_args(config),
        }
        if self.report["strategy"] in {FULL_REUSE, FULL_FRESH}:
            kwargs["executable_path"] = self.playwright.chromium.executable_path
        elif config.launch.executable_path:
            kwargs["executable_path"] = config.launch.executable_path
        if config.launch.proxy:
            kwargs["proxy"] = {"server": config.launch.proxy}
        self.browser = await self.playwright.chromium.launch(**kwargs)
        launched = time.perf_counter()
        self.version = str(self.browser.version)
        return {
            "playwright_start_ms": round((started_browser - started) * 1000, 1),
            "browser_launch_ms": round((launched - started_browser) * 1000, 1),
        }

    def open_session(
        self, task_id: str, options: browser.PageOptions
    ) -> str:
        self.next_session += 1
        session_id = f"{task_id}:{self.next_session}"
        self.call(self._open_session_async(session_id, options))
        return session_id

    async def _open_session_async(
        self, session_id: str, options: browser.PageOptions
    ) -> None:
        check(self.browser is not None, "browser actor is not started")
        context = await self.browser.new_context()
        page = await context.new_page()
        page.set_default_timeout(options.timeout_ms)
        page.set_default_navigation_timeout(options.timeout_ms)
        if options.disable_resources:
            await page.route("**/*", _block_heavy_resources)
        self.sessions[session_id] = {
            "context": context,
            "page": page,
            "options": options,
        }

    def close_session(self, session_id: str) -> float:
        return float(self.call(self._close_session_async(session_id)))

    async def _close_session_async(self, session_id: str) -> float:
        session = self.sessions.pop(session_id, None)
        if session is None:
            return 0.0
        started = time.perf_counter()
        page, context = session["page"], session["context"]
        await page.close()
        await context.close()
        check(page.is_closed(), "page still open after close")
        check(context not in self.browser.contexts, "browser still owns closed context")
        return round((time.perf_counter() - started) * 1000, 1)

    def fetch(
        self,
        session_id: str,
        url: str,
        options: browser.PageOptions,
        advance: dict[str, Any] | None,
        item_selector: Any | None,
    ) -> dict[str, Any]:
        return self.call(
            self._fetch_async(session_id, url, options, advance, item_selector)
        )

    async def _fetch_async(
        self,
        session_id: str,
        url: str,
        options: browser.PageOptions,
        advance: dict[str, Any] | None,
        item_selector: Any | None,
    ) -> dict[str, Any]:
        session = self.sessions[session_id]
        context, page = session["context"], session["page"]
        if advance is None and is_document_url(url):
            response = await context.request.get(
                url, timeout=options.timeout_ms, headers={"Accept": "*/*"}
            )
            body = await response.body()
            headers = dict(getattr(response, "headers", {}) or {})
            status = int(getattr(response, "status", 0) or 0)
            title = browser._response_title(bytes(body))
            meta: dict[str, Any] = {
                "engine": "browser",
                "content_type": str(
                    headers.get("content-type") or headers.get("Content-Type") or ""
                ),
            }
            if browser.is_challenge_title(title) or (
                status in {403, 429, 503}
                and browser.header_marks_challenge(headers)
            ):
                meta["challenge_suspected"] = True
                meta["challenge_title"] = title[:200]
            return {
                "status": status,
                "url": str(getattr(response, "url", url)),
                "body": bytes(body),
                "meta": meta,
            }
        goto_started = time.perf_counter()
        response = await page.goto(
            url, wait_until=options.wait_until, timeout=options.timeout_ms
        )
        final_url = str(page.url)
        if final_url.startswith("chrome-error://"):
            return {
                "status": 0,
                "url": url,
                "body": b"",
                "meta": {"engine": "browser", "error": f"browser error page: {final_url}"},
            }
        status = int(getattr(response, "status", 0) or 0) if response is not None else 0
        if options.wait_selector:
            await page.wait_for_selector(
                options.wait_selector,
                state=options.wait_selector_state,
                timeout=options.timeout_ms,
            )
        if options.network_idle:
            try:
                await page.wait_for_load_state(
                    "networkidle", timeout=options.network_idle_timeout_ms
                )
            except Exception:  # noqa: BLE001 - optional wait
                browser.logger.debug("network idle wait timed out", exc_info=True)
        if options.wait_ms:
            await page.wait_for_timeout(options.wait_ms)
        meta = {"engine": "browser"}
        advance_ms = 0.0
        if advance:
            advance_started = time.perf_counter()
            meta["advance"] = await self._advance_listing_async(
                page, advance, item_selector
            )
            advance_ms = (time.perf_counter() - advance_started) * 1000
        body = (await page.content()).encode("utf-8")
        title_after = await page.title()
        if browser.is_challenge_title(title_after):
            meta["challenge_suspected"] = True
        return {
            "status": status,
            "url": final_url,
            "body": body,
            "meta": meta,
            "advance_ms": advance_ms,
            "goto_ms": (time.perf_counter() - goto_started) * 1000,
        }

    async def _advance_listing_async(
        self,
        page: Any,
        advance: dict[str, Any],
        item_selector: Any | None,
    ) -> dict[str, Any]:
        advance_type = str(advance.get("type", ""))
        selector_value = (
            item_selector
            if item_selector not in (None, "")
            else advance.get("item_selector")
        )
        settle_ms = browser._non_negative_int(advance.get("settle_ms"), 1000)
        no_new_stop = max(1, browser._positive_int(advance.get("no_new_stop"), 2))
        if advance_type == "load_more":
            max_steps = max(
                1, min(browser._positive_int(advance.get("max_clicks"), 10), 50)
            )
        else:
            max_steps = max(
                1, min(browser._positive_int(advance.get("max_scrolls"), 10), 50)
            )
        stats: dict[str, Any] = {
            "type": advance_type,
            "steps": 0,
            "items": 0,
            "stop": "MAX_STEPS",
            "max_steps": max_steps,
            "start_url": str(page.url),
            "final_url": str(page.url),
            "url_changes": 0,
            "urls": [],
        }
        if not selector_value:
            stats["stop"] = "MISSING_ITEM_SELECTOR"
            return stats
        try:
            selector = to_playwright_selector(
                selector_value, "discovery.sources[].advance.item_selector"
            )
        except Exception as exc:  # noqa: BLE001 - selector contract boundary
            stats["stop"] = "INVALID_ITEM_SELECTOR"
            stats["detail"] = f"{type(exc).__name__}: {exc}"
            return stats
        try:
            previous = int(await page.locator(selector).count())
        except Exception as exc:  # noqa: BLE001 - invalid selector boundary
            stats["stop"] = "INVALID_ITEM_SELECTOR"
            stats["detail"] = f"{type(exc).__name__}: {exc}"
            return stats
        stats["items"] = previous
        stalls = 0
        for step in range(max_steps):
            try:
                if advance_type == "load_more":
                    if not await self._click_load_more_async(page, advance):
                        stats["stop"] = "BUTTON_GONE"
                        self._record_advance_url(page, stats)
                        break
                elif not await self._scroll_once_async(page, advance):
                    stats["stop"] = "SCROLL_FAILED"
                    self._record_advance_url(page, stats)
                    break
            except Exception as exc:  # noqa: BLE001 - action boundary
                stats["stop"] = "ACTION_FAILED"
                stats["detail"] = f"{type(exc).__name__}: {exc}"
                self._record_advance_url(page, stats)
                break
            stats["steps"] = step + 1
            if settle_ms:
                await page.wait_for_timeout(settle_ms)
            self._record_advance_url(page, stats)
            try:
                current = int(await page.locator(selector).count())
            except Exception as exc:  # noqa: BLE001 - page may be navigating
                stats["stop"] = "INVALID_ITEM_SELECTOR"
                stats["detail"] = f"{type(exc).__name__}: {exc}"
                break
            stats["items"] = current
            if current > previous:
                previous = current
                stalls = 0
            else:
                stalls += 1
                if stalls >= no_new_stop:
                    stats["stop"] = "NO_NEW_ITEMS"
                    break
        self._record_advance_url(page, stats)
        return stats

    def _record_advance_url(self, page: Any, stats: dict[str, Any]) -> None:
        current = str(page.url)
        stats["final_url"] = current
        if current == stats["start_url"]:
            return
        urls = stats["urls"]
        if current not in urls and len(urls) < 10:
            urls.append(current)
            stats["url_changes"] = len(urls)

    async def _click_load_more_async(
        self, page: Any, advance: dict[str, Any]
    ) -> bool:
        selector_value = advance.get("button_selector")
        if not selector_value:
            return False
        selector = to_playwright_selector(
            selector_value, "discovery.sources[].advance.button_selector"
        )
        locator = page.locator(selector)
        if await locator.count() == 0:
            return False
        button = locator.first
        if not await button.is_enabled():
            return False
        await button.click()
        return True

    async def _scroll_once_async(self, page: Any, advance: dict[str, Any]) -> bool:
        mode = str(advance.get("mode", "auto")).strip().lower()
        if mode not in {"auto", "scroll", "wheel"}:
            mode = "auto"
        container_value = advance.get("container")
        if container_value:
            container = to_playwright_selector(
                container_value, "discovery.sources[].advance.container"
            )
            locator = page.locator(container)
            if await locator.count() == 0:
                return False
            target = locator.first
            if mode == "wheel":
                box = await target.bounding_box()
                if not box:
                    return False
                await page.mouse.move(
                    box["x"] + box["width"] / 2,
                    box["y"] + box["height"] / 2,
                )
                await page.mouse.wheel(0, 2000)
            else:
                await target.evaluate("el => { el.scrollTop = el.scrollHeight; }")
            return True
        if mode == "wheel":
            viewport = page.viewport_size or {"width": 1280, "height": 720}
            await page.mouse.move(viewport["width"] / 2, viewport["height"] / 2)
            await page.mouse.wheel(0, 2000)
        else:
            await page.evaluate(
                "() => window.scrollTo(0, document.body.scrollHeight)"
            )
        return True

    async def probe_cache(self, base: str) -> list[str]:
        # Routing disables HTTP caching. Use un-routed contexts and prove a
        # same-context hit before attributing a new request to isolation.
        tokens = []
        for loads in (2, 1):
            context = await self.browser.new_context()
            try:
                page = await context.new_page()
                await page.goto(base + "/probe")
                for _ in range(loads):
                    tokens.append(await page.evaluate("fetch('/cached.js').then(r => r.text())"))
            finally:
                await context.close()
        return tokens

    def open_leaked_context(self) -> None:
        self.call(self._open_leaked_async())

    async def _open_leaked_async(self) -> None:
        check(self.browser is not None, "browser actor is not started")
        context = await self.browser.new_context()
        page = await context.new_page()
        self.sessions["leaked"] = {"context": context, "page": page}

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        started = time.perf_counter()
        try:
            metrics = self.call(self._close_async())
            self.report["pool"]["browser_close_ms"].append(metrics["browser_close_ms"])
            self.report["pool"]["playwright_stop_ms"].append(metrics["playwright_stop_ms"])
            self.report["pool"]["leaked_contexts_closed"].append(metrics["leaked"])
        finally:
            self.loop.call_soon_threadsafe(self.loop.stop)
            self.thread.join(timeout=5)
            check(not self.thread.is_alive() and self.loop.is_closed(), "actor loop still running")
        self.report["pool"]["close_total_ms"].append(elapsed(started))

    async def _close_async(self) -> dict[str, Any]:
        leaked = len(self.sessions)
        try:
            for session_id in list(self.sessions):
                await self._close_session_async(session_id)
            if self.browser is not None:
                check(not self.browser.contexts, "untracked browser contexts remain")
            self.leaked_closed = leaked
        finally:
            browser_started = time.perf_counter()
            try:
                if self.browser is not None:
                    await self.browser.close()
            finally:
                browser_closed = time.perf_counter()
                if self.playwright is not None:
                    await self.playwright.stop()
        stopped = time.perf_counter()
        return {
            "leaked": leaked,
            "browser_close_ms": round((browser_closed - browser_started) * 1000, 1),
            "playwright_stop_ms": round((stopped - browser_closed) * 1000, 1),
        }


@contextmanager
def pooled_fetcher(
    actor: AsyncBrowserActor,
    report: dict[str, Any],
    context: worker_module.FetcherContext,
) -> Iterator[Any]:
    recorder = RequestRecorder(
        Path(context.out_root) / context.task.task_id / "requests.ndjson"
    )
    try:
        base = worker_module._make_browser(context, recorder)
        fetcher = BrowserPoolFetcher(
            base, actor, report["tasks"][context.task.task_id]
        )
        try:
            yield fetcher
        finally:
            fetcher.close()
    finally:
        recorder.close()


def wait_state(
    states: list[dict[str, str]], task: str, timeout: float = 2.0
) -> dict[str, str]:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        for state in states:
            if state.get("task") == task:
                return state
        time.sleep(0.02)
    raise AssertionError(f"missing isolation state for task {task}: {states}")


def new_task_metrics() -> dict[str, Any]:
    return {
        "launch_ms": [],
        "context_create_ms": [],
        "context_close_ms": [],
        "close_ms": [],
        "first_navigation_ms": [],
        "advance_ms": [],
        "extract_ms": [],
        "commits_ms": [],
        "wall_ms": [],
        "first_commit_ms": None,
        "navigation_start": None,
    }


def run_trial(strategy: str, trial: int, *, probe: bool = False) -> dict[str, Any]:
    use_actor = strategy != "baseline"
    reuse = strategy in {REUSE, FULL_REUSE}
    check(not probe or reuse, "run isolation probes only with a shared actor")
    report: dict[str, Any] = {
        "strategy": strategy,
        "trial": trial,
        "probe": probe,
        "binaries": [],
        "tasks": {task_id: new_task_metrics() for task_id, *_ in TASK_PAGES},
        "pool": {
            "launch_ms": [],
            "playwright_start_ms": [],
            "browser_launch_ms": [],
            "browser_close_ms": [],
            "playwright_stop_ms": [],
            "context_create_ms": [],
            "context_close_ms": [],
            "leaked_contexts_closed": [],
            "close_total_ms": [],
            "profile_dirs": [],
        },
        "launch_count": 0,
        "shutdown_count": 0,
        "contexts_closed": 0,
        "task_starts": {},
        "browser_paths": [],
        "browser_ports": [],
    }
    children: list[Any] = []
    original_start = browser.BrowserFetcher._start
    original_shutdown = browser.BrowserFetcher._shutdown
    original_advance = browser.BrowserFetcher._advance_listing
    original_extract = runner.extract_product
    original_mark = TaskStore.mark_item
    real_worker = execution.Worker
    children_before = {proc.pid for proc in psutil.Process().children(recursive=True)}

    def launch(self: Any, options: Any) -> None:
        started = time.perf_counter()
        original_start(self, options)
        report["launch_count"] += 1
        report["binaries"].append([self._proc.args[0], self._browser_version])
        launch_ms = elapsed(started)
        report["browser_paths"].extend([str(self._temp_dir), str(self._profile_dir)])
        report["browser_ports"].extend(
            int(arg.split("=")[1])
            for arg in self._proc.args
            if arg.startswith("--remote-debugging-port=")
        )
        task = report["tasks"].get(self.task_id)
        if task is not None:
            task["launch_ms"].append(launch_ms)
            task["navigation_start"] = time.perf_counter()

    def shutdown(self: Any) -> None:
        if self._proc is not None:
            proc = psutil.Process(self._proc.pid)
            children.extend([proc, *proc.children(recursive=True)])
        started = time.perf_counter()
        original_shutdown(self)
        report["shutdown_count"] += 1
        close_ms = elapsed(started)
        task = report["tasks"].get(self.task_id)
        if task is not None:
            task["close_ms"].append(close_ms)

    def measure_advance(self: Any, page: Any, options: Any, selector: Any) -> Any:
        task = report["tasks"].get(self.task_id)
        if task is not None and task.get("navigation_start") is not None:
            task["first_navigation_ms"].append(elapsed(task.pop("navigation_start")))
        started = time.perf_counter()
        result = original_advance(self, page, options, selector)
        if task is not None:
            task["advance_ms"].append(elapsed(started))
        return result

    def timed_extract(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        product = original_extract(*args, **kwargs)
        report["tasks"][report["current_task"]]["extract_ms"].append(elapsed(started))
        return product

    def timed_mark(
        self: Any,
        task_id: str,
        item_id: str,
        state: str,
        result: Any = None,
        **kwargs: Any,
    ) -> Any:
        stored = original_mark(self, task_id, item_id, state, result, **kwargs)
        if stored == "DONE" and (result or {}).get("product_record") is not None:
            report.setdefault("trial_first_commit_ms", elapsed(trial_started))
            started = report["task_starts"].get(task_id)
            value = elapsed(started) if started is not None else 0.0
            task = report["tasks"].get(task_id)
            if task is not None:
                task["commits_ms"].append(value)
        return stored

    report["current_task"] = ""
    actor = None

    def worker_factory(store: TaskStore, **kwargs: Any) -> Any:
        assert actor is not None
        kwargs["fetcher_factory"] = lambda context: pooled_fetcher(
            actor, report, context
        )
        return real_worker(store, **kwargs)

    with (
        tempfile.TemporaryDirectory(prefix="p2-reuse-") as tmp,
        ExitStack() as stack,
    ):
        root = Path(tmp)
        base, requests, states, cache_hits = stack.enter_context(server_context())
        stack.enter_context(patch.object(browser.BrowserFetcher, "_start", launch))
        stack.enter_context(patch.object(browser.BrowserFetcher, "_shutdown", shutdown))
        stack.enter_context(
            patch.object(browser.BrowserFetcher, "_advance_listing", measure_advance)
        )
        stack.enter_context(patch.object(runner, "extract_product", timed_extract))
        stack.enter_context(patch.object(TaskStore, "mark_item", timed_mark))
        if use_actor:
            stack.enter_context(patch.object(execution, "Worker", worker_factory))
        trial_started = time.perf_counter()
        for task_id, page, _, _ in TASK_PAGES:
            report["task_starts"][task_id] = time.perf_counter()
            if use_actor and (actor is None or not reuse):
                actor = AsyncBrowserActor(report)
                stack.callback(actor.close)
                actor.start(pool_config(base))
            rule = make_rule(root, base, page)
            report["current_task"] = task_id
            started = time.perf_counter()
            result = fixture.run_and_export(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id=task_id,
                task_type="product",
                max_products=10,
                max_seconds=60,
                max_attempts=1,
                per_domain_rps=50,
            )
            task = report["tasks"][task_id]
            task["wall_ms"].append(elapsed(started))
            task["outcome"] = result.task_result.get("outcome")
            task["valid"] = result.task_result.get("counts", {}).get("valid_products")
            task["commits_ms"] = [round(value, 1) for value in task["commits_ms"]]
            if task["commits_ms"]:
                task["first_commit_ms"] = task["commits_ms"][0]
            store = TaskStore(root / "tasks.db")
            listing = next(
                (
                    item
                    for item in store.items(task_id, "navigation")
                    if item.discovered_from == "listing"
                ),
                None,
            )
            check(
                listing is not None,
                f"task {task_id} has no listing navigation: {result.task_result}",
            )
            advance = listing.result.get("advance")
            check(
                isinstance(advance, dict),
                f"task {task_id} listing has no advance: state={listing.state} "
                f"result={listing.result}",
            )
            products = store.items(task_id, "product")
            actual = sorted(item.url for item in products if item.state == "DONE")
            wanted = [f"{base}/p{i}.html" for i in range(1, 7)]
            task["stop"] = advance["stop"]
            task["steps"] = advance["steps"]
            task["urls"] = actual
            task["correct"] = (
                actual == wanted
                and len(products) == task["valid"] == len(task["commits_ms"]) == 6
                and task["stop"] == "BUTTON_GONE"
                and task["steps"] == 3
                and task["outcome"] == "COMPLETED"
            )
            task["resources_left"] = len(store.list_resources(task_id))
            check(task["resources_left"] == 0, f"task resources left: {task_id}")
            if actor is not None:
                task["open_contexts_after_task"] = len(actor.sessions)
                check(not actor.sessions, f"context left open after {task_id}")
                if not reuse:
                    actor.close()
        report["tasks_total_wall_ms"] = round(
            sum(task["wall_ms"][0] for task in report["tasks"].values()), 1
        )
        isolation: dict[str, Any] = {"cache_hits": cache_hits[0], "states": {}}
        for task_id, _, name, _ in TASK_PAGES:
            isolation["states"][name] = wait_state(states, name)
        state_a = isolation["states"]["a"]
        isolation["ok"] = (
            cache_hits[0] == 3
            and "owner=a" in state_a.get("cookie", "")
            and state_a.get("local") == "a"
            and state_a.get("session") == "a"
            and state_a.get("token") == "hit-1"
            and isolation["states"]["b"].get("cookie") == ""
            and isolation["states"]["b"].get("local") == ""
            and isolation["states"]["b"].get("session") == ""
            and isolation["states"]["b"].get("token") == "hit-2"
            and isolation["states"]["c"].get("cookie") == ""
            and isolation["states"]["c"].get("local") == ""
            and isolation["states"]["c"].get("session") == ""
            and isolation["states"]["c"].get("token") == "hit-3"
        )
        report["isolation"] = isolation
        report["leaked_page_closed"] = None
        report["task_requests"] = len(requests)
        check(len(requests) == 30, f"unexpected task requests: {requests}")
        if probe:
            assert actor is not None
            tokens = actor.call(actor.probe_cache(base))
            report["cache_probe"] = {"tokens": tokens, "hits": cache_hits[0] - 3}
            check(tokens[0] == tokens[1] != tokens[2] and cache_hits[0] == 5, "cache control failed")
            actor.open_leaked_context()
            report["open_contexts_before_close"] = len(actor.sessions)
        if actor is not None:
            actor.close()
            expected = 1 if reuse else len(TASK_PAGES)
            pool = report["pool"]
            for key in ("launch_ms", "close_total_ms", "profile_dirs"):
                check(len(pool[key]) == expected, f"wrong {key} count")
            check(report["contexts_closed"] == len(TASK_PAGES), "wrong context count")
            if probe:
                report["leaked_page_closed"] = actor.leaked_closed == 1
                check(report["leaked_page_closed"], "leaked page not closed")
        if not probe:
            report["trial_total_ms"] = elapsed(trial_started)
        report["pool_profile_left"] = [
            path for path in report["pool"]["profile_dirs"] if Path(path).exists()
        ]
        check(report["isolation"]["ok"], f"state isolation failed: {isolation}")
        check(
            all(task["correct"] for task in report["tasks"].values()),
            "product mismatch: "
            + json.dumps(
                {
                    key: {
                        "correct": value["correct"],
                        "valid": value.get("valid"),
                        "stop": value.get("stop"),
                        "outcome": value.get("outcome"),
                    }
                    for key, value in report["tasks"].items()
                },
                ensure_ascii=False,
            ),
        )
        check(
            report["launch_count"] == (0 if use_actor else len(TASK_PAGES)),
            f"unexpected launch count {report['launch_count']}",
        )
        check(
            report["shutdown_count"] == (0 if use_actor else len(TASK_PAGES)),
            f"unexpected shutdown count {report['shutdown_count']}",
        )
        for path in [*report["browser_paths"], *report["pool"]["profile_dirs"]]:
            check(not Path(path).exists(), f"browser path left behind: {path}")
    _, alive = psutil.wait_procs(children, timeout=2)
    check(not alive and not root.exists(), "process or temporary directory left behind")
    extra_children = [
        proc
        for proc in psutil.Process().children(recursive=True)
        if proc.pid not in children_before
    ]
    _, alive_extra = psutil.wait_procs(extra_children, timeout=2)
    report["leftover_children"] = len(alive_extra)
    check(not alive_extra, f"driver or browser child process left behind: {alive_extra}")
    for port in [*report["browser_ports"], int(base.rsplit(":", 1)[1])]:
        with socket.socket() as sock:
            sock.settimeout(0.5)
            check(sock.connect_ex(("127.0.0.1", port)) != 0, "port still accepting connections")
    report["server_requests"] = len(requests)
    report["cleanup"] = True
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--strategies", default=",".join(STRATEGIES))
    parser.add_argument("--probe", action="store_true", help="untimed cache and leak controls")
    args = parser.parse_args()
    strategies = [item.strip() for item in args.strategies.split(",") if item.strip()]
    allowed = {REUSE, FULL_REUSE} if args.probe else set(STRATEGIES)
    if not strategies or any(item not in allowed for item in strategies):
        parser.error(f"choose strategies from {sorted(allowed)}")
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output.exists():
        parser.error("choose a new evidence file outside the repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        for trial in range(1, max(1, args.trials) + 1):
            offset = (trial - 1) % len(strategies)
            order = strategies[offset:] + strategies[:offset]
            for strategy in order:
                row = run_trial(strategy, trial, probe=args.probe)
                print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                print(
                    strategy,
                    trial,
                    row["tasks_total_wall_ms"],
                    row.get("trial_total_ms"),
                    row["isolation"]["ok"],
                    row["cleanup"],
                    flush=True,
                )


if __name__ == "__main__":
    main()
