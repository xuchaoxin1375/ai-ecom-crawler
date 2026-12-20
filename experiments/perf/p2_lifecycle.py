"""SPEC-166/170/171. Break down per-task browser launch and shutdown cost on local fixtures."""

from __future__ import annotations

import argparse
import http.client
import json
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch

import patchright.sync_api as patchright_api
import psutil
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
from ecom_crawler.runtime import browser, runner
from ecom_crawler.runtime.fetcher import DomainLimiter
from ecom_crawler.runtime.models import Task
from ecom_crawler.runtime.store import TaskStore
from tests import test_browser_actions as fixture

TASK = "browser-listing"
REAL_SLEEP = time.sleep


def elapsed(start: float) -> float:
    return round(1000 * (time.perf_counter() - start), 1)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class Tracker:
    def __init__(self, report: dict[str, Any]) -> None:
        self.report = report
        self.phase = "other"
        self.stderr_event = threading.Event()
        self.stderr_ws: str | None = None
        self.stderr_line_ms: float | None = None
        self.reader_thread: threading.Thread | None = None
        self.page_kind = ""
        self.parent_span: int | None = None

    @property
    def tracing_first_item(self) -> bool:
        return "first_item_trace" in self.report and not self.report["commits_ms"]

    def trace(self, name: str, method: Any) -> Any:
        def measured(*args: Any, **kwargs: Any) -> Any:
            if not self.tracing_first_item:
                return method(*args, **kwargs)
            origin = self.report["started"]
            spans = self.report["first_item_trace"]
            parent = self.parent_span
            span = {
                "stage": name,
                "parent": parent,
                "start_ms": (time.perf_counter() - origin) * 1000,
            }
            self.parent_span = len(spans)
            spans.append(span)
            try:
                return method(*args, **kwargs)
            finally:
                span["end_ms"] = (time.perf_counter() - origin) * 1000
                self.parent_span = parent

        return measured

    def add(self, name: str, value: float) -> None:
        self.report["phases"].setdefault(name, []).append(round(value, 1))

    def sleep(self, seconds: float) -> None:
        self.report["sleeps"].append(
            {"phase": self.phase, "ms": round(seconds * 1000, 1)}
        )
        REAL_SLEEP(seconds)


class TimeProxy:
    def __init__(self, tracker: Tracker) -> None:
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        return getattr(time, name)

    def sleep(self, seconds: float) -> None:
        self._tracker.sleep(seconds)


