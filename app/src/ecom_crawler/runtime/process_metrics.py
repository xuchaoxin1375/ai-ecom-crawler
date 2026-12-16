"""Process-tree occupancy grouped by role, sampled beside host metrics.

Only descendants of the service process are walked, so the tree stays small
(browsers are capped by the browser-slot quota). CPU uses the same delta
convention as psutil: 100 means one core fully busy, so a group of browser
helpers can legitimately exceed 100.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

try:  # pragma: no cover - the fallback is covered by an explicit test
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

logger = logging.getLogger(__name__)

BROWSER_HINTS = ("chromium", "chrome", "msedge", "firefox", "patchright", "playwright")
OPENCODE_HINT = "opencode"

GROUP_LABELS = {
    "browser": "浏览器子进程",
    "opencode": "OpenCode 进程",
    "other": "其他子进程",
}


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def classify_process(name: str, cmdline: list[str] | tuple[str, ...]) -> str:
    haystack = " ".join([name, *[str(part) for part in cmdline]]).lower()
    if any(hint in haystack for hint in BROWSER_HINTS):
        return "browser"
    if OPENCODE_HINT in haystack:
        return "opencode"
    return "other"


class ProcessTreeSampler:
    """Best-effort snapshot of the service process and its descendants."""

    def __init__(
        self,
        psutil_module: Any | None = None,
        pid: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._psutil = psutil if psutil_module is None else psutil_module
        self._pid = int(pid if pid is not None else os.getpid())
        self._clock = clock
        self._lock = threading.Lock()
        # pid -> (create_time, total_cpu_seconds); create_time guards PID reuse.
        self._last_cpu: dict[int, tuple[float, float]] = {}
        self._last_at: float | None = None
        self._available = self._psutil is not None

    def unavailable(self) -> dict[str, Any]:
        return {
            "available": False,
            "sampled_at": None,
            "pid": self._pid,
            "self": None,
            "groups": [],
            "detail": [],
            "child_count": 0,
            "child_rss_bytes": None,
        }

    def _cpu_percent(
        self, pid: int, create_time: float, cpu_seconds: float, now: float
    ) -> float | None:
        previous = self._last_cpu.get(pid)
        self._last_cpu[pid] = (create_time, cpu_seconds)
        if previous is None or self._last_at is None:
            return None
        if previous[0] != create_time:
            return None
        elapsed = now - self._last_at
        if elapsed < 0.05:
            return None
        delta = cpu_seconds - previous[1]
        if delta < 0:
            return None
        return round(min(100.0 * 64, delta / elapsed * 100.0), 1)

    def snapshot(self) -> dict[str, Any]:
        if not self._available or self._psutil is None:
            return self.unavailable()
        with self._lock:
            try:
                return self._snapshot_locked()
            except Exception:  # noqa: BLE001 - monitoring must stay total
                return self.unavailable()

    def _snapshot_locked(self) -> dict[str, Any]:
        now = self._clock()
        sampled_at = utc_now_iso()
        root = self._psutil.Process(self._pid)
        self_info = self._read_one(root, now, is_self=True)
        try:
            descendants = root.children(recursive=True)
        except Exception:  # noqa: BLE001 - a dying child must not break the sample
            descendants = []
        groups: dict[str, dict[str, Any]] = {}
        detail: list[dict[str, Any]] = []
        if self_info is not None:
            detail.append(
                {
                    "pid": self_info["pid"],
                    "group": "self",
                    "rss_bytes": self_info["rss_bytes"],
                    "cpu_percent": self_info["cpu_percent"],
                }
            )
        seen: set[int] = {self._pid}
        for proc in descendants:
            try:
                pid = int(proc.pid)
            except Exception:  # process may exit mid-walk
                logger.debug("unreadable child pid", exc_info=True)
                continue
            if pid in seen:
                continue
            seen.add(pid)
            info = self._read_one(proc, now)
            if info is None:
                continue
            group_key = info.pop("group")
            group = groups.setdefault(
                group_key,
                {
                    "key": group_key,
                    "label": GROUP_LABELS[group_key],
                    "count": 0,
                    "rss_bytes": 0,
                    "cpu_percent_sum": 0.0,
                    "cpu_measured": 0,
                    "pids": [],
                },
            )
            detail.append(
                {
                    "pid": pid,
                    "group": group_key,
                    "rss_bytes": info["rss_bytes"],
                    "cpu_percent": info["cpu_percent"],
                }
            )
            group["count"] += 1
            group["rss_bytes"] += int(info["rss_bytes"] or 0)
            group["pids"].append(pid)
            if info["cpu_percent"] is not None:
                group["cpu_percent_sum"] += float(info["cpu_percent"])
                group["cpu_measured"] += 1
        group_list = []
        for group_key in ("browser", "opencode", "other"):
            group = groups.get(group_key)
            if group is None:
                continue
            measured = group.pop("cpu_measured")
            total_cpu = group.pop("cpu_percent_sum")
            group["cpu_percent"] = round(total_cpu, 1) if measured else None
            group_list.append(group)
        # Drop CPU baselines for processes that disappeared.
        self._last_cpu = {
            pid: value for pid, value in self._last_cpu.items() if pid in seen
        }
        self._last_at = now
        child_rss = sum(int(group["rss_bytes"]) for group in group_list)
        return {
            "available": True,
            "sampled_at": sampled_at,
            "pid": self._pid,
            "self": self_info,
            "groups": group_list,
            "detail": detail,
            "child_count": sum(int(group["count"]) for group in group_list),
            "child_rss_bytes": child_rss,
        }

    def describe_pids(self, pids: list[int]) -> list[dict[str, Any]]:
        """Describe arbitrary pids (registered processes outside the tree).

        Outside rows stay RSS-only on purpose: they never feed CPU baselines,
        because a process may leave and re-enter the service tree and an old
        delta would be attributed to the wrong window.
        """
        if not self._available or self._psutil is None:
            return []
        rows: list[dict[str, Any]] = []
        with self._lock:
            now = self._clock()
            for pid in pids:
                try:
                    proc = self._psutil.Process(int(pid))
                except Exception:  # pid may be gone already
                    logger.debug("describe pid %s failed", pid, exc_info=True)
                    continue
                info = self._read_one(proc, now, track_cpu=False)
                if info is None:
                    continue
                rows.append(
                    {
                        "pid": info["pid"],
                        "group": info["group"],
                        "rss_bytes": info["rss_bytes"],
                        "cpu_percent": info["cpu_percent"],
                    }
                )
        return rows

    def _read_one(
        self,
        proc: Any,
        now: float,
        *,
        is_self: bool = False,
        track_cpu: bool = True,
    ) -> dict[str, Any] | None:
        try:
            pid = int(proc.pid)
            create_time = float(proc.create_time())
            cpu_seconds = float(sum(proc.cpu_times()))
            rss = int(proc.memory_info().rss)
        except Exception:  # noqa: BLE001 - process may exit mid-walk
            return None
        cpu_percent = (
            self._cpu_percent(pid, create_time, cpu_seconds, now)
            if track_cpu
            else None
        )
        if is_self:
            threads: int | None
            try:
                threads = int(proc.num_threads())
            except Exception:  # noqa: BLE001
                threads = None
            return {
                "pid": pid,
                "rss_bytes": rss,
                "cpu_percent": cpu_percent,
                "threads": threads,
            }
        try:
            name = str(proc.name())
        except Exception:  # noqa: BLE001
            name = ""
        try:
            cmdline = list(proc.cmdline())
        except Exception:  # noqa: BLE001
            cmdline = []
        return {
            "pid": pid,
            "rss_bytes": rss,
            "cpu_percent": cpu_percent,
            "group": classify_process(name, cmdline),
        }
