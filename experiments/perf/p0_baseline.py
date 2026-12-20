#!/usr/bin/env python3
"""P0 baseline measurement for the production crawl-execution path.

This is a measurement harness, not production code.  It replays the synthetic
fixture from ``app/tests/test_execution.py`` at larger sizes, records milestone
timestamps and stage intervals through lightweight wrappers around the real
runtime, and stores raw run evidence outside the repository.

Example (from the repository root):
    python -m uv run --project app --extra dev --frozen --no-sync \
        python experiments/perf/p0_baseline.py \
        --evidence-dir /path/to/ai-ecom-crawler-evidence/experiments/perf/p0-baseline-20261220
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import os
import platform
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
import zipfile
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from statistics import median
from typing import Any
from urllib.parse import urlsplit

REPO_ROOT = Path(__file__).resolve().parents[2]
APP_DIR = REPO_ROOT / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

# Imports are intentionally after sys.path setup so this script also works
# through ``python -m uv run --project app ...`` without changing PYTHONPATH.
from unittest import mock

from ecom_crawler import execution as execution_module
from ecom_crawler import pipeline as pipeline_module
from ecom_crawler.execution import (
    ExecutionResult,
    build_task,
    run_and_export,
)
from ecom_crawler.runtime import runner as runner_module
from ecom_crawler.runtime.fetcher import DomainLimiter, ScraplingFetcher
from ecom_crawler.runtime.runner import TaskRunner
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.telemetry import RequestRecorder
from ecom_crawler.runtime.worker import Worker
from ecom_crawler.validate import validate_run
from tests.test_execution import RULE_TEMPLATE, fixture_server

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}

SCENARIO_SPECS: dict[str, dict[str, Any]] = {
    "cli10": {"kind": "cli", "products": 10, "tasks": 1},
    "cli100": {"kind": "cli", "products": 100, "tasks": 1},
    "web10": {"kind": "web", "products": 10, "tasks": 1},
    "web100": {"kind": "web", "products": 100, "tasks": 1},
    "web2x10": {"kind": "web", "products": 10, "tasks": 2},
    "pause10": {"kind": "pause", "products": 10, "tasks": 1},
    # Pause/resume is a micro-measurement; one round bounds wall time while
    # keeping the progress-write cost visible alongside both item sizes.
    "pause100": {"kind": "pause", "products": 100, "tasks": 1, "max_rounds": 1},
}

DEFAULT_SCENARIOS = [
    "cli10",
    "cli100",
    "web10",
    "web100",
    "web2x10",
    "pause10",
    "pause100",
]
BRIEF_KEYS = [
    "claim_wait_ms",
    "first_product_commit_ms",
    "all_products_commit_ms",
    "finished_ms",
    "export_ready_ms",
    "export_tail_ms",
    "requests_total",
    "retries_total",
    "limiter_wait_sum_ms",
    "fetch_get_sum_ms",
    "network_ms",
    "db_total_ms",
    "db_connections_total",
    "db_sql_total",
    "db_connections_per_item",
    "db_sql_per_item",
    "db_sql_select_per_item",
    "db_sql_write_per_item",
    "mark_item_ms",
    "finish_item_ms",
    "process_item_ms",
    "finalize_ms",
    "counts_ms",
    "extract_ms",
    "validate_ms",
    "record_ms",
    "convert_ms",
    "export_run_ms",
    "file_writes_total",
    "file_bytes_total",
    "file_write_time_ms",
    "write_progress_ms",
    "progress_bytes",
    "paused_ms",
    "sql_by_kind",
]


def ns_now() -> int:
    return time.perf_counter_ns()


def ms(ns: int | None) -> float | None:
    return None if ns is None else round(ns / 1_000_000, 3)


def duration_ms(start_ns: int, end_ns: int | None) -> float:
    return round(max(0, (end_ns if end_ns is not None else ns_now()) - start_ns) / 1e6, 3)


def union_ms(intervals: list[tuple[int, int]]) -> float:
    if not intervals:
        return 0.0
    ordered = sorted(intervals)
    current_start, current_end = ordered[0]
    total = 0
    for start, end in ordered[1:]:
        if start <= current_end:
            current_end = max(current_end, end)
        else:
            total += current_end - current_start
            current_start, current_end = start, end
    total += current_end - current_start
    return round(total / 1e6, 3)


@dataclass
class PhaseStat:
    count: int = 0
    duration_ns: int = 0
    intervals: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class TaskObservation:
    task_id: str
    expected_products: int
    root_dir: Path
    enqueue_ns: int | None = None
    claim_ns: int | None = None
    first_product_commit_ns: int | None = None
    all_products_commit_ns: int | None = None
    last_product_commit_ns: int | None = None
    finished_ns: int | None = None
    paused_ns: int | None = None
    export_ready_ns: int | None = None
    finished_outcome: str | None = None
    done_count: int = 0
    product_commit_events: list[dict[str, float]] = field(default_factory=list)
    spans: dict[str, PhaseStat] = field(default_factory=dict)
    db_connections: dict[str, int] = field(default_factory=dict)
    db_sql: dict[str, Counter[str]] = field(default_factory=dict)
    db_time_ns: dict[str, int] = field(default_factory=dict)
    method_calls: dict[str, Counter[str]] = field(default_factory=dict)
    file_writes: dict[str, dict[str, int]] = field(default_factory=dict)
    mark_item_count: int = 0
    mark_item_time_ns: int = 0
    progress_bytes: int | None = None
    first_product_event: threading.Event = field(default_factory=threading.Event, repr=False)
    all_products_event: threading.Event = field(default_factory=threading.Event, repr=False)
    paused_event: threading.Event = field(default_factory=threading.Event, repr=False)
    finished_event: threading.Event = field(default_factory=threading.Event, repr=False)


class Recorder:
    """Collects task-attributed measurements through transparent wrappers."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._tls = threading.local()
        self._observations: dict[str, TaskObservation] = {}
        self.worker_stats: dict[str, Any] = {}
        self._stack: ExitStack | None = None

    # -- context management -------------------------------------------------
    @contextmanager
    def task_context(self, task_id: str, phase: str) -> Iterator[None]:
        previous = getattr(self._tls, "ctx", None)
        self._tls.ctx = (task_id, phase)
        try:
            yield
        finally:
            self._tls.ctx = previous

    def current_context(self) -> tuple[str | None, str | None]:
        ctx = getattr(self._tls, "ctx", None)
        return ctx if ctx is not None else (None, None)

    def reset_scenario(self) -> None:
        with self._lock:
            self._observations.clear()
            self.worker_stats = {}

    def register(self, obs: TaskObservation) -> None:
        with self._lock:
            self._observations[obs.task_id] = obs

    def unregister(self, task_id: str) -> None:
        with self._lock:
            self._observations.pop(task_id, None)

    def _obs(self, task_id: str | None) -> tuple[TaskObservation | None, str | None]:
        if task_id is None:
            task_id, phase = self.current_context()
        else:
            ctx_task, ctx_phase = self.current_context()
            phase = ctx_phase if ctx_task == task_id else "background"
        if not task_id:
            return None, None
        with self._lock:
            return self._observations.get(task_id), phase

    def _obs_any(self, task_id: str | None) -> tuple[TaskObservation | None, str]:
        if task_id is None:
            task_id, phase = self.current_context()
        else:
            ctx_task, ctx_phase = self.current_context()
            phase = ctx_phase if ctx_task == task_id else "background"
        if not task_id:
            return None, phase or "background"
        with self._lock:
            return self._observations.get(task_id), phase or "background"

    # -- measurement primitives --------------------------------------------
    def record_span(self, task_id: str | None, name: str, start_ns: int, end_ns: int | None = None) -> None:
        obs, _ = self._obs(task_id)
        if obs is None:
            return
        end = end_ns if end_ns is not None else ns_now()
        duration = max(0, end - start_ns)
        with self._lock:
            stat = obs.spans.setdefault(name, PhaseStat())
            stat.count += 1
            stat.duration_ns += duration
            stat.intervals.append((start_ns, end))

    def add_method(self, task_id: str | None, name: str, start_ns: int | None = None, end_ns: int | None = None) -> None:
        obs, phase = self._obs_any(task_id)
        if obs is None:
            return
        with self._lock:
            counter = obs.method_calls.setdefault(phase or "background", Counter())
            counter[name] += 1

    def add_db_connection(self, task_id: str | None, phase: str, start_ns: int) -> None:
        obs, _ = self._obs(task_id)
        if obs is None:
            return
        with self._lock:
            obs.db_connections[phase] = obs.db_connections.get(phase, 0) + 1
            obs.db_time_ns.setdefault(phase, 0)
            # The two PRAGMA statements run inside _connect before the trace
            # callback can be registered.
            counter = obs.db_sql.setdefault(phase, Counter())
            counter["PRAGMA"] += 2
        _ = start_ns

    def add_sql(self, task_id: str | None, phase: str, statement: str) -> None:
        obs, _ = self._obs(task_id)
        if obs is None:
            return
        kind = sql_kind(statement)
        with self._lock:
            obs.db_sql.setdefault(phase, Counter())[kind] += 1

    def add_db_time(self, task_id: str | None, phase: str, start_ns: int, end_ns: int) -> None:
        obs, _ = self._obs(task_id)
        if obs is None:
            return
        with self._lock:
            obs.db_time_ns[phase] = obs.db_time_ns.get(phase, 0) + max(0, end_ns - start_ns)

    def add_file_write(
        self, task_id: str | None, path: Path, start_ns: int, end_ns: int, *, count_only: bool = False
    ) -> None:
        obs, _ = self._obs(task_id)
        if obs is None:
            return
        category = relative_category(obs.root_dir, Path(path))
        with self._lock:
            entry = obs.file_writes.setdefault(category, {"count": 0, "time_ns": 0})
            entry["count"] += 1
            if not count_only:
                entry["time_ns"] += max(0, end_ns - start_ns)

    # -- wrapper installation ----------------------------------------------
    def install(self) -> ExitStack:
        stack = ExitStack()
        self._stack = stack
        recorder = self

        def wrap_method(cls: type[Any], name: str, factory: Any) -> None:
            original = getattr(cls, name)

            def wrapper(instance: Any, *args: Any, **kwargs: Any) -> Any:
                return factory(instance, original, args, kwargs)

            wrapper.__name__ = getattr(original, "__name__", name)
            stack.enter_context(mock.patch.object(cls, name, wrapper))

        def wrap_module_attr(module: Any, name: str, factory: Any) -> None:
            original = getattr(module, name)

            def wrapper(*args: Any, **kwargs: Any) -> Any:
                return factory(original, args, kwargs)

            wrapper.__name__ = getattr(original, "__name__", name)
            stack.enter_context(mock.patch.object(module, name, wrapper))

        # -- TaskStore methods ---------------------------------------------
        original_connect = TaskStore._connect

        @contextmanager
        def connect_wrapper(store_self: TaskStore) -> Iterator[Any]:
            task_id, phase = recorder.current_context()
            obs, _ = recorder._obs(task_id)
            start = ns_now()
            with original_connect(store_self) as connection:
                if obs is not None:
                    recorder.add_db_connection(task_id, phase or "run", start)

                    def trace(statement: str) -> None:
                        recorder.add_sql(task_id, phase or "run", statement)

                    connection.set_trace_callback(trace)
                try:
                    yield connection
                finally:
                    if obs is not None:
                        with suppress(Exception):
                            connection.set_trace_callback(None)
                        end = ns_now()
                        recorder.add_db_time(task_id, phase or "run", start, end)
                        recorder.record_span(task_id, "db_connect", start, end)

        stack.enter_context(mock.patch.object(TaskStore, "_connect", connect_wrapper))

        def simple_store_method(name: str) -> None:
            def factory(store_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
                task_id = task_id_from_args(args, kwargs)
                recorder.add_method(task_id, name)
                return original(store_self, *args, **kwargs)

            wrap_method(TaskStore, name, factory)

        for method_name in (
            "get_task",
            "check_lease",
            "assert_lease",
            "renew_lease",
            "release_lease",
            "add_item",
            "claim_items",
            "reconcile_task",
            "items",
            "item_counts",
            "count_items",
        ):
            simple_store_method(method_name)

        def request_start_factory(store_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = args[0] if args else kwargs.get("task_id")
            with recorder.task_context(str(task_id), "submit"):
                result = original(store_self, *args, **kwargs)
            end = ns_now()
            obs, _ = recorder._obs(task_id)
            if obs is not None:
                obs.enqueue_ns = end
            return result

        wrap_method(TaskStore, "request_start", request_start_factory)

        def claim_tasks_factory(store_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            start = ns_now()
            result = original(store_self, *args, **kwargs)
            end = ns_now()
            with recorder._lock:
                stats = recorder.worker_stats.setdefault(
                    "claim_tasks", {"calls": 0, "empty_calls": 0, "duration_ns": 0}
                )
                stats["calls"] += 1
                if not result:
                    stats["empty_calls"] += 1
                stats["duration_ns"] += max(0, end - start)
                for task, _lease in result:
                    obs = recorder._observations.get(task.task_id)
                    if obs is not None and obs.claim_ns is None:
                        obs.claim_ns = end
            return result

        wrap_method(TaskStore, "claim_tasks", claim_tasks_factory)

        def settle_expired_factory(store_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            start = ns_now()
            result = original(store_self, *args, **kwargs)
            with recorder._lock:
                stats = recorder.worker_stats.setdefault(
                    "settle_expired_tasks", {"calls": 0, "duration_ns": 0}
                )
                stats["calls"] += 1
                stats["duration_ns"] += max(0, ns_now() - start)
            return result

        wrap_method(TaskStore, "settle_expired_tasks", settle_expired_factory)

        def mark_item_factory(
            store_self: Any,
            original: Any,
            args: tuple[Any, ...],
            kwargs: dict[str, Any],
        ) -> str:
            task_id = args[0] if args else kwargs.get("task_id")
            requested_state = args[2] if len(args) > 2 else kwargs.get("state")
            result_arg = args[3] if len(args) > 3 else kwargs.get("result")
            start = ns_now()
            stored_state = original(store_self, *args, **kwargs)
            end = ns_now()
            recorder.add_method(task_id, "mark_item")
            recorder.record_span(task_id, "mark_item", start, end)
            obs, _ = recorder._obs(task_id)
            if obs is not None:
                with recorder._lock:
                    obs.mark_item_count += 1
                    obs.mark_item_time_ns += max(0, end - start)
                    if stored_state != requested_state:
                        obs.method_calls.setdefault("mark_item_changed", Counter())[
                            f"{requested_state}->{stored_state}"
                        ] += 1
                    is_product = (
                        isinstance(result_arg, dict)
                        and result_arg.get("product_record") is not None
                    )
                    if is_product and stored_state == "DONE":
                        obs.done_count += 1
                        obs.product_commit_events.append(
                            {
                                "t_ms": round(
                                    (end - (obs.enqueue_ns or end)) / 1e6, 3
                                ),
                                "elapsed_ms": round((end - start) / 1e6, 3),
                            }
                        )
                        if obs.first_product_commit_ns is None:
                            obs.first_product_commit_ns = end
                            obs.first_product_event.set()
                        obs.last_product_commit_ns = end
                        if obs.done_count >= obs.expected_products:
                            obs.all_products_commit_ns = end
                            obs.all_products_event.set()
            return stored_state

        wrap_method(TaskStore, "mark_item", mark_item_factory)

        def update_task_factory(
            store_self: Any,
            original: Any,
            args: tuple[Any, ...],
            kwargs: dict[str, Any],
        ) -> bool:
            task_id = args[0] if args else kwargs.get("task_id")
            start = ns_now()
            updated = original(store_self, *args, **kwargs)
            end = ns_now()
            recorder.add_method(task_id, "update_task")
            obs, _ = recorder._obs(task_id)
            if updated and obs is not None:
                new_state = kwargs.get("state")
                if new_state == "FINISHED":
                    with recorder._lock:
                        if obs.finished_ns is None:
                            obs.finished_ns = end
                            obs.finished_outcome = kwargs.get("outcome")
                        obs.finished_event.set()
                elif new_state == "PAUSED":
                    with recorder._lock:
                        obs.paused_ns = end
                        obs.paused_event.set()
            _ = start
            return updated

        wrap_method(TaskStore, "update_task", update_task_factory)

        # -- TaskRunner methods --------------------------------------------
        def run_factory(runner_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = runner_self.task.task_id
            start = ns_now()
            with recorder.task_context(task_id, "run"):
                try:
                    return original(runner_self, *args, **kwargs)
                finally:
                    recorder.record_span(task_id, "task_run", start)

        wrap_method(TaskRunner, "run", run_factory)

        def process_item_factory(runner_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = runner_self.task.task_id
            start = ns_now()
            with recorder.task_context(task_id, "run"):
                try:
                    return original(runner_self, *args, **kwargs)
                finally:
                    recorder.record_span(task_id, "process_item", start)

        wrap_method(TaskRunner, "_process_item", process_item_factory)

        def finish_item_factory(runner_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = runner_self.task.task_id
            start = ns_now()
            with recorder.task_context(task_id, "run"):
                try:
                    return original(runner_self, *args, **kwargs)
                finally:
                    recorder.record_span(task_id, "finish_item", start)

        wrap_method(TaskRunner, "_finish_item", finish_item_factory)

        def finalize_factory(runner_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = runner_self.task.task_id
            start = ns_now()
            with recorder.task_context(task_id, "run"):
                try:
                    return original(runner_self, *args, **kwargs)
                finally:
                    recorder.record_span(task_id, "finalize", start)

        wrap_method(TaskRunner, "_finalize", finalize_factory)

        def counts_factory(runner_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = runner_self.task.task_id
            start = ns_now()
            try:
                return original(runner_self, *args, **kwargs)
            finally:
                recorder.record_span(task_id, "counts", start)

        wrap_method(TaskRunner, "_counts", counts_factory)

        def write_progress_factory(runner_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = runner_self.task.task_id
            start = ns_now()
            try:
                return original(runner_self, *args, **kwargs)
            finally:
                end = ns_now()
                recorder.record_span(task_id, "write_progress", start, end)
                obs, _ = recorder._obs(task_id)
                if obs is not None:
                    try:
                        obs.progress_bytes = Path(runner_self.progress_path).stat().st_size
                    except OSError:
                        pass

        wrap_method(TaskRunner, "_write_progress", write_progress_factory)

        # -- rate limiter and fetcher -------------------------------------
        def limiter_wait_factory(limiter_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            start = ns_now()
            try:
                return original(limiter_self, *args, **kwargs)
            finally:
                recorder.record_span(None, "limiter_wait", start, ns_now())

        wrap_method(DomainLimiter, "wait", limiter_wait_factory)

        def fetch_get_factory(fetcher_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            start = ns_now()
            try:
                return original(fetcher_self, *args, **kwargs)
            finally:
                recorder.record_span(None, "fetch_get", start, ns_now())

        wrap_method(ScraplingFetcher, "get", fetch_get_factory)

        # -- page processing helpers --------------------------------------
        for attr_name, span_name in (
            ("extract_product", "extract_product"),
            ("validate_product", "validate_product"),
            ("build_record", "build_record"),
            ("discover_urls", "discover_urls"),
        ):
            def helper_factory(
                original: Any, args: tuple[Any, ...], kwargs: dict[str, Any], *, _name: str = span_name
            ) -> Any:
                start = ns_now()
                try:
                    return original(*args, **kwargs)
                finally:
                    recorder.record_span(None, _name, start, ns_now())

            wrap_module_attr(runner_module, attr_name, helper_factory)

        # -- file writes ---------------------------------------------------
        def runner_append_factory(original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            start = ns_now()
            try:
                return original(*args, **kwargs)
            finally:
                end = ns_now()
                recorder.add_file_write(None, Path(args[0]), start, end)

        wrap_module_attr(runner_module, "append_jsonl", runner_append_factory)

        for attr_name in ("write_text", "write_json"):
            def runner_write_factory(
                original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
            ) -> Any:
                start = ns_now()
                try:
                    return original(*args, **kwargs)
                finally:
                    end = ns_now()
                    recorder.add_file_write(None, Path(args[0]), start, end)

            wrap_module_attr(runner_module, attr_name, runner_write_factory)

        def telemetry_record_factory(
            recorder_self: Any, original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]
        ) -> Any:
            start = ns_now()
            try:
                return original(recorder_self, *args, **kwargs)
            finally:
                end = ns_now()
                recorder.add_file_write(None, Path(recorder_self.path), start, end)

        wrap_method(RequestRecorder, "record", telemetry_record_factory)

        def pipeline_write_factory(original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            start = ns_now()
            try:
                return original(*args, **kwargs)
            finally:
                end = ns_now()
                recorder.add_file_write(None, Path(args[0]), start, end)

        wrap_module_attr(pipeline_module, "atomic_write_text", pipeline_write_factory)

        # -- CLI export bridge --------------------------------------------
        def convert_factory(original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            task_id = Path(args[0]).parent.name
            start = ns_now()
            with recorder.task_context(task_id, "export"):
                try:
                    result = original(*args, **kwargs)
                    end = ns_now()
                    recorder.record_span(task_id, "convert", start, end)
                    out_dir = Path(args[2])
                    recorder.add_file_write(task_id, out_dir / "task.json", start, start, count_only=True)
                    recorder.add_file_write(
                        task_id, out_dir / "candidates.jsonl", start, start, count_only=True
                    )
                    return result
                except Exception:
                    recorder.record_span(task_id, "convert", start)
                    raise

        wrap_module_attr(execution_module, "convert_task_to_run_dir", convert_factory)

        def export_factory(original: Any, args: tuple[Any, ...], kwargs: dict[str, Any]) -> Any:
            run_dir = Path(args[0])
            task_id = run_dir.parent.name
            start = ns_now()
            with recorder.task_context(task_id, "export"):
                try:
                    result = original(*args, **kwargs)
                    end = ns_now()
                    recorder.record_span(task_id, "export_run", start, end)
                    obs, _ = recorder._obs(task_id)
                    if obs is not None and obs.export_ready_ns is None:
                        obs.export_ready_ns = end
                    return result
                except Exception:
                    recorder.record_span(task_id, "export_run", start)
                    raise

        wrap_module_attr(execution_module, "export_run", export_factory)

        return stack


def sql_kind(statement: str) -> str:
    text = " ".join(str(statement or "").strip().split())
    head = text.split(" ", 1)[0].upper() if text else ""
    if head in {"SELECT", "WITH"}:
        return "SELECT"
    if head in {"INSERT", "UPDATE", "DELETE", "REPLACE"}:
        return "WRITE"
    if head in {"BEGIN", "COMMIT", "ROLLBACK", "SAVEPOINT", "RELEASE"}:
        return "TXN"
    if head == "PRAGMA":
        return "PRAGMA"
    return "OTHER"


def task_id_from_args(args: tuple[Any, ...], kwargs: dict[str, Any]) -> str | None:
    if args:
        first = args[0]
        if isinstance(first, str):
            return first
        task_id = getattr(first, "task_id", None)
        if isinstance(task_id, str):
            return task_id
    for key in ("task_id",):
        value = kwargs.get(key)
        if isinstance(value, str):
            return value
    return None


def relative_category(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except (OSError, ValueError):
        return path.name


def parse_requests(path: Path) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    paths: Counter[str] = Counter()
    statuses: Counter[str] = Counter()
    attempts: Counter[int] = Counter()
    for row in rows:
        paths[urlsplit(str(row.get("url") or "")).path] += 1
        statuses[str(row.get("status"))] += 1
        attempts[int(row.get("attempt") or 1)] += 1
    return {
        "rows": len(rows),
        "retries": sum(1 for row in rows if int(row.get("attempt") or 1) > 1),
        "attempts": {str(k): v for k, v in sorted(attempts.items())},
        "statuses": dict(statuses),
        "path_counts": dict(paths),
        "duplicate_paths": {k: v for k, v in paths.items() if v > 1},
        "network_ms": round(sum(float(row.get("duration_ms") or 0) for row in rows), 3),
        "bytes": sum(int(row.get("bytes") or 0) for row in rows),
    }


def scan_artifacts(root: Path) -> dict[str, Any]:
    files: dict[str, int] = {}
    if root.is_dir():
        for path in sorted(root.rglob("*")):
            if path.is_file():
                try:
                    files[path.relative_to(root).as_posix()] = path.stat().st_size
                except OSError:
                    continue
    return {"files": files, "bytes": sum(files.values())}


def summarize_observation(
    obs: TaskObservation,
    *,
    requests_path: Path,
    artifact_root: Path,
    export_dir: Path | None,
    db_path: Path | None,
) -> dict[str, Any]:
    enqueue = obs.enqueue_ns

    def rel_ns(value: int | None) -> float | None:
        if value is None or enqueue is None:
            return None
        return ms(value - enqueue)

    def gap_ms(a: int | None, b: int | None) -> float | None:
        if a is None or b is None:
            return None
        return ms(max(0, b - a))

    spans: dict[str, dict[str, Any]] = {}
    for name, stat in sorted(obs.spans.items()):
        spans[name] = {
            "calls": stat.count,
            "sum_ms": ms(stat.duration_ns),
            "union_ms": union_ms(stat.intervals),
        }

    db_phases: dict[str, dict[str, Any]] = {}
    for phase in sorted(set(obs.db_connections) | set(obs.db_time_ns) | set(obs.db_sql)):
        sql = obs.db_sql.get(phase, Counter())
        by_kind = {
            k: int(sql.get(k, 0))
            for k in ("SELECT", "WRITE", "TXN", "PRAGMA", "OTHER")
        }
        db_phases[phase] = {
            "connections": int(obs.db_connections.get(phase, 0)),
            "db_ms": ms(obs.db_time_ns.get(phase, 0)),
            "sql_total": sum(by_kind.values()),
            **{f"sql_{k.lower()}": v for k, v in by_kind.items()},
        }
    db_totals = {
        "connections": sum(p["connections"] for p in db_phases.values()),
        "sql_total": sum(p["sql_total"] for p in db_phases.values()),
        "sql_select": sum(p["sql_select"] for p in db_phases.values()),
        "sql_write": sum(p["sql_write"] for p in db_phases.values()),
        "sql_txn": sum(p["sql_txn"] for p in db_phases.values()),
        "sql_pragma": sum(p["sql_pragma"] for p in db_phases.values()),
        "sql_other": sum(p["sql_other"] for p in db_phases.values()),
        "db_ms": round(sum(p["db_ms"] or 0 for p in db_phases.values()), 3),
    }

    artifacts = scan_artifacts(artifact_root)
    file_writes: dict[str, dict[str, Any]] = {}
    for category, entry in obs.file_writes.items():
        file_writes[category] = {
            "count": entry["count"],
            "time_ms": ms(entry["time_ns"]),
            "bytes": artifacts["files"].get(category, 0),
        }
    # Include any artifact written outside wrapped helpers (for example the
    # bridge's Path.write_text pair) so byte totals stay honest.
    for category, size in artifacts["files"].items():
        if category not in file_writes:
            file_writes[category] = {"count": None, "time_ms": None, "bytes": size}
    total_writes = sum(entry["count"] for entry in file_writes.values() if entry["count"])
    total_write_time = sum(
        entry["time_ms"] or 0 for entry in file_writes.values() if entry["time_ms"]
    )

    requests = parse_requests(requests_path)
    export_info: dict[str, Any] = {}
    if export_dir is not None:
        export_info = {
            "exists": export_dir.is_dir(),
            "artifacts": scan_artifacts(export_dir),
        }
    db_info: dict[str, Any] = {}
    if db_path is not None:
        db_files = {}
        for candidate in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
            if candidate.is_file():
                db_files[candidate.name] = candidate.stat().st_size
        db_info = {"files": db_files, "bytes": sum(db_files.values())}

    expected = max(obs.expected_products, 1)
    brief = {
        "enqueue_ms": rel_ns(enqueue),
        "claim_ms": rel_ns(obs.claim_ns),
        "claim_wait_ms": gap_ms(enqueue, obs.claim_ns),
        "first_product_commit_ms": rel_ns(obs.first_product_commit_ns),
        "all_products_commit_ms": rel_ns(obs.all_products_commit_ns),
        "last_product_commit_ms": rel_ns(obs.last_product_commit_ns),
        "finished_ms": rel_ns(obs.finished_ns),
        "paused_ms": rel_ns(obs.paused_ns),
        "export_ready_ms": rel_ns(obs.export_ready_ns),
        "export_tail_ms": gap_ms(obs.last_product_commit_ns, obs.export_ready_ns),
        "run_after_claim_ms": gap_ms(obs.claim_ns, obs.finished_ns),
        "requests_total": requests["rows"],
        "retries_total": requests["retries"],
        "network_ms": requests["network_ms"],
        "request_bytes": requests["bytes"],
        "limiter_wait_sum_ms": spans.get("limiter_wait", {}).get("sum_ms"),
        "fetch_get_sum_ms": spans.get("fetch_get", {}).get("sum_ms"),
        "db_total_ms": db_totals["db_ms"],
        "db_connections_total": db_totals["connections"],
        "db_sql_total": db_totals["sql_total"],
        "db_connections_per_item": round(db_totals["connections"] / expected, 3),
        "db_sql_per_item": round(db_totals["sql_total"] / expected, 3),
        "db_sql_select_per_item": round(db_totals["sql_select"] / expected, 3),
        "db_sql_write_per_item": round(db_totals["sql_write"] / expected, 3),
        "mark_item_ms": spans.get("mark_item", {}).get("sum_ms"),
        "finish_item_ms": spans.get("finish_item", {}).get("sum_ms"),
        "process_item_ms": spans.get("process_item", {}).get("sum_ms"),
        "finalize_ms": spans.get("finalize", {}).get("sum_ms"),
        "counts_ms": spans.get("counts", {}).get("sum_ms"),
        "extract_ms": spans.get("extract_product", {}).get("sum_ms"),
        "validate_ms": spans.get("validate_product", {}).get("sum_ms"),
        "record_ms": spans.get("build_record", {}).get("sum_ms"),
        "discover_ms": spans.get("discover_urls", {}).get("sum_ms"),
        "convert_ms": spans.get("convert", {}).get("sum_ms"),
        "export_run_ms": spans.get("export_run", {}).get("sum_ms"),
        "write_progress_ms": spans.get("write_progress", {}).get("sum_ms"),
        "progress_bytes": obs.progress_bytes,
        "file_writes_total": total_writes if total_writes else None,
        "file_bytes_total": artifacts["bytes"],
        "file_write_time_ms": round(total_write_time, 3) if total_writes else None,
        "sql_by_kind": {
            "select": db_totals["sql_select"],
            "write": db_totals["sql_write"],
            "txn": db_totals["sql_txn"],
            "pragma": db_totals["sql_pragma"],
            "other": db_totals["sql_other"],
        },
    }
    return {
        "task_id": obs.task_id,
        "expected_products": obs.expected_products,
        "done_products": obs.done_count,
        "finished_outcome": obs.finished_outcome,
        "milestones": brief,
        "spans": spans,
        "db": {"phases": db_phases, "totals": db_totals},
        "method_calls": {
            phase: dict(counter) for phase, counter in sorted(obs.method_calls.items())
        },
        "file_writes": file_writes,
        "requests": requests,
        "product_commit_events": obs.product_commit_events,
        "artifacts": artifacts,
        "export": export_info,
        "db_files": db_info,
    }


def validate_cli_result(
    result: ExecutionResult,
    *,
    products: int,
    requests_logged: list[str],
    robots_probes: int = 1,
) -> dict[str, Any]:
    errors: list[str] = []
    task_result = result.task_result
    counts = task_result.get("counts", {})
    if task_result.get("state") != "FINISHED":
        errors.append(f"state={task_result.get('state')}")
    if counts.get("valid_products") != products:
        errors.append(
            f"valid_products={counts.get('valid_products')} expected={products}"
        )
    if task_result.get("outcome") != "COMPLETED":
        errors.append(f"outcome={task_result.get('outcome')}")
    if task_result.get("stop_reason") not in {"NATURAL_END", None, ""}:
        errors.append(f"stop_reason={task_result.get('stop_reason')}")
    if result.export_dir is None or not result.export_dir.is_dir():
        errors.append("export_dir missing")
        return {"ok": False, "errors": errors}
    validation = validate_run(result.export_dir)
    if validation:
        errors.append(f"validate_run={validation[:5]}")
    export_csv = result.export_dir / "products.csv"
    export_rows: list[list[str]] = []
    if export_csv.is_file():
        export_rows = list(csv.reader(export_csv.read_text(encoding="utf-8").splitlines()))
    else:
        errors.append("export/products.csv missing")
    if len(export_rows) != products + 1:
        errors.append(f"export products.csv rows={len(export_rows)} expected={products + 1}")
    if export_rows and export_rows[0] and len(export_rows[0]) != 9:
        errors.append(f"export products.csv columns={len(export_rows[0])} expected=9")
    source_urls = [row[-1] for row in export_rows[1:] if row]
    if len(source_urls) != products or len(set(source_urls)) != products:
        errors.append(
            f"source_url unique={len(set(source_urls))} total={len(source_urls)} expected={products}"
        )
    records_path = result.export_dir / "records.jsonl"
    records = 0
    if records_path.is_file():
        records = sum(1 for line in records_path.read_text(encoding="utf-8").splitlines() if line.strip())
    else:
        errors.append("export/records.jsonl missing")
    if records != products:
        errors.append(f"records.jsonl lines={records} expected={products}")
    task_csv = result.out_dir / "products.csv"
    task_rows = []
    if task_csv.is_file():
        task_rows = list(csv.reader(task_csv.read_text(encoding="utf-8").splitlines()))
    else:
        errors.append("task products.csv missing")
    if len(task_rows) != products + 1:
        errors.append(f"task products.csv rows={len(task_rows)} expected={products + 1}")
    # Fixture-side request count: robots probes, one listing, and N product pages.
    expected_requests = products + 1 + robots_probes
    if len(requests_logged) != expected_requests:
        errors.append(
            f"fixture requests={len(requests_logged)} expected={expected_requests}"
        )
    expected = Counter({"/robots.txt": robots_probes, "/": 1})
    expected.update({f"/p{i}.html": 1 for i in range(1, products + 1)})
    if Counter(requests_logged) != expected:
        errors.append("fixture request paths differ from expected single fetch set")
    return {
        "ok": not errors,
        "errors": errors,
        "export_rows": len(export_rows) - 1,
        "records": records,
        "task_csv_rows": len(task_rows) - 1,
        "fixture_requests": len(requests_logged),
        "fixture_unique_paths": len(set(requests_logged)),
        "robots_probes": robots_probes,
        "fixture_request_counts": dict(Counter(requests_logged)),
    }


def validate_web_result(
    client: Any,
    task_id: str,
    *,
    task_dir: Path,
    products: int,
    requests_logged: list[str],
    export_zip: bytes | None,
) -> dict[str, Any]:
    errors: list[str] = []
    detail = client.get(f"/api/tasks/{task_id}")
    if detail.status_code != 200:
        errors.append(f"GET task status={detail.status_code}")
        payload: dict[str, Any] = {}
    else:
        payload = detail.json()
    if payload.get("state") != "FINISHED":
        errors.append(f"state={payload.get('state')}")
    counts = payload.get("counts") or {}
    if counts.get("valid_products") != products:
        errors.append(f"valid_products={counts.get('valid_products')} expected={products}")
    if payload.get("outcome") != "COMPLETED":
        errors.append(f"outcome={payload.get('outcome')}")
    if payload.get("stop_reason") not in {"NATURAL_END", None, ""}:
        errors.append(f"stop_reason={payload.get('stop_reason')}")
    task_result_path = task_dir / "task-result.json"
    task_result: dict[str, Any] = {}
    if task_result_path.is_file():
        task_result = json.loads(task_result_path.read_text(encoding="utf-8"))
    else:
        errors.append("task-result.json missing")
    if task_result.get("state") != "FINISHED":
        errors.append(f"task-result state={task_result.get('state')}")
    if (task_result.get("counts") or {}).get("valid_products") != products:
        errors.append(
            f"task-result valid_products={(task_result.get('counts') or {}).get('valid_products')}"
        )
    task_csv = task_dir / "products.csv"
    rows: list[list[str]] = []
    if task_csv.is_file():
        rows = list(csv.reader(task_csv.read_text(encoding="utf-8").splitlines()))
    else:
        errors.append("task products.csv missing")
    if len(rows) != products + 1:
        errors.append(f"task products.csv rows={len(rows)} expected={products + 1}")
    if rows and rows[0] and len(rows[0]) != 9:
        errors.append(f"task products.csv columns={len(rows[0])} expected=9")
    expected_requests = products + 2
    if len(requests_logged) != expected_requests:
        errors.append(
            f"fixture requests={len(requests_logged)} expected={expected_requests}"
        )
    expected_paths = {"/robots.txt", "/"}
    expected_paths.update(f"/p{i}.html" for i in range(1, products + 1))
    if Counter(requests_logged) != Counter({path: 1 for path in expected_paths}):
        errors.append("fixture request paths differ from expected single fetch set")
    zip_info: dict[str, Any] = {}
    if export_zip is None:
        errors.append("export zip missing")
    else:
        try:
            with zipfile.ZipFile(io.BytesIO(export_zip)) as archive:
                names = archive.namelist()
                zip_info["names"] = names
                zip_info["bytes"] = len(export_zip)
                if "products.csv" not in names:
                    errors.append("export zip missing products.csv")
                else:
                    zip_rows = list(
                        csv.reader(
                            archive.read("products.csv")
                            .decode("utf-8")
                            .splitlines()
                        )
                    )
                    zip_info["products_csv_rows"] = len(zip_rows) - 1
                    if len(zip_rows) != products + 1:
                        errors.append(
                            f"export zip products.csv rows={len(zip_rows)} expected={products + 1}"
                        )
                if "task-result.json" not in names:
                    errors.append("export zip missing task-result.json")
        except (zipfile.BadZipFile, OSError, UnicodeDecodeError) as exc:
            errors.append(f"export zip invalid: {type(exc).__name__}: {exc}")
    return {
        "ok": not errors,
        "errors": errors,
        "export_zip": zip_info,
        "task_csv_rows": len(rows) - 1,
        "fixture_requests": len(requests_logged),
        "fixture_unique_paths": len(set(requests_logged)),
        "fixture_request_counts": dict(Counter(requests_logged)),
    }


def copy_evidence(
    destination: Path,
    task_dir: Path,
    *,
    export_dir: Path | None = None,
) -> None:
    destination.mkdir(parents=True, exist_ok=True)
    candidates = [
        task_dir / "task-result.json",
        task_dir / "products.csv",
        task_dir / "urls.csv",
        task_dir / "requests.ndjson",
        task_dir / "task-progress.json",
    ]
    for path in candidates:
        if path.is_file():
            target = destination / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
    if export_dir is not None and export_dir.is_dir():
        for rel in (
            "products.csv",
            "task-result.json",
            "records.jsonl",
            "diagnostics/excluded.jsonl",
            "diagnostics/failed.jsonl",
        ):
            path = export_dir / rel
            if path.is_file():
                target = destination / "export" / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)


def run_cli_scenario(
    scenario: str,
    spec: dict[str, Any],
    *,
    round_index: int,
    evidence_run_dir: Path,
    recorder: Recorder,
    args: argparse.Namespace,
) -> dict[str, Any]:
    products = int(spec["products"])
    task_id = f"{scenario}-{round_index}"
    fixture_requests: list[str] = []
    with tempfile.TemporaryDirectory(prefix="p0-baseline-") as temporary, fixture_server(
        products=products, requests=fixture_requests
    ) as base:
        root = Path(temporary)
        rule = root / "rule.yaml"
        rule.write_text(RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8")
        db_path = root / "tasks.db"
        out_root = root / "tasks"
        task_dir = out_root / task_id
        obs = TaskObservation(
            task_id=task_id,
            expected_products=products,
            root_dir=task_dir,
        )
        recorder.register(obs)
        try:
            result = run_and_export(
                rule_path=rule,
                db_path=db_path,
                out_root=out_root,
                task_id=task_id,
                task_type="product",
                max_products=products,
                max_seconds=args.max_seconds,
                max_attempts=args.max_attempts,
                per_domain_rps=args.per_domain_rps,
            )
            validation = validate_cli_result(
                result,
                products=products,
                requests_logged=list(fixture_requests),
            )
            metrics = summarize_observation(
                obs,
                requests_path=task_dir / "requests.ndjson",
                artifact_root=task_dir,
                export_dir=result.export_dir,
                db_path=db_path,
            )
            metrics["validation"] = validation
            metrics["scenario"] = scenario
            metrics["round"] = round_index
            copy_evidence(evidence_run_dir, task_dir, export_dir=result.export_dir)
            (evidence_run_dir / "metrics.json").write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return metrics
        finally:
            recorder.unregister(task_id)


def run_pause_scenario(
    scenario: str,
    spec: dict[str, Any],
    *,
    round_index: int,
    evidence_run_dir: Path,
    recorder: Recorder,
    args: argparse.Namespace,
) -> dict[str, Any]:
    products = int(spec["products"])
    task_id = f"{scenario}-{round_index}"
    fixture_requests: list[str] = []
    with tempfile.TemporaryDirectory(prefix="p0-baseline-") as temporary, fixture_server(
        products=products, requests=fixture_requests
    ) as base:
        root = Path(temporary)
        rule = root / "rule.yaml"
        rule.write_text(RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8")
        db_path = root / "tasks.db"
        out_root = root / "tasks"
        task_dir = out_root / task_id
        task = build_task(
            rule_path=rule,
            task_id=task_id,
            task_type="product",
            max_urls=100,
            max_products=products,
            max_seconds=args.max_seconds,
            max_attempts=args.max_attempts,
        )
        store = TaskStore(db_path)
        obs = TaskObservation(
            task_id=task_id,
            expected_products=products,
            root_dir=task_dir,
        )
        recorder.register(obs)
        controller_error: list[BaseException] = []

        def controller() -> None:
            if not obs.first_product_event.wait(timeout=args.wait_timeout):
                controller_error.append(RuntimeError("first product commit not observed"))
                return
            try:
                # Separate control connection, mirroring an external pause
                # request while the worker is running.
                TaskStore(db_path).request_pause(task_id)
            except BaseException as exc:  # noqa: BLE001 - report from main thread
                controller_error.append(exc)

        try:
            store.create_task(task)
            store.request_start(task_id)
            thread = threading.Thread(target=controller, name="pause-controller", daemon=True)
            thread.start()
            worker = Worker(
                store,
                out_root=out_root,
                max_tasks=1,
                per_domain_rps=args.per_domain_rps,
            )
            worker.run_once()
            thread.join(timeout=10)
            if controller_error:
                raise controller_error[0]
            paused_task = store.get_task(task_id)
            paused_state = paused_task.state if paused_task is not None else None
            paused_done = obs.done_count
            progress_path = task_dir / "task-progress.json"
            progress_payload: dict[str, Any] = {}
            if progress_path.is_file():
                progress_payload = json.loads(progress_path.read_text(encoding="utf-8"))
            write_progress_spans = obs.spans.get("write_progress")
            write_progress_calls = write_progress_spans.count if write_progress_spans else 0
            # Resume on a fresh worker as the CLI worker command does.
            store.request_resume(task_id)
            worker2 = Worker(
                store,
                out_root=out_root,
                max_tasks=1,
                per_domain_rps=args.per_domain_rps,
            )
            worker2.run_once()
            task_result = json.loads(
                (task_dir / "task-result.json").read_text(encoding="utf-8")
            )
            app_run = task_dir / "app-run"
            target = task_dir / "export"
            execution_module.convert_task_to_run_dir(
                task_dir / "task-result.json",
                task_dir / "products.jsonl",
                app_run,
            )
            export_result = execution_module.export_run(app_run, target, force=True)
            result = ExecutionResult(
                task_id=task_id,
                task_result=task_result,
                out_dir=task_dir,
                app_export=export_result,
                export_dir=target,
            )
            validation = validate_cli_result(
                result,
                products=products,
                requests_logged=list(fixture_requests),
                robots_probes=2,
            )
            pause_errors: list[str] = list(validation.get("errors") or [])
            if paused_state != "PAUSED":
                pause_errors.append(f"paused_state={paused_state}")
            if not (1 <= paused_done < products):
                pause_errors.append(
                    f"paused_done={paused_done} expected between 1 and {products - 1}"
                )
            if write_progress_calls != 1:
                pause_errors.append(f"write_progress_calls={write_progress_calls}")
            if progress_payload.get("state") != "PAUSED":
                pause_errors.append(f"progress state={progress_payload.get('state')}")
            if not progress_path.is_file() or progress_path.stat().st_size <= 0:
                pause_errors.append("task-progress.json missing or empty")
            validation["errors"] = pause_errors
            validation["ok"] = not pause_errors
            validation["paused_state"] = paused_state
            validation["paused_done_products"] = paused_done
            validation["write_progress_calls"] = write_progress_calls
            validation["progress_bytes"] = obs.progress_bytes
            validation["progress_counts"] = progress_payload.get("counts")
            validation["resume_export_ok"] = not (validation.get("errors") or [])
            metrics = summarize_observation(
                obs,
                requests_path=task_dir / "requests.ndjson",
                artifact_root=task_dir,
                export_dir=target,
                db_path=db_path,
            )
            metrics["validation"] = validation
            metrics["scenario"] = scenario
            metrics["round"] = round_index
            metrics["paused_done_products"] = paused_done
            copy_evidence(evidence_run_dir, task_dir, export_dir=target)
            (evidence_run_dir / "metrics.json").write_text(
                json.dumps(metrics, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return metrics
        finally:
            recorder.unregister(task_id)


def run_web_scenario(
    scenario: str,
    spec: dict[str, Any],
    *,
    round_index: int,
    evidence_run_dir: Path,
    recorder: Recorder,
    args: argparse.Namespace,
) -> dict[str, Any]:
    from ecom_crawler.web.app import create_app
    from fastapi.testclient import TestClient

    products = int(spec["products"])
    task_count = int(spec["tasks"])
    assert task_count in {1, 2}
    fixture_requests: list[str] = []
    with tempfile.TemporaryDirectory(prefix="p0-baseline-") as temporary, fixture_server(
        products=products, requests=fixture_requests
    ) as base:
        root = Path(temporary)
        rules_dir = root / "rules"
        rules_dir.mkdir()
        rule = rules_dir / "rule.yaml"
        rule.write_text(RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8")
        db_path = root / "tasks.db"
        out_root = root / "tasks"
        app = create_app(
            db_path,
            out_root,
            rules_dir,
            manage_worker=True,
            max_tasks=task_count,
            per_domain_rps=args.per_domain_rps,
        )
        observations: list[TaskObservation] = []
        task_ids: list[str] = []
        per_task_fixture_requests: list[list[str]] = []
        with TestClient(app, headers=CLIENT_HEADERS) as client:
            # Create DRAFT tasks first so the measurement start timestamp can
            # be taken from the real start endpoint transition.
            for index in range(task_count):
                body = {
                    "request_id": f"{scenario}-{round_index}-{index}-{time.time_ns()}",
                    "rule_id": "fixture-local",
                    "rule_version": "2026.11.21-1",
                    "task_type": "product",
                    "limits": {
                        "max_urls": 100,
                        "max_products": products,
                        "max_seconds": args.max_seconds,
                        "max_attempts": args.max_attempts,
                    },
                }
                response = client.post("/api/tasks", json=body)
                if response.status_code != 201:
                    raise RuntimeError(
                        f"create task failed: {response.status_code} {response.text}"
                    )
                task_id = response.json()["task"]["task_id"]
                task_ids.append(task_id)
                obs = TaskObservation(
                    task_id=task_id,
                    expected_products=products,
                    root_dir=out_root / task_id,
                )
                observations.append(obs)
                recorder.register(obs)
                per_task_fixture_requests.append([])
            try:
                start_responses = []
                for task_id in task_ids:
                    response = client.post(f"/api/tasks/{task_id}/start")
                    if response.status_code != 202:
                        raise RuntimeError(
                            f"start task failed: {response.status_code} {response.text}"
                        )
                    start_responses.append(response.json().get("state"))
                for obs in observations:
                    if not obs.finished_event.wait(timeout=args.wait_timeout):
                        raise RuntimeError(
                            f"task {obs.task_id} did not finish within {args.wait_timeout}s"
                        )
                export_results: list[dict[str, Any]] = []
                for obs in observations:
                    export_start = ns_now()
                    response = client.get(f"/api/tasks/{obs.task_id}/export")
                    export_end = ns_now()
                    if response.status_code != 200:
                        export_results.append(
                            {
                                "status": response.status_code,
                                "latency_ms": duration_ms(export_start, export_end),
                                "bytes": len(response.content),
                            }
                        )
                        obs.export_ready_ns = export_end
                        continue
                    obs.export_ready_ns = export_end
                    export_results.append(
                        {
                            "status": response.status_code,
                            "latency_ms": duration_ms(export_start, export_end),
                            "bytes": len(response.content),
                            "content": response.content,
                        }
                    )
                enqueues = [o.enqueue_ns for o in observations if o.enqueue_ns is not None]
                exports = [
                    o.export_ready_ns
                    for o in observations
                    if o.export_ready_ns is not None
                ]
                scenario_wall_ms = (
                    round((max(exports) - min(enqueues)) / 1e6, 3)
                    if len(enqueues) == task_count and len(exports) == task_count
                    else None
                )
                enqueue_spread_ms = (
                    round((max(enqueues) - min(enqueues)) / 1e6, 3)
                    if len(enqueues) == task_count
                    else None
                )
            finally:
                for obs in observations:
                    recorder.unregister(obs.task_id)
            # Flush fixture requests after all tasks have finished; each task
            # must have requested its own complete single-fetch URL set.  The
            # shared server list can only split requests by order for the
            # single-task case; per-task validation uses requests.ndjson.
            total_fixture_requests = list(fixture_requests)
            task_metrics: list[dict[str, Any]] = []
            for index, obs in enumerate(observations):
                task_dir = out_root / obs.task_id
                export_payload = export_results[index]
                zip_content = export_payload.pop("content", None)
                requests_log = [
                    json.loads(line)
                    for line in (task_dir / "requests.ndjson").read_text(
                        encoding="utf-8"
                    ).splitlines()
                    if line.strip()
                ]
                # For fixture-level checks on a single task we can use the
                # shared list; for two tasks each task's own request log is
                # verified by count and path set via the per-task summary.
                if task_count == 1:
                    validation = validate_web_result(
                        client,
                        obs.task_id,
                        task_dir=task_dir,
                        products=products,
                        requests_logged=total_fixture_requests,
                        export_zip=zip_content,
                    )
                else:
                    validation = validate_web_result(
                        client,
                        obs.task_id,
                        task_dir=task_dir,
                        products=products,
                        requests_logged=[
                            urlsplit(str(row.get("url") or "")).path
                            for row in requests_log
                        ],
                        export_zip=zip_content,
                    )
                    validation["fixture_total_requests"] = len(total_fixture_requests)
                validation["export_request"] = export_payload
                validation["task_requests_from_log"] = len(requests_log)
                metrics = summarize_observation(
                    obs,
                    requests_path=task_dir / "requests.ndjson",
                    artifact_root=task_dir,
                    export_dir=None,
                    db_path=db_path,
                )
                metrics["validation"] = validation
                metrics["scenario"] = scenario
                metrics["round"] = round_index
                metrics["task_index"] = index
                task_metrics.append(metrics)
                task_evidence = evidence_run_dir / (
                    f"task-{index + 1}" if task_count > 1 else "task"
                )
                copy_evidence(task_evidence, task_dir)
            combined_fixture = dict(Counter(total_fixture_requests))
            scenario_metrics = {
                "scenario": scenario,
                "round": round_index,
                "tasks": task_metrics,
                "scenario_wall_ms": scenario_wall_ms,
                "enqueue_spread_ms": enqueue_spread_ms,
                "worker_stats": dict(recorder.worker_stats),
                "fixture": {
                    "requests": len(total_fixture_requests),
                    "unique_paths": len(set(total_fixture_requests)),
                    "path_counts": combined_fixture,
                },
                "start_states": start_responses,
            }
            (evidence_run_dir / "metrics.json").write_text(
                json.dumps(scenario_metrics, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            return scenario_metrics


def aggregate_rounds(rounds: list[dict[str, Any]]) -> dict[str, Any]:
    """Median/min/max for selected numeric brief keys across rounds."""

    def flat_round(record: dict[str, Any]) -> dict[str, Any]:
        if "tasks" in record:
            tasks = record["tasks"]
            out: dict[str, Any] = {
                "task_count": len(tasks),
                "scenario_wall_ms": record.get("scenario_wall_ms"),
                "enqueue_spread_ms": record.get("enqueue_spread_ms"),
            }
            if len(tasks) == 1:
                for key in BRIEF_KEYS:
                    value = tasks[0]["milestones"].get(key)
                    if isinstance(value, (int, float)):
                        out[key] = value
                return out
            # Parallel scenarios: keep per-task detail in the round records,
            # and aggregate additive totals plus the shared wall interval here.
            for key in (
                "requests_total",
                "retries_total",
                "limiter_wait_sum_ms",
                "fetch_get_sum_ms",
                "network_ms",
                "db_total_ms",
                "db_connections_total",
                "db_sql_total",
                "mark_item_ms",
                "finish_item_ms",
                "process_item_ms",
                "finalize_ms",
                "counts_ms",
                "file_writes_total",
                "file_bytes_total",
                "file_write_time_ms",
            ):
                values = [
                    t["milestones"].get(key)
                    for t in tasks
                    if isinstance(t["milestones"].get(key), (int, float))
                ]
                if values:
                    out[key] = sum(values)
            for key in ("claim_wait_ms", "first_product_commit_ms", "all_products_commit_ms"):
                values = [
                    t["milestones"].get(key)
                    for t in tasks
                    if isinstance(t["milestones"].get(key), (int, float))
                ]
                if values:
                    out[key] = max(values)
            return out
        return {
            key: record.get("milestones", {}).get(key)
            for key in BRIEF_KEYS
            if key in record.get("milestones", {})
        }

    flats = [flat_round(record) for record in rounds]
    keys = sorted({key for flat in flats for key in flat})
    aggregated: dict[str, Any] = {}
    for key in keys:
        values = [flat[key] for flat in flats if isinstance(flat.get(key), (int, float))]
        if not values:
            continue
        aggregated[key] = {
            "median": round(median(values), 3),
            "min": round(min(values), 3),
            "max": round(max(values), 3),
            "values": [round(v, 3) for v in values],
        }
    return aggregated


def git_head() -> str | None:
    try:
        import subprocess

        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if completed.returncode == 0:
            return completed.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Measure P0 crawl execution and persistence baseline on local fixtures.",
        allow_abbrev=False,
    )
    parser.add_argument(
        "--evidence-dir",
        type=Path,
        required=True,
        help="External evidence directory (must be outside the repository).",
    )
    parser.add_argument(
        "--run-label",
        default=datetime.now(UTC).strftime("%Y%m%d-%H%M%S"),
        help="Subdirectory name under <evidence-dir>/runs/.",
    )
    parser.add_argument(
        "--scenarios",
        default="all",
        help=f"Comma-separated scenarios or 'all' ({','.join(DEFAULT_SCENARIOS)}).",
    )
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--max-seconds", type=int, default=30)
    parser.add_argument("--max-attempts", type=int, default=1)
    parser.add_argument("--per-domain-rps", type=float, default=50.0)
    parser.add_argument("--wait-timeout", type=float, default=90.0)
    args = parser.parse_args(argv)
    evidence_dir = args.evidence_dir.resolve()
    if evidence_dir.is_relative_to(REPO_ROOT.resolve()):
        parser.error("--evidence-dir must be outside the repository")
    if args.scenarios == "all":
        scenarios = list(DEFAULT_SCENARIOS)
    else:
        scenarios = [item.strip() for item in args.scenarios.split(",") if item.strip()]
        unknown = [item for item in scenarios if item not in SCENARIO_SPECS]
        if unknown:
            parser.error(f"unknown scenarios: {', '.join(unknown)}")
    if args.rounds < 1:
        parser.error("--rounds must be >= 1")

    os.environ.pop("ECOM_FETCH_PROXY", None)
    session_dir = evidence_dir / "runs" / args.run_label
    session_dir.mkdir(parents=True, exist_ok=True)
    recorder = Recorder()
    all_results: dict[str, list[dict[str, Any]]] = {name: [] for name in scenarios}
    with recorder.install():
        for round_index in range(1, args.rounds + 1):
            for scenario in scenarios:
                spec = SCENARIO_SPECS[scenario]
                if round_index > int(spec.get("max_rounds", args.rounds)):
                    continue
                round_dir = session_dir / scenario / f"round-{round_index}"
                round_dir.mkdir(parents=True, exist_ok=True)
                recorder.reset_scenario()
                started = time.time()
                if spec["kind"] == "cli":
                    metrics = run_cli_scenario(
                        scenario,
                        spec,
                        round_index=round_index,
                        evidence_run_dir=round_dir,
                        recorder=recorder,
                        args=args,
                    )
                elif spec["kind"] == "pause":
                    metrics = run_pause_scenario(
                        scenario,
                        spec,
                        round_index=round_index,
                        evidence_run_dir=round_dir,
                        recorder=recorder,
                        args=args,
                    )
                else:
                    metrics = run_web_scenario(
                        scenario,
                        spec,
                        round_index=round_index,
                        evidence_run_dir=round_dir,
                        recorder=recorder,
                        args=args,
                    )
                elapsed = time.time() - started
                if spec["kind"] == "cli":
                    ok = metrics.get("validation", {}).get("ok", False)
                    print(
                        f"[round {round_index}] {scenario}: ok={ok} "
                        f"claim={metrics['milestones'].get('claim_wait_ms')}ms "
                        f"all={metrics['milestones'].get('all_products_commit_ms')}ms "
                        f"export={metrics['milestones'].get('export_ready_ms')}ms "
                        f"wall={elapsed:.2f}s",
                        flush=True,
                    )
                elif spec["kind"] == "pause":
                    ok = metrics.get("validation", {}).get("ok", False)
                    print(
                        f"[round {round_index}] {scenario}: ok={ok} "
                        f"paused={metrics['milestones'].get('paused_ms')}ms "
                        f"progress={metrics['milestones'].get('write_progress_ms')}ms/"
                        f"{metrics['milestones'].get('progress_bytes')}B "
                        f"all={metrics['milestones'].get('all_products_commit_ms')}ms "
                        f"wall={elapsed:.2f}s",
                        flush=True,
                    )
                else:
                    oks = [t.get("validation", {}).get("ok", False) for t in metrics["tasks"]]
                    print(
                        f"[round {round_index}] {scenario}: ok={all(oks)} "
                        f"tasks={len(metrics['tasks'])} wall={elapsed:.2f}s",
                        flush=True,
                    )
                all_results[scenario].append(metrics)

    summary: dict[str, Any] = {
        "meta": {
            "recorded_at": datetime.now(UTC).isoformat(),
            "source_commit": git_head(),
            "python": platform.python_version(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
            "sqlite": sqlite3.sqlite_version,
            "script_sha256": hashlib.sha256(
                Path(__file__).resolve().read_bytes()
            ).hexdigest(),
            "rule_template_sha256": hashlib.sha256(
                RULE_TEMPLATE.encode("utf-8")
            ).hexdigest(),
            "arguments": {
                "scenarios": scenarios,
                "rounds": args.rounds,
                "max_seconds": args.max_seconds,
                "max_attempts": args.max_attempts,
                "wait_timeout": args.wait_timeout,
                "per_domain_rps_requested": args.per_domain_rps,
                "effective_per_domain_rps_note": "DomainLimiter clamps to 10 rps (RATE_LIMIT_MAX_RPS=10)",
            },
        },
        "scenarios": {},
    }
    for scenario, records in all_results.items():
        if not records:
            continue
        briefs = []
        for record in records:
            if "tasks" in record:
                briefs.append(
                    {
                        "round": record["round"],
                        "ok": all(t["validation"]["ok"] for t in record["tasks"]),
                        "scenario_wall_ms": record.get("scenario_wall_ms"),
                        "enqueue_spread_ms": record.get("enqueue_spread_ms"),
                        "worker_stats": record.get("worker_stats"),
                        "tasks": [
                            {
                                "task_id": t["task_id"],
                                "validation_ok": t["validation"]["ok"],
                                **{
                                    key: t["milestones"].get(key)
                                    for key in (
                                        "claim_wait_ms",
                                        "first_product_commit_ms",
                                        "all_products_commit_ms",
                                        "finished_ms",
                                        "export_ready_ms",
                                        "export_tail_ms",
                                        "requests_total",
                                        "retries_total",
                                        "limiter_wait_sum_ms",
                                        "fetch_get_sum_ms",
                                        "network_ms",
                                        "db_total_ms",
                                        "db_connections_total",
                                        "db_sql_total",
                                        "db_connections_per_item",
                                        "db_sql_per_item",
                                        "db_sql_select_per_item",
                                        "db_sql_write_per_item",
                                        "mark_item_ms",
                                        "finish_item_ms",
                                        "finalize_ms",
                                        "counts_ms",
                                        "file_writes_total",
                                        "file_bytes_total",
                                        "file_write_time_ms",
                                    )
                                },
                                "export_request": t["validation"].get("export_request"),
                                "validation_errors": t["validation"].get("errors", []),
                                "task_csv_rows": t["validation"].get("task_csv_rows"),
                                "fixture_requests": t["validation"].get("fixture_requests"),
                                "zip_products_rows": (
                                    t["validation"].get("export_zip") or {}
                                ).get("products_csv_rows"),
                            }
                            for t in record["tasks"]
                        ],
                        "fixture": record["fixture"],
                    }
                )
            else:
                briefs.append(
                    {
                        "round": record["round"],
                        "ok": record["validation"]["ok"],
                        "validation": record["validation"],
                        "milestones": {
                            key: record["milestones"].get(key)
                            for key in (
                                "claim_wait_ms",
                                "first_product_commit_ms",
                                "all_products_commit_ms",
                                "finished_ms",
                                "export_ready_ms",
                                "export_tail_ms",
                                "requests_total",
                                "retries_total",
                                "limiter_wait_sum_ms",
                                "fetch_get_sum_ms",
                                "network_ms",
                                "db_total_ms",
                                "db_connections_total",
                                "db_sql_total",
                                "db_connections_per_item",
                                "db_sql_per_item",
                                "db_sql_select_per_item",
                                "db_sql_write_per_item",
                                "mark_item_ms",
                                "finish_item_ms",
                                "process_item_ms",
                                "finalize_ms",
                                "counts_ms",
                                "extract_ms",
                                "validate_ms",
                                "record_ms",
                                "convert_ms",
                                "export_run_ms",
                                "file_writes_total",
                                "file_bytes_total",
                                "file_write_time_ms",
                                "write_progress_ms",
                                "progress_bytes",
                                "paused_ms",
                            )
                        },
                        "paused_done_products": record.get("paused_done_products"),
                    }
                )
        summary["scenarios"][scenario] = {
            "aggregate": aggregate_rounds(records),
            "rounds": briefs,
        }
    summary_path = session_dir / "summary.json"
    summary_path.write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"summary: {summary_path}", flush=True)
    failed = [
        scenario
        for scenario, records in all_results.items()
        if any(
            not all(t["validation"]["ok"] for t in record["tasks"])
            if "tasks" in record
            else not record["validation"]["ok"]
            for record in records
        )
    ]
    if failed:
        print(f"validation failed: {', '.join(failed)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
