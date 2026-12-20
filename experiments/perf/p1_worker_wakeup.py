#!/usr/bin/env python3
"""SPEC-159D worker claim-wait isolation measurement.

Measures the production ``Worker.run_forever`` loop against a temporary
SQLite ledger and the synthetic fixture site without changing production code.
It separates transaction commit, claim, and first product commit for:

- a new task enqueued at controlled phases of the 0.5 s worker sleep;
- resuming a paused task at controlled phases;
- a queued task waiting for the only slot to become free;
- a task enqueued by an external process through a separate SQLite connection.

Raw JSON is written outside the repository.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import suppress
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
for path in (REPO_ROOT, APP_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from ecom_crawler import execution as execution_module
from ecom_crawler.execution import build_task
from ecom_crawler.runtime import worker as worker_module
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.worker import Worker
from tests.test_execution import RULE_TEMPLATE, fixture_server


def check(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


class WakeSignal:
    """Experimental timeout wake-up signal (not production code)."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self.notify_count = 0
        self.early_wakes = 0
        self.timeout_waits = 0

    def notify(self) -> None:
        with self._lock:
            self.notify_count += 1
        self._event.set()

    def wait(self, timeout_s: float) -> bool:
        woke = self._event.wait(timeout_s)
        self._event.clear()
        with self._lock:
            if woke:
                self.early_wakes += 1
            else:
                self.timeout_waits += 1
        return woke

    def stats(self) -> dict[str, int]:
        with self._lock:
            return {
                "notify_count": self.notify_count,
                "early_wakes": self.early_wakes,
                "timeout_waits": self.timeout_waits,
            }


class WorkerMonitor:
    """Records worker sleeps and task lifecycle commits on one store instance."""

    def __init__(
        self, store: TaskStore, wake_signal: WakeSignal | None = None
    ) -> None:
        self.lock = threading.Condition()
        self.sleep_starts: list[int] = []
        self.sleep_ends: dict[int, int] = {}
        self.claim_calls: list[tuple[int, list[str]]] = []
        self.claims: dict[str, int] = {}
        self.done_commits: dict[str, list[int]] = {}
        self.task_states: dict[str, list[tuple[str, int]]] = {}
        self.db_totals_ns = {"claim": 0, "mark": 0, "update": 0}
        self.wake_signal = wake_signal
        self._store = store
        self._orig_claim = store.claim_tasks
        self._orig_mark = store.mark_item
        self._orig_update = store.update_task
        self._orig_time = worker_module.time

        monitor = self

        class TimeProxy:
            def sleep(self, seconds: float) -> None:
                started = time.time_ns()
                with monitor.lock:
                    monitor.sleep_starts.append(started)
                    monitor.lock.notify_all()
                if monitor.wake_signal is not None:
                    monitor.wake_signal.wait(seconds)
                else:
                    monitor._orig_time.sleep(seconds)
                ended = time.time_ns()
                with monitor.lock:
                    monitor.sleep_ends[started] = ended
                    monitor.lock.notify_all()

            def __getattr__(self, name: str) -> Any:
                return getattr(monitor._orig_time, name)

        self._proxy = TimeProxy()
        worker_module.time = self._proxy

        def claim_tasks(
            owner: str, limit: int, ttl_seconds: float
        ) -> list[tuple[Any, Any]]:
            started = time.time_ns()
            result = monitor._orig_claim(owner, limit, ttl_seconds)
            ended = time.time_ns()
            with monitor.lock:
                monitor.db_totals_ns["claim"] += ended - started
                monitor.claim_calls.append(
                    (ended, [task.task_id for task, _lease in result])
                )
                for task, _lease in result:
                    monitor.claims[task.task_id] = ended
                monitor.lock.notify_all()
            return result

        def mark_item(
            task_id: str,
            item_id: str,
            state: str,
            result: dict[str, Any] | None = None,
            **kwargs: Any,
        ) -> str:
            started = time.time_ns()
            stored = monitor._orig_mark(task_id, item_id, state, result, **kwargs)
            ended = time.time_ns()
            is_product = isinstance(result, dict) and result.get("product_record") is not None
            with monitor.lock:
                monitor.db_totals_ns["mark"] += ended - started
            if stored == "DONE" and is_product:
                with monitor.lock:
                    monitor.done_commits.setdefault(task_id, []).append(ended)
                    monitor.lock.notify_all()
            return stored

        def update_task(task_id: str, **kwargs: Any) -> bool:
            started = time.time_ns()
            updated = monitor._orig_update(task_id, **kwargs)
            ended = time.time_ns()
            state = kwargs.get("state")
            with monitor.lock:
                monitor.db_totals_ns["update"] += ended - started
            if updated and isinstance(state, str):
                with monitor.lock:
                    monitor.task_states.setdefault(task_id, []).append(
                        (state, ended)
                    )
                    monitor.lock.notify_all()
            return updated

        store.claim_tasks = claim_tasks  # type: ignore[method-assign]
        store.mark_item = mark_item  # type: ignore[method-assign]
        store.update_task = update_task  # type: ignore[method-assign]

    def restore(self) -> None:
        worker_module.time = self._orig_time

    def db_stats(self) -> dict[str, float]:
        with self.lock:
            return {
                f"{name}_db_ms": round(value / 1e6, 2)
                for name, value in self.db_totals_ns.items()
            }

    def wait_for(self, predicate: Any, timeout_s: float = 5.0) -> Any:
        deadline = time.monotonic() + timeout_s
        with self.lock:
            while True:
                result = predicate()
                if result:
                    return result
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError("timed out waiting for worker event")
                self.lock.wait(remaining)

    def next_sleep_start(self, after_ns: int) -> int:
        def find() -> int | None:
            for started in self.sleep_starts:
                if started > after_ns:
                    return started
            return None

        return int(self.wait_for(find, timeout_s=5.0))

    def claim_time(self, task_id: str) -> int:
        return int(self.wait_for(lambda: self.claims.get(task_id)))

    def first_done_after(self, task_id: str, after_ns: int) -> int:
        def find() -> int | None:
            for committed in self.done_commits.get(task_id, []):
                if committed > after_ns:
                    return committed
            return None

        return int(self.wait_for(find, timeout_s=8.0))

    def state_time(self, task_id: str, state: str, after_ns: int = 0) -> int:
        def find() -> int | None:
            for seen, committed in self.task_states.get(task_id, []):
                if seen == state and committed >= after_ns:
                    return committed
            return None

        return int(self.wait_for(find, timeout_s=8.0))

    def done_count(self, task_id: str) -> int:
        with self.lock:
            return len(self.done_commits.get(task_id, []))


