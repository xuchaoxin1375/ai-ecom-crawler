"""SPEC-165. Compare fixed settling with completion-signal waits on local fixtures."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

import psutil
import yaml
from patchright.sync_api import TimeoutError as BrowserTimeout

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
from ecom_crawler.runtime import browser, runner
from ecom_crawler.runtime.store import TaskStore
from tests import test_browser_actions as fixture
from tests.support import serve_http_fixture

TASK = "browser-listing"
COMPLETE = '#status[data-state="complete"]'
SYNC_STRATEGIES = ("fixed", "zero")
MARKER_STRATEGIES = ("fixed", "naive", "assoc")
SNAPSHOT_JS = (
    "(selector) => JSON.stringify([...document.querySelectorAll(selector)]"
    ".map((node) => node.outerHTML))"
)
WAIT_MATCH_JS = "(selector) => document.querySelectorAll(selector).length > 0"
WAIT_CHANGED_JS = """(arg) => {
  const nodes = [...document.querySelectorAll(arg.selector)];
  return nodes.length > 0 &&
    JSON.stringify(nodes.map((node) => node.outerHTML)) !== arg.before;
}"""


@dataclass(frozen=True)
class Scenario:
    name: str
    page: str
    kind: str
    marker: str | None
    strategies: tuple[str, ...]
    trials: int
    expected: int
    expected_stop: str
    expected_dom_items: int | None = None
    expected_steps: int | None = None
    expected_api_requests: int | None = None
    clicks: tuple[tuple[tuple[int, int], ...], ...] = ()
    remove_clicks: tuple[int, ...] = ()
    stale: bool = False
    fail: bool = False


SCENARIOS = {
    "sync_click": Scenario(
        "sync_click",
        "listing-more.html",
        "sync",
        None,
        SYNC_STRATEGIES,
        3,
        6,
        "BUTTON_GONE",
    ),
    "sync_window": Scenario(
        "sync_window",
        "listing-scroll.html",
        "sync",
        None,
        SYNC_STRATEGIES,
        3,
        6,
        "NO_NEW_ITEMS",
    ),
    "sync_container": Scenario(
        "sync_container",
        "listing-container.html",
        "sync",
        None,
        SYNC_STRATEGIES,
        3,
        6,
        "NO_NEW_ITEMS",
    ),
    "async_marker": Scenario(
        "async_marker",
        "listing-async-marker.html",
        "async",
        COMPLETE,
        MARKER_STRATEGIES,
        3,
        6,
        "BUTTON_GONE",
        clicks=(
            ((3, 120), (4, 250)),
            ((5, 150), (6, 450)),
        ),
        remove_clicks=(2,),
    ),
    "async_stale": Scenario(
        "async_stale",
        "listing-async-stale.html",
        "async",
        COMPLETE,
        MARKER_STRATEGIES,
        2,
        4,
        "BUTTON_GONE",
        clicks=(((3, 150), (4, 350)),),
        remove_clicks=(1,),
        stale=True,
    ),
    "async_split": Scenario(
        "async_split",
        "listing-async-split.html",
        "async",
        COMPLETE,
        MARKER_STRATEGIES,
        2,
        4,
        "BUTTON_GONE",
        clicks=(((3, 250), (4, 350)),),
        remove_clicks=(1,),
    ),
    "async_duplicate": Scenario(
        "async_duplicate",
        "listing-async-duplicate.html",
        "async",
        COMPLETE,
        MARKER_STRATEGIES,
        2,
        4,
        "BUTTON_GONE",
        expected_dom_items=5,
        clicks=(((3, 150), (2, 150), (4, 300)),),
        remove_clicks=(1,),
    ),
    "async_failure": Scenario(
        "async_failure",
        "listing-async-failure.html",
        "async",
        COMPLETE,
        MARKER_STRATEGIES,
        2,
        2,
        "NO_NEW_ITEMS",
        expected_steps=2,
        expected_api_requests=2,
        clicks=(((3, 150),), ((3, 150),)),
        fail=True,
    ),
    "async_no_marker": Scenario(
        "async_no_marker",
        "listing-async-no-marker.html",
        "async",
        "#status",
        ("fixed", "assoc"),
        2,
        4,
        "BUTTON_GONE",
        clicks=(((3, 200), (4, 400)),),
        remove_clicks=(1,),
    ),
}


def elapsed(start: float) -> float:
    return round(1000 * (time.perf_counter() - start), 1)


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def async_html(scenario: Scenario) -> str:
    plans = []
    for click, batches in enumerate(scenario.clicks, start=1):
        plans.append(
            [
                {"delay": delay, "step": index}
                for index, (_, delay) in enumerate(batches, start=1)
            ]
        )
    status = (
        ""
        if scenario.marker == "#status"
        else (
            '<div id="status" data-state="'
            + ("complete" if scenario.stale else "idle")
            + '" data-loaded="2" data-click="0"></div>'
        )
    )
    script = f"""
