"""On-demand storage composition scan for the monitor page.

The scan walks application-owned roots once, in a background thread, and
caches the result in memory. It never follows symlinks, caps the number of
files visited, and marks truncated results instead of pretending to be exact:
the goal is composition analysis (which category/dir dominates), not billing.
"""

from __future__ import annotations

import heapq
import logging
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_MAX_FILES = 200_000
TOP_LIMIT = 20

# Top-level children of out_root that are not run directories.
RESERVED_OUT_ROOT_DIRS = {
    "builds": "builds",
    "_trash": "trash",
    "archive": "archive",
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _iso_from_ts(value: float) -> str:
    return datetime.fromtimestamp(value, UTC).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def sqlite_usage(db_path: Path) -> tuple[int, int]:
    """Return (bytes, files) for the database and its WAL/SHM sidecars."""
    total = 0
    files = 0
    for path in (db_path, Path(f"{db_path}-wal"), Path(f"{db_path}-shm")):
        try:
            if path.is_file() and not path.is_symlink():
                total += path.stat().st_size
                files += 1
        except OSError:
            # SQLite removes sidecars when the last connection closes, so a
            # file listed a moment ago may already be gone.
            continue
    return total, files


def sqlite_bytes(db_path: Path) -> int:
    return sqlite_usage(db_path)[0]


class _ScanBudget:
    def __init__(self, max_files: int) -> None:
        self.max_files = max(1, int(max_files))
        self.files = 0
        self.failed = 0
        self.truncated = False

    def visit_file(self) -> bool:
        """Return False when the scan must stop (budget exhausted)."""
        if self.files >= self.max_files:
            self.truncated = True
            return False
        self.files += 1
        return True


def _note_top_file(
    heap: list[tuple[int, str, float]], display: str, size: int, mtime: float
) -> None:
    item = (size, display, mtime)
    if len(heap) < TOP_LIMIT:
        heapq.heappush(heap, item)
    elif heap and size > heap[0][0]:
        heapq.heapreplace(heap, item)


def _walk_into(
    root: Path,
    *,
    budget: _ScanBudget,
    bucket: dict[str, int] | None = None,
    top_entry: dict[str, Any] | None = None,
    display_prefix: str = "",
    file_heap: list[tuple[int, str, float]] | None = None,
) -> None:
    """Accumulate bytes/files under root without following symlinks."""
    stack: list[tuple[Path, str]] = [(root, display_prefix)]
    while stack:
        if budget.truncated:
            return
        current, prefix = stack.pop()
        try:
            entries = list(current.iterdir())
        except OSError:
            budget.failed += 1
            continue
        for entry in entries:
            if budget.truncated:
                return
            display = f"{prefix}{entry.name}"
            try:
                if entry.is_symlink():
                    # Counted as visited but never followed or sized.
                    if not budget.visit_file():
                        return
                    continue
                if entry.is_dir():
                    stack.append((entry, f"{display}/"))
                    continue
                if not budget.visit_file():
                    return
                stat = entry.stat()
                size = int(stat.st_size)
                mtime = float(stat.st_mtime)
            except OSError:
                budget.failed += 1
                continue
            if bucket is not None:
                bucket["bytes"] += size
                bucket["files"] += 1
            if top_entry is not None:
                top_entry["bytes"] += size
                top_entry["files"] += 1
                top_entry["updated_ts"] = max(top_entry["updated_ts"], mtime)
            if file_heap is not None:
                _note_top_file(file_heap, display, size, mtime)


def _new_bucket() -> dict[str, int]:
    return {"bytes": 0, "files": 0}


def _new_top_entry(kind: str, name: str, display: str) -> dict[str, Any]:
    return {
        "kind": kind,
        "name": name,
        "path": display,
        "bytes": 0,
        "files": 0,
        "updated_ts": 0.0,
    }


def scan_storage(
    *,
    db_path: Path,
    out_root: Path,
    rules_dir: Path | None,
    log_dir: Path | None,
    max_files: int = DEFAULT_MAX_FILES,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, Any]:
    """Scan all application-owned roots and return the composition payload."""
    started = clock()
    budget = _ScanBudget(max_files)
    categories: dict[str, dict[str, Any]] = {
        "database": {"key": "database", "label": "账本数据库", **_new_bucket()},
        "runs": {"key": "runs", "label": "运行结果", **_new_bucket()},
        "builds": {"key": "builds", "label": "构建工作区", **_new_bucket()},
        "archive": {"key": "archive", "label": "页面归档", **_new_bucket()},
        "trash": {"key": "trash", "label": "回收站", **_new_bucket()},
        "logs": {"key": "logs", "label": "日志", **_new_bucket()},
        "rules": {"key": "rules", "label": "规则", **_new_bucket()},
        "other": {"key": "other", "label": "输出根其他", **_new_bucket()},
    }
    db_path = Path(db_path)
    db_bytes, db_files = sqlite_usage(db_path)
    categories["database"]["bytes"] = db_bytes
    categories["database"]["files"] = db_files

    top_dirs: list[dict[str, Any]] = []
    file_heap: list[tuple[int, str, float]] = []
    if db_bytes:
        _note_top_file(file_heap, db_path.name, db_bytes, 0.0)

    def scan_build_children(builds_root: Path) -> None:
        try:
            children = list(builds_root.iterdir())
        except OSError:
            budget.failed += 1
            return
        for child in sorted(children, key=lambda item: item.name):
            if budget.truncated:
                return
            display = f"builds/{child.name}"
            try:
                if child.is_symlink():
                    if not budget.visit_file():
                        return
                    continue
                if not child.is_dir():
                    if not budget.visit_file():
                        return
                    stat = child.stat()
                    categories["builds"]["bytes"] += int(stat.st_size)
                    categories["builds"]["files"] += 1
                    _note_top_file(
                        file_heap, display, int(stat.st_size), float(stat.st_mtime)
                    )
                    continue
            except OSError:
                budget.failed += 1
                continue
            entry = _new_top_entry("build", child.name, display)
            _walk_into(
                child,
                budget=budget,
                bucket=categories["builds"],
                top_entry=entry,
                display_prefix=f"{display}/",
                file_heap=file_heap,
            )
            if entry["files"] or entry["bytes"]:
                top_dirs.append(entry)

    out_root = Path(out_root)
    if out_root.is_dir():
        try:
            top_children = list(out_root.iterdir())
        except OSError:
            top_children = []
            budget.failed += 1
        for child in sorted(top_children, key=lambda item: item.name):
            if budget.truncated:
                break
            if child.name in RESERVED_OUT_ROOT_DIRS:
                continue
            try:
                if child.is_symlink():
                    if not budget.visit_file():
                        break
                    continue
                if not child.is_dir():
                    if not budget.visit_file():
                        break
                    stat = child.stat()
                    size = int(stat.st_size)
                    categories["other"]["bytes"] += size
                    categories["other"]["files"] += 1
                    _note_top_file(file_heap, child.name, size, float(stat.st_mtime))
                    continue
            except OSError:
                budget.failed += 1
                continue
            entry = _new_top_entry("run", child.name, child.name)
            _walk_into(
                child,
                budget=budget,
                bucket=categories["runs"],
                top_entry=entry,
                display_prefix=f"{child.name}/",
                file_heap=file_heap,
            )
            if entry["files"] or entry["bytes"]:
                top_dirs.append(entry)
        builds_root = out_root / "builds"
        if builds_root.is_dir() and not builds_root.is_symlink():
            scan_build_children(builds_root)
        for dirname, category_key in (("_trash", "trash"), ("archive", "archive")):
            target = out_root / dirname
            if target.is_dir() and not target.is_symlink():
                _walk_into(
                    target,
                    budget=budget,
                    bucket=categories[category_key],
                    display_prefix=f"{dirname}/",
                    file_heap=file_heap,
                )

    if log_dir is not None and Path(log_dir).is_dir():
        _walk_into(
            Path(log_dir),
            budget=budget,
            bucket=categories["logs"],
            display_prefix="logs/",
            file_heap=file_heap,
        )
    if rules_dir is not None and Path(rules_dir).is_dir():
        _walk_into(
            Path(rules_dir),
            budget=budget,
            bucket=categories["rules"],
            display_prefix="rules/",
            file_heap=file_heap,
        )

    top_dirs.sort(key=lambda item: (-item["bytes"], item["path"]))
    for entry in top_dirs:
        updated_ts = float(entry.pop("updated_ts"))
        entry["updated_at"] = _iso_from_ts(updated_ts) if updated_ts else None
    top_files = [
        {"path": display, "bytes": size, "updated_at": _iso_from_ts(mtime) if mtime else None}
        for size, display, mtime in sorted(file_heap, key=lambda item: (-item[0], item[1]))
    ]
    category_list = list(categories.values())
    duration_ms = max(0, int((clock() - started) * 1000))
    return {
        "state": "done",
        "scanned_at": utc_now_iso(),
        "duration_ms": duration_ms,
        "truncated": budget.truncated,
        "failed_files": budget.failed,
        "files_scanned": budget.files,
        "total_bytes": sum(int(item["bytes"]) for item in category_list),
        "categories": category_list,
        "top_dirs": top_dirs[:TOP_LIMIT],
        "top_files": top_files,
    }


class StorageScanService:
    """Runs at most one scan at a time and caches the last result."""

    def __init__(
        self,
        *,
        db_path: Path,
        out_root: Path,
        rules_dir: Path | None,
        log_dir: Path | None,
        max_files: int = DEFAULT_MAX_FILES,
    ) -> None:
        self._db_path = Path(db_path)
        self._out_root = Path(out_root)
        self._rules_dir = Path(rules_dir) if rules_dir is not None else None
        self._log_dir = Path(log_dir) if log_dir is not None else None
        self._max_files = max_files
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._state = "never"
        self._result: dict[str, Any] | None = None
        self._error: str | None = None

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return self._snapshot_locked()

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return self._snapshot_locked()
            self._state = "scanning"
            self._error = None
            thread = threading.Thread(
                target=self._run, name="storage-scan", daemon=True
            )
            self._thread = thread
            thread.start()
            return self._snapshot_locked()

    def _snapshot_locked(self) -> dict[str, Any]:
        if self._state == "never":
            return {
                "state": "never",
                "scanned_at": None,
                "duration_ms": None,
                "truncated": False,
                "failed_files": 0,
                "files_scanned": 0,
                "total_bytes": 0,
                "categories": [],
                "top_dirs": [],
                "top_files": [],
                "error": None,
            }
        payload = dict(self._result or {})
        payload.setdefault("categories", [])
        payload.setdefault("top_dirs", [])
        payload.setdefault("top_files", [])
        payload["state"] = self._state
        payload["error"] = self._error
        return payload

    def _run(self) -> None:
        try:
            result = scan_storage(
                db_path=self._db_path,
                out_root=self._out_root,
                rules_dir=self._rules_dir,
                log_dir=self._log_dir,
                max_files=self._max_files,
            )
        except Exception as exc:  # keep the last good result
            logger.exception("storage scan failed")
            with self._lock:
                self._state = "failed"
                self._error = f"{type(exc).__name__}: {exc}"
            return
        with self._lock:
            self._result = result
            self._state = "done"
            self._error = None
