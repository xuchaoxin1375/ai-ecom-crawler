#!/usr/bin/env python3
"""SPEC-159B shared progress reproduction and comparison.

Runs the built React workbench against a temporary SQLite ledger, a synthetic
task with pending products, and Chromium (Patchright).  It records the tree
row, recent row and visible summary before/after one product completes and one
candidate is appended.  Raw snapshots and request logs are saved outside the
repository for baseline/candidate comparison.  This is a measurement harness,
not production code.

Example (from the repository root, after ``npm run build`` in app/frontend):
    python -m uv run --project app --extra dev --frozen --no-sync \
        python experiments/perf/p1_progress.py \
        --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p1-progress-20261220 \
        --run-label baseline
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
for path in (REPO_ROOT, APP_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from experiments.perf.p1_control import (
    DIST_INDEX,
    SITE,
    attach_request_log,
    check,
    epoch_ms,
    live_server,
    sha256,
)

SNAPSHOT_SCRIPT = r"""
(taskId) => {
  const state = { snapshots: [] };
  window.__p1p = state;
  const read = () => {
    const tree = document.querySelector('[data-tree-node-id="n-control"]');
    const treeButton = tree ? tree.querySelector('[data-tree-select]') : null;
    const row = document.querySelector(`tr[aria-label^="运行 ${taskId}"]`);
    const summary = document.querySelector('[role="tabpanel"][aria-label="运行摘要"]');
    return {
      t: +(performance.timeOrigin + performance.now()).toFixed(2),
      treeText: tree ? (tree.innerText || '').trim() : '',
      treeTitle: treeButton ? treeButton.getAttribute('title') || '' : '',
      recentText: row ? (row.innerText || '').trim() : '',
      recentLabel: row ? row.getAttribute('aria-label') || '' : '',
      summaryText: summary ? (summary.innerText || '').trim() : '',
    };
  };
  let last = '';
  const push = () => {
    const snap = read();
    const key = JSON.stringify(snap);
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
  return read();
}
"""


def seed_progress_run(store: Any, root: Path) -> str:
    from ecom_crawler.runtime.models import Task, WorkItem, utc_now

    now = utc_now()
    task_id = "web-progress-fixture"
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
            ("n-control", task_id, now),
        )
        connection.commit()
    for index in (1, 2):
        store.add_item(
            WorkItem(
                task_id=task_id,
                item_id=f"pending-{index}",
                item_type="product",
                url=f"https://{SITE}/p{index}.html",
                normalized_url=f"https://{SITE}/p{index}.html",
                stage="product",
                state="PENDING",
                updated_at=now,
            )
        )
    return task_id


def seed_secondary_run(store: Any, root: Path) -> str:
    from ecom_crawler.runtime.models import (
        Task,
        WorkbenchNode,
        WorkbenchTaskDef,
        WorkItem,
    )

    old = "2026-01-01T00:00:00Z"
    store.create_workbench_task(
        WorkbenchNode(
            node_id="n-secondary",
            node_type="task",
            name="secondary.example",
            created_at=old,
            updated_at=old,
        ),
        WorkbenchTaskDef(
            node_id="n-secondary",
            input_url=f"https://{SITE}/secondary",
            domain=SITE,
            site_key=SITE,
            rule_id="fixture-local",
            rule_version="2026.11.21-1",
            rule_path="fixture.yaml",
            task_type="product",
            collection_mode="formal",
            country="GB",
            language="en-GB",
            market="GB",
            limits={"max_urls": 30, "max_products": 30, "max_seconds": 60},
            created_at=old,
            updated_at=old,
        ),
    )
    task_id = "web-progress-secondary"
    task = Task(
        task_id=task_id,
        plan_id="fixture-local",
        plan_version="2026.11.21-1",
        task_type="product",
        state="RUNNING",
        input={
            "entry_url": f"https://{SITE}/secondary",
            "target_entry": f"https://{SITE}/secondary",
            "site_key": SITE,
            "domain": SITE,
            "market": "GB",
            "language": "en-GB",
            "collection_mode": "formal",
        },
        limits={"max_urls": 30, "max_products": 30, "max_seconds": 60},
        output={"root": str(root / "tasks" / task_id)},
        created_at=old,
        updated_at=old,
        started_at=old,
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
            ("n-secondary", task_id, old),
        )
        connection.commit()
    store.add_item(
        WorkItem(
            task_id=task_id,
            item_id="pending-s1",
            item_type="product",
            url=f"https://{SITE}/s1.html",
            normalized_url=f"https://{SITE}/s1.html",
            stage="product",
            state="PENDING",
            updated_at=old,
        )
    )
    return task_id


def finish_task(store: Any, task_id: str) -> None:
    from ecom_crawler.runtime.models import utc_now

    now = utc_now()
    with store._connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        connection.execute(
            "UPDATE tasks SET state = 'FINISHED', outcome = 'COMPLETED', "
            "finished_at = ?, updated_at = ? WHERE task_id = ?",
            (now, now, task_id),
        )
        connection.commit()


def add_done_product(store: Any, task_id: str) -> None:
    from ecom_crawler.runtime.models import WorkItem, utc_now

    now = utc_now()
    store.add_item(
        WorkItem(
            task_id=task_id,
            item_id="done-1",
            item_type="product",
            url=f"https://{SITE}/p3.html",
            normalized_url=f"https://{SITE}/p3.html",
            stage="product",
            state="DONE",
            attempts=1,
            updated_at=now,
        )
    )


def add_candidate(store: Any, task_id: str) -> None:
    from ecom_crawler.runtime.models import WorkItem, utc_now

    now = utc_now()
    store.add_item(
        WorkItem(
            task_id=task_id,
            item_id="pending-3",
            item_type="product",
            url=f"https://{SITE}/p4.html",
            normalized_url=f"https://{SITE}/p4.html",
            stage="product",
            state="PENDING",
            updated_at=now,
        )
    )


def contains(text: str, token: str) -> bool:
    return token in text


def parse_progress_ids(url: str) -> list[str]:
    from urllib.parse import parse_qs

    parsed = urlsplit(url)
    return parse_qs(parsed.query).get("task_id", [])


def first_time(snapshots: list[dict[str, Any]], field: str, token: str, after: float) -> float | None:
    for snap in snapshots:
        if snap["t"] >= after - 1 and contains(snap[field], token):
            return float(snap["t"])
    return None


def run_progress_sync(origin: str, store: Any, root: Path) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    task_id = seed_progress_run(store, root)
    result: dict[str, Any] = {"scenario": "progress_sync", "task_id": task_id}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        result["chromium"] = browser.version
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(12_000)
        requests = attach_request_log(page)
        try:
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            expect(page.get_by_role("row", name=f"运行 {task_id}，运行中")).to_be_visible(
                timeout=12_000
            )
            page.get_by_role("tab", name="运行摘要").click()
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_be_visible(
                timeout=8_000
            )
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                task_id, timeout=8_000
            )
            initial = page.evaluate(SNAPSHOT_SCRIPT, task_id)
            page.wait_for_timeout(250)
            mutation_t = epoch_ms()
            add_done_product(store, task_id)
            deadline = time.monotonic() + 13.5
            while time.monotonic() < deadline:
                state = page.evaluate("() => window.__p1p.snapshots.slice(-1)[0] || {}")
                if (
                    contains(state.get("treeText", ""), "1 / 3")
                    and contains(state.get("recentText", ""), "1 / 3")
                    and contains(state.get("summaryText", ""), "1 / 3")
                ):
                    break
                page.wait_for_timeout(100)
            page.wait_for_timeout(250)
            data = page.evaluate("() => window.__p1p")
            snapshots = data["snapshots"]
            after = [snap for snap in snapshots if snap["t"] >= mutation_t - 1]
            tree_t = first_time(after, "treeText", "1 / 3", mutation_t)
            recent_t = first_time(after, "recentText", "1 / 3", mutation_t)
            summary_t = first_time(after, "summaryText", "1 / 3", mutation_t)
            inconsistent = [
                snap
                for snap in after
                if contains(snap["recentText"], "1 / 3")
                != contains(snap["treeText"], "1 / 3")
            ]
            result.update(
                {
                    "initial": initial,
                    "mutation_t_ms": mutation_t,
                    "snapshots": snapshots,
                    "requests": requests,
                    "first_tree_1_3_ms": round(tree_t - mutation_t, 1)
                    if tree_t is not None
                    else None,
                    "first_recent_1_3_ms": round(recent_t - mutation_t, 1)
                    if recent_t is not None
                    else None,
                    "first_summary_1_3_ms": round(summary_t - mutation_t, 1)
                    if summary_t is not None
                    else None,
                    "divergence_observed": bool(inconsistent),
                    "inconsistent_snapshot_count": len(inconsistent),
                    "first_inconsistent_snapshot": inconsistent[0] if inconsistent else None,
                    "final": snapshots[-1] if snapshots else None,
                    "progress_requests": [
                        {
                            "url": item["url"],
                            "task_ids": parse_progress_ids(item["url"]),
                            "status": item["status"],
                            "started": item["started"],
                        }
                        for item in requests
                        if urlsplit(item["url"]).path == "/api/workbench/progress"
                    ],
                }
            )
            # Independent ledger/API read after the observation window.
            task = page.request.get(f"{origin}/api/tasks/{task_id}")
            check(task.ok, f"independent task GET failed: {task.status}")
            tree_response = page.request.get(f"{origin}/api/workbench/tree")
            recent_response = page.request.get(
                f"{origin}/api/workbench/recent?scope=recent&limit=100&offset=0"
            )
            progress_response = page.request.get(
                f"{origin}/api/workbench/progress?task_id={task_id}"
            )
            result["independent"] = {
                "task_counts": task.json().get("counts"),
                "task_state": task.json().get("state"),
                "tree_progress_sampled_at_ms": tree_response.json().get(
                    "progress_sampled_at_ms"
                ),
                "tree_node": next(
                    (
                        node
                        for node in tree_response.json().get("nodes", [])
                        if node.get("current_run", {})
                        and node["current_run"].get("task_id") == task_id
                    ),
                    None,
                ),
                "recent_item": next(
                    (
                        item
                        for item in recent_response.json().get("items", [])
                        if item.get("task_id") == task_id
                    ),
                    None,
                ),
                "progress_payload": progress_response.json(),
            }
        finally:
            context.close()
            browser.close()
    return result


def read_screen(page: Any, first_id: str, second_id: str) -> dict[str, str]:
    return page.evaluate(
        """([firstId, secondId]) => {
          const treeFirst = document.querySelector('[data-tree-node-id="n-control"]');
          const treeSecond = document.querySelector('[data-tree-node-id="n-secondary"]');
          const rowFirst = document.querySelector(`tr[aria-label^="运行 ${firstId}"]`);
          const rowSecond = document.querySelector(`tr[aria-label^="运行 ${secondId}"]`);
          const summary = document.querySelector('[role="tabpanel"][aria-label="运行摘要"]');
          return {
            treeFirst: treeFirst ? (treeFirst.innerText || '').trim() : '',
            treeSecond: treeSecond ? (treeSecond.innerText || '').trim() : '',
            recentFirst: rowFirst ? (rowFirst.innerText || '').trim() : '',
            recentSecond: rowSecond ? (rowSecond.innerText || '').trim() : '',
            summary: summary ? (summary.innerText || '').trim() : '',
          };
        }""",
        [first_id, second_id],
    )


def progress_request_entries(requests: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "url": item["url"],
            "task_ids": parse_progress_ids(item["url"]),
            "status": item["status"],
            "started": item["started"],
        }
        for item in requests
        if urlsplit(item["url"]).path == "/api/workbench/progress"
    ]


def run_switch_terminal(origin: str, store: Any, root: Path) -> dict[str, Any]:
    from patchright.sync_api import expect, sync_playwright

    first_id = seed_progress_run(store, root)
    second_id = seed_secondary_run(store, root)
    result: dict[str, Any] = {
        "scenario": "switch_terminal",
        "first_task_id": first_id,
        "second_task_id": second_id,
    }
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        result["chromium"] = browser.version
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        page.set_default_timeout(12_000)
        requests = attach_request_log(page)
        try:
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            expect(page.get_by_role("row", name=f"运行 {first_id}，运行中")).to_be_visible(
                timeout=12_000
            )
            expect(page.get_by_role("row", name=f"运行 {second_id}，运行中")).to_be_visible(
                timeout=12_000
            )
            page.get_by_role("tab", name="运行摘要").click()
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                first_id, timeout=8_000
            )
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                entries = progress_request_entries(requests)
                if entries and set(entries[-1]["task_ids"]) == {first_id, second_id}:
                    break
                page.wait_for_timeout(100)
            initial = read_screen(page, first_id, second_id)
            initial_progress = progress_request_entries(requests)[-1]["task_ids"]

            page.get_by_role("row", name=f"运行 {second_id}，运行中").click()
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                second_id, timeout=5_000
            )
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                "0 / 1", timeout=5_000
            )
            switched = read_screen(page, first_id, second_id)

            page.get_by_role("row", name=f"运行 {first_id}，运行中").click()
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                first_id, timeout=5_000
            )
            add_done_product(store, first_id)
            finish_task(store, first_id)
            terminal_t = epoch_ms()
            expect(page.get_by_role("row", name=f"运行 {first_id}，完成")).to_be_visible(
                timeout=10_000
            )
            expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
                "1 / 3", timeout=8_000
            )
            expect(page.locator('[data-tree-node-id="n-control"]')).to_contain_text(
                "数据 1", timeout=8_000
            )
            deadline = time.monotonic() + 8
            terminal_progress: list[str] = []
            while time.monotonic() < deadline:
                entries = [
                    entry
                    for entry in progress_request_entries(requests)
                    if entry["started"] >= terminal_t - 1
                ]
                if entries and entries[-1]["task_ids"] == [second_id]:
                    terminal_progress = entries[-1]["task_ids"]
                    break
                page.wait_for_timeout(100)
            terminal = read_screen(page, first_id, second_id)
            first_task = page.request.get(f"{origin}/api/tasks/{first_id}").json()
            second_task = page.request.get(f"{origin}/api/tasks/{second_id}").json()
            recent_response = page.request.get(
                f"{origin}/api/workbench/recent?scope=recent&limit=100&offset=0"
            ).json()
            recent_first = next(
                (
                    item
                    for item in recent_response.get("items", [])
                    if item.get("task_id") == first_id
                ),
                None,
            )
            result.update(
                {
                    "initial": initial,
                    "switched": switched,
                    "terminal": terminal,
                    "initial_progress_ids": initial_progress,
                    "terminal_progress_ids": terminal_progress,
                    "progress_requests": progress_request_entries(requests),
                    "requests": requests,
                    "independent": {
                        "first_task": {
                            "state": first_task.get("state"),
                            "outcome": first_task.get("outcome"),
                            "counts": first_task.get("counts"),
                        },
                        "second_task": {
                            "state": second_task.get("state"),
                            "counts": second_task.get("counts"),
                        },
                        "recent_first": {
                            "state": recent_first.get("state"),
                            "outcome": recent_first.get("outcome"),
                            "counts": recent_first.get("counts"),
                            "can_dismiss": recent_first.get("can_dismiss"),
                        }
                        if recent_first
                        else None,
                    },
                }
            )
        finally:
            context.close()
            browser.close()
    return result


def append_candidate_measurement(
    payload: dict[str, Any], origin: str, store: Any
) -> None:
    from patchright.sync_api import expect, sync_playwright

    task_id = payload["task_id"]
    add_candidate(store, task_id)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True, timeout=15_000)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.set_default_timeout(12_000)
        try:
            page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
            expect(
                page.get_by_role("row", name=f"运行 {task_id}，运行中")
            ).to_be_visible(timeout=12_000)
            page.get_by_role("tab", name="运行摘要").click()
            page.wait_for_timeout(600)
            payload["after_append"] = page.evaluate(
                "(taskId) => { const tree = document.querySelector('[data-tree-node-id=\"n-control\"]'); const row = document.querySelector(`tr[aria-label^=\"运行 ${taskId}\"]`); const summary = document.querySelector('[role=\"tabpanel\"][aria-label=\"运行摘要\"]'); return { treeText: tree ? tree.innerText : '', recentText: row ? row.innerText : '', summaryText: summary ? summary.innerText : '' }; }",
                task_id,
            )
            payload["independent_after_append"] = page.request.get(
                f"{origin}/api/tasks/{task_id}"
            ).json().get("counts")
        finally:
            page.close()
            browser.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--run-label", default="baseline")
    parser.add_argument(
        "--scenario",
        action="append",
        choices=["progress-sync", "switch-terminal"],
        help="Repeatable; defaults to both scenarios.",
    )
    parser.add_argument(
        "--append-candidate",
        action="store_true",
        help="Also append one candidate after the 1/3 transition and record the denominator change.",
    )
    args = parser.parse_args(argv)
    evidence = args.evidence_dir.resolve()
    if evidence == REPO_ROOT or REPO_ROOT in evidence.parents:
        parser.error("--evidence-dir must be outside the repository")
    if not DIST_INDEX.is_file():
        parser.error(
            "Missing app/frontend/dist/index.html; run npm run build in app/frontend first"
        )
    run_dir = evidence / "runs" / args.run_label
    run_dir.mkdir(parents=True, exist_ok=True)
    meta = {
        "run_label": args.run_label,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "python": sys.version,
        "dist_index_sha256": sha256(DIST_INDEX),
        "platform": sys.platform,
    }
    scenarios = args.scenario or ["progress-sync", "switch-terminal"]
    summary: dict[str, Any] = {"meta": meta, "scenarios": {}}
    for scenario in scenarios:
        started = time.monotonic()
        print(f"[p1_progress] {scenario} ...", flush=True)
        with live_server(manage_worker=False, products=5) as ctx:
            if scenario == "progress-sync":
                payload = run_progress_sync(ctx["origin"], ctx["store"], ctx["root"])
                if args.append_candidate:
                    append_candidate_measurement(
                        payload, ctx["origin"], ctx["store"]
                    )
            else:
                payload = run_switch_terminal(
                    ctx["origin"], ctx["store"], ctx["root"]
                )
        payload["wall_ms"] = round((time.monotonic() - started) * 1000, 1)
        (run_dir / f"{scenario}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        summary["scenarios"][scenario] = {
            "wall_ms": payload["wall_ms"],
            "file": f"{scenario}.json",
        }
        if scenario == "progress-sync":
            summary["scenarios"][scenario].update(
                {
                    "first_tree_1_3_ms": payload["first_tree_1_3_ms"],
                    "first_recent_1_3_ms": payload["first_recent_1_3_ms"],
                    "first_summary_1_3_ms": payload["first_summary_1_3_ms"],
                    "divergence_observed": payload["divergence_observed"],
                    "progress_requests": payload["progress_requests"],
                }
            )
            print(
                "[p1_progress] initial tree/recent/summary:",
                payload["initial"]["treeText"].replace("\n", " | ")[:120],
                "||",
                payload["initial"]["recentText"].replace("\n", " | ")[:120],
                "||",
                payload["initial"]["summaryText"].replace("\n", " | ")[:120],
                flush=True,
            )
            print(
                "[p1_progress] first 1/3 ms tree/recent/summary:",
                payload["first_tree_1_3_ms"],
                payload["first_recent_1_3_ms"],
                payload["first_summary_1_3_ms"],
                "divergence:",
                payload["divergence_observed"],
                flush=True,
            )
        else:
            summary["scenarios"][scenario].update(
                {
                    "initial_progress_ids": payload["initial_progress_ids"],
                    "terminal_progress_ids": payload["terminal_progress_ids"],
                    "switched_summary_changed": payload["second_task_id"]
                    in payload["switched"]["summary"],
                    "terminal_summary_has_1_3": "1 / 3"
                    in payload["terminal"]["summary"],
                }
            )
            print(
                "[p1_progress] switch/terminal progress ids:",
                payload["initial_progress_ids"],
                payload["terminal_progress_ids"],
                "switched:",
                payload["second_task_id"] in payload["switched"]["summary"],
                "terminal 1/3:",
                "1 / 3" in payload["terminal"]["summary"],
                flush=True,
            )
        print(
            f"[p1_progress] {scenario} done in {payload['wall_ms']} ms",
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
