from __future__ import annotations

import contextlib
import csv
import gzip
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self
from unittest.mock import patch

from ecom_crawler.cli import main
from ecom_crawler.execution import build_task, submit_task
from ecom_crawler.runtime.fetcher import DomainLimiter
from ecom_crawler.runtime.lock import worker_lock
from ecom_crawler.runtime.models import FetchResult, Task, WorkItem
from ecom_crawler.runtime.rule import load_rule
from ecom_crawler.runtime.runner import TaskRunner
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.worker import Worker

RULE = """\
schema_version: "1.1"
rule_id: "control-fixture"
rule_version: "1.0.0"
kind: declarative
status: candidate

site:
  name: "Control Fixture"
  entry_urls: ["https://fixture.test/"]
  allowed_origins: ["https://fixture.test"]
  allowed_path_prefixes: ["/"]
  market: "GB"
  locale: "en-GB"
  currency: "GBP"

scope:
  include: ['^/p1\\.html$']
  exclude: []
  max_products: 5
  max_seconds: 30

capabilities:
  discovery: true
  product: true

discovery:
  strategies: ["entry_links"]
  entry_url: "https://fixture.test/"
  link_selector: "a.product"
  product_url_patterns: ['^/p1\\.html$']
  url_identity: "canonical"

fetch:
  default_engine: "static"
  concurrency: 1
  delay_ms: 1000
  retry: {max_attempts: 1, backoff_ms: 10}
  timeout_ms: 1000
  browser: false
  login: false
  challenge_handling: "none"

extract:
  fields:
    name:
      required: true
      fallbacks:
        - {type: css_text, selector: "h1", label: "h1"}
    price.amount:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:amount"]', attr: "content", label: "price"}
    price.currency:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:currency"]', attr: "content", label: "currency"}
    primary_image_url:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="og:image"]', attr: "content", label: "image", absolute: true}
    description_html:
      required: false
      fallbacks:
        - {type: css_html, selector: "div.desc", label: "description", description_status: "complete"}
    source_url:
      required: true
      fallbacks:
        - {type: canonical, label: "canonical"}

normalize:
  price:
    tax_basis: "unspecified"
    choose: "smaller_public_pair"
    positive_only: true
  description:
    mode: "clean_html"
    statuses: ["complete", "partial", "not_provided", "failed"]
  options:
    exclude_quantity: true
    strip_price_delta: true

validate:
  required_fields:
    - "name"
    - "price.amount"
    - "price.currency"
    - "primary_image_url"
    - "source_url"
  assertions:
    - {field: "price.amount", op: ">", value: 0}
  partial_description: "allowed_with_flag"

output:
  url_list:
    enabled: true
    columns: ["url", "source", "status", "title"]
    format: "csv"
  product_csv:
    enabled: true
    columns: 9
    format: "csv"
  task_result: true

task_defaults:
  max_urls: 5
  max_products: 5
  max_seconds: 30
  concurrency:
    navigation: 1
    product: 1

compatibility:
  os: ["windows", "linux"]
  runtime: "python>=3.11"
  dependencies: []
  browser: "none"

evidence:
  sample_urls: ["https://fixture.test/"]
  expected: []
  verified_at: null
  limitations: ["Local test fixture only."]

notes: "Control-flow test rule."
"""

ENTRY_HTML = (
    "<html><body>"
    '<a class="product" href="/p1.html">One</a>'
    "</body></html>"
)

PRODUCT_HTML = (
    "<html><head>"
    "<title>Product 1</title>"
    '<meta property="og:image" content="https://fixture.test/img/1.jpg">'
    '<meta property="product:price:amount" content="12.00">'
    '<meta property="product:price:currency" content="GBP">'
    '<link rel="canonical" href="https://fixture.test/p1.html">'
    "</head><body>"
    '<h1 itemprop="name">Product 1</h1>'
    '<div class="desc"><p>Body 1.</p></div>'
    "</body></html>"
)


class StaticFetcher:
    def __init__(self, started: threading.Event | None = None, release: threading.Event | None = None) -> None:
        self.started = started
        self.release = release
        self.requests = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def get(self, url: str, *, item_type: str | None = None) -> FetchResult:
        if url.rstrip("/").endswith("/robots.txt"):
            return FetchResult(status=404, url=url, body=b"")
        self.requests += 1
        if url.rstrip("/") == "https://fixture.test":
            return FetchResult(status=200, url=url, body=ENTRY_HTML.encode("utf-8"))
        if self.started is not None:
            self.started.set()
        if self.release is not None and not self.release.wait(5):
            raise AssertionError("test did not release the in-flight request")
        return FetchResult(status=200, url=url, body=PRODUCT_HTML.encode("utf-8"))


class LanguageStaticFetcher(StaticFetcher):
    def __init__(
        self,
        language: str,
        started: threading.Event | None = None,
        release: threading.Event | None = None,
    ) -> None:
        super().__init__(started, release)
        self.language = language

    def get(self, url: str, *, item_type: str | None = None) -> FetchResult:
        result = super().get(url, item_type=item_type)
        if result.status == 200 and result.body:
            result.body = result.body.replace(
                b"<html>",
                f'<html lang="{self.language}">'.encode(),
                1,
            )
        return result