def sleep_until_ns(target_ns: int) -> None:
    while True:
        remaining_ns = target_ns - time.time_ns()
        if remaining_ns <= 0:
            return
        time.sleep(min(remaining_ns / 1e9, 0.05))


def wait_phase_start(monitor: WorkerMonitor, after_ns: int, offset_ms: float) -> int:
    """Return a sleep start whose scheduled offset is still in the future."""
    cursor = after_ns
    while True:
        started = monitor.next_sleep_start(cursor)
        target = started + int(offset_ms * 1_000_000)
        if target > time.time_ns() + 2_000_000:
            sleep_until_ns(target)
            return started
        cursor = started


def task_summary(
    *,
    kind: str,
    task_id: str,
    offset_ms: float,
    sleep_start_ns: int,
    commit_ns: int,
    claim_ns: int,
    first_done_ns: int,
    sleep_end_ns: int | None,
) -> dict[str, Any]:
    return {
        "kind": kind,
        "task_id": task_id,
        "target_offset_ms": offset_ms,
        "sleep_phase_ms": round((commit_ns - sleep_start_ns) / 1e6, 2),
        "sleep_duration_ms": round((sleep_end_ns - sleep_start_ns) / 1e6, 2)
        if sleep_end_ns is not None
        else None,
        "sleep_end_to_claim_ms": round((claim_ns - sleep_end_ns) / 1e6, 2)
        if sleep_end_ns is not None
        else None,
        "commit_to_claim_ms": round((claim_ns - commit_ns) / 1e6, 2),
        "claim_to_first_done_ms": round((first_done_ns - claim_ns) / 1e6, 2),
        "commit_to_first_done_ms": round((first_done_ns - commit_ns) / 1e6, 2),
    }


def new_task(
    store: TaskStore,
    rule_path: Path,
    task_id: str,
    *,
    products: int = 1,
) -> None:
    task = build_task(
        rule_path=rule_path,
        task_id=task_id,
        task_type="product",
        max_urls=50,
        max_products=products,
        max_seconds=30,
        max_attempts=1,
    )
    store.create_task(task)


def wait_finished(store: TaskStore, task_id: str, timeout_s: float = 12.0) -> str:
    deadline = time.monotonic() + timeout_s
    state = ""
    while time.monotonic() < deadline:
        task = store.get_task(task_id)
        state = task.state if task is not None else ""
        if state in {"FINISHED", "CANCELLED", "PAUSED"}:
            return state
        time.sleep(0.01)
    raise AssertionError(f"task {task_id} did not settle; last state={state}")


