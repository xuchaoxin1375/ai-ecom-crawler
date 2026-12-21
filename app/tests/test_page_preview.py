from __future__ import annotations

import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from typing import ClassVar, Self
from unittest import mock

import httpx2
import yaml
from fastapi.testclient import TestClient

from ecom_crawler.image_proxy import ProxyAttempt
from ecom_crawler.page_preview import (
    PageFetch,
    PagePreviewError,
    PagePreviewTooLargeError,
    PagePreviewTypeError,
    PagePreviewUrlError,
    archive_paths,
    fetch_page,
    fetch_page_with_attempts,
    frame_block_reason,
    load_archived_page,
    read_archive_meta,
    sanitize_page_html,
    validate_page_url,
)
from ecom_crawler.rule_trial import inspect_rule_sample
from ecom_crawler.runtime.archive import archive_host, archive_url_key
from ecom_crawler.runtime.models import Task
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}
URL = "https://1.1.1.1/item"
HTML = (
    "<!DOCTYPE html><html><head><title>Demo  Page</title></head>"
    "<body><h1>商品</h1><p>完整描述</p></body></html>"
).encode()


class _FakeResponse:
    def __init__(
        self,
        status_code: int = 200,
        *,
        headers: dict[str, str] | None = None,
        content: bytes = b"",
        url: str = URL,
    ) -> None:
        self.status_code = status_code
        self.headers = httpx2.Headers(headers or {})
        self._content = content
        self.url = url

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def iter_bytes(self):
        if self._content:
            yield self._content


class _FakeClient:
    responses: ClassVar[list[_FakeResponse]] = []
    requests: ClassVar[list[tuple[str, str | None]]] = []

    def __init__(self, *, proxy: str | None = None, **_: object) -> None:
        self.proxy = proxy

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def stream(self, method: str, url: str, **_: object) -> _FakeResponse:
        self.requests.append((url, self.proxy))
        return self.responses.pop(0)


def _headers(**values: str) -> httpx2.Headers:
    return httpx2.Headers(values)


def _page_fetch(**overrides: object) -> PageFetch:
    data: dict[str, object] = {
        "status": 200,
        "final_url": URL,
        "headers": _headers(**{"content-type": "text/html; charset=utf-8"}),
        "body": HTML,
        "content_type": "text/html",
    }
    data.update(overrides)
    return PageFetch(**data)  # type: ignore[arg-type]


def _write_archive(
    root: Path,
    url: str = URL,
    *,
    body: bytes = HTML,
    **meta: object,
) -> None:
    body_path, meta_path = archive_paths(root, url)
    body_path.parent.mkdir(parents=True, exist_ok=True)
    body_path.write_bytes(gzip.compress(body))
    payload = {
        "url": url,
        "final_url": URL,
        "status": 200,
        "content_type": "text/html; charset=utf-8",
        "fetched_at": "2026-11-27T10:32:00Z",
        "task_id": "task-archive",
        "sha256": hashlib.sha256(body).hexdigest(),
    }
    payload.update(meta)
    meta_path.write_text(json.dumps(payload), encoding="utf-8")


class NetGuardTests(unittest.TestCase):
    def test_page_url_blocks_private_hosts_and_credentials(self) -> None:
        self.assertEqual(validate_page_url(URL), URL)
        for value in (
            "file:///tmp/item.html",
            "ftp://1.1.1.1/item",
            "http://127.0.0.1/item",
            "http://localhost/item",
            "http://10.0.0.1/item",
            "http://user:pass@1.1.1.1/item",
            f"https://1.1.1.1/{'x' * 3000}",
        ):
            with self.subTest(value=value[:40]), self.assertRaises(PagePreviewUrlError):
                validate_page_url(value)


