from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from ecom_crawler.runtime.discovery import build_discovery_payload
from ecom_crawler.runtime.models import Task, WorkItem
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app
from tests.test_control_flow import RULE

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def add_item(
    store: TaskStore,
    task_id: str,
    item_id: str,
    item_type: str,
    url: str,
    state: str,
    *,
    source: str | None,
    parent: str | None = None,
    result: dict | None = None,
) -> None:
    store.add_item(
        WorkItem(
            task_id=task_id,
            item_id=item_id,
            item_type=item_type,
            url=url,
            normalized_url=url,
            state=state,
            stage="discover" if item_type == "navigation" else "fetch",
            parent_url=parent,
            discovered_from=source,
            result=result or {},
        )
    )


class RunDiscoveryProjectionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "tasks"
        self.store = TaskStore(self.db_path)
        self.rule_path = self.root / "rule.yaml"
        self.rule_path.write_text(
            RULE.replace(
                '  url_identity: "canonical"',
                '  url_identity: "canonical"\n'
                '  notes: "分类页按页码翻页，商品链接在列表卡片内。"',
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def create_task(
        self, task_id: str = "task-discovery", **overrides: object
    ) -> Task:
        task = Task(
            task_id=task_id,
            plan_id="fixture",
            plan_version="1",
            task_type="product",
            state="FINISHED",
            outcome="COMPLETED",
            started_at="2026-12-03T10:00:00Z",
            finished_at="2026-12-03T10:10:00Z",
            rule_path=str(self.rule_path),
            **overrides,
        )
        self.store.create_task(task)
        task_dir = self.out_root / task_id
        task_dir.mkdir(parents=True)
        (task_dir / "items.jsonl").write_text("", encoding="utf-8")
        (task_dir / "requests.ndjson").write_text("", encoding="utf-8")
        return task

    def seed_mixed_run(self, task_id: str = "task-discovery") -> Task:
        task = self.create_task(task_id)
        add_item(
            self.store,
            task_id,
            "nav-listing-1",
            "navigation",
            "https://fixture.test/c/1",
            "DONE",
            source="listing",
            result={
                "advance": {"type": "page_param", "param": "page"},
                "page": 1,
                "links": 10,
                "added": 2,
            },
        )
        add_item(
            self.store,
            task_id,
            "nav-listing-2",
            "navigation",
            "https://fixture.test/c/2",
            "DONE",
            source="listing",
            parent="https://fixture.test/c/1",
            result={
                "advance": {"type": "page_param", "param": "page"},
                "page": 2,
                "links": 10,
                "added": 2,
            },
        )
        add_item(
            self.store,
            task_id,
            "nav-sitemap",
            "navigation",
            "https://fixture.test/sitemap.xml",
            "DONE",
            source="sitemap",
            result={
                "sitemap_type": "urlset",
                "compressed": True,
                "compression": "gzip",
                "origin": "robots",
                "content_encoding": "gzip",
                "locations": 4,
                "product_candidates": 2,
                "added": 1,
                "excluded": 2,
            },
        )
        add_item(
            self.store,
            task_id,
            "nav-json",
            "navigation",
            "https://fixture.test/api/products?offset=0",
            "DONE",
            source="public_json",
            result={
                "pagination": {"type": "offset", "offset": 0},
                "page": 1,
                "offset": 0,
                "items": 2,
                "added": 1,
                "next": "https://fixture.test/api/products?offset=2",
            },
        )
        add_item(
            self.store,
            task_id,
            "nav-shopify",
            "navigation",
            "https://fixture.test/products.json?page=1",
            "DONE",
            source="shopify_json",
            result={
                "page": 1,
                "products": 3,
                "added": 3,
                "direct": 2,
                "fallback": 1,
                "skipped": 0,
            },
        )
        add_item(
            self.store,
            task_id,
            "p-listing-1",
            "product",
            "https://fixture.test/p/1",
            "DONE",
            source="listing",
            parent="https://fixture.test/c/1",
        )
        add_item(
            self.store,
            task_id,
            "p-listing-2",
            "product",
            "https://fixture.test/p/2",
            "FAILED",
            source="listing",
            parent="https://fixture.test/c/2",
        )
        add_item(
            self.store,
            task_id,
            "p-sitemap",
            "product",
            "https://fixture.test/p/3",
            "DONE",
            source="sitemap",
            parent="https://fixture.test/sitemap.xml",
        )
        add_item(
            self.store,
            task_id,
            "p-json",
            "product",
            "https://fixture.test/p/4",
            "PENDING",
            source="public_json",
            parent="https://fixture.test/api/products?offset=0",
        )
        add_item(
            self.store,
            task_id,
            "p-shopify",
            "product",
            "https://fixture.test/p/5",
            "DONE",
            source="shopify_json",
            parent="https://fixture.test/products.json?page=1",
        )
        return task

    def test_projection_combines_declared_and_observed_evidence(self) -> None:
        task = self.seed_mixed_run()

        payload = build_discovery_payload(
            task, self.store, self.out_root / task.task_id
        )

        self.assertTrue(payload["available"])
        self.assertEqual(payload["declared"]["notes"], "分类页按页码翻页，商品链接在列表卡片内。")
        self.assertTrue(payload["declared"]["sources"])
        self.assertEqual(payload["evidence"]["missing"], [])
        self.assertTrue(payload["evidence"]["items_file"])
        self.assertTrue(payload["evidence"]["requests_file"])

        observed = payload["observed"]
        self.assertEqual(
            observed["totals"],
            {
                "navigation_items": 5,
                "product_urls": 5,
                "processed": 4,
                "valid": 3,
                "excluded": 0,
                "failed": 1,
                "pending": 1,
            },
        )
        sources = {entry["source"]: entry for entry in observed["sources"]}
        self.assertEqual(sources["listing"]["navigation_items"], 2)
        self.assertEqual(sources["listing"]["product_urls"], 2)
        self.assertEqual(sources["listing"]["pages"], 2)
        self.assertEqual(sources["listing"]["states"], {"DONE": 1, "FAILED": 1})
        self.assertEqual(sources["listing"]["variants"], {"page_param": 2})
        self.assertEqual(sources["listing"]["links"], 20)
        self.assertEqual(sources["listing"]["added"], 4)
        self.assertEqual(sources["public_json"]["variants"], {"offset": 1})
        self.assertEqual(sources["shopify_json"]["direct"], 2)
        self.assertEqual(sources["shopify_json"]["fallback"], 1)

        self.assertEqual(len(observed["sitemaps"]), 1)
        sitemap = observed["sitemaps"][0]
        self.assertEqual(sitemap["type"], "urlset")
        self.assertTrue(sitemap["compressed"])
        self.assertEqual(sitemap["compression"], "gzip")
        self.assertEqual(sitemap["origin"], "robots")
        self.assertEqual(sitemap["locations"], 4)
        self.assertEqual(sitemap["product_candidates"], 2)
        self.assertEqual(sitemap["excluded"], 2)

        self.assertLessEqual(len(observed["samples"]), 5 * 3)
        sample_sources = {sample["source"] for sample in observed["samples"]}
        self.assertEqual(
            sample_sources,
            {"listing", "sitemap", "public_json", "shopify_json"},
        )

    def test_old_sitemap_run_reports_missing_compression_and_origin(self) -> None:
        task = self.create_task("task-old-sitemap")
        add_item(
            self.store,
            task.task_id,
            "nav-old",
            "navigation",
            "https://fixture.test/sitemap.xml",
            "DONE",
            source="sitemap",
            result={"sitemap_type": "urlset", "locations": 1},
        )
        add_item(
            self.store,
            task.task_id,
            "p-old",
            "product",
            "https://fixture.test/p/1",
            "DONE",
            source="sitemap",
        )

        payload = build_discovery_payload(
            task, self.store, self.out_root / task.task_id
        )

        self.assertEqual(
            payload["evidence"]["missing"],
            ["sitemap_compression", "sitemap_origin"],
        )
        sitemap = payload["observed"]["sitemaps"][0]
        self.assertIsNone(sitemap["compressed"])
        self.assertIsNone(sitemap["compression"])
        self.assertIsNone(sitemap["origin"])

    def test_cleared_or_empty_runs_do_not_fake_a_full_path(self) -> None:
        cleared = self.create_task(
            "task-cleared", details_cleared_at="2026-12-03T11:00:00Z"
        )
        cleared_payload = build_discovery_payload(
            cleared, self.store, self.out_root / cleared.task_id
        )
        self.assertFalse(cleared_payload["available"])
        self.assertEqual(cleared_payload["evidence"]["reason"], "details_cleared")
        self.assertIsNone(cleared_payload["observed"])

        empty = self.create_task("task-empty")
        empty_payload = build_discovery_payload(
            empty, self.store, self.out_root / empty.task_id
        )
        self.assertFalse(empty_payload["available"])
        self.assertEqual(empty_payload["evidence"]["reason"], "no_items")

    def test_missing_rule_snapshot_does_not_fall_back_to_task_rule(self) -> None:
        task = self.create_task("task-no-rule")
        task.rule_path = str(self.root / "missing-rule.yaml")
        add_item(
            self.store,
            task.task_id,
            "p-no-rule",
            "product",
            "https://fixture.test/p/1",
            "DONE",
            source="listing",
        )

        payload = build_discovery_payload(
            task, self.store, self.out_root / task.task_id
        )

        self.assertIsNone(payload["declared"])
        self.assertIn("rule_snapshot", payload["evidence"]["missing"])

    def test_discovery_and_items_routes_are_read_only(self) -> None:
        task = self.seed_mixed_run()
        client = TestClient(
            create_app(self.db_path, self.out_root, None),
            headers=CLIENT_HEADERS,
        )

        discovery = client.get(f"/api/tasks/{task.task_id}/discovery")
        self.assertEqual(discovery.status_code, 200)
        self.assertTrue(discovery.json()["available"])

        items = client.get(
            f"/api/tasks/{task.task_id}/items?kind=product&source=sitemap"
        )
        self.assertEqual(items.status_code, 200)
        body = items.json()
        self.assertEqual(body["total"], 1)
        self.assertEqual(body["items"][0]["discovered_from"], "sitemap")
        self.assertEqual(
            body["items"][0]["parent_url"], "https://fixture.test/sitemap.xml"
        )
        self.assertIn(
            {"source": "sitemap", "count": 1},
            body["sources"],
        )
        self.assertEqual(self.store.get_task(task.task_id).state, "FINISHED")