def setup_worker(
    root: Path,
    base_url: str,
    *,
    max_tasks: int = 1,
    wake_signal: WakeSignal | None = None,
) -> tuple[TaskStore, Worker, WorkerMonitor, threading.Event, threading.Thread, Path]:
    rules = root / "rules"
    rules.mkdir(parents=True, exist_ok=True)
    rule_path = rules / "rule.yaml"
    rule_path.write_text(RULE_TEMPLATE.replace("__BASE__", base_url), encoding="utf-8")
    store = TaskStore(root / "tasks.db")
    monitor = WorkerMonitor(store, wake_signal)
    worker = Worker(
        store,
        out_root=root / "tasks",
        max_tasks=max_tasks,
        per_domain_rps=10,
    )
    stop = threading.Event()
    thread = threading.Thread(
        target=worker.run_forever,
        kwargs={"stop_event": stop},
        name="p1-worker",
        daemon=True,
    )
    thread.start()
    monitor.next_sleep_start(time.time_ns() - 1_000_000_000)
    return store, worker, monitor, stop, thread, rule_path


def stop_worker(
    store: TaskStore,
    monitor: WorkerMonitor,
    stop: threading.Event,
    thread: threading.Thread,
    task_ids: list[str],
) -> None:
    try:
        for task_id in task_ids:
            task = store.get_task(task_id)
            if task is not None and task.state in {"QUEUED", "RUNNING", "PAUSING"}:
                with suppress(Exception):
                    store.request_cancel(task_id)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            if all(
                (store.get_task(task_id) is None)
                or store.get_task(task_id).state
                not in {"QUEUED", "RUNNING", "PAUSING", "CANCELLING"}
                for task_id in task_ids
            ):
                break
            time.sleep(0.02)
    finally:
        stop.set()
        if monitor.wake_signal is not None:
            monitor.wake_signal.notify()
        thread.join(timeout=10)
        monitor.restore()
        check(not thread.is_alive(), "worker thread did not stop")


def scenario_new_task(phase_offsets: list[float]) -> dict[str, Any]:
    products = 1
    with tempfile.TemporaryDirectory(prefix="p1-worker-new-") as temporary, fixture_server(
        products=products
    ) as base_url:
        root = Path(temporary)
        store, _worker, monitor, stop, thread, rule_path = setup_worker(
            root, base_url
        )
        task_ids: list[str] = []
        samples: list[dict[str, Any]] = []
        try:
            for index, offset_ms in enumerate(phase_offsets, start=1):
                task_id = f"new-{index}"
                new_task(store, rule_path, task_id, products=products)
                task_ids.append(task_id)
                sleep_start = wait_phase_start(monitor, 0, offset_ms)
                store.request_start(task_id)
                commit_ns = time.time_ns()
                claim_ns = monitor.claim_time(task_id)
                first_done_ns = monitor.first_done_after(task_id, commit_ns)
                deadline = time.monotonic() + 5
                sleep_end_ns: int | None = None
                while time.monotonic() < deadline:
                    with monitor.lock:
                        sleep_end_ns = monitor.sleep_ends.get(sleep_start)
                    if sleep_end_ns is not None or claim_ns < sleep_start:
                        break
                    time.sleep(0.002)
                samples.append(
                    task_summary(
                        kind="new",
                        task_id=task_id,
                        offset_ms=offset_ms,
                        sleep_start_ns=sleep_start,
                        commit_ns=commit_ns,
                        claim_ns=claim_ns,
                        first_done_ns=first_done_ns,
                        sleep_end_ns=sleep_end_ns,
                    )
                )
                state = wait_finished(store, task_id)
                check(state == "FINISHED", f"new task {task_id} ended {state}")
            claim_calls = len(monitor.claim_calls)
        finally:
            stop_worker(store, monitor, stop, thread, task_ids)
        return {
            "scenario": "new_task_phase_sweep",
            "poll_interval_ms": 500,
            "samples": samples,
            "claim_tasks_calls": claim_calls,
        }