class FramePolicyTests(unittest.TestCase):
    def test_absent_headers_allow_framing(self) -> None:
        self.assertIsNone(
            frame_block_reason(
                _headers(),
                frame_origin="http://127.0.0.1:8765",
                page_url=URL,
            )
        )

    def test_x_frame_options_blocks(self) -> None:
        for value in ("DENY", "sameorigin", "ALLOW-FROM https://example.com"):
            with self.subTest(value=value):
                self.assertEqual(
                    frame_block_reason(
                        _headers(**{"x-frame-options": value}),
                        frame_origin="http://127.0.0.1:8765",
                        page_url=URL,
                    ),
                    "x-frame-options",
                )
        self.assertIsNone(
            frame_block_reason(
                _headers(**{"x-frame-options": "ALLOWALL"}),
                frame_origin="http://127.0.0.1:8765",
                page_url=URL,
            )
        )

    def test_csp_frame_ancestors(self) -> None:
        cases = [
            ("frame-ancestors 'none'", "csp-frame-ancestors"),
            ("frame-ancestors 'self'", "csp-frame-ancestors"),
            ("frame-ancestors *", None),
            ("frame-ancestors https:", "csp-frame-ancestors"),
            ("frame-ancestors http:", None),
            ("frame-ancestors http://127.0.0.1:8765", None),
            ("frame-ancestors https://shop.example.com", "csp-frame-ancestors"),
            ("default-src 'self'", None),
        ]
        for value, expected in cases:
            with self.subTest(value=value):
                self.assertEqual(
                    frame_block_reason(
                        _headers(**{"content-security-policy": value}),
                        frame_origin="http://127.0.0.1:8765",
                        page_url=URL,
                    ),
                    expected,
                )

    def test_csp_wildcards_and_ports(self) -> None:
        self.assertIsNone(
            frame_block_reason(
                _headers(
                    **{
                        "content-security-policy": (
                            "frame-ancestors https://*.example.com:8443"
                        )
                    }
                ),
                frame_origin="https://shop.example.com:8443",
                page_url=URL,
            )
        )
        self.assertEqual(
            frame_block_reason(
                _headers(
                    **{
                        "content-security-policy": (
                            "frame-ancestors https://*.example.com"
                        )
                    }
                ),
                frame_origin="https://example.com",
                page_url=URL,
            ),
            "csp-frame-ancestors",
        )
        self.assertIsNone(
            frame_block_reason(
                _headers(
                    **{
                        "content-security-policy": (
                            "frame-ancestors https://example.com:*"
                        )
                    }
                ),
                frame_origin="https://example.com:8443",
                page_url=URL,
            )
        )

    def test_multiple_policies_must_all_allow(self) -> None:
        headers = httpx2.Headers(
            [
                ("content-security-policy", "frame-ancestors *"),
                ("content-security-policy", "frame-ancestors 'none'"),
            ]
        )
        self.assertEqual(
            frame_block_reason(
                headers,
                frame_origin="http://127.0.0.1:8765",
                page_url=URL,
            ),
            "csp-frame-ancestors",
        )
        report_only = _headers(
            **{"content-security-policy-report-only": "frame-ancestors 'none'"}
        )
        self.assertIsNone(
            frame_block_reason(
                report_only,
                frame_origin="http://127.0.0.1:8765",
                page_url=URL,
            )
        )

    def test_x_frame_options_wins_over_permissive_csp(self) -> None:
        self.assertEqual(
            frame_block_reason(
                _headers(
                    **{
                        "x-frame-options": "SAMEORIGIN",
                        "content-security-policy": "frame-ancestors *",
                    }
                ),
                frame_origin="http://127.0.0.1:8765",
                page_url=URL,
            ),
            "x-frame-options",
        )


