"""SPEC-164. Compare production settling with an experimental first-growth shortcut."""

from __future__ import annotations

import argparse
import json
import socket
import sys
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

import psutil
import yaml
from patchright.sync_api import TimeoutError as BrowserTimeout

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "app"))
from ecom_crawler.runtime import browser, runner
from ecom_crawler.runtime.store import TaskStore
from tests import test_browser_actions as fixture

TASK = "browser-listing"
PRIMARY = ("click", "window", "container")
PROBES = {
    "delayed": ("this.remove(); setTimeout(() => append(3), 350);", 3, "BUTTON_GONE"),
    "duplicate": ("append(2); this.remove();", 2, "BUTTON_GONE"),
    "empty": ("return;", 2, "NO_NEW_ITEMS"),
    # The button disappears as soon as the final batch starts rendering.
    "split": ("this.remove(); append(3); setTimeout(() => append(4), 350);", 4, "BUTTON_GONE"),
}


def elapsed(start):
    return round(1000 * (time.perf_counter() - start), 1)


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def probe_html(action):
    return (
        """<body data-list-ready="true"><div id="items">
      <a class="product" href="/p1.html">One</a>
      <a class="product" href="/p2.html">Two</a></div>
      <button id="more">More</button><script>
      function append(i) {
        const a = document.createElement('a');
        a.href = '/p'+i+'.html'; a.className='product'; a.textContent=i;
        document.querySelector('#items').appendChild(a);
      }
      document.querySelector('#more').onclick = function () {"""
        + action
        + "};</script></body>"
    )


def make_rule(root, base, case):
    scroll = case in ("window", "container")
    page = {"window": "scroll", "container": "container"}.get(case, "more")
    text = fixture.RULE_TEMPLATE.replace("__BASE__", base).replace(
        "listing-more.html", f"listing-{page}.html"
    )
    rule = yaml.safe_load(text)
    source = rule["discovery"]["sources"][0]
    if scroll:
        source["advance"] = {
            "type": "infinite_scroll",
            "mode": "scroll",
            "max_scrolls": 5,
            "no_new_stop": 2,
        }
        if case == "container":
            source["advance"]["container"] = "#feed"
    else:
        del source["advance"]["settle_ms"]
    path = root / "rule.yaml"
    path.write_text(yaml.safe_dump(rule), encoding="utf-8")
    return path


class ListingPage:
    """Substitute only the settle wait inside the production listing loop."""

    def __init__(self, page, report):
        self.page = page
        self.report = report
        self.items = page.locator("a.product")
        self.previous = self.items.count()

    def __getattr__(self, name):
        return getattr(self.page, name)

    def wait_for_timeout(self, timeout):
        start = time.perf_counter()
        if self.report["strategy"] == "growth":
            try:
                self.items.nth(self.previous).wait_for(state="attached", timeout=timeout)
            except BrowserTimeout:
                pass
        else:
            self.page.wait_for_timeout(timeout)
        self.report["wait_ms"].append(elapsed(start))
        self.previous = self.items.count()


def instrument(stack, report):
    fetcher = browser.BrowserFetcher
    start, advance, shutdown = fetcher._start, fetcher._advance_listing, fetcher._shutdown
    extract, mark = runner.extract_product, TaskStore.mark_item
    children = []
    paths = []
    ports = []

    def launch(self, options):
        t = time.perf_counter()
        start(self, options)
        report["launch_ms"].append(elapsed(t))
        report["chromium"] = self.describe()["browser_version"]
        paths.extend([self._temp_dir, self._profile_dir])
        ports.extend(
            int(arg.split("=")[1])
            for arg in self._proc.args
            if arg.startswith("--remote-debugging-port=")
        )
        self._page.on("request", lambda req: report["requests"].append(req.resource_type))
        report["navigation_start"] = time.perf_counter()

    def measure_advance(self, page, options, selector):
        report["first_navigation_ms"] = elapsed(report.pop("navigation_start"))
        t = time.perf_counter()
        result = advance(self, ListingPage(page, report), options, selector)
        report["advance_ms"] = elapsed(t)
        return result

    def close(self):
        if self._proc is not None:
            proc = psutil.Process(self._proc.pid)
            children.extend([proc, *proc.children(recursive=True)])
        t = time.perf_counter()
        shutdown(self)
        report["close_ms"].append(elapsed(t))

    def timed_extract(*args, **kwargs):
        t = time.perf_counter()
        product = extract(*args, **kwargs)
        report["extract_ms"].append(elapsed(t))
        return product

    def timed_mark(self, task_id, item_id, state, result=None, **kwargs):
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


def run_case(case, strategy, trial):
    report = {
        "case": case,
        "strategy": strategy,
        "trial": trial,
        "launch_ms": [],
        "requests": [],
        "wait_ms": [],
        "close_ms": [],
        "extract_ms": [],
        "commits_ms": [],
    }
    expected, stop = 6, "BUTTON_GONE" if case == "click" else "NO_NEW_ITEMS"
    with tempfile.TemporaryDirectory(prefix="p2-listing-") as tmp, ExitStack() as stack:
        root = Path(tmp)
        if case in PROBES:
            action, expected, stop = PROBES[case]
            stack.enter_context(patch.object(fixture, "LISTING_MORE_HTML", probe_html(action)))
        base = stack.enter_context(fixture.fixture_server())
        rule = make_rule(root, base, case)
        children, paths, ports = instrument(stack, report)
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
        listing = next(i for i in store.items(TASK, "navigation") if i.discovered_from == "listing")
        info = listing.result["advance"]
        products = store.items(TASK, "product")
        actual = sorted(i.url for i in products if i.state == "DONE")
        wanted = [f"{base}/p{i}.html" for i in range(1, expected + 1)]
        report.update(
            stop=info["stop"],
            steps=info["steps"],
            items=info["items"],
            urls=actual,
            expected=wanted,
            outcome=result.task_result["outcome"],
            valid=result.task_result["counts"]["valid_products"],
        )
        report["correct"] = (
            actual == wanted
            and len(products) == report["valid"] == len(report["commits_ms"]) == expected
            and info["stop"] == stop
            and info["steps"] <= 5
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(ROOT) or output.exists():
        parser.error("choose a new evidence file outside the repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    rejected = []
    with output.open("x", encoding="utf-8") as stream:
        for case in (*PRIMARY, *PROBES):
            for trial in range(1, 4 if case in PRIMARY else 2):
                order = ("fixed", "growth") if trial % 2 else ("growth", "fixed")
                for strategy in order:
                    row = run_case(case, strategy, trial)
                    print(json.dumps(row, ensure_ascii=False), file=stream, flush=True)
                    print(
                        case,
                        trial,
                        strategy,
                        row["wall_ms"],
                        row["valid"],
                        row["stop"],
                        row["correct"],
                        flush=True,
                    )
                    if not row["correct"]:
                        check(strategy != "fixed", f"baseline failed: {case}")
                        rejected.append(case)
    print("Reject shortcut: " + str(rejected) if rejected else "No mismatch in local fixtures")


if __name__ == "__main__":
    main()