def scenario_resume(
    phase_offsets: list[float], *, wake: bool = False
) -> dict[str, Any]:
    products = 3
    with tempfile.TemporaryDirectory(prefix="p1-worker-resume-") as temporary, fixture_server(
        products=products
    ) as base_url:
        root = Path(temporary)
        wake_signal = WakeSignal() if wake else None
        store, _worker, monitor, stop, thread, rule_path = setup_worker(
            root, base_url, wake_signal=wake_signal
        )
        task_ids: list[str] = []
        samples: list[dict[str, Any]] = []
        try:
            for index, offset_ms in enumerate(phase_offsets, start=1):
                task_id = f"resume-{index}"
                new_task(store, rule_path, task_id, products=products)
                task_ids.append(task_id)
                wait_phase_start(monitor, 0, 250)
                store.request_start(task_id)
                start_commit = time.time_ns()
                if wake_signal is not None:
                    wake_signal.notify()
                monitor.claim_time(task_id)
                first_done = monitor.first_done_after(task_id, start_commit)
                store.request_pause(task_id)
                paused_at = monitor.state_time(task_id, "PAUSED", first_done)
                check(
                    monitor.done_count(task_id) < products,
                    f"task {task_id} finished before pause could settle",
                )
                resume_sleep_start = wait_phase_start(
                    monitor, paused_at, offset_ms
                )
                store.request_resume(task_id)
                resume_commit = time.time_ns()
                if wake_signal is not None:
                    wake_signal.notify()

                # A resumed task is claimed again; wait for a new claim time.
                def re_claimed(
                    task_id: str = task_id, after_ns: int = first_done
                ) -> int | None:
                    with monitor.lock:
                        for call_ns, claimed_ids in reversed(
                            monitor.claim_calls
                        ):
                            if task_id in claimed_ids and call_ns > after_ns:
                                return call_ns
                    return None

                claim_ns = int(monitor.wait_for(re_claimed, timeout_s=8.0))
                next_done = monitor.first_done_after(task_id, resume_commit)
                deadline = time.monotonic() + 5
                sleep_end_ns: int | None = None
                while time.monotonic() < deadline:
                    with monitor.lock:
                        sleep_end_ns = monitor.sleep_ends.get(resume_sleep_start)
                    if sleep_end_ns is not None:
                        break
                    time.sleep(0.002)
                sample = task_summary(
                    kind="resume",
                    task_id=task_id,
                    offset_ms=offset_ms,
                    sleep_start_ns=resume_sleep_start,
                    commit_ns=resume_commit,
                    claim_ns=claim_ns,
                    first_done_ns=next_done,
                    sleep_end_ns=sleep_end_ns,
                )
                sample["pause_settle_to_resume_sleep_ms"] = round(
                    (resume_sleep_start - paused_at) / 1e6, 2
                )
                samples.append(sample)
                state = wait_finished(store, task_id)
                check(state == "FINISHED", f"resumed task {task_id} ended {state}")
                check(
                    monitor.done_count(task_id) == products,
                    f"resumed task {task_id} committed {monitor.done_count(task_id)} products",
                )
            claim_calls = len(monitor.claim_calls)
        finally:
            stop_worker(store, monitor, stop, thread, task_ids)
        return {
            "scenario": "resume_after_pause_wake"
            if wake
            else "resume_after_pause",
            "poll_interval_ms": 500,
            "wake": wake,
            "wake_stats": wake_signal.stats() if wake_signal is not None else None,
            "samples": samples,
            "claim_tasks_calls": claim_calls,
        }


def scenario_no_slot(rounds: int) -> dict[str, Any]:
    products = 3
    with tempfile.TemporaryDirectory(prefix="p1-worker-slot-") as temporary, fixture_server(
        products=products
    ) as base_url:
        root = Path(temporary)
        store, _worker, monitor, stop, thread, rule_path = setup_worker(
            root, base_url, max_tasks=1
        )
        task_ids: list[str] = []
        samples: list[dict[str, Any]] = []
        try:
            for index in range(1, rounds + 1):
                first_id = f"slot-a-{index}"
                second_id = f"slot-b-{index}"
                new_task(store, rule_path, first_id, products=products)
                new_task(store, rule_path, second_id, products=1)
                task_ids.extend([first_id, second_id])
                wait_phase_start(monitor, 0, 50)
                store.request_start(first_id)
                first_commit = time.time_ns()
                first_claim = monitor.claim_time(first_id)
                monitor.first_done_after(first_id, first_commit)

                store.request_start(second_id)
                second_commit = time.time_ns()
                first_finished = monitor.state_time(first_id, "FINISHED")
                second_claim = monitor.claim_time(second_id)
                second_done = monitor.first_done_after(second_id, second_commit)
                samples.append(
                    {
                        "round": index,
                        "first_task_id": first_id,
                        "second_task_id": second_id,
                        "first_commit_to_claim_ms": round(
                            (first_claim - first_commit) / 1e6, 2
                        ),
                        "second_enqueue_to_first_finish_ms": round(
                            (first_finished - second_commit) / 1e6, 2
                        ),
                        "first_finish_to_second_claim_ms": round(
                            (second_claim - first_finished) / 1e6, 2
                        ),
                        "second_enqueue_to_claim_ms": round(
                            (second_claim - second_commit) / 1e6, 2
                        ),
                        "second_claim_to_first_done_ms": round(
                            (second_done - second_claim) / 1e6, 2
                        ),
                    }
                )
                for task_id in (first_id, second_id):
                    state = wait_finished(store, task_id)
                    check(
                        state == "FINISHED",
                        f"slot task {task_id} ended {state}",
                    )
            claim_calls = len(monitor.claim_calls)
        finally:
            stop_worker(store, monitor, stop, thread, task_ids)
        return {
            "scenario": "no_available_slot",
            "max_tasks": 1,
            "poll_interval_ms": 500,
            "samples": samples,
            "claim_tasks_calls": claim_calls,
        }