class PageFetchTests(unittest.TestCase):
    def test_fetch_page_follows_public_redirect_and_returns_status(self) -> None:
        with mock.patch("ecom_crawler.page_preview.httpx2.Client", _FakeClient):
            _FakeClient.requests = []
            _FakeClient.responses = [
                _FakeResponse(
                    status_code=302,
                    headers={"location": "/final"},
                ),
                _FakeResponse(
                    status_code=403,
                    headers={"content-type": "text/html; charset=utf-8"},
                    content=b"<html><body>blocked</body></html>",
                    url=f"{URL}/final",
                ),
            ]
            page = fetch_page(URL, proxy=None)
        self.assertEqual(page.status, 403)
        self.assertEqual(
            page.final_url,
            "https://1.1.1.1/final",
        )
        self.assertEqual(_FakeClient.requests[0][1], None)

    def test_fetch_page_rejects_private_redirect(self) -> None:
        with mock.patch("ecom_crawler.page_preview.httpx2.Client", _FakeClient):
            _FakeClient.responses = [
                _FakeResponse(
                    status_code=302,
                    headers={"location": "http://127.0.0.1/private"},
                )
            ]
            with self.assertRaises(PagePreviewUrlError):
                fetch_page(URL, proxy=None)

    def test_fetch_page_rejects_non_html_oversize_and_empty(self) -> None:
        with mock.patch("ecom_crawler.page_preview.httpx2.Client", _FakeClient):
            _FakeClient.responses = [
                _FakeResponse(
                    headers={"content-type": "application/pdf"},
                    content=b"%PDF-1.7",
                )
            ]
            with self.assertRaises(PagePreviewTypeError):
                fetch_page(URL, proxy=None)

            _FakeClient.responses = [
                _FakeResponse(
                    headers={"content-type": "text/html"},
                    content=b"<html>" + b"x" * 64 + b"</html>",
                )
            ]
            with self.assertRaises(PagePreviewTooLargeError):
                fetch_page(URL, proxy=None, max_bytes=16)

            _FakeClient.responses = [
                _FakeResponse(
                    headers={"content-type": "text/html"},
                    content=b"",
                )
            ]
            with self.assertRaises(PagePreviewError):
                fetch_page(URL, proxy=None)

    def test_fetch_page_with_attempts_falls_through_proxy_failures(self) -> None:
        class _FailingProxyClient(_FakeClient):
            def stream(self, method: str, url: str, **kwargs: object) -> _FakeResponse:
                if self.proxy:
                    raise httpx2.ConnectError("proxy unavailable")
                return super().stream(method, url, **kwargs)

        with mock.patch("ecom_crawler.page_preview.httpx2.Client", _FailingProxyClient):
            _FailingProxyClient.responses = [
                _FakeResponse(
                    headers={"content-type": "text/html"},
                    content=HTML,
                )
            ]
            page, attempt = fetch_page_with_attempts(
                URL,
                [
                    ProxyAttempt("task", "http://task-proxy:8080"),
                    ProxyAttempt("direct", None),
                ],
            )
        self.assertEqual(page.status, 200)
        self.assertEqual(attempt, ProxyAttempt("direct", None))

    def test_fetch_page_with_attempts_does_not_retry_unsupported_content(self) -> None:
        calls: list[str | None] = []

        def fake_fetch(url: str, *, proxy: str | None, **_: object) -> PageFetch:
            calls.append(proxy)
            raise PagePreviewTypeError("not html")

        with (
            mock.patch("ecom_crawler.page_preview.fetch_page", side_effect=fake_fetch),
            self.assertRaises(PagePreviewTypeError),
        ):
            fetch_page_with_attempts(
                URL,
                [
                    ProxyAttempt("task", "http://task-proxy:8080"),
                    ProxyAttempt("direct", None),
                ],
            )
        self.assertEqual(calls, ["http://task-proxy:8080"])


