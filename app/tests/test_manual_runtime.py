"""Tests for manual formal runs, generic records, exports and cleanup (SPEC-127B T-04)."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import tempfile
import time
import unittest
import zipfile
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from ecom_crawler.manual.plan import compile_plan
from ecom_crawler.manual.schema import load_document
from ecom_crawler.runtime.cleanup import remove_task_components
from ecom_crawler.runtime.manual_runner import (
    ManualRuleError,
    ManualTaskRunner,
    build_manual_task,
    validate_manual_task_rule,
)
from ecom_crawler.runtime.models import FetchResult, RuleVersion, WorkbenchNode, WorkbenchTaskDef
from ecom_crawler.runtime.store import LeaseLostError, TaskStore
from ecom_crawler.runtime.worker import Worker
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def manual_document(
    rule_id: str,
    *,
    advance: dict | None = None,
    price_required: bool = False,
    key_fields: list[str] | None = None,
) -> dict:
    return {
        "schema_version": "manual-v1",
        "kind": "manual-experiment",
        "rule_id": rule_id,
        "fetch": {"engine": "static"},
        "record": {
            "mode": "rows",
            "selector": "ul.products > li.card",
            "key_fields": key_fields or ["title"],
        },
        "fields": {
            "title": {
                "label": "标题",
                "type": "text",
                "required": True,
                "output": "标题",
                "sources": [{"type": "css_text", "selector": "h2.title"}],
                "transforms": [{"op": "trim"}],
            },
            "link": {
                "label": "链接",
                "type": "url",
                "required": True,
                "output": "链接",
                "sources": [{"type": "css_attr", "selector": "a", "attr": "href"}],
            },
            "price": {
                "label": "现价",
                "type": "number",
                "required": price_required,
                "output": "现价",
                "sources": [{"type": "css_text", "selector": "span.price"}],
            },
        },
        "advance": advance or {"type": "none"},
        "output": {"format": "csv"},
    }


def page_html(
    rows: list[tuple[str, str | None, str]],
    *,
    next_href: str | None = None,
) -> bytes:
    cards = "".join(
        '<li class="card">'
        f'<h2 class="title">{title}</h2>'
        + (f'<a href="{href}">Voir</a>' if href is not None else "")
        + f'<span class="price">{price}</span>'
        "</li>"
        for title, href, price in rows
    )
    link = f'<a class="next" href="{next_href}">Suivant</a>' if next_href else ""
    return (
        f'<!doctype html><html><body><ul class="products">{cards}</ul>'
        f"{link}</body></html>"
    ).encode()


class FakeFetcher:
    def __init__(
        self,
        pages: dict[str, tuple[int, bytes, str | None] | FetchResult] | None = None,
        *,
        on_call=None,
    ) -> None:
        self.pages = pages or {}
        self.calls: list[str] = []
        self.requests = 0
        self.on_call = on_call

    def get(self, url: str, *, item_type: str | None = None) -> FetchResult:
        self.calls.append(url)
        self.requests += 1
        if self.on_call is not None:
            self.on_call(self, url)
        value = self.pages.get(url)
        if value is None:
            raise AssertionError(f"unexpected fetch URL: {url}")
        if isinstance(value, FetchResult):
            return value
        status, body, final_url = value
        return FetchResult(
            status=status,
            url=final_url or url,
            body=body,
            meta={
                "content_type": "text/html; charset=utf-8",
                "engine": "static",
            },
        )


class ManualRuntimeTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.rules_dir = self.root / "rules"
        self.rules_dir.mkdir()
        self.store = TaskStore(self.db_path)
        guard = mock.patch(
            "ecom_crawler.manual.sampling.validate_public_http_url",
            side_effect=lambda value, **kwargs: value,
        )
        guard.start()
        self.addCleanup(guard.stop)

    def _write_rule(
        self,
        document: dict,
        *,
        filename: str | None = None,
    ) -> tuple[Path, str, str]:
        loaded = load_document(document, for_publish=True)
        canonical = loaded.to_canonical_yaml()
        path = self.rules_dir / (
            filename or f"{document['rule_id']}.yaml"
        )
        path.write_text(canonical, encoding="utf-8", newline="\n")
        return path, canonical, hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def _build_task(
        self,
        *,
        task_id: str = "web-manual-1",
        document: dict | None = None,
        entry_url: str = "https://shop.example/catalog",
        max_urls: int | None = None,
        max_products: int | None = None,
        max_seconds: int | None = None,
        max_attempts: int = 2,
        rule_version: str = "2026.12.29-1",
    ):
        rule_id = f"task-{task_id}"
        document = document or manual_document(rule_id)
        path, _canonical, _digest = self._write_rule(
            document, filename=f"{rule_id}-{rule_version}.yaml"
        )
        plan = compile_plan(document, for_publish=True)
        task = build_manual_task(
            rule_path=path,
            rule_version=rule_version,
            task_id=task_id,
            plan=plan,
            entry_url=entry_url,
            max_urls=max_urls,
            max_products=max_products,
            max_seconds=max_seconds,
            max_attempts=max_attempts,
            rate_policy={"per_domain_rps": 10, "delay_ms": 0},
            site_key="shop.example",
            domain_key="shop.example",
            market="FR",
            locale="fr-FR",
        )
        return task, plan, path

    def _start_and_claim(self, task):
        self.store.create_task(task)
        self.store.request_start(task.task_id)
        claimed = self.store.claim_tasks("test-worker", 1, 30)
        self.assertEqual(len(claimed), 1)
        return claimed[0]

    def _run_claimed(
        self,
        task,
        lease,
        fetcher: FakeFetcher,
        *,
        clock=time.monotonic,
        release: bool = True,
    ) -> str:
        plan, snapshot = validate_manual_task_rule(task, task.rule_path)
        runner = ManualTaskRunner(
            self.store,
            plan,
            task,
            snapshot=snapshot,
            fetcher=fetcher,
            out_root=self.out_root,
            lease=lease,
            clock=clock,
        )
        try:
            return runner.run()
        finally:
            if release:
                self.store.release_lease(lease)

    def _run_task(
        self,
        task,
        fetcher: FakeFetcher,
        *,
        clock=time.monotonic,
    ) -> str:
        claimed_task, lease = self._start_and_claim(task)
        return self._run_claimed(claimed_task, lease, fetcher, clock=clock)

    def _client(self) -> TestClient:
        client = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(client.close)
        return client


class ManualRuntimeTests(ManualRuntimeTestBase):
    def test_next_link_run_records_csv_json_and_exports(self) -> None:
        task, _plan, _path = self._build_task(
            task_id="web-next",
            document=manual_document(
                "task-web-next",
                advance={"type": "next_link", "selector": "a.next"},
            ),
        )
        page1 = "https://shop.example/catalog"
        page2 = "https://shop.example/catalog?page=2"
        fetcher = FakeFetcher(
            {
                page1: (
                    200,
                    page_html(
                        [
                            ("Alpha", "/p/alpha", "10.00"),
                            ("Beta", "/p/beta", "20.00"),
                        ],
                        next_href="/catalog?page=2",
                    ),
                    None,
                ),
                page2: (
                    200,
                    page_html(
                        [
                            ("Gamma", "/p/gamma", "30.00"),
                            ("=Delta", "/p/delta", ""),
                        ]
                    ),
                    None,
                ),
            }
        )
        state = self._run_task(task, fetcher)
        self.assertEqual(state, "FINISHED")
        self.assertEqual(fetcher.calls, [page1, page2])
        stored = self.store.get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.task_type, "manual")
        self.assertEqual(stored.state, "FINISHED")
        self.assertEqual(stored.outcome, "COMPLETED")
        self.assertEqual(stored.stop_reason, "NATURAL_END")
        self.assertEqual(
            stored.output["manual"]["columns"], ["标题", "链接", "现价"]
        )
        self.assertEqual(stored.output["manual"]["fields"], [
            {
                "key": "title",
                "label": "标题",
                "type": "text",
                "required": True,
                "output": "标题",
            },
            {
                "key": "link",
                "label": "链接",
                "type": "url",
                "required": True,
                "output": "链接",
            },
            {
                "key": "price",
                "label": "现价",
                "type": "number",
                "required": False,
                "output": "现价",
            },
        ])
        self.assertEqual(self.store.items(task.task_id), [])
        records = self.store.list_manual_records(task.task_id)
        self.assertEqual(len(records), 4)
        self.assertEqual(
            [record["values"]["title"] for record in records],
            ["Alpha", "Beta", "Gamma", "=Delta"],
        )
        self.assertEqual(
            records[0]["values"]["link"], "https://shop.example/p/alpha"
        )
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["task_type"], "manual")
        self.assertEqual(result["stop_detail_code"], "no_next_link")
        self.assertFalse(result["partial_scope"])
        self.assertEqual(
            result["counts"],
            {"records": 4, "pages": 2, "matched": 4, "duplicates": 0, "conflicts": 0},
        )
        self.assertEqual(result["columns"], ["标题", "链接", "现价"])

        csv_text = (self.out_root / task.task_id / "records.csv").read_text(
            encoding="utf-8"
        )
        rows = list(csv.reader(io.StringIO(csv_text)))
        self.assertEqual(rows[0], ["标题", "链接", "现价"])
        self.assertEqual(rows[1][0], "Alpha")
        self.assertEqual(rows[1][2], "10.0")
        self.assertEqual(rows[3][0], "Gamma")
        self.assertEqual(rows[4][0], "'=Delta")
        self.assertEqual(rows[4][2], "")
        json_rows = json.loads(
            (self.out_root / task.task_id / "records.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(len(json_rows), 4)
        self.assertEqual(json_rows[0], {
            "标题": "Alpha",
            "链接": "https://shop.example/p/alpha",
            "现价": 10.0,
        })
        self.assertIsInstance(json_rows[2]["现价"], (int, float))
        self.assertIsNone(json_rows[3]["现价"])
        self.assertEqual(json_rows[3]["标题"], "=Delta")

        client = self._client()
        preview = client.get(f"/api/tasks/{task.task_id}/csv?limit=2")
        self.assertEqual(preview.status_code, 200, preview.text)
        payload = preview.json()
        self.assertEqual(payload["columns"], ["标题", "链接", "现价"])
        self.assertEqual(payload["total"], 4)
        self.assertEqual(len(payload["rows"]), 2)
        self.assertEqual(payload["source"], "manual_records")
        searched = client.get(
            f"/api/tasks/{task.task_id}/csv?q=gamma&field=all&limit=10"
        ).json()
        self.assertEqual(searched["matched_total"], 1)
        sorted_preview = client.get(
            f"/api/tasks/{task.task_id}/csv?sort=标题&order=desc&limit=10"
        )
        self.assertEqual(sorted_preview.status_code, 200, sorted_preview.text)
        self.assertEqual(
            [row["标题"] for row in sorted_preview.json()["rows"]],
            ["Gamma", "Beta", "Alpha", "=Delta"],
        )
        unknown_sort = client.get(
            f"/api/tasks/{task.task_id}/csv?sort=不存在&limit=10"
        )
        self.assertEqual(unknown_sort.status_code, 200, unknown_sort.text)
        self.assertEqual(
            [row["标题"] for row in unknown_sort.json()["rows"]],
            ["Alpha", "Beta", "Gamma", "=Delta"],
        )
        download_csv = client.get(f"/api/tasks/{task.task_id}/download/csv")
        self.assertEqual(download_csv.status_code, 200, download_csv.text)
        self.assertTrue(download_csv.headers["content-type"].startswith("text/csv"))
        self.assertIn('filename="shop.example-', download_csv.headers["content-disposition"])
        self.assertIn("-records.csv", download_csv.headers["content-disposition"])
        self.assertIn("标题,链接,现价", download_csv.text)
        download_json = client.get(f"/api/tasks/{task.task_id}/download/json")
        self.assertEqual(download_json.status_code, 200, download_json.text)
        self.assertEqual(json.loads(download_json.content)[2]["现价"], 30.0)
        jsonl = client.get(f"/api/tasks/{task.task_id}/download/jsonl")
        self.assertEqual(jsonl.status_code, 409)
        self.assertEqual(jsonl.json()["error"]["code"], "DATA_NOT_AVAILABLE")
        summary = client.get(f"/api/tasks/{task.task_id}/download/summary")
        self.assertEqual(summary.status_code, 200)
        exported = client.get(f"/api/tasks/{task.task_id}/export")
        self.assertEqual(exported.status_code, 200, exported.text)
        with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("export.json"))
            self.assertNotIn("products.csv", names)
            self.assertTrue(
                {"records.csv", "records.json", "task-result.json", "export.json"}
                <= names
            )
            self.assertEqual(
                archive.read("records.csv").decode("utf-8"), csv_text
            )
        self.assertEqual(manifest["task_type"], "manual")
        self.assertEqual(manifest["columns"], ["标题", "链接", "现价"])
        self.assertFalse(manifest["partial_scope"])
        self.assertEqual(manifest["stop_reason"], "NATURAL_END")

    def test_page_param_dedupes_conflicts_missing_keys_and_natural_empty_page(self) -> None:
        entry = "https://shop.example/catalog?sort=new&page=1"
        task, _plan, _path = self._build_task(
            task_id="web-param",
            entry_url=entry,
            document=manual_document(
                "task-web-param",
                advance={"type": "page_param", "param": "page", "start": 1},
                key_fields=["link"],
            ),
        )
        page1 = entry
        page2 = "https://shop.example/catalog?sort=new&page=2"
        page3 = "https://shop.example/catalog?sort=new&page=3"
        fetcher = FakeFetcher(
            {
                page1: (
                    200,
                    page_html(
                        [
                            ("Alpha", "/p/a", "10"),
                            ("Beta", "/p/b", "20"),
                            ("NoLink", None, "5"),
                        ]
                    ),
                    None,
                ),
                page2: (
                    200,
                    page_html(
                        [
                            ("Alpha", "/p/a", "10"),
                            ("Alpha conflict", "/p/a", "99"),
                            ("Gamma", "/p/g", "30"),
                        ]
                    ),
                    None,
                ),
                page3: (200, page_html([]), None),
            }
        )
        state = self._run_task(task, fetcher)
        self.assertEqual(state, "FINISHED")
        self.assertEqual(fetcher.calls, [page1, page2, page3])
        stored = self.store.get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.outcome, "COMPLETED")
        self.assertEqual(stored.stop_reason, "NATURAL_END")
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["stop_detail_code"], "empty_page")
        self.assertEqual(
            result["counts"],
            {"records": 5, "pages": 3, "matched": 6, "duplicates": 1, "conflicts": 2},
        )
        records = self.store.list_manual_records(task.task_id)
        self.assertEqual(len(records), 5)
        self.assertEqual(
            [record["values"]["title"] for record in records],
            ["Alpha", "Beta", "NoLink", "Alpha conflict", "Gamma"],
        )
        no_link = records[2]
        self.assertTrue(
            any(issue["code"] == "KEY_MISSING" for issue in no_link["issues"])
        )
        conflicted = [
            record
            for record in records
            if any(issue["code"] == "KEY_CONFLICT" for issue in record["issues"])
        ]
        self.assertEqual(len(conflicted), 2)
        self.assertEqual(
            sorted(record["values"]["price"] for record in conflicted),
            [10.0, 99.0],
        )

    def test_natural_end_variants(self) -> None:
        cases = {
            "none": ("advance_none", 1),
            "no_next": ("no_next_link", 1),
            "loop": ("url_loop", 2),
            "no_new": ("no_new_rows", 2),
        }
        for name, (expected_code, expected_calls) in cases.items():
            with self.subTest(name=name):
                task_id = f"web-natural-{name}"
                advance = (
                    {"type": "none"}
                    if name == "none"
                    else {"type": "next_link", "selector": "a.next"}
                )
                task, _plan, _path = self._build_task(
                    task_id=task_id,
                    document=manual_document(
                        f"task-{task_id}", advance=advance
                    ),
                )
                entry = "https://shop.example/catalog"
                page2 = "https://shop.example/catalog?page=2"
                if name in {"none", "no_next"}:
                    pages = {
                        entry: (200, page_html([("Alpha", "/p/a", "10")]), None)
                    }
                elif name == "loop":
                    pages = {
                        entry: (
                            200,
                            page_html(
                                [("Alpha", "/p/a", "10")],
                                next_href="/catalog?page=2",
                            ),
                            None,
                        ),
                        page2: (
                            200,
                            page_html(
                                [("Beta", "/p/b", "20")],
                                next_href="/catalog",
                            ),
                            None,
                        ),
                    }
                else:
                    pages = {
                        entry: (
                            200,
                            page_html(
                                [("Alpha", "/p/a", "10")],
                                next_href="/catalog?page=2",
                            ),
                            None,
                        ),
                        page2: (
                            200,
                            page_html([("Alpha", "/p/a", "10")]),
                            None,
                        ),
                    }
                fetcher = FakeFetcher(pages)
                self.assertEqual(self._run_task(task, fetcher), "FINISHED")
                self.assertEqual(len(fetcher.calls), expected_calls)
                stored = self.store.get_task(task_id)
                assert stored is not None
                self.assertEqual(stored.stop_reason, "NATURAL_END")
                self.assertEqual(stored.outcome, "COMPLETED")
                result = json.loads(
                    (self.out_root / task_id / "task-result.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(result["stop_detail_code"], expected_code)
                self.assertFalse(result["partial_scope"])

    def test_error_stops_keep_committed_records_and_mark_partial(self) -> None:
        entry = "https://shop.example/catalog"
        page2 = "https://shop.example/catalog?page=2"
        scenarios = {
            "scope": (
                {
                    entry: (
                        200,
                        page_html(
                            [("Alpha", "/p/a", "10")],
                            next_href="https://other.example/page2",
                        ),
                        None,
                    )
                },
                1,
                "OTHER",
                "advance_out_of_scope",
                "PARTIAL",
            ),
            "challenge": (
                {
                    entry: (
                        200,
                        page_html(
                            [("Alpha", "/p/a", "10")],
                            next_href="/catalog?page=2",
                        ),
                        None,
                    ),
                    page2: (
                        403,
                        (
                            b"<html><title>Just a moment...</title>"
                            b"<body>challenge-platform</body></html>"
                        ),
                        None,
                    ),
                },
                1,
                "ACCESS_DENIED",
                "challenge_unresolved",
                "PARTIAL",
            ),
            "http500": (
                {
                    entry: (
                        200,
                        page_html(
                            [("Alpha", "/p/a", "10")],
                            next_href="/catalog?page=2",
                        ),
                        None,
                    ),
                    page2: (500, b"<html><body>error</body></html>", None),
                },
                1,
                "OTHER",
                "fetch_failed",
                "PARTIAL",
            ),
            "first_empty": (
                {entry: (200, page_html([]), None)},
                0,
                "OTHER",
                "no_rows",
                "FAILED",
            ),
            "first_challenge": (
                {
                    entry: (
                        403,
                        (
                            b"<html><title>Just a moment...</title>"
                            b"<body>challenge-platform</body></html>"
                        ),
                        None,
                    )
                },
                0,
                "ACCESS_DENIED",
                "challenge_unresolved",
                "FAILED",
            ),
        }
        for name, (pages, records_expected, stop_reason, detail_code, outcome) in scenarios.items():
            with self.subTest(name=name):
                task_id = f"web-error-{name}"
                task, _plan, _path = self._build_task(
                    task_id=task_id,
                    document=manual_document(
                        f"task-{task_id}",
                        advance={"type": "next_link", "selector": "a.next"},
                    ),
                )
                fetcher = FakeFetcher(pages)
                self.assertEqual(self._run_task(task, fetcher), "FINISHED")
                self.assertEqual(
                    self.store.count_manual_records(task_id), records_expected
                )
                stored = self.store.get_task(task_id)
                assert stored is not None
                self.assertEqual(stored.outcome, outcome)
                self.assertEqual(stored.stop_reason, stop_reason)
                result = json.loads(
                    (self.out_root / task_id / "task-result.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(result["stop_detail_code"], detail_code)
                self.assertEqual(result["partial_scope"], outcome == "PARTIAL")
                client = self._client()
                exported = client.get(f"/api/tasks/{task_id}/export")
                self.assertEqual(exported.status_code, 200, exported.text)
                with zipfile.ZipFile(io.BytesIO(exported.content)) as archive:
                    manifest = json.loads(archive.read("export.json"))
                self.assertEqual(manifest["stop_reason"], stop_reason)
                self.assertEqual(manifest["partial_scope"], outcome == "PARTIAL")

    def test_budget_limits_stop_and_preserve_committed_page(self) -> None:
        entry = "https://shop.example/catalog"
        page2 = "https://shop.example/catalog?page=2"
        pages = {
            entry: (
                200,
                page_html(
                    [
                        ("Alpha", "/p/a", "10"),
                        ("Beta", "/p/b", "20"),
                        ("Gamma", "/p/g", "30"),
                    ],
                    next_href="/catalog?page=2",
                ),
                None,
            ),
            page2: (200, page_html([("Delta", "/p/d", "40")]), None),
        }
        scenarios = [
            ("products", {"max_products": 2}, 1, 3, "max_products", "PARTIAL"),
            ("urls", {"max_urls": 1}, 1, 3, "max_urls", "PARTIAL"),
            ("requests", {"max_requests": 1}, 1, 3, "max_requests", "PARTIAL"),
            ("seconds", {"max_seconds": 0}, 0, 0, "max_seconds", "FAILED"),
        ]
        for name, limits, expected_calls, expected_records, code, outcome in scenarios:
            with self.subTest(name=name):
                task_id = f"web-budget-{name}"
                task, _plan, _path = self._build_task(
                    task_id=task_id,
                    document=manual_document(
                        f"task-{task_id}",
                        advance={"type": "next_link", "selector": "a.next"},
                    ),
                    max_urls=limits.get("max_urls"),
                    max_products=limits.get("max_products"),
                    max_seconds=limits.get("max_seconds"),
                )
                if "max_requests" in limits:
                    task.limits["max_requests"] = limits["max_requests"]
                fetcher = FakeFetcher(pages)
                self.assertEqual(self._run_task(task, fetcher), "FINISHED")
                self.assertEqual(len(fetcher.calls), expected_calls)
                self.assertEqual(
                    self.store.count_manual_records(task_id), expected_records
                )
                stored = self.store.get_task(task_id)
                assert stored is not None
                self.assertEqual(stored.stop_reason, "BUDGET_EXHAUSTED")
                self.assertEqual(stored.outcome, outcome)
                result = json.loads(
                    (self.out_root / task_id / "task-result.json").read_text(
                        encoding="utf-8"
                    )
                )
                self.assertEqual(result["stop_detail_code"], code)

    def test_pause_persists_checkpoint_and_resume_does_not_duplicate(self) -> None:
        entry = "https://shop.example/catalog?page=1"
        page2 = "https://shop.example/catalog?page=2"
        task, _plan, _path = self._build_task(
            task_id="web-pause",
            entry_url=entry,
            document=manual_document(
                "task-web-pause",
                advance={"type": "next_link", "selector": "a.next"},
            ),
        )
        phases = {"paused": False}

        def on_call(fetcher: FakeFetcher, url: str) -> None:
            if url == page2 and not phases["paused"]:
                phases["paused"] = True
                self.store.request_pause("web-pause")

        pages = {
            entry: (
                200,
                page_html(
                    [("Alpha", "/p/a", "10")], next_href="/catalog?page=2"
                ),
                None,
            ),
            page2: (
                200,
                page_html(
                    [("Beta", "/p/b", "20")], next_href="/catalog?page=3"
                ),
                None,
            ),
            "https://shop.example/catalog?page=3": (
                200,
                page_html([("Gamma", "/p/g", "30")]),
                None,
            ),
        }
        first_fetcher = FakeFetcher(pages, on_call=on_call)
        claimed_task, lease = self._start_and_claim(task)
        self.assertEqual(
            self._run_claimed(claimed_task, lease, first_fetcher), "PAUSED"
        )
        self.assertEqual(first_fetcher.calls, [entry, page2])
        paused = self.store.get_task("web-pause")
        assert paused is not None
        self.assertEqual(paused.state, "PAUSED")
        self.assertEqual(self.store.count_manual_records("web-pause"), 2)
        checkpoint = paused.counters["manual_checkpoint"]
        self.assertEqual(checkpoint["page_index"], 2)
        self.assertEqual(
            checkpoint["next_url"], "https://shop.example/catalog?page=3"
        )
        self.assertEqual(checkpoint["next_page_index"], 3)

        resumed = self.store.request_resume("web-pause")
        self.assertEqual(resumed.state, "QUEUED")
        claimed = self.store.claim_tasks("test-worker-2", 1, 30)
        self.assertEqual(len(claimed), 1)
        resumed_task, resumed_lease = claimed[0]
        second_fetcher = FakeFetcher(pages)
        self.assertEqual(
            self._run_claimed(resumed_task, resumed_lease, second_fetcher),
            "FINISHED",
        )
        self.assertEqual(
            second_fetcher.calls, ["https://shop.example/catalog?page=3"]
        )
        records = self.store.list_manual_records("web-pause")
        self.assertEqual(len(records), 3)
        self.assertEqual(
            [record["values"]["title"] for record in records],
            ["Alpha", "Beta", "Gamma"],
        )
        stored = self.store.get_task("web-pause")
        assert stored is not None
        self.assertEqual(stored.outcome, "COMPLETED")
        self.assertEqual(stored.stop_reason, "NATURAL_END")

    def test_lease_loss_requeues_from_last_committed_page(self) -> None:
        entry = "https://shop.example/catalog?page=1"
        page2 = "https://shop.example/catalog?page=2"
        task, _plan, _path = self._build_task(
            task_id="web-crash",
            entry_url=entry,
            document=manual_document(
                "task-web-crash",
                advance={"type": "next_link", "selector": "a.next"},
            ),
        )
        pages = {
            entry: (
                200,
                page_html(
                    [("Alpha", "/p/a", "10")], next_href="/catalog?page=2"
                ),
                None,
            ),
            page2: (200, page_html([("Beta", "/p/b", "20")]), None),
        }
        expired = {"done": False}

        def expire_lease(fetcher: FakeFetcher, url: str) -> None:
            if url == page2 and not expired["done"]:
                expired["done"] = True
                with self.store._connect() as connection:
                    connection.execute(
                        "UPDATE tasks SET lease_expires_at = 0 WHERE task_id = ?",
                        ("web-crash",),
                    )

        first_fetcher = FakeFetcher(pages, on_call=expire_lease)
        claimed_task, lease = self._start_and_claim(task)
        with self.assertRaises(LeaseLostError):
            self._run_claimed(claimed_task, lease, first_fetcher)
        self.assertEqual(len(first_fetcher.calls), 2)
        self.assertEqual(self.store.count_manual_records("web-crash"), 1)
        crashed = self.store.get_task("web-crash")
        assert crashed is not None
        self.assertEqual(crashed.state, "RUNNING")
        report = self.store.settle_expired_tasks()
        self.assertIn("web-crash", report["task_ids"])
        requeued = self.store.get_task("web-crash")
        assert requeued is not None
        self.assertEqual(requeued.state, "QUEUED")
        self.assertIn("recovered_at", requeued.output)
        claimed = self.store.claim_tasks("test-worker-2", 1, 30)
        self.assertEqual(len(claimed), 1)
        resumed_task, resumed_lease = claimed[0]
        second_fetcher = FakeFetcher(pages)
        self.assertEqual(
            self._run_claimed(resumed_task, resumed_lease, second_fetcher),
            "FINISHED",
        )
        self.assertEqual(second_fetcher.calls, [page2])
        records = self.store.list_manual_records("web-crash")
        self.assertEqual(len(records), 2)
        self.assertEqual(
            [(record["page_index"], record["values"]["title"]) for record in records],
            [(1, "Alpha"), (2, "Beta")],
        )
        result = json.loads(
            (self.out_root / "web-crash" / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertIn("takeover", result["recovery"])
        stored = self.store.get_task("web-crash")
        assert stored is not None
        self.assertEqual(stored.outcome, "COMPLETED")

    def test_cancel_preserves_committed_records_and_recovery_export(self) -> None:
        entry = "https://shop.example/catalog?page=1"
        page2 = "https://shop.example/catalog?page=2"
        task, _plan, _path = self._build_task(
            task_id="web-cancel",
            entry_url=entry,
            document=manual_document(
                "task-web-cancel",
                advance={"type": "next_link", "selector": "a.next"},
            ),
        )
        pages = {
            entry: (
                200,
                page_html(
                    [("Alpha", "/p/a", "10")], next_href="/catalog?page=2"
                ),
                None,
            ),
            page2: (200, page_html([("Beta", "/p/b", "20")]), None),
        }
        cancelled = {"done": False}

        def cancel_on_second(fetcher: FakeFetcher, url: str) -> None:
            if url == page2 and not cancelled["done"]:
                cancelled["done"] = True
                self.store.request_cancel("web-cancel")

        fetcher = FakeFetcher(pages, on_call=cancel_on_second)
        self.assertEqual(self._run_task(task, fetcher), "CANCELLED")
        self.assertEqual(fetcher.calls, [entry, page2])
        stored = self.store.get_task("web-cancel")
        assert stored is not None
        self.assertEqual(stored.state, "CANCELLED")
        self.assertEqual(stored.outcome, "CANCELLED")
        self.assertEqual(stored.stop_reason, "USER_CANCELLED")
        self.assertEqual(self.store.count_manual_records("web-cancel"), 1)
        result = json.loads(
            (self.out_root / "web-cancel" / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["outcome"], "CANCELLED")
        self.assertTrue(result["partial_scope"])
        client = self._client()
        self.assertEqual(
            client.get("/api/tasks/web-cancel/download/csv").status_code, 200
        )
        self.assertEqual(
            client.get("/api/tasks/web-cancel/download/json").status_code, 200
        )

        # Recover a cancelled task that lost its exported files before publishing.
        for name in ("records.csv", "records.json", "task-result.json"):
            (self.out_root / "web-cancel" / name).unlink()
        output = dict(stored.output)
        output["recovery_export_pending"] = 1
        self.store.update_task("web-cancel", output=output)
        worker = Worker(self.store, out_root=self.out_root, max_tasks=1)
        self.assertEqual(worker.run_once(), 0)
        recovered = self.store.get_task("web-cancel")
        assert recovered is not None
        self.assertNotIn("recovery_export_pending", recovered.output)
        self.assertTrue((self.out_root / "web-cancel" / "records.csv").is_file())
        self.assertTrue((self.out_root / "web-cancel" / "records.json").is_file())
        self.assertTrue((self.out_root / "web-cancel" / "task-result.json").is_file())

    def test_commit_page_is_idempotent_and_snapshot_is_locked(self) -> None:
        task, plan, path = self._build_task(task_id="web-idem")
        _claimed_task, lease = self._start_and_claim(task)
        try:
            record = {
                "row_index": 0,
                "key": {"title": "Alpha"},
                "values": {"title": "Alpha", "link": "https://shop.example/p/a", "price": 10.0},
                "issues": [],
                "key_hash": "k",
                "output_hash": "o",
            }
            counters = {"manual_checkpoint": {"page_index": 1, "pages_scanned": 1}}
            for _ in range(2):
                self.store.commit_manual_page(
                    "web-idem",
                    lease=lease,
                    page_index=1,
                    page_url="https://shop.example/catalog",
                    requested_url="https://shop.example/catalog",
                    http_status=200,
                    records=[record],
                    update_records=[],
                    counters=counters,
                )
            self.assertEqual(self.store.count_manual_records("web-idem"), 1)
        finally:
            self.store.release_lease(lease)

        tampered = self.store.get_task("web-idem")
        assert tampered is not None
        tampered.output["manual"]["columns"] = ["另一列"]
        with self.assertRaises(ManualRuleError):
            validate_manual_task_rule(tampered, path)
        self.assertEqual(plan.columns, ("标题", "链接", "现价"))

    def test_invalid_manual_task_rule_fails_with_plan_error_and_stopped_outputs(self) -> None:
        task, _plan, path = self._build_task(task_id="web-plan-error")
        path.write_text("schema_version: manual-v1\nkind: broken\n", encoding="utf-8")
        self.store.create_task(task)
        self.store.request_start(task.task_id)
        worker = Worker(self.store, out_root=self.out_root, max_tasks=1)
        self.assertEqual(worker.run_once(), 1)
        stored = self.store.get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.state, "FINISHED")
        self.assertEqual(stored.outcome, "FAILED")
        self.assertEqual(stored.stop_reason, "PLAN_ERROR")
        self.assertEqual(self.store.count_manual_records(task.task_id), 0)
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["stop_reason"], "PLAN_ERROR")
        self.assertIn("records.csv", {
            path.name for path in (self.out_root / task.task_id).iterdir()
        })

    def test_cleanup_results_and_purge_remove_manual_records_and_files(self) -> None:
        task, _plan, _path = self._build_task(task_id="web-cleanup-a")
        fetcher = FakeFetcher(
            {
                "https://shop.example/catalog": (
                    200,
                    page_html([("Alpha", "/p/a", "10")]),
                    None,
                )
            }
        )
        self._run_task(task, fetcher)
        task_dir = self.out_root / "web-cleanup-a"
        self.assertTrue((task_dir / "records.csv").is_file())
        removed = remove_task_components(task_dir, ["results.csv"])
        self.assertGreaterEqual(removed["files"], 1)
        self.assertFalse((task_dir / "records.csv").exists())
        self.store.mark_task_components(["web-cleanup-a"], components=["results.csv"])
        self.assertEqual(self.store.count_manual_records("web-cleanup-a"), 0)
        cleared = self.store.get_task("web-cleanup-a")
        assert cleared is not None
        self.assertIsNotNone(cleared.results_cleared_at)
        client = self._client()
        blocked = client.get("/api/tasks/web-cleanup-a/download/csv")
        self.assertEqual(blocked.status_code, 409)
        self.assertEqual(blocked.json()["error"]["code"], "RESULTS_CLEARED")

        other, _plan2, _path2 = self._build_task(task_id="web-cleanup-b")
        self._run_task(
            other,
            FakeFetcher(
                {
                    "https://shop.example/catalog": (
                        200,
                        page_html([("Beta", "/p/b", "20")]),
                        None,
                    )
                }
            ),
        )
        self.assertEqual(self.store.count_manual_records("web-cleanup-b"), 1)
        purged = self.store.purge_run("web-cleanup-b")
        self.assertEqual(purged["task_id"], "web-cleanup-b")
        self.assertEqual(self.store.count_manual_records("web-cleanup-b"), 0)
        self.assertIsNone(self.store.get_task("web-cleanup-b"))

    def test_workbench_start_preview_and_start_run_manual_task(self) -> None:
        node_id = "n-manual"
        rule_id = f"task-{node_id}"
        version = "2026.12.29-1"
        filename = f"{rule_id}-{version}.yaml"
        document = manual_document(rule_id)
        _path, _canonical, digest = self._write_rule(document, filename=filename)
        self.store.create_workbench_task(
            WorkbenchNode(node_id=node_id, node_type="task", name="Manual Shop"),
            WorkbenchTaskDef(
                node_id=node_id,
                input_url="https://shop.example/catalog",
                domain="shop.example",
                site_key="shop.example",
                country="FR",
                language="fr",
                market="FR",
                rule_id=rule_id,
                rule_version=version,
                rule_path=filename,
                task_type="product",
                collection_mode="sample",
                limits={
                    "max_urls": 2,
                    "max_products": 10,
                    "max_seconds": 60,
                    "max_attempts": 2,
                },
                proxy=None,
            ),
        )
        self.store.create_rule_version(
            RuleVersion(
                rule_id=rule_id,
                rule_version=version,
                sha256=digest,
                package_sha256=digest,
                path=filename,
                status="active",
                activated_at="2026-12-29T00:00:00Z",
                activated_by="test",
            )
        )
        self.store.create_manual_trial(
            trial_id="trial-manual-workbench",
            draft_id="md-manual-workbench",
            node_id=node_id,
            rule_id=rule_id,
            revision=1,
            document_sha256=digest,
            compiler_version="test",
            target_fingerprint="test",
            sample_id="sample-manual-workbench",
            sample_sha256="0" * 64,
            engine="static",
            verify_advance=False,
            passed=True,
            summary={},
        )
        self.store.bind_manual_trial_to_rule(
            "trial-manual-workbench",
            rule_id=rule_id,
            rule_version=version,
            sha256=digest,
        )
        client = self._client()
        preview = client.get(f"/api/workbench/tasks/{node_id}/start-preview")
        self.assertEqual(preview.status_code, 200, preview.text)
        preview_data = preview.json()
        self.assertTrue(preview_data["can_start"], preview_data["blockers"])
        self.assertEqual(preview_data["task_type"], "manual")
        self.assertEqual(preview_data["collection_mode"], "formal")
        self.assertTrue(preview_data["rule"]["manual"])
        self.assertEqual(
            preview_data["rule"]["columns"], ["标题", "链接", "现价"]
        )
        self.assertFalse(preview_data["browser"]["required"])
        self.assertEqual(preview_data["blockers"], [])
        rejected_sample = client.post(
            f"/api/workbench/tasks/{node_id}/start",
            json={"sample_url": "https://shop.example/catalog"},
        )
        self.assertEqual(rejected_sample.status_code, 400)
        self.assertEqual(
            rejected_sample.json()["error"]["code"], "INVALID_START_REQUEST"
        )
        started = client.post(f"/api/workbench/tasks/{node_id}/start", json={})
        self.assertEqual(started.status_code, 202, started.text)
        task_id = started.json()["task"]["task_id"]
        task = self.store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.task_type, "manual")
        self.assertEqual(task.plan_id, rule_id)
        self.assertEqual(task.plan_version, version)
        self.assertEqual(task.rule_sha256, digest)
        self.assertEqual(task.input["collection_mode"], "formal")
        self.assertEqual(task.input["run_scope"], "full")
        self.assertEqual(task.output["manual"]["columns"], ["标题", "链接", "现价"])
        self.assertEqual(task.limits["max_urls"], 2)

        fetcher = FakeFetcher(
            {
                "https://shop.example/catalog": (
                    200,
                    page_html([("Alpha", "/p/a", "10")]),
                    None,
                )
            }
        )

        @contextmanager
        def fake_factory(context):
            yield fetcher

        worker = Worker(
            self.store,
            out_root=self.out_root,
            max_tasks=1,
            fetcher_factory=fake_factory,
        )
        self.assertEqual(worker.run_once(), 1)
        finished = self.store.get_task(task_id)
        assert finished is not None
        self.assertEqual(finished.state, "FINISHED")
        self.assertEqual(finished.outcome, "COMPLETED")
        self.assertEqual(self.store.count_manual_records(task_id), 1)
        self.assertEqual(fetcher.calls, ["https://shop.example/catalog"])

        workbench_export = client.get(f"/api/workbench/tasks/{node_id}/export")
        self.assertEqual(workbench_export.status_code, 200, workbench_export.text)
        with zipfile.ZipFile(io.BytesIO(workbench_export.content)) as archive:
            names = set(archive.namelist())
            manifest = json.loads(archive.read("export.json"))
            self.assertTrue({"records.csv", "records.json", "task-result.json"} <= names)
        self.assertIn(
            manifest["selection"], {"current_data", "current_partial_data"}
        )
        detail = client.get(f"/api/workbench/tasks/{node_id}")
        self.assertEqual(detail.status_code, 200, detail.text)
        detail_data = detail.json()
        self.assertEqual(detail_data["current_result_run"]["task_type"], "manual")
        self.assertEqual(detail_data["data"]["validity"], "CURRENT")
        self.assertEqual(detail_data["data"]["current"]["counts"]["records"], 1)
        self.assertEqual(detail_data["rule"]["rule_kind"], "manual")
        tree = client.get("/api/workbench/tree")
        self.assertEqual(tree.status_code, 200, tree.text)
        node = next(
            item for item in tree.json()["nodes"] if item["node_id"] == node_id
        )
        self.assertEqual(node["rule_kind"], "manual")
        self.assertEqual(node["data_count"], 1)


if __name__ == "__main__":
    unittest.main()
