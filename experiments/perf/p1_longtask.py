#!/usr/bin/env python3
"""SPEC-161 managed long-task, cost and slot-handoff measurements.

Runs the built React workbench against isolated temporary SQLite ledgers, a
loopback fixture site and a real managed Worker.  The long-task scenario
interleaves closed-page, foreground-workbench and background-workbench blocks,
records pause/resume/progress timing including DOM and next-paint opportunity,
server/browser CPU, SQLite write-transaction waits, throughput, request and
transport bytes, and verifies product sets and exports after pause/resume,
cancel and natural completion.  The slot scenario records completion, thread
exit, reclaim, next claim and first execution moments for single-slot tasks.

Raw evidence is written outside the repository.  This is a measurement
harness, not production code.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import http.client
import io
import itertools
import json
import logging
import math
import re
import shutil
import socket
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from pathlib import Path
from typing import Any
from unittest import mock
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
for path in (REPO_ROOT, APP_DIR):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from patchright.sync_api import Error as PlaywrightError

from experiments.perf.p1_control import SITE, check, epoch_ms, sha256

try:
    import psutil
except ImportError:  # pragma: no cover - optional fallback
    psutil = None  # type: ignore[assignment]

PRODUCT_PATH = re.compile(r"^/p\d+\.html$")
PROGRESS_TOKEN = re.compile(r"(\d[\d,]*)\s*/\s*(\d[\d,]*)")


def now_ms() -> float:
    return round(time.time_ns() / 1_000_000, 3)


def round1(value: float | None) -> float | None:
    return None if value is None else round(float(value), 1)


def sql_kind(sql: str) -> str | None:
    head = sql.lstrip()[:64].upper()
    if head.startswith("BEGIN IMMEDIATE"):
        return "begin_immediate"
    if head.startswith("BEGIN"):
        return "begin"
    if head.startswith(("INSERT", "UPDATE", "DELETE", "REPLACE")):
        return "write"
    if head.startswith(("CREATE", "ALTER", "DROP")):
        return "ddl"
    if head.startswith(("COMMIT", "END")):
        return "commit_sql"
    if head.startswith("PRAGMA"):
        return "pragma"
    return None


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
    if pathname.startswith("/api/") and pathname.endswith("/events"):
        return "events"
    if pathname.startswith("/api/"):
        return "other_api"
    if pathname.startswith("/assets/"):
        return "asset"
    return "page_or_other"


def summarize_numbers(values: list[float | None]) -> dict[str, Any]:
    clean = sorted(float(value) for value in values if value is not None)
    if not clean:
        return {"n": 0, "min": None, "p50": None, "p95": None, "max": None, "mean": None}
    n = len(clean)
    p95_index = min(n - 1, max(0, math.ceil(0.95 * n) - 1))
    middle = clean[n // 2] if n % 2 else (clean[n // 2 - 1] + clean[n // 2]) / 2
    return {
        "n": n,
        "min": round(clean[0], 1),
        "p50": round(middle, 1),
        "p95": round(clean[p95_index], 1),
        "max": round(clean[-1], 1),
        "mean": round(sum(clean) / n, 1),
    }


def cpu_snapshot() -> dict[str, Any]:
    if psutil is None:
        return {
            "self_user": time.process_time(),
            "self_system": 0.0,
            "children": {},
            "source": "process_time",
        }
    process = psutil.Process()
    times = process.cpu_times()
    children: dict[int, tuple[float, float, float]] = {}
    with suppress(Exception):
        for child in process.children(recursive=True):
            try:
                ct = child.cpu_times()
                children[child.pid] = (child.create_time(), float(ct.user), float(ct.system))
            except (psutil.Error, OSError):
                continue
    return {
        "self_user": float(times.user),
        "self_system": float(times.system),
        "children": children,
        "source": "psutil",
    }


def cpu_delta(start: dict[str, Any], end: dict[str, Any], wall_ms: float) -> dict[str, Any]:
    self_user = max(0.0, end["self_user"] - start["self_user"])
    self_system = max(0.0, end["self_system"] - start["self_system"])
    child_user = 0.0
    child_system = 0.0
    start_children = start.get("children") or {}
    end_children = end.get("children") or {}
    for pid, (created, user, system) in end_children.items():
        if pid in start_children and start_children[pid][0] == created:
            child_user += max(0.0, user - start_children[pid][1])
            child_system += max(0.0, system - start_children[pid][2])
        else:
            child_user += max(0.0, user)
            child_system += max(0.0, system)
    self_total = self_user + self_system
    child_total = child_user + child_system
    wall_s = max(wall_ms / 1000.0, 0.001)
    return {
        "wall_s": round(wall_s, 3),
        "self_user_s": round(self_user, 3),
        "self_system_s": round(self_system, 3),
        "self_total_s": round(self_total, 3),
        "self_core_percent": round(100.0 * self_total / wall_s, 1),
        "children_user_s": round(child_user, 3),
        "children_system_s": round(child_system, 3),
        "children_total_s": round(child_total, 3),
        "children_core_percent": round(100.0 * child_total / wall_s, 1),
    }


class ServerMonitor:
    """Transparent store, SQLite, request and worker-thread instrumentation."""

    def __init__(self) -> None:
        self.lock = threading.Condition()
        self.transitions: list[dict[str, Any]] = []
        self.claim_calls: list[dict[str, Any]] = []
        self.commits: list[dict[str, Any]] = []
        self.commit_seq: dict[str, int] = defaultdict(int)
        self.mark_events: list[dict[str, Any]] = []
        self.rejected: list[dict[str, Any]] = []
        self.inflight: dict[str, set[str]] = defaultdict(set)
        self.requests: list[dict[str, Any]] = []
        self.sql_events: list[tuple[float, float, str, str]] = []
        self.sql_counts: Counter[str] = Counter()
        self.busy_events: list[dict[str, Any]] = []
        self.threads: dict[str, dict[str, Any]] = {}
        self.task_exec: dict[str, dict[str, Any]] = {}
        self.sleeps: list[dict[str, Any]] = []
        self.max_tasks: int | None = None
        self._stack: ExitStack | None = None

    # -- wait helpers -------------------------------------------------------
    def _notify(self) -> None:
        self.lock.notify_all()

    def wait_for(self, predicate: Any, timeout_s: float = 10.0, label: str = "") -> Any:
        deadline = time.monotonic() + timeout_s
        with self.lock:
            while True:
                result = predicate()
                if result:
                    return result
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(f"timed out waiting for {label or 'condition'}")
                self.lock.wait(min(remaining, 0.05))

    def transition_after(
        self, task_id: str, state: str, after_ms: float, timeout_s: float = 10.0
    ) -> dict[str, Any]:
        def find() -> dict[str, Any] | None:
            for item in self.transitions:
                if (
                    item["task_id"] == task_id
                    and item["state"] == state
                    and item["t_ms"] >= after_ms - 0.5
                ):
                    return item
            return None

        return self.wait_for(find, timeout_s=timeout_s, label=f"{task_id}->{state}")

    def transition_between(
        self, task_id: str, state: str, start_ms: float, end_ms: float | None = None
    ) -> dict[str, Any] | None:
        with self.lock:
            for item in self.transitions:
                if item["task_id"] != task_id or item["state"] != state:
                    continue
                if item["t_ms"] < start_ms - 0.5:
                    continue
                if end_ms is not None and item["t_ms"] > end_ms + 0.5:
                    continue
                return item
        return None

    def state_at(self, task_id: str, at_ms: float) -> str | None:
        with self.lock:
            state = None
            for item in self.transitions:
                if item["task_id"] == task_id and item["t_ms"] <= at_ms + 0.5:
                    state = item["state"]
            return state

    def latest_commit_seq(self, task_id: str, at_ms: float | None = None) -> int:
        with self.lock:
            seq = 0
            for item in self.commits:
                if item["task_id"] != task_id:
                    continue
                if at_ms is not None and item["t_end_ms"] > at_ms:
                    continue
                seq = max(seq, int(item["seq"]))
            return seq

    def commit_after(
        self, task_id: str, after_ms: float, timeout_s: float = 8.0
    ) -> dict[str, Any]:
        def find() -> dict[str, Any] | None:
            for item in self.commits:
                if item["task_id"] == task_id and item["t_end_ms"] > after_ms:
                    return item
            return None

        return self.wait_for(find, timeout_s=timeout_s, label=f"{task_id} commit")

    def claim_for(
        self, task_id: str, after_ms: float, timeout_s: float = 10.0
    ) -> dict[str, Any]:
        def find() -> dict[str, Any] | None:
            for item in self.claim_calls:
                if task_id in item["claimed_ids"] and item["t_end_ms"] >= after_ms - 0.5:
                    return item
            return None

        return self.wait_for(find, timeout_s=timeout_s, label=f"{task_id} claim")

    def inflight_products(self, task_id: str) -> int:
        with self.lock:
            return len(self.inflight.get(task_id, set()))

    def alive_task_threads(self, at_ms: float) -> int:
        alive = 0
        with self.lock:
            for entry in self.threads.values():
                start = entry.get("start_ms")
                end = entry.get("exit_ms")
                if start is None or start > at_ms:
                    continue
                if end is None or end > at_ms:
                    alive += 1
        return alive

    def snapshots_for_window(
        self, start_ms: float | None = None, end_ms: float | None = None
    ) -> dict[str, Any]:
        with self.lock:
            sql_buckets: dict[str, list[float]] = defaultdict(list)
            for t_ms, dur_ms, kind, _thread in self.sql_events:
                if start_ms is not None and t_ms < start_ms:
                    continue
                if end_ms is not None and t_ms > end_ms:
                    continue
                sql_buckets[kind].append(dur_ms)
            busy = sum(
                1
                for event in self.busy_events
                if (start_ms is None or event["t_ms"] >= start_ms)
                and (end_ms is None or event["t_ms"] <= end_ms)
            )
            return {
                "sql": {
                    kind: {
                        "count": len(values),
                        "sum_ms": round(sum(values), 2),
                        **{
                            key.replace("min", "min_ms")
                            .replace("p50", "p50_ms")
                            .replace("p95", "p95_ms")
                            .replace("max", "max_ms")
                            .replace("mean", "mean_ms"): value
                            for key, value in summarize_numbers(values).items()
                            if key != "n"
                        },
                    }
                    for kind, values in sql_buckets.items()
                },
                "sqlite_busy_errors": busy,
            }

    # -- wrapper installation ----------------------------------------------
    def install(self, *, time_proxy: bool = True) -> None:
        stack = ExitStack()
        self._stack = stack
        monitor = self
        from ecom_crawler.runtime import store as store_module
        from ecom_crawler.runtime import worker as worker_module
        from ecom_crawler.runtime.store import TaskStore
        from ecom_crawler.runtime.worker import Worker

        orig_connect = store_module.sqlite3.connect

        class TimedConnection(sqlite3.Connection):
            def _with_timing(
                self, kind: str, sql_text: str, fn: Any, *args: Any
            ) -> Any:
                start_ns = time.time_ns()
                try:
                    return fn(*args)
                except sqlite3.OperationalError as exc:
                    text = str(exc).lower()
                    if "locked" in text or "busy" in text:
                        monitor.record_busy(sql_text)
                    raise
                finally:
                    monitor.record_sql(kind, start_ns, time.time_ns(), sql_text)

            def execute(self, sql: Any, *args: Any) -> Any:
                if not isinstance(sql, str):
                    return super().execute(sql, *args)
                kind = sql_kind(sql)
                if kind is None:
                    return super().execute(sql, *args)
                return self._with_timing(kind, sql, super().execute, sql, *args)

            def executemany(self, sql: Any, *args: Any) -> Any:
                if not isinstance(sql, str):
                    return super().executemany(sql, *args)
                kind = sql_kind(sql)
                if kind is None:
                    return super().executemany(sql, *args)
                return self._with_timing(kind, sql, super().executemany, sql, *args)

            def commit(self) -> None:
                return self._with_timing("commit", "COMMIT", super().commit)

        def connect_wrapper(*args: Any, **kwargs: Any) -> Any:
            kwargs.setdefault("factory", TimedConnection)
            return orig_connect(*args, **kwargs)

        stack.enter_context(
            mock.patch.object(store_module.sqlite3, "connect", connect_wrapper)
        )

        real_thread_cls = threading.Thread
        real_threading = threading

        class TrackedThread:
            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self._thread = real_thread_cls(*args, **kwargs)
                self._name = kwargs.get("name") or f"thread-{id(self)}"

            def start(self) -> None:
                started = now_ms()
                self._thread.start()
                if self._name.startswith("task-"):
                    monitor.record_thread_start(self._name, started, now_ms())

            def join(self, timeout: float | None = None) -> Any:
                t0 = now_ms()
                result = self._thread.join(timeout)
                t1 = now_ms()
                if self._name.startswith("task-"):
                    monitor.record_thread_join(self._name, t0, t1)
                return result

            def __getattr__(self, name: str) -> Any:
                return getattr(self._thread, name)

        class ThreadingProxy:
            def Thread(self, *args: Any, **kwargs: Any) -> Any:
                return TrackedThread(*args, **kwargs)

            def __getattr__(self, name: str) -> Any:
                return getattr(real_threading, name)

        stack.enter_context(
            mock.patch.object(worker_module, "threading", ThreadingProxy())
        )

        if time_proxy:
            real_time = worker_module.time

            class TimeProxy:
                def sleep(self, seconds: float) -> None:
                    t0 = now_ms()
                    entry = {"start_ms": t0, "end_ms": None, "seconds": seconds}
                    with monitor.lock:
                        monitor.sleeps.append(entry)
                    try:
                        return real_time.sleep(seconds)
                    finally:
                        entry["end_ms"] = now_ms()

                def __getattr__(self, name: str) -> Any:
                    return getattr(real_time, name)

            stack.enter_context(mock.patch.object(worker_module, "time", TimeProxy()))

        orig_transition = TaskStore._transition

        def transition_wrapper(self_store: Any, *args: Any, **kwargs: Any) -> Any:
            result = orig_transition(self_store, *args, **kwargs)
            task_id = args[0] if args else kwargs.get("task_id")
            action = kwargs.get("action")
            monitor.record_transition(
                str(task_id),
                str(result.state),
                "transition:" + str(action),
                now_ms(),
                inflight=monitor.inflight_products(str(task_id)),
            )
            return result

        stack.enter_context(
            mock.patch.object(TaskStore, "_transition", transition_wrapper)
        )

        orig_update_task = TaskStore.update_task

        def update_task_wrapper(
            self_store: Any, *args: Any, **kwargs: Any
        ) -> bool:
            task_id = args[0] if args else kwargs.get("task_id")
            result = orig_update_task(self_store, *args, **kwargs)
            new_state = kwargs.get("state")
            if result and isinstance(new_state, str):
                monitor.record_transition(
                    str(task_id),
                    new_state,
                    "update_task",
                    now_ms(),
                    inflight=monitor.inflight_products(str(task_id)),
                )
            return result

        stack.enter_context(
            mock.patch.object(TaskStore, "update_task", update_task_wrapper)
        )

        orig_claim_tasks = TaskStore.claim_tasks

        def claim_tasks_wrapper(
            self_store: Any, *args: Any, **kwargs: Any
        ) -> Any:
            t_start = now_ms()
            owner = args[0] if args else kwargs.get("owner")
            limit = args[1] if len(args) > 1 else kwargs.get("limit")
            result = orig_claim_tasks(self_store, *args, **kwargs)
            t_end = now_ms()
            claimed_ids = [task.task_id for task, _lease in result]
            record = {
                "t_start_ms": t_start,
                "t_end_ms": t_end,
                "limit": int(limit) if limit is not None else None,
                "owner": owner,
                "claimed_ids": claimed_ids,
                "alive_task_threads": monitor.alive_task_threads(t_end),
            }
            with monitor.lock:
                monitor.claim_calls.append(record)
                for task_id in claimed_ids:
                    monitor.transitions.append(
                        {
                            "task_id": task_id,
                            "state": "RUNNING",
                            "source": "claim_tasks",
                            "t_ms": t_end,
                            "inflight": 0,
                        }
                    )
                monitor._notify()
            return result

        stack.enter_context(
            mock.patch.object(TaskStore, "claim_tasks", claim_tasks_wrapper)
        )

        orig_claim_items = TaskStore.claim_items

        def claim_items_wrapper(
            self_store: Any, *args: Any, **kwargs: Any
        ) -> Any:
            task_id = args[0] if args else kwargs.get("task_id")
            result = orig_claim_items(self_store, *args, **kwargs)
            with monitor.lock:
                for item in result:
                    if getattr(item, "item_type", "") == "product":
                        monitor.inflight[str(task_id)].add(str(item.item_id))
            return result

        stack.enter_context(
            mock.patch.object(TaskStore, "claim_items", claim_items_wrapper)
        )

        orig_mark_item = TaskStore.mark_item

        def mark_item_wrapper(self_store: Any, *args: Any, **kwargs: Any) -> str:
            task_id = str(args[0] if args else kwargs.get("task_id"))
            item_id = str(args[1] if len(args) > 1 else kwargs.get("item_id"))
            requested_state = args[2] if len(args) > 2 else kwargs.get("state")
            result_arg = args[3] if len(args) > 3 else kwargs.get("result")
            t_start = now_ms()
            stored = orig_mark_item(self_store, *args, **kwargs)
            t_end = now_ms()
            is_product = (
                isinstance(result_arg, dict)
                and result_arg.get("product_record") is not None
            )
            product = (
                result_arg.get("product_record")
                if isinstance(result_arg, dict)
                else None
            )
            source_url = product.get("source_url") if isinstance(product, dict) else None
            name = product.get("name") if isinstance(product, dict) else None
            with monitor.lock:
                monitor.inflight[task_id].discard(item_id)
                monitor.mark_events.append(
                    {
                        "task_id": task_id,
                        "item_id": item_id,
                        "requested_state": requested_state,
                        "stored_state": stored,
                        "is_product": is_product,
                        "t_start_ms": t_start,
                        "t_end_ms": t_end,
                    }
                )
                if stored == "DONE" and is_product:
                    monitor.commit_seq[task_id] += 1
                    monitor.commits.append(
                        {
                            "task_id": task_id,
                            "item_id": item_id,
                            "seq": monitor.commit_seq[task_id],
                            "t_start_ms": t_start,
                            "t_end_ms": t_end,
                            "source_url": source_url,
                            "name": name,
                        }
                    )
                elif requested_state == "DONE" and stored == "FAILED":
                    monitor.rejected.append(
                        {
                            "task_id": task_id,
                            "item_id": item_id,
                            "t_start_ms": t_start,
                            "t_end_ms": t_end,
                            "result": result_arg if isinstance(result_arg, dict) else {},
                        }
                    )
                monitor._notify()
            return stored

        stack.enter_context(
            mock.patch.object(TaskStore, "mark_item", mark_item_wrapper)
        )

        orig_run_task = Worker._run_task

        def run_task_wrapper(
            self_worker: Any, task: Any, lease: Any, *args: Any, **kwargs: Any
        ) -> Any:
            monitor.record_exec(task.task_id, "start", now_ms())
            try:
                return orig_run_task(self_worker, task, lease, *args, **kwargs)
            finally:
                ended = now_ms()
                monitor.record_exec(task.task_id, "end", ended)
                monitor.record_thread_exit(f"task-{task.task_id}", ended)

        stack.enter_context(
            mock.patch.object(Worker, "_run_task", run_task_wrapper)
        )
        self._stack = stack

    def uninstall(self) -> None:
        if self._stack is not None:
            self._stack.close()
            self._stack = None

    # -- recording ----------------------------------------------------------
    def record_transition(
        self, task_id: str, state: str, source: str, t_ms: float, *, inflight: int = 0
    ) -> None:
        with self.lock:
            self.transitions.append(
                {
                    "task_id": task_id,
                    "state": state,
                    "source": source,
                    "t_ms": t_ms,
                    "inflight": inflight,
                }
            )
            self._notify()

    def record_sql(self, kind: str, start_ns: int, end_ns: int, sql_text: str) -> None:
        duration_ms = round((end_ns - start_ns) / 1_000_000, 4)
        t_ms = round(end_ns / 1_000_000, 3)
        with self.lock:
            self.sql_counts[kind] += 1
            if kind in {"begin_immediate", "write", "commit", "ddl"}:
                self.sql_events.append(
                    (t_ms, duration_ms, kind, threading.current_thread().name)
                )

    def record_busy(self, sql_text: str) -> None:
        with self.lock:
            self.busy_events.append(
                {
                    "t_ms": now_ms(),
                    "thread": threading.current_thread().name,
                    "sql": sql_text[:60],
                }
            )

    def record_thread_start(self, name: str, t0: float, t1: float) -> None:
        task_id = name.removeprefix("task-")
        with self.lock:
            entry = self.threads.setdefault(name, {"task_id": task_id})
            entry["start_ms"] = t1
            self._notify()

    def record_thread_join(self, name: str, t0: float, t1: float) -> None:
        with self.lock:
            entry = self.threads.setdefault(
                name, {"task_id": name.removeprefix("task-")}
            )
            entry.setdefault("join_calls", []).append(
                {"start_ms": t0, "end_ms": t1}
            )
            self._notify()

    def record_thread_exit(self, name: str, t_ms: float) -> None:
        with self.lock:
            entry = self.threads.setdefault(
                name, {"task_id": name.removeprefix("task-")}
            )
            entry["exit_ms"] = t_ms
            self._notify()

    def record_exec(self, task_id: str, phase: str, t_ms: float) -> None:
        with self.lock:
            entry = self.task_exec.setdefault(task_id, {})
            entry[f"{phase}_ms"] = t_ms
            self._notify()

    def record_request(self, entry: dict[str, Any]) -> None:
        with self.lock:
            self.requests.append(entry)


class InstrumentedApp:
    def __init__(self, app: Any, monitor: ServerMonitor) -> None:
        self.app = app
        self.monitor = monitor

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        start_ms = now_ms()
        info: dict[str, Any] = {
            "method": scope.get("method", ""),
            "path": scope.get("path", ""),
            "query": (scope.get("query_string") or b"").decode("latin-1"),
            "start_ms": start_ms,
            "end_ms": None,
            "status": None,
            "header_bytes": 0,
            "body_bytes": 0,
            "wire_bytes": 0,
            "error": None,
        }

        async def send_wrapper(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                status = int(message.get("status") or 0)
                headers = message.get("headers") or []
                header_bytes = len(f"HTTP/1.1 {status} X\r\n".encode())
                for raw_name, raw_value in headers:
                    header_bytes += len(raw_name) + len(raw_value) + 4
                header_bytes += 2
                info["status"] = status
                info["header_bytes"] = header_bytes
            elif message.get("type") == "http.response.body":
                info["body_bytes"] += len(message.get("body") or b"")
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            info["error"] = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            info["end_ms"] = now_ms()
            info["wire_bytes"] = info["header_bytes"] + info["body_bytes"]
            self.monitor.record_request(info)


class ApiClient:
    def __init__(self, origin: str) -> None:
        parsed = urlsplit(origin)
        self.origin = origin
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 80
        self.conn = http.client.HTTPConnection(self.host, self.port, timeout=20)
        self.log: list[dict[str, Any]] = []

    def raw_request(self, method: str, path: str, body: Any | None = None) -> dict[str, Any]:
        data = None if body is None else json.dumps(body).encode("utf-8")
        headers = {
            "Origin": self.origin,
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(data))
        started = now_ms()
        last_error: Exception | None = None
        response = None
        raw = b""
        for attempt in range(2):
            started = now_ms()
            try:
                self.conn.request(method, path, body=data, headers=headers)
                response = self.conn.getresponse()
                raw = response.read()
                break
            except (
                http.client.HTTPException,
                OSError,
                TimeoutError,
            ) as exc:
                last_error = exc
                with suppress(Exception):
                    self.conn.close()
                self.conn = http.client.HTTPConnection(self.host, self.port, timeout=20)
                if attempt == 1:
                    raise AssertionError(f"{method} {path} failed: {last_error}") from exc
        ended = now_ms()
        assert response is not None
        status = response.status
        resp_headers = dict(response.getheaders())
        payload = None
        try:
            text = raw.decode("utf-8")
            payload = json.loads(text) if text else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            payload = None
        record = {
            "method": method,
            "path": path,
            "status": status,
            "started_ms": started,
            "ended_ms": ended,
            "ms": round(ended - started, 2),
            "bytes_received": len(raw),
            "payload": payload,
            "headers": resp_headers,
            "raw": raw,
        }
        self.log.append(record)
        return record

    def close(self) -> None:
        with suppress(Exception):
            self.conn.close()


def seed_workbench_nodes(
    root: Path, origin: str, definitions: list[dict[str, Any]]
) -> Path:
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
            activated_by="p1-longtask",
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
    for index, definition in enumerate(definitions):
        stamp = (
            now if index == len(definitions) - 1 else f"2026-01-01T00:00:0{index}Z"
        )
        store.create_workbench_task(
            WorkbenchNode(
                node_id=definition["node_id"],
                node_type="task",
                name=definition["name"],
                sort_order=index,
                created_at=stamp,
                updated_at=stamp,
            ),
            WorkbenchTaskDef(
                node_id=definition["node_id"],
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
                limits=definition["limits"],
                created_at=stamp,
                updated_at=stamp,
            ),
        )
    return rules


@contextmanager
def instrumented_server(
    *,
    products: int,
    definitions: list[dict[str, Any]],
    max_tasks: int,
    per_domain_rps: float = 10.0,
) -> Iterator[dict[str, Any]]:
    import uvicorn
    from ecom_crawler.runtime.store import TaskStore
    from ecom_crawler.web.app import create_app
    from tests.test_execution import fixture_server

    root = Path(tempfile.mkdtemp(prefix="ecom-p1-longtask-"))
    fixture_requests: list[str] = []
    monitor = ServerMonitor()
    monitor.max_tasks = max_tasks
    server = None
    thread = None
    client: ApiClient | None = None
    with (
        fixture_server(products=products, requests=fixture_requests) as fixture,
        socket.socket() as listener,
    ):
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        rules = seed_workbench_nodes(root, fixture, definitions)
        app = create_app(
            root / "tasks.db",
            root / "tasks",
            rules,
            manage_worker=True,
            max_tasks=max_tasks,
            per_domain_rps=per_domain_rps,
        )
        monitor.install()
        wrapped = InstrumentedApp(app, monitor)
        server = uvicorn.Server(
            uvicorn.Config(wrapped, access_log=False, timeout_graceful_shutdown=8)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        thread.start()
        try:
            until = time.monotonic() + 12
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= until:
                    raise RuntimeError("FastAPI test server did not start")
                time.sleep(0.025)
            client = ApiClient(origin)
            yield {
                "origin": origin,
                "fixture": fixture,
                "fixture_requests": fixture_requests,
                "root": root,
                "store": TaskStore(root / "tasks.db"),
                "server": server,
                "thread": thread,
                "monitor": monitor,
                "client": client,
            }
        finally:
            try:
                if server is not None:
                    with suppress(Exception):
                        cleanup_store = TaskStore(root / "tasks.db")
                        for item in cleanup_store.list_tasks({}):
                            if item.state in {"QUEUED", "RUNNING", "PAUSING"}:
                                with suppress(Exception):
                                    cleanup_store.request_cancel(item.task_id)
                        time.sleep(0.35)
            finally:
                if client is not None:
                    client.close()
                if server is not None:
                    server.should_exit = True
                if thread is not None:
                    thread.join(timeout=20)
                    check(not thread.is_alive(), "FastAPI test server did not exit")
                check(
                    not any(t.name == "managed-worker" for t in threading.enumerate()),
                    "managed worker thread did not exit",
                )
                monitor.uninstall()
                shutil.rmtree(root, ignore_errors=True)
                check(not root.exists(), f"temporary ledger root was not removed: {root}")


# ---------------------------------------------------------------------------
# Browser instrumentation
# ---------------------------------------------------------------------------

BROWSER_SCRIPT = r"""
({ nodeIds = [] } = {}) => {
  const epoch = () => +(performance.timeOrigin + performance.now()).toFixed(2);
  const state = { snapshots: [], clicks: [], paints: [], started_at: epoch() };
  window.__p1long = state;
  const read = () => {
    const rows = Array.from(document.querySelectorAll('tr[aria-label^="运行 "]')).map((row) => ({
      label: row.getAttribute('aria-label') || '',
      text: (row.innerText || '').trim(),
    }));
    const treeNodes = {};
    for (const id of nodeIds) {
      const node = document.querySelector(`[data-tree-node-id="${id}"]`);
      treeNodes[id] = node ? (node.innerText || '').trim() : '';
    }
    const summary = document.querySelector('[role="tabpanel"][aria-label="运行摘要"]');
    const notices = Array.from(document.querySelectorAll("[data-p1-notice]")).map(
      (node) => (node.innerText || '').trim(),
    );
    const texts = Array.from(
      document.querySelectorAll('[role="alert"], [role="status"]'),
    ).map((node) => (node.innerText || '').trim()).filter(Boolean);
    const busy = Array.from(
      document.querySelectorAll('button[aria-busy="true"]'),
    ).map((node) => node.getAttribute("aria-label") || "");
    return {
      rows,
      treeNodes,
      summary: summary ? (summary.innerText || "").trim() : "",
      notices,
      texts,
      busy,
    };
  };
  let last = "";
  let queued = false;
  const snapshot = () => {
    queued = false;
    const snap = read();
    const key = JSON.stringify(snap);
    if (key === last) return;
    last = key;
    snap.t = epoch();
    const index = state.snapshots.length;
    state.snapshots.push(snap);
    setTimeout(() => {
      state.paints.push({ t: epoch(), snapshot_t: snap.t, index });
    }, 0);
  };
  const schedule = () => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(snapshot);
  };
  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target.closest("button") : null;
    state.clicks.push({
      t: epoch(),
      label: target
        ? (target.getAttribute("aria-label") || target.innerText || "").trim()
        : "",
    });
  }, true);
  const observer = new MutationObserver(schedule);
  observer.observe(document.documentElement, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ["aria-label", "aria-busy", "disabled", "class", "style", "data-state"],
  });
  snapshot();
  setInterval(schedule, 500);
}
"""


def main_world_evaluate(page: Any, expression: str) -> Any:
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


def row_matches(snapshot: dict[str, Any], task_id: str, token: str) -> bool:
    for row in snapshot.get("rows", []):
        label = row.get("label", "")
        text = row.get("text", "")
        if (task_id in label or task_id in text) and (
            token in label or token in text
        ):
            return True
    return False


def row_text(snapshot: dict[str, Any], task_id: str) -> str:
    for row in snapshot.get("rows", []):
        if task_id in row.get("label", "") or task_id in row.get("text", ""):
            return row.get("text", "")
    return ""


def first_snapshot_time(
    snapshots: list[dict[str, Any]], predicate: Any, after_browser_ms: float
) -> dict[str, Any] | None:
    for snap in snapshots:
        if float(snap["t"]) >= after_browser_ms - 0.5 and predicate(snap):
            return snap
    return None


def paint_after_snapshot(
    paints: list[dict[str, Any]], snapshot: dict[str, Any] | None
) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    target_t = snapshot["t"]
    for paint in paints:
        if paint.get("snapshot_t") == target_t:
            return paint
    return None


def progress_tokens(text: str) -> list[tuple[int, int]]:
    tokens = []
    for match in PROGRESS_TOKEN.finditer(text or ""):
        try:
            tokens.append(
                (
                    int(match.group(1).replace(",", "")),
                    int(match.group(2).replace(",", "")),
                )
            )
        except ValueError:
            continue
    return tokens


def area_progress(text: str, total: int) -> int | None:
    matches = [processed for processed, denom in progress_tokens(text) if denom == total]
    return max(matches) if matches else None


def walk_json(node: Any) -> Iterator[Any]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk_json(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk_json(value)


def payload_task_state(node: Any, task_id: str, state: str) -> bool:
    for item in walk_json(node):
        if not isinstance(item, dict):
            continue
        if item.get("task_id") == task_id and item.get("state") == state:
            return True
    return False


def payload_task_processed(node: Any, task_id: str, target: int) -> bool:
    for item in walk_json(node):
        if not isinstance(item, dict) or item.get("task_id") != task_id:
            continue
        candidates: list[Any] = [item.get("processed_products")]
        counts = item.get("counts")
        if isinstance(counts, dict):
            candidates.append(counts.get("processed_products"))
        for value in candidates:
            if isinstance(value, (int, float)) and value >= target:
                return True
    return False


class BrowserSession:
    def __init__(
        self,
        context: Any,
        origin: str,
        *,
        node_ids: list[str],
        selected_id: str,
        other_id: str,
    ) -> None:
        self.context = context
        self.origin = origin
        self.node_ids = node_ids
        self.selected_id = selected_id
        self.other_id = other_id
        self.page: Any = None
        self.session_id = 0
        self.page_requests: list[dict[str, Any]] = []
        self.cdp_entries: list[dict[str, Any]] = []
        self.snapshots: list[dict[str, Any]] = []
        self.clicks: list[dict[str, Any]] = []
        self.paints: list[dict[str, Any]] = []
        self.resources: list[dict[str, Any]] = []
        self.opened_at_ms: float | None = None
        self.ready_at_ms: float | None = None
        self.closed_at_ms: float | None = None
        self.clock: dict[str, Any] | None = None
        self.cdp_session: Any = None
        self.cdp_error: str | None = None
        self.hidden = False
        self._open_requests: dict[int, dict[str, Any]] = {}
        self._cdp_map: dict[str, dict[str, Any]] = {}
        self._buffer_index = {
            "snapshots": 0,
            "clicks": 0,
            "paints": 0,
            "resources": 0,
        }

    def open(self, session_id: int) -> dict[str, Any]:
        from patchright.sync_api import expect

        self.session_id = session_id
        started = now_ms()
        self.page = self.context.new_page()
        self.page.set_default_timeout(15_000)
        self._attach_network()
        self.page.goto(f"{self.origin}/workbench", wait_until="domcontentloaded")
        self.page.evaluate(BROWSER_SCRIPT, {"nodeIds": self.node_ids})
        self.page.evaluate(
            "() => performance.setResourceTimingBufferSize(5000)"
        )
        expect(
            self.page.get_by_role(
                "row", name=re.compile(f"^运行 {re.escape(self.selected_id)}，")
            )
        ).to_be_visible(timeout=15_000)
        expect(
            self.page.get_by_role(
                "row", name=re.compile(f"^运行 {re.escape(self.other_id)}，")
            )
        ).to_be_visible(timeout=15_000)
        self.page.get_by_role(
            "row", name=re.compile(f"^运行 {re.escape(self.selected_id)}，")
        ).click()
        self.page.get_by_role("tab", name="运行摘要").click()
        expect(self.page.get_by_role("tabpanel", name="运行摘要")).to_contain_text(
            self.selected_id, timeout=10_000
        )
        for node_id in self.node_ids:
            expect(
                self.page.locator(f'[data-tree-node-id="{node_id}"]')
            ).to_be_visible(timeout=10_000)
        self.clock = calibrate_clock(self.page)
        self.opened_at_ms = started
        self.flush()
        self.page.wait_for_timeout(350)
        self.flush()
        self.ready_at_ms = now_ms()
        return {
            "session_id": self.session_id,
            "opened_at_ms": self.opened_at_ms,
            "ready_at_ms": self.ready_at_ms,
            "clock": self.clock,
        }

    def close(self) -> None:
        if self.page is None:
            return
        self.flush()
        with suppress(Exception):
            if self.cdp_session is not None:
                self.cdp_session.detach()
        with suppress(Exception):
            self.page.close()
        self.closed_at_ms = now_ms()
        self.page = None
        self.cdp_session = None
        self.hidden = False

    @property
    def offset_ms(self) -> float:
        return float(self.clock["offset_ms"]) if self.clock else 0.0

    def _attach_network(self) -> None:
        page = self.page
        requests = self.page_requests
        open_map = self._open_requests
        session_id = self.session_id

        def path_of(request: Any) -> str:
            parsed = urlsplit(request.url)
            return parsed.path + (f"?{parsed.query}" if parsed.query else "")

        def on_request(request: Any) -> None:
            entry = {
                "session": session_id,
                "url": path_of(request),
                "method": request.method,
                "started": epoch_ms(),
                "ended": None,
                "status": None,
                "ms": None,
                "body_bytes": None,
                "json": None,
            }
            requests.append(entry)
            open_map[id(request)] = entry

        def on_response(response: Any) -> None:
            request = response.request
            entry = open_map.pop(id(request), None)
            if entry is None:
                target = path_of(request)
                for item in reversed(requests):
                    if (
                        item["url"] == target
                        and item["method"] == request.method
                        and item["ended"] is None
                    ):
                        entry = item
                        break
            if entry is None:
                return
            entry["ended"] = epoch_ms()
            entry["status"] = response.status
            entry["ms"] = round(entry["ended"] - entry["started"], 2)
            path = entry["url"]
            if urlsplit(path).path.startswith("/api/") and "/events" not in path:
                try:
                    body = response.body()
                except PlaywrightError:
                    body = None
                if body is not None:
                    entry["body_bytes"] = len(body)
                    try:
                        text = body.decode("utf-8")
                    except UnicodeDecodeError:
                        text = ""
                    if text and len(text) <= 600_000:
                        try:
                            entry["json"] = json.loads(text)
                        except json.JSONDecodeError:
                            entry["json"] = None

        def on_failed(request: Any) -> None:
            entry = open_map.pop(id(request), None)
            if entry is None:
                return
            entry["ended"] = epoch_ms()
            entry["status"] = 0
            entry["ms"] = round(entry["ended"] - entry["started"], 2)
            entry["error"] = str(request.failure)

        page.on("request", on_request)
        page.on("response", on_response)
        page.on("requestfailed", on_failed)

        cdp_entries = self.cdp_entries
        cdp_map = self._cdp_map

        def on_request_will_be_sent(params: dict[str, Any]) -> None:
            request_id = params.get("requestId")
            request = params.get("request") or {}
            if not request_id:
                return
            url = request.get("url", "")
            parsed = urlsplit(url)
            target = parsed.path + (f"?{parsed.query}" if parsed.query else "")
            entry = cdp_map.get(request_id)
            if entry is None:
                entry = {
                    "session": session_id,
                    "request_id": request_id,
                    "url": target,
                    "method": request.get("method", ""),
                    "started": epoch_ms(),
                    "status": None,
                    "encoded_bytes": 0,
                    "mime": None,
                    "error": None,
                }
                cdp_map[request_id] = entry
                cdp_entries.append(entry)
            else:
                entry["url"] = target
                entry["method"] = request.get("method", entry["method"])

        def on_response_received(params: dict[str, Any]) -> None:
            entry = cdp_map.get(params.get("requestId"))
            if entry is None:
                return
            response = params.get("response") or {}
            entry["status"] = response.get("status")
            entry["mime"] = response.get("mimeType")

        def on_loading_finished(params: dict[str, Any]) -> None:
            entry = cdp_map.get(params.get("requestId"))
            if entry is None:
                return
            entry["encoded_bytes"] = int(params.get("encodedDataLength") or 0)
            entry["finished"] = epoch_ms()

        def on_loading_failed(params: dict[str, Any]) -> None:
            entry = cdp_map.get(params.get("requestId"))
            if entry is None:
                return
            entry["error"] = params.get("errorText")
            entry["finished"] = epoch_ms()

        try:
            self.cdp_session = self.context.new_cdp_session(page)
            self.cdp_session.send("Network.enable")
            self.cdp_session.on("Network.requestWillBeSent", on_request_will_be_sent)
            self.cdp_session.on("Network.responseReceived", on_response_received)
            self.cdp_session.on("Network.loadingFinished", on_loading_finished)
            self.cdp_session.on("Network.loadingFailed", on_loading_failed)
        except (PlaywrightError, AttributeError) as exc:
            self.cdp_session = None
            self.cdp_error = str(exc)

    def flush(self) -> None:
        if self.page is None:
            return
        try:
            data = self.page.evaluate(
                """(state) => {
                  const s = window.__p1long;
                  if (!s) return null;
                  return {
                    snapshots: s.snapshots.slice(state.snapshots),
                    clicks: s.clicks.slice(state.clicks),
                    paints: s.paints.slice(state.paints),
                    resources: performance.getEntriesByType("resource")
                      .slice(state.resources)
                      .map((entry) => ({
                        name: entry.name,
                        started_epoch: +(performance.timeOrigin + entry.startTime).toFixed(2),
                        ended_epoch: +(performance.timeOrigin + entry.responseEnd).toFixed(2),
                        transfer_size: entry.transferSize,
                        encoded_body_size: entry.encodedBodySize,
                        initiator: entry.initiatorType,
                      })),
                  };
                }""",
                dict(self._buffer_index),
            )
        except (PlaywrightError, OSError):
            return
        if not data:
            return
        new_snapshots = data.get("snapshots") or []
        new_clicks = data.get("clicks") or []
        new_paints = data.get("paints") or []
        new_resources = data.get("resources") or []
        self.snapshots.extend(new_snapshots)
        self.clicks.extend(new_clicks)
        self.paints.extend(new_paints)
        self.resources.extend(new_resources)
        self._buffer_index["snapshots"] += len(new_snapshots)
        self._buffer_index["clicks"] += len(new_clicks)
        self._buffer_index["paints"] += len(new_paints)
        self._buffer_index["resources"] += len(new_resources)

    def latest_snapshot(self) -> dict[str, Any] | None:
        if self.page is None:
            return None
        try:
            return self.page.evaluate(
                "() => { const s = window.__p1long; return s && s.snapshots.length ? s.snapshots[s.snapshots.length - 1] : null; }"
            )
        except (PlaywrightError, OSError):
            return None

    def wait_snapshot(
        self, predicate: Any, timeout_s: float = 10.0, *, after_t: float | None = None
    ) -> dict[str, Any] | None:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            snap = self.latest_snapshot()
            if (
                snap is not None
                and (after_t is None or float(snap["t"]) >= after_t - 0.5)
                and predicate(snap)
            ):
                return snap
            time.sleep(0.025)
        return None

    def wait_row(self, task_id: str, token: str, timeout_s: float = 10.0) -> dict[str, Any] | None:
        return self.wait_snapshot(
            lambda snap: row_matches(snap, task_id, token), timeout_s=timeout_s
        )

    def latest_click(self, label_part: str) -> dict[str, Any] | None:
        if self.page is None:
            return None
        try:
            clicks = self.page.evaluate(
                "() => window.__p1long ? window.__p1long.clicks.slice(-6) : []"
            )
        except (PlaywrightError, OSError):
            return None
        for entry in reversed(clicks or []):
            if label_part in (entry.get("label") or ""):
                return entry
        return None

    def click_button(self, label: str, expected_click_part: str) -> float:
        assert self.page is not None
        self.page.get_by_role("button", name=label, exact=True).click()
        clicked = self.latest_click(expected_click_part)
        check(clicked is not None, f"click timestamp missing for {expected_click_part}")
        return float(clicked["t"])

    def hide(self) -> None:
        assert self.page is not None
        main_world_evaluate(
            self.page,
            """(() => {
              Object.defineProperty(document, "visibilityState", {
                configurable: true,
                value: "hidden",
              });
              document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
            })()""",
        )
        self.hidden = True

    def show(self) -> None:
        assert self.page is not None
        main_world_evaluate(
            self.page,
            """(() => {
              delete document.visibilityState;
              document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
            })()""",
        )
        self.hidden = False


# ---------------------------------------------------------------------------
# Response and request helpers
# ---------------------------------------------------------------------------

def first_read(
    requests: list[dict[str, Any]],
    after_ms: float,
    predicate: Any,
    *,
    session_id: int | None = None,
) -> dict[str, Any] | None:
    candidates = []
    for item in requests:
        if session_id is not None and item.get("session") != session_id:
            continue
        if item.get("ended") is None:
            continue
        if item["ended"] < after_ms - 0.5:
            continue
        if not urlsplit(item["url"]).path.startswith("/api/"):
            continue
        payload = item.get("json")
        if payload is None:
            continue
        if predicate(item, payload):
            candidates.append(item)
    if not candidates:
        return None
    return min(candidates, key=lambda item: float(item["ended"]))


def first_state_read(
    requests: list[dict[str, Any]],
    task_id: str,
    state: str,
    after_ms: float,
    *,
    session_id: int | None,
) -> dict[str, Any] | None:
    return first_read(
        requests,
        after_ms,
        lambda item, payload: payload_task_state(payload, task_id, state),
        session_id=session_id,
    )


def first_progress_read(
    requests: list[dict[str, Any]],
    task_id: str,
    target_seq: int,
    after_ms: float,
    *,
    session_id: int | None,
) -> dict[str, Any] | None:
    return first_read(
        requests,
        after_ms,
        lambda item, payload: payload_task_processed(payload, task_id, target_seq),
        session_id=session_id,
    )


def summarize_requests_window(
    requests: list[dict[str, Any]],
    start_ms: float | None,
    end_ms: float | None,
    *,
    bytes_key: str = "body_bytes",
    session_id: int | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    total = {"count": 0, "bytes": 0}
    for item in requests:
        if session_id is not None and item.get("session") != session_id:
            continue
        started = item.get("started")
        if started is None:
            continue
        if start_ms is not None and started < start_ms:
            continue
        if end_ms is not None and started > end_ms:
            continue
        path = item.get("url", "")
        category = request_category(path)
        bucket = out.setdefault(category, {"count": 0, "bytes": 0})
        bucket["count"] += 1
        amount = int(item.get(bytes_key) or 0)
        bucket["bytes"] += amount
        total["count"] += 1
        total["bytes"] += amount
    out["total"] = total
    return out


def api_window_requests(
    requests: list[dict[str, Any]], start_ms: float | None, end_ms: float | None
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    total = {"count": 0, "bytes": 0}
    for item in requests:
        started = item.get("start_ms")
        if started is None:
            continue
        if start_ms is not None and started < start_ms:
            continue
        if end_ms is not None and started > end_ms:
            continue
        path = item.get("path", "")
        category = request_category(path)
        bucket = out.setdefault(category, {"count": 0, "bytes": 0})
        bucket["count"] += 1
        amount = int(item.get("wire_bytes") or 0)
        bucket["bytes"] += amount
        total["count"] += 1
        total["bytes"] += amount
    out["total"] = total
    return out


def post_request_in(
    requests: list[dict[str, Any]],
    path: str,
    after_ms: float,
    *,
    session_id: int,
) -> dict[str, Any] | None:
    candidates = []
    for item in requests:
        if item.get("session") != session_id:
            continue
        if item.get("method") != "POST" or item.get("url") != path:
            continue
        if item.get("started", 0) >= after_ms - 2:
            candidates.append(item)
    if not candidates:
        return None
    return min(candidates, key=lambda item: float(item["started"]))


def pause_checkpoint(ctx: dict[str, Any], task_id: str) -> dict[str, Any]:
    store = ctx["store"]
    root: Path = ctx["root"]
    counts = store.item_counts(task_id, "product")
    processed = counts.get("DONE", 0) + counts.get("EXCLUDED", 0) + counts.get("FAILED", 0)
    progress_path = root / "tasks" / task_id / "task-progress.json"
    deadline = time.monotonic() + 0.5
    progress_counts = None
    progress_state = None
    matched = False
    while time.monotonic() < deadline:
        if progress_path.is_file():
            try:
                payload = json.loads(progress_path.read_text(encoding="utf-8"))
                if not isinstance(payload, dict):
                    payload = {}
                progress_state = payload.get("state")
                progress_counts = payload.get("counts") or {}
            except (
                OSError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                AttributeError,
            ):
                progress_counts = None
            if (
                progress_state == "PAUSED"
                and progress_counts
                and progress_counts.get("processed_products") == processed
                and progress_counts.get("valid_products") == counts.get("DONE", 0)
            ):
                matched = True
                break
        time.sleep(0.01)
    return {
        "ledger_counts": counts,
        "processed": processed,
        "identity": processed == counts.get("DONE", 0) + counts.get("EXCLUDED", 0) + counts.get("FAILED", 0),
        "progress_state": progress_state,
        "progress_counts": progress_counts,
        "progress_matches_ledger": matched,
    }


def derive_pause(sample: dict[str, Any], session: dict[str, Any] | None,
                 browser_requests: list[dict[str, Any]], products: int) -> None:
    click_t = sample.get("click_t")
    pausing_commit = sample.get("pausing_commit_ms")
    paused_commit = sample.get("paused_commit_ms")
    session_id = sample.get("session_id")
    offset = float(session["clock"]["offset_ms"]) if session and session.get("clock") else 0.0
    snapshots = session["snapshots"] if session else []
    paints = session["paints"] if session else []

    def snap_after(predicate: Any, after_browser: float) -> dict[str, Any] | None:
        return first_snapshot_time(snapshots, predicate, after_browser)

    if click_t is not None:
        click_py = click_t - offset
        submit_snap = snap_after(
            lambda snap: any(
                "提交中" in row.get("text", "") or "提交中" in row.get("label", "")
                for row in snap.get("rows", [])
            ) or bool(snap.get("busy")),
            click_t,
        )
        pausing_snap = snap_after(
            lambda snap: row_matches(snap, sample.get("task_id", ""), "暂停中"), click_t
        )
        paused_snap = snap_after(
            lambda snap: row_matches(snap, sample.get("task_id", ""), "已暂停"), click_t
        )
        post = None
        if session_id is not None:
            post = post_request_in(
                browser_requests, sample.get("pause_path", ""), click_py, session_id=session_id
            )
        feedback_times = [
            value
            for value in (
                submit_snap["t"] - click_t if submit_snap else None,
                pausing_snap["t"] - click_t if pausing_snap else None,
            )
            if value is not None
        ]
        sample.update(
            {
                "click_to_feedback_dom_ms": round1(min(feedback_times))
                if feedback_times
                else None,
                "click_to_submitting_dom_ms": round1(
                    submit_snap["t"] - click_t if submit_snap else None
                ),
                "click_to_pausing_dom_ms": round1(
                    pausing_snap["t"] - click_t if pausing_snap else None
                ),
                "click_to_paused_dom_ms": round1(
                    paused_snap["t"] - click_t if paused_snap else None
                ),
                "click_to_request_sent_ms": round1(
                    (post["started"] + offset) - click_t if post else None
                ),
                "post_rtt_ms": post["ms"] if post else None,
                "post_status": post["status"] if post else None,
            }
        )
        if pausing_snap is not None:
            paint = paint_after_snapshot(paints, pausing_snap)
            sample["pausing_dom_to_paint_ms"] = round1(
                paint["t"] - pausing_snap["t"] if paint else None
            )
            if pausing_commit is not None:
                sample["pausing_commit_to_dom_ms"] = round1(
                    pausing_snap["t"] - (pausing_commit + offset)
                )
            sample["pausing_dom_t_ms"] = pausing_snap["t"]
        if paused_snap is not None:
            paint = paint_after_snapshot(paints, paused_snap)
            sample["paused_dom_to_paint_ms"] = round1(
                paint["t"] - paused_snap["t"] if paint else None
            )
            if paused_commit is not None:
                sample["paused_commit_to_dom_ms"] = round1(
                    paused_snap["t"] - (paused_commit + offset)
                )
                if paint:
                    sample["paused_commit_to_paint_ms"] = round1(
                        paint["t"] - (paused_commit + offset)
                    )
            sample["paused_dom_t_ms"] = paused_snap["t"]

    if sample.get("mode") != "foreground":
        return
    if pausing_commit is not None:
        read = first_state_read(
            browser_requests,
            sample.get("task_id", ""),
            "PAUSING",
            pausing_commit,
            session_id=session_id,
        )
        sample["pausing_commit_to_first_read_ms"] = round1(
            read["ended"] - pausing_commit if read else None
        )
        sample["pausing_first_read"] = (
            {"url": read["url"], "status": read["status"], "ended_ms": read["ended"]}
            if read
            else None
        )
        if read and session and sample.get("pausing_dom_t_ms") is not None:
            sample["pausing_first_read_to_dom_ms"] = round1(
                sample["pausing_dom_t_ms"] - (read["ended"] + offset)
            )
    if paused_commit is not None:
        read = first_state_read(
            browser_requests,
            sample.get("task_id", ""),
            "PAUSED",
            paused_commit,
            session_id=session_id,
        )
        sample["paused_commit_to_first_read_ms"] = round1(
            read["ended"] - paused_commit if read else None
        )
        sample["paused_first_read"] = (
            {"url": read["url"], "status": read["status"], "ended_ms": read["ended"]}
            if read
            else None
        )
        if read and sample.get("paused_dom_t_ms") is not None:
            sample["paused_first_read_to_dom_ms"] = round1(
                sample["paused_dom_t_ms"] - (read["ended"] + offset)
            )


def derive_resume(sample: dict[str, Any], session: dict[str, Any] | None,
                  browser_requests: list[dict[str, Any]], products: int) -> None:
    click_t = sample.get("click_t")
    queued_commit = sample.get("queued_commit_ms")
    running_commit = sample.get("running_commit_ms")
    session_id = sample.get("session_id")
    offset = float(session["clock"]["offset_ms"]) if session and session.get("clock") else 0.0
    snapshots = session["snapshots"] if session else []
    paints = session["paints"] if session else []

    def snap_after(predicate: Any, after_browser: float) -> dict[str, Any] | None:
        return first_snapshot_time(snapshots, predicate, after_browser)

    if click_t is not None:
        click_py = click_t - offset
        submitting = snap_after(
            lambda snap: any(
                "提交中" in row.get("text", "") or "提交中" in row.get("label", "")
                for row in snap.get("rows", [])
            ) or bool(snap.get("busy")),
            click_t,
        )
        queued_snap = snap_after(
            lambda snap: row_matches(snap, sample.get("task_id", ""), "排队中"), click_t
        )
        running_snap = snap_after(
            lambda snap: row_matches(snap, sample.get("task_id", ""), "运行中"), click_t
        )
        post = None
        if session_id is not None:
            post = post_request_in(
                browser_requests, sample.get("resume_path", ""), click_py, session_id=session_id
            )
        sample.update(
            {
                "click_to_submitting_dom_ms": round1(
                    submitting["t"] - click_t if submitting else None
                ),
                "click_to_queued_dom_ms": round1(
                    queued_snap["t"] - click_t if queued_snap else None
                ),
                "click_to_running_dom_ms": round1(
                    running_snap["t"] - click_t if running_snap else None
                ),
                "click_to_request_sent_ms": round1(
                    (post["started"] + offset) - click_t if post else None
                ),
                "post_rtt_ms": post["ms"] if post else None,
                "post_status": post["status"] if post else None,
            }
        )
        if queued_snap is not None:
            paint = paint_after_snapshot(paints, queued_snap)
            sample["queued_dom_to_paint_ms"] = round1(
                paint["t"] - queued_snap["t"] if paint else None
            )
            if queued_commit is not None:
                sample["queued_commit_to_dom_ms"] = round1(
                    queued_snap["t"] - (queued_commit + offset)
                )
            sample["queued_dom_t_ms"] = queued_snap["t"]
        if running_snap is not None:
            paint = paint_after_snapshot(paints, running_snap)
            sample["running_dom_to_paint_ms"] = round1(
                paint["t"] - running_snap["t"] if paint else None
            )
            if running_commit is not None:
                sample["running_commit_to_dom_ms"] = round1(
                    running_snap["t"] - (running_commit + offset)
                )
                if paint:
                    sample["running_commit_to_paint_ms"] = round1(
                        paint["t"] - (running_commit + offset)
                    )
            sample["running_dom_t_ms"] = running_snap["t"]

    if sample.get("mode") != "foreground":
        return
    for state, commit, dom_key in (
        ("QUEUED", queued_commit, "queued_dom_t_ms"),
        ("RUNNING", running_commit, "running_dom_t_ms"),
    ):
        if commit is None:
            continue
        read = first_state_read(
            browser_requests,
            sample.get("task_id", ""),
            state,
            commit,
            session_id=session_id,
        )
        sample[f"{state.lower()}_commit_to_first_read_ms"] = round1(
            read["ended"] - commit if read else None
        )
        sample[f"{state.lower()}_first_read"] = (
            {"url": read["url"], "status": read["status"], "ended_ms": read["ended"]}
            if read
            else None
        )
        if read and sample.get(dom_key) is not None:
            sample[f"{state.lower()}_first_read_to_dom_ms"] = round1(
                sample[dom_key] - (read["ended"] + offset)
            )


# ---------------------------------------------------------------------------
# Verification helpers
# ---------------------------------------------------------------------------

def _item_source_url(item: Any) -> str | None:
    result = item.result or {}
    product = result.get("product_record")
    if isinstance(product, dict) and product.get("source_url"):
        return product.get("source_url")
    if result.get("source_url"):
        return result.get("source_url")
    preview = result.get("product_preview")
    if isinstance(preview, dict) and preview.get("source_url"):
        return preview.get("source_url")
    return (result.get("product") or {}).get("source_url")


def verify_task(
    ctx: dict[str, Any],
    task_id: str,
    *,
    products: int,
    transition: dict[str, Any],
    expected_state: str,
    expected_products: int | None = None,
) -> dict[str, Any]:
    store = ctx["store"]
    client: ApiClient = ctx["client"]
    monitor: ServerMonitor = ctx["monitor"]
    task = store.get_task(task_id)
    check(task is not None, f"task {task_id} missing for verification")
    ledger_state_counts = store.item_counts(task_id, "product")
    items = store.items(task_id, "product")
    done_items = [item for item in items if item.state == "DONE"]
    commits = [item for item in monitor.commits if item["task_id"] == task_id]
    commit_urls = [item["source_url"] for item in commits if item["source_url"]]
    unique_done = set(commit_urls)
    failed_items = [
        {
            "url": item.url,
            "reason": (item.result or {}).get("reason"),
            "failure_class": (item.result or {}).get("failure_class"),
        }
        for item in items
        if item.state == "FAILED"
    ]
    item_urls = {url for url in (_item_source_url(item) for item in done_items) if url}
    detail_payload = client.raw_request("GET", f"/api/tasks/{task_id}")["payload"]
    summary_counts = (detail_payload or {}).get("counts") or {}
    check(isinstance(summary_counts, dict) and summary_counts, "task counts missing")
    export_resp = client.raw_request("GET", f"/api/tasks/{task_id}/export")
    check(export_resp["status"] == 200, f"export failed: {export_resp['status']}")
    export_zip = export_resp["raw"]
    zip_names: list[str] = []
    zip_products_rows: list[dict[str, str]] = []
    zip_records_urls: list[str] = []
    with zipfile.ZipFile(io.BytesIO(export_zip)) as archive:
        zip_names = sorted(archive.namelist())
        if "products.csv" in zip_names:
            text = archive.read("products.csv").decode("utf-8-sig")
            zip_products_rows = list(csv.DictReader(io.StringIO(text)))
        if "records.jsonl" in zip_names:
            for line in archive.read("records.jsonl").decode("utf-8-sig").splitlines():
                if line.strip():
                    zip_records_urls.append(json.loads(line).get("source_url"))
    task_dir = ctx["root"] / "tasks" / task_id
    task_files = sorted(path.name for path in task_dir.iterdir()) if task_dir.is_dir() else []
    products_jsonl_urls: list[str] = []
    jsonl_path = task_dir / "products.jsonl"
    if jsonl_path.is_file():
        for line in jsonl_path.read_text(encoding="utf-8-sig").splitlines():
            if line.strip():
                url = json.loads(line).get("source_url")
                if url:
                    products_jsonl_urls.append(url)
    export_csv_urls = [row.get("source_url") for row in zip_products_rows]
    request_log: list[dict[str, Any]] = []
    req_path = task_dir / "requests.ndjson"
    if req_path.is_file():
        request_log = [
            json.loads(line)
            for line in req_path.read_text(encoding="utf-8-sig").splitlines()
            if line.strip()
        ]
    product_path_counts: Counter[str] = Counter()
    for entry in request_log:
        url = str(entry.get("url") or "")
        path = urlsplit(url).path
        if PRODUCT_PATH.match(path):
            product_path_counts[path] += 1
    duplicate_fetches = {
        path: count for path, count in product_path_counts.items() if count > 1
    }
    fetched_paths = set(product_path_counts)
    done_paths = {urlsplit(url).path for url in unique_done}
    counts_identity = (
        summary_counts.get("processed_products")
        == summary_counts.get("valid_products", 0)
        + summary_counts.get("excluded_products", 0)
        + summary_counts.get("failed_products", 0)
    )
    committed_after_transition = [
        item
        for item in commits
        if item["t_end_ms"] > transition["t_ms"] + 0.5
    ]
    records_ok: bool | None = None
    if "records.jsonl" in zip_names:
        records_ok = set(zip_records_urls) == unique_done
    result: dict[str, Any] = {
        "task_id": task_id,
        "state": task.state,
        "outcome": task.outcome,
        "stop_reason": task.stop_reason,
        "counts": summary_counts,
        "ledger_state_counts": ledger_state_counts,
        "detail_counts": summary_counts,
        "identity_counts": counts_identity,
        "commits": len(commits),
        "done_items": len(done_items),
        "failed_items": failed_items,
        "unique_commit_urls": len(unique_done),
        "duplicate_commit_urls": len(commits) - len(unique_done),
        "commit_urls_match_items": unique_done == item_urls,
        "products_jsonl_lines": len(products_jsonl_urls),
        "products_jsonl_urls_match": set(products_jsonl_urls) == unique_done,
        "export_zip_names": zip_names,
        "export_products_rows": len(zip_products_rows),
        "export_csv_urls_match": set(filter(None, export_csv_urls)) == unique_done,
        "records_jsonl_present": "records.jsonl" in zip_names,
        "records_jsonl_urls_match": records_ok,
        "remote_product_fetches": sum(product_path_counts.values()),
        "unique_remote_product_paths": len(fetched_paths),
        "accepted_paths_fetched": done_paths <= fetched_paths,
        "duplicate_remote_product_fetches": duplicate_fetches,
        "task_files": task_files,
        "committed_after_transition": committed_after_transition,
        "product_candidates": summary_counts.get("product_candidates"),
        "expected_products": expected_products if expected_products is not None else products,
    }
    checks = [
        result["state"] == expected_state,
        result["identity_counts"],
        result["commits"] == result["done_items"],
        result["unique_commit_urls"] == result["commits"],
        result["commit_urls_match_items"],
        result["products_jsonl_urls_match"],
        result["export_csv_urls_match"],
        result["export_products_rows"] == result["commits"],
        records_ok is not False,
        not duplicate_fetches,
        result["accepted_paths_fetched"],
        not committed_after_transition if expected_state == "CANCELLED" else True,
    ]
    if expected_products is not None:
        checks.append(result["commits"] == expected_products)
        checks.append(summary_counts.get("valid_products") == expected_products)
    result["passed"] = all(checks)
    result["failed_checks"] = [
        name
        for name, ok in zip(
            [
                "state",
                "identity_counts",
                "commits_eq_done",
                "unique_commit_urls",
                "commit_urls_match_items",
                "products_jsonl_urls_match",
                "export_csv_urls_match",
                "export_rows",
                "records_jsonl",
                "no_duplicate_fetches",
                "accepted_paths_fetched",
                "no_commit_after_transition",
                "expected_count",
                "valid_count",
            ],
            checks,
        )
        if not ok
    ]
    return result


# ---------------------------------------------------------------------------
# Long-task scenario
# ---------------------------------------------------------------------------

def mode_orders() -> list[list[str]]:
    return [
        ["closed", "foreground", "background"],
        ["background", "foreground", "closed"],
        ["foreground", "background", "closed"],
        ["closed", "background", "foreground"],
    ]


def session_archive(sess: BrowserSession) -> dict[str, Any]:
    return {
        "session_id": sess.session_id,
        "opened_at_ms": sess.opened_at_ms,
        "ready_at_ms": sess.ready_at_ms,
        "closed_at_ms": sess.closed_at_ms,
        "clock": sess.clock,
        "snapshots": list(sess.snapshots),
        "clicks": list(sess.clicks),
        "paints": list(sess.paints),
        "resources": list(sess.resources),
    }


def apply_resource_timings(
    sessions_raw: list[dict[str, Any]], requests_all: list[dict[str, Any]]
) -> None:
    """Replace delayed Playwright event times with browser resource timings."""
    sessions = {entry["session_id"]: entry for entry in sessions_raw}
    by_session: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for item in requests_all:
        by_session[item["session"]].append(item)
    for session_id, requests in by_session.items():
        session = sessions.get(session_id)
        if not session:
            continue
        offset = float((session.get("clock") or {}).get("offset_ms") or 0.0)
        resources_by_url: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for resource in session.get("resources") or []:
            parsed = urlsplit(str(resource.get("name") or ""))
            path = parsed.path + (f"?{parsed.query}" if parsed.query else "")
            resources_by_url[path].append(resource)
        requests_by_url: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for entry in requests:
            requests_by_url[entry["url"]].append(entry)
        for url, entries in requests_by_url.items():
            resources = sorted(
                resources_by_url.get(url, []),
                key=lambda item: float(item.get("started_epoch") or 0),
            )
            if not resources:
                continue
            ordered_entries = sorted(
                entries, key=lambda item: float(item.get("started") or 0)
            )
            for entry, resource in zip(ordered_entries, resources):
                started_epoch = resource.get("started_epoch")
                ended_epoch = resource.get("ended_epoch")
                if started_epoch is None or ended_epoch is None:
                    continue
                entry["_pw_started"] = entry.get("started")
                entry["_pw_ended"] = entry.get("ended")
                entry["started"] = round(float(started_epoch) - offset, 2)
                entry["ended"] = round(float(ended_epoch) - offset, 2)
                entry["ms"] = round(entry["ended"] - entry["started"], 2)
                entry["timing_source"] = "performance_resource"
                entry["transfer_size"] = resource.get("transfer_size")
                entry["encoded_body_size"] = resource.get("encoded_body_size")


def run_longtask(args: argparse.Namespace, evidence: Path) -> dict[str, Any]:
    from patchright.sync_api import sync_playwright

    products = int(args.products)
    rounds = int(args.rounds)
    pairs_per_block = int(args.pairs)
    selected_node = "n-selected"
    other_node = "n-other"
    completion_node = "n-complete"
    limits = {
        "max_urls": products,
        "max_products": products,
        "max_seconds": 600,
        "max_attempts": 1,
    }
    definitions = [
        {"node_id": other_node, "name": "other.example", "limits": dict(limits)},
        {"node_id": selected_node, "name": "selected.example", "limits": dict(limits)},
        {
            "node_id": completion_node,
            "name": "complete.example",
            "limits": {
                "max_urls": 10,
                "max_products": 10,
                "max_seconds": 60,
                "max_attempts": 1,
            },
        },
    ]
    run_dir = evidence / "runs" / args.run_label
    run_dir.mkdir(parents=True, exist_ok=True)
    result: dict[str, Any] = {
        "scenario": "longtask",
        "meta": {
            "run_label": args.run_label,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "python": sys.version,
            "platform": sys.platform,
            "products_per_task": products,
            "rounds": rounds,
            "pairs_per_block": pairs_per_block,
            "dist_index_sha256": sha256(args.frontend_dist / "index.html"),
            "frontend_dist": str(args.frontend_dist).replace("\\", "/"),
        },
        "blocks": [],
        "pause_samples": [],
        "resume_samples": [],
        "progress_samples": [],
        "background_restore_samples": [],
        "pause_checkpoints": [],
        "page_opens": [],
        "verification": {},
    }
    sessions_raw: list[dict[str, Any]] = []
    browser_requests_all: list[dict[str, Any]] = []
    cdp_entries_all: list[dict[str, Any]] = []
    session: BrowserSession | None = None
    session_counter = 0

    with instrumented_server(
        products=products,
        definitions=definitions,
        max_tasks=2,
        per_domain_rps=10.0,
    ) as ctx:
        origin = ctx["origin"]
        monitor: ServerMonitor = ctx["monitor"]
        fixture_requests: list[str] = ctx["fixture_requests"]
        store = ctx["store"]
        client: ApiClient = ctx["client"]
        selected_resp = client.raw_request(
            "POST", f"/api/workbench/tasks/{selected_node}/start", {}
        )
        check(selected_resp["status"] == 202, f"selected start failed: {selected_resp}")
        selected_id = str(selected_resp["payload"]["task"]["task_id"])
        other_resp = client.raw_request(
            "POST", f"/api/workbench/tasks/{other_node}/start", {}
        )
        check(other_resp["status"] == 202, f"other start failed: {other_resp}")
        other_id = str(other_resp["payload"]["task"]["task_id"])
        result["meta"].update(
            {"selected_task_id": selected_id, "other_task_id": other_id}
        )
        started_at = now_ms()
        deadline = time.monotonic() + 60
        while True:
            selected_task = store.get_task(selected_id)
            other_task = store.get_task(other_id)
            check(selected_task is not None and other_task is not None, "task disappeared")
            if (
                selected_task.state == "RUNNING"
                and other_task.state == "RUNNING"
            ):
                break
            check(
                time.monotonic() < deadline,
                f"tasks not running: {selected_task.state}, {other_task.state}",
            )
            time.sleep(0.025)
        while True:
            counts_selected = store.item_counts(selected_id, "product")
            counts_other = store.item_counts(other_id, "product")
            if (
                sum(counts_selected.values()) == products
                and sum(counts_other.values()) == products
            ):
                break
            check(time.monotonic() < deadline, "discovery did not reach product count")
            time.sleep(0.05)
        result["meta"]["startup_ms"] = round1(now_ms() - started_at)
        result["meta"]["discovery_ready_at_ms"] = now_ms()

        def archive_current() -> None:
            if session is None:
                return
            session.flush()
            data = session_archive(session)
            for index, entry in enumerate(sessions_raw):
                if entry["session_id"] == session.session_id:
                    sessions_raw[index] = data
                    return
            sessions_raw.append(data)

        def close_current() -> None:
            nonlocal session
            if session is None:
                return
            session.flush()
            archived = session_archive(session)
            for index, entry in enumerate(sessions_raw):
                if entry["session_id"] == session.session_id:
                    sessions_raw[index] = archived
                    break
            else:
                sessions_raw.append(archived)
            browser_requests_all.extend(session.page_requests)
            cdp_entries_all.extend(session.cdp_entries)
            session.close()
            session = None

        def api_pair(mode: str, round_index: int, pair_index: int) -> dict[str, Any]:
            pair: dict[str, Any] = {
                "mode": mode,
                "round": round_index,
                "pair": pair_index,
            }
            pair_start = now_ms()
            pause_resp = client.raw_request(
                "POST", f"/api/tasks/{selected_id}/pause", {}
            )
            check(pause_resp["status"] == 202, f"pause API failed: {pause_resp}")
            pausing_transition = monitor.transition_after(
                selected_id, "PAUSING", pause_resp["started_ms"] - 5, timeout_s=10
            )
            paused_transition = monitor.transition_after(
                selected_id, "PAUSED", pause_resp["started_ms"] - 5, timeout_s=12
            )
            checkpoint = pause_checkpoint(ctx, selected_id)
            pause = {
                "mode": mode,
                "task_id": selected_id,
                "session_id": session.session_id if session else None,
                "request_sent_ms": pause_resp["started_ms"],
                "request_received_ms": pause_resp["ended_ms"],
                "request_rtt_ms": pause_resp["ms"],
                "response_state": (pause_resp.get("payload") or {}).get("state"),
                "pausing_commit_ms": pausing_transition["t_ms"],
                "paused_commit_ms": paused_transition["t_ms"],
                "request_to_pausing_commit_ms": round1(
                    pausing_transition["t_ms"] - pause_resp["started_ms"]
                ),
                "request_to_paused_commit_ms": round1(
                    paused_transition["t_ms"] - pause_resp["started_ms"]
                ),
                "pausing_to_paused_settle_ms": round1(
                    paused_transition["t_ms"] - pausing_transition["t_ms"]
                ),
                "inflight_at_pause": pausing_transition.get("inflight"),
                "inflight_after_settle": monitor.inflight_products(selected_id),
                "pause_checkpoint": checkpoint,
                "click_t": None,
                "pause_path": f"/api/tasks/{selected_id}/pause",
            }
            pair["pause"] = pause
            result["pause_checkpoints"].append(
                {"task_id": selected_id, "mode": mode, **checkpoint}
            )
            pair["pause_done_ms"] = now_ms()
            resume_resp = client.raw_request(
                "POST", f"/api/tasks/{selected_id}/resume", {}
            )
            check(resume_resp["status"] == 202, f"resume API failed: {resume_resp}")
            queued_transition = monitor.transition_after(
                selected_id, "QUEUED", resume_resp["started_ms"] - 5, timeout_s=10
            )
            claim = monitor.claim_for(
                selected_id, resume_resp["started_ms"] - 5, timeout_s=12
            )
            running_transition = monitor.transition_after(
                selected_id, "RUNNING", resume_resp["started_ms"] - 5, timeout_s=12
            )
            commit = monitor.commit_after(
                selected_id, running_transition["t_ms"], timeout_s=10
            )
            resume = {
                "mode": mode,
                "task_id": selected_id,
                "session_id": session.session_id if session else None,
                "request_sent_ms": resume_resp["started_ms"],
                "request_received_ms": resume_resp["ended_ms"],
                "request_rtt_ms": resume_resp["ms"],
                "response_state": (resume_resp.get("payload") or {}).get("state"),
                "queued_commit_ms": queued_transition["t_ms"],
                "running_commit_ms": running_transition["t_ms"],
                "running_commit_ms_via_claim": running_transition["t_ms"],
                "request_to_queued_commit_ms": round1(
                    queued_transition["t_ms"] - resume_resp["started_ms"]
                ),
                "queued_to_running_claim_ms": round1(
                    running_transition["t_ms"] - queued_transition["t_ms"]
                ),
                "claim_call": {
                    "t_start_ms": claim.get("t_start_ms"),
                    "t_end_ms": claim.get("t_end_ms"),
                    "limit": claim.get("limit"),
                    "alive_task_threads": claim.get("alive_task_threads"),
                    "duration_ms": round1(
                        claim["t_end_ms"] - claim["t_start_ms"]
                    ),
                },
                "exec_start_ms": monitor.task_exec.get(selected_id, {}).get(
                    "start_ms"
                ),
                "first_commit_ms": commit["t_end_ms"],
                "first_commit_seq": commit["seq"],
                "queued_to_first_commit_ms": round1(
                    commit["t_end_ms"] - queued_transition["t_ms"]
                ),
                "running_to_first_commit_ms": round1(
                    commit["t_end_ms"] - running_transition["t_ms"]
                ),
                "resume_path": f"/api/tasks/{selected_id}/resume",
                "click_t": None,
            }
            if resume["exec_start_ms"] is not None:
                resume["running_to_exec_start_ms"] = round1(
                    resume["exec_start_ms"] - running_transition["t_ms"]
                )
                resume["queued_to_exec_start_ms"] = round1(
                    resume["exec_start_ms"] - queued_transition["t_ms"]
                )
            pair["resume"] = resume
            pair["wall_ms"] = round1(now_ms() - pair_start)
            return pair

        def foreground_pair(round_index: int, pair_index: int) -> dict[str, Any]:
            assert session is not None and session.page is not None
            page = session.page
            pair: dict[str, Any] = {
                "mode": "foreground",
                "round": round_index,
                "pair": pair_index,
            }
            pair_start = now_ms()
            click_t = session.click_button(
                f"暂停 {selected_id}", f"暂停 {selected_id}"
            )
            paused_dom = session.wait_row(selected_id, "已暂停", timeout_s=12)
            check(paused_dom is not None, "foreground pause DOM did not reach 已暂停")
            paused_commit = monitor.transition_after(
                selected_id,
                "PAUSED",
                click_t - session.offset_ms - 5,
                timeout_s=12,
            )
            pausing_commit = monitor.transition_between(
                selected_id,
                "PAUSING",
                click_t - session.offset_ms - 5,
                paused_commit["t_ms"],
            )
            check(pausing_commit is not None, "PAUSING transition missing")
            checkpoint = pause_checkpoint(ctx, selected_id)
            page.wait_for_timeout(35)
            session.flush()
            pause = {
                "mode": "foreground",
                "task_id": selected_id,
                "session_id": session.session_id,
                "click_t": click_t,
                "pausing_commit_ms": pausing_commit["t_ms"],
                "paused_commit_ms": paused_commit["t_ms"],
                "click_to_pausing_commit_ms": round1(
                    pausing_commit["t_ms"] - (click_t - session.offset_ms)
                ),
                "click_to_paused_commit_ms": round1(
                    paused_commit["t_ms"] - (click_t - session.offset_ms)
                ),
                "pausing_to_paused_settle_ms": round1(
                    paused_commit["t_ms"] - pausing_commit["t_ms"]
                ),
                "inflight_at_pause": pausing_commit.get("inflight"),
                "inflight_after_settle": monitor.inflight_products(selected_id),
                "pause_checkpoint": checkpoint,
                "pause_path": f"/api/tasks/{selected_id}/pause",
            }
            result["pause_checkpoints"].append(
                {"task_id": selected_id, "mode": "foreground", **checkpoint}
            )
            pair["pause"] = pause

            resume_click_t = session.click_button(
                f"继续 {selected_id}", f"继续 {selected_id}"
            )
            running_dom = session.wait_row(selected_id, "运行中", timeout_s=12)
            check(running_dom is not None, "foreground resume DOM did not reach 运行中")
            queued_commit = monitor.transition_between(
                selected_id,
                "QUEUED",
                resume_click_t - session.offset_ms - 5,
                None,
            )
            check(queued_commit is not None, "QUEUED transition missing")
            claim = monitor.claim_for(
                selected_id,
                resume_click_t - session.offset_ms - 5,
                timeout_s=12,
            )
            running_commit = monitor.transition_after(
                selected_id,
                "RUNNING",
                resume_click_t - session.offset_ms - 5,
                timeout_s=12,
            )
            commit = monitor.commit_after(
                selected_id, running_commit["t_ms"], timeout_s=10
            )
            page.wait_for_timeout(35)
            session.flush()
            resume = {
                "mode": "foreground",
                "task_id": selected_id,
                "session_id": session.session_id,
                "click_t": resume_click_t,
                "queued_commit_ms": queued_commit["t_ms"],
                "running_commit_ms": running_commit["t_ms"],
                "click_to_queued_commit_ms": round1(
                    queued_commit["t_ms"] - (resume_click_t - session.offset_ms)
                ),
                "queued_to_running_claim_ms": round1(
                    running_commit["t_ms"] - queued_commit["t_ms"]
                ),
                "claim_call": {
                    "t_start_ms": claim.get("t_start_ms"),
                    "t_end_ms": claim.get("t_end_ms"),
                    "limit": claim.get("limit"),
                    "alive_task_threads": claim.get("alive_task_threads"),
                    "duration_ms": round1(
                        claim["t_end_ms"] - claim["t_start_ms"]
                    ),
                },
                "exec_start_ms": monitor.task_exec.get(selected_id, {}).get(
                    "start_ms"
                ),
                "first_commit_ms": commit["t_end_ms"],
                "first_commit_seq": commit["seq"],
                "queued_to_first_commit_ms": round1(
                    commit["t_end_ms"] - queued_commit["t_ms"]
                ),
                "running_to_first_commit_ms": round1(
                    commit["t_end_ms"] - running_commit["t_ms"]
                ),
                "resume_path": f"/api/tasks/{selected_id}/resume",
            }
            if resume["exec_start_ms"] is not None:
                resume["running_to_exec_start_ms"] = round1(
                    resume["exec_start_ms"] - running_commit["t_ms"]
                )
                resume["queued_to_exec_start_ms"] = round1(
                    resume["exec_start_ms"] - queued_commit["t_ms"]
                )
            pair["resume"] = resume
            pair["wall_ms"] = round1(now_ms() - pair_start)
            return pair

        def background_pair(round_index: int, pair_index: int) -> dict[str, Any]:
            assert session is not None and session.page is not None
            pair_start = now_ms()
            if session.hidden:
                session.show()
                session.page.wait_for_timeout(80)
            session.hide()
            session.page.wait_for_timeout(350)
            session.flush()
            hidden_start = now_ms()
            cpu_start = cpu_snapshot()
            requests_before = len(session.page_requests)
            cdp_before = len(session.cdp_entries)
            pair = api_pair("background", round_index, pair_index)
            hidden_end = now_ms()
            cpu_end = cpu_snapshot()
            hidden_page_requests = [
                item
                for item in session.page_requests[requests_before:]
                if item["started"] >= hidden_start
            ]
            hidden_cdp = [
                item
                for item in session.cdp_entries[cdp_before:]
                if item["started"] >= hidden_start
            ]
            pair["hidden_window"] = {
                "start_ms": hidden_start,
                "end_ms": hidden_end,
                "ms": round1(hidden_end - hidden_start),
                "page_request_count": len(hidden_page_requests),
                "page_request_bytes": sum(
                    int(item.get("body_bytes") or 0)
                    for item in hidden_page_requests
                ),
                "cdp_encoded_bytes": sum(
                    int(item.get("encoded_bytes") or 0) for item in hidden_cdp
                ),
                "cpu": cpu_delta(cpu_start, cpu_end, hidden_end - hidden_start),
            }
            restore_t = now_ms()
            session.show()
            target_selected = monitor.latest_commit_seq(selected_id, restore_t)
            target_other = monitor.latest_commit_seq(other_id, restore_t)
            restore_snap = session.wait_snapshot(
                lambda snap: all(
                    (area_progress(text, products) or 0) >= target_selected
                    for text in (
                        snap.get("treeNodes", {}).get(selected_node, ""),
                        row_text(snap, selected_id),
                        snap.get("summary", ""),
                    )
                )
                and all(
                    (area_progress(text, products) or 0) >= target_other
                    for text in (
                        snap.get("treeNodes", {}).get(other_node, ""),
                        row_text(snap, other_id),
                    )
                ),
                timeout_s=10.0,
                after_t=restore_t + session.offset_ms,
            )
            restore_end = now_ms()
            pair["restore"] = {
                "session_id": session.session_id,
                "restore_t_ms": restore_t,
                "restore_observed_t_ms": restore_end,
                "matched_snapshot_t_ms": restore_snap["t"] if restore_snap else None,
                "target_selected_seq": target_selected,
                "target_other_seq": target_other,
                "timed_out": restore_snap is None,
            }
            pair["wall_ms"] = round1(now_ms() - pair_start)
            return pair

        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(headless=True, timeout=15_000)
                result["meta"]["chromium"] = browser.version
                browser_ctx = browser.new_context(
                    viewport={"width": 1280, "height": 900}
                )

                def ensure_page() -> BrowserSession:
                    nonlocal session, session_counter
                    if session is None or session.page is None:
                        session_counter += 1
                        new_session = BrowserSession(
                            browser_ctx,
                            origin,
                            node_ids=[selected_node, other_node],
                            selected_id=selected_id,
                            other_id=other_id,
                        )
                        info = new_session.open(session_counter)
                        session = new_session
                        raw_reqs = list(new_session.page_requests)
                        raw_cdp = list(new_session.cdp_entries)
                        result["page_opens"].append(
                            {
                                **info,
                                "requests": summarize_requests_window(
                                    raw_reqs, None, None, bytes_key="body_bytes"
                                ),
                                "cdp_bytes": summarize_requests_window(
                                    raw_cdp, None, None, bytes_key="encoded_bytes"
                                ),
                                "request_count": len(raw_reqs),
                                "cdp_count": len(raw_cdp),
                            }
                        )
                    return session

                try:
                    orders = mode_orders()
                    for round_index in range(rounds):
                        order = orders[round_index % len(orders)]
                        for mode in order:
                            if mode == "closed":
                                if session is not None:
                                    close_current()
                                time.sleep(0.35)
                            else:
                                current = ensure_page()
                                if mode == "foreground" and current.hidden:
                                    current.show()
                                    current.page.wait_for_timeout(120)
                                time.sleep(0.35)
                            block_start = now_ms()
                            cpu_start = cpu_snapshot()
                            server_req_index = len(monitor.requests)
                            browser_req_index = (
                                len(session.page_requests) if session else 0
                            )
                            cdp_index = len(session.cdp_entries) if session else 0
                            fixture_index = len(fixture_requests)
                            commit_index = len(monitor.commits)
                            if session is not None:
                                session.flush()
                            block: dict[str, Any] = {
                                "round": round_index,
                                "mode": mode,
                                "start_ms": block_start,
                                "pairs": [],
                            }
                            for pair_index in range(pairs_per_block):
                                if mode == "closed":
                                    pair = api_pair(mode, round_index, pair_index)
                                elif mode == "foreground":
                                    pair = foreground_pair(round_index, pair_index)
                                else:
                                    pair = background_pair(round_index, pair_index)
                                block["pairs"].append(pair)
                                result["pause_samples"].append(pair["pause"])
                                result["resume_samples"].append(pair["resume"])
                                if mode == "background":
                                    result["background_restore_samples"].append(
                                        {
                                            **pair["restore"],
                                            "round": round_index,
                                            "pair": pair_index,
                                        }
                                    )
                            if mode == "foreground" and session is not None:
                                cutoff = now_ms()
                                target_selected = monitor.latest_commit_seq(
                                    selected_id, cutoff
                                )
                                target_other = monitor.latest_commit_seq(other_id, cutoff)
                                observed = session.wait_snapshot(
                                    lambda snap, ts=target_selected, to=target_other: all(
                                        (area_progress(text, products) or 0) >= ts
                                        for text in (
                                            snap.get("treeNodes", {}).get(selected_node, ""),
                                            row_text(snap, selected_id),
                                            snap.get("summary", ""),
                                        )
                                    )
                                    and all(
                                        (area_progress(text, products) or 0) >= to
                                        for text in (
                                            snap.get("treeNodes", {}).get(other_node, ""),
                                            row_text(snap, other_id),
                                        )
                                    ),
                                    timeout_s=4.0,
                                    after_t=cutoff + session.offset_ms,
                                )
                                block["progress_cutoff_ms"] = cutoff
                                block["observation"] = {
                                    "target_selected_seq": target_selected,
                                    "target_other_seq": target_other,
                                    "matched": observed is not None,
                                    "matched_snapshot_t_ms": observed["t"]
                                    if observed
                                    else None,
                                    "wait_ms": round1(now_ms() - cutoff),
                                }
                            block_end = now_ms()
                            cpu_end = cpu_snapshot()
                            if session is not None:
                                session.flush()
                                archive_current()
                            block_requests = monitor.requests[server_req_index:]
                            browser_requests = []
                            cdp_window = []
                            if session is not None:
                                browser_requests = [
                                    item
                                    for item in session.page_requests[browser_req_index:]
                                    if item["started"] <= block_end + 50
                                ]
                                cdp_window = [
                                    item
                                    for item in session.cdp_entries[cdp_index:]
                                    if item["started"] <= block_end + 50
                                ]
                            fixture_window = list(fixture_requests[fixture_index:])
                            commits_window = [
                                item
                                for item in monitor.commits[commit_index:]
                                if item["t_end_ms"] <= block_end + 5
                            ]
                            commits_selected = [
                                item
                                for item in commits_window
                                if item["task_id"] == selected_id
                            ]
                            commits_other = [
                                item for item in commits_window if item["task_id"] == other_id
                            ]
                            window_s = max((block_end - block_start) / 1000.0, 0.001)
                            block.update(
                                {
                                    "end_ms": block_end,
                                    "window_ms": round1(block_end - block_start),
                                    "cpu": cpu_delta(
                                        cpu_start, cpu_end, block_end - block_start
                                    ),
                                    "sql": monitor.snapshots_for_window(
                                        block_start, block_end
                                    ),
                                    "api_requests": api_window_requests(
                                        block_requests, block_start, block_end
                                    ),
                                    "browser_requests": summarize_requests_window(
                                        browser_requests,
                                        block_start,
                                        block_end,
                                        bytes_key="body_bytes",
                                        session_id=session.session_id if session else None,
                                    ),
                                    "cdp_bytes": summarize_requests_window(
                                        cdp_window,
                                        block_start,
                                        block_end,
                                        bytes_key="encoded_bytes",
                                        session_id=session.session_id if session else None,
                                    ),
                                    "fixture_requests": {
                                        "total": len(fixture_window),
                                        "products": sum(
                                            1
                                            for path in fixture_window
                                            if PRODUCT_PATH.match(path)
                                        ),
                                        "robots": sum(
                                            1
                                            for path in fixture_window
                                            if path == "/robots.txt"
                                        ),
                                        "listing": sum(
                                            1 for path in fixture_window if path == "/"
                                        ),
                                    },
                                    "throughput": {
                                        "selected_commits": len(commits_selected),
                                        "other_commits": len(commits_other),
                                        "total_commits": len(commits_window),
                                        "products_per_s": round(
                                            len(commits_window) / window_s, 2
                                        ),
                                        "selected_per_s": round(
                                            len(commits_selected) / window_s, 2
                                        ),
                                        "other_per_s": round(
                                            len(commits_other) / window_s, 2
                                        ),
                                    },
                                }
                            )
                            result["blocks"].append(block)
                            (run_dir / "progress.json").write_text(
                                json.dumps(
                                    {
                                        "blocks": len(result["blocks"]),
                                        "pause": len(result["pause_samples"]),
                                        "resume": len(result["resume_samples"]),
                                    },
                                    ensure_ascii=False,
                                    indent=2,
                                ),
                                encoding="utf-8",
                            )
                        if session is not None:
                            archive_current()

                    # Cancel both active runs and verify final sets/exports.
                    cancel_start = now_ms()
                    cancel_resp = client.raw_request(
                        "POST", f"/api/tasks/{selected_id}/cancel", {}
                    )
                    check(cancel_resp["status"] == 202, f"cancel failed: {cancel_resp}")
                    cancelled_transition = monitor.transition_after(
                        selected_id, "CANCELLED", cancel_start - 5, timeout_s=15
                    )
                    other_cancel = client.raw_request(
                        "POST", f"/api/tasks/{other_id}/cancel", {}
                    )
                    check(other_cancel["status"] == 202, f"other cancel failed: {other_cancel}")
                    other_cancelled = monitor.transition_after(
                        other_id, "CANCELLED", cancel_start - 5, timeout_s=15
                    )
                    time.sleep(0.35)
                    counts_after_1 = store.item_counts(selected_id, "product")
                    time.sleep(0.25)
                    counts_after_2 = store.item_counts(selected_id, "product")
                    verification = verify_task(
                        ctx,
                        selected_id,
                        products=products,
                        transition=cancelled_transition,
                        expected_state="CANCELLED",
                    )
                    verification["other_task"] = verify_task(
                        ctx,
                        other_id,
                        products=products,
                        transition=other_cancelled,
                        expected_state="CANCELLED",
                    )
                    verification["cancel_stability"] = {
                        "counts_after_1": counts_after_1,
                        "counts_after_2": counts_after_2,
                        "stable": counts_after_1 == counts_after_2,
                        "rejected_late_results": [
                            item for item in monitor.rejected if item["task_id"] == selected_id
                        ][-5:],
                    }
                    # Natural completion check on a third small task.
                    comp_start = now_ms()
                    comp_resp = client.raw_request(
                        "POST", f"/api/workbench/tasks/{completion_node}/start", {}
                    )
                    check(comp_resp["status"] == 202, f"completion start failed: {comp_resp}")
                    completion_id = str(comp_resp["payload"]["task"]["task_id"])
                    completion_transition = monitor.transition_after(
                        completion_id, "FINISHED", comp_start - 5, timeout_s=30
                    )
                    verification["completion_task"] = verify_task(
                        ctx,
                        completion_id,
                        products=products,
                        transition=completion_transition,
                        expected_state="FINISHED",
                        expected_products=10,
                    )
                    result["verification"] = verification
                    windows_by_mode: dict[str, list[tuple[float, float]]] = defaultdict(list)
                    for block in result["blocks"]:
                        windows_by_mode[block["mode"]].append(
                            (float(block["start_ms"]), float(block["end_ms"]))
                        )
                    result["sql_mode_stats"] = {}
                    for mode, windows in windows_by_mode.items():
                        buckets: dict[str, list[float]] = defaultdict(list)
                        for t_ms, dur_ms, kind, _thread in monitor.sql_events:
                            if any(start <= t_ms <= end for start, end in windows):
                                buckets[kind].append(dur_ms)
                        busy = sum(
                            1
                            for event in monitor.busy_events
                            if any(
                                start <= event["t_ms"] <= end for start, end in windows
                            )
                        )
                        result["sql_mode_stats"][mode] = {
                            "sql": {
                                kind: {
                                    "count": len(values),
                                    "sum_ms": round(sum(values), 2),
                                    "min_ms": summarize_numbers(values)["min"],
                                    "p50_ms": summarize_numbers(values)["p50"],
                                    "p95_ms": summarize_numbers(values)["p95"],
                                    "max_ms": summarize_numbers(values)["max"],
                                }
                                for kind, values in buckets.items()
                            },
                            "sqlite_busy_errors": busy,
                        }
                    result["events_summary"] = {
                        "transitions": monitor.transitions,
                        "claim_calls": monitor.claim_calls,
                        "task_exec": monitor.task_exec,
                        "threads": monitor.threads,
                        "sleeps": monitor.sleeps[:200],
                        "rejected": monitor.rejected,
                    }
                    result["meta"]["finished_at"] = time.strftime(
                        "%Y-%m-%dT%H:%M:%S%z"
                    )
                    result["meta"]["total_wall_ms"] = round1(now_ms() - cancel_start)
                finally:
                    if session is not None:
                        close_current()
                    with suppress(Exception):
                        browser_ctx.close()
        finally:
            if session is not None:
                close_current()

        # Commit data appended after closing the final browser session.
        # ``close_current`` appended each closed session's lists; sessions still
        # archived have their snapshots in sessions_raw.
        result["sessions_raw"] = sessions_raw
        result["browser_requests_all"] = browser_requests_all
        result["cdp_entries_all"] = cdp_entries_all
        result["commits_all"] = monitor.commits
        result["meta"]["fixture_requests_total"] = len(fixture_requests)

    # Post-processing/enrichment after all sessions are closed.
    apply_resource_timings(result["sessions_raw"], result["browser_requests_all"])
    sessions_by_id = {entry["session_id"]: entry for entry in result["sessions_raw"]}
    requests_all = result["browser_requests_all"]
    for sample in result["pause_samples"]:
        session_entry = sessions_by_id.get(sample.get("session_id"))
        derive_pause(sample, session_entry, requests_all, products)
    for sample in result["resume_samples"]:
        session_entry = sessions_by_id.get(sample.get("session_id"))
        derive_resume(sample, session_entry, requests_all, products)
    for sample in result["background_restore_samples"]:
        session_entry = sessions_by_id.get(sample.get("session_id"))
        if session_entry is None:
            continue
        offset = float(session_entry["clock"]["offset_ms"])
        snapshots = session_entry["snapshots"]
        restore_t = sample["restore_t_ms"]
        target_selected = sample["target_selected_seq"]
        target_other = sample["target_other_seq"]
        selected_snap = first_snapshot_time(
            snapshots,
            lambda snap, target=target_selected: all(
                (area_progress(text, products) or 0) >= target
                for text in (
                    snap.get("treeNodes", {}).get(selected_node, ""),
                    row_text(snap, selected_id),
                    snap.get("summary", ""),
                )
            ),
            restore_t + offset,
        )
        other_snap = first_snapshot_time(
            snapshots,
            lambda snap, target=target_other: all(
                (area_progress(text, products) or 0) >= target
                for text in (
                    snap.get("treeNodes", {}).get(other_node, ""),
                    row_text(snap, other_id),
                )
            ),
            restore_t + offset,
        )
        first_api_request = None
        for item in requests_all:
            if item.get("session") != session_entry["session_id"]:
                continue
            if item["started"] < restore_t:
                continue
            if urlsplit(item["url"]).path.startswith("/api/"):
                first_api_request = item
                break
        sample.update(
            {
                "first_api_ms": round1(
                    first_api_request["started"] - restore_t
                    if first_api_request
                    else None
                ),
                "first_api_url": first_api_request["url"] if first_api_request else None,
                "selected_dom_ms": round1(
                    (selected_snap["t"] - offset) - restore_t
                    if selected_snap
                    else None
                ),
                "other_dom_ms": round1(
                    (other_snap["t"] - offset) - restore_t
                    if other_snap
                    else None
                ),
                "requests": summarize_requests_window(
                    requests_all,
                    restore_t,
                    restore_t + 1500,
                    bytes_key="body_bytes",
                    session_id=session_entry["session_id"],
                ),
            }
        )
        sample["timed_out"] = selected_snap is None or other_snap is None

    # Progress visibility samples from foreground blocks.
    foreground_blocks = [
        block for block in result["blocks"] if block["mode"] == "foreground"
    ]
    commits_all = result["commits_all"]
    for block in foreground_blocks:
        # Find the session covering this block via foreground pair session_id.
        session_ids = {
            pair["pause"].get("session_id")
            for pair in block["pairs"]
            if pair["pause"].get("session_id") is not None
        }
        if not session_ids:
            continue
        session_id = next(iter(session_ids))
        session_entry = sessions_by_id.get(session_id)
        if session_entry is None:
            continue
        offset = float(session_entry["clock"]["offset_ms"])
        snapshots = session_entry["snapshots"]
        paints = session_entry["paints"]
        for task_id, node_id, task_kind in (
            (selected_id, selected_node, "selected"),
            (other_id, other_node, "other"),
        ):
            relevant = [
                item
                for item in commits_all
                if item["task_id"] == task_id
                and block["start_ms"] <= item["t_end_ms"]
                and item["t_end_ms"]
                <= block.get("progress_cutoff_ms", block["end_ms"])
                and (
                    block.get("observation") is None
                    or int(item["seq"])
                    <= (
                        block["observation"]["target_selected_seq"]
                        if task_kind == "selected"
                        else block["observation"]["target_other_seq"]
                    )
                )
            ]
            for commit in relevant:
                seq = int(commit["seq"])
                commit_b = commit["t_end_ms"] + offset
                read = first_progress_read(
                    requests_all, task_id, seq, commit["t_end_ms"],
                    session_id=session_id,
                )
                if task_kind == "selected":
                    tree_snap = first_snapshot_time(
                        snapshots,
                        lambda snap, s=seq, node=node_id: (
                            area_progress(
                                snap.get("treeNodes", {}).get(node, ""), products
                            )
                            or 0
                        )
                        >= s,
                        commit_b,
                    )
                    recent_snap = first_snapshot_time(
                        snapshots,
                        lambda snap, s=seq, tid=task_id: (
                            area_progress(row_text(snap, tid), products) or 0
                        )
                        >= s,
                        commit_b,
                    )
                    summary_snap = first_snapshot_time(
                        snapshots,
                        lambda snap, s=seq: (
                            area_progress(snap.get("summary", ""), products) or 0
                        ) >= s,
                        commit_b,
                    )
                    area_times = {
                        "tree_t": tree_snap["t"] if tree_snap else None,
                        "recent_t": recent_snap["t"] if recent_snap else None,
                        "summary_t": summary_snap["t"] if summary_snap else None,
                    }
                    valid_times = [value for value in area_times.values() if value is not None]
                    all_snap_t = max(valid_times) if len(valid_times) == 3 else None
                    all_snap = (
                        next(
                            (
                                snap
                                for snap in snapshots
                                if snap["t"] == all_snap_t
                            ),
                            None,
                        )
                        if all_snap_t is not None
                        else None
                    )
                else:
                    tree_snap = first_snapshot_time(
                        snapshots,
                        lambda snap, s=seq, node=node_id: (
                            area_progress(
                                snap.get("treeNodes", {}).get(node, ""), products
                            )
                            or 0
                        )
                        >= s,
                        commit_b,
                    )
                    recent_snap = first_snapshot_time(
                        snapshots,
                        lambda snap, s=seq, tid=task_id: (
                            area_progress(row_text(snap, tid), products) or 0
                        )
                        >= s,
                        commit_b,
                    )
                    area_times = {
                        "tree_t": tree_snap["t"] if tree_snap else None,
                        "recent_t": recent_snap["t"] if recent_snap else None,
                    }
                    valid_times = [value for value in area_times.values() if value is not None]
                    all_snap_t = max(valid_times) if len(valid_times) == 2 else None
                    all_snap = (
                        next(
                            (snap for snap in snapshots if snap["t"] == all_snap_t),
                            None,
                        )
                        if all_snap_t is not None
                        else None
                    )
                paint = paint_after_snapshot(paints, all_snap)
                sample: dict[str, Any] = {
                    "task_kind": task_kind,
                    "task_id": task_id,
                    "round": block["round"],
                    "pair": None,
                    "commit_ms": commit["t_end_ms"],
                    "seq": seq,
                    "state_at_commit": monitor.state_at(task_id, commit["t_end_ms"]),
                    "first_read_ms": round1(read["ended"] - commit["t_end_ms"] if read else None),
                    "first_read_url": read["url"] if read else None,
                    "commit_to_dom_ms": round1(
                        all_snap_t - commit_b if all_snap_t is not None else None
                    ),
                    "commit_to_paint_ms": round1(
                        paint["t"] - commit_b if paint else None
                    ),
                    "dom_to_paint_ms": round1(
                        paint["t"] - all_snap_t
                        if paint and all_snap_t is not None
                        else None
                    ),
                    "first_read_to_dom_ms": round1(
                        all_snap_t - (read["ended"] + offset)
                        if read and all_snap_t is not None
                        else None
                    ),
                    "missing_read": read is None,
                    "missing_dom": all_snap_t is None,
                    "area_times_rel_ms": {
                        key: round1(value - commit_b if value is not None else None)
                        for key, value in area_times.items()
                    },
                }
                result["progress_samples"].append(sample)

    result["summary"] = aggregate_longtask(result, products=products)
    # Persist artifacts; remove bulky raw collections from the summary file.
    raw_sessions = result.pop("sessions_raw", [])
    raw_requests = result.pop("browser_requests_all", [])
    raw_cdp = result.pop("cdp_entries_all", [])
    raw_commits = result.pop("commits_all", None)
    (run_dir / "longtask-sessions.json").write_text(
        json.dumps(raw_sessions, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "longtask-browser-requests.json").write_text(
        json.dumps(raw_requests, ensure_ascii=False), encoding="utf-8"
    )
    (run_dir / "longtask-cdp.json").write_text(
        json.dumps(raw_cdp, ensure_ascii=False), encoding="utf-8"
    )
    if raw_commits is not None:
        (run_dir / "longtask-commits.json").write_text(
            json.dumps(raw_commits, ensure_ascii=False), encoding="utf-8"
        )
    return result


def aggregate_longtask(result: dict[str, Any], *, products: int) -> dict[str, Any]:
    summary: dict[str, Any] = {"sample_counts": {}, "stats": {}, "targets": {}}
    for mode in ("closed", "foreground", "background"):
        pauses = [s for s in result["pause_samples"] if s["mode"] == mode]
        resumes = [s for s in result["resume_samples"] if s["mode"] == mode]
        pause_metrics = [
            "request_rtt_ms",
            "post_rtt_ms",
            "request_to_pausing_commit_ms",
            "pausing_to_paused_settle_ms",
            "request_to_paused_commit_ms",
            "pausing_commit_to_first_read_ms",
            "paused_commit_to_first_read_ms",
            "click_to_request_sent_ms",
            "click_to_feedback_dom_ms",
            "click_to_submitting_dom_ms",
            "click_to_pausing_dom_ms",
            "click_to_pausing_commit_ms",
            "pausing_first_read_to_dom_ms",
            "click_to_paused_dom_ms",
            "click_to_paused_commit_ms",
            "pausing_dom_to_paint_ms",
            "pausing_commit_to_dom_ms",
            "paused_dom_to_paint_ms",
            "paused_commit_to_dom_ms",
            "paused_commit_to_paint_ms",
            "paused_first_read_to_dom_ms",
        ]
        resume_metrics = [
            "request_rtt_ms",
            "post_rtt_ms",
            "click_to_request_sent_ms",
            "request_to_queued_commit_ms",
            "click_to_queued_commit_ms",
            "queued_to_running_claim_ms",
            "queued_to_exec_start_ms",
            "queued_to_first_commit_ms",
            "running_to_exec_start_ms",
            "running_to_first_commit_ms",
            "queued_commit_to_first_read_ms",
            "running_commit_to_first_read_ms",
            "queued_commit_to_dom_ms",
            "running_commit_to_dom_ms",
            "running_commit_to_paint_ms",
            "click_to_submitting_dom_ms",
            "click_to_queued_dom_ms",
            "click_to_running_dom_ms",
            "queued_dom_to_paint_ms",
            "running_dom_to_paint_ms",
            "queued_first_read_to_dom_ms",
            "running_first_read_to_dom_ms",
        ]
        summary["sample_counts"][f"{mode}_pause"] = len(pauses)
        summary["sample_counts"][f"{mode}_resume"] = len(resumes)
        summary["stats"][f"{mode}_pause"] = {
            metric: summarize_numbers([s.get(metric) for s in pauses])
            for metric in pause_metrics
        }
        summary["stats"][f"{mode}_resume"] = {
            metric: summarize_numbers([s.get(metric) for s in resumes])
            for metric in resume_metrics
        }
        summary["stats"][f"{mode}_pause"]["missing_counts"] = {
            key: sum(
                1
                for s in pauses
                if key in s and s.get(key) is None
            )
            for key in (
                "pausing_commit_to_first_read_ms",
                "paused_commit_to_first_read_ms",
                "click_to_paused_dom_ms",
            )
        }
        summary["stats"][f"{mode}_resume"]["missing_counts"] = {
            key: sum(1 for s in resumes if key in s and s.get(key) is None)
            for key in (
                "click_to_running_dom_ms",
                "running_commit_to_first_read_ms",
                "queued_to_running_claim_ms",
            )
        }
    for kind in ("selected", "other"):
        samples = [s for s in result["progress_samples"] if s["task_kind"] == kind]
        summary["sample_counts"][f"progress_{kind}"] = len(samples)
        summary["stats"][f"progress_{kind}"] = {
            metric: summarize_numbers([s.get(metric) for s in samples])
            for metric in (
                "first_read_ms",
                "commit_to_dom_ms",
                "dom_to_paint_ms",
                "commit_to_paint_ms",
                "first_read_to_dom_ms",
            )
        }
        summary["stats"][f"progress_{kind}"]["missing"] = {
            "missing_read": sum(1 for s in samples if s["missing_read"]),
            "missing_dom": sum(1 for s in samples if s["missing_dom"]),
        }
        summary["stats"][f"progress_{kind}"]["area_times_p50"] = {
            key: summarize_numbers(
                [s["area_times_rel_ms"].get(key) for s in samples]
            )["p50"]
            for key in ("tree_t", "recent_t", "summary_t")
            if any(key in s["area_times_rel_ms"] for s in samples)
        }
    restores = result["background_restore_samples"]
    summary["sample_counts"]["background_restore"] = len(restores)
    summary["stats"]["background_restore"] = {
        metric: summarize_numbers([s.get(metric) for s in restores])
        for metric in ("first_api_ms", "selected_dom_ms", "other_dom_ms")
    }
    summary["stats"]["background_restore"]["hidden_requests"] = {
        "n": len(restores),
        "values": [
            pair["hidden_window"]["page_request_count"]
            for block in result["blocks"]
            if block["mode"] == "background"
            for pair in block["pairs"]
        ],
    }
    summary["targets"] = {
        "click_feedback_p95_le_100ms": summary["stats"]["foreground_pause"][
            "click_to_feedback_dom_ms"
        ]["p95"],
        "receipt_p95_le_200ms": summary["stats"]["foreground_pause"][
            "pausing_commit_to_dom_ms"
        ]["p95"],
        "pause_confirm_p95_le_1000ms": summary["stats"]["foreground_pause"][
            "click_to_paused_dom_ms"
        ]["p95"],
        "resume_confirm_p95_le_1000ms": summary["stats"]["foreground_resume"][
            "click_to_running_dom_ms"
        ]["p95"],
        "selected_progress_p95_le_1500ms": summary["stats"]["progress_selected"][
            "commit_to_dom_ms"
        ]["p95"],
        "other_progress_p95_le_3000ms": summary["stats"]["progress_other"][
            "commit_to_dom_ms"
        ]["p95"],
    }
    # Block-level cost comparison by mode.
    by_mode: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for block in result["blocks"]:
        by_mode[block["mode"]].append(block)
    summary["block_costs"] = {}
    opens = result.get("page_opens") or []
    if opens:
        summary["page_opens"] = {
            "count": len(opens),
            "load_ms": summarize_numbers(
                [
                    float(item["ready_at_ms"]) - float(item["opened_at_ms"])
                    for item in opens
                ]
            ),
            "request_count": summarize_numbers(
                [item.get("request_count") for item in opens]
            ),
            "cdp_bytes": summarize_numbers(
                [
                    (item.get("cdp_bytes") or {}).get("total", {}).get("bytes")
                    for item in opens
                ]
            ),
            "api_body_bytes": summarize_numbers(
                [
                    (item.get("requests") or {}).get("total", {}).get("bytes")
                    for item in opens
                ]
            ),
        }
    for mode, blocks in by_mode.items():
        window_ms = sum(float(block["window_ms"]) for block in blocks)
        summary["block_costs"][mode] = {
            "blocks": len(blocks),
            "window_ms": round(window_ms, 1),
            "self_cpu_s": round(sum(block["cpu"]["self_total_s"] for block in blocks), 3),
            "children_cpu_s": round(
                sum(block["cpu"]["children_total_s"] for block in blocks), 3
            ),
            "self_core_percent": round(
                100.0
                * sum(block["cpu"]["self_total_s"] for block in blocks)
                / max(window_ms / 1000.0, 0.001),
                1,
            ),
            "children_core_percent": round(
                100.0
                * sum(block["cpu"]["children_total_s"] for block in blocks)
                / max(window_ms / 1000.0, 0.001),
                1,
            ),
            "commits": sum(
                block["throughput"]["total_commits"] for block in blocks
            ),
            "products_per_s": round(
                sum(block["throughput"]["total_commits"] for block in blocks)
                / max(window_ms / 1000.0, 0.001),
                2,
            ),
            "api_requests": sum(
                block["api_requests"]["total"]["count"] for block in blocks
            ),
            "api_wire_bytes": sum(
                block["api_requests"]["total"]["bytes"] for block in blocks
            ),
            "browser_api_requests": sum(
                block["browser_requests"]["total"]["count"] for block in blocks
            ),
            "browser_body_bytes": sum(
                block["browser_requests"]["total"]["bytes"] for block in blocks
            ),
            "cdp_total_bytes": sum(
                block["cdp_bytes"]["total"]["bytes"] for block in blocks
            ),
            "sql_overall": (result.get("sql_mode_stats") or {}).get(mode, {}).get("sql", {}),
            "sqlite_busy_errors": (result.get("sql_mode_stats") or {})
            .get(mode, {})
            .get(
                "sqlite_busy_errors",
                sum(block["sql"]["sqlite_busy_errors"] for block in blocks),
            ),
        }
    hidden_pairs = [
        pair["hidden_window"]
        for block in by_mode.get("background", [])
        for pair in block["pairs"]
    ]
    summary["background_hidden"] = {
        "spans": len(hidden_pairs),
        "total_ms": round(sum(float(item["ms"]) for item in hidden_pairs), 1),
        "page_request_count": sum(item["page_request_count"] for item in hidden_pairs),
        "page_request_bytes": sum(item["page_request_bytes"] for item in hidden_pairs),
        "cdp_encoded_bytes": sum(item["cdp_encoded_bytes"] for item in hidden_pairs),
        "self_cpu_s": round(
            sum(item["cpu"]["self_total_s"] for item in hidden_pairs), 3
        ),
        "children_cpu_s": round(
            sum(item["cpu"]["children_total_s"] for item in hidden_pairs), 3
        ),
    }
    # Pause checkpoints aggregate.
    checkpoints = result["pause_checkpoints"]
    processed_sequence = [item["processed"] for item in checkpoints]
    monotonic = all(
        later >= earlier
        for earlier, later in itertools.pairwise(processed_sequence)
    )
    summary["pause_checkpoints"] = {
        "count": len(checkpoints),
        "all_identity": all(item["identity"] for item in checkpoints),
        "all_progress_match": all(
            item["progress_matches_ledger"] for item in checkpoints
        ),
        "monotonic_processed": monotonic,
        "processed_sequence": processed_sequence,
        "mismatches": [
            item for item in checkpoints if not item["progress_matches_ledger"]
        ][:5],
    }
    verification = result.get("verification") or {}
    summary["verification_passed"] = (
        all(
            bool(item.get("passed"))
            for item in (
                verification,
                verification.get("other_task"),
                verification.get("completion_task"),
            )
            if item
        )
        and bool((verification.get("cancel_stability") or {}).get("stable", False))
        and summary["pause_checkpoints"]["all_identity"]
        and summary["pause_checkpoints"]["all_progress_match"]
        and monotonic
    )
    return summary


# ---------------------------------------------------------------------------
# Slot-handoff scenario
# ---------------------------------------------------------------------------

def run_slot_sequence(args: argparse.Namespace, evidence: Path) -> dict[str, Any]:
    from ecom_crawler.execution import build_task
    from ecom_crawler.runtime.store import TaskStore
    from ecom_crawler.runtime.worker import Worker
    from tests.test_execution import RULE_TEMPLATE, fixture_server

    trials = int(args.trials)
    products = 3
    result: dict[str, Any] = {
        "scenario": "slot_sequence",
        "meta": {
            "run_label": args.run_label,
            "started_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "python": sys.version,
            "platform": sys.platform,
            "trials": trials,
            "products_per_task": products,
            "max_tasks": 1,
            "per_domain_rps": 10.0,
        },
        "trials": [],
    }
    for trial in range(trials):
        root = Path(tempfile.mkdtemp(prefix="ecom-p1-slot-"))
        fixture_requests: list[str] = []
        monitor = ServerMonitor()
        monitor.max_tasks = 1
        stop_event = threading.Event()
        worker_thread: threading.Thread | None = None
        try:
            with fixture_server(products=products, requests=fixture_requests) as fixture:
                rule_path = root / "rule.yaml"
                rule_path.write_text(
                    RULE_TEMPLATE.replace("__BASE__", fixture), encoding="utf-8"
                )
                monitor.install()
                store = TaskStore(root / "tasks.db")
                task_a = build_task(
                    rule_path=rule_path,
                    task_id="slot-a",
                    task_type="product",
                    max_urls=10,
                    max_products=products,
                    max_seconds=20,
                    max_attempts=1,
                )
                task_b = build_task(
                    rule_path=rule_path,
                    task_id="slot-b",
                    task_type="product",
                    max_urls=10,
                    max_products=products,
                    max_seconds=20,
                    max_attempts=1,
                )
                store.create_task(task_a)
                store.create_task(task_b)
                worker = Worker(
                    store,
                    out_root=root / "out",
                    max_tasks=1,
                    max_browser_tasks=0,
                    per_domain_rps=10.0,
                )
                worker_thread = threading.Thread(
                    target=worker.run_forever,
                    kwargs={"stop_event": stop_event, "poll_interval": 0.5},
                    name="slot-worker",
                    daemon=True,
                )
                worker_thread.start()
                # Let the worker reach its idle sleep before enqueueing.
                monitor.wait_for(
                    lambda mon=monitor: len(mon.sleeps) >= 1,
                    timeout_s=3,
                    label="idle sleep",
                )
                enqueue_a = now_ms()
                store.request_start("slot-a")
                claim_a = monitor.claim_for("slot-a", enqueue_a, timeout_s=8)
                monitor.wait_for(
                    lambda mon=monitor: mon.commit_seq.get("slot-a", 0) >= 1,
                    timeout_s=10,
                    label="slot-a first commit",
                )
                enqueue_b = now_ms()
                store.request_start("slot-b")
                finish_a = monitor.transition_after(
                    "slot-a", "FINISHED", enqueue_a, timeout_s=15
                )
                claim_b = monitor.claim_for("slot-b", enqueue_b, timeout_s=15)
                finish_b = monitor.transition_after(
                    "slot-b", "FINISHED", enqueue_b, timeout_s=15
                )
                stop_event.set()
                worker_thread.join(timeout=10)
                check(
                    not worker_thread.is_alive(), "slot worker thread did not exit"
                )
                transitions = [
                    item for item in monitor.transitions if item["task_id"] in {"slot-a", "slot-b"}
                ]
                task_a_state = store.get_task("slot-a")
                task_b_state = store.get_task("slot-b")
                check(task_a_state is not None and task_a_state.state == "FINISHED", "slot-a did not finish")
                check(task_b_state is not None and task_b_state.state == "FINISHED", "slot-b did not finish")
                commits_a = [item for item in monitor.commits if item["task_id"] == "slot-a"]
                commits_b = [item for item in monitor.commits if item["task_id"] == "slot-b"]
                check(len(commits_a) == products and len(commits_b) == products, "slot commits mismatch")
                thread_a = monitor.threads.get("task-slot-a", {})
                thread_b = monitor.threads.get("task-slot-b", {})
                joins_a = thread_a.get("join_calls") or []
                first_reclaim_a = joins_a[0] if joins_a else None
                exec_a = monitor.task_exec.get("slot-a", {})
                exec_b = monitor.task_exec.get("slot-b", {})
                first_commit_a = commits_a[0]["t_end_ms"]
                first_commit_b = commits_b[0]["t_end_ms"]
                last_commit_a = commits_a[-1]["t_end_ms"]
                last_commit_b = commits_b[-1]["t_end_ms"]
                reclaim_ms = first_reclaim_a["end_ms"] if first_reclaim_a else None
                claim_b_start = claim_b["t_start_ms"]
                claim_b_end = claim_b["t_end_ms"]
                trial_record = {
                    "trial": trial + 1,
                    "events": {
                        "enqueue_a_ms": enqueue_a,
                        "claim_a_ms": claim_a["t_end_ms"],
                        "exec_a_start_ms": exec_a.get("start_ms"),
                        "first_commit_a_ms": first_commit_a,
                        "last_commit_a_ms": last_commit_a,
                        "finish_a_ms": finish_a["t_ms"],
                        "thread_a_exit_ms": thread_a.get("exit_ms"),
                        "thread_a_join_call_ms": first_reclaim_a["start_ms"] if first_reclaim_a else None,
                        "reclaim_a_ms": reclaim_ms,
                        "enqueue_b_ms": enqueue_b,
                        "claim_b_call_start_ms": claim_b_start,
                        "claim_b_ms": claim_b_end,
                        "exec_b_start_ms": exec_b.get("start_ms"),
                        "first_commit_b_ms": first_commit_b,
                        "last_commit_b_ms": last_commit_b,
                        "finish_b_ms": finish_b["t_ms"],
                        "thread_b_exit_ms": thread_b.get("exit_ms"),
                        "claim_b_capacity_limit": claim_b.get("limit"),
                        "claim_calls": monitor.claim_calls,
                        "sleeps": list(monitor.sleeps),
                        "transitions": transitions,
                    },
                    "gaps_ms": {
                        "finish_a_to_thread_exit_a": round1(
                            (thread_a.get("exit_ms") or 0) - finish_a["t_ms"]
                        )
                        if thread_a.get("exit_ms") is not None
                        else None,
                        "finish_a_to_reclaim_a": round1(
                            reclaim_ms - finish_a["t_ms"] if reclaim_ms else None
                        ),
                        "reclaim_a_to_claim_b_start": round1(
                            claim_b_start - reclaim_ms if reclaim_ms else None
                        ),
                        "reclaim_a_to_claim_b": round1(
                            claim_b_end - reclaim_ms if reclaim_ms else None
                        ),
                        "finish_a_to_claim_b": round1(
                            claim_b_end - finish_a["t_ms"]
                        ),
                        "claim_b_duration": round1(claim_b_end - claim_b_start),
                        "claim_b_to_exec_b_start": round1(
                            (exec_b.get("start_ms") or 0) - claim_b_end
                        )
                        if exec_b.get("start_ms") is not None
                        else None,
                        "exec_b_start_to_first_commit_b": round1(
                            first_commit_b - (exec_b.get("start_ms") or first_commit_b)
                        ),
                        "claim_b_to_first_commit_b": round1(
                            first_commit_b - claim_b_end
                        ),
                        "finish_a_to_first_commit_b": round1(
                            first_commit_b - finish_a["t_ms"]
                        ),
                    },
                }
                result["trials"].append(trial_record)
                (root / "verify.json").write_text(
                    json.dumps({"a": len(commits_a), "b": len(commits_b)}),
                    encoding="utf-8",
                )
        finally:
            stop_event.set()
            if worker_thread is not None and worker_thread.is_alive():
                with suppress(Exception):
                    worker_thread.join(timeout=5)
            monitor.uninstall()
            shutil.rmtree(root, ignore_errors=True)
            check(
                not root.exists(), f"slot trial root was not removed: {root}"
            )
            check(
                not any(t.name == "slot-worker" for t in threading.enumerate()),
                "slot worker thread residue",
            )
    gaps = result["trials"]
    metrics = [
        "finish_a_to_reclaim_a",
        "reclaim_a_to_claim_b_start",
        "reclaim_a_to_claim_b",
        "finish_a_to_claim_b",
        "claim_b_to_exec_b_start",
        "exec_b_start_to_first_commit_b",
        "claim_b_to_first_commit_b",
        "finish_a_to_first_commit_b",
    ]
    result["summary"] = {
        "trials": len(gaps),
        "gaps": {
            metric: summarize_numbers([trial["gaps_ms"].get(metric) for trial in gaps])
            for metric in metrics
        },
    }
    return result


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--run-label", default="longtask-r1")
    parser.add_argument(
        "--frontend-dist",
        type=Path,
        default=APP_DIR / "frontend" / "dist",
    )
    parser.add_argument(
        "--scenario",
        action="append",
        choices=["longtask", "slot"],
        help="Repeatable; defaults to both.",
    )
    parser.add_argument("--products", type=int, default=2000)
    parser.add_argument("--rounds", type=int, default=4)
    parser.add_argument("--pairs", type=int, default=5)
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args(argv)
    evidence = args.evidence_dir.resolve()
    if evidence == REPO_ROOT or REPO_ROOT in evidence.parents:
        parser.error("--evidence-dir must be outside the repository")
    frontend_dist = args.frontend_dist.resolve()
    scenarios = args.scenario or ["longtask", "slot"]
    if "longtask" in scenarios and not (frontend_dist / "index.html").is_file():
        parser.error(
            f"Missing {frontend_dist / 'index.html'}; run npm run build in app/frontend"
        )
    import ecom_crawler.web.app as web_app

    logging.disable(logging.INFO)
    web_app.FRONTEND_DIST_DIR = frontend_dist
    run_dir = evidence / "runs" / args.run_label
    run_dir.mkdir(parents=True, exist_ok=True)
    for scenario in scenarios:
        started = time.monotonic()
        print(f"[p1_longtask] {scenario} ...", flush=True)
        try:
            payload = (
                run_longtask(args, evidence)
                if scenario == "longtask"
                else run_slot_sequence(args, evidence)
            )
            payload["wall_ms"] = round1((time.monotonic() - started) * 1000)
            (run_dir / f"{scenario}.json").write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            print(
                f"[p1_longtask] {scenario} done in {payload['wall_ms']} ms",
                flush=True,
            )
        except Exception as exc:
            import traceback

            (run_dir / f"{scenario}-error.json").write_text(
                json.dumps(
                    {
                        "error": f"{type(exc).__name__}: {exc}",
                        "traceback": traceback.format_exc(),
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            print(f"[p1_longtask] {scenario} failed: {exc}", flush=True)
            raise
    print(f"Saved evidence to {run_dir}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
