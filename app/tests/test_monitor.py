from __future__ import annotations

import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from ecom_crawler.runtime.process_metrics import (
    ProcessTreeSampler,
    classify_process,
)
from ecom_crawler.runtime.resources import (
    cleanup_orphan_profiles,
    find_orphan_profiles,
)
from ecom_crawler.runtime.storage_scan import scan_storage
from ecom_crawler.runtime.system_metrics import SystemMetricsSampler
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}

MB = 1024 * 1024


class FakeProcess:
    def __init__(
        self,
        pid: int,
        *,
        name: str = "python",
        cmdline: list[str] | None = None,
        rss: int = 10 * MB,
        cpu: float = 0.0,
        children: list[FakeProcess] | None = None,
    ) -> None:
        self.pid = pid
        self._name = name
        self._cmdline = cmdline or []
        self._rss = rss
        self.cpu_total = cpu
        self._children = children or []

    def create_time(self) -> float:
        return 1000.0 + self.pid

    def cpu_times(self) -> tuple[float, float]:
        return (self.cpu_total / 2, self.cpu_total / 2)

    def memory_info(self) -> SimpleNamespace:
        return SimpleNamespace(rss=self._rss)

    def num_threads(self) -> int:
        return 4

    def name(self) -> str:
        return self._name

    def cmdline(self) -> list[str]:
        return self._cmdline

    def children(self, recursive: bool = False) -> list[FakeProcess]:
        result: list[FakeProcess] = []
        for child in self._children:
            result.append(child)
            result.extend(child.children(recursive=True))
        return result


class FakePsutilTree:
    def __init__(
        self, root: FakeProcess, extra: dict[int, FakeProcess] | None = None
    ) -> None:
        self._root = root
        self._extra = extra or {}

    def Process(self, pid: int) -> FakeProcess:
        if pid == self._root.pid:
            return self._root
        if pid in self._extra:
            return self._extra[pid]
        raise AssertionError(f"unexpected pid: {pid}")


class ClassifyProcessTests(unittest.TestCase):
    def test_browser_opencode_and_other_groups(self) -> None:
        self.assertEqual(classify_process("chrome.exe", []), "browser")
        self.assertEqual(
            classify_process("node", ["node", "patchright-driver"]), "browser"
        )
        self.assertEqual(
            classify_process("opencode", ["opencode", "serve"]), "opencode"
        )
        self.assertEqual(classify_process("python", ["worker.py"]), "other")
        self.assertEqual(classify_process("msedgewebview2", []), "browser")


class ProcessTreeSamplerTests(unittest.TestCase):
    def _sampler(self) -> tuple[ProcessTreeSampler, FakeProcess, list[float]]:
        browser = FakeProcess(101, name="chrome.exe", rss=50 * MB, cpu=10.0)
        opencode = FakeProcess(
            102, name="opencode", cmdline=["opencode", "serve"], rss=80 * MB, cpu=5.0
        )
        other = FakeProcess(103, name="python", rss=20 * MB, cpu=1.0)
        root = FakeProcess(
            100, rss=100 * MB, cpu=2.0, children=[browser, opencode, other]
        )
        times = iter([100.0, 105.0])
        sampler = ProcessTreeSampler(
            psutil_module=FakePsutilTree(root),
            pid=100,
            clock=lambda: next(times),
        )
        return sampler, root, times  # type: ignore[return-value]

    def test_groups_rss_and_second_sample_cpu(self) -> None:
        sampler, root, _times = self._sampler()
        first = sampler.snapshot()
        self.assertTrue(first["available"])
        self.assertEqual(first["child_count"], 3)
        self.assertEqual(first["child_rss_bytes"], 150 * MB)
        groups = {group["key"]: group for group in first["groups"]}
        self.assertEqual(groups["browser"]["count"], 1)
        self.assertEqual(groups["browser"]["rss_bytes"], 50 * MB)
        self.assertEqual(groups["browser"]["pids"], [101])
        self.assertIsNone(groups["browser"]["cpu_percent"])
        self.assertEqual(first["self"]["rss_bytes"], 100 * MB)
        self.assertEqual(first["self"]["threads"], 4)
        detail = {row["pid"]: row for row in first["detail"]}
        self.assertEqual(set(detail), {100, 101, 102, 103})
        self.assertEqual(detail[100]["group"], "self")
        self.assertEqual(detail[101]["group"], "browser")
        self.assertEqual(detail[101]["rss_bytes"], 50 * MB)
        self.assertIsNone(detail[101]["cpu_percent"])

        root.children()[0].cpu_total = 20.0  # +10s over 5s wall = 200% single-core
        second = sampler.snapshot()
        groups = {group["key"]: group for group in second["groups"]}
        self.assertEqual(groups["browser"]["cpu_percent"], 200.0)

    def test_missing_psutil_is_unavailable(self) -> None:
        sampler = ProcessTreeSampler(psutil_module=SimpleNamespace())
        self.assertFalse(sampler.snapshot()["available"])

    def test_describe_pids_stays_rss_only(self) -> None:
        outside = FakeProcess(202, name="chrome.exe", rss=30 * MB, cpu=50.0)
        root = FakeProcess(200, rss=10 * MB, cpu=1.0)
        times = iter([0.0, 5.0, 10.0])
        sampler = ProcessTreeSampler(
            psutil_module=FakePsutilTree(root, {202: outside}),
            pid=200,
            clock=lambda: next(times),
        )
        first = sampler.describe_pids([202])
        second = sampler.describe_pids([202])
        self.assertEqual(first[0]["rss_bytes"], 30 * MB)
        self.assertIsNone(first[0]["cpu_percent"])
        self.assertIsNone(second[0]["cpu_percent"])
        self.assertNotIn(202, sampler._last_cpu)


