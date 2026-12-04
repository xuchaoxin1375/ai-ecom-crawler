from __future__ import annotations

import json
import logging
import tempfile
import unittest
from pathlib import Path

from ecom_crawler.runtime.logging_setup import (
    configure_logging,
    default_log_dir,
)


class LoggingSetupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.handles = []

    def tearDown(self) -> None:
        for handle in self.handles:
            handle.close()
        self.temporary.cleanup()

    def configure(self, **kwargs):
        handle = configure_logging(db_path=self.db_path, **kwargs)
        self.handles.append(handle)
        return handle

    def test_default_log_dir_is_next_to_the_ledger(self) -> None:
        self.assertEqual(default_log_dir(self.db_path), self.root / "logs")

    def test_writes_utc_run_id_and_redacts(self) -> None:
        handle = self.configure(log_dir=self.root / "logs", level="DEBUG")
        logger = logging.getLogger("ecom_crawler.test")
        logger.info("started Authorization: Bearer secret-token")
        logger.info("url https://fixture.test/?token=abc&x=1")
        handle.app_handler.flush()

        text = (handle.paths.app).read_text(encoding="utf-8")
        self.assertIn("started", text)
        self.assertIn("Authorization: Bearer ***", text)
        self.assertNotIn("secret-token", text)
        self.assertIn("token=***", text)
        self.assertIn(handle.run_id, text)
        self.assertRegex(text, r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z")

    def test_access_log_is_separate_and_has_a_timestamp(self) -> None:
        handle = self.configure(log_dir=self.root / "logs")
        logging.getLogger("uvicorn.access").info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:1234",
            "GET",
            "/api/health?token=abc",
            "1.1",
            200,
        )
        handle.access_handler.flush()
        access = handle.paths.access.read_text(encoding="utf-8")
        app = handle.paths.app.read_text(encoding="utf-8")
        self.assertIn("127.0.0.1:1234", access)
        self.assertIn("GET /api/health?token=***", access)
        self.assertRegex(access, r"\d{4}-\d{2}-\d{2}T")
        self.assertNotIn("GET /api/health", app)

    def test_rotation_keeps_a_backup(self) -> None:
        handle = self.configure(
            log_dir=self.root / "logs",
            max_bytes=512,
            backup_count=2,
        )
        logger = logging.getLogger("ecom_crawler.rotation")
        for index in range(80):
            logger.info("line %s %s", index, "x" * 40)
        handle.app_handler.flush()
        self.assertTrue(handle.paths.app.is_file())
        self.assertTrue(handle.paths.app.with_name("app.log.1").is_file())

    def test_startup_records_are_json_lines(self) -> None:
        handle = self.configure(log_dir=self.root / "logs")
        handle.startup.record("starting", port=8765)
        handle.startup.record("started")
        handle.startup.record("stopped", uptime_seconds=1.5)
        lines = [
            json.loads(line)
            for line in handle.paths.startup.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        self.assertEqual(
            [line["event"] for line in lines],
            ["starting", "started", "stopped"],
        )
        self.assertEqual(lines[0]["run_id"], handle.run_id)
        self.assertTrue(handle.startup.started)
        self.assertTrue(handle.startup.stopped)

    def test_startup_records_rotate(self) -> None:
        handle = configure_logging(
            db_path=self.db_path,
            log_dir=self.root / "logs",
            startup_max_bytes=512,
            startup_backup_count=2,
        )
        self.handles.append(handle)
        for index in range(20):
            handle.startup.record("starting", index=index)
        self.assertTrue(
            handle.paths.startup.with_name("startup.ndjson.1").is_file()
        )