def scenario_external(phase_offsets: list[float]) -> dict[str, Any]:
    products = 1
    with tempfile.TemporaryDirectory(prefix="p1-worker-external-") as temporary, fixture_server(
        products=products
    ) as base_url:
        root = Path(temporary)
        store, _worker, monitor, stop, thread, rule_path = setup_worker(
            root, base_url
        )
        db_path = root / "tasks.db"
        task_ids: list[str] = []
        samples: list[dict[str, Any]] = []
        script = (
            "import sys, time\n"
            "from ecom_crawler.runtime.store import TaskStore\n"
            "store = TaskStore(sys.argv[1])\n"
            "store.request_start(sys.argv[2])\n"
            "print(time.time_ns())\n"
        )
        try:
            for index, offset_ms in enumerate(phase_offsets, start=1):
                task_id = f"external-{index}"
                new_task(store, rule_path, task_id, products=products)
                task_ids.append(task_id)
                sleep_start = wait_phase_start(monitor, 0, offset_ms)
                process = subprocess.run(
                    [sys.executable, "-c", script, str(db_path), task_id],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                commit_ns = int(process.stdout.strip().splitlines()[-1])
                claim_ns = monitor.claim_time(task_id)
                first_done_ns = monitor.first_done_after(task_id, commit_ns)
                deadline = time.monotonic() + 5
                sleep_end_ns: int | None = None
                while time.monotonic() < deadline:
                    with monitor.lock:
                        sleep_end_ns = monitor.sleep_ends.get(sleep_start)
                    if sleep_end_ns is not None:
                        break
                    time.sleep(0.002)
                sample = task_summary(
                    kind="external",
                    task_id=task_id,
                    offset_ms=offset_ms,
                    sleep_start_ns=sleep_start,
                    commit_ns=commit_ns,
                    claim_ns=claim_ns,
                    first_done_ns=first_done_ns,
                    sleep_end_ns=sleep_end_ns,
                )
                samples.append(sample)
                state = wait_finished(store, task_id)
                check(
                    state == "FINISHED",
                    f"external task {task_id} ended {state}",
                )
            claim_calls = len(monitor.claim_calls)
        finally:
            stop_worker(store, monitor, stop, thread, task_ids)
        return {
            "scenario": "external_process_enqueue",
            "poll_interval_ms": 500,
            "samples": samples,
            "claim_tasks_calls": claim_calls,
        }


def claim_occurrences(monitor: WorkerMonitor, task_id: str) -> list[int]:
    with monitor.lock:
        return [
            call_ns
            for call_ns, claimed_ids in monitor.claim_calls
            if task_id in claimed_ids
        ]


def wait_claim_after(
    monitor: WorkerMonitor, task_id: str, after_ns: int, timeout_s: float = 8.0
) -> int:
    def find() -> int | None:
        for call_ns in claim_occurrences(monitor, task_id):
            if call_ns > after_ns:
                return call_ns
        return None

    return int(monitor.wait_for(find, timeout_s=timeout_s))


def verify_export(root: Path, task_id: str, expected_products: int) -> dict[str, Any]:
    task_dir = root / "tasks" / task_id
    task_result = task_dir / "task-result.json"
    products = task_dir / "products.jsonl"
    check(task_result.is_file(), f"{task_id} task-result.json missing")
    check(products.is_file(), f"{task_id} products.jsonl missing")
    app_run = task_dir / "app-run"
    target = task_dir / "export"
    execution_module.convert_task_to_run_dir(task_result, products, app_run)
    execution_module.export_run(app_run, target, force=True)
    csv_path = target / "products.csv"
    check(csv_path.is_file(), f"{task_id} export products.csv missing")
    lines = [
        line
        for line in csv_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    check(
        len(lines) == expected_products + 1,
        f"{task_id} export rows={len(lines) - 1} expected={expected_products}",
    )
    return {"csv_rows": len(lines) - 1, "product_lines": len(
        products.read_text(encoding="utf-8").splitlines()
    )}


def measure_single_new(
    base_url: str,
    offset_ms: float,
    *,
    wake: bool,
    index: int,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="p1-worker-compare-") as temporary:
        root = Path(temporary)
        wake_signal = WakeSignal() if wake else None
        store, _worker, monitor, stop, thread, rule_path = setup_worker(
            root, base_url, wake_signal=wake_signal
        )
        task_id = f"compare-{'wake' if wake else 'timeout'}-{index}"
        task_ids = [task_id]
        try:
            new_task(store, rule_path, task_id, products=1)
            sleep_start = wait_phase_start(monitor, 0, offset_ms)
            store.request_start(task_id)
            commit_ns = time.time_ns()
            if wake_signal is not None:
                wake_signal.notify()
            claim_ns = monitor.claim_time(task_id)
            first_done = monitor.first_done_after(task_id, commit_ns)
            state = wait_finished(store, task_id)
            check(state == "FINISHED", f"compare task ended {state}")
            sample = task_summary(
                kind="new_compare",
                task_id=task_id,
                offset_ms=offset_ms,
                sleep_start_ns=sleep_start,
                commit_ns=commit_ns,
                claim_ns=claim_ns,
                first_done_ns=first_done,
                sleep_end_ns=monitor.sleep_ends.get(sleep_start),
            )
            sample["wake"] = wake
            sample["db_stats"] = monitor.db_stats()
            if wake_signal is not None:
                sample["wake_stats"] = wake_signal.stats()
            return sample
        finally:
            stop_worker(store, monitor, stop, thread, task_ids)


def measure_idle(base_url: str, *, wake: bool, duration_s: float = 1.5) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="p1-worker-idle-") as temporary:
        root = Path(temporary)
        wake_signal = WakeSignal() if wake else None
        store, _worker, monitor, stop, thread, _rule_path = setup_worker(
            root, base_url, wake_signal=wake_signal
        )
        try:
            calls_before = len(monitor.claim_calls)
            cpu_before = time.process_time()
            started = time.time_ns()
            time.sleep(duration_s)
            cpu_after = time.process_time()
            ended = time.time_ns()
            return {
                "wake": wake,
                "duration_ms": round((ended - started) / 1e6, 1),
                "claim_calls": len(monitor.claim_calls) - calls_before,
                "cpu_ms": round((cpu_after - cpu_before) * 1000, 1),
                "db_stats": monitor.db_stats(),
                "wake_stats": wake_signal.stats() if wake_signal else None,
            }
        finally:
            stop_worker(store, monitor, stop, thread, [])


def scenario_compare(phase_offsets: list[float]) -> dict[str, Any]:
    with fixture_server(products=1) as base_url:
        samples: list[dict[str, Any]] = []
        for index, offset_ms in enumerate(phase_offsets, start=1):
            samples.append(
                measure_single_new(base_url, offset_ms, wake=False, index=index)
            )
            samples.append(
                measure_single_new(base_url, offset_ms, wake=True, index=index)
            )
        idle = [
            measure_idle(base_url, wake=False),
            measure_idle(base_url, wake=True),
        ]
    return {
        "scenario": "fresh_worker_timeout_vs_wake",
        "poll_interval_ms": 500,
        "samples": samples,
        "idle": idle,
    }


def scenario_prototype() -> dict[str, Any]:
    products = 3
    with tempfile.TemporaryDirectory(prefix="p1-worker-prototype-") as temporary, fixture_server(
        products=products
    ) as base_url:
        root = Path(temporary)
        wake_signal = WakeSignal()
        store, _worker, monitor, stop, thread, rule_path = setup_worker(
            root, base_url, wake_signal=wake_signal
        )
        task_ids: list[str] = []
        checks: dict[str, Any] = {}
        samples: dict[str, Any] = {}
        stopped = False
        try:
            # Early + duplicate notify before any task must not spin the loop.
            calls_before = len(monitor.claim_calls)
            wake_signal.notify()
            wake_signal.notify()
            time.sleep(0.25)
            early_delta = len(monitor.claim_calls) - calls_before
            checks["early_duplicate_notify_claim_calls"] = early_delta
            check(
                1 <= early_delta <= 2,
                f"early duplicate notify caused {early_delta} claim calls",
            )

            export_id = "proto-export"
            new_task(store, rule_path, export_id, products=1)
            task_ids.append(export_id)
            export_sleep_start = wait_phase_start(monitor, 0, 200)
            store.request_start(export_id)
            export_commit = time.time_ns()
            wake_signal.notify()
            export_claim = monitor.claim_time(export_id)
            export_done = monitor.first_done_after(export_id, export_commit)
            check(wait_finished(store, export_id) == "FINISHED", "export task not finished")
            checks["single_claim"] = len(claim_occurrences(monitor, export_id)) == 1
            check(checks["single_claim"], "notify prototype claimed a task twice")
            checks["export"] = verify_export(root, export_id, 1)
            samples["new_task"] = task_summary(
                kind="prototype_new",
                task_id=export_id,
                offset_ms=200,
                sleep_start_ns=export_sleep_start,
                commit_ns=export_commit,
                claim_ns=export_claim,
                first_done_ns=export_done,
                sleep_end_ns=monitor.sleep_ends.get(export_sleep_start),
            )

            # Concurrent enqueue and slot release with max_tasks=1.
            slot_a = "proto-slot-a"
            slot_b = "proto-slot-b"
            new_task(store, rule_path, slot_a, products=2)
            new_task(store, rule_path, slot_b, products=1)
            task_ids.extend([slot_a, slot_b])
            wait_phase_start(monitor, 0, 100)
            barrier = threading.Barrier(3)
            errors: list[BaseException] = []

            def start_task(task_id: str) -> None:
                try:
                    barrier.wait(timeout=3)
                    store.request_start(task_id)
                    wake_signal.notify()
                except BaseException as exc:  # noqa: BLE001 - report from main thread
                    errors.append(exc)

            starters = [
                threading.Thread(target=start_task, args=(task_id,), daemon=True)
                for task_id in (slot_a, slot_b)
            ]
            for starter in starters:
                starter.start()
            barrier.wait(timeout=3)
            for starter in starters:
                starter.join(timeout=5)
            check(not errors, f"concurrent enqueue errors: {errors}")
            for task_id in (slot_a, slot_b):
                state = wait_finished(store, task_id)
                check(state == "FINISHED", f"slot task {task_id} ended {state}")
                check(
                    len(claim_occurrences(monitor, task_id)) == 1,
                    f"slot task {task_id} claimed more than once",
                )
            first_claimed = min(
                (slot_a, slot_b), key=lambda task_id: monitor.claims[task_id]
            )
            second_claimed = slot_b if first_claimed == slot_a else slot_a
            first_finished = monitor.state_time(first_claimed, "FINISHED")
            checks["slot_release_waited_until_first_finished"] = (
                monitor.claims[second_claimed] >= first_finished
            )
            check(
                checks["slot_release_waited_until_first_finished"],
                "second task was claimed before the only slot was free",
            )
            samples["slot_release"] = {
                "first_claimed": first_claimed,
                "second_claimed": second_claimed,
                "first_finish_to_second_claim_ms": round(
                    (monitor.claims[second_claimed] - first_finished) / 1e6, 2
                ),
            }
            checks["slot_export"] = verify_export(root, slot_a, 2)

            # Pause then resume with notification; cancel semantics.
            resume_id = "proto-resume"
            new_task(store, rule_path, resume_id, products=3)
            task_ids.append(resume_id)
            wait_phase_start(monitor, 0, 100)
            store.request_start(resume_id)
            resume_start_commit = time.time_ns()
            wake_signal.notify()
            monitor.claim_time(resume_id)
            first_done = monitor.first_done_after(resume_id, resume_start_commit)
            store.request_pause(resume_id)
            paused_at = monitor.state_time(resume_id, "PAUSED", first_done)
            check(monitor.done_count(resume_id) < 3, "resume task finished before pause")
            wait_phase_start(monitor, paused_at, 100)
            store.request_resume(resume_id)
            resume_commit = time.time_ns()
            wake_signal.notify()
            resume_claim = wait_claim_after(monitor, resume_id, first_done)
            resume_done = monitor.first_done_after(resume_id, resume_commit)
            check(wait_finished(store, resume_id) == "FINISHED", "resumed task not finished")
            checks["resume_done_products"] = monitor.done_count(resume_id)
            check(checks["resume_done_products"] == 3, "resumed task product set differs")
            checks["resume_claim_count"] = len(claim_occurrences(monitor, resume_id))
            check(checks["resume_claim_count"] == 2, "paused task should be claimed twice")
            checks["resume_export"] = verify_export(root, resume_id, 3)
            samples["pause_resume"] = {
                "resume_commit_to_claim_ms": round(
                    (resume_claim - resume_commit) / 1e6, 2
                ),
                "resume_commit_to_first_done_ms": round(
                    (resume_done - resume_commit) / 1e6, 2
                ),
                "paused_at_ms": paused_at,
            }

            cancel_id = "proto-cancel"
            new_task(store, rule_path, cancel_id, products=3)
            task_ids.append(cancel_id)
            wait_phase_start(monitor, 0, 100)
            store.request_start(cancel_id)
            cancel_commit = time.time_ns()
            wake_signal.notify()
            monitor.claim_time(cancel_id)
            monitor.first_done_after(cancel_id, cancel_commit)
            store.request_cancel(cancel_id)
            cancel_state = wait_finished(store, cancel_id)
            check(cancel_state == "CANCELLED", f"cancel task ended {cancel_state}")
            done_at_cancel = monitor.done_count(cancel_id)
            time.sleep(0.15)
            check(
                monitor.done_count(cancel_id) == done_at_cancel,
                "cancelled task kept committing products",
            )
            checks["cancel_done_products"] = done_at_cancel
            check(done_at_cancel < 3, "cancel task finished all products anyway")

            external_id = "proto-external"
            new_task(store, rule_path, external_id, products=1)
            task_ids.append(external_id)
            wait_phase_start(monitor, time.time_ns(), 150)
            script = (
                "import sys, time\n"
                "from ecom_crawler.runtime.store import TaskStore\n"
                "TaskStore(sys.argv[1]).request_start(sys.argv[2])\n"
                "print(time.time_ns())\n"
            )
            process = subprocess.run(
                [sys.executable, "-c", script, str(root / "tasks.db"), external_id],
                check=True,
                capture_output=True,
                text=True,
                timeout=15,
            )
            ext_commit = int(process.stdout.strip().splitlines()[-1])
            ext_claim = monitor.claim_time(external_id)
            ext_wait = (ext_claim - ext_commit) / 1e6
            check(0 < ext_wait < 900, f"external fallback wait {ext_wait} ms")
            check(wait_finished(store, external_id) == "FINISHED", "external task not finished")
            samples["external_fallback"] = {
                "commit_to_claim_ms": round(ext_wait, 2)
            }
            checks["external_timeout_fallback"] = ext_wait > 50

            shutdown_started = time.monotonic()
            stop_worker(store, monitor, stop, thread, task_ids)
            stopped = True
            checks["shutdown_ms"] = round(
                (time.monotonic() - shutdown_started) * 1000, 1
            )
            check(checks["shutdown_ms"] < 500, "notify prototype did not stop promptly")
            checks["db_stats"] = monitor.db_stats()
            checks["wake_stats"] = wake_signal.stats()
        finally:
            if not stopped:
                stop_worker(store, monitor, stop, thread, task_ids)
        return {
            "scenario": "wakeup_prototype_semantics",
            "checks": checks,
            "samples": samples,
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--run-label", default="baseline")
    parser.add_argument(
        "--scenario",
        action="append",
        choices=["new", "resume", "slot", "external", "compare", "prototype"],
        help="Repeatable; defaults to baseline and prototype scenarios.",
    )
    parser.add_argument("--slot-rounds", type=int, default=3)
    args = parser.parse_args(argv)
    evidence = args.evidence_dir.resolve()
    if evidence == REPO_ROOT or REPO_ROOT in evidence.parents:
        parser.error("--evidence-dir must be outside the repository")
    run_dir = evidence / "runs" / args.run_label
    run_dir.mkdir(parents=True, exist_ok=True)
    scenarios = args.scenario or [
        "new",
        "resume",
        "slot",
        "external",
        "compare",
        "prototype",
    ]
    payloads: dict[str, Any] = {}
    for scenario in scenarios:
        started = time.monotonic()
        if scenario == "new":
            payload = scenario_new_task([10, 70, 130, 190, 250, 310, 370, 430])
        elif scenario == "resume":
            payload = scenario_resume([50, 175, 300, 425])
        elif scenario == "slot":
            payload = scenario_no_slot(args.slot_rounds)
        elif scenario == "external":
            payload = scenario_external([100, 300, 450])
        elif scenario == "compare":
            payload = scenario_compare([10, 130, 250, 370, 430])
        else:
            payload = scenario_prototype()
        payload["wall_ms"] = round((time.monotonic() - started) * 1000, 1)
        payloads[scenario] = payload
        (run_dir / f"{scenario}.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        print(
            f"[p1_worker_wakeup] {scenario} done in {payload['wall_ms']} ms",
            flush=True,
        )
    summary = {
        "run_label": args.run_label,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "scenarios": {
            key: {
                "file": f"{key}.json",
                "wall_ms": payload["wall_ms"],
                "samples": len(payload.get("samples", [])),
                "claim_tasks_calls": payload.get("claim_tasks_calls"),
            }
            for key, payload in payloads.items()
        },
    }
    (run_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"Saved evidence to {run_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