<div id="items">
  <a class="product" href="/p1.html">One</a>
  <a class="product" href="/p2.html">Two</a>
</div>
{status}
<button id="more" type="button">Load more</button>
<script>
const PLANS = {json.dumps(plans)};
const REMOVE_CLICKS = {json.dumps(list(scenario.remove_clicks))};
const STALE = {json.dumps(scenario.stale)};
let clicks = 0;
function setStatus(state, click) {{
  const node = document.getElementById('status');
  if (!node) return;
  node.dataset.state = state;
  node.dataset.loaded = String(document.querySelectorAll('a.product').length);
  node.dataset.click = String(click);
}}
function appendItem(index) {{
  const link = document.createElement('a');
  link.className = 'product';
  link.href = '/p' + index + '.html';
  link.textContent = 'Item ' + index;
  document.querySelector('#items').appendChild(link);
}}
async function loadBatches(plan, click) {{
  for (const batch of plan) {{
    await new Promise((resolve) => setTimeout(resolve, batch.delay));
    const response = await fetch(
      '/api/batch?click=' + click + '&step=' + batch.step
    );
    if (!response.ok) throw new Error('HTTP ' + response.status);
    const payload = await response.json();
    for (const index of payload.items) appendItem(index);
  }}
}}
document.querySelector('#more').addEventListener('click', function () {{
  clicks += 1;
  if (REMOVE_CLICKS.includes(clicks)) this.remove();
  const plan = PLANS[clicks - 1];
  if (!plan) return;
  if (!STALE) setStatus('loading', clicks);
  loadBatches(plan, clicks).then(() => {{
    setStatus('complete', clicks);
  }}).catch(() => {{
    setStatus('error', clicks);
  }});
}});
document.body.dataset.listReady = 'true';
</script>
"""
    return f"<html><body>{script}</body></html>"


def batch_payload(scenario: Scenario, click: int, step: int) -> list[str]:
    if click < 1 or click > len(scenario.clicks):
        return []
    batches = scenario.clicks[click - 1]
    if step < 1 or step > len(batches):
        return []
    return [str(batches[step - 1][0])]


def server_for(scenario: Scenario) -> tuple[ThreadingHTTPServer, list[str]]:
    requests: list[str] = []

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
            if path == f"/{scenario.page}":
                if scenario.kind == "async":
                    body = async_html(scenario).encode("utf-8")
                elif path == "/listing-more.html":
                    body = fixture.LISTING_MORE_HTML.encode("utf-8")
                elif path == "/listing-scroll.html":
                    body = fixture.LISTING_SCROLL_HTML.encode("utf-8")
                else:
                    body = fixture.LISTING_CONTAINER_HTML.encode("utf-8")
            elif path == "/api/batch":
                query = parse_qs(parsed.query)
                click = int((query.get("click") or ["0"])[0])
                step = int((query.get("step") or ["0"])[0])
                if scenario.fail:
                    self.send_error(500)
                    return
                body = json.dumps(
                    {"items": batch_payload(scenario, click, step)}
                ).encode("utf-8")
                content_type = "application/json"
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
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            return

    server = QuietServer(("127.0.0.1", 0), Handler)
    return server, requests


@contextmanager
def fixture_context(scenario: Scenario) -> Iterator[tuple[str, list[str]]]:
    server, requests = server_for(scenario)
    with serve_http_fixture(server):
        yield f"http://127.0.0.1:{server.server_address[1]}", requests


def make_rule(root: Path, base: str, scenario: Scenario, strategy: str) -> Path:
    text = fixture.RULE_TEMPLATE.replace("__BASE__", base).replace(
        "listing-more.html", scenario.page
    )
    rule = yaml.safe_load(text)
    source = rule["discovery"]["sources"][0]
    if scenario.kind == "sync":
        del source["advance"]["settle_ms"]
        if scenario.name != "sync_click":
            advance: dict[str, Any] = {
                "type": "infinite_scroll",
                "mode": "scroll",
                "max_scrolls": 5,
                "no_new_stop": 2,
            }
            if scenario.name == "sync_container":
                advance["container"] = "#feed"
            source["advance"] = advance
        if strategy == "zero":
            source["advance"]["settle_ms"] = 0
    else:
        del source["advance"]["settle_ms"]
    path = root / "rule.yaml"
    path.write_text(yaml.safe_dump(rule), encoding="utf-8")
    return path


class LocatorProxy:
    def __init__(self, owner: PageProxy, locator: Any) -> None:
        self._owner = owner
        self._locator = locator

    def __getattr__(self, name: str) -> Any:
        return getattr(self._locator, name)

    @property
    def first(self) -> ElementProxy:
        return ElementProxy(self._owner, self._locator.first)


class ElementProxy:
    def __init__(self, owner: PageProxy, element: Any) -> None:
        self._owner = owner
        self._element = element

    def __getattr__(self, name: str) -> Any:
        return getattr(self._element, name)

    def click(self, *args: Any, **kwargs: Any) -> Any:
        self._owner.snapshot_marker()
        return self._element.click(*args, **kwargs)

    def evaluate(self, *args: Any, **kwargs: Any) -> Any:
        self._owner.snapshot_marker()
        return self._element.evaluate(*args, **kwargs)


class PageProxy:
    """Substitute marker waits only for the listing loop's post-action wait."""

    def __init__(
        self,
        page: Any,
        report: dict[str, Any],
        strategy: str,
        marker: str | None,
    ) -> None:
        self._page = page
        self.report = report
        self.strategy = strategy
        self.marker = marker
        self.before: str | None = None

    def __getattr__(self, name: str) -> Any:
        return getattr(self._page, name)

    def locator(self, selector: Any) -> LocatorProxy:
        return LocatorProxy(self, self._page.locator(selector))

    def evaluate(self, *args: Any, **kwargs: Any) -> Any:
        self.snapshot_marker()
        return self._page.evaluate(*args, **kwargs)

    def snapshot_marker(self) -> None:
        if not self.marker or self.strategy != "assoc":
            self.before = None
            return
        try:
            self.before = str(self._page.evaluate(SNAPSHOT_JS, self.marker))
        except Exception:  # noqa: BLE001 - page may be navigating
            self.before = None

    def wait_for_timeout(self, timeout: int) -> None:
        started = time.perf_counter()
        if self.strategy == "fixed":
            self._page.wait_for_timeout(timeout)
        elif self.strategy == "naive":
            if self.marker:
                try:
                    self._page.wait_for_function(
                        WAIT_MATCH_JS, arg=self.marker, timeout=timeout
                    )
                except BrowserTimeout:
                    pass
            else:
                self._page.wait_for_timeout(timeout)
        else:
            if self.marker and self.before is not None:
                try:
                    self._page.wait_for_function(
                        WAIT_CHANGED_JS,
                        arg={"selector": self.marker, "before": self.before},
                        timeout=timeout,
                    )
                except BrowserTimeout:
                    pass
            else:
                self._page.wait_for_timeout(timeout)
        self.report["wait_ms"].append(elapsed(started))


