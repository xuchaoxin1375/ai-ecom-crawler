#!/usr/bin/env python3
"""SPEC-159A control feedback reproduction and comparison.

Runs the built React workbench against a temporary SQLite ledger, a loopback
fixture catalog and Chromium (Patchright).  Raw request timing, DOM snapshots
and toast/notice text are saved outside the repository for baseline/candidate
comparison.  This is a measurement harness, not production code.

Example (from the repository root, after ``npm run build`` in app/frontend):
    python -m uv run --project app --extra dev --frozen --no-sync \
        python experiments/perf/p1_control.py \
        --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-control-20261220 \
        --run-label baseline
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from typing import Any, Iterator
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

DIST_INDEX = APP_DIR / "frontend" / "dist" / "index.html"
SITE = "control-fixture.test"
HEADERS = {
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}

INIT_SCRIPT = r"""
(() => {
  const epoch = () => +(performance.timeOrigin + performance.now()).toFixed(2);
  const state = { events: [], snapshots: [] };
  window.__p1 = state;
  const mark = (kind, extra = {}) => state.events.push({ t: epoch(), kind, ...extra });
  window.__p1Mark = mark;
  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest("button") : null;
    if (!target) return;
    mark("click", {
      label: (target.getAttribute("aria-label") || target.innerText || "").trim(),
    });
  }, true);
  let last = "";
  function snap() {
    const rows = Array.from(document.querySelectorAll('tr[aria-label^="运行 "]')).map(
      (row) => row.getAttribute("aria-label") || "",
    );
    const texts = Array.from(
      document.querySelectorAll('[role="alert"], [role="status"], [data-p1-notice]'),
    ).map((node) => (node.innerText || "").trim()).filter(Boolean);
    const busy = Array.from(
      document.querySelectorAll('button[aria-busy="true"]'),
    ).map((node) => node.getAttribute("aria-label") || "");
    const notices = Array.from(
      document.querySelectorAll("[data-p1-notice]"),
    ).map((node) => (node.innerText || "").trim()).filter(Boolean);
    const value = JSON.stringify({ rows, texts, busy, notices });
    if (value !== last) {
      last = value;
      state.snapshots.push({ t: epoch(), rows, texts, busy, notices });
    }
    requestAnimationFrame(snap);
  }
  requestAnimationFrame(snap);
})();
"""


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seed_workbench(root: Path, origin: str, *, limits: dict[str, Any]) -> Path:
    from ecom_crawler.runtime.models import (
        RuleVersion,
        SiteRule,
        WorkbenchNode,
        WorkbenchTaskDef,
        utc_now,
    )
    from ecom_crawler.runtime.rule import load_rule
    from ecom_crawler.runtime.store import TaskStore
    from tests.test_execution import RULE_TEMPLATE

    rules = root / "rules"
    rules.mkdir(parents=True, exist_ok=True)
    rule_path = rules / "fixture.yaml"
    rule_path.write_text(RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8")
    rule = load_rule(rule_path)
    digest = hashlib.sha256(rule_path.read_bytes()).hexdigest()
    now = utc_now()
    store = TaskStore(root / "tasks.db")
    store.create_rule_version(
        RuleVersion(
            rule_id=rule.rule_id,
            rule_version=rule.rule_version,
            sha256=digest,
            path=rule_path.name,
            status="active",
            created_at=now,
            activated_at=now,
            activated_by="p1-control",
        )
    )
    store.upsert_site_rule(
        SiteRule(
            site_key=SITE,
            rule_id=rule.rule_id,
            rule_version=rule.rule_version,
            sha256=digest,
            path=rule_path.name,
            updated_at=now,
        )
    )
    store.create_workbench_task(
        WorkbenchNode(
            node_id="n-control",
            node_type="task",
            name=SITE,
            created_at=now,
            updated_at=now,
        ),
        WorkbenchTaskDef(
            node_id="n-control",
            input_url=f"https://{SITE}/",
            domain=SITE,
            site_key=SITE,
            rule_id=rule.rule_id,
            rule_version=rule.rule_version,
            rule_path=rule_path.name,
            task_type="product",
            collection_mode="formal",
            country="GB",
            language="en-GB",
            market="GB",
            limits=limits,
            created_at=now,
            updated_at=now,
        ),
    )
    return rules


@contextmanager
def live_server(
    *,
    manage_worker: bool,
    products: int = 30,
    limits: dict[str, Any] | None = None,
) -> Iterator[dict[str, Any]]:
    import uvicorn
    from ecom_crawler.runtime.store import TaskStore
    from ecom_crawler.web.app import create_app
    from tests.test_execution import fixture_server

    root = Path(tempfile.mkdtemp(prefix="ecom-p1-control-"))
    limits = limits or {"max_urls": 30, "max_products": 30, "max_seconds": 60}
    with fixture_server(products=products) as fixture, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        rules = seed_workbench(root, fixture, limits=limits)
        app = create_app(
            root / "tasks.db",
            root / "tasks",
            rules,
            manage_worker=manage_worker,
            per_domain_rps=10,
        )
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, timeout_graceful_shutdown=5)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        thread.start()
        try:
            until = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= until:
                    raise RuntimeError("FastAPI test server did not start")
                time.sleep(0.025)
            yield {
                "origin": origin,
                "fixture": fixture,
                "root": root,
                "store": TaskStore(root / "tasks.db"),
                "server": server,
                "thread": thread,
            }
        finally:
            server.should_exit = True
            thread.join(timeout=18)
            check(
                not thread.is_alive()
                and not any(t.name == "managed-worker" for t in threading.enumerate()),
                "FastAPI or its managed worker did not exit",
            )
            shutil.rmtree(root, ignore_errors=True)
            check(not root.exists(), f"temporary ledger root was not removed: {root}")


def api_get(page: Any, origin: str, path: str) -> dict[str, Any]:
    response = page.request.get(f"{origin}{path}")
    check(response.ok, f"GET {path}: {response.status} {response.text()}")
    return response.json()


def wait_task_state(
    page: Any,
    origin: str,
    task_id: str,
    states: set[str],
    timeout_s: float = 12.0,
) -> str:
    until = time.monotonic() + timeout_s
    last = ""
    while time.monotonic() < until:
        task = api_get(page, origin, f"/api/tasks/{task_id}")
        last = str(task.get("state"))
        if last in states:
            return last
        time.sleep(0.05)
    raise AssertionError(f"task {task_id} did not reach {states}; last={last}")


def start_task(page: Any, origin: str, body: dict[str, Any] | None = None) -> str:
    response = page.request.post(
        f"{origin}/api/workbench/tasks/n-control/start",
        headers={"Origin": origin, "X-Requested-With": "XMLHttpRequest"},
        data=body or {},
    )
    check(
        response.status == 202,
        f"start failed: {response.status} {response.text()}",
    )
    payload = response.json()
    task = payload.get("task")
    check(isinstance(task, dict) and task.get("task_id"), f"start did not create task: {payload}")
    return str(task["task_id"])


def seed_running_task(store: Any, root: Path, origin: str, task_id: str) -> None:
    from ecom_crawler.runtime.models import Task, utc_now

    now = utc_now()
    task = Task(
        task_id=task_id,
        plan_id="fixture-local",
        plan_version="2026.11.21-1",
        task_type="product",
        state="RUNNING",
        input={
            "entry_url": f"https://{SITE}/",
            "target_entry": f"https://{SITE}/",
            "site_key": SITE,
            "domain": SITE,
            "market": "GB",
            "language": "en-GB",
        },
        limits={"max_urls": 30, "max_products": 30, "max_seconds": 60},
        output={"root": str(root / "tasks" / task_id)},
        created_at=now,
        updated_at=now,
        started_at=now,
        site_key=SITE,
        domain_key=SITE,
        market="GB",
        rule_path="fixture.yaml",
    )
    store.create_task(task)
    with store._connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "INSERT INTO workbench_task_runs (node_id, task_id, created_at) VALUES (?, ?, ?)",
            ("n-control", task_id, now),
        )
        connection.commit()


def install_browser(page: Any, origin: str) -> None:
    # Patchright's add_init_script returns a disposable handle and did not
    # retain the script in this environment, so install after navigation.
    page.evaluate(INIT_SCRIPT)


def wait_workbench_row(page: Any, task_id: str, label: str, timeout_s: float = 12.0) -> None:
    from patchright.sync_api import expect

    row = page.get_by_role("row", name=f"运行 {task_id}，{label}")
    expect(row).to_be_visible(timeout=int(timeout_s * 1000))


def epoch_ms() -> float:
    return round(time.time() * 1000, 2)


def attach_request_log(page: Any) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []

    def on_request(request: Any) -> None:
        parsed = urlsplit(request.url)
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        requests.append(
            {
                "url": path,
                "method": request.method,
                "started": epoch_ms(),
                "ended": None,
                "status": None,
                "ms": None,
            }
        )

    def on_response(response: Any) -> None:
        request = response.request
        parsed = urlsplit(request.url)
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        for item in reversed(requests):
            if item["url"] == path and item["method"] == request.method and item["ended"] is None:
                item["ended"] = epoch_ms()
                item["status"] = response.status
                item["ms"] = round(item["ended"] - item["started"], 2)
                break

    def on_failed(request: Any) -> None:
        parsed = urlsplit(request.url)
        path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        for item in reversed(requests):
            if item["url"] == path and item["method"] == request.method and item["ended"] is None:
                item["ended"] = epoch_ms()
                item["status"] = 0
                item["ms"] = round(item["ended"] - item["started"], 2)
                item["error"] = request.failure
                break

    page.on("request", on_request)
    page.on("response", on_response)
    page.on("requestfailed", on_failed)
    return requests


def collect(page: Any, requests: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    data = page.evaluate("() => window.__p1")
    if requests is not None:
        data["requests"] = list(requests)
    return data


def summarize(
    page_data: dict[str, Any],
    *,
    task_id: str,
    action: str,
    click_label: str,
    expected_state: str,
    final_state: str | None = None,
) -> dict[str, Any]:
    events = page_data["events"]
    clicks = [e for e in events if e["kind"] == "click" and click_label in e["label"]]
    click = clicks[-1] if clicks else None
    snapshots = page_data["snapshots"]
    requests = page_data["requests"]
    post = next(
        (
            r
            for r in requests
            if r["method"] == "POST"
            and r["url"] == f"/api/tasks/{task_id}/{action}"
            and (click is None or r["started"] >= click["t"] - 1)
        ),
        None,
    )
    post_click = next(
        (
            r
            for r in requests
            if r["method"] == "POST"
            and r["url"] == f"/api/tasks/{task_id}/{action}"
            and click is not None
            and r["started"] >= click["t"] - 1
        ),
        None,
    )

    def first_snapshot(predicate: Any, after: float) -> float | None:
        for snap in snapshots:
            if snap["t"] >= after - 1 and predicate(snap):
                return float(snap["t"])
        return None

    def row_contains(snap: dict[str, Any], token: str) -> bool:
        return any(task_id in row and token in row for row in snap["rows"])

    def any_text(snap: dict[str, Any], token: str) -> bool:
        return any(token in text for text in snap["texts"])

    click_t = click["t"] if click else None
    submit_t = (
        first_snapshot(
            lambda s: row_contains(s, "提交中") or any_text(s, "正在提交") or bool(s["busy"]),
            click_t,
        )
        if click_t is not None
        else None
    )
    receipt_t = (
        first_snapshot(lambda s: row_contains(s, expected_state), post["ended"] if post else click_t or 0)
        if (post or click_t is not None)
        else None
    )
    final_t = (
        first_snapshot(lambda s: row_contains(s, final_state), post["ended"] if post else click_t or 0)
        if final_state and (post or click_t is not None)
        else None
    )
    after_post = [
        r
        for r in requests
        if post is not None and r["started"] >= post["started"] and r["url"].startswith("/api/")
    ]
    return {
        "task_id": task_id,
        "action": action,
        "click_t_ms": click_t,
        "click_to_submitting_ms": round(submit_t - click_t, 2)
        if submit_t is not None and click_t is not None
        else None,
        "post": post,
        "post_status": post["status"] if post else None,
        "post_body": post.get("body", "")[:500] if post else None,
        "post_rtt_ms": post["ms"] if post else None,
        "receipt_to_dom_ms": round(receipt_t - post["ended"], 2)
        if receipt_t is not None and post is not None
        else None,
        "receipt_dom_t_ms": receipt_t,
        "final_dom_t_ms": final_t,
        "snapshots": snapshots,
        "events": events,
        "requests_after_post": after_post,
        "request_sequence": [(r["method"], r["url"], r["status"]) for r in requests],
    }


def run_normal(origin: str) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "normal"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        result["chromium"] = browser.version
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(12_000)
        requests = attach_request_log(page)
        try:
            task_id = start_task(page, origin)
            wait_task_state(page, origin, task_id, {"RUNNING"})
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            install_browser(page, origin)
            wait_workbench_row(page, task_id, "运行中")
            page.wait_for_timeout(300)

            page.get_by_role("button", name=f"暂停 {task_id}", exact=True).click()
            wait_task_state(page, origin, task_id, {"PAUSED"})
            wait_workbench_row(page, task_id, "已暂停", timeout_s=8)
            page.wait_for_timeout(100)
            pause_data = collect(page, requests)
            result["pause"] = summarize(
                pause_data,
                task_id=task_id,
                action="pause",
                click_label="暂停",
                expected_state="暂停中",
                final_state="已暂停",
            )
            result["pause"]["ledger_state"] = api_get(page, origin, f"/api/tasks/{task_id}")["state"]

            page.get_by_role("button", name=f"继续 {task_id}", exact=True).click()
            wait_task_state(page, origin, task_id, {"RUNNING"})
            wait_workbench_row(page, task_id, "运行中", timeout_s=8)
            page.wait_for_timeout(100)
            resume_data = collect(page, requests)
            result["resume"] = summarize(
                resume_data,
                task_id=task_id,
                action="resume",
                click_label="继续",
                expected_state="排队中",
                final_state="运行中",
            )
            result["resume"]["ledger_state"] = api_get(page, origin, f"/api/tasks/{task_id}")["state"]
            result["resume"]["all_requests"] = resume_data["requests"]
            result["pause"]["all_requests"] = pause_data["requests"]
            result["snapshots_after_resume"] = resume_data["snapshots"]
            result["events_after_resume"] = resume_data["events"]
        finally:
            context.close()
            browser.close()
    return result


def run_resume_queued(origin: str) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "resume_queued"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        result["chromium"] = browser.version
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(12_000)
        requests = attach_request_log(page)
        try:
            task_id = start_task(page, origin)
            # No managed worker: pause the queued run directly to PAUSED.
            headers = {"Origin": origin, "X-Requested-With": "XMLHttpRequest"}
            paused = page.request.post(f"{origin}/api/tasks/{task_id}/pause", headers=headers)
            check(paused.status == 202, f"seed pause failed: {paused.status} {paused.text()}")
            check(paused.json()["state"] == "PAUSED", f"expected PAUSED seed: {paused.text()}")
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            install_browser(page, origin)
            wait_workbench_row(page, task_id, "已暂停")
            page.wait_for_timeout(300)
            page.get_by_role("button", name=f"继续 {task_id}", exact=True).click()
            page.wait_for_timeout(800)
            data = collect(page, requests)
            result["control"] = summarize(
                data,
                task_id=task_id,
                action="resume",
                click_label="继续",
                expected_state="排队中",
            )
            result["control"]["ledger_state"] = api_get(page, origin, f"/api/tasks/{task_id}")["state"]
            result["snapshots"] = data["snapshots"]
            result["events"] = data["events"]
            result["requests"] = data["requests"]
        finally:
            context.close()
            browser.close()
    return result


def run_readback_failure(origin: str, task_id: str) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "readback_failure"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        result["chromium"] = browser.version
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(12_000)
        requests = attach_request_log(page)
        failures = {"remaining": 0}

        def intercept(route: Any) -> None:
            request = route.request
            parsed = urlsplit(request.url)
            if (
                request.method == "GET"
                and parsed.path == f"/api/tasks/{task_id}"
                and failures["remaining"] > 0
            ):
                failures["remaining"] -= 1
                route.fulfill(
                    status=503,
                    content_type="application/json",
                    body=json.dumps({"error": {"code": "UNAVAILABLE", "message": "详情暂时不可用"}}),
                )
                return
            route.continue_()

        page.route("**/api/tasks/**", intercept)
        try:
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            install_browser(page, origin)
            wait_workbench_row(page, task_id, "运行中")
            page.wait_for_timeout(300)
            failures["remaining"] = 1
            page.get_by_role("button", name=f"暂停 {task_id}", exact=True).click()
            page.wait_for_timeout(1600)
            failed_data = collect(page, requests)
            result["after_503"] = summarize(
                failed_data,
                task_id=task_id,
                action="pause",
                click_label="暂停",
                expected_state="暂停中",
            )
            result["after_503"]["snapshots"] = failed_data["snapshots"]
            result["after_503"]["notice_shown"] = any(
                any("已受理，状态待确认" in notice for notice in snap.get("notices", []))
                for snap in failed_data["snapshots"]
            )
            result["after_503"]["last_notices"] = (
                failed_data["snapshots"][-1].get("notices", [])
                if failed_data["snapshots"]
                else []
            )
            result["after_503"]["ledger_state"] = api_get(page, origin, f"/api/tasks/{task_id}")["state"]
            # Wait for the regular state/tree poll after the failed readback.
            page.wait_for_timeout(3600)
            recovered_data = collect(page, requests)
            result["after_recovery"] = {
                "snapshots_tail": recovered_data["snapshots"][-6:],
                "notice_at_503": failed_data["snapshots"][-1].get("notices") if failed_data["snapshots"] else None,
                "notice_after_recovery": recovered_data["snapshots"][-1].get("notices") if recovered_data["snapshots"] else None,
                "requests_tail": recovered_data["requests"][-12:],
                "ledger_state": api_get(page, origin, f"/api/tasks/{task_id}")["state"],
            }
            result["requests"] = recovered_data["requests"]
            result["snapshots"] = recovered_data["snapshots"]
        finally:
            context.close()
            browser.close()
    return result


def run_bulk(origin: str, *, mode: str, task_ids: list[str]) -> dict[str, Any]:
    from patchright.sync_api import sync_playwright

    result: dict[str, Any] = {"scenario": f"bulk_{mode}"}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        result["chromium"] = browser.version
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(12_000)
        requests = attach_request_log(page)
        intercept_state = {"paused": 0}

        def intercept(route: Any) -> None:
            request = route.request
            parsed = urlsplit(request.url)
            if request.method == "POST" and parsed.path.startswith("/api/tasks/") and parsed.path.endswith("/pause"):
                target = parsed.path.split("/")[3]
                if target == task_ids[1]:
                    route.fulfill(
                        status=409,
                        content_type="application/json",
                        body=json.dumps(
                            {
                                "error": {
                                    "code": "INVALID_STATE",
                                    "message": f"cannot pause task {target} in state FINISHED",
                                }
                            }
                        ),
                    )
                    return
                if target == task_ids[2]:
                    route.abort("failed")
                    return
            route.continue_()

        page.route("**/api/**", intercept)
        try:
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            install_browser(page, origin)
            for task_id in task_ids:
                wait_workbench_row(page, task_id, "运行中")
            page.wait_for_timeout(400)
            if mode == "running":
                page.get_by_role("button", name="暂停运行中", exact=True).click()
            else:
                for task_id in task_ids:
                    page.get_by_role("checkbox", name=f"选择运行 {task_id}").check()
                page.get_by_role("button", name="暂停所选", exact=True).click()
            page.wait_for_timeout(1500)
            data = collect(page, requests)
            result["snapshots"] = data["snapshots"]
            result["events"] = data["events"]
            result["requests"] = data["requests"]
            result["ledger_states"] = {
                task_id: api_get(page, origin, f"/api/tasks/{task_id}")["state"]
                for task_id in task_ids
            }
            result["final_texts"] = data["snapshots"][-1]["texts"] if data["snapshots"] else []
        finally:
            context.close()
            browser.close()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--run-label", default="baseline")
    parser.add_argument(
        "--scenario",
        action="append",
        choices=["normal", "resume-queued", "readback-fail", "bulk-running", "bulk-selected"],
        help="Repeatable; defaults to all five scenarios.",
    )
    args = parser.parse_args(argv)
    evidence = args.evidence_dir.resolve()
    if evidence == REPO_ROOT or REPO_ROOT in evidence.parents:
        parser.error("--evidence-dir must be outside the repository")
    if not DIST_INDEX.is_file():
        parser.error("Missing app/frontend/dist/index.html; run npm run build in app/frontend first")
    scenarios = args.scenario or [
        "normal",
        "resume-queued",
        "readback-fail",
        "bulk-running",
        "bulk-selected",
    ]
    run_dir = evidence / "runs" / args.run_label
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "run_label": args.run_label,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": sys.version,
        "dist_index_sha256": sha256(DIST_INDEX),
        "platform": sys.platform,
    }
    summary: dict[str, Any] = {"meta": meta, "scenarios": {}}

    for index, scenario in enumerate(scenarios):
        started = time.monotonic()
        print(f"[p1_control] {scenario} ...", flush=True)
        if scenario == "normal":
            with live_server(manage_worker=True, products=30) as ctx:
                payload = run_normal(ctx["origin"])
        elif scenario == "resume-queued":
            with live_server(manage_worker=False, products=5) as ctx:
                payload = run_resume_queued(ctx["origin"])
        elif scenario == "readback-fail":
            with live_server(manage_worker=True, products=30) as ctx:
                origin = ctx["origin"]
                from patchright.sync_api import sync_playwright

                # Create the running task through the same start endpoint.
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(headless=True, timeout=15_000)
                    page = browser.new_page()
                    try:
                        task_id = start_task(page, origin)
                        wait_task_state(page, origin, task_id, {"RUNNING"})
                    finally:
                        page.close()
                        browser.close()
                payload = run_readback_failure(origin, task_id)
        elif scenario.startswith("bulk-"):
            mode = "running" if scenario == "bulk-running" else "selected"
            with live_server(manage_worker=False, products=5) as ctx:
                origin = ctx["origin"]
                store = ctx["store"]
                task_ids = [f"bulk-{index}-{n}" for n in range(1, 4)]
                for task_id in task_ids:
                    seed_running_task(store, ctx["root"], origin, task_id)
                payload = run_bulk(origin, mode=mode, task_ids=task_ids)
        else:
            raise AssertionError(scenario)
        payload["wall_ms"] = round((time.monotonic() - started) * 1000, 1)
        summary["scenarios"][scenario] = payload
        (run_dir / f"{scenario}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[p1_control] {scenario} done in {payload['wall_ms']} ms", flush=True)
        time.sleep(0.2)

    summary["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved evidence to {run_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
