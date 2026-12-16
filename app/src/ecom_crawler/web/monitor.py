"""Monitor endpoints: process/workload snapshot, storage scan and orphan cleanup.

The screen answers "how much does this service use and where does it go".  All
logic lives here behind ``MonitorService`` so ``web/app.py`` only wires the
dependencies and registers routes.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from ..runtime.process_metrics import ProcessTreeSampler
from ..runtime.resources import (
    OrphanProfileCandidate,
    find_orphan_profiles,
    orphan_profile_size,
    pid_alive,
    remove_path,
)
from ..runtime.storage_scan import StorageScanService
from ..runtime.store import ACTIVE_BUILD_STATES, TaskStore
from ..runtime.system_metrics import SystemMetricsSampler

logger = logging.getLogger(__name__)

ACTIVE_TASK_STATES = ("RUNNING", "PAUSING", "CANCELLING")
ORPHAN_PROFILE_DIRNAMES = ("adapter-browser-profile", "stealth-profile")
ORPHAN_MIN_AGE_SECONDS = 24 * 60 * 60
PROCESS_GROUP_ORDER = {"self": 0, "browser": 1, "opencode": 2, "other": 3}
OUTSIDE_GROUP_ORDER = 3


class OrphanProfileTarget(BaseModel):
    task_id: str
    dirname: str


class OrphanProfileCleanupRequest(BaseModel):
    confirm: bool = False
    # None means every current candidate; a list restricts cleanup to the
    # selected subset (each target is re-validated against fresh candidates).
    targets: list[OrphanProfileTarget] | None = None


def _api_error(code: str, message: str, status_code: int) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message, "details": {}},
    )


def format_bytes(value: int) -> str:
    size = float(value)
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if size < 1024 or unit == "TiB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} TiB"


def _iso_from_ts(value: float) -> str:
    return (
        datetime.fromtimestamp(float(value), UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _work_summary(
    task_counts: dict[str, int], build_counts: dict[str, int]
) -> dict[str, Any]:
    return {
        "tasks_total": sum(task_counts.values()),
        "tasks_active": sum(task_counts.get(state, 0) for state in ACTIVE_TASK_STATES),
        "tasks_queued": task_counts.get("QUEUED", 0),
        "tasks_paused": task_counts.get("PAUSED", 0),
        "tasks_by_state": dict(sorted(task_counts.items())),
        "builds_active": sum(
            count for state, count in build_counts.items() if state != "QUEUED"
        ),
        "builds_queued": build_counts.get("QUEUED", 0),
    }


def load_work_summary(store: TaskStore) -> dict[str, Any]:
    """Aggregated task/build counts shared by ``/api/system`` and the monitor."""
    return _work_summary(
        store.task_state_counts(),
        store.build_state_counts(states=ACTIVE_BUILD_STATES),
    )


def build_monitor_hints(
    *,
    resources: dict[str, Any],
    storage: dict[str, Any],
    stale_leases: int,
    stale_registrations: list[dict[str, Any]],
    outside_tree: list[dict[str, Any]],
    unregistered_browser: int,
    trash_bytes: int,
    trash_quota_bytes: int,
) -> list[dict[str, Any]]:
    hints: list[dict[str, Any]] = []
    disk_total = int(storage.get("disk_total_bytes") or 0)
    if disk_total > 0:
        disk_free = int(storage.get("disk_free_bytes") or 0)
        free_percent = disk_free / disk_total * 100
        if free_percent < 5:
            hints.append(
                {
                    "key": "disk_low",
                    "level": "danger",
                    "message": f"磁盘剩余不足 5%（剩余 {format_bytes(disk_free)}），采集与构建可能写入失败。",
                    "target": "/settings/runtime",
                }
            )
        elif free_percent < 10:
            hints.append(
                {
                    "key": "disk_low",
                    "level": "warning",
                    "message": f"磁盘剩余低于 10%（剩余 {format_bytes(disk_free)}）。",
                    "target": "/settings/runtime",
                }
            )
    memory_percent = resources.get("memory_percent")
    if (
        resources.get("available")
        and isinstance(memory_percent, (int, float))
        and memory_percent >= 90
    ):
        hints.append(
            {
                "key": "memory_high",
                "level": "danger",
                "message": f"主机内存使用率 {memory_percent:.0f}%，已达危险阈值。",
                "target": "/settings/runtime",
            }
        )
    if stale_leases > 0:
        hints.append(
            {
                "key": "stale_leases",
                "level": "warning",
                "message": f"{stale_leases} 个运行中任务租约已过期，等待 worker 接管或结清。",
                "target": "/workbench",
            }
        )
    if stale_registrations:
        hints.append(
            {
                "key": "stale_registrations",
                "level": "warning",
                "message": f"{len(stale_registrations)} 条进程登记指向已不存在的进程，任务结清后会自动回收。",
                "target": "/tasks",
            }
        )
    if outside_tree:
        hints.append(
            {
                "key": "outside_tree_registrations",
                "level": "info",
                "message": f"{len(outside_tree)} 条登记进程存活但不在服务进程树内（可能已脱离子树）。",
                "target": "/tasks",
            }
        )
    if unregistered_browser > 0:
        hints.append(
            {
                "key": "unregistered_browser",
                "level": "info",
                "message": f"{unregistered_browser} 个浏览器进程未登记（构建探针等未登记来源也属此类）。",
                "target": "/builds",
            }
        )
    if trash_quota_bytes > 0 and trash_bytes > trash_quota_bytes:
        hints.append(
            {
                "key": "trash_quota",
                "level": "warning",
                "message": "回收站占用已超过配额上限。",
                "target": "/settings/trash",
            }
        )
    return hints


def _orphan_item(
    candidate: OrphanProfileCandidate,
    *,
    size: int,
    files: int,
    truncated: bool,
) -> dict[str, Any]:
    return {
        "task_id": candidate["task_id"],
        "dirname": candidate["dirname"],
        "path": f"{candidate['task_id']}/{candidate['dirname']}",
        "bytes": size,
        "files": files,
        "truncated": truncated,
        "modified_at": _iso_from_ts(candidate["modified_at"]),
    }


class MonitorService:
    """Assemble monitor payloads and perform the two safe write actions."""

    def __init__(
        self,
        *,
        store: TaskStore,
        out_root: Path,
        system_metrics: SystemMetricsSampler,
        process_sampler: ProcessTreeSampler,
        storage_scan_service: StorageScanService,
        storage_payload: Callable[[], dict[str, Any]],
        trash_settings: Callable[[], dict[str, int]],
        browser_slots_max: int | None,
        collection_slots: Callable[[], dict[str, Any]] | None,
        build_slots: Callable[[], dict[str, Any]] | None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._store = store
        self._out_root = Path(out_root)
        self._system_metrics = system_metrics
        self._process_sampler = process_sampler
        self._storage_scan_service = storage_scan_service
        self._storage_payload = storage_payload
        self._trash_settings = trash_settings
        self._browser_slots_max = browser_slots_max
        self._collection_slots = collection_slots
        self._build_slots = build_slots
        self._clock = clock

    def payload(self) -> dict[str, Any]:
        resources = self._system_metrics.latest()
        if not isinstance(resources, dict):
            resources = {}
        processes = resources.get("processes")
        registry_rows = self._store.list_resources()
        by_kind = Counter(str(row["kind"]) for row in registry_rows)
        registered_pids = {
            int(row["pid"])
            for row in registry_rows
            if row.get("kind") == "process" and row.get("pid") is not None
        }
        descendant_pids: set[int] | None = None
        browser_pids: list[int] = []
        if isinstance(processes, dict) and processes.get("available"):
            descendant_pids = set()
            self_info = processes.get("self") or {}
            if self_info.get("pid") is not None:
                descendant_pids.add(int(self_info["pid"]))
            for group in processes.get("groups") or []:
                for pid in group.get("pids") or []:
                    descendant_pids.add(int(pid))
                if group.get("key") == "browser":
                    browser_pids = [int(pid) for pid in group.get("pids") or []]
        stale_registrations: list[dict[str, Any]] = []
        outside_tree: list[dict[str, Any]] = []
        for row in registry_rows:
            if row.get("kind") != "process" or row.get("pid") is None:
                continue
            pid = int(row["pid"])
            entry = {
                "task_id": row["task_id"],
                "resource_id": row["resource_id"],
                "kind": row["kind"],
                "pid": pid,
            }
            if not pid_alive(pid):
                stale_registrations.append(entry)
            elif descendant_pids is not None and pid not in descendant_pids:
                outside_tree.append(entry)
        unregistered_browser = (
            sum(1 for pid in browser_pids if pid not in registered_pids)
            if descendant_pids is not None
            else 0
        )
        pid_to_task = {
            int(row["pid"]): str(row["task_id"])
            for row in registry_rows
            if row.get("kind") == "process" and row.get("pid") is not None
        }
        detail_rows: list[dict[str, Any]] = []
        if isinstance(processes, dict) and processes.get("available"):
            for item in processes.get("detail") or []:
                pid = int(item["pid"])
                detail_rows.append(
                    {
                        "pid": pid,
                        "group": str(item.get("group") or "other"),
                        "rss_bytes": item.get("rss_bytes"),
                        "cpu_percent": item.get("cpu_percent"),
                        "task_id": pid_to_task.get(pid),
                        "registered": pid in pid_to_task,
                        "in_tree": True,
                    }
                )
            outside_pids = [int(entry["pid"]) for entry in outside_tree]
            if outside_pids:
                for item in self._process_sampler.describe_pids(outside_pids):
                    pid = int(item["pid"])
                    detail_rows.append(
                        {
                            "pid": pid,
                            "group": str(item.get("group") or "other"),
                            "rss_bytes": item.get("rss_bytes"),
                            "cpu_percent": item.get("cpu_percent"),
                            "task_id": pid_to_task.get(pid),
                            "registered": True,
                            "in_tree": False,
                        }
                    )
        detail_rows.sort(
            key=lambda row: (
                PROCESS_GROUP_ORDER.get(str(row["group"]), OUTSIDE_GROUP_ORDER),
                int(row["pid"]),
            )
        )
        process_detail = {
            "available": isinstance(processes, dict)
            and bool(processes.get("available")),
            "sampled_at": (
                processes.get("sampled_at") if isinstance(processes, dict) else None
            ),
            "rows": detail_rows,
        }
        now = self._clock()
        task_counts = self._store.task_state_counts()
        build_counts = self._store.build_state_counts(states=ACTIVE_BUILD_STATES)
        work = _work_summary(task_counts, build_counts)
        work.update(
            {
                "browser_slots_used": int(by_kind.get("browser_slot", 0)),
                "browser_slots_max": self._browser_slots_max,
                "stale_leases": self._store.count_stale_leases(now),
                "collection_slots": (
                    self._collection_slots() if self._collection_slots else None
                ),
                "build_slots": self._build_slots() if self._build_slots else None,
            }
        )
        storage = self._storage_payload()
        trash = self._store.trash_summary()
        trash_quota = int(self._trash_settings().get("quota_bytes") or 0)
        return {
            "status": "ok",
            "generated_at": _iso_from_ts(now),
            "processes": processes,
            "process_detail": process_detail,
            "registry": {
                "total": len(registry_rows),
                "by_kind": dict(sorted(by_kind.items())),
                "stale_registrations": stale_registrations,
                "outside_tree_registrations": outside_tree,
                "unregistered_browser_count": unregistered_browser,
            },
            "work": work,
            "hints": build_monitor_hints(
                resources=resources,
                storage=storage,
                stale_leases=int(work["stale_leases"]),
                stale_registrations=stale_registrations,
                outside_tree=outside_tree,
                unregistered_browser=unregistered_browser,
                trash_bytes=int(trash.get("bytes") or 0),
                trash_quota_bytes=trash_quota,
            ),
        }

    def storage_snapshot(self) -> dict[str, Any]:
        return self._storage_scan_service.snapshot()

    def start_storage_scan(self) -> dict[str, Any]:
        return self._storage_scan_service.start()

    def orphan_preview(self) -> dict[str, Any]:
        candidates, report = find_orphan_profiles(
            self._store,
            self._out_root,
            dirnames=ORPHAN_PROFILE_DIRNAMES,
            min_age_seconds=ORPHAN_MIN_AGE_SECONDS,
        )
        items: list[dict[str, Any]] = []
        total_bytes = 0
        for candidate in candidates:
            size, files, truncated = orphan_profile_size(candidate["path"])
            total_bytes += size
            items.append(
                _orphan_item(
                    candidate,
                    size=size,
                    files=files,
                    truncated=truncated,
                )
            )
        items.sort(key=lambda item: (-int(item["bytes"]), item["path"]))
        return {
            "candidates": items,
            "total_bytes": total_bytes,
            "scanned": report["scanned"],
            "kept": report["kept"],
            "min_age_seconds": ORPHAN_MIN_AGE_SECONDS,
        }

    def cleanup_orphans(
        self, targets: list[tuple[str, str]] | None
    ) -> dict[str, Any]:
        candidates, _report = find_orphan_profiles(
            self._store,
            self._out_root,
            dirnames=ORPHAN_PROFILE_DIRNAMES,
            min_age_seconds=ORPHAN_MIN_AGE_SECONDS,
        )
        skipped: list[dict[str, Any]] = []
        if targets is not None:
            requested = set(targets)
            candidates = [
                candidate
                for candidate in candidates
                if (candidate["task_id"], candidate["dirname"]) in requested
            ]
            matched = {
                (candidate["task_id"], candidate["dirname"])
                for candidate in candidates
            }
            skipped = [
                {
                    "task_id": task_id,
                    "dirname": dirname,
                    "path": f"{task_id}/{dirname}",
                }
                for task_id, dirname in sorted(requested - matched)
            ]
        request_id = f"orphan-profile-cleanup-{uuid.uuid4().hex[:12]}"
        self._store.start_data_cleanup(
            request_id=request_id,
            target_type="orphan_profile",
            target_id="monitor",
            level="orphan-profile",
            task_ids=[candidate["task_id"] for candidate in candidates],
            feedback_ids=[],
            summary={
                "dirnames": list(ORPHAN_PROFILE_DIRNAMES),
                "candidates": len(candidates),
                "requested_targets": len(targets) if targets is not None else None,
                "skipped": len(skipped),
            },
            disposition="delete",
        )
        removed: list[dict[str, Any]] = []
        failed: list[dict[str, Any]] = []
        bytes_freed = 0
        files_removed = 0
        residual_paths: list[str] = []
        for candidate in candidates:
            size, files, truncated = orphan_profile_size(candidate["path"])
            entry = _orphan_item(
                candidate,
                size=size,
                files=files,
                truncated=truncated,
            )
            if remove_path(candidate["path"]):
                removed.append(entry)
                bytes_freed += size
                files_removed += files
            else:
                failed.append(entry)
                residual_paths.append(str(candidate["path"]))
        status = "DONE" if not failed else ("PARTIAL" if removed else "FAILED")
        self._store.finish_data_cleanup(
            request_id,
            status=status,
            bytes=bytes_freed,
            files=files_removed,
            residual_paths=residual_paths,
            error=";".join(f"{item['path']}: remove failed" for item in failed)
            or None,
        )
        logger.info(
            "orphan profile cleanup removed=%s failed=%s bytes=%s",
            len(removed),
            len(failed),
            bytes_freed,
        )
        return {
            "removed": removed,
            "failed": failed,
            "skipped": skipped,
            "bytes_freed": bytes_freed,
            "files_removed": files_removed,
            "request_id": request_id,
        }


def register_monitor_routes(app: FastAPI, monitor: MonitorService) -> None:
    @app.get("/api/system/monitor")
    def system_monitor() -> dict[str, Any]:
        return monitor.payload()

    @app.get("/api/system/monitor/storage")
    def system_monitor_storage() -> dict[str, Any]:
        return monitor.storage_snapshot()

    @app.post("/api/system/monitor/storage-scan")
    def system_monitor_storage_scan() -> Any:
        payload = monitor.start_storage_scan()
        return JSONResponse(status_code=202, content=payload)

    @app.get("/api/system/monitor/orphan-profiles")
    def system_monitor_orphan_profiles() -> dict[str, Any]:
        return monitor.orphan_preview()

    @app.post("/api/system/monitor/orphan-profiles/cleanup")
    def system_monitor_orphan_profiles_cleanup(
        payload: OrphanProfileCleanupRequest,
    ) -> dict[str, Any]:
        if not payload.confirm:
            raise _api_error(
                "CONFIRM_REQUIRED",
                "清理孤儿浏览器 profile 需要显式确认",
                400,
            )
        if payload.targets is not None and not payload.targets:
            raise _api_error(
                "TARGETS_REQUIRED",
                "按所选清理时至少选择一个目录",
                400,
            )
        targets = (
            [(item.task_id, item.dirname) for item in payload.targets]
            if payload.targets is not None
            else None
        )
        return monitor.cleanup_orphans(targets)