def instrument(
    stack: ExitStack,
    report: dict[str, Any],
    scenario: Scenario,
    strategy: str,
) -> tuple[list[Any], list[Path], list[int]]:
    fetcher = browser.BrowserFetcher
    start, advance, shutdown = fetcher._start, fetcher._advance_listing, fetcher._shutdown
    extract, mark = runner.extract_product, TaskStore.mark_item
    children: list[Any] = []
    paths: list[Path] = []
    ports: list[int] = []

    def launch(self: Any, options: Any) -> None:
        started = time.perf_counter()
        start(self, options)
        report["launch_ms"].append(elapsed(started))
        report["chromium"] = self.describe()["browser_version"]
        paths.extend([self._temp_dir, self._profile_dir])
        ports.extend(
            int(arg.split("=")[1])
            for arg in self._proc.args
            if arg.startswith("--remote-debugging-port=")
        )
        self._page.on(
            "request",
            lambda req: report["browser_requests"].append(req.resource_type),
        )
        report["navigation_start"] = time.perf_counter()

    def measure_advance(self: Any, page: Any, options: Any, selector: Any) -> Any:
        report["first_navigation_ms"] = elapsed(report.pop("navigation_start"))
        started = time.perf_counter()
        proxy = PageProxy(page, report, strategy, scenario.marker)
        result = advance(self, proxy, options, selector)
        report["advance_ms"] = elapsed(started)
        return result

    def close(self: Any) -> None:
        if self._proc is not None:
            proc = psutil.Process(self._proc.pid)
            children.extend([proc, *proc.children(recursive=True)])
        started = time.perf_counter()
        shutdown(self)
        report["close_ms"].append(elapsed(started))

    def timed_extract(*args: Any, **kwargs: Any) -> Any:
        started = time.perf_counter()
        product = extract(*args, **kwargs)
        report["extract_ms"].append(elapsed(started))
        return product

    def timed_mark(
        self: Any,
        task_id: str,
        item_id: str,
        state: str,
        result: Any = None,
        **kwargs: Any,
    ) -> Any:
        stored = mark(self, task_id, item_id, state, result, **kwargs)
        if stored == "DONE" and (result or {}).get("product_record") is not None:
            report["commits_ms"].append(elapsed(report["started"]))
        return stored

    for cls, attr, method in (
        (fetcher, "_start", launch),
        (fetcher, "_advance_listing", measure_advance),
        (fetcher, "_shutdown", close),
        (runner, "extract_product", timed_extract),
        (TaskStore, "mark_item", timed_mark),
    ):
        stack.enter_context(patch.object(cls, attr, method))
    return children, paths, ports