class TempfileProxy:
    def __init__(self, tracker: Tracker) -> None:
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        return getattr(tempfile, name)

    def mkdtemp(self, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        result = tempfile.mkdtemp(*args, **kwargs)
        self._tracker.add("mkdtemp", elapsed(started))
        return result


class PopenProxy:
    def __init__(self, proc: Any, tracker: Tracker) -> None:
        self._proc = proc
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        return getattr(self._proc, name)

    def wait(self, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        result = self._proc.wait(*args, **kwargs)
        self._tracker.add("proc_wait", elapsed(started))
        return result


class SubprocessProxy:
    def __init__(self, tracker: Tracker, collect_stderr: bool = False) -> None:
        self._tracker = tracker
        self._collect_stderr = collect_stderr

    def __getattr__(self, name: str) -> Any:
        return getattr(subprocess, name)

    def Popen(self, *args: Any, **kwargs: Any) -> PopenProxy:
        if self._collect_stderr:
            kwargs["stderr"] = subprocess.PIPE
        started = time.perf_counter()
        proc = subprocess.Popen(*args, **kwargs)
        self._tracker.add("popen", elapsed(started))
        if self._collect_stderr:
            self._watch_stderr(proc, started)
        return PopenProxy(proc, self._tracker)

    def _watch_stderr(self, proc: Any, started: float) -> None:
        def read() -> None:
            pattern = re.compile(r"DevTools listening on (ws://\S+)")
            stream = getattr(proc, "stderr", None)
            if stream is None:
                return
            for raw in stream:
                text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
                match = pattern.search(text)
                if match and not self._tracker.stderr_event.is_set():
                    self._tracker.stderr_ws = match.group(1)
                    self._tracker.stderr_line_ms = elapsed(started)
                    self._tracker.stderr_event.set()

        thread = threading.Thread(target=read, daemon=True)
        self._tracker.reader_thread = thread
        thread.start()


class PageProxy:
    def __init__(self, page: Any, tracker: Tracker) -> None:
        self._page = page
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        attribute = getattr(self._page, name)
        if self._tracker.tracing_first_item and name in {
            "goto", "wait_for_selector", "content", "title"
        }:
            return self._tracker.trace(f"{self._tracker.page_kind}.{name}", attribute)
        return attribute

    def close(self, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return self._page.close(*args, **kwargs)
        finally:
            self._tracker.add("page_close", elapsed(started))


class ContextProxy:
    def __init__(self, context: Any, tracker: Tracker) -> None:
        self._context = context
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        return getattr(self._context, name)

    @property
    def pages(self) -> list[PageProxy]:
        return [PageProxy(page, self._tracker) for page in self._context.pages]

    def new_page(self, *args: Any, **kwargs: Any) -> PageProxy:
        started = time.perf_counter()
        page = self._context.new_page(*args, **kwargs)
        self._tracker.add("new_page", elapsed(started))
        return PageProxy(page, self._tracker)


class BrowserProxy:
    def __init__(self, owner: Any, tracker: Tracker) -> None:
        self._owner = owner
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        return getattr(self._owner, name)

    @property
    def contexts(self) -> list[ContextProxy]:
        return [ContextProxy(context, self._tracker) for context in self._owner.contexts]

    def new_context(self, *args: Any, **kwargs: Any) -> ContextProxy:
        started = time.perf_counter()
        context = self._owner.new_context(*args, **kwargs)
        self._tracker.add("new_context", elapsed(started))
        return ContextProxy(context, self._tracker)

    def close(self, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return self._owner.close(*args, **kwargs)
        finally:
            self._tracker.add("browser_close", elapsed(started))


class ChromiumProxy:
    def __init__(self, owner: Any, tracker: Tracker) -> None:
        self._owner = owner
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        return getattr(self._owner, name)

    def connect_over_cdp(self, *args: Any, **kwargs: Any) -> BrowserProxy:
        started = time.perf_counter()
        result = self._owner.connect_over_cdp(*args, **kwargs)
        self._tracker.add("connect_cdp", elapsed(started))
        return BrowserProxy(result, self._tracker)


class PlaywrightProxy:
    def __init__(self, owner: Any, tracker: Tracker) -> None:
        self._owner = owner
        self._tracker = tracker

    def __getattr__(self, name: str) -> Any:
        if name == "chromium":
            return ChromiumProxy(getattr(self._owner, name), self._tracker)
        return getattr(self._owner, name)

    def stop(self, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return self._owner.stop(*args, **kwargs)
        finally:
            self._tracker.add("playwright_stop", elapsed(started))


class PlaywrightManagerProxy:
    def __init__(self, owner: Any, tracker: Tracker) -> None:
        self._owner = owner
        self._tracker = tracker

    def start(self) -> PlaywrightProxy:
        started = time.perf_counter()
        result = self._owner.start()
        self._tracker.add("playwright_start", elapsed(started))
        return PlaywrightProxy(result, self._tracker)

    def __enter__(self) -> PlaywrightProxy:
        started = time.perf_counter()
        result = self._owner.__enter__()
        self._tracker.add("playwright_start", elapsed(started))
        return PlaywrightProxy(result, self._tracker)

    def __exit__(self, *args: object) -> Any:
        return self._owner.__exit__(*args)


def wait_with_short_connect(port: int, timeout: float) -> tuple[str, str]:
    deadline = time.monotonic() + timeout
    last_error = ""
    while (remaining := deadline - time.monotonic()) > 0:
        # Bound TCP connect separately from the response read.
        connection = http.client.HTTPConnection(
            "127.0.0.1", port, timeout=min(0.06, remaining)
        )
        try:
            connection.connect()
            assert connection.sock is not None
            connection.sock.settimeout(min(1.0, max(0.001, deadline - time.monotonic())))
            connection.request("GET", "/json/version")
            with connection.getresponse() as response:
                if response.status != 200:
                    last_error = f"HTTP {response.status}"
                else:
                    payload = json.loads(response.read())
                    if payload.get("webSocketDebuggerUrl"):
                        return str(payload["webSocketDebuggerUrl"]), str(
                            payload.get("Browser") or ""
                        )
                    last_error = "DevTools endpoint has no webSocketDebuggerUrl"
        except (OSError, ValueError, http.client.HTTPException) as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        finally:
            connection.close()
        time.sleep(min(0.04, max(0.0, deadline - time.monotonic())))
    raise browser.BrowserLaunchError(f"browser DevTools did not start: {last_error}")


def instrument(
    stack: ExitStack,
    report: dict[str, Any],
    strategy: str,
) -> tuple[Tracker, list[Any], list[Path], list[int]]:
    tracker = Tracker(report)
    use_stderr = strategy in {"stderr_ready", "combined"}
    use_fast_shutdown = strategy in {"fast_shutdown", "combined"}
    fetcher = browser.BrowserFetcher
    original_start = fetcher._start
    original_shutdown = fetcher._shutdown
    original_wait_devtools = browser._wait_for_devtools
    original_terminate = browser.terminate_process
    original_remove_path = browser._remove_path
    original_resolve = fetcher._resolve_executable
    original_free_port = browser._free_port
    original_launch_args = fetcher._launch_args
    original_configure = fetcher._configure_page
    original_register_path = browser.register_path
    original_register_process = browser.register_process
    original_remove_resource = TaskStore.remove_resource
    original_sync_playwright = patchright_api.sync_playwright
    children: list[Any] = []
    paths: list[Path] = []
    ports: list[int] = []

    def timed(name: str, func: Any) -> Any:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            previous = tracker.phase
            tracker.phase = name
            started = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                tracker.add(name, elapsed(started))
                tracker.phase = previous

        return wrapper

    def launch(self: Any, options: Any) -> None:
        started = time.perf_counter()
        try:
            original_start(self, options)
        finally:
            tracker.add("launch_total", elapsed(started))
        paths.extend([self._temp_dir, self._profile_dir])
        ports.extend(
            int(arg.split("=")[1])
            for arg in self._proc.args
            if arg.startswith("--remote-debugging-port=")
        )
        if use_stderr and not self._browser_version:
            started_version = time.perf_counter()
            try:
                self._browser_version = str(self._browser.version)
            except Exception:  # noqa: BLE001 - version probe is diagnostic only
                self._browser_version = ""
            tracker.add("browser_version", elapsed(started_version))
        report["chromium"] = self.describe()["browser_version"]

    def fast_shutdown(self: Any) -> None:
        playwright = self._playwright
        proc = self._proc
        self._page = None
        self._browser = None
        self._context = None
        self._playwright = None
        self._proc = None
        self._launched = False
        if proc is not None:
            if proc.poll() is None:
                browser.terminate_process(proc.pid, grace_seconds=2.0)
            try:
                proc.wait(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                pass
        try:
            if playwright is not None:
                playwright.stop()
        except Exception:  # noqa: BLE001 - shutdown boundary
            browser.logger.debug("playwright stop failed", exc_info=True)
        temp_dir = self._temp_dir
        self._temp_dir = None
        if temp_dir is not None and not browser._remove_path(temp_dir):
            browser.logger.debug("browser temp cleanup failed: %s", temp_dir)
        if browser._remove_path(self._profile_dir):
            try:
                self.store.remove_resource(self.task_id, self._process_resource)
                self.store.remove_resource(self.task_id, self._profile_resource)
            except Exception:  # noqa: BLE001 - shutdown boundary
                browser.logger.debug("resource row cleanup failed", exc_info=True)

    def shutdown(self: Any) -> None:
        if self._proc is not None:
            proc = psutil.Process(self._proc.pid)
            children.extend([proc, *proc.children(recursive=True)])
        started = time.perf_counter()
        try:
            if use_fast_shutdown:
                fast_shutdown(self)
            else:
                original_shutdown(self)
        finally:
            tracker.add("shutdown_total", elapsed(started))
        thread = tracker.reader_thread
        if thread is not None:
            thread.join(timeout=2)
            report["reader_alive_after"].append(thread.is_alive())

    def wait_devtools(port: int, timeout: float) -> Any:
        if strategy not in {"baseline", "short_connect"}:
            return wait_devtools_impl(port, timeout)
        connect = http.client.HTTPConnection.connect

        def timed_connect(connection: http.client.HTTPConnection) -> None:
            if connection.host != "127.0.0.1" or connection.port != port:
                connect(connection)
                return
            started = time.perf_counter()
            try:
                connect(connection)
            except OSError as exc:
                report["connect_attempts"].append(
                    {"ms": elapsed(started), "error": type(exc).__name__}
                )
                raise
            report["connect_attempts"].append({"ms": elapsed(started), "error": None})

        with patch.object(http.client.HTTPConnection, "connect", timed_connect):
            return wait_devtools_impl(port, timeout)

    def wait_devtools_impl(port: int, timeout: float) -> Any:
        previous = tracker.phase
        tracker.phase = "wait_devtools"
        started = time.perf_counter()
        try:
            if use_stderr:
                ready = tracker.stderr_event.wait(timeout=max(0.1, timeout))
                if tracker.stderr_line_ms is not None:
                    tracker.add("stderr_ready", tracker.stderr_line_ms)
                if ready and tracker.stderr_ws:
                    return tracker.stderr_ws, ""
                remaining = max(0.1, timeout / 2)
                return original_wait_devtools(port, remaining)
            if strategy == "short_connect":
                return wait_with_short_connect(port, timeout)
            return original_wait_devtools(port, timeout)
        finally:
            tracker.add("wait_devtools", elapsed(started))
            tracker.phase = previous

    def terminate(pid: int, *args: Any, **kwargs: Any) -> Any:
        previous = tracker.phase
        tracker.phase = "terminate_process"
        started = time.perf_counter()
        alive_before = psutil.pid_exists(pid)
        try:
            result = original_terminate(pid, *args, **kwargs)
            report["terminate_calls"] += 1
            report["terminate_alive_before"].append(alive_before)
            return result
        finally:
            tracker.add("terminate_process", elapsed(started))
            tracker.phase = previous

    def remove_path(path: Path) -> Any:
        name = "remove_temp" if "ecom-b-" in Path(path).name else "remove_profile"
        previous = tracker.phase
        tracker.phase = name
        started = time.perf_counter()
        try:
            return original_remove_path(path)
        finally:
            tracker.add(name, elapsed(started))
            tracker.phase = previous

    def remove_resource(self: Any, *args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        try:
            return original_remove_resource(self, *args, **kwargs)
        finally:
            tracker.add("store_remove_resource", elapsed(started))

    def sync_playwright() -> PlaywrightManagerProxy:
        return PlaywrightManagerProxy(original_sync_playwright(), tracker)

    stack.enter_context(patch.object(browser, "time", TimeProxy(tracker)))
    stack.enter_context(patch.object(browser, "tempfile", TempfileProxy(tracker)))
    stack.enter_context(
        patch.object(browser, "subprocess", SubprocessProxy(tracker, use_stderr))
    )
    for cls, attr, methods in (
        (fetcher, "_start", launch),
        (fetcher, "_shutdown", shutdown),
        (fetcher, "_resolve_executable", timed("resolve_executable", original_resolve)),
        (fetcher, "_launch_args", timed("launch_args", original_launch_args)),
        (fetcher, "_configure_page", timed("configure_page", original_configure)),
        (TaskStore, "remove_resource", remove_resource),
    ):
        stack.enter_context(patch.object(cls, attr, methods))
    for target, attr, value in (
        (browser, "_free_port", timed("free_port", original_free_port)),
        (browser, "_wait_for_devtools", wait_devtools),
        (browser, "terminate_process", terminate),
        (browser, "_remove_path", remove_path),
        (browser, "register_path", timed("register_path", original_register_path)),
        (browser, "register_process", timed("register_process", original_register_process)),
        (patchright_api, "sync_playwright", sync_playwright),
    ):
        stack.enter_context(patch.object(target, attr, value))
    return tracker, children, paths, ports


def trace_first_item(stack: ExitStack, tracker: Tracker) -> None:
    fetcher = browser.BrowserFetcher
    original_navigate = fetcher._navigate
    original_run = runner.TaskRunner.run

    def navigate(self: Any, url: str, *args: Any, **kwargs: Any) -> Any:
        if url.endswith("/robots.txt"):
            tracker.page_kind = "robots"
        else:
            tracker.page_kind = "listing" if kwargs.get("advance") else "product"
        try:
            return original_navigate(self, url, *args, **kwargs)
        finally:
            tracker.page_kind = ""

    def run(self: Any, *args: Any, **kwargs: Any) -> Any:
        tracker.report["runner_start_ms"] = (
            time.perf_counter() - tracker.report["started"]
        ) * 1000
        return original_run(self, *args, **kwargs)

    def rendered_status(self: Any, page: Any) -> int:
        return tracker.trace(
            f"{tracker.page_kind}.rendered_status", original_rendered_status
        )(self, page)

    original_rendered_status = fetcher._rendered_status
    stack.enter_context(patch.object(fetcher, "_navigate", navigate))
    stack.enter_context(patch.object(fetcher, "_rendered_status", rendered_status))
    stack.enter_context(patch.object(runner.TaskRunner, "run", run))
    for owner, attribute, stage in (
        (fetcher, "_start", "browser_start"),
        (fetcher, "_advance_listing", "listing_advance"),
        (DomainLimiter, "wait", "rate_limit"),
        (runner.TaskRunner, "_probe_robots_sitemaps", "robots"),
        (runner.TaskRunner, "_seed_sources", "seed"),
        (runner.TaskRunner, "_process_listing", "listing_discovery"),
        (TaskStore, "add_item", "enqueue_item"),
        (TaskStore, "claim_items", "claim_items"),
        (runner, "extract_product", "extract_product"),
    ):
        stack.enter_context(
            patch.object(owner, attribute, tracker.trace(stage, getattr(owner, attribute)))
        )


def summarize_first_item(report: dict[str, Any]) -> None:
    end = report["first_commit_ms"]
    runner_start = report["runner_start_ms"]
    totals = {"task_setup": runner_start}
    spans = report["first_item_trace"]
    previous_ends = {None: runner_start}
    for index, span in enumerate(spans):
        parent = span["parent"]
        start, stop = span["start_ms"], span["end_ms"]
        boundary = end + 0.05 if parent is None else spans[parent]["end_ms"]
        lower = runner_start if parent is None else spans[parent]["start_ms"]
        check(previous_ends.get(parent, lower) <= start <= stop <= boundary, f"invalid span: {span}")
        duration = stop - start
        totals[span["stage"]] = totals.get(span["stage"], 0.0) + duration
        if parent is not None:
            totals[spans[parent]["stage"]] -= duration
        previous_ends[parent] = stop

    required = {
        "robots", "seed", "browser_start", "listing.goto", "listing.wait_for_selector",
        "listing_advance", "listing_discovery", "product.goto", "product.wait_for_selector",
        "extract_product", "product_commit",
    }
    check(required <= totals.keys(), f"missing first-item spans: {required - totals.keys()}")
    totals["other"] = end - sum(totals.values())
    check(totals["other"] >= 0, "negative residual before first commit")
    report["first_item_ms"] = {name: round(value, 3) for name, value in totals.items()}


def make_rule(root: Path, base: str) -> Path:
    text = fixture.RULE_TEMPLATE.replace("__BASE__", base)
    rule = yaml.safe_load(text)
    rule["discovery"]["sources"][0]["advance"]["settle_ms"] = 0
    path = root / "rule.yaml"
    path.write_text(yaml.safe_dump(rule), encoding="utf-8")
    return path


def run_case(strategy: str, trial: int, *, first_item: bool = False) -> dict[str, Any]:
    report: dict[str, Any] = {
        "strategy": strategy,
        "trial": trial,
        "phases": {},
        "sleeps": [],
        "terminate_calls": 0,
        "terminate_alive_before": [],
        "reader_alive_after": [],
        "connect_attempts": [],
        "commits_ms": [],
    }
    with (
        tempfile.TemporaryDirectory(prefix="p2-lifecycle-") as tmp,
        ExitStack() as stack,
    ):
        root = Path(tmp)
        base = stack.enter_context(fixture.fixture_server())
        rule = make_rule(root, base)
        tracker, children, paths, ports = instrument(stack, report, strategy)
        if first_item:
            report["first_item_trace"] = []
            trace_first_item(stack, tracker)
        original_mark = TaskStore.mark_item
        traced_mark = tracker.trace("product_commit", original_mark)

        def timed_mark(
            self: Any,
            task_id: str,
            item_id: str,
            state: str,
            result: Any = None,
            **kwargs: Any,
        ) -> Any:
            product_commit = state == "DONE" and (result or {}).get("product_record") is not None
            mark = traced_mark if product_commit else original_mark
            stored = mark(self, task_id, item_id, state, result, **kwargs)
            if stored == "DONE" and product_commit:
                report["commits_ms"].append(elapsed(report["started"]))
            return stored

        stack.enter_context(patch.object(TaskStore, "mark_item", timed_mark))
        report["started"] = time.perf_counter()
        result = fixture.run_and_export(
            rule_path=rule,
            db_path=root / "tasks.db",
            out_root=root / "tasks",
            task_id=TASK,
            task_type="product",
            max_products=10,
            max_seconds=60,
            max_attempts=1,
            per_domain_rps=50,
        )
        report["wall_ms"] = elapsed(report.pop("started"))
        store = TaskStore(root / "tasks.db")
        listing = next(
            item
            for item in store.items(TASK, "navigation")
            if item.discovered_from == "listing"
        )
        products = store.items(TASK, "product")
        actual = sorted(item.url for item in products if item.state == "DONE")
        wanted = [f"{base}/p{i}.html" for i in range(1, 7)]
        advance = listing.result.get("advance")
        check(
            isinstance(advance, dict),
            f"listing item has no advance: {listing.state} {listing.result} "
            f"outcome={result.task_result.get('outcome')}",
        )
        report.update(
            stop=advance["stop"],
            steps=advance["steps"],
            dom_items=advance["items"],
            outcome=result.task_result["outcome"],
            valid=result.task_result["counts"]["valid_products"],
            first_commit_ms=report["commits_ms"][0] if report["commits_ms"] else None,
        )
        report["correct"] = (
            actual == wanted
            and len(products) == report["valid"] == len(report["commits_ms"]) == 6
            and report["stop"] == "BUTTON_GONE"
            and report["steps"] == 3
            and report["outcome"] == "COMPLETED"
        )
        if first_item:
            summarize_first_item(report)
        report["urls"] = actual
        report["expected"] = wanted
        check(report["correct"], f"product or listing result changed: {report}")
        report["sleep_ms_by_phase"] = {}
        for sleep in report["sleeps"]:
            key = str(sleep["phase"])
            report["sleep_ms_by_phase"][key] = round(
                report["sleep_ms_by_phase"].get(key, 0) + float(sleep["ms"]), 1
            )
        report["sleep_calls_by_phase"] = {}
        for sleep in report["sleeps"]:
            key = str(sleep["phase"])
            report["sleep_calls_by_phase"][key] = (
                report["sleep_calls_by_phase"].get(key, 0) + 1
            )
        check(not store.list_resources(TASK), "task resources still registered")
        check(not any(path.exists() for path in paths), "browser temporary directory left behind")
    _, alive = psutil.wait_procs(children, timeout=2)
    check(not alive and not root.exists(), "process or temporary directory left behind")
    for port in [*ports, int(base.rsplit(":", 1)[1])]:
        with socket.socket() as sock:
            sock.settimeout(0.5)
            check(sock.connect_ex(("127.0.0.1", port)) != 0, "port still accepting connections")
    report["cleanup"] = True
    return report


def probe_delayed_listener() -> dict[str, Any]:
    class VersionHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            check(self.path == "/json/version", f"unexpected probe URL: {self.path}")
            time.sleep(0.15)
            payload = json.dumps(
                {"Browser": "Chrome/fixture", "webSocketDebuggerUrl": "ws://fixture"}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    with HTTPServer(("127.0.0.1", 0), VersionHandler, bind_and_activate=False) as server:
        server.server_bind()
        server.timeout = 2.0

        def serve_version() -> None:
            time.sleep(0.25)
            server.server_activate()
            server.handle_request()

        with ThreadPoolExecutor(max_workers=1) as pool:
            served = pool.submit(serve_version)
            started = time.perf_counter()
            response = wait_with_short_connect(server.server_port, timeout=2.0)
            waited = elapsed(started)
            served.result(timeout=3.0)
        check(response == ("ws://fixture", "Chrome/fixture"), f"wrong version: {response}")
        check(350 <= waited < 2000, f"unexpected wait: {waited} ms")
    return {"scenario": "delayed_listener_and_response", "wait_ms": waited, "version": response[1]}


def probe_startup_failure() -> dict[str, Any]:
    snapshots: list[tuple[int, Any, Path, Path]] = []
    with tempfile.TemporaryDirectory(prefix="p2-startup-failure-") as tmp:
        root = Path(tmp)
        store = TaskStore(root / "tasks.db")
        store.create_task(Task(TASK, "startup-failure", "1", "product"))
        fetcher = browser.BrowserFetcher(store, task_id=TASK, out_root=root)

        def wait_for_failed_process(port: int, timeout: float) -> tuple[str, str]:
            assert fetcher._temp_dir is not None and fetcher._proc is not None
            snapshots.append((port, fetcher._proc, fetcher._profile_dir, fetcher._temp_dir))
            check(len(store.list_resources(TASK)) == 2, "startup resources missing")
            return wait_with_short_connect(port, min(0.7, timeout))

        with (
            patch.object(fetcher, "_launch_args", return_value=[sys.executable, "-c", "raise SystemExit(7)"]),
            patch.object(browser, "_wait_for_devtools", wait_for_failed_process),
        ):
            started = time.perf_counter()
            try:
                fetcher._start(fetcher.config.page)
            except browser.BrowserLaunchError as exc:
                check("DevTools did not start" in str(exc), str(exc))
            else:
                raise AssertionError("startup succeeded after process exit")
            failed_ms = elapsed(started)

        [(port, process, profile, scratch)] = snapshots
        check(process.poll() == 7, "failing process not reaped")
        check(not profile.exists() and not scratch.exists(), "browser directory left behind")
        check(not store.list_resources(TASK), "startup resources left behind")
        with socket.socket() as sock:
            sock.settimeout(0.5)
            check(sock.connect_ex(("127.0.0.1", port)) != 0, "port still accepting connections")
    return {"scenario": "startup_process_exit", "startup_failure_ms": failed_ms, "cleanup": True}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--trials", type=int, default=5)
    parser.add_argument(
        "--strategies",
        default="baseline,stderr_ready,fast_shutdown,combined",
    )
    parser.add_argument("--probe-checks", action="store_true")
    parser.add_argument("--first-item", action="store_true", help="trace fixture stages to the first commit")
    args = parser.parse_args()
    strategies = [item.strip() for item in args.strategies.split(",") if item.strip()]
    allowed = {"baseline", "stderr_ready", "fast_shutdown", "combined", "short_connect"}
    if not strategies or any(item not in allowed for item in strategies):
        parser.error(f"choose strategies from {sorted(allowed)}")
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output.exists():
        parser.error("choose a new evidence file outside the repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        if args.probe_checks:
            for probe in (probe_delayed_listener, probe_startup_failure):
                row = probe()
                print(json.dumps(row), file=stream, flush=True)
                print(row, flush=True)
            return
        for trial in range(1, max(1, args.trials) + 1):
            order = strategies if trial % 2 else list(reversed(strategies))
            for strategy in order:
                row = run_case(strategy, trial, first_item=args.first_item)
                print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                print(
                    strategy,
                    trial,
                    row["wall_ms"],
                    row["correct"],
                    row["valid"],
                    row["phases"].get("launch_total", [None])[0],
                    row["phases"].get("shutdown_total", [None])[0],
                    row.get("cleanup"),
                    flush=True,
                )


if __name__ == "__main__":
    main()
