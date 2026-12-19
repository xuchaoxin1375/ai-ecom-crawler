from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from ecom_crawler.runtime.models import (
    BuildContinuation,
    BuildRecord,
    QualityFeedback,
    RuleVersion,
    utc_now,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class BuildDeleteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.out = self.root / "out"
        self.rules = self.root / "rules"
        self.rules.mkdir()
        self.store = TaskStore(self.root / "tasks.db")
        self.app = create_app(
            self.root / "tasks.db",
            self.out,
            self.rules,
            manage_worker=False,
        )
        self.client = TestClient(self.app, headers=CLIENT_HEADERS)

    def _create_build(
        self,
        build_id: str,
        *,
        state: str = "FINISHED",
        outcome: str = "succeeded",
        workspace_path: Path | None = None,
    ) -> Path:
        workspace = self.out / "builds" / build_id
        workspace.mkdir(parents=True, exist_ok=True)
        (workspace / "trace.json").write_text("{}", encoding="utf-8")
        (workspace / "out" / "evidence").mkdir(parents=True, exist_ok=True)
        (workspace / "out" / "evidence" / "sample.txt").write_text(
            "evidence", encoding="utf-8"
        )
        self.store.create_build(
            BuildRecord(
                build_id=build_id,
                site_key="example.fr",
                state=state,
                outcome=outcome,
                workspace=str(workspace_path or workspace),
                created_at=utc_now(),
                updated_at=utc_now(),
            )
        )
        return workspace

    def _preview(self, build_ids: list[str]):
        return self.client.post(
            "/api/builds/delete-preview", json={"build_ids": build_ids}
        )

    def _delete(self, build_ids: list[str], request_id: str = "build-delete-1"):
        return self.client.post(
            "/api/builds/batch-delete",
            json={
                "build_ids": build_ids,
                "request_id": request_id,
                "accept_delete": True,
            },
        )

    def test_preview_blocks_active_rule_and_feedback_references(self) -> None:
        self._create_build("build-ok")
        self._create_build("build-active", state="RUNNING", outcome=None)
        self._create_build("build-rule")
        self._create_build("build-feedback")
        self.store.create_rule_version(
            RuleVersion(
                rule_id="example-rule",
                rule_version="2026.12.08-1",
                sha256="a" * 64,
                path=str(self.rules / "example.yaml"),
                source_build_id="build-rule",
            )
        )
        self.store.create_feedback(
            QualityFeedback(
                feedback_id="fb-1",
                request_id="feedback-1",
                task_id="task-1",
                category="PRICE_CURRENCY_UNIT",
                expectation="价格应包含税费",
                repair_build_id="build-feedback",
            )
        )

        response = self._preview(
            ["build-ok", "build-active", "build-rule", "build-feedback"]
        )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["requested"], 4)
        self.assertEqual(payload["deletable_build_ids"], ["build-ok"])
        self.assertEqual(
            set(payload["blocked_build_ids"]),
            {"build-active", "build-rule", "build-feedback"},
        )
        self.assertFalse(payload["can_delete"])
        codes = {item["code"] for item in payload["blockers"]}
        self.assertIn("BUILD_ACTIVE", codes)
        self.assertIn("BUILD_REFERENCED_BY_RULE", codes)
        self.assertIn("BUILD_REFERENCED_BY_FEEDBACK", codes)
        self.assertGreater(payload["total_bytes"], 0)
        self.assertGreater(payload["total_files"], 0)

    def test_delete_requires_confirmation(self) -> None:
        self._create_build("build-ok")
        response = self.client.post(
            "/api/builds/batch-delete",
            json={
                "build_ids": ["build-ok"],
                "request_id": "build-delete-no-confirm",
                "accept_delete": False,
            },
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(
            response.json()["error"]["code"],
            "BUILD_DELETE_CONFIRMATION_REQUIRED",
        )
        self.assertIsNotNone(self.store.get_build("build-ok"))

    def test_delete_removes_record_continuation_and_workspace(self) -> None:
        workspace = self._create_build("build-ok")
        self.store.create_build_continuation(
            BuildContinuation(
                request_id="continuation-1",
                build_id="build-ok",
                message_sha256="b" * 64,
                message_chars=4,
                message_text="继续",
            )
        )

        preview = self._preview(["build-ok"])
        self.assertEqual(preview.status_code, 200, preview.text)
        self.assertTrue(preview.json()["can_delete"])
        self.assertTrue(preview.json()["items"][0]["workspace_exists"])
        self.assertEqual(preview.json()["items"][0]["continuations"], 1)

        response = self._delete(["build-ok"])
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["deleted"], 1)
        self.assertEqual(payload["cleanup"]["status"], "DONE")
        self.assertIsNone(self.store.get_build("build-ok"))
        self.assertFalse(workspace.exists())
        self.assertEqual(self.store.list_build_continuations("build-ok"), [])

        cleanups = self.store.list_data_cleanups(limit=5)
        self.assertEqual(len(cleanups), 1)
        self.assertEqual(cleanups[0]["status"], "DONE")
        self.assertEqual(cleanups[0]["summary"]["build_ids"], ["build-ok"])
        self.assertEqual(cleanups[0]["components"], ["build_record", "build_workspace"])
        self.assertEqual(cleanups[0]["disposition"], "purge")

        replay = self._delete(["build-ok"])
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertTrue(replay.json()["duplicate"])

        conflict = self._delete(["build-other"], request_id="build-delete-1")
        self.assertEqual(conflict.status_code, 409, conflict.text)
        self.assertEqual(conflict.json()["error"]["code"], "BUILD_DELETE_CONFLICT")

    def test_delete_blocks_rule_reference_and_keeps_record(self) -> None:
        self._create_build("build-rule")
        self.store.create_rule_version(
            RuleVersion(
                rule_id="example-rule",
                rule_version="2026.12.08-1",
                sha256="c" * 64,
                path=str(self.rules / "example.yaml"),
                source_build_id="build-rule",
            )
        )

        response = self._delete(["build-rule"])

        self.assertEqual(response.status_code, 409, response.text)
        detail = response.json()["error"]
        self.assertEqual(detail["code"], "BUILD_DELETE_BLOCKED")
        self.assertEqual(
            detail["details"]["blockers"][0]["code"], "BUILD_REFERENCED_BY_RULE"
        )
        self.assertIsNotNone(self.store.get_build("build-rule"))

    def test_delete_blocks_active_and_feedback_references(self) -> None:
        self._create_build("build-active", state="RUNNING", outcome=None)
        self._create_build("build-feedback")
        self.store.create_feedback(
            QualityFeedback(
                feedback_id="fb-2",
                request_id="feedback-2",
                task_id="task-2",
                category="PRICE_CURRENCY_UNIT",
                expectation="价格应包含税费",
                repair_build_id="build-feedback",
            )
        )

        response = self._delete(["build-active", "build-feedback"])

        self.assertEqual(response.status_code, 409, response.text)
        blockers = response.json()["error"]["details"]["blockers"]
        self.assertEqual(
            {item["code"] for item in blockers},
            {"BUILD_ACTIVE", "BUILD_REFERENCED_BY_FEEDBACK"},
        )
        self.assertIsNotNone(self.store.get_build("build-active"))
        self.assertIsNotNone(self.store.get_build("build-feedback"))

    def test_delete_keeps_record_when_workspace_removal_fails(self) -> None:
        workspace = self._create_build("build-ok")

        with mock.patch(
            "ecom_crawler.web.builds_api.shutil.rmtree",
            side_effect=OSError("workspace is busy"),
        ):
            response = self._delete(["build-ok"])

        self.assertEqual(response.status_code, 409, response.text)
        detail = response.json()["error"]
        self.assertEqual(detail["code"], "BUILD_DELETE_FILES")
        self.assertIn("workspace is busy", detail["details"]["residual_paths"][0])
        self.assertIsNotNone(self.store.get_build("build-ok"))
        self.assertTrue(workspace.exists())
        cleanups = self.store.list_data_cleanups(limit=5)
        self.assertEqual(cleanups[0]["status"], "PARTIAL")

    def test_delete_rejects_blank_request_id(self) -> None:
        self._create_build("build-ok")
        response = self.client.post(
            "/api/builds/batch-delete",
            json={
                "build_ids": ["build-ok"],
                "request_id": "   ",
                "accept_delete": True,
            },
        )
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["error"]["code"], "INVALID_REQUEST_ID")
        self.assertIsNotNone(self.store.get_build("build-ok"))

    def test_delete_reports_missing_ids(self) -> None:
        response = self._delete(["build-missing"])
        self.assertEqual(response.status_code, 404, response.text)
        detail = response.json()["error"]
        self.assertEqual(detail["code"], "BUILD_NOT_FOUND")
        self.assertEqual(detail["details"]["missing"], ["build-missing"])

    def test_preview_rejects_path_like_ids(self) -> None:
        response = self._preview(["../outside"])
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["error"]["code"], "INVALID_BUILD_IDS")

    def test_preview_rejects_empty_ids(self) -> None:
        response = self._preview([])
        self.assertEqual(response.status_code, 400, response.text)
        self.assertEqual(response.json()["error"]["code"], "INVALID_BUILD_IDS")

    def test_delete_does_not_follow_record_workspace_outside_builds_root(self) -> None:
        outside = self.root / "outside"
        outside.mkdir()
        marker = outside / "marker.txt"
        marker.write_text("keep", encoding="utf-8")
        self._create_build("build-ok", workspace_path=outside)

        response = self._delete(["build-ok"])

        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(marker.exists())
        self.assertFalse((self.out / "builds" / "build-ok").exists())


if __name__ == "__main__":
    unittest.main()
