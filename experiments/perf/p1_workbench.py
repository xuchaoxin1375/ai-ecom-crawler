#!/usr/bin/env python3
"""SPEC-159C workbench refresh timing and request-cost comparison.

Runs the built React workbench against temporary SQLite ledgers, a synthetic
loopback fixture and Chromium (Patchright).  It records operation phase
confirmation, selected/other progress visibility, idle/active/hidden request
costs, batch fast-window behavior, external start/short finish and a 300-node
tree.  Raw snapshots and requests are saved outside the repository.

Example (from the repository root, after ``npm run build`` in app/frontend):
    python -m uv run --project app --extra dev --frozen --no-sync \
        python experiments/perf/p1_workbench.py \
        --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-workbench-20261220 \
        --run-label candidate-159c
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
for path in (REPO_ROOT, APP_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from patchright.sync_api import Error as PlaywrightError

from experiments.perf.p1_control import (
    SITE,
    check,
    epoch_ms,
    install_browser,
    live_server,
    sha256,
    wait_task_state,
)
from experiments.perf.p1_progress import (
    finish_task,
    seed_progress_run,
    seed_secondary_run,
)

SNAPSHOT_SCRIPT = r"""
({ nodeIds = [] } = {}) => {
  const state = { snapshots: [], clicks: [] };
  window.__p1w = state;
  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest("button") : null;
    if (!target) return;
    state.clicks.push({
      t: +(performance.timeOrigin + performance.now()).toFixed(2),
      label: (target.getAttribute("aria-label") || target.innerText || "").trim(),
    });
  }, true);
  const read = () => {
    const rows = Array.from(document.querySelectorAll('tr[aria-label^="运行 "]')).map((row) => ({
      label: row.getAttribute("aria-label") || "",
      text: (row.innerText || "").trim(),
    }));
    const treeNodes = {};
    for (const id of nodeIds) {
      const node = document.querySelector(`[data-tree-node-id="${id}"]`);
      treeNodes[id] = node ? (node.innerText || "").trim() : "";
    }
    const summary = document.querySelector('[role="tabpanel"][aria-label="运行摘要"]');
    const notices = Array.from(document.querySelectorAll("[data-p1-notice]")).map(
      (node) => (node.innerText || "").trim(),
    );
    const texts = Array.from(
      document.querySelectorAll('[role="alert"], [role="status"]'),
    ).map((node) => (node.innerText || "").trim()).filter(Boolean);
    return {
      t: +(performance.timeOrigin + performance.now()).toFixed(2),
      rows,
      treeNodes,
      summary: summary ? (summary.innerText || "").trim() : "",
      notices,
      texts,
    };
  };
  let last = "";
  const push = () => {
    const snap = read();
    const key = JSON.stringify({ ...snap, t: 0 });
    if (key !== last) {
      last = key;
      state.snapshots.push(snap);
    }
  };
  push();
  const loop = () => {
    push();
    requestAnimationFrame(loop);
  };
  requestAnimationFrame(loop);
}
"""


def attach_request_log(page: Any) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []

    def path_of(request: Any) -> str:
        parsed = urlsplit(request.url)
        return parsed.path + (f"?{parsed.query}" if parsed.query else "")

    def on_request(request: Any) -> None:
        requests.append(
            {
                "url": path_of(request),
                "method": request.method,
                "started": epoch_ms(),
                "ended": None,
                "status": None,
                "ms": None,
                "bytes": 0,
            }
        )

    def on_response(response: Any) -> None:
        request = response.request
        target = path_of(request)
        for item in reversed(requests):
            if (
                item["url"] == target
                and item["method"] == request.method
                and item["ended"] is None
            ):
                item["ended"] = epoch_ms()
                item["status"] = response.status
                item["ms"] = round(item["ended"] - item["started"], 2)
                if urlsplit(request.url).path.startswith("/api/"):
                    try:
                        item["bytes"] = len(response.body())
                    except PlaywrightError:
                        item["bytes"] = 0
                break

    def on_failed(request: Any) -> None:
        target = path_of(request)
        for item in reversed(requests):
            if (
                item["url"] == target
                and item["method"] == request.method
                and item["ended"] is None
            ):
                item["ended"] = epoch_ms()
                item["status"] = 0
                item["ms"] = round(item["ended"] - item["started"], 2)
                item["error"] = request.failure
                break

    page.on("request", on_request)
    page.on("response", on_response)
    page.on("requestfailed", on_failed)
    return requests


def install_snapshot(page: Any, node_ids: list[str] | None = None) -> None:
    page.evaluate(SNAPSHOT_SCRIPT, {"nodeIds": node_ids or []})


def collect_snapshots(page: Any) -> dict[str, Any]:
    return page.evaluate("() => window.__p1w")


def main_world_evaluate(page: Any, expression: str) -> Any:
    """Run an expression in the page's main world.

    Patchright evaluates ``page.evaluate`` in an isolated world, where
    overriding ``document.visibilityState`` and timers does not affect the
    application's focus manager or query observers.  CDP Runtime.evaluate uses
    the main execution context instead.
    """
    session = page.context.new_cdp_session(page)
    try:
        result = session.send(
            "Runtime.evaluate",
            {"expression": expression, "returnByValue": True, "awaitPromise": True},
        )
        if "exceptionDetails" in result:
            raise AssertionError(
                f"main-world evaluation failed: {result['exceptionDetails']}"
            )
        return result.get("result", {}).get("value")
    finally:
        session.detach()


def calibrate_clock(page: Any, samples: int = 7) -> dict[str, Any]:
    """Estimate browser-clock minus Python-epoch offset with a min-RTT probe."""
    best_offset = 0.0
    best_rtt = float("inf")
    for _ in range(samples):
        before = epoch_ms()
        browser_epoch = float(
            page.evaluate("() => performance.timeOrigin + performance.now()")
        )
        after = epoch_ms()
        rtt = after - before
        if rtt < best_rtt:
            best_rtt = rtt
            best_offset = browser_epoch - (before + after) / 2
        time.sleep(0.01)
    return {
        "offset_ms": round(best_offset, 2),
        "probe_rtt_ms": round(best_rtt, 2),
        "samples": samples,
    }


def to_browser_clock(py_ms: float, offset_ms: float) -> float:
    return py_ms + offset_ms


def to_python_clock(browser_ms: float, offset_ms: float) -> float:
    return browser_ms - offset_ms


def row_matches(snapshot: dict[str, Any], task_id: str, token: str) -> bool:
    return any(
        task_id in row["label"] and (token in row["label"] or token in row["text"])
        for row in snapshot.get("rows", [])
    )


def first_snapshot_time(
    snapshots: list[dict[str, Any]], predicate: Any, after: float
) -> float | None:
    for snap in snapshots:
        if snap["t"] >= after - 1 and predicate(snap):
            return float(snap["t"])
    return None


def click_time(events: dict[str, Any], label_part: str, after: float = 0) -> float | None:
    clicks = [
        event
        for event in events.get("clicks", [])
        if label_part in event["label"] and event["t"] >= after - 1
    ]
    return float(clicks[-1]["t"]) if clicks else None


def wait_snapshot(page: Any, predicate: Any, timeout_s: float = 12.0) -> dict[str, Any]:
    until = time.monotonic() + timeout_s
    while time.monotonic() < until:
        data = collect_snapshots(page)
        for snap in data["snapshots"]:
            if predicate(snap):
                return data
        page.wait_for_timeout(50)
    raise AssertionError("snapshot condition was not reached before timeout")


def request_category(path: str) -> str:
    pathname = urlsplit(path).path
    if pathname == "/api/workbench/state":
        return "state"
    if pathname == "/api/workbench/progress":
        return "progress"
    if pathname == "/api/workbench/tree":
        return "tree"
    if pathname == "/api/workbench/recent":
        return "recent"
    if pathname.startswith("/api/tasks/") and "/events" not in pathname:
        return "task_detail"
    return "other_api"


def summarize_requests(
    requests: list[dict[str, Any]],
    start_ms: float | None = None,
    end_ms: float | None = None,
) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    total = {"count": 0, "bytes": 0}
    for item in requests:
        if not urlsplit(item["url"]).path.startswith("/api/"):
            continue
        if start_ms is not None and item["started"] < start_ms:
            continue
        if end_ms is not None and item["started"] > end_ms:
            continue
        category = request_category(item["url"])
        bucket = summary.setdefault(category, {"count": 0, "bytes": 0})
        bucket["count"] += 1
        bucket["bytes"] += int(item.get("bytes") or 0)
        total["count"] += 1
        total["bytes"] += int(item.get("bytes") or 0)
    summary["total"] = total
    return summary


def progress_request_ids(requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for item in requests:
        parsed = urlsplit(item["url"])
        if parsed.path != "/api/workbench/progress":
            continue
        result.append(
            {
                "started": item["started"],
                "status": item["status"],
                "task_ids": parse_qs(parsed.query).get("task_id", []),
            }
        )
    return result


def add_done_item(store: Any, task_id: str, item_id: str, url: str) -> None:
    from ecom_crawler.runtime.models import WorkItem, utc_now

    store.add_item(
        WorkItem(
            task_id=task_id,
            item_id=item_id,
            item_type="product",
            url=url,
            normalized_url=url,
            stage="product",
            state="DONE",
            attempts=1,
            updated_at=utc_now(),
        )
    )


def seed_running_task_with_id(
    store: Any, root: Path, task_id: str, *, node_id: str, started_at: str | None
) -> None:
    from ecom_crawler.runtime.models import Task, WorkItem, utc_now

    now = started_at or utc_now()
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
            "collection_mode": "formal",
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
            (node_id, task_id, now),
        )
        connection.commit()
    store.add_item(
        WorkItem(
            task_id=task_id,
            item_id=f"pending-{task_id}",
            item_type="product",
            url=f"https://{SITE}/{task_id}.html",
            normalized_url=f"https://{SITE}/{task_id}.html",
            stage="product",
            state="PENDING",
            updated_at=now,
        )
    )


class StatePoller:
    def __init__(self, origin: str, task_id: str) -> None:
        self.origin = origin
        self.task_id = task_id
        self.transitions: list[dict[str, Any]] = []
        self.last_error = ""
        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()
        self.thread.join(timeout=3)
        check(not self.thread.is_alive(), "state poller did not stop")

    def _run(self) -> None:
        last: str | None = None
        while not self.stop_event.is_set():
            try:
                with urllib.request.urlopen(
                    f"{self.origin}/api/tasks/{self.task_id}", timeout=2
                ) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                state = payload.get("state")
                if not isinstance(state, str) or not state.strip():
                    self.last_error = "missing task state"
                    return
                if state != last:
                    self.transitions.append({"t": epoch_ms(), "state": state})
                    last = state
                if state in {"CANCELLED", "FINISHED"}:
                    return
            except (OSError, ValueError) as error:
                self.last_error = str(error)
            time.sleep(0.015)


def transition_after(
    transitions: list[dict[str, Any]], state: str, after_ms: float
) -> float | None:
    for transition in transitions:
        if transition["state"] == state and transition["t"] >= after_ms - 100:
            return float(transition["t"])
    return None


def scenario_phase(rounds: int) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "phase", "rounds": []}
    # Enough products that the task stays RUNNING across all rounds even when
    # the baseline waits a full 2 s state cadence for each transition.
    with live_server(
        manage_worker=True,
        products=240,
        limits={"max_urls": 240, "max_products": 240, "max_seconds": 120},
    ) as ctx:
        origin = ctx["origin"]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            poller: StatePoller | None = None
            try:
                response = page.request.post(
                    f"{origin}/api/workbench/tasks/n-control/start",
                    headers={"Origin": origin, "X-Requested-With": "XMLHttpRequest"},
                    data={},
                )
                check(response.status == 202, f"start failed: {response.status} {response.text()}")
                task_id = response.json()["task"]["task_id"]
                result["task_id"] = task_id
                wait_task_state(page, origin, task_id, {"RUNNING"}, timeout_s=10)
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                install_browser(page, origin)
                install_snapshot(page)
                clock = calibrate_clock(page)
                offset = clock["offset_ms"]
                result["clock"] = clock
                expect(page.get_by_role("row", name=f"运行 {task_id}，运行中")).to_be_visible(
                    timeout=12_000
                )
                page.wait_for_timeout(250)
                poller = StatePoller(origin, task_id)
                poller.start()

                for round_index in range(rounds):
                    page.get_by_role("button", name=f"暂停 {task_id}", exact=True).click()
                    expect(
                        page.get_by_role("row", name=f"运行 {task_id}，已暂停")
                    ).to_be_visible(timeout=12_000)
                    page.wait_for_timeout(60)
                    pause_data = collect_snapshots(page)
                    pause_click = click_time(pause_data, "暂停")
                    check(pause_click is not None, "pause click time missing")
                    paused_server = transition_after(
                        poller.transitions,
                        "PAUSED",
                        to_python_clock(pause_click, offset),
                    )
                    check(paused_server is not None, "server PAUSED transition missing")
                    paused_dom = first_snapshot_time(
                        pause_data["snapshots"],
                        lambda snap: row_matches(snap, task_id, "已暂停"),
                        pause_click,
                    )
                    pausing_dom = first_snapshot_time(
                        pause_data["snapshots"],
                        lambda snap: row_matches(snap, task_id, "暂停中"),
                        pause_click,
                    )
                    pause_post = next(
                        (
                            item
                            for item in reversed(requests)
                            if item["method"] == "POST"
                            and item["url"] == f"/api/tasks/{task_id}/pause"
                        ),
                        None,
                    )
                    check(paused_dom is not None, "paused DOM snapshot missing")

                    page.wait_for_timeout(120)
                    page.get_by_role("button", name=f"继续 {task_id}", exact=True).click()
                    expect(
                        page.get_by_role("row", name=f"运行 {task_id}，运行中")
                    ).to_be_visible(timeout=12_000)
                    page.wait_for_timeout(60)
                    resume_data = collect_snapshots(page)
                    resume_click = click_time(resume_data, "继续", after=pause_click)
                    check(resume_click is not None, "resume click time missing")
                    running_server = transition_after(
                        poller.transitions,
                        "RUNNING",
                        to_python_clock(resume_click, offset),
                    )
                    check(running_server is not None, "server RUNNING transition missing")
                    running_dom = first_snapshot_time(
                        resume_data["snapshots"],
                        lambda snap: row_matches(snap, task_id, "运行中"),
                        resume_click,
                    )
                    queued_dom = first_snapshot_time(
                        resume_data["snapshots"],
                        lambda snap: row_matches(snap, task_id, "排队中"),
                        resume_click,
                    )
                    resume_post = next(
                        (
                            item
                            for item in reversed(requests)
                            if item["method"] == "POST"
                            and item["url"] == f"/api/tasks/{task_id}/resume"
                        ),
                        None,
                    )
                    check(running_dom is not None, "running DOM snapshot missing")
                    result["rounds"].append(
                        {
                            "round": round_index + 1,
                            "pause": {
                                "click_t_ms": pause_click,
                                "click_to_pausing_dom_ms": round(pausing_dom - pause_click, 1)
                                if pausing_dom
                                else None,
                                "post_rtt_ms": pause_post["ms"] if pause_post else None,
                                "receipt_to_pausing_dom_ms": round(
                                    pausing_dom
                                    - to_browser_clock(pause_post["ended"], offset),
                                    1,
                                )
                                if pausing_dom and pause_post and pause_post["ended"]
                                else None,
                                "click_to_paused_dom_ms": round(paused_dom - pause_click, 1),
                                "poller_paused_to_dom_ms": round(
                                    paused_dom
                                    - to_browser_clock(paused_server, offset),
                                    1,
                                ),
                            },
                            "resume": {
                                "click_t_ms": resume_click,
                                "click_to_queued_dom_ms": round(queued_dom - resume_click, 1)
                                if queued_dom
                                else None,
                                "post_rtt_ms": resume_post["ms"] if resume_post else None,
                                "click_to_running_dom_ms": round(
                                    running_dom - resume_click, 1
                                ),
                                "poller_running_to_dom_ms": round(
                                    running_dom
                                    - to_browser_clock(running_server, offset),
                                    1,
                                ),
                            },
                        }
                    )
                    page.wait_for_timeout(180)
                result["requests"] = summarize_requests(requests)
                result["state_request_count"] = len(
                    [
                        item
                        for item in requests
                        if request_category(item["url"]) == "state"
                    ]
                )
                # Stop the managed worker's task before context shutdown so the
                # worker thread can exit deterministically.
                cleanup = page.request.post(
                    f"{origin}/api/tasks/{task_id}/cancel",
                    headers={"Origin": origin, "X-Requested-With": "XMLHttpRequest"},
                    data={},
                )
                check(cleanup.status == 202, f"cancel request failed: {cleanup.status}")
                wait_task_state(page, origin, task_id, {"CANCELLED"}, timeout_s=8)
            finally:
                try:
                    if poller is not None:
                        poller.stop()
                finally:
                    browser.close()
            if poller is not None:
                check(not poller.last_error, f"invalid state measurement: {poller.last_error}")
    return result


def scenario_progress(rounds: int) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {
        "scenario": "progress",
        "selected_updates_ms": [],
        "other_visible_updates_ms": [],
    }
    with live_server(manage_worker=False, products=5) as ctx:
        origin, store, root = ctx["origin"], ctx["store"], ctx["root"]
        first_id = seed_progress_run(store, root)
        second_id = seed_secondary_run(store, root)
        result["first_task_id"] = first_id
        result["second_task_id"] = second_id
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            try:
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                expect(page.get_by_role("row", name=f"运行 {first_id}，运行中")).to_be_visible(
                    timeout=12_000
                )
                page.get_by_role("tab", name="运行摘要").click()
                expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                    first_id, timeout=8_000
                )
                install_snapshot(page, ["n-control", "n-secondary"])
                clock = calibrate_clock(page)
                offset = clock["offset_ms"]
                result["clock"] = clock
                page.wait_for_timeout(300)

                for round_index in range(rounds):
                    done = round_index + 1
                    add_done_item(
                        store,
                        first_id,
                        f"done-selected-{done}",
                        f"https://{SITE}/selected-{done}.html",
                    )
                    mutation_t = epoch_ms()
                    mutation_b = to_browser_clock(mutation_t, offset)
                    expected = f"{done} / {done + 2}"
                    wait_snapshot(
                        page,
                        lambda snap, token=expected: (
                            token in snap["treeNodes"].get("n-control", "")
                            and row_matches(snap, first_id, token)
                            and token in snap["summary"]
                        ),
                        timeout_s=12.0,
                    )
                    data = collect_snapshots(page)
                    tree_t = first_snapshot_time(
                        data["snapshots"],
                        lambda snap, token=expected: token
                        in snap["treeNodes"].get("n-control", ""),
                        mutation_b,
                    )
                    recent_t = first_snapshot_time(
                        data["snapshots"],
                        lambda snap, token=expected: row_matches(snap, first_id, token),
                        mutation_b,
                    )
                    summary_t = first_snapshot_time(
                        data["snapshots"],
                        lambda snap, token=expected: token in snap["summary"],
                        mutation_b,
                    )
                    all_t = first_snapshot_time(
                        data["snapshots"],
                        lambda snap, token=expected: (
                            token in snap["treeNodes"].get("n-control", "")
                            and row_matches(snap, first_id, token)
                            and token in snap["summary"]
                        ),
                        mutation_b,
                    )
                    check(all_t is not None, "selected progress DOM update missing")
                    result["selected_updates_ms"].append(
                        round(all_t - mutation_b, 1)
                    )
                    result.setdefault("selected_rounds", []).append(
                        {
                            "round": done,
                            "expected": expected,
                            "mutation_epoch_ms": mutation_t,
                            "mutation_browser_ms": round(mutation_b, 2),
                            "tree_ms": round(tree_t - mutation_b, 1),
                            "recent_ms": round(recent_t - mutation_b, 1),
                            "summary_ms": round(summary_t - mutation_b, 1),
                            "all_ms": round(all_t - mutation_b, 1),
                        }
                    )

                    add_done_item(
                        store,
                        second_id,
                        f"done-other-{done}",
                        f"https://{SITE}/other-{done}.html",
                    )
                    other_t = epoch_ms()
                    other_b = to_browser_clock(other_t, offset)
                    other_expected = f"{done} / {done + 1}"
                    wait_snapshot(
                        page,
                        lambda snap, token=other_expected: (
                            token in snap["treeNodes"].get("n-secondary", "")
                            and row_matches(snap, second_id, token)
                        ),
                        timeout_s=12.0,
                    )
                    other_data = collect_snapshots(page)
                    other_tree_t = first_snapshot_time(
                        other_data["snapshots"],
                        lambda snap, token=other_expected: token
                        in snap["treeNodes"].get("n-secondary", ""),
                        other_b,
                    )
                    other_recent_t = first_snapshot_time(
                        other_data["snapshots"],
                        lambda snap, token=other_expected: row_matches(
                            snap, second_id, token
                        ),
                        other_b,
                    )
                    other_all_t = first_snapshot_time(
                        other_data["snapshots"],
                        lambda snap, token=other_expected: (
                            token in snap["treeNodes"].get("n-secondary", "")
                            and row_matches(snap, second_id, token)
                        ),
                        other_b,
                    )
                    check(other_all_t is not None, "other progress DOM update missing")
                    result["other_visible_updates_ms"].append(
                        round(other_all_t - other_b, 1)
                    )
                    result.setdefault("other_rounds", []).append(
                        {
                            "round": done,
                            "expected": other_expected,
                            "mutation_epoch_ms": other_t,
                            "mutation_browser_ms": round(other_b, 2),
                            "tree_ms": round(other_tree_t - other_b, 1),
                            "recent_ms": round(other_recent_t - other_b, 1),
                            "all_ms": round(other_all_t - other_b, 1),
                        }
                    )
                result["requests"] = requests
                result["progress_requests"] = progress_request_ids(requests)
                result["independent"] = {
                    "first_counts": page.request.get(
                        f"{origin}/api/tasks/{first_id}"
                    ).json().get("counts"),
                    "second_counts": page.request.get(
                        f"{origin}/api/tasks/{second_id}"
                    ).json().get("counts"),
                }
            finally:
                page.close()
                browser.close()
    return result


def scenario_cost(window_ms: int) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "cost", "window_ms": window_ms}
    # Active page: selected + other visible run.
    with live_server(manage_worker=False, products=5) as ctx:
        origin, store, root = ctx["origin"], ctx["store"], ctx["root"]
        first_id = seed_progress_run(store, root)
        seed_secondary_run(store, root)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            try:
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                install_browser(page, origin)
                expect(page.get_by_role("row", name=f"运行 {first_id}，运行中")).to_be_visible(
                    timeout=12_000
                )
                page.wait_for_timeout(600)
                load_end = epoch_ms()
                result["active_load"] = summarize_requests(requests)
                active_start = epoch_ms()
                page.wait_for_timeout(window_ms)
                active_end = epoch_ms()
                result["active_window"] = summarize_requests(
                    requests, active_start, active_end
                )

                main_world_evaluate(
                    page,
                    """(() => {
                      Object.defineProperty(document, "visibilityState", {
                        configurable: true,
                        value: "hidden",
                      });
                      document.dispatchEvent(
                        new Event("visibilitychange", { bubbles: true })
                      );
                    })()""",
                )
                page.wait_for_timeout(350)
                hidden_start = epoch_ms()
                page.wait_for_timeout(2_500)
                hidden_end = epoch_ms()
                result["hidden_window"] = summarize_requests(
                    requests, hidden_start, hidden_end
                )

                restore_t = epoch_ms()
                main_world_evaluate(
                    page,
                    """(() => {
                      delete document.visibilityState;
                      document.dispatchEvent(
                        new Event("visibilitychange", { bubbles: true })
                      );
                    })()""",
                )
                until = time.monotonic() + 2.0
                first_api: float | None = None
                while time.monotonic() < until:
                    candidates = [
                        item
                        for item in requests
                        if item["started"] >= restore_t
                        and urlsplit(item["url"]).path.startswith("/api/")
                    ]
                    if candidates:
                        first_api = candidates[0]["started"]
                        break
                    page.wait_for_timeout(30)
                result["visible_restore"] = {
                    "restore_t_ms": restore_t,
                    "first_api_ms": round(first_api - restore_t, 1)
                    if first_api is not None
                    else None,
                    "requests": summarize_requests(
                        requests, restore_t, restore_t + 1_500
                    ),
                }
                result["requests"] = requests
                result["load_to_active_ms"] = round(active_start - load_end, 1)
            finally:
                page.close()
                browser.close()

    # Idle page: one finished run, no active demand.
    with live_server(manage_worker=False, products=5) as ctx:
        origin, store, root = ctx["origin"], ctx["store"], ctx["root"]
        task_id = seed_progress_run(store, root)
        finish_task(store, task_id)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            try:
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                install_browser(page, origin)
                expect(page.get_by_role("row", name=f"运行 {task_id}，完成")).to_be_visible(
                    timeout=12_000
                )
                page.wait_for_timeout(600)
                result["idle_load"] = summarize_requests(requests)
                idle_start = epoch_ms()
                page.wait_for_timeout(window_ms)
                idle_end = epoch_ms()
                result["idle_window"] = summarize_requests(
                    requests, idle_start, idle_end
                )
                result["requests_idle"] = requests
            finally:
                page.close()
                browser.close()
    return result


def scenario_batch_fallback() -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "batch_fallback"}
    with live_server(manage_worker=False, products=5) as ctx:
        origin, store, root = ctx["origin"], ctx["store"], ctx["root"]
        task_ids = ["web-batch-1", "web-batch-2", "web-batch-3"]
        for index, task_id in enumerate(task_ids):
            seed_running_task_with_id(
                store,
                root,
                task_id,
                node_id="n-control",
                started_at=f"2026-12-20T10:00:0{index}Z",
            )
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            try:
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                install_browser(page, origin)
                for task_id in task_ids:
                    expect(
                        page.get_by_role("row", name=f"运行 {task_id}，运行中")
                    ).to_be_visible(timeout=12_000)
                install_snapshot(page)
                clock = calibrate_clock(page)
                offset = clock["offset_ms"]
                result["clock"] = clock
                page.wait_for_timeout(250)
                page.get_by_role("button", name="暂停运行中", exact=True).click()
                data = collect_snapshots(page)
                click_t = click_time(data, "暂停")
                check(click_t is not None, "batch pause click time missing")
                dialog = page.get_by_role("dialog", name="批量暂停回执")
                first_row = page.get_by_role("row", name=f"运行 {task_ids[0]}，暂停中")
                expect(dialog.or_(first_row).first).to_be_visible(timeout=5_000)
                if dialog.is_visible():
                    page.get_by_role("button", name="关闭回执").click()
                expect(first_row).to_be_visible(timeout=5_000)
                ledger_states = {
                    task_id: page.request.get(f"{origin}/api/tasks/{task_id}").json().get(
                        "state"
                    )
                    for task_id in task_ids
                }
                page.wait_for_timeout(7_000)
                final_data = collect_snapshots(page)
                final_snap = final_data["snapshots"][-1]
                click_py = to_python_clock(click_t, offset)
                state_requests = [
                    item
                    for item in requests
                    if request_category(item["url"]) == "state"
                    and item["started"] >= click_py - 50
                ]
                state_times = [
                    round(to_browser_clock(item["started"], offset) - click_t, 1)
                    for item in state_requests
                ]
                result.update(
                    {
                        "task_ids": task_ids,
                        "click_t_ms": click_t,
                        "ledger_states": ledger_states,
                        "final_rows": final_snap["rows"],
                        "final_notices": final_snap["notices"],
                        "state_requests_after_click": len(state_requests),
                        "state_offsets_ms": state_times,
                        "state_gaps_ms": [
                            round(state_times[i] - state_times[i - 1], 1)
                            for i in range(1, len(state_times))
                        ],
                        "progress_requests": progress_request_ids(requests),
                        "requests": summarize_requests(requests),
                    }
                )
                check(
                    all(state == "PAUSING" for state in ledger_states.values()),
                    f"batch pause did not enter PAUSING: {ledger_states}",
                )
            finally:
                page.close()
                browser.close()
    return result


def scenario_external() -> dict[str, Any]:
    from patchright.sync_api import sync_playwright

    result: dict[str, Any] = {"scenario": "external"}
    with live_server(manage_worker=False, products=5) as ctx:
        origin, store = ctx["origin"], ctx["store"]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            try:
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                install_browser(page, origin)
                install_snapshot(page, ["n-control"])
                clock = calibrate_clock(page)
                offset = clock["offset_ms"]
                result["clock"] = clock
                page.wait_for_timeout(600)
                start_t = epoch_ms()
                start_b = to_browser_clock(start_t, offset)
                response = page.request.post(
                    f"{origin}/api/workbench/tasks/n-control/start",
                    headers={"Origin": origin, "X-Requested-With": "XMLHttpRequest"},
                    data={},
                )
                check(response.status == 202, f"external start failed: {response.status}")
                task_id = response.json()["task"]["task_id"]
                result["task_id"] = task_id
                wait_snapshot(
                    page,
                    lambda snap: any(
                        task_id in row["label"] and "排队中" in row["text"]
                        for row in snap["rows"]
                    ),
                    timeout_s=8.0,
                )
                data = collect_snapshots(page)
                queued_t = first_snapshot_time(
                    data["snapshots"],
                    lambda snap: any(
                        task_id in row["label"] and "排队中" in row["text"]
                        for row in snap["rows"]
                    ),
                    start_b,
                )
                check(queued_t is not None, "external start DOM update missing")
                result["external_start"] = {
                    "created_epoch_ms": start_t,
                    "created_browser_ms": round(start_b, 2),
                    "queued_dom_ms": round(queued_t - start_b, 1),
                }

                add_done_item(
                    store,
                    task_id,
                    "done-external-1",
                    f"https://{SITE}/external-1.html",
                )
                finish_t = epoch_ms()
                finish_b = to_browser_clock(finish_t, offset)
                finish_task(store, task_id)
                wait_snapshot(
                    page,
                    lambda snap: any(
                        task_id in row["label"] and "完成" in row["text"]
                        for row in snap["rows"]
                    ),
                    timeout_s=8.0,
                )
                finished_data = collect_snapshots(page)
                finished_dom = first_snapshot_time(
                    finished_data["snapshots"],
                    lambda snap: any(
                        task_id in row["label"] and "完成" in row["text"]
                        for row in snap["rows"]
                    ),
                    finish_b,
                )
                check(finished_dom is not None, "external finish DOM update missing")
                page.get_by_role("row", name=f"运行 {task_id}，完成").click()
                page.get_by_role("tab", name="运行摘要").click()
                page.wait_for_timeout(300)
                summary = page.evaluate(
                    "() => document.querySelector('[role=\"tabpanel\"][aria-label=\"运行摘要\"]')?.innerText || ''"
                )
                result["external_finish"] = {
                    "finish_epoch_ms": finish_t,
                    "finish_browser_ms": round(finish_b, 2),
                    "finished_dom_ms": round(finished_dom - finish_b, 1),
                    "summary": summary,
                }
                result["requests"] = summarize_requests(requests)
            finally:
                page.close()
                browser.close()
    return result


def scenario_large() -> dict[str, Any]:
    from ecom_crawler.runtime.models import utc_now
    from patchright.sync_api import expect, sync_playwright

    result: dict[str, Any] = {"scenario": "large_tree", "nodes": 300}
    with live_server(manage_worker=False, products=5) as ctx:
        origin, store, root = ctx["origin"], ctx["store"], ctx["root"]
        first_id = seed_progress_run(store, root)
        now = utc_now()
        with store._connect() as connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.executemany(
                "INSERT INTO workbench_nodes "
                "(node_id, node_type, parent_id, name, sort_order, created_at, updated_at) "
                "VALUES (?, 'task', NULL, ?, ?, ?, ?)",
                [
                    (f"n-extra-{index:03d}", f"extra-{index:03d}.example", index, now, now)
                    for index in range(1, 300)
                ],
            )
            connection.commit()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, timeout=15_000)
            page = browser.new_page(viewport={"width": 1280, "height": 900})
            page.set_default_timeout(15_000)
            requests = attach_request_log(page)
            try:
                page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
                install_browser(page, origin)
                install_snapshot(page, ["n-control"])
                clock = calibrate_clock(page)
                offset = clock["offset_ms"]
                result["clock"] = clock
                expect(page.get_by_role("row", name=f"运行 {first_id}，运行中")).to_be_visible(
                    timeout=15_000
                )
                page.wait_for_timeout(600)
                tree_before = [
                    item
                    for item in requests
                    if request_category(item["url"]) == "tree"
                ]
                add_done_item(
                    store,
                    first_id,
                    "done-large-1",
                    f"https://{SITE}/large-1.html",
                )
                mutation_t = epoch_ms()
                mutation_b = to_browser_clock(mutation_t, offset)
                wait_snapshot(
                    page,
                    lambda snap: "1 / 3" in snap["treeNodes"].get("n-control", ""),
                    timeout_s=12.0,
                )
                data = collect_snapshots(page)
                update_t = first_snapshot_time(
                    data["snapshots"],
                    lambda snap: "1 / 3" in snap["treeNodes"].get("n-control", ""),
                    mutation_b,
                )
                check(update_t is not None, "large tree progress update missing")
                tree_after = [
                    item
                    for item in requests
                    if request_category(item["url"]) == "tree"
                ]
                progress = progress_request_ids(requests)
                result.update(
                    {
                        "tree_requests_after_load": len(tree_after),
                        "initial_tree_requests": len(tree_before),
                        "initial_tree_bytes": sum(
                            int(item.get("bytes") or 0) for item in tree_before
                        ),
                        "progress_update_ms": round(update_t - mutation_b, 1),
                        "progress_requests": progress,
                        "progress_request_ids_seen": sorted(
                            {
                                task_id
                                for entry in progress
                                for task_id in entry["task_ids"]
                            }
                        ),
                        "tree_requests": tree_after,
                        "requests": summarize_requests(requests),
                    }
                )
            finally:
                page.close()
                browser.close()
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--run-label", default="candidate")
    parser.add_argument(
        "--frontend-dist",
        type=Path,
        default=APP_DIR / "frontend" / "dist",
        help="Directory containing index.html/assets to serve (for baseline builds).",
    )
    parser.add_argument(
        "--scenario",
        action="append",
        choices=["phase", "progress", "cost", "batch", "external", "large"],
        help="Repeatable; defaults to all six scenarios.",
    )
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--window-ms", type=int, default=6_000)
    args = parser.parse_args(argv)
    evidence = args.evidence_dir.resolve()
    if evidence == REPO_ROOT or REPO_ROOT in evidence.parents:
        parser.error("--evidence-dir must be outside the repository")
    frontend_dist = args.frontend_dist.resolve()
    dist_index = frontend_dist / "index.html"
    if not dist_index.is_file():
        parser.error(
            f"Missing {dist_index}; run npm run build in app/frontend (or pass --frontend-dist)"
        )

    import ecom_crawler.web.app as web_app

    web_app.FRONTEND_DIST_DIR = frontend_dist
    run_dir = evidence / "runs" / args.run_label
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "run_label": args.run_label,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": sys.version,
        "dist_index_sha256": sha256(dist_index),
        "frontend_dist": str(frontend_dist),
        "platform": sys.platform,
        "rounds": args.rounds,
        "window_ms": args.window_ms,
    }
    scenarios = args.scenario or [
        "phase",
        "progress",
        "cost",
        "batch",
        "external",
        "large",
    ]
    summary: dict[str, Any] = {"meta": meta, "scenarios": {}}
    for scenario in scenarios:
        started = time.monotonic()
        print(f"[p1_workbench] {scenario} ...", flush=True)
        if scenario == "phase":
            payload = scenario_phase(args.rounds)
        elif scenario == "progress":
            payload = scenario_progress(min(args.rounds, 3))
        elif scenario == "cost":
            payload = scenario_cost(args.window_ms)
        elif scenario == "batch":
            payload = scenario_batch_fallback()
        elif scenario == "external":
            payload = scenario_external()
        else:
            payload = scenario_large()
        payload["wall_ms"] = round((time.monotonic() - started) * 1000, 1)
        (run_dir / f"{scenario}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        summary["scenarios"][scenario] = {
            "wall_ms": payload["wall_ms"],
            "file": f"{scenario}.json",
        }
        if scenario == "phase":
            summary["scenarios"][scenario]["rounds"] = payload["rounds"]
        elif scenario == "progress":
            summary["scenarios"][scenario].update(
                {
                    "selected_updates_ms": payload["selected_updates_ms"],
                    "other_visible_updates_ms": payload["other_visible_updates_ms"],
                }
            )
        elif scenario == "cost":
            summary["scenarios"][scenario].update(
                {
                    "active_window": payload["active_window"],
                    "idle_window": payload["idle_window"],
                    "hidden_window": payload["hidden_window"],
                    "visible_restore": payload["visible_restore"],
                }
            )
        elif scenario == "batch":
            summary["scenarios"][scenario].update(
                {
                    "state_requests_after_click": payload[
                        "state_requests_after_click"
                    ],
                    "state_offsets_ms": payload["state_offsets_ms"],
                    "state_gaps_ms": payload["state_gaps_ms"],
                    "ledger_states": payload["ledger_states"],
                }
            )
        elif scenario == "external":
            summary["scenarios"][scenario].update(
                {
                    "external_start": payload["external_start"],
                    "external_finish": {
                        "finished_dom_ms": payload["external_finish"][
                            "finished_dom_ms"
                        ],
                        "summary_has_1_1": "1 / 1" in payload["external_finish"]["summary"],
                    },
                }
            )
        else:
            summary["scenarios"][scenario].update(
                {
                    "initial_tree_requests": payload["initial_tree_requests"],
                    "tree_requests_after_load": payload["tree_requests_after_load"],
                    "progress_update_ms": payload["progress_update_ms"],
                    "progress_request_ids_seen": payload[
                        "progress_request_ids_seen"
                    ],
                }
            )
        print(
            f"[p1_workbench] {scenario} done in {payload['wall_ms']} ms",
            flush=True,
        )
        time.sleep(0.2)
    summary["finished_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Saved evidence to {run_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
