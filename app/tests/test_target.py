from __future__ import annotations

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from ecom_crawler.runtime.models import WorkbenchNode, WorkbenchTaskDef, utc_now
from ecom_crawler.runtime.rule import RulePackage
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.target import (
    parse_site_text,
    parse_sites,
    target_entry_mode,
)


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
        rule = self._rule([{"type": "listing", "url": f"{entry}12-poussette"}])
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


class TargetSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.store = TaskStore(self.root / "tasks.db")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_schema_has_no_batch_objects(self) -> None:
        with closing(sqlite3.connect(self.root / "tasks.db")) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            task_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(tasks)")
            }
            build_columns = {
                row[1] for row in connection.execute("PRAGMA table_info(builds)")
            }
            feedback_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(quality_feedback)")
            }
            definition_columns = {
                row[1]
                for row in connection.execute(
                    "PRAGMA table_info(workbench_task_defs)"
                )
            }
        self.assertNotIn("batches", tables)
        self.assertNotIn("batch_sites", tables)
        self.assertNotIn("workbench_batch_imports", tables)
        self.assertIn("builds", tables)
        self.assertNotIn("batch_id", task_columns)
        self.assertNotIn("batch_id", build_columns)
        self.assertNotIn("batch_id", feedback_columns)
        self.assertNotIn("batch_id", definition_columns)

    def test_old_batch_tables_are_dropped_on_open(self) -> None:
        db = self.root / "legacy.db"
        with closing(sqlite3.connect(db)) as connection:
            connection.execute(
                "CREATE TABLE batches (batch_id TEXT PRIMARY KEY, name TEXT)"
            )
            connection.execute(
                "CREATE TABLE batch_sites (batch_id TEXT, site_key TEXT)"
            )
            connection.execute(
                "CREATE TABLE workbench_batch_imports "
                "(batch_id TEXT PRIMARY KEY, parent_id TEXT)"
            )
        reopened = TaskStore(db)
        with closing(sqlite3.connect(db)) as connection:
            tables = {
                row[0]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
        self.assertNotIn("batches", tables)
        self.assertNotIn("batch_sites", tables)
        self.assertNotIn("workbench_batch_imports", tables)
        self.assertIsNotNone(reopened)

    def test_formal_task_legacy_trial_limits_are_cleared_on_open(self) -> None:
        now = utc_now()
        for node_id, limits in (
            (
                "n-legacy-trial",
                {"max_urls": 100, "max_products": 20, "max_seconds": 180},
            ),
            (
                "n-custom-budget",
                {"max_urls": 7, "max_products": 3, "max_seconds": 40},
            ),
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
        # Simulate a ledger written before schema versioning was introduced.
        with closing(sqlite3.connect(self.root / "tasks.db")) as connection:
            connection.execute("PRAGMA user_version = 0")
            connection.commit()
        reopened = TaskStore(self.root / "tasks.db")
        legacy = reopened.get_workbench_task_def("n-legacy-trial")
        custom = reopened.get_workbench_task_def("n-custom-budget")
        assert legacy is not None and custom is not None
        self.assertEqual(legacy.limits, {})
        self.assertEqual(
            custom.limits,
            {"max_urls": 7, "max_products": 3, "max_seconds": 40},
        )