class SanitizerTests(unittest.TestCase):
    def test_sanitizer_strips_active_content_and_injects_base(self) -> None:
        body = (
            "<html><head><title> Demo  Page </title>"
            "<base href='https://evil.example/'>"
            "<meta http-equiv='refresh' content='0;url=/next'>"
            "<meta http-equiv='content-security-policy' content=\"default-src 'self'\">"
            "<meta charset='utf-8'></head>"
            "<body onload='steal()'>"
            "<script>alert(1)</script>"
            "<iframe src='https://evil.example/'></iframe>"
            "<object data='x'></object><embed src='x'>"
            "<a href='javascript:alert(1)'>bad</a>"
            "<a href='https://1.1.1.1/ok'>ok</a>"
            "<img src='/img.png' onerror='steal()'>"
            "<form action='javascript:steal()'>"
            "<input autofocus></form>"
            "<svg><script>alert(1)</script></svg>"
            "<p>完整描述</p></body></html>"
        ).encode()
        page, title = sanitize_page_html(body, base_url=URL)
        self.assertEqual(title, "Demo Page")
        for removed in (
            "<script",
            "<iframe",
            "<object",
            "<embed",
            "javascript:",
            "onload=",
            "onerror=",
            "autofocus",
            "http-equiv=\"refresh\"",
            "content-security-policy",
            "charset=\"gbk\"",
            "https://evil.example/",
        ):
            with self.subTest(removed=removed):
                self.assertNotIn(removed, page)
        self.assertEqual(page.count("charset="), 1)
        self.assertIn(f'<base href="{URL}">', page)
        self.assertIn('charset="utf-8"', page)
        self.assertIn("完整描述", page)
        self.assertIn('href="https://1.1.1.1/ok"', page)
        self.assertIn('src="/img.png"', page)

    def test_sanitizer_falls_back_to_plain_text(self) -> None:
        with mock.patch(
            "ecom_crawler.page_preview.lxml_html.document_fromstring",
            side_effect=ValueError("bad"),
        ):
            page, title = sanitize_page_html(b"<p>broken", base_url=URL)
        self.assertIsNone(title)
        self.assertIn("&lt;p&gt;broken", page)
        self.assertIn(f'<base href="{URL}">', page)


