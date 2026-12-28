from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from typing import Any, ClassVar, Self
from unittest.mock import patch

from ecom_crawler import build_source_probe as probe
from ecom_crawler.build_source_probe import analyze_json_payload, infer_pagination, redact_url
from ecom_crawler.build_tools import build_parser, main


class FakeFetcherResponse:
    def __init__(
        self,
        body: bytes | str,
        *,
        status: int = 200,
        url: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.body = body.encode("utf-8") if isinstance(body, str) else body
        self.status = status
        self.url = url
        self.headers = headers or {"content-type": "application/json"}


class FakeFetcherSession:
    responses: ClassVar[dict[str, FakeFetcherResponse]] = {}
    calls: ClassVar[list[dict[str, Any]]] = []
    error: ClassVar[Exception | None] = None

    @classmethod
    def reset(cls) -> None:
        cls.responses = {}
        cls.calls = []
        cls.error = None

    def __init__(self, **kwargs: Any) -> None:
        self.options = kwargs
        self.context_entered = False

    def __enter__(self) -> Self:
        self.context_entered = True
        return self

    def __exit__(self, *exc_info: object) -> bool:
        return False

    def get(self, url: str, **kwargs: Any) -> FakeFetcherResponse:
        type(self).calls.append({"url": url, "kwargs": kwargs, "options": self.options})
        if type(self).error is not None:
            raise type(self).error
        response = type(self).responses.get(url)
        if response is None:
            return FakeFetcherResponse(b"not found", status=404, url=url, headers={})
        response.url = response.url or url
        return response


def run_sources(
    argv: list[str],
    html: str | None = None,
    *,
    responses: dict[str, FakeFetcherResponse] | None = None,
    sidecar: str | None = None,
) -> tuple[int, dict[str, Any], str]:
    FakeFetcherSession.reset()
    if responses:
        FakeFetcherSession.responses = responses
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.html"
        if html is not None:
            path.write_text(html, encoding="utf-8")
        if sidecar is not None:
            path.with_suffix(".url").write_text(sidecar, encoding="utf-8")
        args = list(argv)
        if html is not None:
            args = ["sources", "--html", str(path), *args]
        stdout = io.StringIO()
        with (
            patch.object(
                probe, "_fetcher_session_class", return_value=FakeFetcherSession
            ),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(args)
        output = stdout.getvalue()
    return code, json.loads(output), output


class SourceProbeTests(unittest.TestCase):
    def test_parser_accepts_sources_options(self) -> None:
        args = build_parser().parse_args(
            [
                "sources",
                "--html",
                "samples/page.html",
                "--probe",
                "--max-probes",
                "2",
                "--proxy",
                "http://127.0.0.1:7890",
            ]
        )
        self.assertEqual(args.command, "sources")
        self.assertTrue(args.probe)
        self.assertEqual(args.max_probes, 2)

    def test_static_html_with_data_uses_existing_source_without_network(self) -> None:
        html = """<html><head><title>Catalog</title></head><body>
        <h1>Durable widgets</h1>
        <p>Browse our public catalog of widgets and accessories for home and office.</p>
        <ul>
        <li><a href="/products/a">Widget A</a></li>
        <li><a href="/products/b">Widget B</a></li>
        <li><a href="/products/c">Widget C</a></li>
        </ul></body></html>"""
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog"], html
        )
        self.assertEqual(code, 0)
        self.assertTrue(payload["ok"])
        self.assertFalse(payload["document"]["shell_suspected"])
        self.assertTrue(payload["document"]["static_html_data"])
        self.assertEqual(payload["recommendation"]["action"], "use_existing_source")
        self.assertEqual(payload["recommendation"]["source"], "static_html")
        self.assertEqual(payload["probe_budget"]["performed"], 0)
        self.assertEqual(FakeFetcherSession.calls, [])

    def test_embedded_shell_reports_selector_and_product_path(self) -> None:
        inner = json.dumps(
            {
                "props": {
                    "pageProps": {
                        "product": {
                            "name": "Widget A",
                            "price": 19.99,
                            "currency": "USD",
                            "sku": "W-1",
                            "description": "Durable widget",
                        }
                    }
                }
            }
        )
        html = (
            "<html><body><noscript>Enable JavaScript</noscript>"
            f'<script id="__NEXT_DATA__" type="application/json">{inner}</script>'
            "</body></html>"
        )
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/products/a"], html
        )
        self.assertEqual(code, 0)
        self.assertTrue(payload["document"]["shell_suspected"])
        embedded = payload["signals"]["embedded_json"]
        self.assertEqual(len(embedded), 1)
        self.assertEqual(embedded[0]["selector"], "script#__NEXT_DATA__")
        self.assertEqual(embedded[0]["index"], 0)
        self.assertEqual(embedded[0]["product_objects"][0]["path"], "props.pageProps.product")
        fields = embedded[0]["product_objects"][0]["fields"]
        self.assertEqual(fields["name"], "name")
        self.assertEqual(fields["price.amount"], "price")
        self.assertEqual(fields["price.currency"], "currency")
        rec = payload["recommendation"]
        self.assertEqual(rec["action"], "use_existing_source")
        self.assertEqual(rec["source"], "embedded_json")
        self.assertIn("embedded_json_product_fields", rec["reason_codes"])
        self.assertEqual(FakeFetcherSession.calls, [])

    def test_public_json_probe_paginated_routes_to_public_json(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products?page=1').then(r => r.json())</script>
        </body></html>"""
        canonical = "https://shop.example/api/products?page=1"
        response = FakeFetcherResponse(
            json.dumps(
                {
                    "products": [
                        {
                            "name": "Widget A",
                            "url": "/products/a",
                            "price": 10,
                            "currency": "USD",
                        }
                    ],
                    "total": 42,
                    "page": 1,
                }
            ),
            headers={"content-type": "application/json; charset=utf-8"},
        )
        code, payload, _ = run_sources(
            [
                "--url",
                "https://shop.example/catalog",
                "--probe",
                "--proxy",
                "http://127.0.0.1:7890",
            ],
            html,
            responses={canonical: response},
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["probe_budget"]["performed"], 1)
        probe_item = payload["probes"][0]
        self.assertEqual(probe_item["result"], "json")
        self.assertEqual(probe_item["access"], "public")
        hint = probe_item["public_json"]
        self.assertTrue(hint["usable"])
        self.assertEqual(hint["items_path"], "products")
        self.assertEqual(hint["url_field"], "url")
        self.assertEqual(
            hint["pagination"], {"type": "page_param", "param": "page", "start": 1}
        )
        rec = payload["recommendation"]
        self.assertEqual(rec["action"], "use_existing_source")
        self.assertEqual(rec["source"], "public_json")
        self.assertIn("public_json_paginated", rec["reason_codes"])
        self.assertEqual(len(FakeFetcherSession.calls), 1)
        call = FakeFetcherSession.calls[0]
        self.assertEqual(call["url"], canonical)
        self.assertEqual(call["options"]["impersonate"], "chrome")
        self.assertEqual(call["options"]["retries"], 0)
        self.assertEqual(call["options"]["proxy"], "http://127.0.0.1:7890")
        self.assertEqual(call["kwargs"]["retries"], 0)
        self.assertTrue(call["kwargs"]["follow_redirects"])
        self.assertNotIn("headers", call["kwargs"])
        self.assertNotIn("cookies", call["kwargs"])

    def test_probe_needed_without_probe_option(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products?page=1')</script>
        </body></html>"""
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog"], html
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["probe_budget"]["performed"], 0)
        rec = payload["recommendation"]
        self.assertEqual(rec["action"], "probe_needed")
        self.assertIn("public_json_candidates_unprobed", rec["reason_codes"])
        self.assertEqual(payload["candidates"][0]["probe_status"], "not_requested")
        self.assertEqual(FakeFetcherSession.calls, [])

    def test_required_headers_or_session_routes_to_adapter(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products')</script>
        </body></html>"""
        url = "https://shop.example/api/products"
        response = FakeFetcherResponse(
            b"<html><body><h1>Forbidden</h1></body></html>",
            status=403,
            headers={"content-type": "text/html"},
        )
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog", "--probe"],
            html,
            responses={url: response},
        )
        self.assertEqual(code, 0)
        probe_item = payload["probes"][0]
        self.assertEqual(probe_item["result"], "requires_headers_or_session")
        self.assertEqual(probe_item["access"], "requires_headers_or_session")
        rec = payload["recommendation"]
        self.assertEqual(rec["action"], "use_adapter")
        self.assertEqual(rec["source"], "hybrid_adapter")
        self.assertIn("endpoint_requires_headers_or_session", rec["reason_codes"])
        self.assertNotEqual(rec["source"], "public_json")

    def test_auth_and_challenge_and_rate_limit_are_stop_or_browser(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products')</script>
        </body></html>"""
        url = "https://shop.example/api/products"
        cases = [
            (
                FakeFetcherResponse(
                    b"<html><title>Sign in</title><input type='password'></html>",
                    status=401,
                    headers={"content-type": "text/html"},
                ),
                "stop",
                "access_boundary_auth_required",
            ),
            (
                FakeFetcherResponse(
                    b"<html><title>Just a moment...</title></html>",
                    status=403,
                    headers={"content-type": "text/html", "cf-mitigated": "challenge"},
                ),
                "use_browser",
                "challenge_requires_browser_or_stealth_path",
            ),
            (
                FakeFetcherResponse(
                    b'{"error":"slow down"}',
                    status=429,
                    headers={"content-type": "application/json", "retry-after": "30"},
                ),
                "stop",
                "rate_limited",
            ),
        ]
        for response, action, reason in cases:
            with self.subTest(reason=reason):
                code, payload, _ = run_sources(
                    ["--url", "https://shop.example/catalog", "--probe"],
                    html,
                    responses={url: response},
                )
                self.assertEqual(code, 0)
                self.assertEqual(payload["recommendation"]["action"], action)
                self.assertIn(reason, payload["recommendation"]["reason_codes"])
                if reason == "rate_limited":
                    self.assertEqual(payload["probes"][0]["retry_after"], 30.0)

    def test_no_public_data_branches(self) -> None:
        shell = """<html><body><div id="root"></div>
        <script>console.log('app shell only')</script></body></html>"""
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog"], shell
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["recommendation"]["action"], "use_browser")
        self.assertIn("client_rendered_shell", payload["recommendation"]["reason_codes"])

        empty = "<html><body><div id='root'></div></body></html>"
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog"], empty
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["recommendation"]["action"], "stop")
        self.assertIn("no_usable_public_data", payload["recommendation"]["reason_codes"])

        login = """<html><body><form method="post" action="/login">
        <input name="user"><input name="password" type="password">
        <input type="hidden" name="__VIEWSTATE" value="secret"></form></body></html>"""
        code, payload, output = run_sources(
            ["--url", "https://shop.example/login"], login
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["recommendation"]["action"], "stop")
        self.assertIn("access_boundary_login_form", payload["recommendation"]["reason_codes"])
        self.assertIn("__VIEWSTATE", payload["signals"]["forms"][0]["hidden_fields"])
        self.assertNotIn("secret", output)

    def test_probe_budget_and_non_get_candidates_are_ignored(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>
        fetch('/api/products?page=1');
        fetch('/api/products?page=2');
        fetch('/api/products?page=${page}');
        axios.post('/api/store/search', {query: 'a'});
        </script></body></html>"""
        responses = {
            "https://shop.example/api/products?page=1": FakeFetcherResponse(
                '{"products":[{"name":"A","url":"/p/a","price":1,"currency":"USD"}],"total":1}'
            ),
            "https://shop.example/api/products?page=2": FakeFetcherResponse(
                '{"products":[{"name":"B","url":"/p/b","price":1,"currency":"USD"}],"total":1}'
            ),
        }
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog", "--probe", "--max-probes", "1"],
            html,
            responses=responses,
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["probe_budget"]["performed"], 1)
        self.assertEqual(payload["probe_budget"]["skipped_limit"], 1)
        by_url = {item["url"]: item for item in payload["candidates"]}
        post = by_url["https://shop.example/api/store/search"]
        self.assertEqual(post["method"], "POST")
        self.assertFalse(post["probeable"])
        self.assertEqual(post["probe_skip_reason"], "method_not_get")
        templated = next(
            item
            for item in payload["candidates"]
            if "templated_url" in item["signals"]
        )
        self.assertFalse(templated["probeable"])
        self.assertEqual(templated["probe_skip_reason"], "templated_url")
        skipped = by_url["https://shop.example/api/products?page=2"]
        self.assertEqual(skipped["probe_status"], "skipped_limit")
        self.assertEqual(len(FakeFetcherSession.calls), 1)
        self.assertEqual(FakeFetcherSession.calls[0]["url"], "https://shop.example/api/products?page=1")

    def test_sensitive_query_is_redacted_and_not_probed(self) -> None:
        self.assertEqual(
            redact_url("https://shop.example/api?token=topsecret&page=1"),
            "https://shop.example/api?token=%5Bredacted%5D&page=1",
        )
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products?token=topsecret&page=1')</script>
        </body></html>"""
        code, payload, output = run_sources(
            ["--url", "https://shop.example/catalog", "--probe"], html
        )
        self.assertEqual(code, 0)
        self.assertNotIn("topsecret", output)
        candidate = payload["candidates"][0]
        self.assertFalse(candidate["probeable"])
        self.assertEqual(candidate["probe_skip_reason"], "dynamic_query_token")
        self.assertIn("dynamic_query_token", candidate["signals"])
        self.assertEqual(FakeFetcherSession.calls, [])
        self.assertEqual(payload["probes"], [])

    def test_explicit_candidate_url_and_out_file(self) -> None:
        html = "<html><body><div id='root'></div><script>var app=1;</script></body></html>"
        explicit = "https://api.example.test/catalog?page=1"
        response = FakeFetcherResponse(
            json.dumps(
                {
                    "items": [
                        {"title": "Widget", "link": "/widget", "price": 5, "currency": "EUR"}
                    ],
                    "total": 2,
                }
            )
        )
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "evidence" / "sources.json"
            FakeFetcherSession.reset()
            FakeFetcherSession.responses = {explicit: response}
            path = Path(tmp) / "page.html"
            path.write_text(html, encoding="utf-8")
            stdout = io.StringIO()
            with (
                patch.object(
                    probe, "_fetcher_session_class", return_value=FakeFetcherSession
                ),
                contextlib.redirect_stdout(stdout),
            ):
                code = main(
                    [
                        "sources",
                        "--html",
                        str(path),
                        "--url",
                        "https://shop.example/catalog",
                        "--probe",
                        "--candidate-url",
                        explicit,
                        "--out",
                        str(out),
                    ]
                )
            payload = json.loads(stdout.getvalue())
            self.assertEqual(code, 0)
            self.assertEqual(payload["out"], str(out))
            self.assertEqual(json.loads(out.read_text(encoding="utf-8"))["command"], "sources")
        candidate = next(item for item in payload["candidates"] if item["source"] == "explicit")
        self.assertFalse(candidate["same_origin"])
        self.assertTrue(candidate["probeable"])
        self.assertEqual(payload["probes"][0]["result"], "json")
        self.assertEqual(payload["recommendation"]["source"], "public_json")
        self.assertEqual(payload["probes"][0]["public_json"]["items_path"], "items")

    def test_sidecar_canonical_and_json_ld(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products')</script></body></html>"""
        code, payload, _ = run_sources(
            [],
            html,
            sidecar="https://shop.example/collections/all\n",
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["page_url_source"], "sidecar")
        self.assertEqual(payload["page_url"], "https://shop.example/collections/all")
        self.assertEqual(payload["candidates"][0]["url"], "https://shop.example/api/products")

        ld = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Widget A",
                "offers": {"price": "19.99", "priceCurrency": "USD"},
            }
        )
        html_ld = (
            "<html><body><noscript>JS</noscript>"
            f'<script type="application/ld+json">{ld}</script></body></html>'
        )
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/products/a"], html_ld
        )
        self.assertEqual(code, 0)
        self.assertTrue(payload["signals"]["json_ld"]["product_like"])
        self.assertEqual(payload["recommendation"]["source"], "json_ld")
        self.assertIn("json_ld_product_data", payload["recommendation"]["reason_codes"])

    def test_offset_and_cursor_pagination_inference(self) -> None:
        offset_payload = analyze_json_payload(
            {
                "items": [
                    {"name": "A", "price": 1, "url": "/p/a"},
                ],
                "total": 100,
                "has_more": True,
            }
        )
        offset = infer_pagination(
            "https://shop.example/api/items?skip=0&limit=20",
            offset_payload,
            item_count=1,
        )
        self.assertEqual(offset["pagination"]["type"], "offset")
        self.assertEqual(offset["pagination"]["offset_param"], "skip")
        self.assertEqual(offset["pagination"]["limit_param"], "limit")
        self.assertEqual(offset["pagination"]["page_size"], 20)
        self.assertEqual(offset["pagination"]["total_path"], "total")
        self.assertEqual(offset["evidence"]["has_next_paths"], ["has_more"])

        cursor_payload = analyze_json_payload(
            {
                "data": {
                    "items": [{"title": "B", "link": "/p/b", "price": 2}],
                },
                "nextCursor": "abc123",
                "hasNext": True,
            }
        )
        cursor = infer_pagination(
            "https://shop.example/api/items", cursor_payload, item_count=1
        )
        self.assertEqual(cursor["pagination"]["type"], "cursor")
        self.assertEqual(cursor["pagination"]["cursor_param"], "cursor")
        self.assertEqual(cursor["pagination"]["next_cursor_path"], "nextCursor")
        self.assertEqual(cursor["evidence"]["next_cursor_paths"], ["nextCursor"])
        self.assertEqual(cursor["evidence"]["has_next_paths"], ["hasNext"])

    def test_invalid_inputs_exit_two_with_structured_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing = Path(tmp) / "missing.html"
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["sources", "--html", str(missing)])
            self.assertEqual(code, 2)
            payload = json.loads(stdout.getvalue())
            self.assertFalse(payload["ok"])
            self.assertEqual(payload["command"], "sources")

            path = Path(tmp) / "page.html"
            path.write_text("<html><body>content enough for a page</body></html>", encoding="utf-8")
            for argv, needle in [
                (["sources", "--html", str(path), "--url", "not-a-url"], "--url"),
                (["sources", "--html", str(path), "--max-probes", "9"], "--max-probes"),
                (
                    ["sources", "--html", str(path), "--candidate-url", "/relative"],
                    "--candidate-url",
                ),
            ]:
                stdout = io.StringIO()
                with contextlib.redirect_stdout(stdout):
                    code = main(argv)
                payload = json.loads(stdout.getvalue())
                self.assertEqual(code, 2)
                self.assertFalse(payload["ok"])
                self.assertIn(needle, payload["error"])

    def test_probe_dependency_or_transport_errors_are_structured(self) -> None:
        html = """<html><body><div id="root"></div>
        <script>fetch('/api/products')</script></body></html>"""
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog", "--probe"],
            html,
            responses={},
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["probes"][0]["result"], "http_error")
        self.assertEqual(payload["probes"][0]["status"], 404)
        self.assertEqual(payload["recommendation"]["action"], "use_browser")
        self.assertIn("client_rendered_shell", payload["recommendation"]["reason_codes"])

        FakeFetcherSession.reset()
        FakeFetcherSession.error = RuntimeError("Cookie=secret transport failed")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.html"
            path.write_text(html, encoding="utf-8")
            stdout = io.StringIO()
            with (
                patch.object(
                    probe, "_fetcher_session_class", return_value=FakeFetcherSession
                ),
                contextlib.redirect_stdout(stdout),
            ):
                code = main(
                    [
                        "sources",
                        "--html",
                        str(path),
                        "--url",
                        "https://shop.example/catalog",
                        "--probe",
                    ]
                )
            payload = json.loads(stdout.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(payload["probes"][0]["result"], "transport_error")
        self.assertEqual(payload["recommendation"]["action"], "use_browser")
        self.assertNotIn("secret", stdout.getvalue())

    def test_data_attribute_endpoint_candidate(self) -> None:
        html = """<html><body><div id="root" data-api-url="/api/products?page=1">
        <script>var app=1;</script></div></body></html>"""
        code, payload, _ = run_sources(
            ["--url", "https://shop.example/catalog"], html
        )
        self.assertEqual(code, 0)
        self.assertEqual(payload["candidates"][0]["url"], "https://shop.example/api/products?page=1")
        self.assertEqual(payload["candidates"][0]["source"], "data_attribute")
        self.assertTrue(payload["candidates"][0]["probeable"])


if __name__ == "__main__":
    unittest.main()