class MetaStaticFetcher(StaticFetcher):
    """Static fixture that exposes the fetch metadata used by event fields."""

    def get(self, url: str, *, item_type: str | None = None) -> FetchResult:
        result = super().get(url, item_type=item_type)
        result.meta.update(
            {
                "engine": "static",
                "duration_ms": 12.5,
                "proxy": "http://127.0.0.1:17404",
            }
        )
        return result


class Gate:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()


def prefixed_rule(prefix: str) -> str:
    text = RULE.replace(
        "https://fixture.test/", f"https://fixture.test/{prefix}/"
    )
    return text.replace("^/p1\\.html$", f"^/{prefix}/p1\\.html$")


def prefixed_entry(prefix: str) -> str:
    return (
        "<html><body>"
        f'<a class="product" href="/{prefix}/p1.html">One</a>'
        "</body></html>"
    )


def prefixed_product(prefix: str) -> str:
    text = PRODUCT_HTML.replace("Product 1", f"Product {prefix.upper()}")
    return text.replace(
        "https://fixture.test/p1.html", f"https://fixture.test/{prefix}/p1.html"
    )


class GateFetcher:
    def __init__(
        self,
        rule: Any,
        limiter: DomainLimiter,
        gates: dict[str, Gate],
    ) -> None:
        self.prefix = "a" if "/a/" in rule.entry_url else "b"
        self.limiter = limiter
        self.gates = gates

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def get(self, url: str, *, item_type: str | None = None) -> FetchResult:
        if url.rstrip("/").endswith("/robots.txt"):
            return FetchResult(status=404, url=url, body=b"")
        if url.rstrip("/") == f"https://fixture.test/{self.prefix}":
            return FetchResult(
                status=200,
                url=url,
                body=prefixed_entry(self.prefix).encode("utf-8"),
            )
        self.limiter.wait(url)
        gate = self.gates[self.prefix]
        gate.started.set()
        if not gate.release.wait(5):
            raise AssertionError("test did not release the in-flight request")
        return FetchResult(
            status=200,
            url=url,
            body=prefixed_product(self.prefix).encode("utf-8"),
        )


class ControlFlowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.rule_path = self.root / "rule.yaml"
        self.rule_path.write_text(RULE, encoding="utf-8")
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "tasks"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _submit(self, task_id: str) -> Any:
        return submit_task(
            rule_path=self.rule_path,
            db_path=self.db_path,
            task_id=task_id,
            max_products=5,
            max_seconds=30,
            max_attempts=1,
        )

    def _worker(
        self,
        *,
        started: threading.Event | None = None,
        release: threading.Event | None = None,
    ) -> tuple[Worker, threading.Thread]:
        store = TaskStore(self.db_path)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: StaticFetcher(started, release),
        )
        thread = threading.Thread(target=worker.run_once, daemon=True)
        thread.start()
        return worker, thread

    def _prefixed_rule(self, prefix: str) -> Path:
        path = self.root / f"rule-{prefix}.yaml"
        path.write_text(prefixed_rule(prefix), encoding="utf-8")
        return path

    def _wait_for(self, predicate: Any, message: str, timeout: float = 5) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return
            time.sleep(0.01)
        self.fail(message)

    def _submit_prefixed(self, prefix: str, task_id: str) -> Any:
        return submit_task(
            rule_path=self._prefixed_rule(prefix),
            db_path=self.db_path,
            task_id=task_id,
            max_products=5,
            max_seconds=30,
            max_attempts=1,
        )

    def _queued_task(self, task_id: str, **overrides: Any) -> Any:
        task = build_task(
            rule_path=self.rule_path,
            task_id=task_id,
            task_type="product",
            max_urls=5,
            max_products=5,
            max_seconds=30,
            max_attempts=1,
        )
        for key, value in overrides.items():
            setattr(task, key, value)
        store = TaskStore(self.db_path)
        store.create_task(task)
        return store.request_start(task.task_id)

    def _assert_plan_error(self, task_id: str, detail: str) -> None:
        store = TaskStore(self.db_path)
        task = store.get_task(task_id)
        assert task is not None
        self.assertEqual(task.state, "FINISHED")
        self.assertEqual(task.outcome, "FAILED")
        self.assertEqual(task.stop_reason, "PLAN_ERROR")
        payload = json.loads(
            (self.out_root / task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertIn(detail, payload["stop_detail"])

    def test_worker_rejects_rule_hash_change_after_enqueue(self) -> None:
        self._queued_task("hash-mismatch", rule_sha256="0" * 64)
        worker = Worker(
            TaskStore(self.db_path),
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
        )
        worker.run_once()
        self._assert_plan_error("hash-mismatch", "rule file hash mismatch")

    def test_worker_rejects_task_market_mismatch(self) -> None:
        self._queued_task("market-mismatch", market="US")
        worker = Worker(
            TaskStore(self.db_path),
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
        )
        worker.run_once()
        self._assert_plan_error("market-mismatch", "market mismatch")

    def _run_snapshot_task(
        self,
        task_id: str,
        *,
        language: str,
        market: str | None = "GB",
        locale: str | None = "fr-FR",
    ) -> dict[str, Any]:
        task = build_task(
            rule_path=self.rule_path,
            task_id=task_id,
            task_type="product",
            max_urls=5,
            max_products=5,
            max_seconds=30,
            max_attempts=1,
            market=market,
            locale=locale,
        )
        store = TaskStore(self.db_path)
        store.create_task(task)
        store.request_start(task.task_id)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: LanguageStaticFetcher(language),
        )
        worker.run_once()
        return json.loads(
            (self.out_root / task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )

    def test_run_result_and_language_check_use_target_snapshot_on_completion(self) -> None:
        result = self._run_snapshot_task(
            "snapshot-complete", language="fr", market="GB", locale="fr-FR"
        )
        self.assertEqual(result["state"], "FINISHED")
        self.assertEqual(result["outcome"], "COMPLETED")
        self.assertEqual(result["market"], "GB")
        self.assertEqual(result["locale"], "fr-FR")
        self.assertEqual(result["language_check"]["status"], "matched")
        self.assertEqual(result["language_check"]["expected"], "fr-FR")
        self.assertEqual(result["language_check"]["actual"], "fr")

    def test_language_mismatch_stop_uses_snapshot_locale_and_records_result(self) -> None:
        result = self._run_snapshot_task(
            "snapshot-mismatch", language="en", market="GB", locale="fr-FR"
        )
        self.assertEqual(result["state"], "FINISHED")
        self.assertEqual(result["outcome"], "FAILED")
        self.assertEqual(result["stop_reason"], "LANGUAGE_MISMATCH")
        self.assertEqual(result["stop_detail_code"], "language_mismatch")
        self.assertEqual(result["market"], "GB")
        self.assertEqual(result["locale"], "fr-FR")
        self.assertEqual(result["language_check"]["status"], "mismatch")
        self.assertEqual(result["language_check"]["expected"], "fr-FR")
        self.assertEqual(result["language_check"]["actual"], "en")

    def test_stopped_task_result_uses_snapshot_when_rule_changed_before_claim(self) -> None:
        task = build_task(
            rule_path=self.rule_path,
            task_id="snapshot-rule-changed",
            task_type="product",
            max_urls=5,
            max_products=5,
            max_seconds=30,
            max_attempts=1,
            market="GB",
            locale="fr-FR",
        )
        store = TaskStore(self.db_path)
        store.create_task(task)
        store.request_start(task.task_id)
        changed = (
            RULE.replace('market: "GB"', 'market: "FR"')
            .replace('locale: "en-GB"', 'locale: "de-DE"')
            .replace('currency: "GBP"', 'currency: "EUR"')
        )
        self.rule_path.write_text(changed, encoding="utf-8")
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: LanguageStaticFetcher("de"),
        )
        worker.run_once()
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["state"], "FINISHED")
        self.assertEqual(result["outcome"], "FAILED")
        self.assertEqual(result["stop_reason"], "PLAN_ERROR")
        self.assertIn("rule file hash mismatch", result["stop_detail"])
        self.assertEqual(result["market"], "GB")
        self.assertEqual(result["locale"], "fr-FR")

    def test_legacy_run_without_target_snapshot_falls_back_to_rule_site(self) -> None:
        task = build_task(
            rule_path=self.rule_path,
            task_id="legacy-snapshot",
            task_type="product",
            max_urls=5,
            max_products=5,
            max_seconds=30,
            max_attempts=1,
        )
        task.market = None
        task.input.pop("market", None)
        task.input.pop("locale", None)
        store = TaskStore(self.db_path)
        store.create_task(task)
        store.request_start(task.task_id)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: LanguageStaticFetcher("en-GB"),
        )
        worker.run_once()
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["outcome"], "COMPLETED")
        self.assertEqual(result["market"], "GB")
        self.assertEqual(result["locale"], "en-GB")
        self.assertEqual(result["language_check"]["status"], "matched")
        self.assertEqual(result["language_check"]["expected"], "en-GB")

    def test_paused_queued_task_is_not_claimed(self) -> None:
        task = self._queued_task("queued-pause")
        store = TaskStore(self.db_path)
        paused = store.request_pause(task.task_id)
        self.assertEqual(paused.state, "PAUSED")

        _worker, thread = self._worker()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "worker did not stop")
        self.assertEqual(store.get_task(task.task_id).state, "PAUSED")

        store.request_resume(task.task_id)
        _resumed_worker, resumed_thread = self._worker()
        resumed_thread.join(10)
        self.assertFalse(resumed_thread.is_alive(), "worker did not stop")
        self.assertEqual(store.get_task(task.task_id).state, "FINISHED")
        self.assertTrue((self.out_root / task.task_id / "task-result.json").is_file())

    def test_a20_pause_one_task_keeps_other_running(self) -> None:
        task_a = self._submit_prefixed("a", "a20-pause-a")
        task_b = self._submit_prefixed("b", "a20-pause-b")
        gates = {"a": Gate(), "b": Gate()}
        store = TaskStore(self.db_path)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=2,
            per_domain_rps=50,
            fetcher_factory=lambda context: GateFetcher(context.rule, context.limiter, gates),
        )
        thread = threading.Thread(target=worker.run_once, daemon=True)
        thread.start()
        self.assertTrue(gates["a"].started.wait(5))
        self.assertTrue(gates["b"].started.wait(5))

        store.request_pause(task_a.task_id)
        gates["a"].release.set()
        self._wait_for(
            lambda: store.get_task(task_a.task_id).state == "PAUSED",
            "task A did not settle to PAUSED",
        )
        running_b = store.get_task(task_b.task_id)
        assert running_b is not None
        self.assertEqual(running_b.state, "RUNNING")

        gates["b"].release.set()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "worker did not stop")
        self.assertEqual(store.get_task(task_a.task_id).state, "PAUSED")
        self.assertEqual(store.get_task(task_b.task_id).state, "FINISHED")
        self.assertEqual(store.item_counts(task_a.task_id, "product").get("DONE"), 1)
        self.assertEqual(store.item_counts(task_b.task_id, "product").get("DONE"), 1)

        lines_a = (self.out_root / task_a.task_id / "products.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        lines_b = (self.out_root / task_b.task_id / "products.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        self.assertEqual(len(lines_a), 1)
        self.assertEqual(len(lines_b), 1)
        self.assertIn("Product A", lines_a[0])
        self.assertIn("Product B", lines_b[0])

    def test_a20_cancel_one_task_keeps_other_running(self) -> None:
        task_a = self._submit_prefixed("a", "a20-cancel-a")
        task_b = self._submit_prefixed("b", "a20-cancel-b")
        gates = {"a": Gate(), "b": Gate()}
        store = TaskStore(self.db_path)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=2,
            per_domain_rps=50,
            fetcher_factory=lambda context: GateFetcher(context.rule, context.limiter, gates),
        )
        thread = threading.Thread(target=worker.run_once, daemon=True)
        thread.start()
        self.assertTrue(gates["a"].started.wait(5))
        self.assertTrue(gates["b"].started.wait(5))

        store.request_cancel(task_a.task_id)
        gates["a"].release.set()
        self._wait_for(
            lambda: store.get_task(task_a.task_id).state == "CANCELLED",
            "task A did not settle to CANCELLED",
        )
        running_b = store.get_task(task_b.task_id)
        assert running_b is not None
        self.assertEqual(running_b.state, "RUNNING")

        gates["b"].release.set()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "worker did not stop")
        self.assertEqual(store.get_task(task_a.task_id).state, "CANCELLED")
        self.assertEqual(store.get_task(task_b.task_id).state, "FINISHED")
        self.assertEqual(store.item_counts(task_a.task_id, "product").get("FAILED"), 1)
        self.assertEqual(store.item_counts(task_b.task_id, "product").get("DONE"), 1)
        products_a = self.out_root / task_a.task_id / "products.jsonl"
        self.assertFalse(products_a.exists() and products_a.read_text(encoding="utf-8").strip())

    def test_same_domain_limiter_serializes(self) -> None:
        limiter = DomainLimiter(per_domain_rps=5)
        barrier = threading.Barrier(2)
        times: list[float] = []

        def call() -> None:
            barrier.wait()
            limiter.wait("https://fixture.test/a/")
            times.append(time.monotonic())

        threads = [threading.Thread(target=call) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(5)
        self.assertEqual(len(times), 2)
        self.assertGreaterEqual(abs(times[1] - times[0]), 0.15)
        self.assertGreaterEqual(limiter.waits, 1)

    def test_item_finished_includes_fetch_status_engine_and_duration(self) -> None:
        task = self._submit("event-fetch-fields")
        store = TaskStore(self.db_path)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: MetaStaticFetcher(),
        )
        worker.run_once()
        events_path = self.out_root / task.task_id / "events.ndjson"
        events = [
            json.loads(line)
            for line in events_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        product_events = [
            event
            for event in events
            if event.get("event") == "item_finished"
            and str(event.get("url", "")).endswith("/p1.html")
        ]
        self.assertEqual(len(product_events), 1)
        event = product_events[0]
        self.assertEqual(event["http_status"], 200)
        self.assertEqual(event["engine"], "static")
        self.assertEqual(event["duration_ms"], 12.5)
        self.assertEqual(event["proxy"], "http://127.0.0.1:17404")
        self.assertEqual(event["source"], "entry_links")

    def test_sitemap_evidence_records_compression_and_origin(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="sitemap-evidence",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
        )
        runner._max_sitemaps = None
        runner._is_allowed_url = lambda url: True
        runner._is_product_candidate = lambda url: url.endswith(".html")
        runner._note_discovery_limit = lambda detail: None
        products: list[str] = []
        runner._add_product_item = (
            lambda url, parent, source: products.append(url) or True
        )
        item = WorkItem(
            task_id="sitemap-evidence",
            item_id="nav-sitemap",
            item_type="navigation",
            url="https://fixture.test/sitemap.xml.gz",
            normalized_url="https://fixture.test/sitemap.xml.gz",
            state="PENDING",
            stage="discover",
            discovered_from="sitemap",
            result={"origin": "robots", "sitemap_patterns": []},
        )
        body = gzip.compress(
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://fixture.test/p1.html</loc></url>"
            b"<url><loc>https://fixture.test/category</loc></url>"
            b"</urlset>"
        )
        state, result = runner._process_sitemap(
            item,
            FetchResult(
                status=200,
                url=item.url,
                body=body,
                meta={"content_encoding": "gzip"},
            ),
        )

        self.assertEqual(state, "DONE")
        self.assertEqual(result["sitemap_type"], "urlset")
        self.assertTrue(result["compressed"])
        self.assertEqual(result["compression"], "gzip")
        self.assertEqual(result["origin"], "robots")
        self.assertEqual(result["content_encoding"], "gzip")
        self.assertEqual(result["locations"], 2)
        self.assertEqual(result["product_candidates"], 1)
        self.assertEqual(result["excluded"], 1)
        self.assertEqual(products, ["https://fixture.test/p1.html"])

    def test_truncated_sitemap_gzip_reports_gzip_error(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="sitemap-truncated",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
        )
        runner._max_sitemaps = None
        item = WorkItem(
            task_id="sitemap-truncated",
            item_id="nav-sitemap",
            item_type="navigation",
            url="https://fixture.test/sitemap.xml.gz",
            normalized_url="https://fixture.test/sitemap.xml.gz",
            state="PENDING",
            stage="discover",
            discovered_from="sitemap",
            result={"origin": "rule", "sitemap_patterns": []},
        )
        body = gzip.compress(
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://fixture.test/p1.html</loc></url>"
            b"</urlset>"
        )[:-8]

        state, result = runner._process_sitemap(
            item,
            FetchResult(status=200, url=item.url, body=body),
        )

        self.assertEqual(state, "FAILED")
        self.assertEqual(result["reason"], "sitemap_gzip_error")
        self.assertEqual(result["failure_class"], "permanent")
        self.assertTrue(result["compressed"])
        self.assertEqual(result["compression"], "gzip")

    def test_bad_and_oversized_gzip_sitemaps_fail_cleanly(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="sitemap-bad-gzip",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
        )
        runner._max_sitemaps = None
        item = WorkItem(
            task_id="sitemap-bad-gzip",
            item_id="nav-sitemap",
            item_type="navigation",
            url="https://fixture.test/sitemap.xml.gz",
            normalized_url="https://fixture.test/sitemap.xml.gz",
            state="PENDING",
            stage="discover",
            discovered_from="sitemap",
            result={"origin": "rule", "sitemap_patterns": []},
        )
        corrupt_stream = bytearray(gzip.compress(b"hello" * 1000))
        corrupt_stream[15] ^= 0xFF
        cases = {
            "corrupt_header": (b"\x1f\x8bnot-gzip", "sitemap_gzip_error"),
            "corrupt_stream": (bytes(corrupt_stream), "sitemap_gzip_error"),
            "oversized": (gzip.compress(b"x" * 64), "sitemap_too_large"),
        }

        with patch("ecom_crawler.runtime.runner.MAX_SITEMAP_XML_BYTES", 32):
            for name, (body, reason) in cases.items():
                with self.subTest(case=name):
                    state, result = runner._process_sitemap(
                        item,
                        FetchResult(status=200, url=item.url, body=body),
                    )
                    self.assertEqual(state, "FAILED")
                    self.assertEqual(result["reason"], reason)
                    self.assertEqual(result["failure_class"], "permanent")
                    self.assertTrue(result["compressed"])

    def test_oversized_sitemap_is_rejected_before_parse(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="sitemap-too-large",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
        )
        runner._max_sitemaps = None
        item = WorkItem(
            task_id="sitemap-too-large",
            item_id="nav-sitemap",
            item_type="navigation",
            url="https://fixture.test/sitemap.xml",
            normalized_url="https://fixture.test/sitemap.xml",
            state="PENDING",
            stage="discover",
            discovered_from="sitemap",
            result={"origin": "rule", "sitemap_patterns": []},
        )

        with patch(
            "ecom_crawler.runtime.runner.MAX_SITEMAP_XML_BYTES",
            32,
        ):
            state, result = runner._process_sitemap(
                item,
                FetchResult(status=200, url=item.url, body=b"x" * 64),
            )

        self.assertEqual(state, "FAILED")
        self.assertEqual(result["reason"], "sitemap_too_large")
        self.assertEqual(result["failure_class"], "permanent")
        self.assertFalse(result["compressed"])

    def test_sitemap_index_children_record_index_origin(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="sitemap-index",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
        )
        runner._max_sitemaps = None
        runner._is_allowed_url = lambda url: True
        added: list[tuple[str, str, str | None, dict[str, Any] | None]] = []
        runner._add_navigation = (
            lambda url, source, parent=None, result=None: added.append(
                (url, source, parent, result)
            )
            or True
        )
        item = WorkItem(
            task_id="sitemap-index",
            item_id="nav-index",
            item_type="navigation",
            url="https://fixture.test/sitemap.xml",
            normalized_url="https://fixture.test/sitemap.xml",
            state="PENDING",
            stage="discover",
            discovered_from="sitemap",
            result={"origin": "rule", "sitemap_patterns": []},
        )
        body = (
            b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<sitemap><loc>https://fixture.test/child.xml</loc></sitemap>"
            b"</sitemapindex>"
        )
        state, result = runner._process_sitemap(
            item,
            FetchResult(status=200, url=item.url, body=body),
        )

        self.assertEqual(state, "DONE")
        self.assertEqual(result["sitemap_type"], "index")
        self.assertFalse(result["compressed"])
        self.assertEqual(result["compression"], "none")
        self.assertEqual(result["origin"], "rule")
        self.assertIsNone(result["content_encoding"])
        self.assertEqual(result["children"], 1)
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0][3]["origin"], "sitemap_index")

    def test_seed_sources_marks_rule_and_robots_origins(self) -> None:
        runner = TaskRunner.__new__(TaskRunner)
        runner.task = Task(
            task_id="sitemap-seeds",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
            input={},
        )
        runner.rule = SimpleNamespace(
            sources=[
                {
                    "type": "sitemap",
                    "urls": ["https://fixture.test/sitemap.xml"],
                    "sitemap_patterns": ["product"],
                }
            ]
        )
        runner._target_product = None
        runner._shopify = None
        runner._robots_sitemaps = [
            "https://fixture.test/sitemap.xml",
            "https://fixture.test/robots-sitemap.xml",
        ]
        added: list[tuple[str, str, dict[str, Any] | None]] = []
        runner._add_navigation = (
            lambda url, source, parent=None, result=None: added.append(
                (url, source, result)
            )
            or True
        )

        runner._seed_sources()

        self.assertEqual(
            [(url, result["origin"]) for url, _, result in added],
            [
                ("https://fixture.test/sitemap.xml", "rule"),
                ("https://fixture.test/robots-sitemap.xml", "robots"),
            ],
        )

    def test_cancel_rejects_late_result(self) -> None:
        task = self._submit("cancel-flow")
        started = threading.Event()
        release = threading.Event()
        _, thread = self._worker(started=started, release=release)
        self.assertTrue(started.wait(5), "product request did not start")
        store = TaskStore(self.db_path)
        self.assertEqual(store.request_cancel(task.task_id).state, "CANCELLING")
        release.set()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "worker did not stop")

        stored = store.get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.state, "CANCELLED")
        self.assertEqual(stored.outcome, "CANCELLED")
        self.assertEqual(stored.stop_reason, "USER_CANCELLED")
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(
                encoding="utf-8"
            )
        )
        self.assertEqual(result["market"], "GB")
        self.assertEqual(result["locale"], "en-GB")
        items = {item.item_type: item for item in store.items(task.task_id)}
        self.assertNotIn("IN_FLIGHT", {item.state for item in store.items(task.task_id)})
        product_item = items["product"]
        self.assertEqual(product_item.state, "FAILED")
        self.assertEqual(product_item.result.get("reason"), "task_cancelled")
        products = self.out_root / task.task_id / "products.jsonl"
        self.assertFalse(products.exists() and products.read_text(encoding="utf-8").strip())

    def test_pause_settles_and_resume_requeues(self) -> None:
        task = self._submit("pause-flow")
        started = threading.Event()
        release = threading.Event()
        _, thread = self._worker(started=started, release=release)
        self.assertTrue(started.wait(5), "product request did not start")
        store = TaskStore(self.db_path)
        self.assertEqual(store.request_pause(task.task_id).state, "PAUSING")
        release.set()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "worker did not stop")

        stored = store.get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.state, "PAUSED")
        self.assertEqual(stored.outcome, None)
        done = [
            item
            for item in store.items(task.task_id, "product")
            if item.state == "DONE"
        ]
        self.assertEqual(len(done), 1)
        self.assertEqual(store.request_resume(task.task_id).state, "QUEUED")

        _, resume_thread = self._worker()
        resume_thread.join(10)
        self.assertFalse(resume_thread.is_alive(), "resumed worker did not stop")
        finished = store.get_task(task.task_id)
        assert finished is not None
        self.assertEqual(finished.state, "FINISHED")
        self.assertEqual(finished.outcome, "COMPLETED")
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(encoding="utf-8")
        )
        self.assertEqual(result["counts"]["valid_products"], 1)

    def test_control_after_claim_before_runner_start(self) -> None:
        store = TaskStore(self.db_path)
        for action, target in (("pause", "PAUSED"), ("cancel", "CANCELLED")):
            with self.subTest(action=action):
                task = self._queued_task(f"pre-start-{action}")
                ((claimed, lease),) = store.claim_tasks("startup", 1, 30)
                getattr(store, f"request_{action}")(task.task_id)
                fetcher = StaticFetcher()
                runner = TaskRunner(store, load_rule(self.rule_path), claimed, fetcher=fetcher,
                                    out_root=self.out_root, lease=lease)
                self.assertEqual(runner.run(), target)
                self.assertEqual(store.get_task(task.task_id).state, target)
                self.assertEqual(fetcher.requests, 0)

    def test_expired_cancellation_rebuilds_export_from_accepted_item(self) -> None:
        store = TaskStore(self.db_path)
        task = self._queued_task("recover-cancelled-export")
        url = "https://fixture.test/p1.html"
        store.add_item(WorkItem(
            task_id=task.task_id, item_id="committed", item_type="product",
            url=url, normalized_url=url, state="DONE", result={
                "source_url": url,
                "product_record": {"source_url": url, "name": "Accepted", "price_amount": 1},
            },
        ))
        ((_, lease),) = store.claim_tasks("stopped", 1, 30)
        store.request_cancel(task.task_id)
        store.release_lease(lease)
        self.assertEqual(Worker(store, out_root=self.out_root).run_once(), 0)
        recovered = store.get_task(task.task_id)
        self.assertEqual(recovered.state, "CANCELLED")
        self.assertFalse(recovered.output.get("recovery_export_pending"))
        output = self.out_root / task.task_id
        summary = json.loads((output / "task-result.json").read_text(encoding="utf-8"))
        with (output / "products.csv").open(encoding="utf-8", newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(summary["counts"]["valid_products"], len(rows))
        self.assertEqual(rows[0]["name"], "Accepted")

    def test_worker_heartbeat_keeps_lease_alive(self) -> None:
        task = self._submit("heartbeat-flow")
        started = threading.Event()
        release = threading.Event()
        store = TaskStore(self.db_path)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: StaticFetcher(started, release),
            lease_ttl_seconds=1.0,
            heartbeat_interval=0.1,
        )
        thread = threading.Thread(target=worker.run_once, daemon=True)
        # Advance only the ledger clock. The real heartbeat thread must renew
        # before each step, including the step past the original lease expiry.
        with (
            patch("ecom_crawler.runtime.store.time", wraps=time) as clock,
            patch("ecom_crawler.runtime.store_base.time", clock),
        ):
            start = time.time()
            clock.time.return_value = start
            thread.start()
            try:
                self.assertTrue(started.wait(5), "product request did not start")
                initial = store.lease_info(task.task_id)
                assert initial is not None
                self.assertIsNotNone(initial["owner"])
                self.assertGreater(initial["token"], 0)
                self.assertEqual(initial["expires_at"], start + 1.0)

                def renewed() -> bool:
                    info = store.lease_info(task.task_id)
                    return info is not None and info["heartbeat_at"] == clock.time.return_value

                for offset in (0.6, 1.2):
                    clock.time.return_value = start + offset
                    self._wait_for(
                        renewed,
                        f"lease not renewed at offset {offset}",
                        timeout=2,
                    )
                lease = store.lease_info(task.task_id)
                assert lease is not None
                self.assertEqual(lease["owner"], initial["owner"])
                self.assertEqual(lease["token"], initial["token"])
                self.assertEqual(lease["expires_at"], clock.time.return_value + 1.0)
                running = store.get_task(task.task_id)
                assert running is not None
                self.assertEqual(running.state, "RUNNING")
            finally:
                release.set()
                thread.join(10)
                self.assertFalse(thread.is_alive(), "worker did not stop")
        finished = store.get_task(task.task_id)
        assert finished is not None
        self.assertEqual(finished.state, "FINISHED")

    def test_two_workers_process_one_task_once(self) -> None:
        task = self._submit("two-workers")
        workers = [
            Worker(
                TaskStore(self.db_path),
                out_root=self.out_root,
                max_tasks=1,
                per_domain_rps=50,
                fetcher_factory=lambda context: StaticFetcher(),
            )
            for _ in range(2)
        ]
        started: list[int] = []
        lock = threading.Lock()

        def run(worker: Worker) -> None:
            count = worker.run_once()
            with lock:
                started.append(count)

        threads = [
            threading.Thread(target=run, args=(worker,), daemon=True)
            for worker in workers
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(15)

        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(sorted(started), [0, 1])
        stored = TaskStore(self.db_path).get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.state, "FINISHED")
        lines = (self.out_root / task.task_id / "products.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        self.assertEqual(len(lines), 1)

    def test_worker_takes_over_expired_task(self) -> None:
        task = self._submit("takeover-flow")
        dead = TaskStore(self.db_path)
        with patch("ecom_crawler.runtime.store.time", wraps=time) as clock:
            clock.time.return_value = time.time() - 1
            claimed = dead.claim_tasks("dead-worker", 1, 0.05)
        self.assertEqual(len(claimed), 1)
        self.assertLess(claimed[0][1].expires_at, time.time())
        dead.add_item(
            WorkItem(
                task_id=task.task_id,
                item_id="crashed-product",
                item_type="product",
                url="https://fixture.test/p1.html",
                normalized_url="https://fixture.test/p1.html",
                stage="product",
                state="IN_FLIGHT",
                attempts=0,
            )
        )
        task_dir = self.out_root / task.task_id
        task_dir.mkdir(parents=True, exist_ok=True)
        (task_dir / "products.jsonl").write_text(
            json.dumps(
                {
                    "name": "Stale product",
                    "source_url": "https://fixture.test/p1.html",
                }
            )
            + "\n",
            encoding="utf-8",
        )
        worker = Worker(
            TaskStore(self.db_path),
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: StaticFetcher(),
        )
        self.assertEqual(worker.run_once(), 1)
        stored = TaskStore(self.db_path).get_task(task.task_id)
        assert stored is not None
        self.assertEqual(stored.state, "FINISHED")
        self.assertEqual(stored.outcome, "COMPLETED")
        self.assertEqual(stored.output["recovery_takeover_reset"], 1)
        self.assertEqual(
            TaskStore(self.db_path).item_counts(task.task_id, "product").get("DONE"),
            1,
        )
        lines = (self.out_root / task.task_id / "products.jsonl").read_text(
            encoding="utf-8"
        ).splitlines()
        self.assertEqual(len(lines), 1)
        self.assertNotIn("Stale product", lines[0])
        result = json.loads(
            (self.out_root / task.task_id / "task-result.json").read_text(encoding="utf-8")
        )
        self.assertEqual(result["recovery"]["takeover"]["reset"], 1)
        self.assertEqual(result["recovery"]["takeover"]["in_flight"], 1)

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(argv)
        return code, stdout.getvalue(), stderr.getvalue()

    def test_cli_submit_status_cancel(self) -> None:
        code, stdout, stderr = self._run_cli(
            [
                "submit",
                "--rule",
                str(self.rule_path),
                "--db",
                str(self.db_path),
                "--task-id",
                "cli-control",
                "--max-products",
                "5",
                "--max-seconds",
                "30",
                "--max-attempts",
                "1",
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("submitted: cli-control state=QUEUED", stdout)

        code, stdout, stderr = self._run_cli(
            ["status", "--db", str(self.db_path), "--task-id", "cli-control", "--json"]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(json.loads(stdout)["state"], "QUEUED")

        code, stdout, stderr = self._run_cli(
            ["pause", "--db", str(self.db_path), "--task-id", "cli-control"]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("state=PAUSED", stdout)

        code, stdout, stderr = self._run_cli(
            ["resume", "--db", str(self.db_path), "--task-id", "cli-control"]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("state=QUEUED", stdout)

        code, stdout, stderr = self._run_cli(
            ["cancel", "--db", str(self.db_path), "--task-id", "cli-control"]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("state=CANCELLED", stdout)

        code, stdout, stderr = self._run_cli(
            ["status", "--db", str(self.db_path), "--task-id", "cli-control", "--json"]
        )
        self.assertEqual(code, 0, stderr)
        payload = json.loads(stdout)
        self.assertEqual(payload["state"], "CANCELLED")
        self.assertEqual(payload["outcome"], "CANCELLED")

        code, stdout, stderr = self._run_cli(
            ["list", "--db", str(self.db_path), "--json"]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual([item["task_id"] for item in json.loads(stdout)], ["cli-control"])

    def test_cli_worker_refuses_second_instance(self) -> None:
        with worker_lock(self.db_path):
            code, _, stderr = self._run_cli(
                [
                    "worker",
                    "--db",
                    str(self.db_path),
                    "--out-root",
                    str(self.out_root),
                ]
            )
        self.assertEqual(code, 2)
        self.assertIn("another worker", stderr)

    def test_worker_reclaims_finished_thread_before_claiming_next_task(self) -> None:
        from ecom_crawler.runtime import worker as worker_module

        store = TaskStore(self.db_path)
        first = self._queued_task("reclaim-first")
        second = self._queued_task("reclaim-second")
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: StaticFetcher(),
        )
        wake = threading.Event()
        sleeps: list[float] = []

        class SleepProxy:
            def sleep(self, seconds: float) -> None:
                sleeps.append(seconds)
                if not wake.wait(timeout=10):
                    raise AssertionError("test did not advance worker sleep")
                wake.clear()

            def __getattr__(self, name: str) -> Any:
                return getattr(time, name)

        stop = threading.Event()
        thread = threading.Thread(
            target=worker.run_forever,
            kwargs={"stop_event": stop, "poll_interval": 7.0},
            daemon=True,
        )
        with patch.object(worker_module, "time", SleepProxy()):
            try:
                thread.start()
                self._wait_for(
                    lambda: len(sleeps) >= 1, "worker did not reach first sleep"
                )
                self.assertEqual(store.get_task(second.task_id).state, "QUEUED")
                self._wait_for(
                    lambda: store.get_task(first.task_id).state == "FINISHED",
                    "first task did not finish",
                )
                self._wait_for(
                    lambda: not any(
                        item.name == f"task-{first.task_id}"
                        for item in threading.enumerate()
                    ),
                    "first task thread did not exit",
                )
                # The worker is blocked in the first sleep. One wake must
                # reclaim the finished thread and claim the second task before
                # the next sleep begins.
                wake.set()
                self._wait_for(
                    lambda: len(sleeps) >= 2, "worker did not reach second sleep"
                )
                self.assertNotEqual(
                    store.get_task(second.task_id).state,
                    "QUEUED",
                    "next task was not claimed after reclaiming the finished thread",
                )
                self._wait_for(
                    lambda: store.get_task(second.task_id).state == "FINISHED",
                    "second task did not finish",
                )
            finally:
                stop.set()
                wake.set()
                thread.join(10)
                self.assertFalse(thread.is_alive(), "run_forever did not stop")
        self.assertEqual(store.get_task(first.task_id).state, "FINISHED")
        self.assertEqual(store.get_task(second.task_id).state, "FINISHED")
        self.assertTrue((self.out_root / second.task_id / "task-result.json").is_file())

    def test_worker_run_forever_processes_and_stops(self) -> None:
        task = self._submit("forever-flow")
        store = TaskStore(self.db_path)
        worker = Worker(
            store,
            out_root=self.out_root,
            max_tasks=1,
            per_domain_rps=50,
            fetcher_factory=lambda context: StaticFetcher(),
        )
        stop = threading.Event()
        thread = threading.Thread(
            target=worker.run_forever,
            kwargs={"stop_event": stop, "poll_interval": 0.01},
            daemon=True,
        )
        thread.start()
        deadline = time.monotonic() + 10
        stored = None
        while time.monotonic() < deadline:
            stored = store.get_task(task.task_id)
            if stored is not None and stored.state == "FINISHED":
                break
            time.sleep(0.02)
        stop.set()
        thread.join(10)
        self.assertFalse(thread.is_alive(), "run_forever did not stop")
        assert stored is not None
        self.assertEqual(stored.state, "FINISHED")
        self.assertEqual(stored.outcome, "COMPLETED")


if __name__ == "__main__":
    unittest.main()