class ArchiveTests(unittest.TestCase):
    def test_archive_round_trip_and_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_archive(root)
            meta = read_archive_meta(root, URL)
            self.assertIsNotNone(meta)
            page = load_archived_page(root, URL)
            self.assertIsNotNone(page)
            assert page is not None
            self.assertEqual(page.status, 200)
            self.assertEqual(page.final_url, URL)
            self.assertEqual(page.task_id, "task-archive")
            self.assertEqual(page.body, HTML)
            self.assertEqual(
                archive_paths(root, URL)[0].parent,
                root / archive_host(URL),
            )
            self.assertEqual(
                archive_paths(root, URL)[0].name,
                f"{archive_url_key(URL)}.html.gz",
            )

    def test_archive_rejects_broken_non_html_and_oversize(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_archive(root)
            body_path, _ = archive_paths(root, URL)
            body_path.write_bytes(b"not gzip")
            self.assertIsNone(load_archived_page(root, URL))

            _write_archive(root, content_type="application/pdf")
            self.assertIsNone(load_archived_page(root, URL))

            _write_archive(root, body=b"<html>" + b"x" * 128 + b"</html>")
            with (
                mock.patch("ecom_crawler.page_preview.MAX_ARCHIVE_BYTES", 32),
                self.assertRaises(PagePreviewTooLargeError),
            ):
                load_archived_page(root, URL)


class TaskRuleTrialApiTests(unittest.TestCase):
    url = "https://example.com/products/pack?variant=private-value"
    fetched_at = "2026-11-27T10:32:00Z"
    sample = (
        b'<html><head><script type="application/ld+json">'
        b'{"@type":"Product","name":"Archive Pack","sku":"MAIN",'
        b'"offers":[{"price":25,"priceCurrency":"USD"},{"price":19,"priceCurrency":"EUR"}],'
        b'"image":"https://example.com/pack.jpg"}</script></head><body>Pack</body></html>'
    )

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db_path = self.root / "tasks.db"
        self.out = self.root / "out"
        self.archive_root = self.out / "archive"
        self.rules = self.root / "rules"
        self.rules.mkdir()
        reference = Path(__file__).resolve().parents[1] / "src/ecom_crawler/harness/resources/reference-rule.yaml"
        self.rule = self.rules / "run.yaml"
        self.rule.write_bytes(reference.read_bytes())
        digest = hashlib.sha256(self.rule.read_bytes()).hexdigest()
        self.store = TaskStore(self.db_path)
        self.store.create_task(Task(
            task_id="trial",
            plan_id="example-shop-build",
            plan_version="2026.11.23-1",
            task_type="product",
            state="FINISHED",
            input={"rule_path": str(self.rule)},
            rule_sha256=digest,
            rule_package_sha256=digest,
        ))
        self.client = TestClient(create_app(self.db_path, self.out, self.rules), headers=HEADERS)

    def _archive(self, body: bytes | None = None, **overrides: object) -> None:
        meta = {
            "task_id": "trial",
            "final_url": self.url,
            "fetched_at": self.fetched_at,
            **overrides,
        }
        _write_archive(self.archive_root, self.url, body=self.sample if body is None else body, **meta)

    def _trial(self, **overrides: object):
        return self.client.post(
            "/api/tasks/trial/rule-test",
            json={
                "url": self.url,
                "fetched_at": self.fetched_at,
                "archive_sha256": hashlib.sha256(self.sample).hexdigest(),
                **overrides,
            },
        )

    def test_owned_archive_matches_cli_without_writing_or_fetching(self) -> None:
        self._archive()
        body_path, meta_path = archive_paths(self.archive_root, self.url)
        before = (self.store.get_task("trial"), body_path.read_bytes(), meta_path.read_bytes())
        with mock.patch("socket.getaddrinfo", side_effect=AssertionError("no DNS")):
            response = self._trial(show_values=True)
            default = self._trial()
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.assertEqual(default.status_code, 200, default.text)
        self.assertNotIn("Archive Pack", default.text)
        self.assertNotIn("private-value", response.text)
        report = response.json()
        self.assertEqual(report.pop("fetched_at"), self.fetched_at)
        expected = inspect_rule_sample(self.rule, body_path, self.url, show_values=True)
        self.assertEqual(report, json.loads(json.dumps(expected)))
        self.assertEqual(report["fields"]["price.amount"]["value"], 25)
        self.assertEqual(report["fields"]["price.currency"]["value"], "USD")
        after = (self.store.get_task("trial"), body_path.read_bytes(), meta_path.read_bytes())
        self.assertEqual(after, before)

    def test_missing_replaced_corrupt_and_stale_archives_are_rejected(self) -> None:
        for meta in (None, {"task_id": "another"}, {"sha256": "stale"}, {"fetched_at": "other"}):
            with self.subTest(meta=meta):
                if meta is not None:
                    self._archive(**meta)
                response = self._trial()
                self.assertEqual(response.status_code, 409, response.text)
                self.assertEqual(response.json()["error"]["code"], "ARCHIVE_UNAVAILABLE")
        self._archive(body=self.sample.replace(b"Archive Pack", b"New Pack"))
        response = self._trial()
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["error"]["code"], "ARCHIVE_UNAVAILABLE")

    def test_rule_drift_and_unscoped_addresses_are_rejected(self) -> None:
        response = self._trial(url="https://other.example/products/pack")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "RULE_TEST_SCOPE")
        self._archive(final_url="https://other.example/products/pack")
        response = self._trial()
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["error"]["code"], "RULE_TEST_SCOPE")
        self.rule.write_bytes(self.rule.read_bytes() + b"\n# changed\n")
        response = self._trial()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "RULE_UNAVAILABLE")

    def test_preview_does_not_offer_a_mismatched_archive_digest(self) -> None:
        self._archive(sha256="0" * 64)
        response = self.client.get(
            "/api/page-preview", params={"url": self.url, "task_id": "trial", "source": "archive"},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["origin"], "archive")
        self.assertIsNone(response.json()["archive"]["sha256"])

    def test_oversized_archive_and_challenge_pages_are_reported(self) -> None:
        challenge = b"<html><title>Just a moment...</title></html>"
        self._archive(body=challenge)
        response = self._trial(archive_sha256=hashlib.sha256(challenge).hexdigest())
        self.assertEqual(response.status_code, 200, response.text)
        self.assertFalse(response.json()["ok"])
        self.assertEqual(response.json()["validation_reasons"], ["challenge_page"])
        self.assertEqual(response.json()["fields"], {})

        with mock.patch("ecom_crawler.page_preview.MAX_ARCHIVE_BYTES", len(challenge) - 1):
            response = self._trial(archive_sha256=hashlib.sha256(challenge).hexdigest())
        self.assertEqual(response.status_code, 413, response.text)
        self.assertEqual(response.json()["error"]["code"], "PAGE_TOO_LARGE")

    def test_rows_scope_requires_listing_row_rule(self) -> None:
        self._archive()
        response = self._trial(scope="rows")
        self.assertEqual(response.status_code, 422, response.text)
        self.assertEqual(response.json()["error"]["code"], "RULE_TEST_FAILED")

    def test_read_only_deployment_allows_trial_and_preserves_write_guards(self) -> None:
        self._archive()
        self.client = TestClient(
            create_app(self.db_path, self.out, self.rules, read_only=True), headers=HEADERS,
        )
        self.assertEqual(self._trial().status_code, 200)
        self.assertEqual(self.client.post("/api/tasks/trial/start").status_code, 403)
        cross_origin = self.client.post(
            "/api/tasks/trial/rule-test",
            headers={"Origin": "https://other.example"},
            json={
                "url": self.url,
                "fetched_at": self.fetched_at,
                "archive_sha256": hashlib.sha256(self.sample).hexdigest(),
            },
        )
        self.assertEqual(cross_origin.status_code, 403)