class FakeClock:
    def __init__(self, *values: float) -> None:
        self._values = iter(values)

    def __call__(self) -> float:
        return next(self._values)


class FakeHostPsutil:
    def __init__(self) -> None:
        self.cpu_calls = 0

    def cpu_times(self) -> SimpleNamespace:
        self.cpu_calls += 1
        base = 200 * (self.cpu_calls - 1)
        return SimpleNamespace(user=base * 0.1, nice=0.0, system=base * 0.1, idle=base * 0.8, iowait=0.0, irq=0.0, softirq=0.0, steal=0.0)

    def cpu_count(self, logical: bool = True) -> int:
        return 8

    def virtual_memory(self) -> SimpleNamespace:
        return SimpleNamespace(total=16 * 1024**3, available=8 * 1024**3)

    def Process(self) -> SimpleNamespace:
        return SimpleNamespace(memory_info=lambda: SimpleNamespace(rss=1024))


class HostSamplerProcessMergeTests(unittest.TestCase):
    def test_process_groups_enter_snapshot_and_history(self) -> None:

        def fake_processes() -> dict:
            return {
                "available": True,
                "sampled_at": "2026-12-09T00:00:00Z",
                "pid": 100,
                "self": {"pid": 100, "rss_bytes": 10, "cpu_percent": None, "threads": 2},
                "groups": [
                    {
                        "key": "browser",
                        "label": "浏览器子进程",
                        "count": 1,
                        "rss_bytes": 40,
                        "cpu_percent": None,
                        "pids": [101],
                    }
                ],
                "child_count": 1,
                "child_rss_bytes": 40,
            }

        sampler = SystemMetricsSampler(
            psutil_module=FakeHostPsutil(),
            clock=FakeClock(0.0, 1.0, 2.0),
            process_sampler=fake_processes,
        )
        snapshot = sampler.snapshot()
        self.assertEqual(snapshot["processes"]["child_rss_bytes"], 40)
        point = sampler.history_payload()["points"][0]
        self.assertEqual(point["self_rss_bytes"], 1024)
        self.assertEqual(point["browser_rss_bytes"], 40)
        self.assertEqual(point["child_rss_bytes"], 40)
        self.assertIsNone(point["opencode_rss_bytes"])

    def test_failing_process_sampler_keeps_host_snapshot(self) -> None:
        def broken() -> dict:
            raise RuntimeError("walk failed")

        sampler = SystemMetricsSampler(
            psutil_module=FakeHostPsutil(),
            clock=FakeClock(0.0, 1.0, 2.0),
            process_sampler=broken,
        )
        snapshot = sampler.snapshot()
        self.assertTrue(snapshot["available"])
        self.assertIsNone(snapshot["processes"])
        self.assertIsNone(sampler.history_payload()["points"][0]["child_rss_bytes"])


class StorageScanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.db_path.write_bytes(b"x" * 100)
        Path(f"{self.db_path}-wal").write_bytes(b"y" * 50)
        self.out_root = self.root / "out"
        self.runs = self.out_root / "web-run-1"
        (self.runs / "sub").mkdir(parents=True)
        (self.runs / "products.csv").write_bytes(b"a" * 300)
        (self.runs / "sub" / "big.ndjson").write_bytes(b"b" * 400)
        builds = self.out_root / "builds" / "build-1" / "work"
        builds.mkdir(parents=True)
        (builds / "trace.json").write_bytes(b"c" * 200)
        trash = self.out_root / "_trash" / "t1"
        trash.mkdir(parents=True)
        (trash / "old.csv").write_bytes(b"d" * 70)
        archive = self.out_root / "archive"
        archive.mkdir(parents=True)
        (archive / "page.html").write_bytes(b"e" * 60)
        (self.out_root / "loose.txt").write_bytes(b"f" * 30)
        self.logs = self.root / "logs"
        self.logs.mkdir()
        (self.logs / "app.log").write_bytes(b"g" * 40)
        self.rules = self.root / "rules"
        self.rules.mkdir()
        (self.rules / "rule.yaml").write_bytes(b"h" * 20)
        self.outside = self.root / "outside"
        self.outside.mkdir()
        (self.outside / "evil.bin").write_bytes(b"z" * 9999)
        self.symlink_created = False
        try:
            (self.runs / "linkdir").symlink_to(self.outside, target_is_directory=True)
            self.symlink_created = True
        except OSError:
            pass

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _scan(self, **kwargs):
        return scan_storage(
            db_path=self.db_path,
            out_root=self.out_root,
            rules_dir=self.rules,
            log_dir=self.logs,
            **kwargs,
        )

    def test_categories_sum_and_top_entries(self) -> None:
        result = self._scan()
        categories = {item["key"]: item for item in result["categories"]}
        self.assertEqual(categories["database"]["bytes"], 150)
        self.assertEqual(categories["runs"]["bytes"], 700)
        self.assertEqual(categories["builds"]["bytes"], 200)
        self.assertEqual(categories["trash"]["bytes"], 70)
        self.assertEqual(categories["archive"]["bytes"], 60)
        self.assertEqual(categories["logs"]["bytes"], 40)
        self.assertEqual(categories["rules"]["bytes"], 20)
        self.assertEqual(categories["other"]["bytes"], 30)
        self.assertEqual(
            result["total_bytes"],
            sum(item["bytes"] for item in result["categories"]),
        )
        top_dirs = {item["path"]: item for item in result["top_dirs"]}
        self.assertEqual(top_dirs["web-run-1"]["bytes"], 700)
        self.assertEqual(top_dirs["web-run-1"]["kind"], "run")
        self.assertEqual(top_dirs["builds/build-1"]["kind"], "build")
        self.assertEqual(result["top_files"][0]["bytes"], 400)
        self.assertIn("web-run-1/sub/big.ndjson", result["top_files"][0]["path"])
        if self.symlink_created:
            self.assertEqual(categories["runs"]["bytes"], 700)

    def test_budget_truncates(self) -> None:
        result = self._scan(max_files=3)
        self.assertTrue(result["truncated"])
        self.assertLessEqual(result["files_scanned"], 3)


class StubStore:
    def __init__(self, tasks: dict[str, SimpleNamespace | None]) -> None:
        self._tasks = tasks

    def get_task(self, task_id: str):
        return self._tasks.get(task_id)


class OrphanProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.out_root = Path(self.temporary.name) / "out"
        self.out_root.mkdir(parents=True)
        self.now = time.time()
        old = self.now - 25 * 3600
        self.live_expiry = self.now + 3600
        self.fresh_profile = self._profile("fresh-task", mtime=self.now)
        self.live_profile = self._profile("live-task", mtime=old)
        self.running_profile = self._profile("running-task", mtime=old)
        self.done_profile = self._profile("done-task", mtime=old)
        self.unknown_profile = self._profile("ghost-task", mtime=old)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _profile(self, task_id: str, *, mtime: float) -> Path:
        profile = self.out_root / task_id / "adapter-browser-profile"
        profile.mkdir(parents=True)
        (profile / "cache.bin").write_bytes(b"x" * 10)
        os.utime(profile, (mtime, mtime))
        return profile

    def _store(self) -> StubStore:
        return StubStore(
            {
                "fresh-task": SimpleNamespace(
                    state="FINISHED", lease_expires_at=None
                ),
                "live-task": SimpleNamespace(
                    state="RUNNING", lease_expires_at=self.live_expiry
                ),
                "running-task": SimpleNamespace(
                    state="RUNNING", lease_expires_at=None
                ),
                "done-task": SimpleNamespace(
                    state="FINISHED", lease_expires_at=None
                ),
            }
        )

    def test_find_only_stale_candidates(self) -> None:
        candidates, report = find_orphan_profiles(
            self._store(), self.out_root, now=self.now
        )
        task_ids = {item["task_id"] for item in candidates}
        self.assertEqual(task_ids, {"done-task", "ghost-task"})
        self.assertEqual(report["scanned"], 5)
        self.assertEqual(report["kept"], 3)

    def test_orphan_preview_marks_truncated_size(self) -> None:
        from ecom_crawler.runtime.resources import orphan_profile_size

        profile = self.done_profile
        (profile / "extra.bin").write_bytes(b"y" * 10)
        _size, files, truncated = orphan_profile_size(profile, max_files=1)
        self.assertEqual(files, 1)
        self.assertTrue(truncated)

    def test_cleanup_removes_only_candidates(self) -> None:
        # cleanup_orphan_profiles reads the real clock; the fixture mtimes are
        # relative to setUp time, which is close enough for the 24h cutoff.
        report = cleanup_orphan_profiles(self._store(), self.out_root)  # type: ignore[arg-type]
        self.assertEqual(report["removed"], 2)
        self.assertFalse(self.done_profile.exists())
        self.assertTrue(self.live_profile.exists())
        self.assertTrue(self.fresh_profile.exists())


class MonitorApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.out_root.mkdir(parents=True)
        (self.out_root / "run-1").mkdir()
        (self.out_root / "run-1" / "products.csv").write_bytes(b"a" * 128)
        self.app = create_app(self.db_path, self.out_root)
        self.client = TestClient(self.app, headers=CLIENT_HEADERS)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_monitor_payload_shape(self) -> None:
        response = self.client.get("/api/system/monitor")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertIn("processes", payload)
        self.assertIn("by_kind", payload["registry"])
        self.assertIn("tasks_by_state", payload["work"])
        self.assertIsInstance(payload["hints"], list)
        self.assertIn("rows", payload["process_detail"])

    def test_process_detail_merges_registry_and_outside_pids(self) -> None:
        import psutil

        from ecom_crawler.runtime.models import Task
        from ecom_crawler.runtime.store import TaskStore

        # An ancestor of the test process is alive but outside its tree.
        ancestor_pid = os.getpid()
        while True:
            try:
                parent_pid = psutil.Process(ancestor_pid).ppid()
                if parent_pid > 0 and parent_pid != ancestor_pid:
                    psutil.Process(parent_pid)  # confirm the parent is alive
                else:
                    break
            except psutil.NoSuchProcess:
                break
            ancestor_pid = parent_pid
        if ancestor_pid == os.getpid():
            self.skipTest("no living ancestor process available")

        store = TaskStore(self.db_path)
        store.create_task(
            Task(
                task_id="web-run-1",
                plan_id="fixture-monitor",
                plan_version="1.0.0",
                task_type="product",
                state="RUNNING",
                site_key="fixture.test",
            )
        )
        store.add_resource(
            "web-run-1", f"process:{os.getpid()}", "process", pid=os.getpid()
        )
        store.add_resource(
            "web-run-1", f"process:{ancestor_pid}", "process", pid=ancestor_pid
        )
        payload = self.client.get("/api/system/monitor").json()
        rows = {row["pid"]: row for row in payload["process_detail"]["rows"]}
        self.assertTrue(payload["process_detail"]["available"])
        mine = rows[os.getpid()]
        self.assertEqual(mine["group"], "self")
        self.assertTrue(mine["in_tree"])
        self.assertTrue(mine["registered"])
        self.assertEqual(mine["task_id"], "web-run-1")
        outside = rows[ancestor_pid]
        self.assertFalse(outside["in_tree"])
        self.assertTrue(outside["registered"])
        self.assertEqual(outside["task_id"], "web-run-1")

    def test_work_summary_and_stale_lease_hint(self) -> None:
        import sqlite3

        from ecom_crawler.runtime.models import BuildRecord, Task
        from ecom_crawler.runtime.store import TaskStore

        store = TaskStore(self.db_path)
        store.create_task(
            Task(
                task_id="web-stale",
                plan_id="fixture-monitor",
                plan_version="1.0.0",
                task_type="product",
                state="RUNNING",
            )
        )
        connection = sqlite3.connect(self.db_path)
        try:
            connection.execute(
                "UPDATE tasks SET lease_expires_at = ? WHERE task_id = ?",
                (time.time() - 10, "web-stale"),
            )
            connection.commit()
        finally:
            connection.close()
        store.create_task(
            Task(
                task_id="web-queued",
                plan_id="fixture-monitor",
                plan_version="1.0.0",
                task_type="product",
                state="QUEUED",
            )
        )
        store.create_build(
            BuildRecord(build_id="build-queued", site_key="fixture.test", state="QUEUED")
        )
        store.create_build(
            BuildRecord(build_id="build-running", site_key="fixture.test", state="RUNNING")
        )
        payload = self.client.get("/api/system/monitor").json()
        work = payload["work"]
        self.assertEqual(work["tasks_total"], 2)
        self.assertEqual(work["tasks_active"], 1)
        self.assertEqual(work["tasks_queued"], 1)
        self.assertEqual(work["stale_leases"], 1)
        self.assertEqual(work["builds_active"], 1)
        self.assertEqual(work["builds_queued"], 1)
        self.assertIn("stale_leases", {hint["key"] for hint in payload["hints"]})
        system = self.client.get("/api/system").json()
        self.assertEqual(system["work"]["tasks_total"], 2)
        self.assertEqual(system["work"]["builds_active"], 1)
        self.assertEqual(system["work"]["builds_queued"], 1)

    def test_storage_scan_lifecycle(self) -> None:
        initial = self.client.get("/api/system/monitor/storage")
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(initial.json()["state"], "never")
        started = self.client.post("/api/system/monitor/storage-scan")
        self.assertEqual(started.status_code, 202)
        result = None
        for _ in range(100):
            payload = self.client.get("/api/system/monitor/storage").json()
            if payload["state"] == "done":
                result = payload
                break
            time.sleep(0.05)
        self.assertIsNotNone(result)
        categories = {item["key"]: item for item in result["categories"]}
        self.assertEqual(categories["runs"]["bytes"], 128)

    def test_orphan_cleanup_subset_revalidates_targets(self) -> None:
        old = time.time() - 25 * 3600
        profiles = []
        for task_id in ("ghost-1", "ghost-2"):
            profile = self.out_root / task_id / "adapter-browser-profile"
            profile.mkdir(parents=True)
            (profile / "cache.bin").write_bytes(b"x" * 10)
            os.utime(profile, (old, old))
            profiles.append(profile)
        response = self.client.post(
            "/api/system/monitor/orphan-profiles/cleanup",
            json={
                "confirm": True,
                "targets": [
                    {"task_id": "ghost-1", "dirname": "adapter-browser-profile"},
                    {"task_id": "ghost-missing", "dirname": "adapter-browser-profile"},
                ],
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual([item["task_id"] for item in payload["removed"]], ["ghost-1"])
        self.assertEqual(
            [item["task_id"] for item in payload["skipped"]], ["ghost-missing"]
        )
        self.assertFalse(profiles[0].exists())
        self.assertTrue(profiles[1].exists())

    def test_orphan_cleanup_requires_confirm(self) -> None:
        preview = self.client.get("/api/system/monitor/orphan-profiles")
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(preview.json()["candidates"], [])
        rejected = self.client.post(
            "/api/system/monitor/orphan-profiles/cleanup", json={}
        )
        self.assertEqual(rejected.status_code, 400)
        accepted = self.client.post(
            "/api/system/monitor/orphan-profiles/cleanup",
            json={"confirm": True},
        )
        self.assertEqual(accepted.status_code, 200)
        self.assertEqual(accepted.json()["removed"], [])


if __name__ == "__main__":
    unittest.main()
