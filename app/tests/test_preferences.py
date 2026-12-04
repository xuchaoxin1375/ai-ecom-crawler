from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from ecom_crawler.build_models import BuildModelPool
from ecom_crawler.preferences import (
    MAX_PREFERENCES_BYTES,
    PREFERENCES_SCHEMA,
    PREFERENCES_VERSION,
    PreferencesError,
    PreferencesValidationError,
    export_bundle,
    import_preferences,
    validate_bundle,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class FakeBuildManager:
    isolate_env = True
    model_pool_source = "settings"

    def __init__(
        self,
        refs: list[str] | None = None,
        default_ref: str | None = None,
        budget: dict[str, int] | None = None,
    ) -> None:
        self.model_pool = BuildModelPool(",".join(refs or []))
        self.model_pool.set_default(default_ref)
        self.budget = budget
        self.installed: BuildModelPool | None = None

    def onboarding_budget(self) -> tuple[dict[str, int] | None, bool]:
        return self.budget, self.budget is not None

    def install_model_pool(self, candidate: BuildModelPool) -> None:
        self.model_pool = candidate
        self.installed = candidate


class FakeApiBuildManager(FakeBuildManager):
    max_concurrent = 1
    reasoning_capture_enabled = False
    max_repair_rounds = 0
    model_pool_override = True

    def reconcile(self) -> None:
        pass

    def shutdown(self) -> None:
        pass


class PreferenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = TaskStore(self.root / "tasks.db")
        self.manager = FakeBuildManager(
            refs=["test/model#high", "other/model"],
            default_ref="test/model#high",
            budget={
                "max_seconds": 1200,
                "max_input_tokens": 400000,
                "max_output_tokens": 80000,
            },
        )
        self.store.set_setting("serve_token", "hashed-token")
        self.store.set_setting("serve_lan_enabled", "1")
        self.store.set_setting("worker_max_tasks", "3")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_export_contains_only_portable_sections(self) -> None:
        bundle, warnings = export_bundle(
            self.store, self.manager, app_version="0.1.0"
        )
        self.assertEqual(bundle["schema"], PREFERENCES_SCHEMA)
        self.assertEqual(bundle["version"], PREFERENCES_VERSION)
        self.assertEqual(bundle["app_version"], "0.1.0")
        self.assertEqual(
            set(bundle["sections"]),
            {
                "model_pool",
                "build_budget",
                "collection_policy",
                "preview_settings",
            },
        )
        self.assertEqual(
            bundle["sections"]["model_pool"],
            {
                "refs": ["test/model#high", "other/model"],
                "default_ref": "test/model#high",
            },
        )
        self.assertEqual(warnings, [])
        serialized = json.dumps(bundle)
        self.assertNotIn("hashed-token", serialized)
        self.assertNotIn("serve_lan_enabled", serialized)
        self.assertNotIn("worker_max_tasks", serialized)

    def test_validate_and_import_replace_only_selected_sections(self) -> None:
        self.store.set_setting("collection_policy", '{"formal_unlimited": false}')
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {
                "collection_policy": {
                    "formal_unlimited": True,
                    "formal_max_products": 50,
                    "formal_max_seconds": 600,
                    "default_per_domain_rps": 0.5,
                    "default_concurrency": 2,
                }
            },
        }
        validation = validate_bundle(
            bundle, ["collection_policy"], build_manager=self.manager
        )
        self.assertTrue(validation.valid, validation.errors)
        result = import_preferences(
            self.store,
            self.manager,
            bundle,
            ["collection_policy"],
            app_version="0.1.0",
            backup_dir=self.root / "backups",
        )
        self.assertEqual(result.applied, ["collection_policy"])
        self.assertTrue(result.backup.is_file())
        self.assertEqual(self.store.get_setting("serve_token"), "hashed-token")
        self.assertEqual(self.store.get_setting("worker_max_tasks"), "3")
        policy = json.loads(self.store.get_setting("collection_policy") or "{}")
        self.assertTrue(policy["formal_unlimited"])
        self.assertEqual(policy["formal_max_products"], 50)
        backup = json.loads(result.backup.read_text(encoding="utf-8"))
        self.assertFalse(
            backup["sections"]["collection_policy"]["formal_unlimited"]
        )
        restored = import_preferences(
            self.store,
            self.manager,
            backup,
            ["collection_policy"],
            backup_dir=self.root / "backups",
        )
        self.assertEqual(restored.applied, ["collection_policy"])
        restored_policy = json.loads(
            self.store.get_setting("collection_policy") or "{}"
        )
        self.assertFalse(restored_policy["formal_unlimited"])

    def test_import_model_pool_hot_applies_and_resets_health(self) -> None:
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {
                "model_pool": {
                    "refs": ["new/model#low"],
                    "default_ref": "new/model#low",
                }
            },
        }
        result = import_preferences(
            self.store,
            self.manager,
            bundle,
            ["model_pool"],
            backup_dir=self.root / "backups",
        )
        self.assertEqual(result.applied, ["model_pool"])
        self.assertIsNotNone(self.manager.installed)
        self.assertEqual(self.manager.model_pool.refs(), ["new/model#low"])
        self.assertEqual(self.manager.model_pool.default_ref, "new/model#low")
        self.assertEqual(self.manager.model_pool.snapshot_health(), {})
        self.assertEqual(self.store.get_setting("build_model_pool"), "new/model#low")

    def test_validation_rejects_forbidden_sections(self) -> None:
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {"access": {"token": "x"}},
        }
        validation = validate_bundle(
            bundle, ["model_pool"], build_manager=self.manager
        )
        self.assertFalse(validation.valid)
        self.assertEqual(validation.errors[0].code, "FORBIDDEN_SECTION")

    def test_validation_rejects_default_outside_pool(self) -> None:
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {
                "model_pool": {
                    "refs": ["test/model#high"],
                    "default_ref": "other/model#low",
                }
            },
        }
        validation = validate_bundle(
            bundle, ["model_pool"], build_manager=self.manager
        )
        self.assertFalse(validation.valid)
        self.assertEqual(validation.errors[0].section, "model_pool")

    def test_import_requires_build_manager_for_model_sections(self) -> None:
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {
                "model_pool": {"refs": ["test/model#high"], "default_ref": None}
            },
        }
        validation = validate_bundle(
            bundle,
            ["model_pool"],
            build_manager=None,
            model_available=False,
        )
        self.assertFalse(validation.valid)
        with self.assertRaises(PreferencesValidationError):
            import_preferences(
                self.store,
                None,
                bundle,
                ["model_pool"],
                model_available=False,
            )

    def test_import_rejects_read_only_store(self) -> None:
        read_only = TaskStore(self.root / "tasks.db", read_only=True)
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {"preview_settings": {"thumbnails_enabled": False}},
        }
        with self.assertRaises(PreferencesError):
            import_preferences(
                read_only,
                self.manager,
                bundle,
                ["preview_settings"],
            )

    def test_apply_settings_rolls_back_mid_transaction(self) -> None:
        with self.assertRaises(sqlite3.ProgrammingError):
            self.store.apply_settings({"first": "ok", "second": object()})
        self.assertIsNone(self.store.get_setting("first"))
        self.store.apply_settings({"first": "ok", "second": None})
        self.assertEqual(self.store.get_setting("first"), "ok")
        self.assertIsNone(self.store.get_setting("second"))

    def test_image_proxy_warns_about_device_network(self) -> None:
        bundle = {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "sections": {"image_proxy": {"mode": "direct", "proxy": None}},
        }
        validation = validate_bundle(
            bundle, ["image_proxy"], build_manager=self.manager
        )
        self.assertTrue(validation.valid)
        self.assertTrue(
            any(item.code == "DEVICE_RELATED" for item in validation.warnings)
        )


class PreferencesApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.store = TaskStore(self.db_path)
        self.store.set_setting("serve_token", "hashed-token")
        self.store.set_setting("preview_settings", '{"thumbnails_enabled": true}')
        self.client = TestClient(
            create_app(self.db_path, self.out_root),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(self.client.close)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _body(
        self,
        sections: dict,
        selected: list[str],
    ) -> dict:
        return {"bundle": {"schema": PREFERENCES_SCHEMA, "version": 1, "sections": sections}, "sections": selected}

    def test_snapshot_export_and_unavailable_model(self) -> None:
        snapshot = self.client.get("/api/system/preferences")
        self.assertEqual(snapshot.status_code, 200)
        body = snapshot.json()
        self.assertFalse(body["model_available"])
        self.assertNotIn("model_pool", body["bundle"]["sections"])
        self.assertTrue(
            any(item["code"] == "MODEL_UNAVAILABLE" for item in body["warnings"])
        )
        exported = self.client.get(
            "/api/system/preferences/export",
            params={"include": "collection_policy,preview_settings"},
        )
        self.assertEqual(exported.status_code, 200)
        self.assertIn("attachment", exported.headers["content-disposition"])
        payload = exported.json()
        self.assertNotIn("serve_token", json.dumps(payload))
        self.assertIn("collection_policy", payload["sections"])
        unavailable = self.client.get(
            "/api/system/preferences/export",
            params={"include": "model_pool"},
        )
        self.assertEqual(unavailable.status_code, 409)

    def test_validate_and_import_selected_sections(self) -> None:
        original_preview = self.store.get_setting("preview_settings")
        body = self._body(
            {
                "collection_policy": {
                    "formal_unlimited": True,
                    "formal_max_products": 50,
                    "formal_max_seconds": 600,
                    "default_per_domain_rps": 0.5,
                    "default_concurrency": 2,
                }
            },
            ["collection_policy"],
        )
        validation = self.client.post(
            "/api/system/preferences/validate", json=body
        )
        self.assertEqual(validation.status_code, 200)
        self.assertTrue(validation.json()["valid"])
        imported = self.client.post("/api/system/preferences/import", json=body)
        self.assertEqual(imported.status_code, 200)
        result = imported.json()
        self.assertEqual(result["applied"], ["collection_policy"])
        self.assertTrue(Path(result["backup"]).is_file())
        self.assertEqual(self.store.get_setting("serve_token"), "hashed-token")
        self.assertEqual(self.store.get_setting("preview_settings"), original_preview)
        policy = json.loads(self.store.get_setting("collection_policy") or "{}")
        self.assertEqual(policy["formal_max_products"], 50)

    def test_validate_reports_forbidden_and_missing_sections(self) -> None:
        forbidden = self.client.post(
            "/api/system/preferences/validate",
            json=self._body({"access": {"token": "x"}}, ["collection_policy"]),
        )
        self.assertEqual(forbidden.status_code, 200)
        self.assertFalse(forbidden.json()["valid"])
        codes = {item["code"] for item in forbidden.json()["errors"]}
        self.assertIn("FORBIDDEN_SECTION", codes)
        missing = self.client.post(
            "/api/system/preferences/validate",
            json=self._body({}, ["collection_policy"]),
        )
        self.assertEqual(missing.status_code, 200)
        self.assertFalse(missing.json()["valid"])
        self.assertEqual(missing.json()["errors"][0]["code"], "MISSING_SECTION")

    def test_import_read_only_rejected(self) -> None:
        read_only = TestClient(
            create_app(self.db_path, self.out_root, read_only=True),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(read_only.close)
        response = read_only.post(
            "/api/system/preferences/import",
            json=self._body(
                {"collection_policy": {"formal_unlimited": True}},
                ["collection_policy"],
            ),
        )
        self.assertEqual(response.status_code, 403)

    def test_invalid_json_and_oversize_rejected(self) -> None:
        invalid = self.client.post(
            "/api/system/preferences/validate",
            content=b"{",
            headers={**CLIENT_HEADERS, "Content-Type": "application/json"},
        )
        self.assertEqual(invalid.status_code, 400)
        huge = self.client.post(
            "/api/system/preferences/validate",
            content=b"x" * (MAX_PREFERENCES_BYTES + 1),
            headers={**CLIENT_HEADERS, "Content-Type": "application/json"},
        )
        self.assertEqual(huge.status_code, 413)

    def test_model_pool_export_and_import_with_manager(self) -> None:
        manager = FakeApiBuildManager(refs=["old/model#high"], default_ref="old/model#high")
        app = create_app(
            self.db_path,
            self.out_root,
            build_manager=manager,  # type: ignore[arg-type]
        )
        client = TestClient(app, headers=CLIENT_HEADERS)
        self.addCleanup(client.close)
        exported = client.get(
            "/api/system/preferences/export",
            params={"include": "model_pool,build_budget"},
        )
        self.assertEqual(exported.status_code, 200)
        self.assertEqual(
            exported.json()["sections"]["model_pool"]["refs"],
            ["old/model#high"],
        )
        body = self._body(
            {
                "model_pool": {
                    "refs": ["new/model#low"],
                    "default_ref": "new/model#low",
                }
            },
            ["model_pool"],
        )
        imported = client.post("/api/system/preferences/import", json=body)
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(manager.model_pool.refs(), ["new/model#low"])
        self.assertEqual(manager.model_pool.default_ref, "new/model#low")
        self.assertEqual(self.store.get_setting("build_model_pool"), "new/model#low")


if __name__ == "__main__":
    unittest.main()
