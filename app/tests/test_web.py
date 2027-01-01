from __future__ import annotations

import base64
import gzip
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from dataclasses import replace
from functools import cached_property
from pathlib import Path
from unittest import mock

from fastapi import FastAPI
from fastapi.testclient import TestClient

from ecom_crawler.runtime.identity import frontend_info
from ecom_crawler.runtime.models import SiteRule, Task, WorkItem
from ecom_crawler.runtime.storage_scan import sqlite_bytes
from ecom_crawler.runtime.store import TaskStore, backup_ledger
from ecom_crawler.web.access import (
    SETTING_DEV_NO_AUTH,
    SETTING_LAN_ENABLED,
    SETTING_TOKEN,
)
from ecom_crawler.web.app import (
    FRONTEND_DIST_DIR,
    create_app,
)
from ecom_crawler.web.schemas import Limits
from ecom_crawler.web.task_views import _result_validity

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def basic_auth(token: str) -> dict[str, str]:
    return {
        "Authorization": "Basic "
        + base64.b64encode(f"ecom:{token}".encode()).decode()
    }


def make_task(
    task_id: str,
    state: str = "FINISHED",
    task_type: str = "product",
    site_key: str | None = None,
) -> Task:
    return Task(
        task_id=task_id,
        plan_id="fixture-web",
        plan_version="1.0.0",
        task_type=task_type,
        state=state,
        outcome="COMPLETED" if state == "FINISHED" else None,
        stop_reason="NATURAL_END" if state == "FINISHED" else None,
        site_key=site_key,
    )


def _seed_ledger(store: TaskStore) -> None:
    store.create_task(make_task("task-1"))
    for index, state in enumerate(("DONE", "DONE", "FAILED")):
        store.add_item(
            WorkItem(
                task_id="task-1",
                item_id=f"p-{index}",
                item_type="product",
                url=f"https://fixture.test/p{index}.html",
                normalized_url=f"https://fixture.test/p{index}.html",
                state=state,
                stage="product",
                parent_url=(
                    "https://fixture.test/c/1"
                    if index < 2
                    else "https://fixture.test/sitemap.xml"
                ),
                discovered_from="listing" if index < 2 else "sitemap",
            )
        )
    store.add_item(
        WorkItem(
            task_id="task-1",
            item_id="nav-1",
            item_type="navigation",
            url="https://fixture.test/",
            normalized_url="https://fixture.test/",
            state="DONE",
            stage="discover",
            discovered_from="listing",
        )
    )


class WebApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Snapshot through SQLite so the fixture includes any outstanding WAL pages.
        # Only immutable bytes survive the temporary directory.
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            store = TaskStore(root / "seed.db")
            _seed_ledger(store)
            cls.ledger_bytes = backup_ledger(store.path, root / "snapshot.db").read_bytes()

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "tasks"
        self.db_path.write_bytes(self.ledger_bytes)
        self.store = TaskStore(self.db_path)
        task_dir = self.out_root / "task-1"
        task_dir.mkdir(parents=True)
        (task_dir / "task-result.json").write_text(
            json.dumps(
                {
                    "counts": {
                        "discovered_urls": 2,
                        "valid_products": 1,
                        "excluded_products": 0,
                        "failed_products": 0,
                    },
                    "coverage": {"status": "KNOWN", "denominator": 2, "covered": 2},
                    "quality_exceptions": [{"field": "brand", "reason": "missing"}],
                }
            ),
            encoding="utf-8",
        )
        (task_dir / "products.csv").write_text("source_url,name\n", encoding="utf-8")
        (task_dir / "records.jsonl").write_text("{}\n", encoding="utf-8")
        (task_dir / "diagnostics").mkdir()
        (task_dir / "diagnostics" / "excluded.jsonl").write_text("", encoding="utf-8")
        (task_dir / "secret.txt").write_text("not exported\n", encoding="utf-8")

        self.rules_dir = self.root / "rules"
        self.rules_dir.mkdir()
        self.rule_source = (
            Path(__file__).parents[2]
            / "experiments"
            / "d03"
            / "familidoo"
            / "familidoo-d03.yaml"
        )
        shutil.copy(self.rule_source, self.rules_dir / "familidoo.yaml")

    @cached_property
    def app(self) -> FastAPI:
        return create_app(self.db_path, self.out_root, self.rules_dir)

    @cached_property
    def client(self) -> TestClient:
        return self._client_with(CLIENT_HEADERS)

    def _client_with(self, headers: dict[str, str]) -> TestClient:
        client = TestClient(self.app, headers=headers)
        self.addCleanup(client.close)
        return client

    def test_default_client_is_created_only_on_first_use(self) -> None:
        with mock.patch.object(self, "_client_with", wraps=self._client_with) as factory:
            first = self.client
            self.assertIs(first, self.client)
            factory.assert_called_once_with(CLIENT_HEADERS)
        other = self._client_with({"Host": "127.0.0.1:8765"})
        self.assertIs(other.app, first.app)
        self.assertNotIn("Origin", other.headers)
        self.assertEqual(first.headers["Origin"], CLIENT_HEADERS["Origin"])

    def test_startup_reads_one_settings_snapshot_per_app(self) -> None:
        self.store.set_setting(SETTING_DEV_NO_AUTH, "1")
        other_db = self.root / "other.db"
        with mock.patch.object(
            TaskStore, "get_settings", autospec=True, side_effect=TaskStore.get_settings
        ) as reads:
            first = create_app(self.db_path, self.out_root)
            second = create_app(other_db, self.root / "other")
        self.assertEqual(
            [call.args[0].path for call in reads.call_args_list], [self.db_path, other_db]
        )
        self.assertTrue(first.state.dev_no_auth_setting)
        self.assertFalse(second.state.dev_no_auth_setting)
        with (
            TestClient(first, headers=CLIENT_HEADERS) as first_client,
            TestClient(second, headers=CLIENT_HEADERS) as second_client,
        ):
            self.assertEqual(first_client.get("/api/health").json()["tasks"], 1)
            self.assertEqual(second_client.get("/api/health").json()["tasks"], 0)

    def test_health_and_read_only_index(self) -> None:
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        body = health.json()
        self.assertEqual(body["status"], "ok")
        self.assertIsInstance(body["pid"], int)
        self.assertEqual(body["port"], 8765)
        self.assertTrue(body["started_at"].endswith("Z"))
        self.assertEqual(len(body["instance_id"]), 12)
        self.assertEqual(len(body["code_fingerprint"]), 16)
        commit = body["git"]["commit"]
        self.assertTrue(commit is None or len(commit) == 40)
        self.assertIn(body["git"]["dirty"], (True, False, None))
        self.assertIn(body["frontend"]["kind"], {"react", "none"})
        self.assertIsInstance(body["frontend"]["mounted"], bool)
        self.assertNotIn("legacy_ui", body)
        self.assertEqual(self.client.get("/legacy").status_code, 404)
        self.assertEqual(self.client.get("/batch/").status_code, 404)
        self.assertEqual(self.client.get("/static/index.html").status_code, 404)
        if (FRONTEND_DIST_DIR / "index.html").is_file():
            index = self.client.get("/")
            self.assertEqual(index.status_code, 200)
            self.assertIn("采集", index.text)
            favicon = self.client.get("/favicon.svg")
            self.assertEqual(favicon.status_code, 200)
            assets = sorted((FRONTEND_DIST_DIR / "assets").glob("*.js"))
            if assets:
                asset = self.client.get(f"/assets/{assets[0].name}")
                self.assertEqual(asset.status_code, 200, asset.text)
        else:
            index = self.client.get("/", follow_redirects=False)
            self.assertEqual(index.status_code, 503)
            self.assertEqual(index.json()["error"]["code"], "UI_NOT_BUILT")

    def test_spa_paths_serve_shell_and_api_stays_json(self) -> None:
        dist = self.root / "frontend-spa"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<html>spa shell</html>", encoding="utf-8")
        (dist / "assets" / "app.js").write_text(
            "console.log('app')", encoding="utf-8"
        )
        with mock.patch("ecom_crawler.web.app.FRONTEND_DIST_DIR", dist), TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        ) as client:
            for path in (
                "/workbench",
                "/tasks/task-1",
                "/builds/build-1",
                "/models",
                "/settings",
                "/settings/runtime",
                "/login",
            ):
                response = client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertIn("spa shell", response.text)
                self.assertEqual(response.headers["cache-control"], "no-cache", path)

            asset = client.get("/assets/app.js")
            self.assertEqual(asset.status_code, 200, asset.text)
            self.assertEqual(asset.text, "console.log('app')")
            missing_asset = client.get("/assets/missing.js")
            self.assertEqual(missing_asset.status_code, 404)
            self.assertNotIn("spa shell", missing_asset.text)

            favicon = client.get("/favicon.ico")
            self.assertEqual(favicon.status_code, 404)
            self.assertNotIn("spa shell", favicon.text)

            for path in ("/next", "/next/", "/next/favicon.svg", "/next/assets/app.js"):
                response = client.get(path)
                self.assertEqual(response.status_code, 404, path)
                self.assertNotIn("spa shell", response.text)

            for path in ("/api", "/api/does-not-exist"):
                response = client.get(path)
                self.assertEqual(response.status_code, 404, path)
                self.assertTrue(
                    response.headers["content-type"].startswith("application/json"),
                    path,
                )
                self.assertNotIn("spa shell", response.text)

    def test_spa_deep_links_are_public_but_api_requires_session(self) -> None:
        token = "0123456789abcdef"
        dist = self.root / "frontend-spa-auth"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<html>spa shell</html>", encoding="utf-8")
        (dist / "assets" / "app.js").write_text(
            "console.log('app')", encoding="utf-8"
        )
        with mock.patch("ecom_crawler.web.app.FRONTEND_DIST_DIR", dist), TestClient(
            create_app(
                self.db_path,
                self.out_root,
                self.rules_dir,
                access_token=token,
            ),
            headers={"Host": "127.0.0.1:8765"},
        ) as client:
            for path in ("/workbench", "/tasks/task-1", "/settings"):
                response = client.get(path)
                self.assertEqual(response.status_code, 200, path)
                self.assertIn("spa shell", response.text)
                self.assertEqual(response.headers["cache-control"], "no-cache", path)
            self.assertEqual(client.get("/assets/app.js").status_code, 200)
            self.assertEqual(client.get("/api").status_code, 401)
            self.assertEqual(client.get("/api/tasks").status_code, 401)
            self.assertEqual(client.get("/api/does-not-exist").status_code, 401)

    def test_spa_deep_link_reports_ui_not_built_without_build(self) -> None:
        empty = self.root / "no-frontend"
        empty.mkdir()
        with mock.patch("ecom_crawler.web.app.FRONTEND_DIST_DIR", empty), TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        ) as client:
            response = client.get("/workbench")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()["error"]["code"], "UI_NOT_BUILT")

    def test_gzip_compresses_static_assets_and_json(self) -> None:
        dist = self.root / "frontend-gzip"
        (dist / "assets").mkdir(parents=True)
        (dist / "index.html").write_text("<html>gzip fixture</html>", encoding="utf-8")
        payload = "console.log('gzip fixture');\n" * 200
        (dist / "assets" / "large.js").write_bytes(payload.encode("utf-8"))
        gzip_headers = {**CLIENT_HEADERS, "Accept-Encoding": "gzip"}
        with mock.patch("ecom_crawler.web.app.FRONTEND_DIST_DIR", dist), TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        ) as client:
            with client.stream(
                "GET", "/assets/large.js", headers=gzip_headers
            ) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.get("content-encoding"), "gzip")
                self.assertIn(
                    "accept-encoding", response.headers.get("vary", "").lower()
                )
                raw = b"".join(response.iter_raw())
            self.assertEqual(gzip.decompress(raw).decode("utf-8"), payload)

            plain = client.get(
                "/assets/large.js",
                headers={**CLIENT_HEADERS, "Accept-Encoding": "identity"},
            )
            self.assertEqual(plain.status_code, 200)
            self.assertNotIn("content-encoding", plain.headers)
            self.assertEqual(plain.text, payload)

            api = client.get("/api/openapi.json", headers=gzip_headers)
            self.assertEqual(api.status_code, 200)
            self.assertEqual(api.headers.get("content-encoding"), "gzip")

    def test_health_frontend_identity_is_snapshot_at_startup(self) -> None:
        dist = self.root / "frontend-dist"
        dist.mkdir()
        index = dist / "index.html"
        index.write_text("<html>old</html>", encoding="utf-8")
        with mock.patch("ecom_crawler.web.app.FRONTEND_DIST_DIR", dist), TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        ) as client:
            first = client.get("/api/health").json()["frontend"]
            self.assertEqual(first["kind"], "react")
            self.assertTrue(first["mounted"])
            self.assertEqual(len(first["index_sha256"]), 16)
            index.write_text("<html>new</html>", encoding="utf-8")
            second = client.get("/api/health").json()["frontend"]
            self.assertEqual(second["index_sha256"], first["index_sha256"])
            self.assertNotEqual(frontend_info(dist)["sha256"], first["index_sha256"])

    def test_dev_identity_is_loopback_only_and_skips_auth(self) -> None:
        with TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir, access_token="secret"),
            headers=CLIENT_HEADERS,
            client=("127.0.0.1", 50000),
        ) as client:
            self.assertEqual(client.get("/api/health").status_code, 401)
            identity = client.get("/api/dev/identity")
            self.assertEqual(identity.status_code, 200)
            self.assertEqual(identity.json()["pid"], os.getpid())
            self.assertEqual(identity.json()["port"], 8765)

        with TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir, access_token="secret"),
            headers=CLIENT_HEADERS,
            client=("192.168.1.10", 50000),
        ) as remote:
            self.assertEqual(remote.get("/api/dev/identity").status_code, 404)

    def test_read_only_mode_rejects_writes_and_opens_ledger_read_only(self) -> None:
        app = create_app(
            self.db_path, self.out_root, self.rules_dir, read_only=True
        )
        self.assertTrue(app.state.read_only)
        self.assertFalse(app.state.worker_managed)
        self.assertIsNotNone(app.state.build_manager)
        self.assertTrue(app.state.build_manager.read_only)
        with TestClient(app, headers=CLIENT_HEADERS) as client:
            health = client.get("/api/health")
            self.assertEqual(health.status_code, 200, health.text)
            body = health.json()
            self.assertTrue(body["read_only"])
            self.assertEqual(body["worker"], "read-only")
            self.assertFalse(body["builds_available"])
            self.assertTrue(body["builds_readable"])
            build_config = client.get("/api/builds/config")
            self.assertEqual(build_config.status_code, 200, build_config.text)
            self.assertFalse(build_config.json()["available"])
            self.assertEqual(
                build_config.json()["unavailable_reason"], "read_only"
            )
            self.assertEqual(client.get("/api/builds").status_code, 200)
            created = client.post(
                "/api/workbench/tasks",
                json={"name": "blocked", "input_url": "https://blocked.example/"},
                headers=CLIENT_HEADERS,
            )
            self.assertEqual(created.status_code, 403, created.text)
            self.assertEqual(created.json()["error"]["code"], "READ_ONLY")
        store = TaskStore(self.db_path, read_only=True)
        with self.assertRaises(sqlite3.OperationalError):
            store.update_task("task-1", state="PAUSED")

    def test_read_only_mode_cannot_manage_worker(self) -> None:
        with self.assertRaises(ValueError):
            create_app(
                self.db_path,
                self.out_root,
                self.rules_dir,
                manage_worker=True,
                read_only=True,
            )

    def test_root_requires_frontend_build(self) -> None:
        missing = self.root / "missing-dist"
        with mock.patch("ecom_crawler.web.app.FRONTEND_DIST_DIR", missing):
            client = TestClient(
                create_app(self.db_path, self.out_root, self.rules_dir),
                headers=CLIENT_HEADERS,
            )
            index = client.get("/", follow_redirects=False)
            self.assertEqual(index.status_code, 503)
            self.assertEqual(index.json()["error"]["code"], "UI_NOT_BUILT")

    def test_limits_accept_unbounded_full_catalog(self) -> None:
        limits = Limits(
            max_urls=None,
            max_products=None,
            max_seconds=None,
            max_attempts=2,
        )
        self.assertIsNone(limits.max_urls)
        self.assertIsNone(limits.max_products)
        self.assertIsNone(limits.max_seconds)
        self.assertEqual(limits.max_attempts, 2)

    def test_service_keeps_wal_open_without_blocking_backup_or_checkpoint(self) -> None:
        wal = self.db_path.with_name("tasks.db-wal")
        app = create_app(self.db_path, self.out_root, self.rules_dir)
        self.assertFalse(wal.exists())
        with TestClient(app, headers=CLIENT_HEADERS) as client:
            created = client.post("/api/workbench/groups", json={"name": "test"})
            self.assertEqual(created.status_code, 201, created.text)
            node_id = created.json()["node"]["node_id"]
            self.assertTrue(wal.exists())
            self.assertGreater(wal.stat().st_size, 0)
            self.assertIsNotNone(self.store.get_workbench_node(node_id))
            snapshot = backup_ledger(self.db_path, self.root / "live.db")
            self.assertIsNotNone(TaskStore(snapshot, read_only=True).get_workbench_node(node_id))
            with self.store._connect() as connection:
                connection.execute("PRAGMA busy_timeout=0")
                result = connection.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                self.assertEqual(tuple(result), (0, 0, 0))
            self.assertTrue(wal.exists())
        self.assertFalse(wal.exists())
        self.assertIsNotNone(TaskStore(self.db_path).get_workbench_node(node_id))

    def test_service_releases_wal_on_startup_and_shutdown_errors(self) -> None:
        wal = self.db_path.with_name("tasks.db-wal")

        def fail() -> None:
            self.store.set_setting("test", "committed")
            self.assertTrue(wal.exists())
            raise RuntimeError("lifecycle failure")

        for method in ("reconcile", "shutdown"):
            with self.subTest(method=method):
                app = create_app(self.db_path, self.out_root, self.rules_dir)
                with (
                    mock.patch.object(app.state.build_manager, method, side_effect=fail),
                    self.assertRaisesRegex(RuntimeError, "lifecycle failure"),
                    TestClient(app),
                ):
                    self.assertEqual(method, "shutdown")
                self.assertFalse(wal.exists())

    def test_read_only_service_does_not_hold_ledger_open(self) -> None:
        app = create_app(self.db_path, self.out_root, self.rules_dir, read_only=True)
        with TestClient(app):
            self.store.set_setting("test", "external writer")
            self.assertFalse(self.db_path.with_name("tasks.db-wal").exists())

    def test_service_does_not_recreate_removed_ledger_at_startup(self) -> None:
        app = create_app(self.db_path, self.out_root, self.rules_dir)
        self.db_path.unlink()
        with self.assertRaises(sqlite3.OperationalError), TestClient(app):
            self.fail("unexpected startup with a missing ledger")
        self.assertFalse(self.db_path.exists())

    def test_ledger_closes_connections_if_initialization_fails(self) -> None:
        for opener in (self.store._connect, self.store.keep_wal_open):
            with self.subTest(opener=opener.__name__), mock.patch.object(sqlite3, "connect") as connect:
                handle = connect.return_value
                handle.execute.side_effect = sqlite3.OperationalError("failed pragma")
                with self.assertRaisesRegex(sqlite3.OperationalError, "failed pragma"), opener():
                    self.fail("failed connection was made available")
                handle.close.assert_called_once_with()

    def test_managed_worker_lifespan(self) -> None:
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            manage_worker=True,
        )
        with TestClient(app, headers=CLIENT_HEADERS) as client:
            health = client.get("/api/health").json()
            self.assertEqual(health["worker"], "managed")
            self.assertEqual(health["max_tasks"], 1)

    def test_task_detail_exposes_stop_evidence(self) -> None:
        result_path = self.out_root / "task-1" / "task-result.json"
        payload = json.loads(result_path.read_text(encoding="utf-8"))
        payload.update(
            {
                "stop_reason": "LANGUAGE_MISMATCH",
                "stop_detail": "expected language en-GB but page is fr",
                "stop_detail_code": "language_mismatch",
                "stop_evidence": {
                    "code": "language_mismatch",
                    "kind": "language",
                    "abandoned": True,
                },
                "language_check": {
                    "status": "mismatch",
                    "expected": "en-GB",
                    "actual": "fr",
                    "suggested_url": "https://fixture.test/en/",
                },
            }
        )
        result_path.write_text(json.dumps(payload), encoding="utf-8")
        self.store.update_task(
            "task-1",
            state="FINISHED",
            outcome="FAILED",
            stop_reason="LANGUAGE_MISMATCH",
        )
        response = self.client.get("/api/tasks/task-1")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["stop_detail_code"], "language_mismatch")
        self.assertEqual(body["stop_evidence"]["kind"], "language")
        self.assertEqual(body["language_check"]["actual"], "fr")
        self.assertEqual(
            body["stop_detail"], "expected language en-GB but page is fr"
        )

    def test_list_detail_and_filters(self) -> None:
        payload = self.client.get("/api/tasks").json()
        self.assertEqual(payload["total"], 1)
        task = payload["items"][0]
        self.assertEqual(task["task_id"], "task-1")
        self.assertEqual(task["counts"]["valid_products"], 1)
        self.assertEqual(task["coverage"]["status"], "KNOWN")
        self.assertEqual(len(task["quality_exceptions"]), 1)
        self.assertEqual(task["result_validity"], "UNKNOWN")
        self.assertFalse(task["result_exportable"])

        self.assertEqual(self.client.get("/api/tasks?state=FINISHED").json()["total"], 1)
        self.assertEqual(self.client.get("/api/tasks?state=RUNNING").json()["total"], 0)
        self.assertEqual(self.client.get("/api/tasks?task_type=discovery").json()["total"], 0)

        detail = self.client.get("/api/tasks/task-1")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["plan_id"], "fixture-web")
        self.assertEqual(self.client.get("/api/tasks/missing").status_code, 404)

    def test_result_validity_read_model(self) -> None:
        active = SiteRule(
            site_key="fixture-web",
            rule_id="fixture-web",
            rule_version="1.0.0",
            sha256="a" * 64,
            path="rules/fixture.yaml",
        )
        base = make_task("validity-1")
        current = replace(base, rule_sha256="a" * 64)
        self.assertEqual(_result_validity(current, active)[0], "CURRENT")
        self.assertEqual(
            _result_validity(replace(current, rule_sha256="b" * 64), active)[0],
            "STALE_RULE",
        )
        self.assertEqual(
            _result_validity(replace(current, outcome="PARTIAL"), active)[0],
            "PARTIAL",
        )
        self.assertEqual(
            _result_validity(
                replace(current, state="CANCELLED", outcome="CANCELLED"), active
            )[0],
            "CANCELLED",
        )
        self.assertEqual(
            _result_validity(replace(current, outcome="FAILED"), active)[0],
            "FAILED",
        )
        self.assertEqual(
            _result_validity(
                replace(current, results_cleared_at="2026-11-29T00:00:00Z"), active
            )[0],
            "PURGED",
        )
        self.assertEqual(
            _result_validity(
                replace(current, state="RUNNING", outcome=None), active
            )[0],
            "PENDING",
        )
        self.assertEqual(
            _result_validity(replace(current, rule_sha256=None), active)[0],
            "UNKNOWN",
        )
        self.assertEqual(_result_validity(current, None)[0], "UNKNOWN")

    def test_live_task_counts_use_canonical_keys(self) -> None:
        self.store.create_task(make_task("task-running", state="RUNNING"))
        for index, state in enumerate(
            ("DONE", "PENDING", "IN_FLIGHT", "EXCLUDED", "FAILED")
        ):
            self.store.add_item(
                WorkItem(
                    task_id="task-running",
                    item_id=f"running-product-{index}",
                    item_type="product",
                    url=f"https://fixture.test/live/{index}.html",
                    normalized_url=f"https://fixture.test/live/{index}.html",
                    state=state,
                    stage="product",
                )
            )
        self.store.add_item(
            WorkItem(
                task_id="task-running",
                item_id="running-nav",
                item_type="navigation",
                url="https://fixture.test/live",
                normalized_url="https://fixture.test/live",
                state="DONE",
                stage="discover",
            )
        )
        counts = self.client.get("/api/tasks/task-running").json()["counts"]
        self.assertEqual(counts["navigation_urls"], 1)
        self.assertEqual(counts["discovered_urls"], 6)
        self.assertEqual(counts["product_candidates"], 5)
        self.assertEqual(counts["pending_products"], 2)
        self.assertEqual(counts["in_flight_products"], 1)
        self.assertEqual(counts["processed_products"], 3)
        self.assertEqual(counts["valid_products"], 1)
        self.assertEqual(counts["excluded_products"], 1)
        self.assertEqual(counts["failed_products"], 1)
        self.assertEqual(counts["partial_description_products"], 0)
        self.assertEqual(counts["pending"], 2)
        self.assertEqual(counts["in_flight"], 1)
        self.assertEqual(counts["excluded"], 1)
        self.assertEqual(counts["failed"], 1)

        self.store.create_task(
            make_task(
                "task-discovery-running",
                state="RUNNING",
                task_type="discovery",
            )
        )
        for index, state in enumerate(("DONE", "PENDING", "EXCLUDED", "FAILED")):
            self.store.add_item(
                WorkItem(
                    task_id="task-discovery-running",
                    item_id=f"running-url-{index}",
                    item_type="product",
                    url=f"https://fixture.test/discovery/{index}.html",
                    normalized_url=f"https://fixture.test/discovery/{index}.html",
                    state=state,
                    stage="discover",
                )
            )
        self.store.add_item(
            WorkItem(
                task_id="task-discovery-running",
                item_id="discovery-nav",
                item_type="navigation",
                url="https://fixture.test/discovery",
                normalized_url="https://fixture.test/discovery",
                state="DONE",
                stage="discover",
            )
        )
        discovery = self.client.get(
            "/api/tasks/task-discovery-running"
        ).json()["counts"]
        self.assertEqual(discovery["navigation_urls"], 1)
        self.assertEqual(discovery["discovered_urls"], 5)
        self.assertEqual(discovery["url_candidates"], 4)
        self.assertEqual(discovery["pending_urls"], 1)
        self.assertEqual(discovery["valid_urls"], 1)
        self.assertEqual(discovery["excluded_urls"], 1)
        self.assertEqual(discovery["failed_urls"], 1)

    def test_list_filters_by_site(self) -> None:
        self.store.create_task(
            make_task("task-site-a", site_key="alpha.test")
        )
        self.store.create_task(
            make_task("task-site-b", site_key="beta.test", state="RUNNING")
        )

        by_site = self.client.get("/api/tasks?site_key=beta.test").json()
        self.assertEqual([item["task_id"] for item in by_site["items"]], ["task-site-b"])

        # Tasks created before site_key existed fall back to plan_id.
        fallback = self.client.get("/api/tasks?site_key=fixture-web").json()
        self.assertEqual([item["task_id"] for item in fallback["items"]], ["task-1"])

    def test_list_searches_site_and_task(self) -> None:
        self.store.create_task(
            make_task("task-search", site_key="search.test")
        )

        by_site = self.client.get("/api/tasks?q=search.test").json()
        self.assertEqual([item["task_id"] for item in by_site["items"]], ["task-search"])

        by_task = self.client.get("/api/tasks?q=task-search").json()
        self.assertEqual([item["task_id"] for item in by_task["items"]], ["task-search"])

        self.assertEqual(self.client.get("/api/tasks?q=missing").json()["total"], 0)
        self.assertEqual(
            self.client.get("/api/tasks?q=search&limit=1").json()["total"], 1
        )
        self.assertEqual(
            self.client.get("/api/tasks?q=").json()["total"],
            self.client.get("/api/tasks").json()["total"],
        )

    def test_list_sorts_by_requested_field(self) -> None:
        self.store.create_task(
            make_task("task-sort-b", site_key="beta.test", state="RUNNING")
        )
        self.store.create_task(
            make_task("task-sort-a", site_key="alpha.test", state="FINISHED")
        )

        by_task = self.client.get("/api/tasks?sort=task&order=asc").json()
        self.assertEqual(
            [item["site_key"] for item in by_task["items"]],
            ["alpha.test", "beta.test", "fixture-web"],
        )

        page = self.client.get(
            "/api/tasks?sort=task&order=asc&limit=1&offset=1"
        ).json()
        self.assertEqual(page["total"], 3)
        self.assertEqual([item["site_key"] for item in page["items"]], ["beta.test"])

        # task-1 is the only task with a result file and one valid product.
        by_results = self.client.get("/api/tasks?sort=results&order=desc").json()
        self.assertEqual(by_results["items"][0]["task_id"], "task-1")
        self.assertEqual(
            self.client.get("/api/tasks?sort=task&order=up").status_code,
            422,
        )

    def test_items_pagination(self) -> None:
        payload = self.client.get("/api/tasks/task-1/items?kind=product&limit=2").json()
        self.assertEqual(payload["total"], 3)
        self.assertEqual(len(payload["items"]), 2)
        second = self.client.get(
            "/api/tasks/task-1/items?kind=product&limit=2&offset=2"
        ).json()
        self.assertEqual(len(second["items"]), 1)
        urls = self.client.get("/api/tasks/task-1/items?kind=url").json()
        self.assertEqual(urls["total"], 1)
        self.assertEqual(urls["items"][0]["item_type"], "navigation")

    def test_items_state_and_order_filters(self) -> None:
        done = self.client.get(
            "/api/tasks/task-1/items?kind=product&state=DONE&order=desc"
        ).json()
        self.assertEqual(done["total"], 2)
        self.assertEqual(done["items"][0]["item_id"], "p-1")
        failed = self.client.get(
            "/api/tasks/task-1/items?kind=product&state=FAILED"
        ).json()
        self.assertEqual(failed["total"], 1)
        self.assertEqual(failed["items"][0]["item_id"], "p-2")

    def test_items_expose_discovery_source_and_filter(self) -> None:
        payload = self.client.get("/api/tasks/task-1/items?kind=product").json()
        self.assertEqual(
            payload["sources"],
            [
                {"source": "listing", "count": 2},
                {"source": "sitemap", "count": 1},
            ],
        )
        self.assertEqual(payload["items"][0]["discovered_from"], "listing")
        self.assertEqual(
            payload["items"][0]["parent_url"], "https://fixture.test/c/1"
        )

        filtered = self.client.get(
            "/api/tasks/task-1/items?kind=product&source=sitemap"
        ).json()
        self.assertEqual(filtered["total"], 1)
        self.assertEqual(filtered["items"][0]["item_id"], "p-2")
        self.assertEqual(filtered["items"][0]["discovered_from"], "sitemap")
        self.assertEqual(
            filtered["sources"],
            [
                {"source": "listing", "count": 2},
                {"source": "sitemap", "count": 1},
            ],
        )

        urls = self.client.get("/api/tasks/task-1/items?kind=url").json()
        self.assertEqual(urls["sources"], [{"source": "listing", "count": 1}])
        self.assertEqual(urls["items"][0]["discovered_from"], "listing")
        self.assertIsNone(urls["items"][0]["parent_url"])

    def test_items_can_include_full_description_from_export(self) -> None:
        csv_path = self.out_root / "task-1" / "products.csv"
        csv_path.write_text(
            "name,price_amount,price_currency,primary_image_url,description_html,"
            "category,brand,attributes,source_url\n"
            'Sample,6.45,EUR,,<p>Full description</p>,Textile,Fixture,'
            "Taille#S|M,https://fixture.test/p0.html\n",
            encoding="utf-8",
        )

        plain = self.client.get(
            "/api/tasks/task-1/items?kind=product&state=DONE"
        ).json()
        self.assertNotIn(
            "description_html",
            plain["items"][0]["result"].get("product_preview", {}),
        )

        enriched = self.client.get(
            "/api/tasks/task-1/items?kind=product&state=DONE&include_description=true"
        ).json()
        preview = enriched["items"][0]["result"]["product_preview"]
        self.assertEqual(preview["description_html"], "<p>Full description</p>")
        self.assertEqual(preview["attributes"], "Taille#S|M")

    def test_items_include_description_from_live_jsonl(self) -> None:
        self.store.create_task(make_task("running-1", state="RUNNING"))
        self.store.add_item(
            WorkItem(
                task_id="running-1",
                item_id="live-1",
                item_type="product",
                url="https://fixture.test/live.html",
                normalized_url="https://fixture.test/live.html",
                state="DONE",
                stage="product",
            )
        )
        task_dir = self.out_root / "running-1"
        task_dir.mkdir()
        (task_dir / "products.jsonl").write_text(
            json.dumps(
                {
                    "name": "Live sample",
                    "description_html": "<p>Live description</p>",
                    "attributes": "Taille#L",
                    "source_url": "https://fixture.test/live.html",
                }
            )
            + "\n",
            encoding="utf-8",
        )

        payload = self.client.get(
            "/api/tasks/running-1/items?kind=product&state=DONE&include_description=true"
        ).json()
        preview = payload["items"][0]["result"]["product_preview"]
        self.assertEqual(preview["description_html"], "<p>Live description</p>")
        self.assertEqual(preview["attributes"], "Taille#L")

    def test_items_match_query_item_to_canonical_product_row(self) -> None:
        self.store.add_item(
            WorkItem(
                task_id="task-1",
                item_id="p-query",
                item_type="product",
                url="https://fixture.test/query.html?stockcode=ABC",
                normalized_url="https://fixture.test/query.html?stockcode=ABC",
                state="DONE",
                stage="product",
                result={
                    "status": "valid",
                    "source_url": "https://fixture.test/query.html",
                    "product_preview": {
                        "name": "Query sample",
                        "description_status": "complete",
                    },
                },
            )
        )
        csv_path = self.out_root / "task-1" / "products.csv"
        csv_path.write_text(
            "name,price_amount,price_currency,primary_image_url,description_html,"
            "category,brand,attributes,source_url\n"
            'Query sample,6.45,EUR,,<p>Query description</p>,Textile,Fixture,'
            "Color#Red,https://fixture.test/query.html\n",
            encoding="utf-8",
        )

        by_canonical = self.client.get(
            "/api/tasks/task-1/items",
            params={
                "kind": "product",
                "state": "DONE",
                "include_description": "true",
                "source_url": "https://fixture.test/query.html",
            },
        ).json()
        self.assertEqual(by_canonical["total"], 1)
        preview = by_canonical["items"][0]["result"]["product_preview"]
        self.assertEqual(preview["description_html"], "<p>Query description</p>")
        self.assertEqual(preview["attributes"], "Color#Red")

        by_query = self.client.get(
            "/api/tasks/task-1/items",
            params={
                "kind": "product",
                "state": "DONE",
                "source_url": "https://fixture.test/query.html?stockcode=ABC",
            },
        ).json()
        self.assertEqual(by_query["total"], 1)
        self.assertEqual(by_query["items"][0]["item_id"], "p-query")

    def test_url_status_matches_csv_row_via_item_canonical_source(self) -> None:
        self.store.add_item(
            WorkItem(
                task_id="task-1",
                item_id="p-status-query",
                item_type="product",
                url="https://fixture.test/status-query.html?stockcode=ABC",
                normalized_url="https://fixture.test/status-query.html?stockcode=ABC",
                state="DONE",
                stage="product",
                result={
                    "status": "valid",
                    "source_url": "https://fixture.test/status-query.html",
                    "product_preview": {"name": "Status query sample"},
                },
            )
        )
        csv_path = self.out_root / "task-1" / "products.csv"
        csv_path.write_text(
            "name,price_amount,price_currency,source_url\n"
            "Status query sample,6.45,EUR,https://fixture.test/status-query.html\n",
            encoding="utf-8",
        )

        collected = self.client.get(
            "/api/tasks/task-1/url-status",
            params={
                "url": "https://fixture.test/status-query.html?stockcode=ABC"
            },
        ).json()
        self.assertEqual(collected["status"], "collected")
        self.assertEqual(collected["csv"]["match_total"], 1)
        self.assertEqual(collected["items"]["match_total"], 1)

        other_variant = self.client.get(
            "/api/tasks/task-1/url-status",
            params={
                "url": "https://fixture.test/status-query.html?stockcode=OTHER"
            },
        ).json()
        self.assertEqual(other_variant["status"], "not_found")

    def test_csv_preview_reads_export_header_and_rows(self) -> None:
        csv_path = self.out_root / "task-1" / "products.csv"
        csv_path.write_text(
            "name,price_amount,price_currency,source_url\n"
            "Sample,6.45,EUR,https://fixture.test/p0.html\n",
            encoding="utf-8",
        )
        payload = self.client.get("/api/tasks/task-1/csv?limit=10").json()
        self.assertEqual(payload["source"], "products.csv")
        self.assertEqual(payload["total"], 1)
        self.assertEqual(payload["columns"][0], "name")
        self.assertEqual(payload["rows"][0]["name"], "Sample")
        self.assertFalse(payload["live"])

    def test_csv_preview_search_filter_sort_and_facets(self) -> None:
        csv_path = self.out_root / "task-1" / "products.csv"
        csv_path.write_text(
            "name,price_amount,price_currency,primary_image_url,description_html,"
            "category,brand,attributes,source_url\n"
            'Robe été,20,EUR,https://img.test/a.jpg,<p>Description longue</p>,'
            "Textile,MarqueA,,https://fixture.test/p0.html\n"
            'Écharpe,,EUR,,,Accessoires,MarqueB,Couleur#Rouge,'
            "https://fixture.test/p1.html\n"
            'Robe hiver,100,EUR,,<p>Court</p>,Textile,,,'
            "https://fixture.test/p2.html\n",
            encoding="utf-8",
        )

        payload = self.client.get(
            "/api/tasks/task-1/csv?limit=10&q=robe"
        ).json()
        self.assertEqual(payload["total"], 3)
        self.assertEqual(payload["matched_total"], 2)
        self.assertEqual(
            [row["name"] for row in payload["rows"]],
            ["Robe été", "Robe hiver"],
        )
        self.assertEqual(
            payload["facets"],
            {
                "missing_image": 2,
                "missing_price": 1,
                "missing_description": 1,
            },
        )

        accented = self.client.get(
            "/api/tasks/task-1/csv?field=name&q=echarpe"
        ).json()
        self.assertEqual(accented["matched_total"], 1)
        self.assertEqual(accented["rows"][0]["name"], "Écharpe")

        description = self.client.get(
            "/api/tasks/task-1/csv?field=description_html&q=description"
        ).json()
        self.assertEqual(description["matched_total"], 1)

        missing = self.client.get(
            "/api/tasks/task-1/csv?missing=image,price"
        ).json()
        self.assertEqual(
            {row["name"] for row in missing["rows"]},
            {"Écharpe", "Robe hiver"},
        )

        price_asc = self.client.get(
            "/api/tasks/task-1/csv?sort=price_amount&order=asc"
        ).json()
        self.assertEqual(
            [row["name"] for row in price_asc["rows"]],
            ["Robe été", "Robe hiver", "Écharpe"],
        )

        page = self.client.get(
            "/api/tasks/task-1/csv?limit=1&offset=1&q=robe"
        ).json()
        self.assertEqual(page["matched_total"], 2)
        self.assertEqual([row["name"] for row in page["rows"]], ["Robe hiver"])

        invalid = self.client.get(
            "/api/tasks/task-1/csv?missing=price,unknown"
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(
            invalid.json()["error"]["code"], "INVALID_MISSING_FILTER"
        )

        invalid_sort = self.client.get(
            "/api/tasks/task-1/csv?sort=not_a_csv_field"
        )
        self.assertEqual(invalid_sort.status_code, 400)
        self.assertEqual(
            invalid_sort.json()["error"]["code"], "INVALID_SORT"
        )

    def test_csv_preview_searches_live_jsonl(self) -> None:
        self.store.create_task(make_task("running-csv", state="RUNNING"))
        task_dir = self.out_root / "running-csv"
        task_dir.mkdir()
        (task_dir / "products.jsonl").write_text(
            "\n".join(
                [
                    json.dumps(
                        {
                            "name": "Robe live",
                            "price_amount": 20,
                            "price_currency": "EUR",
                            "source_url": "https://fixture.test/live-1.html",
                            "description_html": "<p>Description live</p>",
                        }
                    ),
                    json.dumps(
                        {
                            "name": "Écharpe live",
                            "price_amount": 10,
                            "price_currency": "EUR",
                            "source_url": "https://fixture.test/live-2.html",
                            "description_html": "",
                        }
                    ),
                ]
            )
            + "\n",
            encoding="utf-8",
        )

        payload = self.client.get(
            "/api/tasks/running-csv/csv?q=echarpe&field=name"
        ).json()
        self.assertEqual(payload["source"], "products.jsonl")
        self.assertTrue(payload["live"])
        self.assertEqual(payload["matched_total"], 1)
        self.assertEqual(payload["rows"][0]["name"], "Écharpe live")
        self.assertEqual(payload["facets"]["missing_description"], 1)

    def test_url_status_reports_csv_matches_and_normalization(self) -> None:
        csv_path = self.out_root / "task-1" / "products.csv"
        csv_path.write_text(
            "name,price_amount,price_currency,source_url\n"
            "Sample,6.45,EUR,https://fixture.test/p0.html\n",
            encoding="utf-8",
        )

        payload = self.client.get(
            "/api/tasks/task-1/url-status?url=HTTPS%3A%2F%2FFIXTURE.TEST%2Fp0.html%23details"
        ).json()
        self.assertEqual(payload["status"], "collected")
        self.assertEqual(payload["normalized_url"], "https://fixture.test/p0.html")
        self.assertIn("url_normalized", payload["notes"])
        self.assertEqual(payload["csv"]["match_total"], 1)
        self.assertEqual(payload["csv"]["matches"][0]["name"], "Sample")
        self.assertEqual(payload["items"]["match_total"], 1)
        self.assertEqual(payload["items"]["matches"][0]["state"], "DONE")

        slash = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fp0.html%2F"
        ).json()
        self.assertEqual(slash["status"], "collected")
        self.assertEqual(slash["csv"]["match_total"], 1)

        invalid = self.client.get(
            "/api/tasks/task-1/url-status?url=ftp%3A%2F%2Ffixture.test%2Fp0"
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.json()["error"]["code"], "INVALID_URL")

    def test_url_status_distinguishes_failed_excluded_pending_and_missing(self) -> None:
        self.store.add_item(
            WorkItem(
                task_id="task-1",
                item_id="p-excluded",
                item_type="product",
                url="https://fixture.test/excluded.html",
                normalized_url="https://fixture.test/excluded.html",
                state="EXCLUDED",
                stage="product",
                result={"reasons": ["zero_or_missing_price"]},
            )
        )
        self.store.add_item(
            WorkItem(
                task_id="task-1",
                item_id="p-pending",
                item_type="product",
                url="https://fixture.test/pending.html",
                normalized_url="https://fixture.test/pending.html",
                state="PENDING",
                stage="product",
            )
        )

        failed = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fp2.html"
        ).json()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["items"]["matches"][0]["state"], "FAILED")

        excluded = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fexcluded.html"
        ).json()
        self.assertEqual(excluded["status"], "excluded")
        self.assertEqual(
            excluded["items"]["matches"][0]["reasons"],
            ["zero_or_missing_price"],
        )

        pending = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fpending.html"
        ).json()
        self.assertEqual(pending["status"], "pending")

        done_without_row = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fp0.html"
        ).json()
        self.assertEqual(done_without_row["status"], "done_without_row")
        self.assertEqual(done_without_row["csv"]["match_total"], 0)

        not_found = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fabsent.html"
        ).json()
        self.assertEqual(not_found["status"], "not_found")

    def test_url_status_reports_cleared_components(self) -> None:
        self.store.mark_task_components(
            ["task-1"], components=["results.csv"]
        )
        cleared_results = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fp2.html"
        ).json()
        self.assertEqual(cleared_results["status"], "failed")
        self.assertFalse(cleared_results["csv"]["available"])
        self.assertIn("results_cleared", cleared_results["notes"])

        self.store.mark_task_components(
            ["task-1"],
            components=[
                "process.logs",
                "process.products",
                "process.requests",
                "process.progress",
                "process.cache",
            ],
        )
        unavailable = self.client.get(
            "/api/tasks/task-1/url-status?url=https%3A%2F%2Ffixture.test%2Fp2.html"
        ).json()
        self.assertEqual(unavailable["status"], "unavailable")
        self.assertFalse(unavailable["items"]["available"])
        self.assertIn("details_cleared", unavailable["notes"])

    def test_export_zip_uses_allowlist(self) -> None:
        self.store.update_task(
            "task-1",
            site_key="fixture.test",
            started_at="2026-12-03T10:00:00Z",
        )
        response = self.client.get("/api/tasks/task-1/export")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/zip")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            names = set(archive.namelist())
            export_manifest = json.loads(archive.read("export.json"))
        self.assertEqual(
            names,
            {
                "products.csv",
                "task-result.json",
                "records.jsonl",
                "diagnostics/excluded.jsonl",
                "export.json",
            },
        )
        self.assertNotIn("secret.txt", names)
        self.assertIn(
            'filename="fixture.test-20261203-100000Z-run.zip"',
            response.headers["content-disposition"],
        )
        self.assertEqual(export_manifest["result_validity"], "UNKNOWN")
        self.assertIn("历史对照", export_manifest["warning"])

    def test_export_requires_finished_task(self) -> None:
        self.store.create_task(make_task("running-1", state="RUNNING"))
        response = self.client.get("/api/tasks/running-1/export")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "EXPORT_NOT_READY")
        partial = self.client.get("/api/tasks/running-1/export?partial=true")
        self.assertEqual(partial.status_code, 404)

    def test_task_download_csv_and_summary(self) -> None:
        self.store.update_task(
            "task-1",
            site_key="fixture.test",
            started_at="2026-12-03T10:00:00Z",
        )
        csv_response = self.client.get("/api/tasks/task-1/download/csv")
        self.assertEqual(csv_response.status_code, 200)
        self.assertTrue(csv_response.headers["content-type"].startswith("text/csv"))
        self.assertIn(
            'filename="fixture.test-20261203-100000Z-products.csv"',
            csv_response.headers["content-disposition"],
        )
        self.assertEqual(csv_response.text.replace("\r\n", "\n"), "source_url,name\n")

        summary = self.client.get("/api/tasks/task-1/download/summary")
        self.assertEqual(summary.status_code, 200)
        self.assertIn(
            'filename="fixture.test-20261203-100000Z-summary.json"',
            summary.headers["content-disposition"],
        )
        self.assertEqual(summary.json()["counts"]["valid_products"], 1)

    def test_task_download_csv_renders_live_jsonl(self) -> None:
        self.store.create_task(make_task("running-1", state="RUNNING"))
        task_dir = self.out_root / "running-1"
        task_dir.mkdir(parents=True, exist_ok=True)
        (task_dir / "products.jsonl").write_text(
            json.dumps(
                {
                    "name": "Live sample",
                    "price_amount": 6.45,
                    "price_currency": "EUR",
                    "description_html": "<p>Live</p>",
                    "source_url": "https://fixture.test/live.html",
                }
            )
            + "\n",
            encoding="utf-8",
        )

        response = self.client.get("/api/tasks/running-1/download/csv")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.text.startswith("name,price_amount,"))
        self.assertIn("Live sample", response.text)
        self.assertIn("6.45", response.text)
        self.assertIn("https://fixture.test/live.html", response.text)

    def test_task_download_discovery_csv_uses_urls_name(self) -> None:
        discovery = make_task(
            "discovery-1",
            task_type="discovery",
            site_key="discovery.test",
        )
        discovery.started_at = "2026-12-03T11:00:00Z"
        self.store.create_task(discovery)
        task_dir = self.out_root / "discovery-1"
        task_dir.mkdir()
        (task_dir / "urls.csv").write_text("url\nhttps://example.test/\n", encoding="utf-8")

        response = self.client.get("/api/tasks/discovery-1/download/csv")

        self.assertEqual(response.status_code, 200)
        self.assertIn(
            'filename="discovery.test-20261203-110000Z-urls.csv"',
            response.headers["content-disposition"],
        )

    def test_task_download_rejects_cleared_results_and_discovery_jsonl(self) -> None:
        cleared = make_task("cleared-1")
        self.store.create_task(cleared)
        self.store.mark_task_components(["cleared-1"], components=["results.csv"])
        (self.out_root / "cleared-1").mkdir()
        response = self.client.get("/api/tasks/cleared-1/download/csv")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "RESULTS_CLEARED")

        self.store.create_task(make_task("discovery-1", task_type="discovery"))
        (self.out_root / "discovery-1").mkdir()
        response = self.client.get("/api/tasks/discovery-1/download/jsonl")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "DATA_NOT_AVAILABLE")

        recovering = make_task("recovering-1", state="CANCELLED")
        recovering.output = {"recovery_export_pending": True}
        self.store.create_task(recovering)
        (self.out_root / "recovering-1").mkdir()
        response = self.client.get("/api/tasks/recovering-1/download/csv")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "EXPORT_NOT_READY")

    def test_task_data_directory_is_local_only(self) -> None:
        response = self.client.get("/api/tasks/task-1/data-directory")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(
            Path(payload["path"]).resolve(), (self.out_root / "task-1").resolve()
        )
        self.assertTrue(payload["exists"])
        self.assertFalse(payload["openable"])
        self.assertIn("仅能在运行服务的主机上打开", payload["reason"])

        opened = self.client.post("/api/tasks/task-1/open-directory")
        self.assertEqual(opened.status_code, 403)
        self.assertEqual(opened.json()["error"]["code"], "LOCAL_ONLY")

    def test_task_data_directory_opens_for_local_client(self) -> None:
        with mock.patch(
            "ecom_crawler.web.tasks_api._is_loopback_client", return_value=True
        ), mock.patch(
            "ecom_crawler.web.tasks_api._open_directory_in_file_manager"
        ) as opener:
            response = self.client.post("/api/tasks/task-1/open-directory")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["opened"])
        opener.assert_called_once()

    def _first_rule(
        self, client: TestClient, *, headers: dict[str, str] | None = None
    ) -> dict:
        response = client.get("/api/rules", headers=headers)
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["configured"])
        self.assertTrue(payload["items"])
        return payload["items"][0]

    def test_rules_catalog_and_create_idempotency(self) -> None:
        rules = self.client.get("/api/rules")
        self.assertEqual(rules.status_code, 200)
        payload = rules.json()
        self.assertTrue(payload["configured"])
        rule = payload["items"][0]
        self.assertTrue(rule["valid"])
        self.assertIn("product", rule["task_types"])
        self.assertNotIn(":\\\\", rule["path"])

        body = {
            "request_id": "req-1",
            "rule_id": rule["rule_id"],
            "rule_version": rule["rule_version"],
            "task_type": "product",
            "limits": {"max_products": 6, "max_seconds": 30, "max_attempts": 1},
        }
        created = self.client.post("/api/tasks", json=body)
        self.assertEqual(created.status_code, 201)
        first = created.json()
        self.assertTrue(first["created"])
        task_id = first["task"]["task_id"]
        self.assertRegex(
            task_id,
            r"^web-familidoo\.fr-\d{8}-\d{6}-[0-9a-f]{6}$",
        )
        self.assertEqual(first["task"]["state"], "DRAFT")
        self.assertIsNotNone(first["task"]["market"])

        replay = self.client.post("/api/tasks", json=body)
        self.assertEqual(replay.status_code, 200)
        self.assertFalse(replay.json()["created"])
        self.assertEqual(replay.json()["task"]["task_id"], task_id)

        conflict_body = dict(body)
        conflict_body["limits"] = {"max_products": 3}
        conflict = self.client.post("/api/tasks", json=conflict_body)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["error"]["code"], "CONFLICT")

        start = self.client.post(f"/api/tasks/{task_id}/start")
        self.assertEqual(start.status_code, 202)
        self.assertEqual(start.json()["state"], "QUEUED")
        pause = self.client.post(f"/api/tasks/{task_id}/pause")
        self.assertEqual(pause.status_code, 202)
        self.assertEqual(pause.json()["state"], "PAUSED")
        resume = self.client.post(f"/api/tasks/{task_id}/resume")
        self.assertEqual(resume.status_code, 202)
        self.assertEqual(resume.json()["state"], "QUEUED")
        cancel = self.client.post(f"/api/tasks/{task_id}/cancel")
        self.assertEqual(cancel.status_code, 202)
        self.assertEqual(cancel.json()["state"], "CANCELLED")

        archive = self.client.post(f"/api/tasks/{task_id}/archive")
        self.assertEqual(archive.status_code, 202)
        self.assertIsNotNone(archive.json()["archived_at"])
        default_list = self.client.get("/api/tasks").json()
        self.assertNotIn(task_id, [item["task_id"] for item in default_list["items"]])
        archived_list = self.client.get("/api/tasks?include_archived=true").json()
        self.assertIn(task_id, [item["task_id"] for item in archived_list["items"]])

        restore = self.client.post(f"/api/tasks/{task_id}/restore")
        self.assertEqual(restore.status_code, 202)
        self.assertIsNone(restore.json()["archived_at"])
        default_list = self.client.get("/api/tasks").json()
        self.assertIn(task_id, [item["task_id"] for item in default_list["items"]])

    def test_bulk_control_returns_per_item_results(self) -> None:
        self.store.create_task(make_task("task-bulk-pause", state="QUEUED"))

        paused = self.client.post(
            "/api/tasks/bulk/control",
            json={
                "action": "pause",
                "task_ids": ["task-bulk-pause", "task-1", "missing-task", "task-bulk-pause"],
            },
        )
        self.assertEqual(paused.status_code, 202, paused.text)
        payload = paused.json()
        self.assertEqual(payload["action"], "pause")
        self.assertEqual(payload["succeeded"], 1)
        self.assertEqual(payload["skipped"], 1)
        self.assertEqual(payload["failed"], 1)
        self.assertEqual(len(payload["items"]), 3)
        by_id = {item["task_id"]: item for item in payload["items"]}
        self.assertTrue(by_id["task-bulk-pause"]["ok"])
        self.assertEqual(by_id["task-bulk-pause"]["state"], "PAUSED")
        self.assertFalse(by_id["task-1"]["ok"])
        self.assertEqual(by_id["task-1"]["code"], "INVALID_STATE")
        self.assertEqual(by_id["missing-task"]["code"], "NOT_FOUND")

        resumed = self.client.post(
            "/api/tasks/bulk/control",
            json={"action": "resume", "task_ids": ["task-bulk-pause"]},
        )
        self.assertEqual(resumed.status_code, 202, resumed.text)
        self.assertEqual(resumed.json()["items"][0]["state"], "QUEUED")

        cancelled = self.client.post(
            "/api/tasks/bulk/control",
            json={"action": "cancel", "task_ids": ["task-bulk-pause"]},
        )
        self.assertEqual(cancelled.status_code, 202, cancelled.text)
        self.assertEqual(cancelled.json()["items"][0]["state"], "CANCELLED")

    def test_bulk_control_validates_action_and_ids(self) -> None:
        self.assertEqual(
            self.client.post(
                "/api/tasks/bulk/control",
                json={"action": "pause", "task_ids": []},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/tasks/bulk/control",
                json={"action": "archive", "task_ids": ["task-1"]},
            ).status_code,
            422,
        )
        self.assertEqual(
            self.client.post(
                "/api/tasks/bulk/control",
                json={"action": "pause", "task_ids": [f"task-{index}" for index in range(201)]},
            ).status_code,
            422,
        )

    def test_archive_running_task_is_rejected(self) -> None:
        rule = self._first_rule(self.client)
        body = {
            "request_id": "req-archive-running",
            "rule_id": rule["rule_id"],
            "rule_version": rule["rule_version"],
            "task_type": "product",
        }
        task_id = self.client.post("/api/tasks", json=body).json()["task"]["task_id"]
        self.client.post(f"/api/tasks/{task_id}/start")
        response = self.client.post(f"/api/tasks/{task_id}/archive")
        self.assertEqual(response.status_code, 409)

    def test_events_stream_snapshot_and_end(self) -> None:
        rule = self._first_rule(self.client)
        body = {
            "request_id": "req-events",
            "rule_id": rule["rule_id"],
            "rule_version": rule["rule_version"],
            "task_type": "product",
        }
        task_id = self.client.post("/api/tasks", json=body).json()["task"]["task_id"]
        self.client.post(f"/api/tasks/{task_id}/cancel")
        lines: list[str] = []
        with self.client.stream(
            "GET",
            f"/api/tasks/{task_id}/events",
            headers={**CLIENT_HEADERS, "Accept-Encoding": "gzip"},
        ) as response:
            self.assertEqual(response.status_code, 200)
            self.assertNotEqual(response.headers.get("content-encoding"), "gzip")
            for line in response.iter_lines():
                lines.append(line)
                if line == "event: end":
                    break
        text = "\n".join(lines)
        self.assertIn("event: snapshot", text)
        self.assertIn("event: end", text)

    def test_write_requires_same_origin_and_requested_with(self) -> None:
        rule = self._first_rule(self.client)
        body = {
            "request_id": "req-guard",
            "rule_id": rule["rule_id"],
            "rule_version": rule["rule_version"],
            "task_type": "product",
        }
        cross = self._client_with(
            {
                "Host": "127.0.0.1:8765",
                "Origin": "http://evil.test",
                "X-Requested-With": "XMLHttpRequest",
            }
        )
        response = cross.post("/api/tasks", json=body)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "FORBIDDEN")

        null_origin = self._client_with(
            {
                "Host": "127.0.0.1:8765",
                "Origin": "null",
                "X-Requested-With": "XMLHttpRequest",
            }
        )
        self.assertEqual(null_origin.post("/api/tasks", json=body).status_code, 403)

        missing_header = self._client_with(
            {
                "Host": "127.0.0.1:8765",
                "Origin": "http://127.0.0.1:8765",
            }
        )
        self.assertEqual(missing_header.post("/api/tasks", json=body).status_code, 403)

        bad_host = self._client_with(
            {
                "Host": "evil.test",
                "Origin": "http://127.0.0.1:8765",
                "X-Requested-With": "XMLHttpRequest",
            }
        )
        self.assertEqual(bad_host.get("/api/health").status_code, 403)

        read_only = self._client_with({"Host": "127.0.0.1:8765"})
        self.assertEqual(read_only.get("/api/health").status_code, 200)

        valid = self.client.post(
            "/api/tasks",
            json={**body, "request_id": "req-guard-ok"},
        )
        self.assertEqual(valid.status_code, 201)

    def test_lan_access_requires_basic_token_and_allowed_host(self) -> None:
        token = "0123456789abcdef"
        auth = {
            "Authorization": "Basic "
            + base64.b64encode(f"ecom:{token}".encode()).decode()
        }
        lan_headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
        )
        self.assertTrue(app.state.auth_required)
        self.assertFalse(hasattr(app.state, "access_token"))
        client = TestClient(app, headers=lan_headers)

        missing = client.get("/api/health")
        self.assertEqual(missing.status_code, 401)
        self.assertNotIn("www-authenticate", missing.headers)

        wrong = client.get(
            "/api/health",
            headers={
                "Authorization": "Basic "
                + base64.b64encode(b"ecom:wrong-token").decode()
            },
        )
        self.assertEqual(wrong.status_code, 401)

        self.assertEqual(client.get("/api/health", headers=auth).status_code, 200)

        denied = TestClient(
            app,
            headers={
                **lan_headers,
                **auth,
                "Host": "evil.test",
                "Origin": "http://evil.test",
            },
        )
        self.assertEqual(denied.get("/api/health").status_code, 403)

        rule = self._first_rule(client, headers=auth)
        body = {
            "request_id": "req-lan",
            "rule_id": rule["rule_id"],
            "rule_version": rule["rule_version"],
            "task_type": "product",
        }
        created = client.post("/api/tasks", json=body, headers=auth)
        self.assertEqual(created.status_code, 201, created.text)

        cross = client.post(
            "/api/tasks",
            json={**body, "request_id": "req-lan-cross"},
            headers={**auth, "Origin": "http://evil.test"},
        )
        self.assertEqual(cross.status_code, 403)

        events = client.get("/api/tasks/task-1/events", headers=auth)
        self.assertEqual(events.status_code, 200)
        self.assertIn("event: end", events.text)

        loopback = TestClient(
            create_app(
                self.db_path,
                self.out_root,
                self.rules_dir,
                access_token=token,
            ),
            headers={"Host": "127.0.0.1:8765", **auth},
        )
        self.assertEqual(loopback.get("/api/health").status_code, 200)

        with tempfile.TemporaryDirectory() as temporary:
            empty = Path(temporary)
            with self.assertRaises(ValueError):
                create_app(
                    empty / "tasks.db",
                    empty / "out",
                    self.rules_dir,
                    allowed_hosts={"192.168.1.20"},
                )

    def test_login_session_custom_key_and_logout(self) -> None:
        token = "0123456789abcdef"
        lan_headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        client = TestClient(app, headers=lan_headers)
        missing = client.get("/api/health")
        self.assertEqual(missing.status_code, 401)
        self.assertNotIn("www-authenticate", missing.headers)

        wrong = client.post("/api/auth/login", json={"key": "wrong"})
        self.assertEqual(wrong.status_code, 401)
        self.assertEqual(wrong.json()["error"]["code"], "INVALID_KEY")

        logged = client.post("/api/auth/login", json={"key": token})
        self.assertEqual(logged.status_code, 200, logged.text)
        cookie = logged.headers["set-cookie"]
        self.assertIn("ecom_session=", cookie)
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=lax", cookie)
        self.assertEqual(client.get("/api/health").status_code, 200)

        custom = client.post("/api/system/access/token", json={"token": "a"})
        self.assertEqual(custom.status_code, 200, custom.text)
        self.assertFalse(custom.json()["generated"])
        self.assertIsNone(custom.json()["token"])
        self.assertEqual(client.get("/api/health").status_code, 401)

        relogged = client.post("/api/auth/login", json={"key": "a"})
        self.assertEqual(relogged.status_code, 200, relogged.text)
        self.assertEqual(client.get("/api/health").status_code, 200)

        logged_out = client.post("/api/auth/logout")
        self.assertEqual(logged_out.status_code, 200)
        self.assertEqual(client.get("/api/health").status_code, 401)

    def test_dev_no_auth_bypasses_only_loopback_requests(self) -> None:
        token = "0123456789abcdef"
        lan_headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            dev_no_auth=True,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        loopback = TestClient(
            app,
            headers=CLIENT_HEADERS,
            client=("127.0.0.1", 50000),
        )
        self.assertEqual(loopback.get("/api/health").status_code, 200)
        server = loopback.get("/api/system").json()["server"]
        self.assertFalse(server["dev_no_auth_setting"])
        self.assertTrue(server["dev_no_auth_active"])
        self.assertTrue(server["dev_no_auth_forced"])

        wrong_host = TestClient(
            app,
            headers={**lan_headers},
            client=("127.0.0.1", 50000),
        )
        self.assertEqual(wrong_host.get("/api/health").status_code, 401)

        remote = TestClient(
            app,
            headers=lan_headers,
            client=("192.168.1.10", 50000),
        )
        self.assertEqual(remote.get("/api/health").status_code, 401)
        self.assertEqual(
            remote.get("/api/health", headers=basic_auth(token)).status_code,
            200,
        )

        forced = loopback.put(
            "/api/system/access/dev-no-auth",
            json={"enabled": False},
        )
        self.assertEqual(forced.status_code, 409, forced.text)
        self.assertEqual(forced.json()["error"]["code"], "DEV_MODE_FORCED")

    def test_dev_no_auth_setting_persists_and_rejects_remote_toggle(self) -> None:
        token = "0123456789abcdef"
        lan_headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        store = TaskStore(self.db_path)
        token_before = store.get_setting(SETTING_TOKEN)
        lan_before = store.get_setting(SETTING_LAN_ENABLED)
        loopback = TestClient(
            app,
            headers={**CLIENT_HEADERS, **basic_auth(token)},
            client=("127.0.0.1", 50000),
        )
        self.assertEqual(loopback.get("/api/health").status_code, 200)

        enabled = loopback.put(
            "/api/system/access/dev-no-auth",
            json={"enabled": True},
        )
        self.assertEqual(enabled.status_code, 200, enabled.text)
        access = enabled.json()["access"]
        self.assertTrue(access["dev_no_auth_setting"])
        self.assertTrue(access["dev_no_auth_active"])
        self.assertFalse(access["dev_no_auth_forced"])
        self.assertEqual(store.get_setting(SETTING_DEV_NO_AUTH), "1")
        self.assertEqual(store.get_setting(SETTING_TOKEN), token_before)
        self.assertEqual(store.get_setting(SETTING_LAN_ENABLED), lan_before)

        anonymous = TestClient(
            app,
            headers=CLIENT_HEADERS,
            client=("127.0.0.1", 50000),
        )
        self.assertEqual(anonymous.get("/api/health").status_code, 200)
        self.assertTrue(
            anonymous.get("/api/system").json()["server"]["dev_no_auth_active"]
        )

        remote = TestClient(
            app,
            headers={**lan_headers, **basic_auth(token)},
            client=("192.168.1.10", 50000),
        )
        rejected = remote.put(
            "/api/system/access/dev-no-auth",
            json={"enabled": False},
        )
        self.assertEqual(rejected.status_code, 403, rejected.text)
        self.assertEqual(
            rejected.json()["error"]["code"], "DEV_MODE_LOOPBACK_ONLY"
        )

        restored = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        restored_loopback = TestClient(
            restored,
            headers=CLIENT_HEADERS,
            client=("127.0.0.1", 50000),
        )
        self.assertEqual(restored_loopback.get("/api/health").status_code, 200)
        disabled = restored_loopback.put(
            "/api/system/access/dev-no-auth",
            json={"enabled": False},
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertFalse(disabled.json()["access"]["dev_no_auth_active"])
        self.assertEqual(restored_loopback.get("/api/health").status_code, 401)

    def test_login_rate_limit_locks_after_failures(self) -> None:
        token = "0123456789abcdef"
        headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        client = TestClient(app, headers=headers)
        for _ in range(5):
            response = client.post("/api/auth/login", json={"key": "wrong"})
            self.assertEqual(response.status_code, 401)
        blocked = client.post("/api/auth/login", json={"key": token})
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked.json()["error"]["code"], "TOO_MANY_ATTEMPTS")
        self.assertIn("retry-after", blocked.headers)

    def test_read_only_allows_login_but_blocks_key_changes(self) -> None:
        token = "0123456789abcdef"
        headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            read_only=True,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        client = TestClient(app, headers=headers)
        logged = client.post("/api/auth/login", json={"key": token})
        self.assertEqual(logged.status_code, 200, logged.text)
        self.assertEqual(client.get("/api/health").status_code, 200)
        changed = client.post("/api/system/access/token", json={"token": "a"})
        self.assertEqual(changed.status_code, 403)
        self.assertEqual(changed.json()["error"]["code"], "READ_ONLY")
        dev_mode = client.put(
            "/api/system/access/dev-no-auth",
            json={"enabled": True},
        )
        self.assertEqual(dev_mode.status_code, 403)
        self.assertEqual(dev_mode.json()["error"]["code"], "READ_ONLY")

    def test_spa_shell_is_public_but_api_requires_session(self) -> None:
        token = "0123456789abcdef"
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
        )
        client = TestClient(app, headers={"Host": "127.0.0.1:8765"})
        root = client.get("/", follow_redirects=False)
        self.assertNotEqual(root.status_code, 401)
        self.assertEqual(client.get("/api/health").status_code, 401)

    def test_custom_token_validation(self) -> None:
        token = "0123456789abcdef"
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
        )
        client = TestClient(app, headers={**CLIENT_HEADERS, **basic_auth(token)})
        for value in ("", "   ", "abc\ndef", "x" * 257):
            response = client.post("/api/system/access/token", json={"token": value})
            self.assertEqual(response.status_code, 400, value)
            self.assertEqual(response.json()["error"]["code"], "INVALID_ACCESS_KEY")
        accepted = client.post("/api/system/access/token", json={"token": "a"})
        self.assertEqual(accepted.status_code, 200, accepted.text)
        self.assertFalse(accepted.json()["generated"])
        self.assertIsNone(accepted.json()["token"])


        token = "0123456789abcdef"
        headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            read_only=True,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
        )
        self.assertEqual(
            TestClient(app, headers=headers).post("/api/tasks", json={}).status_code,
            401,
        )
        auth = {
            "Authorization": "Basic "
            + base64.b64encode(f"ecom:{token}".encode()).decode()
        }
        client = TestClient(app, headers={**headers, **auth})
        self.assertTrue(client.get("/api/health").json()["read_only"])
        rejected = client.post("/api/tasks", json={})
        self.assertEqual(rejected.status_code, 403)
        self.assertEqual(rejected.json()["error"]["code"], "READ_ONLY")

    def test_system_status_reports_access_and_resources(self) -> None:
        token = "0123456789abcdef"
        headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
            **basic_auth(token),
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
            serve_port=8765,
            access_urls=["http://192.168.1.20:8765/workbench"],
        )
        client = TestClient(app, headers=headers)
        body = client.get("/api/system").json()
        self.assertEqual(body["server"]["host"], "0.0.0.0")
        self.assertEqual(body["server"]["port"], 8765)
        self.assertTrue(body["server"]["lan_capable"])
        self.assertTrue(body["server"]["lan_enabled"])
        self.assertTrue(body["server"]["auth_required"])
        self.assertFalse(body["server"]["dev_no_auth_setting"])
        self.assertFalse(body["server"]["dev_no_auth_active"])
        self.assertFalse(body["server"]["dev_no_auth_forced"])
        self.assertEqual(body["server"]["session_ttl_seconds"], 30 * 24 * 60 * 60)
        self.assertEqual(
            body["server"]["urls"],
            ["http://192.168.1.20:8765/workbench"],
        )
        self.assertEqual(body["runtime"]["worker"], "external")
        self.assertGreaterEqual(body["work"]["tasks_total"], 1)
        self.assertGreater(body["storage"]["disk_total_bytes"], 0)
        self.assertIsInstance(body["runtime"]["threads"], int)
        resources = body["resources"]
        self.assertTrue(resources["available"])
        self.assertGreater(resources["memory_total_bytes"], 0)
        self.assertGreaterEqual(resources["memory_percent"], 0)
        self.assertLessEqual(resources["memory_percent"], 100)
        self.assertGreaterEqual(resources["process_rss_bytes"], 0)
        self.assertTrue(resources["sampled_at"].endswith("Z"))
        if resources["cpu_percent"] is not None:
            self.assertGreaterEqual(resources["cpu_percent"], 0)
            self.assertLessEqual(resources["cpu_percent"], 100)
            self.assertGreater(resources["cpu_window_ms"], 0)

    def test_system_metrics_reports_history_without_work_counts(self) -> None:
        app = create_app(self.db_path, self.out_root, self.rules_dir)
        client = TestClient(
            app,
            headers={"Host": "127.0.0.1:8765"},
            client=("127.0.0.1", 50000),
        )

        body = client.get("/api/system/metrics").json()

        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["started_at"].endswith("Z"))
        self.assertGreaterEqual(body["uptime_seconds"], 0)
        self.assertGreaterEqual(body["storage"]["disk_total_bytes"], 0)
        self.assertEqual(body["history"]["window_seconds"], 300)
        self.assertGreater(body["history"]["sample_interval_seconds"], 0)
        self.assertGreaterEqual(
            body["history"]["disk_sample_interval_seconds"],
            body["history"]["sample_interval_seconds"],
        )
        self.assertTrue(body["history"]["points"])
        point = body["history"]["points"][-1]
        self.assertTrue(point["sampled_at"].endswith("Z"))
        self.assertIn("cpu_percent", point)
        self.assertIn("memory_percent", point)
        self.assertIn("disk_percent", point)
        self.assertNotIn("work", body)

    def test_sqlite_size_ignores_sidecar_removed_between_checks(self) -> None:
        db_path = self.root / "size.db"
        db_path.write_bytes(b"x" * 4096)
        wal = Path(f"{db_path}-wal")
        real_is_file = Path.is_file
        real_stat = Path.stat

        def is_file(path: Path) -> bool:
            return True if path == wal else real_is_file(path)

        def stat(path: Path, *args: object, **kwargs: object) -> os.stat_result:
            if path == wal:
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        with (
            mock.patch.object(Path, "is_file", is_file),
            mock.patch.object(Path, "stat", stat),
        ):
            self.assertEqual(sqlite_bytes(db_path), 4096)

    def test_collection_slots_apply_on_restart_and_cli_overrides_saved_value(self) -> None:
        path = "/api/system/collection-slots"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db_path, out_root = root / "tasks.db", root / "out"
            with TestClient(create_app(db_path, out_root, manage_worker=True), headers=CLIENT_HEADERS) as client:
                runtime = client.get("/api/system").json()["runtime"]
                self.assertEqual(runtime["max_tasks"], 1)
                self.assertEqual(runtime["collection_slots"], {"next_start": 1, "source": "default"})
                for invalid in (0, -1, 2.5, True, "3", 2**53):
                    with self.subTest(invalid=invalid):
                        self.assertEqual(client.put(path, json={"max_tasks": invalid}).status_code, 422)
                saved = client.put(path, json={"max_tasks": 3})
                self.assertEqual(saved.status_code, 200, saved.text)
                runtime = client.get("/api/system").json()["runtime"]
                self.assertEqual(runtime["max_tasks"], 1)
                self.assertEqual(runtime["collection_slots"], {"next_start": 3, "source": "settings"})

            override = create_app(db_path, out_root, manage_worker=True, max_tasks=1)
            with TestClient(override, headers=CLIENT_HEADERS) as client:
                runtime = client.get("/api/system").json()["runtime"]
                self.assertEqual(runtime["collection_slots"], {"next_start": 1, "source": "cli"})
                self.assertEqual(client.put(path, json={"max_tasks": None}).status_code, 409)
            with TestClient(create_app(db_path, out_root, manage_worker=True), headers=CLIENT_HEADERS) as client:
                self.assertEqual(client.get("/api/health").json()["max_tasks"], 3)
                reset = client.put(path, json={"max_tasks": None})
                self.assertEqual(reset.json(), {"next_start": 1, "source": "default"})
                self.assertEqual(client.get("/api/health").json()["max_tasks"], 3)
            with TestClient(create_app(db_path, out_root, manage_worker=True), headers=CLIENT_HEADERS) as client:
                self.assertEqual(client.get("/api/health").json()["max_tasks"], 1)
            for read_only, status in ((False, 409), (True, 403)):
                preview = create_app(db_path, out_root, read_only=read_only)
                with TestClient(preview, headers=CLIENT_HEADERS) as client:
                    self.assertIsNone(client.get("/api/system").json()["runtime"]["collection_slots"])
                    self.assertEqual(client.put(path, json={"max_tasks": 2}).status_code, status)

    def test_build_slots_are_persisted_independently_of_collection_slots(self) -> None:
        path = "/api/system/build-slots"
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            rules = root / "rules"
            rules.mkdir()
            db_path = root / "tasks.db"
            app = create_app(db_path, root / "out", rules, manage_worker=True)
            with TestClient(app, headers=CLIENT_HEADERS) as client:
                self.assertEqual(client.get("/api/system").json()["runtime"]["max_builds"], 1)
                self.assertEqual(client.put(path, json={"max_tasks": 0}).status_code, 422)
                saved = client.put(path, json={"max_tasks": 2})
                self.assertEqual(saved.json(), {"next_start": 2, "source": "settings"})
                self.assertEqual(client.get("/api/system").json()["runtime"]["max_builds"], 1)
            restarted = create_app(db_path, root / "out", rules, manage_worker=True)
            with TestClient(restarted, headers=CLIENT_HEADERS) as client:
                runtime = client.get("/api/system").json()["runtime"]
                self.assertEqual((runtime["max_builds"], runtime["max_tasks"]), (2, 1))
            override = create_app(db_path, root / "out", rules, max_builds=1)
            with TestClient(override, headers=CLIENT_HEADERS) as client:
                self.assertEqual(
                    client.get("/api/system").json()["runtime"]["build_slots"],
                    {"next_start": 1, "source": "cli"},
                )
                self.assertEqual(client.put(path, json={"max_tasks": None}).status_code, 409)
            with TestClient(create_app(db_path, root / "out", rules), headers=CLIENT_HEADERS) as client:
                self.assertEqual(client.put(path, json={"max_tasks": None}).json(),
                                 {"next_start": 1, "source": "default"})
            preview = create_app(db_path, root / "out", rules, read_only=True)
            with TestClient(preview, headers=CLIENT_HEADERS) as client:
                self.assertEqual(client.put(path, json={"max_tasks": 2}).status_code, 403)

    def test_system_lan_toggle_persists_and_blocks_lan(self) -> None:
        token = "0123456789abcdef"
        lan_headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        loop_headers = {
            **CLIENT_HEADERS,
            **basic_auth(token),
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        lan_client = TestClient(
            app,
            headers={**lan_headers, **basic_auth(token)},
        )
        disabled = lan_client.put(
            "/api/system/access",
            json={"lan_enabled": False},
        )
        self.assertEqual(disabled.status_code, 200, disabled.text)
        self.assertFalse(disabled.json()["access"]["lan_enabled"])
        self.assertEqual(lan_client.get("/api/health").status_code, 403)

        loopback = TestClient(app, headers=loop_headers)
        self.assertEqual(loopback.get("/api/health").status_code, 200)

        restored = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        restored_lan = TestClient(
            restored,
            headers={**lan_headers, **basic_auth(token)},
        )
        self.assertEqual(restored_lan.get("/api/health").status_code, 403)
        restored_loop = TestClient(restored, headers=loop_headers)
        self.assertEqual(restored_loop.get("/api/health").status_code, 200)
        enabled = restored_loop.put(
            "/api/system/access",
            json={"lan_enabled": True},
        )
        self.assertEqual(enabled.status_code, 200, enabled.text)
        self.assertEqual(restored_lan.get("/api/health").status_code, 200)

    def test_system_token_rotation_invalidates_old_token(self) -> None:
        token = "0123456789abcdef"
        lan_headers = {
            "Host": "192.168.1.20:8765",
            "Origin": "http://192.168.1.20:8765",
            "X-Requested-With": "XMLHttpRequest",
        }
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        client = TestClient(
            app,
            headers={**lan_headers, **basic_auth(token)},
        )
        rotated = client.post("/api/system/access/token")
        self.assertEqual(rotated.status_code, 200, rotated.text)
        self.assertEqual(rotated.headers["cache-control"], "no-store")
        new_token = rotated.json()["token"]
        self.assertNotEqual(new_token, token)
        self.assertTrue(rotated.json()["generated"])
        self.assertTrue(rotated.json()["access"]["token_configured"])
        self.assertTrue(rotated.json()["access"]["token_updated_at"])
        self.assertEqual(client.get("/api/health").status_code, 401)
        self.assertEqual(
            client.get("/api/health", headers=basic_auth(new_token)).status_code,
            200,
        )

        restored = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            allowed_hosts={"192.168.1.20"},
            serve_host="0.0.0.0",
        )
        old_client = TestClient(
            restored,
            headers={**lan_headers, **basic_auth(token)},
        )
        new_client = TestClient(
            restored,
            headers={**lan_headers, **basic_auth(new_token)},
        )
        self.assertEqual(old_client.get("/api/health").status_code, 401)
        self.assertEqual(new_client.get("/api/health").status_code, 200)

    def test_system_access_requires_capability(self) -> None:
        token = "0123456789abcdef"
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            access_token=token,
        )
        client = TestClient(
            app,
            headers={**CLIENT_HEADERS, **basic_auth(token)},
        )
        response = client.put(
            "/api/system/access",
            json={"lan_enabled": True},
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "LAN_NOT_CAPABLE")
        rotated = client.post("/api/system/access/token")
        self.assertEqual(rotated.status_code, 200)
        self.assertTrue(rotated.json()["token"])

    def test_system_writes_rejected_in_read_only(self) -> None:
        token = "0123456789abcdef"
        app = create_app(
            self.db_path,
            self.out_root,
            self.rules_dir,
            read_only=True,
            access_token=token,
        )
        client = TestClient(
            app,
            headers={**CLIENT_HEADERS, **basic_auth(token)},
        )
        access = client.put(
            "/api/system/access",
            json={"lan_enabled": True},
        )
        self.assertEqual(access.status_code, 403)
        self.assertEqual(access.json()["error"]["code"], "READ_ONLY")
        rotated = client.post("/api/system/access/token")
        self.assertEqual(rotated.status_code, 403)
        self.assertEqual(rotated.json()["error"]["code"], "READ_ONLY")

    def test_non_loopback_without_token_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            with self.assertRaises(ValueError):
                create_app(
                    root / "tasks.db",
                    root / "out",
                    self.rules_dir,
                    serve_host="0.0.0.0",
                )

    def test_items_limit_is_bounded(self) -> None:
        self.assertEqual(
            self.client.get("/api/tasks/task-1/items?limit=200").status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/tasks/task-1/items?limit=201").status_code,
            422,
        )
        self.assertEqual(
            self.client.get("/api/tasks/task-1/items?limit=0").status_code,
            422,
        )

    def test_rule_lookup_rejects_path_traversal(self) -> None:
        rule = self._first_rule(self.client)
        body = {
            "request_id": "req-traversal",
            "rule_id": "../outside",
            "rule_version": rule["rule_version"],
            "task_type": "product",
        }
        response = self.client.post("/api/tasks", json=body)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "NOT_FOUND")

    def test_rule_catalog_skips_symlink_escape(self) -> None:
        outside = self.root / "outside.yaml"
        shutil.copy(self.rule_source, outside)
        link = self.rules_dir / "escape.yaml"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            self.skipTest("symlink creation is unavailable")
        payload = self.client.get("/api/rules").json()
        self.assertNotIn("escape.yaml", [item["path"] for item in payload["items"]])

    def test_not_found_does_not_leak_absolute_paths(self) -> None:
        response = self.client.get("/api/tasks/missing")
        self.assertEqual(response.status_code, 404)
        self.assertNotIn(str(self.root), response.text)


if __name__ == "__main__":
    unittest.main()
