from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from ecom_crawler.build_trace_settings import (
    BUILD_TRACE_SETTINGS_SETTING,
    DEFAULT_BUILD_TRACE_SETTINGS,
    BuildTraceSettingsError,
    validate_build_trace_settings,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class BuildTraceSettingsTests(unittest.TestCase):
    def test_defaults_and_validation(self) -> None:
        self.assertEqual(
            validate_build_trace_settings({}),
            DEFAULT_BUILD_TRACE_SETTINGS,
        )
        self.assertEqual(
            validate_build_trace_settings(
                {"reasoning_limit": 20000, "reasoning_total_limit": 200000}
            ),
            {"reasoning_limit": 20000, "reasoning_total_limit": 200000},
        )
        for payload in (
            {"reasoning_limit": 999},
            {"reasoning_limit": 100001},
            {"reasoning_limit": True},
            {"reasoning_limit": "12000"},
            {"reasoning_limit": 12000.0},
            {"reasoning_total_limit": 9999},
            {"reasoning_total_limit": 1000001},
            {"reasoning_total_limit": False},
            {"reasoning_limit": 20000, "reasoning_total_limit": 10000},
            {"unexpected": 1},
        ):
            with self.subTest(payload=payload), self.assertRaises(
                BuildTraceSettingsError
            ):
                validate_build_trace_settings(payload)


class BuildTraceSettingsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.db_path = root / "tasks.db"
        self.client = TestClient(
            create_app(self.db_path, root / "tasks"),
            headers=HEADERS,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_round_trip_and_validation(self) -> None:
        self.assertEqual(
            self.client.get("/api/system/build-trace-settings").json(),
            DEFAULT_BUILD_TRACE_SETTINGS,
        )
        saved = self.client.put(
            "/api/system/build-trace-settings",
            json={"reasoning_limit": 20000, "reasoning_total_limit": 200000},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(
            saved.json(),
            {"reasoning_limit": 20000, "reasoning_total_limit": 200000},
        )
        self.assertEqual(
            self.client.get("/api/system/build-trace-settings").json(),
            {"reasoning_limit": 20000, "reasoning_total_limit": 200000},
        )
        for payload in (
            {"reasoning_limit": 999},
            {"reasoning_total_limit": 9999},
            {"reasoning_limit": 20000, "reasoning_total_limit": 10000},
            {"reasoning_limit": True},
            {"unexpected": 1},
        ):
            with self.subTest(payload=payload):
                rejected = self.client.put(
                    "/api/system/build-trace-settings",
                    json=payload,
                )
                self.assertEqual(rejected.status_code, 422)

    def test_corrupt_stored_value_falls_back_to_default(self) -> None:
        TaskStore(self.db_path).set_setting(
            BUILD_TRACE_SETTINGS_SETTING,
            "{not-json",
        )
        self.assertEqual(
            self.client.get("/api/system/build-trace-settings").json(),
            DEFAULT_BUILD_TRACE_SETTINGS,
        )