class TaskRuleTrialRowsApiTests(unittest.TestCase):
    url = "https://example.com/list"
    fetched_at = "2026-11-27T10:32:00Z"
    sample = (
        b'<html><body>'
        b'<div class="row"><span class="sku">SKU-A</span>'
        b'<a class="product-link" href="/products/a?ref=private-value">'
        b'<span class="name">Archive Row</span></a>'
        b'<span class="price">19.00</span><span class="currency">EUR</span></div>'
        b'<div class="row"><span class="sku">SKU-B</span></div>'
        b"</body></html>"
    )

    def setUp(self) -> None:
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db_path = self.root / "tasks.db"
        self.out = self.root / "out"
        self.archive_root = self.out / "archive"
        self.rules = self.root / "rules"
        self.rules.mkdir()
        reference = (
            Path(__file__).resolve().parents[1]
            / "src/ecom_crawler/harness/resources/reference-rule.yaml"
        )
        rule = yaml.safe_load(reference.read_text(encoding="utf-8"))
        rule["schema_version"] = "1.8"
        rule["discovery"] = {
            "sources": [
                {
                    "type": "listing",
                    "url": self.url,
                    "product_link_selector": "a.product-link",
                    "row": {
                        "selector": "div.row",
                        "id": {
                            "fallbacks": [
                                {
                                    "type": "css_text",
                                    "selector": ".sku",
                                    "label": "row_sku",
                                }
                            ]
                        },
                        "fields": {
                            "name": {
                                "fallbacks": [
                                    {
                                        "type": "css_text",
                                        "selector": ".name",
                                        "label": "card_name",
                                    }
                                ]
                            },
                            "price.amount": {
                                "fallbacks": [
                                    {
                                        "type": "css_text",
                                        "selector": ".price",
                                        "label": "card_price",
                                    }
                                ]
                            },
                            "price.currency": {
                                "fallbacks": [
                                    {
                                        "type": "css_text",
                                        "selector": ".currency",
                                        "label": "card_currency",
                                    }
                                ]
                            },
                        },
                    },
                }
            ],
            "product_url_patterns": ["/products/[^/]+$"],
            "url_identity": "canonical",
        }
        self.rule = self.rules / "run.yaml"
        self.rule.write_text(
            yaml.safe_dump(rule, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        digest = hashlib.sha256(self.rule.read_bytes()).hexdigest()
        self.store = TaskStore(self.db_path)
        self.store.create_task(
            Task(
                task_id="trial",
                plan_id="example-shop-build",
                plan_version="2026.11.23-1",
                task_type="product",
                state="FINISHED",
                input={"rule_path": str(self.rule)},
                rule_sha256=digest,
                rule_package_sha256=digest,
            )
        )
        self.client = TestClient(
            create_app(self.db_path, self.out, self.rules), headers=HEADERS
        )
        meta = {
            "task_id": "trial",
            "final_url": self.url,
            "fetched_at": self.fetched_at,
        }
        _write_archive(self.archive_root, self.url, body=self.sample, **meta)

    def _trial(self, **overrides: object):
        return self.client.post(
            "/api/tasks/trial/rule-test",
            json={
                "url": self.url,
                "fetched_at": self.fetched_at,
                "archive_sha256": hashlib.sha256(self.sample).hexdigest(),
                "scope": "rows",
                **overrides,
            },
        )

    def test_archived_listing_rows_trial_and_show_values(self) -> None:
        body_path, meta_path = archive_paths(self.archive_root, self.url)
        before = (
            self.store.get_task("trial"),
            body_path.read_bytes(),
            meta_path.read_bytes(),
        )
        with mock.patch("socket.getaddrinfo", side_effect=AssertionError("no DNS")):
            default = self._trial()
            shown = self._trial(show_values=True)
        self.assertEqual(default.status_code, 200, default.text)
        self.assertEqual(shown.status_code, 200, shown.text)
        report = default.json()
        self.assertTrue(report["ok"])
        self.assertEqual(report["scope"], "rows")
        self.assertEqual(report["rows"]["matched"], 2)
        self.assertEqual(report["rows"]["candidates"], 1)
        self.assertEqual(report["rows"]["stats"]["missing_link"], 1)
        self.assertEqual(
            report["rows"]["items"][0]["fields"]["name"]["source"], "card_name"
        )
        self.assertNotIn("Archive Row", default.text)
        self.assertNotIn("private-value", shown.text)
        shown_report = shown.json()
        self.assertEqual(
            shown_report["rows"]["items"][0]["fields"]["name"]["value"],
            "Archive Row",
        )
        self.assertEqual(
            shown_report["rows"]["items"][0]["url"],
            "https://example.com/products/a",
        )
        after = (
            self.store.get_task("trial"),
            body_path.read_bytes(),
            meta_path.read_bytes(),
        )
        self.assertEqual(after, before)


class PagePreviewApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        root = Path(self.temporary.name)
        self.db_path = root / "tasks.db"
        self.out_root = root / "tasks"
        self.archive_root = root / "archive"
        self.store = TaskStore(self.db_path)
        self.store.create_task(
            Task(
                task_id="task-1",
                plan_id="fixture",
                plan_version="1.0.0",
                task_type="product",
                state="FINISHED",
                input={
                    "proxy": "http://task-proxy:8080",
                    "archive": {
                        "mode": "sample",
                        "root": str(self.archive_root),
                    },
                },
            )
        )
        self.client = TestClient(
            create_app(self.db_path, self.out_root),
            headers=HEADERS,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _preview(self, **params: str) -> dict[str, object]:
        response = self.client.get(
            "/api/page-preview",
            params={"url": URL, "task_id": "task-1", **params},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_live_page_uses_frame_when_direct_and_allowed(self) -> None:
        captured: list[list[ProxyAttempt]] = []

        def fake_fetch(url: str, attempts: list[ProxyAttempt]):
            captured.append(attempts)
            return _page_fetch(), ProxyAttempt("direct", None)

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            side_effect=fake_fetch,
        ):
            response = self.client.get(
                "/api/page-preview",
                params={"url": URL, "task_id": "task-1"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(response.headers.get("cache-control"), "no-store")
        self.assertEqual(payload["strategy"], "frame")
        self.assertEqual(payload["origin"], "live")
        self.assertTrue(payload["frame_allowed"])
        self.assertEqual(payload["proxy_route"], "direct")
        self.assertFalse(payload["archive_available"])
        self.assertIn(f'<base href="{URL}">', payload["html"])
        self.assertEqual(
            captured[0],
            [
                ProxyAttempt("task", "http://task-proxy:8080"),
                ProxyAttempt("direct", None),
            ],
        )

    def test_proxy_route_prefers_source_and_blocked_frame_reports_reason(self) -> None:
        def fake_fetch(url: str, attempts: list[ProxyAttempt]):
            return _page_fetch(), ProxyAttempt("task", "http://task-proxy:8080")

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            side_effect=fake_fetch,
        ):
            payload = self._preview()
        self.assertEqual(payload["strategy"], "source")
        self.assertEqual(payload["proxy_route"], "task")
        self.assertTrue(payload["frame_allowed"])

        blocked = _page_fetch(headers=_headers(**{"x-frame-options": "DENY"}))

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            return_value=(blocked, ProxyAttempt("direct", None)),
        ):
            payload = self._preview()
        self.assertEqual(payload["strategy"], "source")
        self.assertFalse(payload["frame_allowed"])
        self.assertEqual(payload["frame_block_reason"], "x-frame-options")

    def test_archive_is_preferred_and_can_be_bypassed(self) -> None:
        _write_archive(self.archive_root, task_id="task-archive")

        def should_not_fetch(*_: object, **__: object) -> None:
            raise AssertionError("archive hit must not fetch the network")

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            side_effect=should_not_fetch,
        ):
            payload = self._preview()
        self.assertEqual(payload["origin"], "archive")
        self.assertEqual(payload["strategy"], "source")
        self.assertEqual(payload["fetched_at"], "2026-11-27T10:32:00Z")
        self.assertEqual(payload["archive"]["task_id"], "task-archive")
        self.assertTrue(payload["archive_available"])

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            return_value=(_page_fetch(), ProxyAttempt("task", "http://task-proxy:8080")),
        ):
            live = self._preview(source="live")
        self.assertEqual(live["origin"], "live")
        self.assertTrue(live["archive_available"])
        self.assertEqual(live["archive"]["task_id"], "task-archive")

    def test_archive_miss_errors(self) -> None:
        response = self.client.get(
            "/api/page-preview",
            params={"url": URL, "task_id": "task-1", "source": "archive"},
        )
        self.assertEqual(response.status_code, 404, response.text)
        self.assertEqual(response.json()["error"]["code"], "ARCHIVE_MISS")

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            return_value=(_page_fetch(), ProxyAttempt("direct", None)),
        ):
            payload = self._preview()
        self.assertEqual(payload["origin"], "live")

    def test_error_mapping(self) -> None:
        invalid = self.client.get(
            "/api/page-preview",
            params={"url": "http://127.0.0.1/item", "task_id": "task-1"},
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid.json()["error"]["code"], "INVALID_PAGE_URL")

        missing = self.client.get(
            "/api/page-preview",
            params={"url": URL, "task_id": "missing"},
        )
        self.assertEqual(missing.status_code, 404)

        cases = [
            (PagePreviewTypeError("not html"), 415, "PAGE_TYPE_UNSUPPORTED"),
            (PagePreviewTooLargeError("too big"), 413, "PAGE_TOO_LARGE"),
            (PagePreviewError("all routes failed", attempts=["task"]), 502, "PAGE_FETCH_FAILED"),
        ]
        for error, status, code in cases:
            with self.subTest(code=code), mock.patch(
                "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
                side_effect=error,
            ):
                response = self.client.get(
                    "/api/page-preview",
                    params={"url": URL, "task_id": "task-1"},
                )
                self.assertEqual(response.status_code, status, response.text)
                self.assertEqual(response.json()["error"]["code"], code)

    def test_no_task_uses_service_defaults_and_system_setting(self) -> None:
        self.client.put(
            "/api/system/image-proxy",
            json={"mode": "specified", "proxy": "http://system-proxy:8080"},
        )
        captured: list[list[ProxyAttempt]] = []

        def fake_fetch(url: str, attempts: list[ProxyAttempt]):
            captured.append(attempts)
            return _page_fetch(), ProxyAttempt("system", "http://system-proxy:8080")

        with mock.patch(
            "ecom_crawler.web.tasks_api.fetch_page_with_attempts",
            side_effect=fake_fetch,
        ):
            response = self.client.get(
                "/api/page-preview",
                params={"url": URL},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            captured[0],
            [ProxyAttempt("system", "http://system-proxy:8080")],
        )
