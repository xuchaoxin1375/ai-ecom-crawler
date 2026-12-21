from __future__ import annotations

import json
import tempfile
import time
import types
import unittest
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from ecom_crawler.cli import main
from ecom_crawler.execution import build_task, new_web_task_id, run_and_export, run_task
from ecom_crawler.executor.extract import HtmlPage
from ecom_crawler.runtime.runner import UNLIMITED_ITEMS, TaskRunner
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.runtime.worker import Worker
from ecom_crawler.validate import validate_run
from tests.support import serve_http_fixture

RULE_TEMPLATE = """\
schema_version: "1.1"
rule_id: "fixture-local"
rule_version: "2026.11.21-1"
kind: declarative
status: candidate

site:
  name: "Fixture"
  entry_urls: ["__BASE__/"]
  allowed_origins: ["__BASE__"]
  allowed_path_prefixes: ["/"]
  market: "GB"
  locale: "en-GB"
  currency: "GBP"

scope:
  include: ['^/p[0-9]+\\.html$']
  exclude: []
  max_products: 10
  max_seconds: 30

capabilities:
  discovery: true
  product: true

discovery:
  strategies: ["entry_links"]
  entry_url: "__BASE__/"
  link_selector: "a.product"
  product_url_patterns: ['^/p[0-9]+\\.html$']
  url_identity: "canonical"

fetch:
  default_engine: "static"
  concurrency: 1
  delay_ms: 1000
  retry: {max_attempts: 1, backoff_ms: 1000}
  timeout_ms: 10000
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
        - type: price_pair
          label: "meta_pair"
          gross: {selector: 'meta[property="product:price:amount"]', attr: "content"}
          pretax: {selector: 'meta[property="product:pretax_price:amount"]', attr: "content"}
          choose: "smaller"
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
    category:
      required: false
      fallbacks:
        - {type: constant, value: "Fixtures", label: "category"}
    brand:
      required: false
      fallbacks:
        - {type: constant, value: "Fixture Brand", label: "brand"}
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
    - {field: "price.currency", op: "matches", value: "^[A-Z]{3}$"}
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
  max_urls: 10
  max_products: 10
  max_seconds: 30
  concurrency:
    navigation: 1
    product: 1

compatibility:
  os: ["windows", "linux", "wsl2"]
  runtime: "python>=3.11"
  dependencies: ["scrapling==0.5.2", "pyyaml==6.0.3", "lxml"]
  browser: "none for static"

evidence:
  sample_urls: ["__BASE__/"]
  expected: []
  verified_at: null
  limitations: ["Local fixture only."]

notes: "Local fixture rule for D04 execution tests."
"""


def product_html(base: str, index: int) -> str:
    return (
        "<html><head>"
        f"<title>Product {index}</title>"
        '<meta property="og:site_name" content="Fixture">'
        f'<meta property="og:image" content="{base}/img/{index}.jpg">'
        '<meta property="product:price:amount" content="12.00">'
        '<meta property="product:pretax_price:amount" content="10.00">'
        '<meta property="product:price:currency" content="GBP">'
        f'<link rel="canonical" href="{base}/p{index}.html">'
        "</head><body>"
        f'<h1 itemprop="name">Product {index}</h1>'
        f'<div class="desc"><p>Body {index}.</p></div>'
        "</body></html>"
    )


@contextmanager
def fixture_server(
    *, products: int = 2, proxy_origin: str | None = None,
    requests: list[str] | None = None,
    pagination_pages: dict[str, str | dict] | None = None,
) -> Iterator[str]:
    # For batch tests, serve an exact synthetic origin in HTTP proxy form.
    # Requests are never forwarded, and other origins are never served.
    fixture_indices = range(1, max(products, 3) + 1)
    image_paths = {f"/img/{i}.jpg" for i in fixture_indices}
    product_paths = {f"/p{i}.html": i for i in fixture_indices}
    links = "".join(
        f'<a class="product" href="/p{i}.html">Product {i}</a>' for i in range(1, products + 1)
    )
    listing = f"<html><body>{links}</body></html>".encode()
    listing_pages = {
        "/list": 1,
        "/list?p=2": 2,
        "/list?p=3": 3,
        "/list?brand=one&brand=two&p=2": 2,
        "/list?brand=one&brand=two&p=3": 3,
    }

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            base = f"http://127.0.0.1:{self.server.server_port}"  # type: ignore[attr-defined]
            path = self.path
            if proxy_origin is not None:
                target = urlsplit(path)
                if f"{target.scheme}://{target.netloc}" != proxy_origin:
                    self.send_error(404)
                    return
                base = proxy_origin
                path = target.path
                if target.query:
                    path += f"?{target.query}"
            if requests is not None:
                requests.append(path)
            if pagination_pages is not None and path in pagination_pages:
                page = pagination_pages[path]
                if callable(page):
                    page = page(base)
                content_type = "text/html" if isinstance(page, str) else "application/json"
                body = (page if isinstance(page, str) else json.dumps(page)).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", f"{content_type}; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path in image_paths:
                # One-pixel GIF; the fixture uses .jpg URLs for extraction tests.
                body = bytes.fromhex("47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b")
                self.send_response(200)
                self.send_header("Content-Type", "image/gif")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(listing)))
                self.end_headers()
                self.wfile.write(listing)
                return
            product_path = urlsplit(path).path
            if product_path in product_paths:
                body = product_html(base, product_paths[product_path]).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path in listing_pages:
                page = listing_pages[path]
                body = (
                    f"<html><body><a class='product' href='/p{page}.html'>P{page}</a>"
                    "</body></html>"
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if path == "/catalog/list":
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b'<a class="product" href="p2.html">P2</a>')
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format: str, *args: object) -> None:
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    with serve_http_fixture(server):
        yield f"http://127.0.0.1:{server.server_address[1]}"


