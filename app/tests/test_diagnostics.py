from __future__ import annotations

import io
import json
import logging
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from ecom_crawler.runtime.diagnostics import build_diagnostics_bundle
from ecom_crawler.runtime.logging_setup import configure_logging
from ecom_crawler.runtime.models import Task
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def make_task(task_id: str) -> Task:
    return Task(
        task_id=task_id,
        plan_id="fixture-diagnostics",
        plan_version="1.0.0",
        task_type="product",
        state="FINISHED",
        outcome="COMPLETED",
        stop_reason="NATURAL_END",
        site_key="fixture.test",
    )


class DiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.handle = configure_logging(
            db_path=self.db_path,
            log_dir=self.root / "logs",
            level="DEBUG",
        )
        self.addCleanup(self.handle.close)
        self.store = TaskStore(self.db_path)
        self.store.create_task(make_task("task-1"))
        task_dir = self.out_root / "task-1"
        task_dir.mkdir(parents=True)
        (task_dir / "task-result.json").write_text(
            json.dumps({"counts": {"valid_products": 1}}),
            encoding="utf-8",
        )
        (task_dir / "events.ndjson").write_text(
            '{"event":"item_finished","url":"https://fixture.test/p?token=abc"}\n',
            encoding="utf-8",
        )
        (task_dir / "requests.ndjson").write_text(
            '{"ts":"2026-12-04T10:00:00Z","status":200,"attempt":1}\n',
            encoding="utf-8",
        )
        (task_dir / "products.csv").write_text("source_url,name\n", encoding="utf-8")
        self.app = create_app(
            self.db_path,
            self.out_root,
            logging_handle=self.handle,
        )
        self.client = TestClient(self.app, headers=CLIENT_HEADERS)

    def tearDown(self) -> None:
        self.handle.close()
        self.temporary.cleanup()

    def test_global_bundle_contains_logs_and_no_business_export(self) -> None:
        logging.getLogger("ecom_crawler.diagnostics").info(
            "started Authorization: Bearer secret-token"
        )
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:1234",
            "GET",
            "/api/health",
            "1.1",
            200,
        )
        self.handle.app_handler.flush()
        self.handle.access_handler.flush()
        self.handle.startup.record("starting", port=8765)
        self.handle.startup.record("started")

        response = self.client.get("/api/system/diagnostics")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = set(archive.namelist())
            self.assertIn("manifest.json", names)
            self.assertIn("health.json", names)
            self.assertIn("system.json", names)
            self.assertIn("identity.json", names)
            self.assertIn("logs/app.log", names)
            self.assertIn("logs/access.log", names)
            self.assertIn("logs/startup.ndjson", names)
            self.assertNotIn("task/task-result.json", names)
            self.assertNotIn("products.csv", names)
            app_log = archive.read("logs/app.log").decode("utf-8")
            access_log = archive.read("logs/access.log").decode("utf-8")
            manifest = json.loads(archive.read("manifest.json"))
        self.assertIn("Authorization: Bearer ***", app_log)
        self.assertNotIn("secret-token", app_log)
        self.assertIn("GET /api/health", access_log)
        self.assertEqual(manifest["schema"], "ai-ecom-crawler.diagnostics")
        self.assertGreater(manifest["used_bytes"], 0)

    def test_task_bundle_includes_process_evidence_and_redacts(self) -> None:
        response = self.client.get("/api/system/diagnostics?task_id=task-1")
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = set(archive.namelist())
            self.assertIn("task/task.json", names)
            self.assertIn("task/task-result.json", names)
            self.assertIn("task/events.tail.ndjson", names)
            self.assertIn("task/requests.tail.ndjson", names)
            self.assertNotIn("products.csv", names)
            events = archive.read("task/events.tail.ndjson").decode("utf-8")
            manifest = json.loads(archive.read("manifest.json"))
        self.assertIn("token=***", events)
        self.assertEqual(manifest["task_id"], "task-1")

    def test_unknown_task_is_a_404(self) -> None:
        response = self.client.get("/api/system/diagnostics?task_id=missing")
        self.assertEqual(response.status_code, 404)

    def test_large_log_is_truncated_and_marked(self) -> None:
        app_log = self.root / "large-app.log"
        app_log.write_bytes(b"x" * (3 * 1024 * 1024))
        paths = SimpleNamespace(
            log_dir=self.root / "logs",
            app=app_log,
            access=self.root / "missing-access.log",
            startup=self.root / "missing-startup.ndjson",
        )
        payload = build_diagnostics_bundle(
            app_version="0.1.0",
            identity={"pid": 1},
            health={"status": "ok"},
            system={"status": "ok"},
            log_paths=paths,
        )
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            manifest = json.loads(archive.read("manifest.json"))
        entry = next(
            item for item in manifest["included"] if item["name"] == "logs/app.log"
        )
        self.assertTrue(entry["truncated"])
        self.assertLessEqual(entry["bytes"], 2 * 1024 * 1024 + 32)
