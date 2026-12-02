from __future__ import annotations

import hashlib
import io
import json
import shutil
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import yaml
from fastapi.testclient import TestClient

from ecom_crawler.runtime.batch import (
    parse_site_text,
    parse_sites,
    target_entry_mode,
    target_key,
)
from ecom_crawler.runtime.models import (
    Batch,
    BatchSite,
    BuildRecord,
    QualityFeedback,
    RuleVersion,
    SiteRule,
    Task,
    WorkbenchNode,
    WorkbenchTaskDef,
    utc_now,
)
from ecom_crawler.runtime.rule import RulePackage, load_rule
from ecom_crawler.runtime.store import RuleVersionError, TaskStore
from ecom_crawler.runtime.worker import Worker
from ecom_crawler.web.app import create_app
from tests.test_execution import RULE_TEMPLATE, fixture_server, product_html

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class SiteParsingTests(unittest.TestCase):
    def test_normalizes_urls_and_marks_duplicates(self) -> None:
        parsed = parse_sites(
            [
                "https://www.Example.fr/path?q=1",
                "example.fr",
                "not a site",
                "ftp://example.fr",
                "https://shop.example.fr/",
            ]
        )
        self.assertEqual(parsed[0].domain, "www.example.fr")
        self.assertEqual(parsed[0].site_key, "example.fr")
        self.assertIsNone(parsed[0].error)
        self.assertEqual(parsed[1].duplicate_of, "https://www.Example.fr/path?q=1")
        self.assertIn("空白", parsed[2].error or "")
        self.assertIn("http", parsed[3].error or "")
        self.assertEqual(parsed[4].site_key, "shop.example.fr")

    def test_parse_text_accepts_csv_first_column(self) -> None:
        text = "url,name\nhttps://a.example.fr/,A\nb.example.fr,B\n\n"
        self.assertEqual(
            parse_site_text(text),
            ["https://a.example.fr/", "b.example.fr"],
        )

    def test_invalid_hosts_are_not_treated_as_domains(self) -> None:
        for raw in ("", "localhost", "127.0.0.1", "http://", "https://a..fr"):
            parsed = parse_sites([raw])
            self.assertFalse(parsed[0].valid, raw)


class TargetEntryModeTests(unittest.TestCase):
    def _rule(
        self,
        sources: list[dict[str, str]],
        *,
        entry_url: str = "https://www.example.fr/fr/",
    ) -> RulePackage:
        return RulePackage(
            path=Path("rule.yaml"),
            raw={
                "rule_id": "rule",
                "rule_version": "v1",
                "kind": "declarative",
                "site": {
                    "entry_urls": [entry_url],
                    "allowed_origins": ["https://www.example.fr"],
                    "allowed_path_prefixes": ["/"],
                },
                "scope": {"include": [], "exclude": []},
                "discovery": {
                    "entry_url": entry_url,
                    "product_url_patterns": [r"^/fr/[^/]+/\d+-[^/]+\.html$"],
                    "sources": sources,
                },
                "fetch": {},
                "capabilities": {},
                "output": {},
            },
        )

    def test_directory_entry_accepts_entry_and_descendant_sources(self) -> None:
        entry = "https://www.example.fr/fr/"
        rule = self._rule(
            [
                {"type": "listing", "url": entry},
                {"type": "listing", "url": f"{entry}12-poussette"},
            ]
        )
        self.assertEqual(target_entry_mode(rule, entry), "catalog")

    def test_directory_entry_rejects_sources_outside_entry(self) -> None:
        entry = "https://www.example.fr/fr/"
        rule = self._rule(
            [
                {"type": "listing", "url": entry},
                {"type": "listing", "url": "https://www.example.fr/en/shop"},
            ]
        )
        self.assertIsNone(target_entry_mode(rule, entry))

    def test_directory_entry_rejects_missing_entry_source(self) -> None:
        entry = "https://www.example.fr/fr/"
        rule = self._rule(
            [{"type": "listing", "url": f"{entry}12-poussette"}]
        )
        self.assertIsNone(target_entry_mode(rule, entry))

    def test_product_entry_still_resolves_to_product(self) -> None:
        entry = "https://www.example.fr/fr/12-poussette/123-stroller.html"
        rule = self._rule([{"type": "entry_links", "url": entry}], entry_url=entry)
        self.assertEqual(target_entry_mode(rule, entry), "product")

    def test_root_entry_is_catalog(self) -> None:
        entry = "https://www.example.fr/fr/"
        rule = self._rule([{"type": "listing", "url": entry}])
        self.assertEqual(target_entry_mode(rule, None), "catalog")

    def test_sitemap_source_is_not_treated_as_exact_coverage(self) -> None:
        entry = "https://www.example.fr/fr/"
        rule = self._rule(
            [
                {"type": "listing", "url": entry},
                {"type": "sitemap", "url": f"{entry}sitemap.xml"},
            ]
        )
        self.assertIsNone(target_entry_mode(rule, entry))


class BatchStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = TaskStore(self.root / "tasks.db")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_formal_task_legacy_trial_limits_are_cleared_on_open(self) -> None:
        now = utc_now()
        for node_id, limits in (
            ("n-legacy-trial", {"max_urls": 100, "max_products": 20, "max_seconds": 180}),
            ("n-custom-budget", {"max_urls": 7, "max_products": 3, "max_seconds": 40}),
        ):
            self.store.create_workbench_task(
                WorkbenchNode(
                    node_id=node_id,
                    node_type="task",
                    name=node_id,
                    created_at=now,
                    updated_at=now,
                ),
                WorkbenchTaskDef(
                    node_id=node_id,
                    input_url="https://www.familidoo.fr/fr/",
                    domain="familidoo.fr",
                    site_key="familidoo.fr",
                    task_type="product",
                    collection_mode="formal",
                    rule_id="familidoo-fr-d03",
                    rule_version="2026.11.21-1",
                    rule_path="familidoo.yaml",
                    limits=limits,
                    created_at=now,
                    updated_at=now,
                ),
            )
        reopened = TaskStore(self.root / "tasks.db")
        legacy = reopened.get_workbench_task_def("n-legacy-trial")
        custom = reopened.get_workbench_task_def("n-custom-budget")
        assert legacy is not None and custom is not None
        self.assertEqual(legacy.limits, {})
        self.assertEqual(
            custom.limits,
            {"max_urls": 7, "max_products": 3, "max_seconds": 40},
        )

    def test_schema_contains_batch_objects_and_task_batch_id(self) -> None:
        connection = sqlite3.connect(self.root / "tasks.db")
        try:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            task_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(tasks)")
            }
            site_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(batch_sites)")
            }
            build_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(builds)")
            }
            batch_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(batches)")
            }
        finally:
            connection.close()
        self.assertIn("batches", tables)
        self.assertIn("batch_sites", tables)
        self.assertIn("builds", tables)
        self.assertNotIn("batch_folders", tables)
        self.assertIn("batch_id", task_columns)
        self.assertNotIn("folder_id", batch_columns)
        self.assertIn("proxy", site_columns)
        self.assertIn("proxy", build_columns)

    def test_old_batch_folder_schema_is_removed_on_open(self) -> None:
        self.store.create_batch(Batch(batch_id="b-legacy", name="Legacy"))
        with closing(sqlite3.connect(self.root / "tasks.db")) as connection:
            connection.execute("ALTER TABLE batches ADD COLUMN folder_id TEXT")
            connection.execute(
                "UPDATE batches SET folder_id = 'f-legacy' WHERE batch_id = 'b-legacy'"
            )
            connection.execute(
                "CREATE INDEX idx_batches_folder ON batches(folder_id)"
            )
            connection.execute(
                """
                CREATE TABLE batch_folders (
                    folder_id TEXT PRIMARY KEY,
                    parent_id TEXT,
                    name TEXT NOT NULL,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                "INSERT INTO batch_folders (folder_id, name, created_at, updated_at) "
                "VALUES ('f-legacy', 'Legacy folder', 'now', 'now')"
            )
            connection.commit()
        reopened = TaskStore(self.root / "tasks.db")
        batch = reopened.get_batch("b-legacy")
        self.assertIsNotNone(batch)
        self.assertEqual(batch.name, "Legacy")
        with closing(sqlite3.connect(self.root / "tasks.db")) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            batch_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(batches)")
            }
        self.assertNotIn("batch_folders", tables)
        self.assertNotIn("folder_id", batch_columns)

    def test_batch_crud_and_site_link(self) -> None:
        batch = Batch(batch_id="b-1", name="France", country="FR", market="FR")
        self.store.create_batch(batch)
        self.assertEqual(self.store.get_batch("b-1").name, "France")
        self.store.update_batch("b-1", note="note")
        self.assertEqual(self.store.get_batch("b-1").note, "note")

        site = BatchSite(
            batch_id="b-1",
            site_key="example.fr",
            domain="www.example.fr",
            input_value="https://www.example.fr/",
            readiness="ready",
            rule_id="rule-1",
            rule_version="1.0.0",
            rule_path="rule.yaml",
        )
        self.assertEqual(self.store.add_batch_sites([site]), 1)
        self.assertEqual(self.store.add_batch_sites([site]), 0)
        self.assertEqual(len(self.store.list_batch_sites("b-1")), 1)

        task = Task(
            task_id="task-batch",
            plan_id="rule-1",
            plan_version="1.0.0",
            task_type="product",
            state="DRAFT",
            batch_id="b-1",
        )
        self.assertTrue(
            self.store.create_task_for_site(task, site_key="example.fr")
        )
        self.assertFalse(
            self.store.create_task_for_site(task, site_key="example.fr")
        )
        self.assertEqual(self.store.get_task("task-batch").batch_id, "b-1")
        self.assertEqual(self.store.get_batch_site("b-1", "example.fr").task_id, "task-batch")
        self.assertEqual(len(self.store.list_batch_tasks("b-1")), 1)


class BatchApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "tasks"
        self.store = TaskStore(self.db_path)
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
        shutil.copy(
            Path(__file__).parents[2]
            / "experiments"
            / "d03"
            / "decohappy"
            / "decohappy-a08.yaml",
            self.rules_dir / "decohappy.yaml",
        )
        for filename, site_key in (
            ("familidoo.yaml", "familidoo.fr"),
            ("decohappy.yaml", "decohappy.com"),
        ):
            self._activate_fixture_rule(filename, site_key)
        self.client = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        )

    def _activate_fixture_rule(self, filename: str, site_key: str) -> None:
        path = self.rules_dir / filename
        rule = load_rule(path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        now = utc_now()
        self.store.create_rule_version(
            RuleVersion(
                rule_id=rule.rule_id,
                rule_version=rule.rule_version,
                sha256=digest,
                path=filename,
                status="active",
                activated_at=now,
                activated_by="test-fixture",
            )
        )
        self.store.upsert_site_rule(
            SiteRule(
                site_key=site_key,
                rule_id=rule.rule_id,
                rule_version=rule.rule_version,
                sha256=digest,
                path=filename,
                updated_at=now,
            )
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _create(self, **overrides: object) -> dict:
        body: dict = {
            "name": "法国手工纺织 2026-11",
            "country": "FR",
            "market": "FR",
            "language": "fr-FR",
            "category": "手工／纺织",
            "sites": [
                "https://www.familidoo.fr/fr/",
                "https://example-boutique.fr/",
                "not-a-domain",
                "ftp://example.fr",
                "familidoo.fr",
                "https://www.familidoo.fr/autre",
            ],
        }
        body.update(overrides)
        return self.client.post("/api/batches", json=body).json()

    def _bind_workbench_task(
        self,
        batch: dict,
        *,
        node_id: str,
        rule_version: str = "2026.11.21-1",
        rule_path: str = "familidoo.yaml",
        collection_mode: str = "formal",
        limits: dict | None = None,
    ) -> tuple[str, dict]:
        site = batch["sites"][0]
        now = utc_now()
        self.store.create_workbench_task(
            WorkbenchNode(
                node_id=node_id,
                node_type="task",
                name=node_id,
                created_at=now,
                updated_at=now,
            ),
            WorkbenchTaskDef(
                node_id=node_id,
                input_url=site["input_value"],
                domain=site["domain"],
                site_key=site["site_key"],
                batch_id=batch["batch_id"],
                market=batch["market"],
                task_type="product",
                collection_mode=collection_mode,
                rule_id="familidoo-fr-d03",
                rule_version=rule_version,
                rule_path=rule_path,
                limits=limits if limits is not None else {},
                created_at=now,
                updated_at=now,
            ),
        )
        return node_id, site

    def _add_familidoo_version(
        self, version: str, *, source_build_id: str | None = None,
    ) -> tuple[str, str]:
        payload = yaml.safe_load(
            (self.rules_dir / "familidoo.yaml").read_text(encoding="utf-8")
        )
        payload["rule_version"] = version
        payload["status"] = "candidate"
        target = self.rules_dir / f"familidoo-{version}.yaml"
        target.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        digest = hashlib.sha256(target.read_bytes()).hexdigest()
        self.store.create_rule_version(
            RuleVersion(
                rule_id=str(payload["rule_id"]),
                rule_version=version,
                sha256=digest,
                path=target.name,
                status="candidate",
                parent_version="2026.11.21-1",
                source_build_id=source_build_id,
            )
        )
        return target.name, digest

    def _switch_site_rule(
        self,
        version: str,
        digest: str,
        *,
        action: str,
        request_id: str,
    ) -> None:
        active = self.store.get_site_rule("familidoo.fr")
        self.store.activate_rule(
            site_key="familidoo.fr",
            rule_id="familidoo-fr-d03",
            rule_version=version,
            sha256=digest,
            expected_active_version=active.rule_version if active else None,
            expected_active_sha256=active.sha256 if active else None,
            request_id=request_id,
            action=action,
            actor="test",
        )

    def _candidate_only_batch(self) -> dict:
        payload = yaml.safe_load(
            (self.rules_dir / "familidoo.yaml").read_text(encoding="utf-8")
        )
        payload["rule_id"] = "candidate-only-fr"
        payload["rule_version"] = "1.0.0"
        payload["status"] = "candidate"
        payload["site"]["name"] = "Candidate only"
        payload["site"]["entry_urls"] = ["https://candidate-only.fr/"]
        payload["site"]["allowed_origins"] = ["https://candidate-only.fr"]
        payload["site"]["allowed_path_prefixes"] = ["/"]
        payload["discovery"]["entry_url"] = "https://candidate-only.fr/"
        (self.rules_dir / "candidate-only.yaml").write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return self.client.post(
            "/api/batches",
            json={
                "name": "候选未激活",
                "market": "FR",
                "sites": ["https://candidate-only.fr/"],
            },
        ).json()

    def test_preview_does_not_create_batch(self) -> None:
        response = self.client.post(
            "/api/batches",
            json={
                "name": "预览批次",
                "sites": ["https://www.familidoo.fr/fr/", "bad"],
                "preview": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertFalse(payload["created"])
        self.assertEqual(payload["preview"]["import"]["summary"]["ready"], 1)
        self.assertEqual(payload["preview"]["import"]["summary"]["invalid"], 1)
        self.assertEqual(self.client.get("/api/batches").json()["total"], 0)

    def test_create_imports_sites_and_explains_skips(self) -> None:
        payload = self._create()
        batch = payload["batch"]
        report = payload["import"]
        self.assertTrue(payload["created"])
        self.assertEqual(report["summary"]["total"], 6)
        self.assertEqual(report["summary"]["ready"], 1)
        self.assertEqual(report["summary"]["needs_onboarding"], 1)
        self.assertEqual(report["summary"]["duplicate"], 2)
        self.assertEqual(report["summary"]["invalid"], 2)
        self.assertEqual(batch["counts"]["sites"], 6)
        self.assertEqual(batch["status"], "PARTIAL_READY")

        reasons = {item["input_value"]: item["reason"] for item in report["items"]}
        self.assertIn("重复", reasons["familidoo.fr"])
        self.assertIn("域名", reasons["not-a-domain"])
        self.assertIn("http", reasons["ftp://example.fr"])
        ready = next(
            site for site in batch["sites"] if site["readiness"] == "ready"
        )
        self.assertEqual(ready["rule"]["rule_id"], "familidoo-fr-d03")
        self.assertEqual(batch["counts"]["startable"], 1)
        detail = self.client.get(f"/api/batches/{batch['batch_id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(len(detail.json()["sites"]), 6)

    def test_site_rate_policy_is_saved_and_applied_to_new_tasks(self) -> None:
        batch = self._create(
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        site = batch["sites"][0]
        path = (
            f"/api/batches/{batch['batch_id']}/sites/"
            f"{site['site_key']}/rate-policy"
        )
        defaults = self.client.get(path)
        self.assertEqual(defaults.status_code, 200)
        self.assertEqual(defaults.json()["policy"], {})
        self.assertEqual(defaults.json()["effective"]["concurrency"], 1)

        saved = self.client.put(
            path,
            json={
                "per_domain_rps": 4,
                "concurrency": 4,
                "delay_ms": 250,
                "max_attempts": 3,
                "backoff_ms": 2000,
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["policy"]["concurrency"], 4)
        self.assertEqual(saved.json()["effective"]["per_domain_rps"], 4)

        started = self.client.post(
            f"/api/batches/{batch['batch_id']}/start",
            json={"site_keys": [site["site_key"]]},
        )
        self.assertEqual(started.status_code, 202)
        task_id = started.json()["accepted"][0]["task_id"]
        task = self.store.get_task(task_id)
        self.assertIsNotNone(task)
        assert task is not None
        self.assertEqual(task.limits["concurrency"]["product"], 4)
        self.assertEqual(task.limits["fetch_delay_ms"], 250)
        self.assertEqual(task.limits["max_attempts"], 3)
        self.assertEqual(task.limits["retry_backoff_ms"], 2000)
        self.assertEqual(task.input["rate_policy"]["per_domain_rps"], 4)

        invalid = self.client.put(path, json={"concurrency": 99})
        self.assertEqual(invalid.status_code, 422)
        unknown = self.client.put(path, json={"rps": 2})
        self.assertEqual(unknown.status_code, 422)

    def test_import_appends_sites_to_existing_batch(self) -> None:
        batch = self._create()["batch"]
        before = batch["counts"]["sites"]
        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/import",
            json={
                "sites_text": "https://another-boutique.example/\nbad",
            },
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        summary = payload["import"]["summary"]
        self.assertEqual(summary["needs_onboarding"], 1)
        self.assertEqual(summary["invalid"], 1)
        self.assertEqual(payload["batch"]["counts"]["sites"], before + 2)
        detail = self.client.get(f"/api/batches/{batch['batch_id']}").json()
        self.assertEqual(len(detail["sites"]), before + 2)

    def test_start_selected_sites(self) -> None:
        batch = self._create(
            sites=[
                "https://www.familidoo.fr/fr/",
                "https://decohappy.com/fr",
            ]
        )["batch"]
        batch_id = batch["batch_id"]
        response = self.client.post(
            f"/api/batches/{batch_id}/start",
            json={"site_keys": ["decohappy.com"]},
        )
        self.assertEqual(response.status_code, 202)
        payload = response.json()
        self.assertEqual(len(payload["accepted"]), 1)
        self.assertEqual(payload["accepted"][0]["site_key"], "decohappy.com")
        detail = self.client.get(f"/api/batches/{batch_id}").json()
        by_key = {site["site_key"]: site for site in detail["sites"]}
        self.assertIsNotNone(by_key["decohappy.com"]["task_id"])
        self.assertIsNone(by_key["familidoo.fr"]["task_id"])

        missing = self.client.post(
            f"/api/batches/{batch_id}/start",
            json={"site_keys": ["missing.example"]},
        )
        self.assertEqual(missing.status_code, 404)

        second = self.client.post(
            f"/api/batches/{batch_id}/start",
            json={"site_keys": ["familidoo.fr"]},
        )
        self.assertEqual(second.status_code, 202)
        self.assertEqual(len(second.json()["accepted"]), 1)
        self.assertEqual(
            second.json()["accepted"][0]["site_key"], "familidoo.fr"
        )

    def test_planned_batch_matches_explicit_entry_and_keeps_other_scope(self) -> None:
        batch = self._create(
            collection_mode="formal",
            sites=[
                "https://www.familidoo.fr/fr/",
                "https://www.familidoo.fr/another-category/",
                "https://www.familidoo.fr/fr/#products",
            ],
        )["batch"]
        self.assertEqual(batch["counts"]["sites"], 2)
        self.assertEqual(batch["counts"]["startable"], 1)
        self.assertEqual(batch["counts"]["needs_onboarding"], 1)
        by_input = {site["input_value"]: site for site in batch["sites"]}
        matched = by_input["https://www.familidoo.fr/fr/"]
        other = by_input["https://www.familidoo.fr/another-category/"]
        self.assertNotEqual(matched["site_key"], other["site_key"])
        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start",
            json={"limits": {"max_products": 1, "max_seconds": 1}},
        )
        result = response.json()
        self.assertEqual(response.status_code, 202, result)
        self.assertEqual([item["site_key"] for item in result["accepted"]], [matched["site_key"]])
        self.assertEqual([item["site_key"] for item in result["skipped"]], [other["site_key"]])
        task = self.store.get_task(result["accepted"][0]["task_id"])
        self.assertEqual(task.input["target_entry"], matched["input_value"])
        self.assertEqual(task.domain_key, "familidoo.fr")
        self.assertEqual(task.limits["max_products"], 1)
        self.assertEqual(task.limits["max_seconds"], 1)

    def test_formal_default_has_no_service_product_or_duration_cap(self) -> None:
        batch = self._create(
            collection_mode="formal",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        site = batch["sites"][0]
        started = self.client.post(
            f"/api/batches/{batch['batch_id']}/start",
            json={"site_keys": [site["site_key"]]},
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["accepted"][0]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertIsNone(task.limits["max_urls"])
        self.assertIsNone(task.limits["max_products"])
        self.assertIsNone(task.limits["max_seconds"])
        self.assertEqual(task.limits["max_attempts"], 2)

    def test_collection_policy_sets_formal_default_limits(self) -> None:
        saved = self.client.put(
            "/api/system/collection-policy",
            json={
                "formal_unlimited": False,
                "formal_max_products": 250,
                "formal_max_seconds": 900,
                "default_per_domain_rps": 4,
                "default_concurrency": 3,
            },
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["formal_limits"]["max_products"], 250)
        self.assertEqual(saved.json()["default_rate"], {
            "per_domain_rps": 4.0,
            "concurrency": 3,
        })

        batch = self._create(
            collection_mode="formal",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        site = batch["sites"][0]
        started = self.client.post(
            f"/api/batches/{batch['batch_id']}/start",
            json={"site_keys": [site["site_key"]]},
        )
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["accepted"][0]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.limits["max_products"], 250)
        self.assertEqual(task.limits["max_seconds"], 900)
        self.assertEqual(task.limits["concurrency"]["product"], 3)
        self.assertEqual(task.input["rate_policy"]["per_domain_rps"], 4.0)

    def test_two_targets_on_same_domain_export_their_own_products(self) -> None:
        origin = "http://batch-catalog.test"
        entries = [f"{origin}/list?p={index}" for index in (2, 3)]
        for index, entry in zip((2, 3), entries, strict=True):
            rule = yaml.safe_load(RULE_TEMPLATE.replace("__BASE__", origin))
            rule["rule_id"] = f"batch-catalog-{index}"
            rule["site"]["entry_urls"] = [entry]
            rule["discovery"]["entry_url"] = entry
            filename = f"batch-catalog-{index}.yaml"
            (self.rules_dir / filename).write_text(yaml.safe_dump(rule), encoding="utf-8")
            self._activate_fixture_rule(filename, target_key("batch-catalog.test", entry, "GB"))

        batch = self._create(collection_mode="formal", market="GB", sites=entries)["batch"]
        path = f"/api/batches/{batch['batch_id']}"
        with fixture_server(proxy_origin=origin) as proxy:
            started = self.client.post(f"{path}/start", json={"proxy": proxy}).json()
            self.assertEqual(len(started["accepted"]), 2, started)
            Worker(self.store, out_root=self.out_root, per_domain_rps=50).run_once()
        response = self.client.get(f"{path}/export")
        self.assertEqual(response.status_code, 200, response.text)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            manifest = json.loads(archive.read("batch.json"))
            by_entry = {row["input_value"]: row for row in manifest["sites"]}
            for index, entry in zip((2, 3), entries, strict=True):
                row = by_entry[entry]
                self.assertEqual(row["counts"]["valid_products"], 1, row)
                csv_file = archive.read(f"sites/{row['site_key']}/products.csv").decode("utf-8")
                self.assertIn(f"Product {index}", csv_file)
                self.assertIn(f"{origin}/p{index}.html", csv_file)

    def test_shared_rule_activation_and_rollback_are_target_local(self) -> None:
        domain = "familidoo.fr"
        legacy = self._create(sites=[domain])["batch"]
        self._activate_fixture_rule("familidoo.yaml", domain)
        scoped = self._create(
            collection_mode="sample", sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        target = scoped["sites"][0]["site_key"]
        original = self.store.get_site_rule(domain)
        self.assertEqual(self.store.get_site_rule(target).sha256, original.sha256)
        started = self.client.post(f"/api/batches/{legacy['batch_id']}/start").json()
        original_task = started["accepted"][0]["task_id"]
        self.store.update_task(original_task, state="FINISHED", outcome="COMPLETED")

        # Exercise upgrade from the old ledger shape before permitting split versions.
        db = self.store.path
        with sqlite3.connect(db) as connection:
            connection.execute(
                "CREATE UNIQUE INDEX idx_rule_versions_one_active ON rule_versions(rule_id) "
                "WHERE status = 'active'"
            )
        connection.close()
        self.store = TaskStore(db)
        build_id = "build-category-repair"
        self.store.create_build(BuildRecord(
            build_id=build_id, batch_id=scoped["batch_id"], site_key=target, state="FINISHED",
        ))
        version = "2026.11.26-category"
        _, digest = self._add_familidoo_version(version, source_build_id=build_id)
        for key, expected_count in ((domain, 0), (target, 1)):
            rule = self.client.get(f"/api/sites/{key}/rule").json()
            self.assertEqual(len(rule["candidates"]), expected_count)
        with self.assertRaisesRegex(RuleVersionError, "candidate belongs to another site"):
            self.store.activate_rule(
                site_key=domain, rule_id=original.rule_id, rule_version=version,
                sha256=digest, request_id="activate-wrong-target",
            )
        self.store.activate_rule(
            site_key=target, rule_id=original.rule_id, rule_version=version,
            sha256=digest, request_id="activate-category",
        )
        self.assertEqual(self.store.get_site_rule(domain), original)
        self.assertEqual(self.store.get_site_rule(target).rule_version, version)
        self.assertEqual(self.store.get_rule_version(original.rule_id, original.rule_version).status, "active")
        self.assertEqual(self.store.get_task(original_task).rule_sha256, original.sha256)
        wrong = self.client.post(
            f"/api/sites/{domain}/rule/rollback",
            json={"request_id": "rollback-wrong-site", "to_version": version},
        )
        self.assertEqual(wrong.status_code, 409, wrong.text)
        self.assertEqual(wrong.json()["error"]["code"], "RULE_NOT_ACTIVE")
        rolled_back = self.client.post(
            f"/api/sites/{target}/rule/rollback", json={"request_id": "rollback-category"},
        )
        self.assertEqual(rolled_back.status_code, 200, rolled_back.text)
        self.assertEqual(rolled_back.json()["target"]["rule_version"], original.rule_version)
        self.assertEqual(self.store.get_site_rule(domain), original)
        self.assertEqual(self.store.get_site_rule(target).sha256, original.sha256)
        self.assertEqual(self.store.get_rule_version(original.rule_id, version).status, "superseded")

    def test_batch_runs_one_submitted_product_alongside_a_directory(self) -> None:
        origin = "http://mixed-catalog.test"
        product = f"{origin}/p2.html?variant=blue"
        directory = f"{origin}/list"
        unavailable = f"{origin}/other"
        rule = yaml.safe_load(RULE_TEMPLATE.replace("__BASE__", origin))
        rule["rule_id"] = "mixed-catalog"
        rule["discovery"]["sources"] = [{
            "type": "listing", "url": directory, "product_link_selector": "a.product",
        }]
        filename = "mixed.yaml"
        (self.rules_dir / filename).write_text(yaml.safe_dump(rule), encoding="utf-8")
        self._activate_fixture_rule(filename, "mixed-catalog.test")

        batch = self._create(
            collection_mode="formal", market="GB", sites=[product, directory, unavailable],
        )["batch"]
        sites = {site["input_value"]: site for site in batch["sites"]}
        self.assertEqual(sites[unavailable]["readiness"], "needs_onboarding")
        path = f"/api/batches/{batch['batch_id']}"
        requested: list[str] = []
        with fixture_server(proxy_origin=origin, requests=requested) as proxy:
            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50, proxy=proxy)
            for entry in (product, directory):
                response = self.client.post(
                    f"{path}/start", json={"site_keys": [sites[entry]["site_key"]]},
                )
                self.assertEqual(len(response.json()["accepted"]), 1, response.text)
                worker.run_once()
                if entry == product:
                    self.assertEqual(requested, ["/p2.html?variant=blue"])

        response = self.client.get(f"{path}/export")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            manifest = json.loads(archive.read("batch.json"))
            rows = {row["input_value"]: row for row in manifest["sites"]}
            for entry, expected in ((product, "Product 2"), (directory, "Product 1")):
                row = rows[entry]
                self.assertEqual((row["export_status"], row["counts"]["valid_products"]), ("complete", 1))
                csv_data = archive.read(f"sites/{row['site_key']}/products.csv").decode("utf-8")
                self.assertIn(expected, csv_data)

    def test_homepage_market_bindings_share_quota_and_keep_old_links(self) -> None:
        domain = "familidoo.fr"
        legacy = self._create(market="FR", sites=[domain])["batch"]
        self._activate_fixture_rule("familidoo.yaml", domain)
        original = self.store.get_site_rule(domain)
        us_rule = yaml.safe_load((self.rules_dir / "familidoo.yaml").read_text(encoding="utf-8"))
        us_rule["rule_version"] = "2026.11.26-us"
        us_rule["status"] = "verified"
        us_rule["site"].update({"market": "US", "locale": "en-US", "currency": "USD"})
        (self.rules_dir / "familidoo-us.yaml").write_text(yaml.safe_dump(us_rule), encoding="utf-8")

        expected_versions = {"FR": original.rule_version, "US": us_rule["rule_version"]}
        for market, version in expected_versions.items():
            batch = self._create(collection_mode="formal", sites=[domain], market=market)["batch"]
            key = target_key(domain, None, market)
            site = batch["sites"][0]
            self.assertNotEqual(key, domain)
            self.assertEqual(site["site_key"], key)
            self.assertIsNone(site["target_entry"])
            self.assertIsNotNone(site["rule"], site["note"])
            self.assertEqual(site["rule"]["rule_version"], version)
            started = self.client.post(f"/api/batches/{batch['batch_id']}/start").json()
            task = self.store.get_task(started["accepted"][0]["task_id"])
            self.assertEqual((task.site_key, task.domain_key, task.market), (key, domain, market))
            self.assertEqual((task.plan_id, task.plan_version), (original.rule_id, version))

        old = self.client.get(f"/api/batches/{legacy['batch_id']}").json()["sites"][0]
        self.assertEqual(old["site_key"], domain)
        self.assertEqual(self.client.get(f"/api/sites/{domain}/rule").status_code, 200)
        self.assertEqual(self.store.get_site_rule(domain), original)

    def test_formal_pagination_limit_preserves_prior_trial_delivery(self) -> None:
        origin = "http://limited-catalog.test"
        entry = f"{origin}/list?brand=one&brand=two&p=2"
        rule = yaml.safe_load(RULE_TEMPLATE.replace("__BASE__", origin))
        rule["rule_id"] = "limited-catalog"
        rule["site"]["entry_urls"] = [entry]
        rule["discovery"]["sources"] = [{
            "type": "listing", "url": entry, "product_link_selector": "a.product",
            "advance": {"type": "page_param", "param": "p", "max_pages": 2},
        }]
        (self.rules_dir / "limited.yaml").write_text(yaml.safe_dump(rule), encoding="utf-8")
        self._activate_fixture_rule("limited.yaml", target_key("limited-catalog.test", entry, "GB"))
        batch = self._create(
            collection_mode="sample", market="GB", sites=[entry, "https://pending.example/"],
        )["batch"]
        path = f"/api/batches/{batch['batch_id']}"
        site_key = batch["sites"][0]["site_key"]
        with fixture_server(proxy_origin=origin) as proxy:
            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50, proxy=proxy)
            trial = self.client.post(f"{path}/start", json={}).json()["accepted"][0]["task_id"]
            worker.run_once()
            formal = self.client.post(f"{path}/start", json={"promote_trial": True}).json()["accepted"][0]["task_id"]
            replay = self.client.post(f"{path}/start", json={"promote_trial": True})
            self.assertEqual(replay.status_code, 202, replay.text)
            self.assertEqual(replay.json()["accepted"], [])
            self.assertEqual(len(self.store.list_batch_tasks(batch["batch_id"])), 2)
            worker.run_once()
        result = self.store.get_task(formal)
        self.assertEqual((result.state, result.outcome), ("FINISHED", "PARTIAL"))
        self.assertNotEqual(result.stop_reason, "BUDGET_EXHAUSTED")
        result_json = json.loads((self.out_root / formal / "task-result.json").read_text(encoding="utf-8"))
        self.assertNotIn("max_pages", result_json.get("stop_detail") or "")
        self.assertEqual((result_json["coverage"]["covered"], result_json["coverage"]["denominator"]), (2, 2))
        self.assertIn("declared discovery sources", result_json["coverage"]["notes"])
        rows = (self.out_root / formal / "products.csv").read_text(encoding="utf-8")
        self.assertIn(f"{origin}/p2.html", rows)
        self.assertIn(f"{origin}/p3.html", rows)
        self.assertNotIn(f"{origin}/p1.html", rows)
        response = self.client.get(f"{path}/export")
        self.assertEqual(response.status_code, 200, response.text)
        trial_csv = (self.out_root / trial / "products.csv").read_bytes()
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            row = json.loads(archive.read("batch.json"))["sites"][0]
            self.assertEqual(archive.read(f"sites/{site_key}/products.csv"), trial_csv)
        self.assertEqual((row["task_id"], row["current_task_id"], row["export_status"]), (trial, formal, "sample"))

        rerun = self.client.post(f"{path}/start", json={"rerun_finished": True})
        cancelled = rerun.json()["accepted"][0]["task_id"]
        self.assertEqual(self.client.post(f"{path}/cancel").status_code, 202)
        self.assertEqual(self.store.get_task(cancelled).state, "CANCELLED")
        root = self.root / "restored"
        root.mkdir()
        with (
            closing(sqlite3.connect(self.db_path)) as source,
            closing(sqlite3.connect(root / "tasks.db")) as backup,
        ):
            source.backup(backup)
        shutil.copytree(self.rules_dir, root / "rules")
        shutil.copytree(self.out_root, root / "out")
        with TestClient(
            create_app(root / "tasks.db", root / "out", root / "rules", read_only=True),
            headers=CLIENT_HEADERS,
        ) as restored:
            site, pending = restored.get(path).json()["sites"]
            self.assertEqual(site["export_task_id"], trial)
            self.assertEqual(pending["readiness"], "needs_onboarding")
            response = restored.get(f"{path}/export")
            self.assertEqual(response.status_code, 200, response.text)
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                row = json.loads(archive.read("batch.json"))["sites"][0]
                self.assertEqual(archive.read(f"sites/{site_key}/products.csv"), trial_csv)
            self.assertEqual(row["task_id"], trial)
            self.assertEqual(row["current_task_id"], cancelled)
            self.assertEqual(row["current_task_state"], "CANCELLED")
            response = restored.get(f"/api/tasks/{site['export_task_id']}/export")
            self.assertEqual(response.status_code, 200, response.text)
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                self.assertEqual(archive.read("products.csv"), trial_csv)
        restored_rule = TaskStore(root / "tasks.db", read_only=True).get_site_rule(site_key)
        self.assertEqual(
            hashlib.sha256((root / "rules" / restored_rule.path).read_bytes()).hexdigest(),
            restored_rule.sha256,
        )

        rule["rule_version"] = "2026.11.26-1"
        rule["discovery"]["sources"][0]["advance"] = {
            "type": "next_link", "selector": "a[rel=next]", "max_pages": 1,
        }
        last_page_rule = self.rules_dir / "last-page.yaml"
        last_page_rule.write_text(yaml.safe_dump(rule), encoding="utf-8")
        digest = hashlib.sha256(last_page_rule.read_bytes()).hexdigest()
        self.store.create_rule_version(RuleVersion(
            rule_id=rule["rule_id"], rule_version=rule["rule_version"],
            sha256=digest, path=last_page_rule.name, status="candidate", created_at=utc_now(),
        ))
        self.store.activate_rule(
            site_key=target_key("limited-catalog.test", entry, "GB"),
            rule_id=rule["rule_id"], rule_version=rule["rule_version"],
            sha256=digest, request_id="activate-last-page",
        )
        with fixture_server(proxy_origin=origin) as proxy:
            started = self.client.post(f"{path}/start", json={"rerun_finished": True})
            self.assertEqual(started.status_code, 202, started.text)
            last_page = started.json()["accepted"][0]["task_id"]
            Worker(self.store, out_root=self.out_root, per_domain_rps=50, proxy=proxy).run_once()
        complete = self.store.get_task(last_page)
        self.assertEqual((complete.outcome, complete.stop_reason), ("COMPLETED", "NATURAL_END"))
        response = self.client.get(f"{path}/export")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            row = json.loads(archive.read("batch.json"))["sites"][0]
        self.assertEqual((row["task_id"], row["export_status"]), (last_page, "complete"))

    def test_trial_promotion_without_eligible_work_keeps_sample_plan(self) -> None:
        batch = self._create(collection_mode="sample", sites=["unknown-scope.example"])["batch"]
        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={"promote_trial": True}
        )
        self.assertEqual(response.status_code, 202, response.text)
        self.assertEqual(response.json()["accepted"], [])
        self.assertEqual(response.json()["batch"]["collection_mode"], "sample")

    def test_formal_start_recovers_trial_target_skipped_during_promotion(self) -> None:
        origin = "http://resume-catalog.test"
        entries = [f"{origin}/list?p={page}" for page in (2, 3)]
        keys = [target_key("resume-catalog.test", entry, "GB") for entry in entries]
        filenames = ["catalog-one.yaml", "catalog-two.yaml"]
        for entry, key, filename in zip(entries, keys, filenames):
            rule = yaml.safe_load(RULE_TEMPLATE.replace("__BASE__", origin))
            rule["rule_id"] = Path(filename).stem
            rule["site"]["entry_urls"] = [entry]
            rule["discovery"]["entry_url"] = entry
            (self.rules_dir / filename).write_text(yaml.safe_dump(rule), encoding="utf-8")
            self._activate_fixture_rule(filename, key)

        batch = self._create(collection_mode="sample", market="GB", sites=entries)["batch"]
        path = f"/api/batches/{batch['batch_id']}"
        suspended_rule = self.rules_dir / filenames[1]
        parked_rule = self.root / filenames[1]
        with fixture_server(proxy_origin=origin) as proxy:
            worker = Worker(self.store, out_root=self.out_root, per_domain_rps=50, proxy=proxy)
            trial_response = self.client.post(f"{path}/start", json={}).json()
            trials = {item["site_key"]: item["task_id"] for item in trial_response["accepted"]}
            self.assertEqual(set(trials), set(keys), trial_response)
            worker.run_once()
            worker.run_once()
            suspended_rule.rename(parked_rule)
            promotion = self.client.post(f"{path}/start", json={"promote_trial": True}).json()
            self.assertEqual([item["site_key"] for item in promotion["accepted"]], keys[:1])
            self.assertEqual([item["site_key"] for item in promotion["skipped"]], keys[1:])
            worker.run_once()

            parked_rule.rename(suspended_rule)
            pending = self.client.get(path).json()
            self.assertEqual((pending["status"], pending["counts"]["startable"]), ("PARTIAL", 1))
            self.assertEqual([site["formal_pending"] for site in pending["sites"]], [False, True])
            self.assertEqual(pending["sites"][1]["export_task_id"], trials[keys[1]])

            started = self.client.post(f"{path}/start", json={}).json()
            self.assertEqual([item["site_key"] for item in started["accepted"]], keys[1:])
            formal = self.store.get_task(started["accepted"][0]["task_id"])
            self.assertEqual(formal.input["collection_mode"], "formal")
            self.assertEqual(started["batch"]["sites"][1]["export_task_id"], trials[keys[1]])
            worker.run_once()

        self.assertEqual(self.client.get(path).json()["status"], "FINISHED")
        self.assertEqual(self.client.post(f"{path}/start", json={}).json()["accepted"], [])
        # A request that read the trial before the new formal run must not replace it.
        formal.task_id = "stale-start"
        self.assertFalse(self.store.create_task_for_site(
            formal, site_key=keys[1], expected_task_id=trials[keys[1]],
        ))
        self.assertEqual(len(self.store.list_batch_tasks(batch["batch_id"])), 4)

    def test_empty_formal_rerun_keeps_existing_delivery(self) -> None:
        origin = "http://quality-catalog.test"
        entry = f"{origin}/list?p=2"
        rule = yaml.safe_load(RULE_TEMPLATE.replace("__BASE__", origin))
        rule["rule_id"] = "quality-catalog"
        rule["site"]["entry_urls"] = [entry]
        rule["discovery"]["entry_url"] = entry
        filename = "quality-catalog.yaml"
        (self.rules_dir / filename).write_text(yaml.safe_dump(rule), encoding="utf-8")
        key = target_key("quality-catalog.test", entry, "GB")
        self._activate_fixture_rule(filename, key)
        batch = self._create(collection_mode="formal", market="GB", sites=[entry])["batch"]
        path = f"/api/batches/{batch['batch_id']}"

        def run_with_proxy(*, rerun: bool) -> str:
            with fixture_server(proxy_origin=origin) as proxy:
                response = self.client.post(
                    f"{path}/start", json={"proxy": proxy, "rerun_finished": rerun}
                )
                self.assertEqual(response.status_code, 202, response.text)
                task_id = response.json()["accepted"][0]["task_id"]
                Worker(self.store, out_root=self.out_root, per_domain_rps=50, proxy=proxy).run_once()
                return task_id

        def zero_price(base: str, index: int) -> str:
            return product_html(base, index).replace(
                'content="12.00"', 'content="0"'
            ).replace('content="10.00"', 'content="0"')

        delivered = run_with_proxy(rerun=False)
        with patch("tests.test_execution.product_html", side_effect=zero_price):
            latest = run_with_proxy(rerun=True)

        task = self.store.get_task(latest)
        self.assertEqual(task.outcome, "COMPLETED")
        self.assertEqual(task.counters["valid_products"], 0)
        self.assertEqual(task.counters["excluded_products"], 1)
        response = self.client.get(f"{path}/export")
        self.assertEqual(response.status_code, 200, response.text)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            row = json.loads(archive.read("batch.json"))["sites"][0]
            self.assertEqual((row["task_id"], row["current_task_id"]), (delivered, latest))
            self.assertEqual(row["counts"]["valid_products"], 1)

    def test_import_prefers_active_rule_over_candidate(self) -> None:
        self._add_familidoo_version("2026.11.22-2")
        batch = self._create(sites=["https://www.familidoo.fr/fr/"])["batch"]
        ready = next(
            site for site in batch["sites"] if site["readiness"] == "ready"
        )
        self.assertEqual(ready["rule"]["rule_version"], "2026.11.21-1")

        started = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={}
        ).json()
        self.assertEqual(len(started["accepted"]), 1, started)
        task = self.store.get_task(started["accepted"][0]["task_id"])
        assert task is not None
        self.assertEqual(task.plan_version, "2026.11.21-1")

    def test_start_uses_active_rule_after_activation_and_rollback(self) -> None:
        batch = self._create(sites=["https://www.familidoo.fr/fr/"])["batch"]
        path, digest = self._add_familidoo_version("2026.11.22-2")
        self._switch_site_rule(
            "2026.11.22-2",
            digest,
            action="activate",
            request_id="test-activate-2",
        )

        # The batch row still points at the rule imported before activation.
        started = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={}
        ).json()
        self.assertEqual(len(started["accepted"]), 1, started)
        task = self.store.get_task(started["accepted"][0]["task_id"])
        assert task is not None
        self.assertEqual(task.plan_version, "2026.11.22-2")
        self.assertEqual(task.rule_path, str(self.rules_dir / path))

        second = self._create(sites=["https://www.familidoo.fr/fr/"])["batch"]
        second_site = next(
            site for site in second["sites"] if site["readiness"] == "ready"
        )
        self.assertEqual(
            second_site["rule"]["rule_version"], "2026.11.22-2"
        )

        active = self.store.get_site_rule("familidoo.fr")
        assert active is not None
        v1 = self.store.get_rule_version("familidoo-fr-d03", "2026.11.21-1")
        assert v1 is not None
        self.store.activate_rule(
            site_key="familidoo.fr",
            rule_id=v1.rule_id,
            rule_version=v1.rule_version,
            sha256=v1.sha256,
            expected_active_version="2026.11.22-2",
            expected_active_sha256=digest,
            request_id="test-rollback-1",
            action="rollback",
            actor="test",
        )
        third = self._create(sites=["https://www.familidoo.fr/fr/"])["batch"]
        third_site = next(
            site for site in third["sites"] if site["readiness"] == "ready"
        )
        self.assertEqual(
            third_site["rule"]["rule_version"], "2026.11.21-1"
        )

    def test_batch_start_uses_task_bound_rule_when_site_rule_moves(self) -> None:
        batch = self._create(
            collection_mode="formal",
            market="FR",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        _, digest = self._add_familidoo_version("2026.11.22-2")
        self._switch_site_rule(
            "2026.11.22-2",
            digest,
            action="activate",
            request_id="task-binding-activate",
        )
        node_id, site = self._bind_workbench_task(
            batch, node_id="n-task-bound-rule"
        )
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE batch_sites SET delivery_task_id = ? "
                "WHERE batch_id = ? AND site_key = ?",
                ("prior-delivery", batch["batch_id"], site["site_key"]),
            )

        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={}
        )
        self.assertEqual(response.status_code, 202, response.text)
        payload = response.json()
        self.assertEqual(len(payload["accepted"]), 1, payload)
        accepted = payload["accepted"][0]
        self.assertEqual(accepted["node_id"], node_id)
        self.assertEqual(
            (accepted["rule_id"], accepted["rule_version"]),
            ("familidoo-fr-d03", "2026.11.21-1"),
        )
        self.assertEqual(accepted["collection_mode"], "formal")

        task = self.store.get_task(accepted["task_id"])
        assert task is not None
        self.assertEqual(
            (task.plan_id, task.plan_version),
            ("familidoo-fr-d03", "2026.11.21-1"),
        )
        self.assertEqual(task.rule_path, str(self.rules_dir / "familidoo.yaml"))
        self.assertEqual(task.input.get("workbench_node_id"), node_id)
        updated_site = self.store.get_batch_site(
            batch["batch_id"], site["site_key"]
        )
        self.assertEqual(updated_site.task_id, task.task_id)
        self.assertEqual(updated_site.delivery_task_id, "prior-delivery")
        mapped = {
            run.task_id
            for run in self.store.list_workbench_task_runs()
            if run.node_id == node_id
        }
        self.assertEqual(mapped, {task.task_id})

    def test_batch_start_materializes_empty_task_limits_once(self) -> None:
        batch = self._create(
            collection_mode="sample",
            market="FR",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        node_id, _ = self._bind_workbench_task(
            batch,
            node_id="n-task-empty-limits",
            collection_mode="sample",
            limits={},
        )

        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={}
        )
        self.assertEqual(response.status_code, 202, response.text)
        payload = response.json()
        self.assertEqual(len(payload["accepted"]), 1, payload)
        accepted = payload["accepted"][0]
        self.assertTrue(accepted["limits_materialized"])
        self.assertEqual(
            payload["materialized"],
            [
                {
                    "site_key": accepted["site_key"],
                    "node_id": node_id,
                    "limits": {
                        "max_urls": 100,
                        "max_products": 20,
                        "max_seconds": 180,
                    },
                }
            ],
        )
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.assertEqual(
            definition.limits,
            {"max_urls": 100, "max_products": 20, "max_seconds": 180},
        )
        task = self.store.get_task(accepted["task_id"])
        assert task is not None
        self.assertEqual(
            {key: task.limits[key] for key in definition.limits},
            definition.limits,
        )

        self.store.update_task(task.task_id, state="FINISHED", outcome="COMPLETED")
        replay = self.client.post(
            f"/api/batches/{batch['batch_id']}/start",
            json={"rerun_finished": True},
        ).json()
        self.assertEqual(replay["materialized"], [])
        self.assertFalse(replay["accepted"][0]["limits_materialized"])

    def test_batch_promote_updates_task_mode_and_batch(self) -> None:
        batch = self._create(
            collection_mode="sample",
            market="FR",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        node_id, _ = self._bind_workbench_task(
            batch,
            node_id="n-task-promote",
            collection_mode="sample",
            limits={"max_urls": 5, "max_products": 2, "max_seconds": 30},
        )

        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start",
            json={"promote_trial": True},
        )
        self.assertEqual(response.status_code, 202, response.text)
        payload = response.json()
        self.assertEqual(len(payload["accepted"]), 1, payload)
        accepted = payload["accepted"][0]
        self.assertEqual(accepted["collection_mode"], "formal")
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.assertEqual(definition.collection_mode, "formal")
        self.assertEqual(self.store.get_batch(batch["batch_id"]).collection_mode, "formal")
        task = self.store.get_task(accepted["task_id"])
        assert task is not None
        self.assertEqual(task.input.get("collection_mode"), "formal")
        self.assertIsNone(task.limits.get("max_products"))
        self.assertIsNone(task.limits.get("max_urls"))
        self.assertIsNone(task.limits.get("max_seconds"))
        self.assertIsNone(definition.limits.get("max_products"))
        self.assertIsNone(definition.limits.get("max_urls"))
        self.assertIsNone(definition.limits.get("max_seconds"))

    def test_batch_start_uses_task_mode_when_batch_mode_differs(self) -> None:
        batch = self._create(
            collection_mode="sample",
            market="FR",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        node_id, _ = self._bind_workbench_task(
            batch,
            node_id="n-task-mode",
            collection_mode="formal",
            limits={"max_urls": 7, "max_products": 3, "max_seconds": 40},
        )

        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={}
        )
        self.assertEqual(response.status_code, 202, response.text)
        payload = response.json()
        self.assertEqual(len(payload["accepted"]), 1, payload)
        accepted = payload["accepted"][0]
        self.assertEqual(accepted["collection_mode"], "formal")
        task = self.store.get_task(accepted["task_id"])
        assert task is not None
        self.assertEqual(task.input.get("collection_mode"), "formal")
        self.assertEqual(task.limits.get("max_products"), 3)
        definition = self.store.get_workbench_task_def(node_id)
        assert definition is not None
        self.assertEqual(definition.collection_mode, "formal")
        self.assertEqual(self.store.get_batch(batch["batch_id"]).collection_mode, "sample")

    def test_batch_start_skips_retired_task_rule(self) -> None:
        batch = self._create(
            collection_mode="formal",
            market="FR",
            sites=["https://www.familidoo.fr/fr/"],
        )["batch"]
        rule_path, _ = self._add_familidoo_version("2026.11.23-9")
        with self.store._connect() as connection:
            connection.execute(
                "UPDATE rule_versions SET status = 'retired' "
                "WHERE rule_id = ? AND rule_version = ?",
                ("familidoo-fr-d03", "2026.11.23-9"),
            )
        node_id, site = self._bind_workbench_task(
            batch,
            node_id="n-task-retired-rule",
            rule_version="2026.11.23-9",
            rule_path=rule_path,
        )

        response = self.client.post(
            f"/api/batches/{batch['batch_id']}/start", json={}
        )
        self.assertEqual(response.status_code, 202, response.text)
        payload = response.json()
        self.assertEqual(payload["accepted"], [])
        self.assertEqual(len(payload["skipped"]), 1, payload)
        skipped = payload["skipped"][0]
        self.assertEqual(skipped["node_id"], node_id)
        self.assertEqual(skipped["site_key"], site["site_key"])
        self.assertIn("retired", skipped["reason"])
        self.assertIsNone(
            self.store.get_batch_site(batch["batch_id"], site["site_key"]).task_id
        )

    def test_candidate_only_rule_is_not_ready(self) -> None:
        payload = self._candidate_only_batch()
        site = payload["batch"]["sites"][0]
        self.assertEqual(site["readiness"], "needs_onboarding")
        self.assertIn("未激活", site["note"])
        self.assertEqual(payload["import"]["summary"]["ready"], 0)

    def test_market_mismatch_is_skipped(self) -> None:
        payload = self._create(
            market="US",
            sites=["https://www.familidoo.fr/fr/"],
        )
        site = payload["batch"]["sites"][0]
        self.assertEqual(site["readiness"], "needs_onboarding")
        self.assertIn("市场不匹配", site["note"])
        started = self.client.post(
            f"/api/batches/{payload['batch']['batch_id']}/start", json={}
        ).json()
        self.assertEqual(started["accepted"], [])
        self.assertIn("市场不匹配", started["skipped"][0]["reason"])

    def test_build_events_stream_snapshot_and_end(self) -> None:
        batch = self._create()["batch"]
        build_id = "build-events"
        self.store.create_build(
            BuildRecord(
                build_id=build_id,
                batch_id=batch["batch_id"],
                site_key="familidoo.fr",
                state="FINISHED",
                outcome="succeeded",
            )
        )
        lines: list[str] = []
        with self.client.stream(
            "GET", f"/api/builds/{build_id}/events"
        ) as response:
            self.assertEqual(response.status_code, 200)
            for line in response.iter_lines():
                lines.append(line)
                if line == "event: end":
                    break
        text = "\n".join(lines)
        self.assertIn("event: snapshot", text)
        self.assertIn("event: end", text)
        self.assertIn('"build_id": "build-events"', text)

    def test_start_pause_cancel_and_archive(self) -> None:
        batch = self._create()["batch"]
        batch_id = batch["batch_id"]

        started = self.client.post(f"/api/batches/{batch_id}/start")
        self.assertEqual(started.status_code, 202)
        result = started.json()
        self.assertEqual(len(result["accepted"]), 1)
        self.assertEqual(len(result["skipped"]), 5)
        task_id = result["accepted"][0]["task_id"]
        self.assertEqual(result["batch"]["counts"]["queued"], 1)
        self.assertEqual(result["batch"]["status"], "RUNNING")

        again = self.client.post(f"/api/batches/{batch_id}/start").json()
        self.assertEqual(again["accepted"], [])
        self.assertIn("站点已开始", [item["reason"] for item in again["skipped"]])

        paused = self.client.post(f"/api/batches/{batch_id}/pause").json()
        self.assertEqual(len(paused["accepted"]), 1, paused)
        self.assertEqual(paused["accepted"][0]["task_id"], task_id)
        self.assertEqual(paused["accepted"][0]["state"], "PAUSED")
        self.assertEqual(paused["batch"]["counts"]["paused"], 1)
        self.assertEqual(paused["batch"]["counts"]["queued"], 0)

        resumed = self.client.post(f"/api/batches/{batch_id}/resume").json()
        self.assertEqual(len(resumed["accepted"]), 1, resumed)
        self.assertEqual(resumed["accepted"][0]["task_id"], task_id)
        self.assertEqual(resumed["accepted"][0]["state"], "QUEUED")
        self.assertEqual(resumed["batch"]["counts"]["queued"], 1)
        self.assertEqual(resumed["batch"]["counts"]["paused"], 0)

        repeated_resume = self.client.post(
            f"/api/batches/{batch_id}/resume"
        ).json()
        self.assertEqual(repeated_resume["accepted"], [])
        self.assertIn("任务未暂停", repeated_resume["skipped"][0]["reason"])

        cancelled = self.client.post(f"/api/batches/{batch_id}/cancel")
        self.assertEqual(cancelled.status_code, 202)
        cancelled_payload = cancelled.json()
        self.assertEqual(cancelled_payload["accepted"][0]["task_id"], task_id)
        self.assertEqual(cancelled_payload["batch"]["counts"]["cancelled"], 1)
        self.assertEqual(cancelled_payload["batch"]["status"], "PARTIAL")

        rerun = self.client.post(
            f"/api/batches/{batch_id}/start",
            json={"rerun_finished": True},
        )
        self.assertEqual(rerun.status_code, 202, rerun.text)
        rerun_payload = rerun.json()
        self.assertEqual(len(rerun_payload["accepted"]), 1, rerun_payload)
        rerun_task_id = rerun_payload["accepted"][0]["task_id"]
        self.assertNotEqual(rerun_task_id, task_id)
        self.assertIsNotNone(self.store.get_task(task_id))
        self.assertIsNotNone(self.store.get_task(rerun_task_id))

        rerun_cancelled = self.client.post(f"/api/batches/{batch_id}/cancel")
        self.assertEqual(rerun_cancelled.status_code, 202, rerun_cancelled.text)
        self.assertEqual(
            rerun_cancelled.json()["accepted"][0]["task_id"], rerun_task_id
        )

        archive = self.client.post(f"/api/batches/{batch_id}/archive")
        self.assertEqual(archive.status_code, 202)
        self.assertEqual(archive.json()["batch"]["status"], "ARCHIVED")
        self.assertEqual(self.client.get("/api/batches").json()["total"], 0)
        self.assertEqual(
            self.client.get("/api/batches?include_archived=true").json()["total"], 1
        )
        self.assertEqual(
            self.client.post(f"/api/batches/{batch_id}/restore").status_code, 202
        )
        self.assertEqual(self.client.get("/api/batches").json()["total"], 1)

    def test_import_more_sites_and_filter_batches(self) -> None:
        batch = self._create()["batch"]
        batch_id = batch["batch_id"]
        added = self.client.post(
            f"/api/batches/{batch_id}/import",
            json={
                "sites": [
                    "https://www.familidoo.fr/fr/",
                    "nouveau-site.fr",
                    "nouveau-site.fr",
                ]
            },
        )
        self.assertEqual(added.status_code, 200)
        summary = added.json()["import"]["summary"]
        self.assertEqual(summary["total"], 3)
        self.assertEqual(summary["duplicate"], 2)
        self.assertEqual(summary["needs_onboarding"], 1)

        by_country = self.client.get("/api/batches?country=fr").json()
        self.assertEqual(by_country["total"], 1)
        by_status = self.client.get("/api/batches?status=partial_ready").json()
        self.assertEqual(by_status["total"], 1)
        by_status = self.client.get("/api/batches?status=running").json()
        self.assertEqual(by_status["total"], 0)
        by_category = self.client.get(
            "/api/batches?category=%E6%89%8B%E5%B7%A5%EF%BC%8F%E7%BA%BA%E7%BB%87"
        ).json()
        self.assertEqual(by_category["total"], 1)

    def test_first_repair_result_is_downloadable_only_after_adoption(self) -> None:
        batch = self._create(sites=["familidoo.fr"])["batch"]
        path = f"/api/batches/{batch['batch_id']}"
        initial = self.client.post(f"{path}/start").json()["accepted"][0]["task_id"]
        self.store.update_task(initial, state="FINISHED", outcome="FAILED")
        rerun = self.client.post(f"{path}/start", json={"rerun_finished": True})
        task_id = rerun.json()["accepted"][0]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.store.update_task(
            task_id, input={**task.input, "feedback_id": "feedback-first-result"},
            state="FINISHED", outcome="COMPLETED",
            finished_at="2026-11-28T12:00:00Z",
        )
        self.store.create_feedback(QualityFeedback(
            feedback_id="feedback-first-result", request_id="test-first-result",
            task_id=initial, batch_id=batch["batch_id"], site_key="familidoo.fr",
            category="OTHER", expectation="A result that can be handed off",
            status="RERUN_PENDING", rerun_task_id=task_id,
        ))
        run_dir = self.out_root / task_id
        run_dir.mkdir(parents=True)
        (run_dir / "products.csv").write_text("name\nTest product\n", encoding="utf-8")
        (run_dir / "task-result.json").write_text('{"counts":{"valid_products":1}}', encoding="utf-8")

        def result_source() -> tuple[str | None, dict]:
            site = self.client.get(path).json()["sites"][0]
            response = self.client.get(f"{path}/export")
            self.assertEqual(response.status_code, 200, response.text)
            with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
                row = json.loads(archive.read("batch.json"))["sites"][0]
            return site["export_task_id"], row

        before, row = result_source()
        self.assertIsNone(before)
        self.assertEqual((row["task_id"], row["export_status"], row["files"]), (None, "awaiting_review", []))
        self.assertIsNone(row["delivery_source"])
        self.assertIsNone(row["rule_version"])
        self.assertEqual(self.client.get(f"/api/tasks/{task_id}/export").status_code, 200)

        adopted = self.client.post(
            "/api/feedback/feedback-first-result/resolve",
            json={"request_id": "adopt-first-result", "resolution": "RESOLVED"},
        )
        self.assertEqual(adopted.status_code, 200, adopted.text)
        after, row = result_source()
        self.assertEqual((after, row["task_id"], row["export_status"]), (task_id, task_id, "complete"))
        self.assertEqual(row["delivery_task_id"], task_id)
        self.assertEqual(row["delivery_source"], "adopted")
        self.assertEqual(row["rule_id"], task.plan_id)
        self.assertEqual(row["rule_version"], task.plan_version)
        self.assertEqual(row["finished_at"], "2026-11-28T12:00:00Z")

        response = self.client.get(f"{path}/export")
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            header = archive.read("sites.csv").decode("utf-8-sig").splitlines()[0]
        self.assertIn("delivery_source", header)
        self.assertIn("rule_version", header)
        self.assertIn("finished_at", header)
        self.assertIn("result_validity", header)

    def test_export_manifest_and_site_files(self) -> None:
        batch = self._create()["batch"]
        batch_id = batch["batch_id"]
        started = self.client.post(f"/api/batches/{batch_id}/start").json()
        task_id = started["accepted"][0]["task_id"]

        not_ready = self.client.get(f"/api/batches/{batch_id}/export")
        self.assertEqual(not_ready.status_code, 409)
        partial = self.client.get(f"/api/batches/{batch_id}/export?partial=true")
        self.assertEqual(partial.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(partial.content)) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("batch.json"))
        self.assertIn("batch.json", names)
        self.assertIn("sites.csv", names)
        statuses = {
            item["site_key"]: item["export_status"] for item in manifest["sites"]
        }
        self.assertEqual(statuses["example-boutique.fr"], "needs_onboarding")
        self.assertEqual(statuses["familidoo.fr"], "running")
        running = next(item for item in manifest["sites"] if item["site_key"] == "familidoo.fr")
        self.assertIsNone(running["counts"])
        self.assertEqual(running["files"], [])
        live_site = next(
            item for item in self.client.get(f"/api/batches/{batch_id}").json()["sites"]
            if item["site_key"] == "familidoo.fr"
        )
        self.assertIsNone(live_site["export_task_id"])

        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="COMPLETED",
            stop_reason="NATURAL_END",
        )
        run_dir = self.out_root / task_id
        run_dir.mkdir(parents=True)
        (run_dir / "products.csv").write_text(
            "source_url,name,price\nhttps://example.fr/p/1,Example,9.99\n",
            encoding="utf-8",
        )
        task_result = json.dumps(
            {
                "counts": {
                    "valid_products": 1,
                    "failed_products": 0,
                },
                "coverage": {"status": "KNOWN"},
                "quality_exceptions": [],
            },
            ensure_ascii=False,
        )
        (run_dir / "task-result.json").write_text(task_result, encoding="utf-8")
        (run_dir / "records.jsonl").write_text(
            '{"source_url":"https://example.fr/p/1"}\n', encoding="utf-8"
        )
        (run_dir / "diagnostics").mkdir()
        (run_dir / "diagnostics" / "excluded.jsonl").write_text(
            '{"reason":"zero_price"}\n', encoding="utf-8"
        )
        (run_dir / "diagnostics" / "failed.jsonl").write_text(
            '{"reason":"timeout"}\n', encoding="utf-8"
        )
        (run_dir / "secret.txt").write_text("not exported", encoding="utf-8")
        expected = {
            "products.csv": (run_dir / "products.csv").read_bytes(),
            "task-result.json": (run_dir / "task-result.json").read_bytes(),
            "records.jsonl": (run_dir / "records.jsonl").read_bytes(),
            "diagnostics/excluded.jsonl": (
                run_dir / "diagnostics" / "excluded.jsonl"
            ).read_bytes(),
        }
        completed_site = next(
            item for item in self.client.get(f"/api/batches/{batch_id}").json()["sites"]
            if item["site_key"] == "familidoo.fr"
        )
        self.assertEqual(completed_site["export_task_id"], task_id)

        write_file = zipfile.ZipFile.write

        def finish_during_export(archive: zipfile.ZipFile, path: Path, **kwargs: str) -> None:
            self.store.update_task(task_id, state="FINISHED", outcome="FAILED")
            write_file(archive, path, **kwargs)

        with patch.object(zipfile.ZipFile, "write", finish_during_export):
            complete = self.client.get(f"/api/batches/{batch_id}/export")
        self.assertEqual(complete.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(complete.content)) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("batch.json"))
            for name, content in expected.items():
                self.assertEqual(
                    archive.read(f"sites/familidoo.fr/{name}"),
                    content,
                    name,
                )
        self.assertIn("sites/familidoo.fr/products.csv", names)
        self.assertIn("sites/familidoo.fr/diagnostics/failed.jsonl", names)
        self.assertNotIn("sites/familidoo.fr/secret.txt", names)
        ready = next(
            item for item in manifest["sites"] if item["site_key"] == "familidoo.fr"
        )
        self.assertEqual(ready["export_status"], "complete")
        self.assertEqual(ready["result_validity"], "CURRENT")
        self.assertTrue(ready["result_exportable"])
        self.assertEqual(ready["counts"]["valid_products"], 1)
        self.assertEqual(ready["delivery_source"], "current")
        stored = self.store.get_task(task_id)
        assert stored is not None
        self.assertEqual(ready["rule_version"], stored.plan_version)
        self.assertEqual(manifest["batch"]["counts"]["failed"], 0)
        self.assertEqual(manifest["batch"]["valid_products"], 1)
        self.assertEqual(self.client.get(f"/api/batches/{batch_id}").json()["counts"]["failed"], 1)

        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="COMPLETED",
            stop_reason="NATURAL_END",
            rule_sha256="0" * 64,
        )
        for suffix in ("", "?partial=true"):
            stale = self.client.get(f"/api/batches/{batch_id}/export{suffix}")
            self.assertEqual(stale.status_code, 200)
            with zipfile.ZipFile(io.BytesIO(stale.content)) as archive:
                stale_names = set(archive.namelist())
                stale_row = next(
                    item
                    for item in json.loads(archive.read("batch.json"))["sites"]
                    if item["site_key"] == "familidoo.fr"
                )
            self.assertEqual(stale_row["result_validity"], "STALE_RULE")
            self.assertEqual(stale_row["export_status"], "stale_rule")
            self.assertFalse(stale_row["result_exportable"])
            self.assertEqual(stale_row["files"], [])
            self.assertNotIn("sites/familidoo.fr/products.csv", stale_names)

        site_rule = self.store.get_site_rule("familidoo.fr")
        self.assertIsNotNone(site_rule)
        assert site_rule is not None
        self.store.update_task(
            task_id,
            state="FINISHED",
            outcome="PARTIAL",
            rule_sha256=site_rule.sha256,
        )
        default_partial = self.client.get(f"/api/batches/{batch_id}/export")
        self.assertEqual(default_partial.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(default_partial.content)) as archive:
            default_row = next(
                item
                for item in json.loads(archive.read("batch.json"))["sites"]
                if item["site_key"] == "familidoo.fr"
            )
            default_names = set(archive.namelist())
        self.assertEqual(default_row["result_validity"], "PARTIAL")
        self.assertEqual(default_row["export_status"], "partial")
        self.assertFalse(default_row["result_exportable"])
        self.assertNotIn("sites/familidoo.fr/products.csv", default_names)

        explicit_partial = self.client.get(
            f"/api/batches/{batch_id}/export?partial=true"
        )
        self.assertEqual(explicit_partial.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(explicit_partial.content)) as archive:
            partial_row = next(
                item
                for item in json.loads(archive.read("batch.json"))["sites"]
                if item["site_key"] == "familidoo.fr"
            )
            partial_names = set(archive.namelist())
        self.assertEqual(partial_row["result_validity"], "PARTIAL")
        self.assertTrue(partial_row["result_exportable"])
        self.assertIn("sites/familidoo.fr/products.csv", partial_names)

    def test_unknown_batch_returns_404(self) -> None:
        self.assertEqual(self.client.get("/api/batches/missing").status_code, 404)
        self.assertEqual(
            self.client.post("/api/batches/missing/start").status_code, 404
        )
        self.assertEqual(
            self.client.get("/api/batches/missing/export").status_code, 404
        )


if __name__ == "__main__":
    unittest.main()