def request_stats(paths: list[str]) -> dict[str, Any]:
    api = [path for path in paths if path.startswith("/api/")]
    products = [path for path in paths if path.startswith("/p") and path.endswith(".html")]
    listings = [path for path in paths if path.startswith("/listing-")]
    return {
        "server_requests": len(paths),
        "api_requests": len(api),
        "product_requests": len(products),
        "listing_requests": len(listings),
    }


def run_case(scenario_name: str, strategy: str, trial: int) -> dict[str, Any]:
    scenario = SCENARIOS[scenario_name]
    report: dict[str, Any] = {
        "scenario": scenario.name,
        "kind": scenario.kind,
        "strategy": strategy,
        "trial": trial,
        "launch_ms": [],
        "wait_ms": [],
        "close_ms": [],
        "extract_ms": [],
        "commits_ms": [],
        "browser_requests": [],
    }
    wanted = None
    with (
        tempfile.TemporaryDirectory(prefix="p2-completion-") as tmp,
        ExitStack() as stack,
    ):
        root = Path(tmp)
        base, server_requests = stack.enter_context(fixture_context(scenario))
        rule = make_rule(root, base, scenario, strategy)
        children, paths, ports = instrument(stack, report, scenario, strategy)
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
        info = listing.result["advance"]
        products = store.items(TASK, "product")
        actual = sorted(item.url for item in products if item.state == "DONE")
        wanted = [f"{base}/p{i}.html" for i in range(1, scenario.expected + 1)]
        report.update(
            stop=info["stop"],
            steps=info["steps"],
            dom_items=info["items"],
            urls=actual,
            expected=wanted,
            outcome=result.task_result["outcome"],
            valid=result.task_result["counts"]["valid_products"],
            **request_stats(server_requests),
        )
        report["browser_request_counts"] = {
            kind: report["browser_requests"].count(kind)
            for kind in sorted(set(report["browser_requests"]))
        }
        report["first_commit_ms"] = (
            report["commits_ms"][0] if report["commits_ms"] else None
        )
        report["wait_total_ms"] = round(sum(report["wait_ms"]), 1)
        report["correct"] = (
            actual == wanted
            and len(products) == report["valid"] == len(report["commits_ms"])
            and len(actual) == scenario.expected
            and info["stop"] == scenario.expected_stop
            and info["steps"] <= 5
            and (
                scenario.expected_dom_items is None
                or info["items"] == scenario.expected_dom_items
            )
            and (
                scenario.expected_steps is None
                or info["steps"] == scenario.expected_steps
            )
            and (
                scenario.expected_api_requests is None
                or report["api_requests"] == scenario.expected_api_requests
            )
        )
        check(len(report["launch_ms"]) == len(ports) == 1, "unexpected browser launch count")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--scenario",
        action="append",
        choices=[*SCENARIOS],
        help="repeat to select scenarios; defaults to all",
    )
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output.exists():
        parser.error("choose a new evidence file outside the repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    selected = args.scenario or list(SCENARIOS)
    accepted: list[str] = []
    rejected: dict[str, list[str]] = {}
    with output.open("x", encoding="utf-8") as stream:
        for name in selected:
            scenario = SCENARIOS[name]
            for trial in range(1, scenario.trials + 1):
                order = scenario.strategies
                if len(order) > 1 and trial % 2 == 0:
                    order = tuple(reversed(order))
                for strategy in order:
                    row = run_case(name, strategy, trial)
                    print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                    print(
                        name,
                        trial,
                        strategy,
                        row["wall_ms"],
                        row["valid"],
                        row["stop"],
                        row["steps"],
                        row["correct"],
                        flush=True,
                    )
                    if strategy == "fixed":
                        check(row["correct"], f"baseline failed: {name} trial {trial}")
                    elif row["correct"]:
                        accepted.append(f"{name}:{strategy}")
                    else:
                        rejected.setdefault(f"{name}:{strategy}", []).append(f"trial-{trial}")
    print("Accepted rows:", len(accepted))
    print("Rejected candidates:", json.dumps(rejected, ensure_ascii=False))


if __name__ == "__main__":
    main()