class ExecutionTests(unittest.TestCase):
    def test_worker_uses_recorded_task_proxy_before_process_default(self) -> None:
        origin = "http://task-proxy.test"
        default_requests: list[str] = []
        task_requests: list[str] = []
        with (
            tempfile.TemporaryDirectory() as temporary,
            fixture_server(proxy_origin=origin, requests=default_requests) as default_proxy,
            fixture_server(proxy_origin=origin, requests=task_requests) as task_proxy,
        ):
            root = Path(temporary)
            rule = root / "rule.yaml"
            rule.write_text(RULE_TEMPLATE.replace("__BASE__", origin), encoding="utf-8")
            store = TaskStore(root / "tasks.db")
            worker = Worker(store, out_root=root / "out", proxy=default_proxy, per_domain_rps=50)
            for task_id, proxy in (("specific", task_proxy), ("fallback", None)):
                task = build_task(
                    rule_path=rule, task_id=task_id, task_type="product",
                    max_urls=5, max_products=1, max_seconds=20, max_attempts=1,
                    proxy=proxy, seed_urls=[f"{origin}/p1.html"], discover=False,
                )
                store.create_task(task)
                store.request_start(task_id)
                worker.run_once()
                result = store.get_task(task_id)
                assert result is not None
                self.assertEqual(result.counters["valid_products"], 1)
                if proxy:
                    self.assertEqual(default_requests, [])
            self.assertEqual(task_requests, ["/p1.html"])
            self.assertEqual(default_requests, ["/p1.html"])

    def test_fixture_rule_runs_and_exports(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule = root / "rule.yaml"
            rule.write_text(RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8")
            result = run_and_export(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id="fixture-product",
                task_type="product",
                max_products=10,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result.task_result["state"], "FINISHED")
            self.assertEqual(result.task_result["counts"]["valid_products"], 2)
            self.assertIsNotNone(result.app_export)
            assert result.export_dir is not None
            self.assertEqual(validate_run(result.export_dir), [])
            rows = (result.export_dir / "products.csv").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(rows), 3)
            self.assertIn("Product 1", rows[1])
            items = TaskStore(root / "tasks.db").items(
                "fixture-product", "product"
            )
            preview = next(
                item.result["product_preview"]
                for item in items
                if item.result.get("product_preview")
            )
            self.assertTrue(preview["name"])
            self.assertTrue(preview["price_amount"])
            self.assertTrue(preview["field_sources"])
            self.assertNotIn("description_html", preview)
            stored = TaskStore(root / "tasks.db").get_task("fixture-product")
            assert stored is not None
            self.assertEqual(stored.state, "FINISHED")

    def test_seed_urls_without_discovery_fetch_only_those_pages(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule = root / "rule.yaml"
            rule.write_text(
                RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8"
            )
            result, _ = run_task(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id="seed-only",
                task_type="product",
                max_products=10,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
                seed_urls=[f"{base}/p1.html"],
                discover=False,
            )
            self.assertEqual(result["counts"]["valid_products"], 1)
            items = TaskStore(root / "tasks.db").items("seed-only", "product")
            self.assertEqual([item.url for item in items], [f"{base}/p1.html"])

    def test_full_archive_replays_offline(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive_root = root / "archive"
            with fixture_server() as base:
                rule = root / "rule.yaml"
                rule.write_text(
                    RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8"
                )
                first, _ = run_task(
                    rule_path=rule,
                    db_path=root / "first.db",
                    out_root=root / "first",
                    task_id="archive-full",
                    task_type="product",
                    max_products=10,
                    max_seconds=30,
                    max_attempts=1,
                    per_domain_rps=50,
                    archive_mode="full",
                    archive_root=archive_root,
                )
            self.assertEqual(first["counts"]["valid_products"], 2)
            archive_stats = (first.get("runtime") or {}).get("archive") or {}
            self.assertEqual(archive_stats.get("mode"), "full")
            self.assertGreaterEqual(archive_stats.get("pages", 0), 3)
            self.assertTrue((archive_root / "index.jsonl").is_file())

            second, _ = run_task(
                rule_path=rule,
                db_path=root / "second.db",
                out_root=root / "second",
                task_id="archive-offline",
                task_type="product",
                max_products=10,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
                archive_mode="full",
                archive_root=archive_root,
                offline=True,
            )
            self.assertEqual(second["counts"]["valid_products"], 2)
            offline_archive = (second.get("runtime") or {}).get("archive") or {}
            self.assertGreater(offline_archive.get("hits", 0), 0)
            self.assertEqual(offline_archive.get("writes"), 0)

    def test_entry_link_sources_override_and_inherit_the_global_selector(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            text = RULE_TEMPLATE.replace("__BASE__", base).replace("^/p[0-9]+", "^/(catalog/)?p[0-9]+")
            text = text.replace(
                '  link_selector: "a.product"',
                f'''  link_selector: 'a[href="/p3.html"]'
  sources:
    - type: entry_links
      url: "{base}/"
      link_selector: 'a[href="/p1.html"]'
    - type: entry_links
      url: "{base}/catalog/list"
      link_selector: 'a[href="p2.html"]'
    - type: entry_links
      url: "{base}/list?p=3"''',
            )
            rule = root / "rule.yaml"
            rule.write_text(text, encoding="utf-8")
            db_path = root / "tasks.db"
            result, _ = run_task(
                rule_path=rule,
                db_path=db_path,
                out_root=root / "tasks",
                task_id="entry-selectors",
                task_type="discovery",
                max_urls=10,
                max_products=10,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result["counts"]["valid_urls"], 3)
            self.assertEqual(
                {item.url: item.parent_url for item in TaskStore(db_path).items(
                    "entry-selectors", "product"
                )},
                {
                    f"{base}/p1.html": f"{base}/",
                    f"{base}/catalog/p2.html": f"{base}/catalog/list",
                    f"{base}/p3.html": f"{base}/list?p=3",
                },
            )

    def test_entry_links_accept_xpath_selector(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            text = RULE_TEMPLATE.replace("__BASE__", base)
            text = text.replace('schema_version: "1.1"', 'schema_version: "1.6"', 1)
            text = text.replace(
                '  link_selector: "a.product"',
                '  link_selector:\n'
                '    xpath: "//a[contains(@class, \'product\')]"',
                1,
            )
            rule = root / "rule.yaml"
            rule.write_text(text, encoding="utf-8")
            db_path = root / "tasks.db"
            result, _ = run_task(
                rule_path=rule,
                db_path=db_path,
                out_root=root / "tasks",
                task_id="entry-xpath",
                task_type="discovery",
                max_urls=10,
                max_products=10,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result["counts"]["valid_urls"], 2)
            self.assertEqual(
                {
                    item.url
                    for item in TaskStore(db_path).items("entry-xpath", "product")
                },
                {f"{base}/p1.html", f"{base}/p2.html"},
            )

    def test_next_listing_url_accepts_xpath_selector(self) -> None:
        page = HtmlPage(
            '<a rel="next" href="/list?p=2">Next</a>',
            "https://example.test/list",
        )
        item = types.SimpleNamespace(
            result={"page": 1}, url="https://example.test/list"
        )
        runner = object.__new__(TaskRunner)
        next_url = TaskRunner._next_listing_url(
            runner,
            item,
            page,
            {
                "type": "next_link",
                "selector": {"xpath": "//a[@rel='next']"},
            },
        )
        self.assertEqual(next_url, "https://example.test/list?p=2")

    def test_listing_source_max_pages_is_respected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule_text = RULE_TEMPLATE.replace("__BASE__", base)
            start = rule_text.index("\ndiscovery:") + 1
            end = rule_text.index("\nfetch:") + 1
            discovery = f'''discovery:
  strategies: ["entry_links"]
  product_url_patterns: ['^/p[0-9]+\\.html$']
  url_identity: "canonical"
  sources:
    - type: "listing"
      url: "{base}/list"
      product_link_selector: "a.product"
      max_pages: 2
      advance: {{type: "page_param", param: "p"}}

'''
            rule = root / "rule.yaml"
            rule.write_text(
                rule_text[:start] + discovery + rule_text[end:], encoding="utf-8"
            )
            result, _ = run_task(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id="listing-limit",
                task_type="product",
                max_products=10,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result["counts"]["valid_products"], 2)
            product_urls = {
                json.loads(line).get("source_url")
                for line in (root / "tasks" / "listing-limit" / "products.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            }
            self.assertNotIn(f"{base}/p3.html", product_urls)

    def _run_pagination_fixture(
        self, source: str, pages: dict[str, str | dict]
    ) -> tuple[list[str], set[str], dict[str, str | None]]:
        requests: list[str] = []
        with (
            tempfile.TemporaryDirectory() as temporary,
            fixture_server(requests=requests, pagination_pages=pages) as base,
        ):
            root = Path(temporary)
            template = RULE_TEMPLATE.replace("__BASE__", base)
            start = template.index("\ndiscovery:") + 1
            end = template.index("\nfetch:") + 1
            source = source.replace("__BASE__", base)
            rule_path = root / "rule.yaml"
            rule_path.write_text(
                template[:start]
                + "discovery:\n  sources:\n"
                + source
                + "  product_url_patterns: ['^/p[0-9]+[.]html$']\n  url_identity: canonical\n"
                + template[end:],
                encoding="utf-8",
            )
            db_path = root / "tasks.db"
            run_task(
                rule_path=rule_path,
                db_path=db_path,
                out_root=root / "tasks",
                task_id="pagination",
                task_type="discovery",
                max_urls=10,
                max_products=10,
                max_seconds=10,
                max_attempts=1,
                per_domain_rps=10,
            )
            store = TaskStore(db_path)
            products = {item.url.removeprefix(base) for item in store.items("pagination", "product")}
            stops = {
                item.url.removeprefix(base): item.result.get("stop")
                for item in store.items("pagination", "navigation")
            }
        return [path for path in requests if path != "/robots.txt"], products, stops

    def test_listing_explicit_next_continues_past_duplicate_and_filtered_pages(self) -> None:
        source = """\
    - type: listing
      url: "__BASE__/list"
      product_link_selector: a.product
      advance: {type: next_link}
"""
        pages = {
            "/list": '<a class="product" href="/p1.html">A</a><a rel="next" href="/list?brand=x&brand=y&p=2">Next</a>',
            "/list?brand=x&brand=y&p=2": '<a class="product" href="/p1.html">A</a><a rel="next" href="/list?p=3">Next</a>',
            "/list?p=3": '<a class="product" href="/terms">Excluded</a><a rel="next" href="/list?p=4">Next</a>',
            "/list?p=4": '<a class="product" href="/p2.html">B</a>',
        }
        requests, products, stops = self._run_pagination_fixture(source, pages)
        self.assertEqual(requests, list(pages))
        self.assertEqual(products, {"/p1.html", "/p2.html"})
        self.assertIsNone(stops["/list?brand=x&brand=y&p=2"])
        self.assertEqual(stops["/list?p=4"], "natural_end")

    def test_public_json_cursor_continues_past_duplicate_page(self) -> None:
        source = """\
    - type: public_json
      url: "__BASE__/catalog.json"
      items_path: items
      url_field: url
      pagination: {type: cursor, next_cursor_path: next}
"""
        pages = {
            "/catalog.json": {"items": [{"url": "/p1.html"}], "next": "second"},
            "/catalog.json?cursor=second": {"items": [{"url": "/p1.html"}], "next": "third"},
            "/catalog.json?cursor=third": {"items": [], "next": "fourth"},
            "/catalog.json?cursor=fourth": {"items": [{"url": "/p2.html"}], "next": None},
        }
        requests, products, stops = self._run_pagination_fixture(source, pages)
        self.assertEqual(requests, list(pages))
        self.assertEqual(products, {"/p1.html", "/p2.html"})
        self.assertIsNone(stops["/catalog.json?cursor=second"])
        self.assertIsNone(stops["/catalog.json?cursor=third"])
        self.assertEqual(stops["/catalog.json?cursor=fourth"], "natural_end")

    def test_pagination_reports_repeated_and_outside_scope_next_link(self) -> None:
        source = """\
    - type: listing
      url: "__BASE__/list"
      product_link_selector: a.product
      advance: {type: next_link}
"""
        for next_url, stop in (
            ("/list#same-page", "next_already_scheduled"),
            ("http://127.0.0.1:1/outside", "next_outside_scope"),
        ):
            with self.subTest(next_url=next_url):
                requests, products, stops = self._run_pagination_fixture(
                    source,
                    {"/list": f'<a class="product" href="/p1.html">A</a><a rel="next" href="{next_url}">Next</a>'},
                )
                self.assertEqual(requests, ["/list"])
                self.assertEqual(products, {"/p1.html"})
                self.assertEqual(stops["/list"], stop)

    def test_public_json_cursor_reports_repeat_or_trial_page_limit(self) -> None:
        for max_pages, last_url, stop in (
            (5, "/catalog.json?cursor=two", "next_already_scheduled"),
            (1, "/catalog.json", "max_pages"),
        ):
            with self.subTest(max_pages=max_pages):
                source = f"""\
    - type: public_json
      url: "__BASE__/catalog.json"
      items_path: items
      url_field: url
      pagination: {{type: cursor, next_cursor_path: next, max_pages: {max_pages}}}
"""
                pages = {
                    "/catalog.json": {"items": [{"url": "/p1.html"}], "next": "one"},
                    "/catalog.json?cursor=one": {"items": [{"url": "/p1.html"}], "next": "two"},
                    "/catalog.json?cursor=two": {"items": [{"url": "/p1.html"}], "next": "one"},
                }
                requests, products, stops = self._run_pagination_fixture(source, pages)
                self.assertEqual(requests, list(pages)[:max_pages])
                self.assertEqual(products, {"/p1.html"})
                self.assertEqual(stops[last_url], stop)

    def test_inferred_pagination_stops_when_no_products_added(self) -> None:
        cases = [
            (
                """\
    - type: listing
      url: "__BASE__/list"
      product_link_selector: a.product
      advance: {type: page_param, param: p}
""",
                {"/list": '<a class="product" href="/p1.html">A</a>', "/list?p=2": "<p>No items</p>"},
            ),
            (
                """\
    - type: public_json
      url: "__BASE__/catalog.json?offset=0&limit=1"
      items_path: items
      url_field: url
      pagination: {type: offset, page_size: 1}
""",
                {
                    "/catalog.json?offset=0&limit=1": {"items": [{"url": "/p1.html"}]},
                    "/catalog.json?offset=1&limit=1": {"items": []},
                },
            ),
        ]
        for source, pages in cases:
            with self.subTest(source=source):
                requests, products, stops = self._run_pagination_fixture(source, pages)
                self.assertEqual(requests, list(pages))
                self.assertEqual(products, {"/p1.html"})
                self.assertEqual(stops[requests[-1]], "no_new_items")

    def test_optional_category_missing_is_not_failure_or_quality_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule = root / "rule.yaml"
            text = RULE_TEMPLATE.replace("__BASE__", base)
            text = text.replace(
                "    category:\n"
                "      required: false\n"
                "      fallbacks:\n"
                '        - {type: constant, value: "Fixtures", label: "category"}\n',
                "",
            )
            rule.write_text(text, encoding="utf-8")
            result = run_and_export(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id="fixture-no-category",
                task_type="product",
                max_products=2,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result.task_result["counts"]["valid_products"], 2)
            self.assertEqual(result.task_result["counts"]["failed_products"], 0)
            self.assertEqual(result.task_result["quality_exceptions"], [])
            assert result.export_dir is not None
            records = [
                json.loads(line)
                for line in (result.export_dir / "records.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            self.assertEqual(len(records), 2)
            for record in records:
                self.assertEqual(record["category"], "")
                self.assertEqual(record["missing_reasons"]["category"], "NOT_FOUND")

    def test_optional_brand_missing_is_not_quality_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule = root / "rule.yaml"
            text = RULE_TEMPLATE.replace("__BASE__", base)
            text = text.replace(
                '    brand:\n'
                '      required: false\n'
                '      fallbacks:\n'
                '        - {type: constant, value: "Fixture Brand", label: "brand"}\n',
                "",
            )
            rule.write_text(text, encoding="utf-8")
            result = run_and_export(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id="fixture-no-brand",
                task_type="product",
                max_products=2,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result.task_result["quality_exceptions"], [])
            items = TaskStore(root / "tasks.db").items(
                "fixture-no-brand", "product"
            )
            preview = next(
                item.result["product_preview"]
                for item in items
                if item.result.get("product_preview")
            )
            self.assertEqual(preview["missing_reasons"], {})
            assert result.export_dir is not None
            record = json.loads(
                (result.export_dir / "records.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()[0]
            )
            self.assertEqual(record["missing_reasons"]["brand"], "NOT_PROVIDED")

    def test_suspicious_brand_is_quality_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule = root / "rule.yaml"
            text = RULE_TEMPLATE.replace("__BASE__", base)
            text = text.replace(
                'value: "Fixture Brand"',
                'value: "X Display 3 Weeks"',
            )
            rule.write_text(text, encoding="utf-8")
            result = run_and_export(
                rule_path=rule,
                db_path=root / "tasks.db",
                out_root=root / "tasks",
                task_id="fixture-suspicious-brand",
                task_type="product",
                max_products=2,
                max_seconds=30,
                max_attempts=1,
                per_domain_rps=50,
            )
            self.assertEqual(result.task_result["counts"]["valid_products"], 2)
            exceptions = result.task_result["quality_exceptions"]
            self.assertIsNotNone(result.app_export)
            assert result.app_export is not None
            self.assertEqual(
                result.app_export.products[0].brand, "X Display 3 Weeks"
            )
            self.assertEqual(len(exceptions), 2)
            self.assertTrue(
                all(
                    item["field_issues"]
                    == {"brand": "looks_like_availability_text"}
                    for item in exceptions
                )
            )
            assert result.export_dir is not None
            records = [
                json.loads(line)
                for line in (result.export_dir / "records.jsonl")
                .read_text(encoding="utf-8")
                .splitlines()
                if line.strip()
            ]
            self.assertEqual(
                records[0]["field_issues"],
                {"brand": "looks_like_availability_text"},
            )

    def _listing_row_rule(self, base: str, *, advance: str = "{type: none}") -> str:
        template = RULE_TEMPLATE.replace("__BASE__", base)
        template = template.replace(
            'schema_version: "1.1"', 'schema_version: "1.8"', 1
        )
        start = template.index("\ndiscovery:") + 1
        end = template.index("\nfetch:") + 1
        discovery = f'''discovery:
  sources:
    - type: listing
      url: "{base}/list"
      product_link_selector: "a.product"
      row:
        selector: "tr.item"
        id:
          fallbacks:
            - {{type: css_text, selector: ".sku", label: "row_sku"}}
        fields:
          name:
            fallbacks:
              - {{type: css_text, selector: ".name", label: "card_name"}}
          price.amount:
            fallbacks:
              - {{type: css_text, selector: ".price", label: "card_price"}}
          price.currency:
            fallbacks:
              - {{type: css_text, selector: ".currency", label: "card_currency"}}
          primary_image_url:
            fallbacks:
              - {{type: css_attr, selector: "img[src]", attr: "src", label: "card_image"}}
      advance: {advance}
  product_url_patterns: ['^/p[0-9]+\\.html$']
  url_identity: canonical

'''
        return template[:start] + discovery + template[end:]

    @staticmethod
    def _row_listing(index: int, **values: object) -> str:
        sku = str(values.get("sku", f"SKU-{index}"))
        href = str(values.get("href", f"/p{index}.html"))
        cells = [f'<td class="sku">{sku}</td>']
        link = f'<a class="product" href="{href}">'
        if values.get("name") is not None:
            link += f'<span class="name">{values["name"]}</span>'
        link += "</a>"
        cells.append(f"<td>{link}</td>")
        if values.get("price") is not None:
            cells.append(f'<td class="price">{values["price"]}</td>')
        if values.get("currency") is not None:
            cells.append(f'<td class="currency">{values["currency"]}</td>')
        if values.get("image") is not None:
            cells.append(f'<td><img src="{values["image"]}"></td>')
        return f'<tr class="item">{"".join(cells)}</tr>'

    @staticmethod
    def _row_table(rows: list[str], extra: str = "") -> str:
        return (
            '<html><body><table class="products"><tbody>'
            + "".join(rows)
            + f"</tbody></table>{extra}</body></html>"
        )

    @staticmethod
    def _detail_page(
        base: str,
        index: int,
        *,
        name: bool = True,
        price: bool = True,
        currency: str | None = "GBP",
        image: bool = True,
    ) -> str:
        head = ['<meta property="og:site_name" content="Fixture">']
        if image:
            head.append(f'<meta property="og:image" content="{base}/img/d{index}.jpg">')
        if price:
            head.append('<meta property="product:price:amount" content="9.00">')
            head.append(
                '<meta property="product:pretax_price:amount" content="8.00">'
            )
        if currency is not None:
            head.append(
                f'<meta property="product:price:currency" content="{currency}">'
            )
        head.append(f'<link rel="canonical" href="{base}/p{index}.html">')
        body = f'<div class="desc"><p>Detail body {index}.</p></div>'
        if name:
            body = f"<h1>Detail {index}</h1>" + body
        return f"<html><head>{''.join(head)}</head><body>{body}</body></html>"

    def _detail_pages(self, configured: dict[str, tuple[int, dict[str, object]]]) -> dict:
        return {
            path: (
                lambda base, index=index, options=options: self._detail_page(
                    base, index, **options
                )
            )
            for path, (index, options) in configured.items()
        }

    def test_listing_row_candidates_complete_detail_products(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            listing = self._row_table(
                [
                    self._row_listing(
                        1,
                        sku="SKU-1",
                        name="Row One",
                        price="7.50",
                        currency="GBP",
                        image="/img/row1.jpg",
                    ),
                    self._row_listing(
                        2,
                        sku="SKU-2",
                        name="Row Two",
                        price="8.00",
                        currency="EUR",
                        image="/img/row2.jpg",
                    ),
                    (
                        '<tr class="item"><td class="currency">GBP</td>'
                        '<td class="price">10.00</td><td class="sku">SKU-3</td>'
                        '<td><a class="product" href="/p3.html">'
                        '<span class="name">Row Three</span></a></td>'
                        '<td><img src="/img/row3.jpg"></td></tr>'
                    ),
                    self._row_listing(
                        1,
                        sku="SKU-1-DUP",
                        name="Duplicate One",
                        price="99.00",
                        currency="GBP",
                    ),
                    self._row_listing(
                        9,
                        sku="SKU-OUT",
                        href="/category/x.html",
                        name="Outside",
                    ),
                ]
            )
            pages = {
                "/list": listing,
                **self._detail_pages(
                    {
                        "/p1.html": (1, {"price": False}),
                        "/p2.html": (2, {}),
                        "/p3.html": (3, {"name": False}),
                    }
                ),
            }
            requests: list[str] = []
            with fixture_server(
                requests=requests, pagination_pages=pages
            ) as base:
                rule = root / "rule.yaml"
                rule.write_text(self._listing_row_rule(base), encoding="utf-8")
                result = run_and_export(
                    rule_path=rule,
                    db_path=root / "tasks.db",
                    out_root=root / "tasks",
                    task_id="row-fixture",
                    task_type="product",
                    max_products=10,
                    max_seconds=30,
                    max_attempts=1,
                    per_domain_rps=50,
                )
            counts = result.task_result["counts"]
            self.assertEqual(counts["valid_products"], 3)
            self.assertEqual(counts["failed_products"], 0)
            self.assertEqual(counts["excluded_products"], 0)
            assert result.export_dir is not None
            self.assertEqual(validate_run(result.export_dir), [])
            self.assertEqual(requests.count("/p1.html"), 1)
            store = TaskStore(root / "tasks.db")
            products = {
                item.url: item for item in store.items("row-fixture", "product")
            }
            self.assertEqual(
                set(products),
                {
                    f"{base}/p1.html",
                    f"{base}/p2.html",
                    f"{base}/p3.html",
                },
            )
            p1 = products[f"{base}/p1.html"]
            self.assertEqual(p1.result["price_amount"], 7.5)
            self.assertEqual(p1.result["price_currency"], "GBP")
            self.assertEqual(p1.result["row_candidate"]["id"], "SKU-1")
            self.assertEqual(p1.result["row_candidate"]["row_index"], 0)
            self.assertEqual(
                set(p1.result["row_candidate"]["used_fields"]),
                {"price.amount", "price.currency"},
            )
            p1_record = p1.result["product_record"]
            self.assertEqual(p1_record["field_sources"]["name"], "h1")
            self.assertEqual(
                p1_record["field_sources"]["price.amount"], "row:card_price"
            )
            self.assertEqual(
                p1_record["field_sources"]["price.currency"],
                "row:card_currency",
            )
            p2 = products[f"{base}/p2.html"]
            self.assertEqual(p2.result["price_amount"], 8.0)
            self.assertEqual(p2.result["price_currency"], "GBP")
            self.assertEqual(p2.result["row_candidate"]["id"], "SKU-2")
            self.assertEqual(p2.result["row_candidate"]["used_fields"], [])
            p2_record = p2.result["product_record"]
            self.assertFalse(
                p2_record["field_sources"]["price.amount"].startswith("row:")
            )
            p3 = products[f"{base}/p3.html"]
            self.assertEqual(p3.result["name"], "Row Three")
            self.assertEqual(p3.result["price_amount"], 8.0)
            self.assertEqual(p3.result["price_currency"], "GBP")
            self.assertEqual(p3.result["row_candidate"]["id"], "SKU-3")
            self.assertEqual(p3.result["row_candidate"]["used_fields"], ["name"])
            self.assertEqual(
                p3.result["product_record"]["field_sources"]["name"],
                "row:card_name",
            )
            navigation = {
                item.url: item
                for item in store.items("row-fixture", "navigation")
            }
            rows_stats = navigation[f"{base}/list"].result["rows"]
            self.assertEqual(rows_stats["matched"], 5)
            self.assertEqual(rows_stats["candidates"], 3)
            self.assertEqual(rows_stats["duplicate_link"], 1)
            self.assertEqual(rows_stats["out_of_scope_link"], 1)

    def test_row_config_survives_next_link_pagination(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            page_one = self._row_table(
                [
                    self._row_listing(
                        1,
                        sku="SKU-P1",
                        name="Page One",
                        price="5.00",
                        currency="GBP",
                        image="/img/row1.jpg",
                    )
                ],
                '<a rel="next" href="/list?p=2">Next</a>',
            )
            page_two = self._row_table(
                [
                    self._row_listing(
                        2,
                        sku="SKU-P2",
                        name="Page Two",
                        price="6.00",
                        currency="GBP",
                        image="/img/row2.jpg",
                    ),
                    self._row_listing(
                        1,
                        sku="SKU-P1-AGAIN",
                        name="Page One Again",
                        price="5.00",
                        currency="GBP",
                    ),
                ]
            )
            pages = {
                "/list": page_one,
                "/list?p=2": page_two,
                **self._detail_pages(
                    {
                        "/p1.html": (1, {}),
                        "/p2.html": (2, {}),
                    }
                ),
            }
            requests: list[str] = []
            with fixture_server(
                requests=requests, pagination_pages=pages
            ) as base:
                rule = root / "rule.yaml"
                rule.write_text(
                    self._listing_row_rule(base, advance="{type: next_link}"),
                    encoding="utf-8",
                )
                result, _ = run_task(
                    rule_path=rule,
                    db_path=root / "tasks.db",
                    out_root=root / "tasks",
                    task_id="row-pages",
                    task_type="product",
                    max_products=10,
                    max_seconds=30,
                    max_attempts=1,
                    per_domain_rps=50,
                )
            self.assertEqual(result["counts"]["valid_products"], 2)
            store = TaskStore(root / "tasks.db")
            product_items = store.items("row-pages", "product")
            self.assertEqual(
                {item.url for item in product_items},
                {f"{base}/p1.html", f"{base}/p2.html"},
            )
            p2 = next(item for item in product_items if item.url.endswith("/p2.html"))
            self.assertEqual(p2.result["row_candidate"]["id"], "SKU-P2")
            navigation = {
                item.url: item for item in store.items("row-pages", "navigation")
            }
            first_nav = navigation[f"{base}/list"]
            second_nav = navigation[f"{base}/list?p=2"]
            self.assertEqual(first_nav.result["rows"]["candidates"], 1)
            self.assertEqual(second_nav.result["rows"]["candidates"], 2)
            self.assertEqual(second_nav.result["added"], 1)
            self.assertEqual(second_nav.result["stop"], "natural_end")
            self.assertEqual(requests.count("/p1.html"), 1)

    def test_row_candidate_does_not_bypass_detail_fetch_or_validation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            listing = self._row_table(
                [
                    self._row_listing(
                        2,
                        sku="SKU-NO-NAME",
                        price="5.00",
                        currency="GBP",
                        image="/img/row2.jpg",
                    ),
                    self._row_listing(
                        404,
                        sku="SKU-404",
                        name="Missing Detail",
                        price="6.00",
                        currency="GBP",
                        image="/img/row404.jpg",
                    ),
                ]
            )
            pages = {
                "/list": listing,
                **self._detail_pages(
                    {"/p2.html": (2, {"name": False})}
                ),
            }
            with fixture_server(pagination_pages=pages) as base:
                rule = root / "rule.yaml"
                rule.write_text(self._listing_row_rule(base), encoding="utf-8")
                result, _ = run_task(
                    rule_path=rule,
                    db_path=root / "tasks.db",
                    out_root=root / "tasks",
                    task_id="row-final",
                    task_type="product",
                    max_products=10,
                    max_seconds=30,
                    max_attempts=1,
                    per_domain_rps=50,
                )
            counts = result["counts"]
            self.assertEqual(counts["valid_products"], 0)
            self.assertEqual(counts["failed_products"], 2)
            store = TaskStore(root / "tasks.db")
            items = {item.url: item for item in store.items("row-final", "product")}
            missing_name = items[f"{base}/p2.html"].result
            self.assertEqual(missing_name["reason"], "validation_error")
            self.assertIn("missing_name", missing_name["reasons"])
            self.assertNotIn("product_record", missing_name)
            failed_fetch = items[f"{base}/p404.html"].result
            self.assertEqual(failed_fetch["reason"], "http_404")
            self.assertNotIn("product_record", failed_fetch)

    def test_cli_run_command(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            root = Path(temporary)
            rule = root / "rule.yaml"
            rule.write_text(RULE_TEMPLATE.replace("__BASE__", base), encoding="utf-8")
            code = main(
                [
                    "run",
                    "--rule",
                    str(rule),
                    "--db",
                    str(root / "tasks.db"),
                    "--out-root",
                    str(root / "tasks"),
                    "--task-id",
                    "cli-fixture",
                    "--max-products",
                    "10",
                    "--max-seconds",
                    "30",
                    "--max-attempts",
                    "1",
                    "--per-domain-rps",
                    "50",
                ]
            )
            self.assertEqual(code, 0)
            export = root / "tasks" / "cli-fixture" / "export"
            self.assertTrue((export / "products.csv").is_file())
            self.assertEqual(validate_run(export), [])


class WebTaskIdTests(unittest.TestCase):
    def test_new_web_task_id_includes_site_and_utc_time(self) -> None:
        moment = datetime(2026, 12, 9, 15, 30, 12, tzinfo=UTC)
        task_id = new_web_task_id("www.Skatepro.ES", now=moment)
        self.assertRegex(
            task_id,
            r"^web-skatepro\.es-20261209-153012-[0-9a-f]{6}$",
        )

    def test_new_web_task_id_handles_urls_and_missing_site(self) -> None:
        moment = datetime(2026, 12, 9, 15, 30, 12, tzinfo=UTC)
        from_url = new_web_task_id("https://www.Example.com/path?q=1", now=moment)
        self.assertRegex(
            from_url,
            r"^web-example\.com-20261209-153012-[0-9a-f]{6}$",
        )
        no_site = new_web_task_id(None, now=moment)
        self.assertRegex(
            no_site,
            r"^web-20261209-153012-[0-9a-f]{6}$",
        )

    def test_new_web_task_id_limits_and_cleans_the_site_label(self) -> None:
        moment = datetime(2026, 12, 9, 15, 30, 12, tzinfo=UTC)
        task_id = new_web_task_id("www." + "a" * 60 + ".example", now=moment)
        self.assertRegex(
            task_id,
            r"^web-a{32}-20261209-153012-[0-9a-f]{6}$",
        )


class UnlimitedLimitTests(unittest.TestCase):
    def test_build_task_persists_unbounded_limits(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(
                RULE_TEMPLATE.replace("__BASE__", base),
                encoding="utf-8",
            )
            task = build_task(
                rule_path=rule,
                task_id="unbounded",
                task_type="product",
                max_urls=None,
                max_products=None,
                max_seconds=None,
                max_attempts=1,
            )
            self.assertIsNone(task.limits["max_urls"])
            self.assertIsNone(task.limits["max_products"])
            self.assertIsNone(task.limits["max_seconds"])
            self.assertEqual(task.limits["max_attempts"], 1)

    def test_unbounded_item_limits_use_runtime_sentinel(self) -> None:
        for task_type, key in (
            ("product", "max_products"),
            ("discovery", "max_urls"),
        ):
            fake = types.SimpleNamespace(
                task=types.SimpleNamespace(task_type=task_type, limits={key: None}),
                rule=types.SimpleNamespace(task_defaults={}),
                store=None,
            )
            self.assertEqual(
                TaskRunner._remaining_product_limit(fake),
                UNLIMITED_ITEMS,
            )

    def test_unbounded_seconds_does_not_expire(self) -> None:
        fake = types.SimpleNamespace(
            task=types.SimpleNamespace(
                limits={"max_seconds": None, "max_requests": None}
            ),
            _started_monotonic=time.monotonic() - 10_000,
        )
        self.assertFalse(TaskRunner._budget_exceeded(fake))


class ExecutionTargetSnapshotTests(unittest.TestCase):
    def test_build_task_snapshots_rule_target_and_applies_overrides(self) -> None:
        with tempfile.TemporaryDirectory() as temporary, fixture_server() as base:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(
                RULE_TEMPLATE.replace("__BASE__", base),
                encoding="utf-8",
            )
            default = build_task(
                rule_path=rule,
                task_id="snapshot-default",
                task_type="product",
                max_urls=5,
                max_products=5,
                max_seconds=30,
                max_attempts=1,
            )
            self.assertEqual(default.market, "GB")
            self.assertEqual(default.input.get("market"), "GB")
            self.assertEqual(default.input.get("locale"), "en-GB")
            explicit = build_task(
                rule_path=rule,
                task_id="snapshot-explicit",
                task_type="product",
                max_urls=5,
                max_products=5,
                max_seconds=30,
                max_attempts=1,
                market="GB",
                locale="fr-FR",
            )
            self.assertEqual(explicit.market, "GB")
            self.assertEqual(explicit.input.get("market"), "GB")
            self.assertEqual(explicit.input.get("locale"), "fr-FR")


if __name__ == "__main__":
    unittest.main()
