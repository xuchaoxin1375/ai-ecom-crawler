"""SPEC-163: steady managed collection, without control actions in the windows."""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
from collections import Counter
from pathlib import Path

from patchright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.perf import p1_longtask as perf

PRODUCTS = 2000
NODES = {"selected": "n-selected", "other": "n-other"}
MODES = ("closed", "plain", "observed")
TARGETS = {"selected": 1500, "other": 3000}


def start_tasks(ctx):
    ids = {}
    for kind, node in NODES.items():
        response = ctx["client"].raw_request("POST", f"/api/workbench/tasks/{node}/start", {})
        perf.check(response["status"] == 202, f"failed to start {kind}")
        ids[kind] = response["payload"]["task"]["task_id"]
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        states = [ctx["store"].get_task(t).state for t in ids.values()]
        perf.check(set(states) <= {"QUEUED", "RUNNING"}, f"unexpected startup states {states}")
        if all(ctx["monitor"].latest_commit_seq(t) > 0 for t in ids.values()):
            return ids
        time.sleep(0.1)
    raise TimeoutError("both tasks must submit products before measurement")


def open_page(page, origin, ids):
    page.set_default_timeout(15_000)
    page.goto(f"{origin}/workbench", wait_until="domcontentloaded")
    for task_id in ids.values():
        row = page.get_by_role("row", name=re.compile(f"^运行 {re.escape(task_id)}，"))
        expect(row).to_be_visible()
        if task_id == ids["selected"]:
            row.click()
    page.get_by_role("tab", name="运行摘要").click()
    expect(page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(ids["selected"])
    for node in NODES.values():
        expect(page.locator(f'[data-tree-node-id="{node}"]')).to_be_visible()


def visible_counts(snapshot, kind, task_id):
    texts = [snapshot["treeNodes"][NODES[kind]], perf.row_text(snapshot, task_id)]
    if kind == "selected":
        texts.append(snapshot["summary"] if task_id in snapshot["summary"] else "")
    return [perf.area_progress(text, PRODUCTS) for text in texts]


def match_commits(commits, frames):
    # A single update can cover multiple products. Count it for each one, including
    # a missing tail, and require all visible areas to cover the same sequence.
    samples = []
    for item in commits:
        start = item["t_end_ms"]
        seq = item["seq"]
        found = next(
            (
                t
                for t, counts in frames
                if t >= start and all(n is not None and n >= seq for n in counts)
            ),
            None,
        )
        samples.append(
            {
                "seq": seq,
                "commit_ms": start,
                "dom_ms": found,
                "latency_ms": perf.round1(found - start) if found else None,
            }
        )
    return samples


def measure(ctx, ids, page, mode, seconds):
    monitor = ctx["monitor"]
    observed = mode == "observed"
    warmup = perf.now_ms()
    clock = None
    if page is not None:
        open_page(page, ctx["origin"], ids)
        if observed:
            page.evaluate(perf.BROWSER_SCRIPT, {"nodeIds": list(NODES.values())})
            clock = perf.calibrate_clock(page)
        page.wait_for_timeout(3000)
    else:
        time.sleep(1)
    cpu = perf.cpu_snapshot()
    start = perf.now_ms()
    if page is None:
        time.sleep(seconds)
    else:
        page.wait_for_timeout(seconds * 1000)
    end = perf.now_ms()
    elapsed = end - start
    block = {
        "mode": mode,
        "start": start,
        "end": end,
        "warmup_ms": perf.round1(start - warmup),
        "cpu": perf.cpu_delta(cpu, perf.cpu_snapshot(), elapsed),
        "clock": clock,
        "sql": monitor.snapshots_for_window(start, end),
    }
    if observed:
        # Keep collecting frames for the last in-window commits, outside cost accounting.
        page.wait_for_timeout(4000)
        snapshots = page.evaluate("() => window.__p1long.snapshots")
        block["tail_ms"] = perf.round1(perf.now_ms() - end)
    elif page is not None:
        page.wait_for_timeout(250)
    requests = [
        r
        for r in monitor.requests
        if start <= r["start_ms"] < end and r["path"].startswith("/api/")
    ]
    block["api"] = perf.api_window_requests(requests, start, end)
    block["errors"] = [r for r in requests if r["error"] or (r["status"] or 0) >= 400]
    block["counts"] = {}
    for kind, task_id in ids.items():
        state = ctx["store"].get_task(task_id).state
        perf.check(state == "RUNNING", f"{kind} ended early: {state!r}")
        commits = [
            c for c in monitor.commits if c["task_id"] == task_id and start <= c["t_end_ms"] < end
        ]
        block["counts"][kind] = len(commits)
        if observed:
            frames = [
                (s["t"] - clock["offset_ms"], visible_counts(s, kind, task_id))
                for s in snapshots
                if s["t"] - clock["offset_ms"] >= start
            ]
            block[kind] = {"frames": frames, "samples": match_commits(commits, frames)}
    return block


def summarize(blocks):
    summary = {}
    for mode in MODES:
        windows = [b for b in blocks if b["mode"] == mode]
        duration = sum(b["end"] - b["start"] for b in windows) / 1000
        requests = Counter()
        for block in windows:
            requests.update({key: value["count"] for key, value in block["api"].items()})
        summary[mode] = {
            "seconds": round(duration, 2),
            "api": dict(requests),
            "products_per_s": round(sum(sum(b["counts"].values()) for b in windows) / duration, 2),
            **{
                key: round(100 * sum(b["cpu"][key + "_total_s"] for b in windows) / duration, 1)
                for key in ("self", "children")
            },
            "busy": sum(b["sql"]["sqlite_busy_errors"] for b in windows),
        }
    for kind, target in TARGETS.items():
        values = [
            s["latency_ms"] for b in blocks if b["mode"] == "observed" for s in b[kind]["samples"]
        ]
        stats = perf.summarize_numbers(values)
        stats["missing"] = values.count(None)
        if stats["n"] < 20 or stats["missing"]:
            stats["p95"] = None
        stats["within_target"] = stats["p95"] is not None and stats["p95"] <= target
        summary[kind] = stats
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=int, default=15, choices=range(10, 31))
    args = parser.parse_args()
    output = args.output.resolve()
    if output.is_relative_to(perf.REPO_ROOT) or output.exists():
        parser.error("choose a new evidence file outside the repository")
    output.parent.mkdir(parents=True, exist_ok=True)
    import ecom_crawler.web.app as web_app

    logging.disable(logging.INFO)
    dist = perf.APP_DIR / "frontend" / "dist"
    web_app.FRONTEND_DIST_DIR = dist
    perf.check(perf.psutil is not None, "psutil required for browser CPU")
    limits = {"max_urls": PRODUCTS, "max_products": PRODUCTS, "max_seconds": 600, "max_attempts": 1}
    definitions = [
        {"node_id": node, "name": kind + ".example", "limits": limits}
        for kind, node in NODES.items()
    ]
    blocks = []
    result = {"blocks": blocks, "index_sha256": perf.sha256(dist / "index.html")}
    with perf.instrumented_server(products=PRODUCTS, definitions=definitions, max_tasks=2) as ctx:
        ids = start_tasks(ctx)
        result["ids"] = ids
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            result["chromium"] = browser.version
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            try:
                for index in range(len(MODES)):
                    for mode in MODES[index:] + MODES[:index]:
                        page = context.new_page() if mode != "closed" else None
                        try:
                            block = measure(ctx, ids, page, mode, args.seconds)
                            blocks.append(block)
                            print(len(blocks), mode, block["counts"], flush=True)
                        finally:
                            if page is not None:
                                page.close()
            finally:
                context.close()
                browser.close()
        result["summary"] = summarize(blocks)
        result["verification"] = {}
        for kind, task_id in ids.items():
            resp = ctx["client"].raw_request("POST", f"/api/tasks/{task_id}/cancel", {})
            perf.check(resp["status"] == 202, f"cancel failed: {kind}")
            transition = ctx["monitor"].transition_after(
                task_id, "CANCELLED", resp["started_ms"] - 5, timeout_s=15
            )
            result["verification"][kind] = perf.verify_task(
                ctx, task_id, products=PRODUCTS, transition=transition, expected_state="CANCELLED"
            )
    with output.open("x", encoding="utf-8") as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
    print(json.dumps(result["summary"], indent=2))
    perf.check(all(v["passed"] for v in result["verification"].values()), "export mismatch")
    perf.check(
        all(not b["errors"] and min(b["counts"].values()) > 0 for b in blocks),
        "API errors or stalled task",
    )
    perf.check(
        all(result["summary"][k]["within_target"] for k in TARGETS), "progress outside targets"
    )


if __name__ == "__main__":
    main()
