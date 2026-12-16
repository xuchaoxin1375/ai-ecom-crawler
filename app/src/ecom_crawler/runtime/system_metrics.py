"""CPU, memory and disk sampling for the system status endpoints.

The sampler keeps a short in-memory ring buffer so the resource page can show
the last five minutes without a time-series database. A small daemon thread
records a sample every few seconds; request handlers read the latest snapshot
and never block on a fixed sampling interval. The first snapshot may not have a
usable CPU value because psutil needs two CPU-time readings for a delta; the
API returns ``None`` instead of pretending the machine was idle.
"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from collections import deque
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

try:  # pragma: no cover - the fallback is covered by an explicit test
    import psutil
except ImportError:  # pragma: no cover
    psutil = None  # type: ignore[assignment]

DEFAULT_HISTORY_WINDOW_SECONDS = 300
DEFAULT_SAMPLE_INTERVAL_SECONDS = 5.0
DEFAULT_DISK_SAMPLE_INTERVAL_SECONDS = 30.0
logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class SystemMetricsSampler:
    """Return best-effort CPU/memory/disk snapshots and a short history."""

    def __init__(
        self,
        psutil_module: Any | None = None,
        clock: Callable[[], float] = time.monotonic,
        disk_path: str | Path | None = None,
        disk_usage: Callable[[str | Path], Any] = shutil.disk_usage,
        history_window_seconds: int = DEFAULT_HISTORY_WINDOW_SECONDS,
        sample_interval_seconds: float = DEFAULT_SAMPLE_INTERVAL_SECONDS,
        disk_sample_interval_seconds: float = DEFAULT_DISK_SAMPLE_INTERVAL_SECONDS,
        process_sampler: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self._process_sampler = process_sampler
        self._psutil = psutil if psutil_module is None else psutil_module
        self._clock = clock
        self._disk_path = Path(disk_path) if disk_path is not None else None
        self._disk_usage = disk_usage
        self._history_window_seconds = max(1, int(history_window_seconds))
        self._sample_interval_seconds = max(0.1, float(sample_interval_seconds))
        self._disk_sample_interval_seconds = max(
            self._sample_interval_seconds,
            float(disk_sample_interval_seconds),
        )
        max_points = max(
            1,
            int(self._history_window_seconds / self._sample_interval_seconds) + 1,
        )
        self._lock = threading.Lock()
        self._last_cpu: tuple[float, float] | None = None
        self._last_at: float | None = None
        self._latest: dict[str, Any] | None = None
        self._latest_at: float | None = None
        self._disk_snapshot: dict[str, Any] | None = None
        self._disk_sampled_at: float | None = None
        self._history: deque[dict[str, Any]] = deque(maxlen=max_points)
        self._thread: threading.Thread | None = None
        self._stop_event: threading.Event | None = None
        if self._psutil is not None:
            try:
                self._last_cpu = self._read_cpu_times()
                self._last_at = self._clock()
            except Exception:  # noqa: BLE001 - a platform probe must not break /api/system
                # A platform can expose psutil but still reject cpu_times();
                # treat it as unavailable rather than breaking /api/system.
                self._psutil = None

    def _read_cpu_times(self) -> tuple[float, float]:
        times = self._psutil.cpu_times()
        total = sum(
            float(getattr(times, field, 0.0))
            for field in (
                "user",
                "nice",
                "system",
                "idle",
                "iowait",
                "irq",
                "softirq",
                "steal",
            )
        )
        idle = float(getattr(times, "idle", 0.0)) + float(
            getattr(times, "iowait", 0.0)
        )
        return total, idle

    @staticmethod
    def unavailable() -> dict[str, Any]:
        return {
            "available": False,
            "cpu_percent": None,
            "cpu_count": None,
            "cpu_window_ms": None,
            "memory_used_bytes": None,
            "memory_total_bytes": None,
            "memory_percent": None,
            "process_rss_bytes": None,
            "processes": None,
            "sampled_at": None,
        }

    def _current_disk_locked(self, now: float) -> dict[str, Any] | None:
        if self._disk_path is None:
            return None
        stale = (
            self._disk_sampled_at is None
            or now - self._disk_sampled_at >= self._disk_sample_interval_seconds
        )
        if stale:
            self._disk_snapshot = self._read_disk()
            self._disk_sampled_at = now
        return self._disk_snapshot

    def _read_disk(self) -> dict[str, Any] | None:
        if self._disk_path is None:
            return None
        try:
            usage = self._disk_usage(self._disk_path)
            total = int(usage.total)
            used = int(usage.used)
            free = int(usage.free)
            return {
                "disk_total_bytes": total,
                "disk_used_bytes": used,
                "disk_free_bytes": free,
                "disk_percent": round(used / total * 100.0, 1) if total else None,
            }
        except Exception:  # noqa: BLE001 - disk metrics are optional context
            return None

    def disk_snapshot(self) -> dict[str, Any] | None:
        with self._lock:
            snapshot = self._current_disk_locked(self._clock())
            return dict(snapshot) if snapshot is not None else None

    def _snapshot_locked(self) -> dict[str, Any]:
        sampled_at = utc_now_iso()
        now = self._clock()
        disk = self._current_disk_locked(now)
        try:
            total, idle = self._read_cpu_times()
            cpu_percent: float | None = None
            cpu_window_ms: int | None = None
            if self._last_cpu is not None and self._last_at is not None:
                delta_total = total - self._last_cpu[0]
                delta_idle = idle - self._last_cpu[1]
                elapsed = now - self._last_at
                if delta_total > 0 and elapsed >= 0.05:
                    cpu_percent = round(
                        max(
                            0.0,
                            min(100.0, (1.0 - delta_idle / delta_total) * 100.0),
                        ),
                        1,
                    )
                    cpu_window_ms = max(1, int(elapsed * 1000))
            self._last_cpu = (total, idle)
            self._last_at = now

            memory = self._psutil.virtual_memory()
            total_memory = int(memory.total)
            available_memory = int(memory.available)
            used_memory = max(0, total_memory - available_memory)
            memory_percent = round(
                (used_memory / total_memory * 100.0) if total_memory else 0.0,
                1,
            )
            process_rss_bytes: int | None
            try:
                process_rss_bytes = int(self._psutil.Process().memory_info().rss)
            except Exception:  # noqa: BLE001 - process RSS is optional context
                process_rss_bytes = None
            processes: dict[str, Any] | None = None
            group_rss: dict[str, int | None] = {
                "browser": None,
                "opencode": None,
                "other": None,
            }
            if self._process_sampler is not None:
                try:
                    sampled = self._process_sampler()
                except Exception:  # noqa: BLE001 - process view is optional context
                    sampled = None
                if isinstance(sampled, dict) and sampled.get("available"):
                    processes = sampled
                    for group in sampled.get("groups") or []:
                        key = str(group.get("key") or "")
                        if key in group_rss:
                            group_rss[key] = int(group.get("rss_bytes") or 0)
            snapshot = {
                "available": True,
                "cpu_percent": cpu_percent,
                "cpu_count": self._psutil.cpu_count(logical=True),
                "cpu_window_ms": cpu_window_ms,
                "memory_used_bytes": used_memory,
                "memory_total_bytes": total_memory,
                "memory_percent": memory_percent,
                "process_rss_bytes": process_rss_bytes,
                "processes": processes,
                "sampled_at": sampled_at,
            }
            self._history.append(
                {
                    "monotonic": now,
                    "sampled_at": sampled_at,
                    "cpu_percent": cpu_percent,
                    "memory_percent": memory_percent,
                    "disk_percent": disk["disk_percent"] if disk else None,
                    "self_rss_bytes": process_rss_bytes,
                    "child_rss_bytes": (
                        int(processes["child_rss_bytes"])
                        if processes and processes.get("child_rss_bytes") is not None
                        else None
                    ),
                    "browser_rss_bytes": group_rss["browser"],
                    "opencode_rss_bytes": group_rss["opencode"],
                    "other_rss_bytes": group_rss["other"],
                }
            )
            self._latest = snapshot
            self._latest_at = now
            return snapshot
        except Exception:  # noqa: BLE001 - monitoring fallback must stay total
            # Keep the previous baseline so a transient failure does not
            # turn into a permanent CPU=0 reading on the next request.
            snapshot = self.unavailable()
            self._latest = snapshot
            self._latest_at = now
            return snapshot

    def snapshot(self) -> dict[str, Any]:
        if self._psutil is None:
            return self.unavailable()
        with self._lock:
            return self._snapshot_locked()

    def latest(self) -> dict[str, Any]:
        """Return a recent sample, sampling on demand when no thread is running."""
        if self._psutil is None:
            return self.unavailable()
        with self._lock:
            if self._latest is not None and self._latest_at is not None:
                now = self._clock()
                age = now - self._latest_at
                if age < self._sample_interval_seconds and self._latest.get(
                    "cpu_percent"
                ) is not None:
                    return dict(self._latest)
            return self._snapshot_locked()

    def history_payload(self) -> dict[str, Any]:
        with self._lock:
            cutoff = self._clock() - self._history_window_seconds
            points = [
                {
                    key: value
                    for key, value in point.items()
                    if key != "monotonic"
                }
                for point in self._history
                if point["monotonic"] >= cutoff
            ]
        return {
            "window_seconds": self._history_window_seconds,
            "sample_interval_seconds": self._sample_interval_seconds,
            "disk_sample_interval_seconds": self._disk_sample_interval_seconds,
            "points": points,
        }

    def start(self) -> None:
        """Start the daemon sampler once; safe to call more than once."""
        if self._psutil is None:
            return
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            stop_event = threading.Event()
            self._stop_event = stop_event
            self._thread = threading.Thread(
                target=self._run,
                args=(stop_event,),
                name="system-metrics",
                daemon=True,
            )
            self._thread.start()
        # Seed the first sample so the header can render immediately instead
        # of waiting for the first interval.
        self.snapshot()

    def _run(self, stop_event: threading.Event) -> None:
        while not stop_event.wait(self._sample_interval_seconds):
            try:
                self.snapshot()
            except Exception:  # a sampling thread must stay alive
                logger.debug("system metrics sample failed", exc_info=True)

    def stop(self, timeout: float = 2.0) -> None:
        with self._lock:
            stop_event = self._stop_event
            thread = self._thread
            self._stop_event = None
            self._thread = None
        if stop_event is not None:
            stop_event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning(
                    "system metrics sampler did not stop within %.1fs", timeout
                )
