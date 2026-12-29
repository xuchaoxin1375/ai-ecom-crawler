from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from ecom_crawler.manual import sampling
from ecom_crawler.manual.sampling import (
    MAX_SAMPLES_PER_DRAFT,
    SampleError,
    SelectorValidationError,
    TaskScope,
    challenge_suspected,
    check_selector,
    compute_target_fingerprint,
    fetch_sample_page,
    is_html_response,
    login_suspected,
    sanitize_sample_html,
    validate_sample_url,
)
from ecom_crawler.manual.schema import empty_document as legacy_empty_document
from ecom_crawler.manual.service import ManualDraftService
from ecom_crawler.runtime.models import (
    FetchResult,
    WorkbenchNode,
    WorkbenchTaskDef,
    utc_now,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}

SAMPLE_HTML = """<!doctype html>
<html><head><title>Catalog</title></head>
<body>
<ul class="products">
  <li class="card"><h2 class="name">Alpha</h2><a href="/p/alpha">Voir</a><span class="price">10,00 €</span><span class="tag">x</span><span class="tag">y</span></li>
  <li class="card"><h2 class="name">Beta</h2><a href="/p/beta">Voir</a><span class="price">20,00 €</span></li>
  <li class="card"><h2 class="name">Gamma</h2><a href="/p/gamma">Voir</a></li>
</ul>
</body></html>""".encode()


def make_result(
    url: str = "https://shop.example/catalog",
    *,
    body: bytes = SAMPLE_HTML,
    status: int = 200,
    content_type: str = "text/html; charset=utf-8",
    engine: str = "static",
    error: str = "",
    meta: dict | None = None,
) -> FetchResult:
    return FetchResult(
        status=status,
        url=url,
        body=body,
        error=error,
        meta={"content_type": content_type, "engine": engine, **(meta or {})},
    )


class SamplingUnitTests(unittest.TestCase):
    def test_scope_validation_rejects_out_of_scope_and_private_hosts(self) -> None:
        scope = TaskScope(
            entry_url="https://shop.example/catalog",
            allowed_bases=("shop.example",),
        )
        self.assertTrue(scope.contains_host("shop.example"))
        self.assertTrue(scope.contains_host("cdn.shop.example"))
        self.assertFalse(scope.contains_host("evil.example"))
        with mock.patch(
            "ecom_crawler.manual.sampling.validate_public_http_url",
            side_effect=lambda value, **kwargs: value,
        ):
            self.assertEqual(
                validate_sample_url("https://cdn.shop.example/list", scope),
                "https://cdn.shop.example/list",
            )
            for bad in (
                "",
                "ftp://shop.example/x",
                "https://user:pass@shop.example/x",
                "https://evil.example/x",
                "https://shop.example/" + "a" * 3000,
            ):
                with self.subTest(bad=bad[:40]), self.assertRaises(SampleError) as caught:
                    validate_sample_url(bad, scope)
                self.assertEqual(caught.exception.code, "SAMPLE_SCOPE_DENIED")
        local_scope = TaskScope(
            entry_url="http://localhost/", allowed_bases=("localhost",)
        )
        with self.assertRaises(SampleError) as caught:
            validate_sample_url("http://localhost/page", local_scope)
        self.assertEqual(caught.exception.code, "SAMPLE_SCOPE_DENIED")
        self.assertEqual(caught.exception.details.get("reason"), "non_public_address")

    def test_sanitizer_strips_active_content_and_keeps_safe_links(self) -> None:
        raw = b"""<!doctype html><html><head><title>  Sample &amp; Page  </title>
        <base href="https://evil.example/">
        <meta http-equiv="refresh" content="0;url=https://evil.example/">
        <link rel="import" href="/x.html">
        <link rel="stylesheet" href="https://cdn.example/site.css">
        <link rel="preload" as="style" href="/fonts.css">
        <style>
        @import url("https://cdn.example/import.css");
        @font-face { font-family: "X"; src: url("/x.woff2"); }
        .grid { display: grid; }
        </style>
        </head><body onload="alert(1)">
        <script>alert(2)</script>
        <iframe src="https://evil.example/frame"></iframe>
        <form action="/submit" method="post"><input type="submit" value="Go"><input type="password" name="pw"></form>
        <a href="javascript:alert(3)" onclick="alert(4)">bad</a>
        <a href="/ok" target="_blank">good</a>
        <img src="/img.png" onerror="alert(5)">
        <img src="data:image/png;base64,AAAA">
        <img src="data:text/html;base64,AAAA">
        <div style="background:url(javascript:alert(6))">styled</div>
        </body></html>"""
        preview, title = sanitize_sample_html(
            raw, base_url="https://shop.example/catalog"
        )
        self.assertEqual(title, "Sample & Page")
        lowered = preview.lower()
        for forbidden in (
            "<script",
            "<iframe",
            "<form",
            "onload=",
            "onclick=",
            "onerror=",
            "javascript:",
            'href="javascript',
            'action="/submit"',
            'http-equiv="refresh"',
            "<base href=\"https://evil.example/",
            'rel="import"',
            "data:text/html",
            "<link",
            "cdn.example/site.css",
            "/fonts.css",
            "@import",
            "@font-face",
        ):
            self.assertNotIn(forbidden, lowered)
        self.assertIn('href="/ok"', preview)
        self.assertIn("data:image/png;base64,AAAA", preview)
        self.assertIn('<base href="https://shop.example/catalog"', preview)
        self.assertIn("Content-Security-Policy", preview)
        self.assertIn("default-src 'none'", preview)
        self.assertIn("script-src 'none'", preview)
        self.assertIn("style-src 'unsafe-inline'", preview)
        self.assertIn("font-src 'none'", preview)
        self.assertIn("id=\"ecom-preview-base\"", preview)
        self.assertIn(".grid { display: grid; }", preview)
        self.assertIn("Sample &amp; Page", preview)

    def test_response_classifier_and_challenge_helpers(self) -> None:
        self.assertTrue(is_html_response("text/html; charset=utf-8", b"<html>"))
        self.assertTrue(is_html_response("application/xhtml+xml", b"<html>"))
        self.assertFalse(is_html_response("application/json", b"{}"))
        self.assertTrue(is_html_response("text/plain", b"<!doctype html><html>"))
        self.assertFalse(is_html_response("text/plain", b"plain text"))
        blocked = FetchResult(
            status=403,
            url="https://shop.example/",
            body=b"<html><title>Just a moment</title><div class='challenge-platform'></div></html>",
        )
        self.assertTrue(challenge_suspected(blocked))
        login = FetchResult(
            status=401,
            url="https://shop.example/login",
            body=b"<html><title>Sign in</title><form><input type='password' name='pw'></form></html>",
        )
        self.assertTrue(login_suspected(login))
        self.assertFalse(
            login_suspected(FetchResult(status=200, url="https://x/", body=SAMPLE_HTML))
        )

    def test_target_fingerprint_tracks_target_engine_and_proxy(self) -> None:
        target = {
            "node_id": "n-1",
            "entry_url": "https://shop.example/catalog",
            "domain": "shop.example",
            "site_key": "shop.example",
            "country": "FR",
            "language": "fr",
            "market": "FR",
            "category": "lamps",
            "proxy": None,
        }
        first = compute_target_fingerprint(target, engine="static")
        self.assertEqual(first, compute_target_fingerprint(dict(target), engine="static"))
        self.assertNotEqual(first, compute_target_fingerprint(target, engine="browser"))
        self.assertNotEqual(
            first, compute_target_fingerprint({**target, "entry_url": "https://shop.example/other"}, engine="static")
        )
        self.assertNotEqual(
            first,
            compute_target_fingerprint(
                {**target, "proxy": "http://127.0.0.1:7890"}, engine="static"
            ),
        )

    def test_check_selector_unit_engine(self) -> None:
        row = check_selector(
            SAMPLE_HTML,
            url="https://shop.example/catalog",
            scope="row",
            selector="ul.products > li.card",
        )
        self.assertTrue(row["valid"])
        self.assertEqual(row["matched"], 3)
        self.assertEqual(row["match_count"], 3)
        self.assertEqual(row["row_count"], 3)
        self.assertEqual(row["matched_rows"], 3)
        self.assertFalse(row["rows_truncated"])
        self.assertEqual(len(row["rows"]), 3)
        self.assertTrue(row["rows"][0]["value"].startswith("Alpha"))
        self.assertEqual(row["rows"][0]["row_index"], 1)
        self.assertEqual(row["rows"][0]["status"], "ok")

        field = check_selector(
            SAMPLE_HTML,
            url="https://shop.example/catalog",
            scope="field",
            selector=".tag",
            row_selector="ul.products > li.card",
        )
        self.assertTrue(field["valid"])
        self.assertEqual(field["row_count"], 3)
        self.assertEqual(field["matched_rows"], 1)
        self.assertEqual(field["match_count"], 2)
        self.assertEqual(field["matched"], 2)
        self.assertEqual(field["rows"][0]["value"], "x")
        self.assertEqual(field["rows"][0]["matches"], 2)
        self.assertEqual(field["rows"][0]["status"], "ok")
        self.assertIn("MULTI_MATCH", field["rows"][0]["issue_codes"])

        missing = check_selector(
            SAMPLE_HTML,
            url="https://shop.example/catalog",
            scope="field",
            selector=".missing",
            row_selector="li.card",
        )
        self.assertTrue(missing["valid"])
        self.assertEqual(missing["matched"], 0)
        self.assertIn("NO_MATCH", {i["code"] for i in missing["issues"]})

        with self.assertRaises(SelectorValidationError):
            check_selector(
                SAMPLE_HTML,
                url="https://shop.example/catalog",
                scope="row",
                selector="li[",
            )
        with self.assertRaises(SelectorValidationError):
            check_selector(
                SAMPLE_HTML,
                url="https://shop.example/catalog",
                scope="field",
                selector=".name",
            )

    def test_fetch_sample_page_reuses_runtime_engines(self) -> None:
        class FakeSession:
            pass

        class FakeManager:
            def __init__(self, **kwargs):
                self.kwargs = kwargs

            def __enter__(self):
                return FakeSession()

            def __exit__(self, *args):
                return None

        created: dict = {}

        class FakeStaticFetcher:
            def __init__(self, session, **kwargs):
                created["kwargs"] = kwargs

            def get(self, url, *, item_type=None):
                created["url"] = url
                created["item_type"] = item_type
                return FetchResult(
                    status=200,
                    url=url,
                    body=b"<html></html>",
                    meta={"content_type": "text/html"},
                )

            def close(self):
                created["closed"] = True

        with (
            mock.patch.object(sampling, "FetcherSession", FakeManager),
            mock.patch.object(sampling, "ScraplingFetcher", FakeStaticFetcher),
        ):
            result = fetch_sample_page(
                "https://shop.example/catalog",
                engine="static",
                timeout_seconds=5,
                delay_ms=100,
                proxy="http://proxy.example:8080",
            )
        self.assertEqual(result.status, 200)
        self.assertEqual(created["url"], "https://shop.example/catalog")
        self.assertEqual(created["kwargs"]["timeout_ms"], 5000)
        self.assertEqual(created["kwargs"]["delay_ms"], 100)
        self.assertEqual(created["kwargs"]["proxy"], "http://proxy.example:8080")
        self.assertTrue(created["closed"])

        class FailingFetcher(FakeStaticFetcher):
            def get(self, url, *, item_type=None):
                raise RuntimeError("boom-secret")

        with (
            mock.patch.object(sampling, "FetcherSession", FakeManager),
            mock.patch.object(sampling, "ScraplingFetcher", FailingFetcher),
            self.assertRaises(SampleError) as caught,
        ):
            fetch_sample_page("https://shop.example/catalog", engine="static")
        self.assertEqual(caught.exception.code, "SAMPLE_FETCH_FAILED")
        self.assertNotIn("boom-secret", str(caught.exception))

        browser_created: dict = {}

        class FakeBrowserFetcher:
            def __init__(self, store, **kwargs):
                browser_created["root_exists"] = Path(kwargs["out_root"]).is_dir()
                browser_created["config"] = kwargs["config"]

            def get(self, url, *, item_type=None):
                return FetchResult(
                    status=200,
                    url=url,
                    body=b"<html></html>",
                    meta={"content_type": "text/html", "engine": "browser"},
                )

            def close(self):
                browser_created["closed"] = True

        with mock.patch.object(sampling, "BrowserFetcher", FakeBrowserFetcher):
            result = fetch_sample_page(
                "https://shop.example/catalog",
                engine="browser",
                proxy="http://proxy.example:8080",
                timeout_seconds=7,
                store=object(),
            )
        self.assertEqual(result.status, 200)
        self.assertEqual(browser_created["config"].page.timeout_ms, 7000)
        self.assertEqual(browser_created["config"].launch.proxy, "http://proxy.example:8080")
        self.assertTrue(browser_created["closed"])
        self.assertTrue(browser_created["root_exists"])


class ManualSampleApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.rules_dir = self.root / "rules"
        self.store = TaskStore(self.db_path)
        self.node_id = "n-sample"
        self.store.create_workbench_task(
            WorkbenchNode(
                node_id=self.node_id,
                node_type="task",
                name="Sample Shop",
            ),
            WorkbenchTaskDef(
                node_id=self.node_id,
                input_url="https://shop.example/catalog",
                domain="shop.example",
                site_key="shop.example",
                rule_id=f"task-{self.node_id}",
                rule_version="2026.12.20-2",
                rule_path="",
                country="FR",
                language="fr",
                market="FR",
                proxy=None,
                limits={"per_domain_rps": 2.5, "delay_ms": 120},
            ),
        )
        self.guard = mock.patch(
            "ecom_crawler.manual.sampling.validate_public_http_url",
            side_effect=lambda value, **kwargs: value,
        )
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.fetch_patch = mock.patch("ecom_crawler.manual.service.fetch_sample_page")
        self.fetch_mock = self.fetch_patch.start()
        self.addCleanup(self.fetch_patch.stop)
        self.fetch_mock.side_effect = lambda *args, **kwargs: make_result(
            url=args[0],
            engine=kwargs.get("engine", "static"),
        )
        self.client = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(self.client.close)
        self._enable()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _enable(self) -> None:
        response = self.client.put(
            "/api/system/manual-settings", json={"manual_collector_enabled": True}
        )
        self.assertEqual(response.status_code, 200, response.text)

    def _draft(self) -> dict:
        response = self.client.post(f"/api/tasks/{self.node_id}/manual-drafts", json={})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _sample(self, draft_id: str, **payload: object) -> dict:
        response = self.client.post(
            f"/api/manual-drafts/{draft_id}/samples", json=payload
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _sample_file(self, draft_id: str, sample_id: str) -> Path:
        return self.root / "manual_samples" / draft_id / f"{sample_id}.html"

    def _preview_file(self, draft_id: str, sample_id: str) -> Path:
        return self.root / "manual_samples" / draft_id / f"{sample_id}.html.preview.html"

    def test_create_sample_returns_sanitized_preview_and_private_file(self) -> None:
        draft = self._draft()
        raw = b"""<!doctype html><html><head><title>Shop</title></head>
        <body><script>window.secret='x'</script><ul><li class="card"><h2>Alpha</h2>
        <a href="/p/alpha" onclick="track()">Go</a></li></ul></body></html>"""
        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = make_result(
            url="https://shop.example/catalog?page=2",
            body=raw,
            meta={
                "headers": {"Set-Cookie": "secret-cookie"},
                "cookie": "secret-cookie",
            },
        )
        response = self.client.post(
            f"/api/manual-drafts/{draft['draft_id']}/samples",
            json={"url": "https://shop.example/catalog?page=2", "engine": "static"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        body = response.json()
        sample = body["sample"]
        self.assertEqual(sample["requested_url"], "https://shop.example/catalog?page=2")
        self.assertEqual(sample["final_url"], "https://shop.example/catalog?page=2")
        self.assertEqual(sample["status"], 200)
        self.assertEqual(sample["engine"], "static")
        self.assertEqual(sample["content_type"], "text/html")
        self.assertEqual(sample["byte_size"], len(raw))
        self.assertEqual(sample["sha256"], hashlib.sha256(raw).hexdigest())
        self.assertFalse(sample["stale"])
        self.assertEqual(body["preview"]["viewport_width"], 1280)
        self.assertEqual(body["preview"]["base_url"], "https://shop.example/catalog?page=2")
        self.assertEqual(body["preview_title"], "Shop")
        self.assertNotIn("file_path", sample)
        self.assertNotIn("set-cookie", response.text.lower())
        self.assertNotIn("secret-cookie", response.text)
        self.assertNotIn(str(self.root), response.text)
        preview = body["preview_html"]
        self.assertNotIn("<script", preview.lower())
        self.assertNotIn("onclick=", preview.lower())
        self.assertIn('href="/p/alpha"', preview)
        self.assertIn('<base href="https://shop.example/catalog?page=2"', preview)

        file_path = self._sample_file(draft["draft_id"], sample["sample_id"])
        self.assertTrue(file_path.is_file())
        self.assertEqual(file_path.read_bytes(), raw)
        self.assertNotIn("tasks", file_path.parts)
        self.assertFalse((self.out_root / "manual_samples").exists())
        fetched = self.client.get(
            f"/api/manual-drafts/{draft['draft_id']}/samples/{sample['sample_id']}"
        )
        self.assertEqual(fetched.status_code, 200, fetched.text)
        fetched_body = fetched.json()
        self.assertEqual(fetched_body["preview_html"], preview)
        self.assertEqual(fetched_body["preview_title"], "Shop")
        self.assertEqual(fetched_body["sample"]["sample_id"], sample["sample_id"])
        draft_detail = self.client.get(f"/api/manual-drafts/{draft['draft_id']}").json()
        self.assertEqual([item["sample_id"] for item in draft_detail["samples"]], [sample["sample_id"]])
        # Sample fetch does not create task or result rows.
        self.assertEqual(self.store.list_tasks(), [])
        self.assertEqual(
            self.store.list_manual_samples(draft["draft_id"])[0]["sample_id"],
            sample["sample_id"],
        )

    def test_sample_preview_inlines_same_site_css_and_caches_preview(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        raw = b"""<!doctype html><html><head><title>Shop</title>
        <link rel="stylesheet" href="/site.css">
        <link rel="stylesheet" href="https://fonts.example/remote.css">
        </head><body><div class="cards"><div class="card">Alpha</div></div></body></html>"""
        css = (
            b'@font-face{font-family:"X";src:url("/x.woff2");}'
            b".cards .card{display:grid;color:red;}"
        )
        calls: list[str] = []

        def fetch(url: str, **kwargs: object) -> FetchResult:
            calls.append(url)
            if url == "https://shop.example/site.css":
                self.assertEqual(kwargs["engine"], "static")
                return FetchResult(
                    status=200,
                    url=url,
                    body=css,
                    meta={"content_type": "text/css"},
                )
            return make_result(url=url, body=raw)

        self.fetch_mock.side_effect = fetch
        body = self._sample(draft_id)
        sample_id = body["sample"]["sample_id"]
        preview = body["preview_html"]
        self.assertIn('<style data-source="https://shop.example/site.css">', preview)
        self.assertIn(".cards .card{display:grid;color:red;}", preview)
        self.assertNotIn("@font-face", preview.lower())
        self.assertNotIn("fonts.example", preview.lower())
        self.assertNotIn("<link", preview.lower())
        self.assertEqual(
            calls, ["https://shop.example/catalog", "https://shop.example/site.css"]
        )
        self.assertTrue(self._sample_file(draft_id, sample_id).is_file())
        self.assertTrue(self._preview_file(draft_id, sample_id).is_file())
        fetched = self.client.get(
            f"/api/manual-drafts/{draft_id}/samples/{sample_id}"
        ).json()
        self.assertEqual(fetched["preview_html"], preview)
        self.assertEqual(fetched["preview_title"], "Shop")

    def test_sample_uses_default_entry_url_document_engine_and_task_proxy(self) -> None:
        self.store.update_workbench_task(
            self.node_id, "2026-12-29T00:00:00Z", proxy="http://127.0.0.1:7890"
        )
        draft = self._draft()
        document = draft["document"]
        document["fetch"]["engine"] = "browser"
        put = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": document, "revision": 1},
        )
        self.assertEqual(put.status_code, 200, put.text)
        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = make_result(engine="browser")
        body = self._sample(draft["draft_id"])
        sample = body["sample"]
        self.assertEqual(sample["requested_url"], "https://shop.example/catalog")
        self.assertEqual(sample["engine"], "browser")
        call_args, call_kwargs = self.fetch_mock.call_args
        self.assertEqual(call_args[0], "https://shop.example/catalog")
        self.assertEqual(call_kwargs["engine"], "browser")
        self.assertEqual(call_kwargs["proxy"], "http://127.0.0.1:7890")
        self.assertEqual(call_kwargs["delay_ms"], 120)
        self.assertIsNone(call_kwargs["out_root"])
        self.assertAlmostEqual(
            call_kwargs["limiter"].metrics()["current_rps"].get("shop.example"),
            2.5,
        )

    def test_redirect_out_of_scope_and_fetch_failures_keep_old_sample_stale(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        first = self._sample(draft_id)["sample"]
        first_id = first["sample_id"]
        self.assertFalse(first["stale"])

        # 1) redirect leaves the task scope
        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = make_result(url="https://evil.example/landing")
        response = self.client.post(f"/api/manual-drafts/{draft_id}/samples", json={})
        self.assertEqual(response.status_code, 422)
        error = response.json()["error"]
        self.assertEqual(error["code"], "SAMPLE_SCOPE_DENIED")
        self.assertEqual(error["details"].get("previous_sample_id"), first_id)
        self.assertEqual(error["details"].get("previous_sample_stale"), True)
        self.assertEqual(error["details"]["previous_sample"]["sample_id"], first_id)
        listed = self.client.get(f"/api/manual-drafts/{draft_id}/samples").json()["items"]
        self.assertTrue(listed[0]["stale"])

        failure_cases = [
            ("transport", RuntimeError("boom-secret"), 502, "SAMPLE_FETCH_FAILED", "fetch_client_error"),
            ("timeout", make_result(status=0, body=b"", error="Timeout: page timed out"), 502, "SAMPLE_FETCH_FAILED", "timeout"),
            ("http_500", make_result(status=500, body=b"<html>oops</html>"), 502, "SAMPLE_FETCH_FAILED", "http_status"),
            (
                "challenge",
                make_result(
                    status=403,
                    body=b"<html><title>Just a moment</title><div class='challenge-platform'></div></html>",
                ),
                409,
                "SAMPLE_BLOCKED",
                "challenge",
            ),
            (
                "login",
                make_result(
                    status=401,
                    body=b"<html><title>Sign in</title><form><input type='password'></form></html>",
                ),
                409,
                "SAMPLE_BLOCKED",
                "login",
            ),
            (
                "content_type",
                make_result(content_type="application/json", body=b'{"a": 1}'),
                415,
                "SAMPLE_UNSUPPORTED_TYPE",
                "unsupported_content_type",
            ),
            (
                "too_large",
                make_result(body=b"x" * (4 * 1024 * 1024 + 1)),
                413,
                "SAMPLE_TOO_LARGE",
                "response_too_large",
            ),
        ]
        for name, effect, status_code, code, reason in failure_cases:
            with self.subTest(name=name):
                self.fetch_mock.side_effect = (
                    effect if isinstance(effect, Exception) else None
                )
                if not isinstance(effect, Exception):
                    self.fetch_mock.return_value = effect
                response = self.client.post(
                    f"/api/manual-drafts/{draft_id}/samples", json={}
                )
                self.assertEqual(response.status_code, status_code, response.text)
                payload = response.json()["error"]
                self.assertEqual(payload["code"], code)
                self.assertEqual(payload["details"].get("reason"), reason)
                self.assertEqual(payload["details"].get("previous_sample_id"), first_id)
                self.assertNotIn("boom-secret", response.text)
        # Existing sample remains readable, marked stale, and no extra sample was stored.
        self.assertEqual(len(self.store.list_manual_samples(draft_id)), 1)
        self.assertTrue(self.store.get_manual_sample(first_id)["stale"])
        fetched = self.client.get(f"/api/manual-drafts/{draft_id}/samples/{first_id}")
        self.assertEqual(fetched.status_code, 200)
        self.assertTrue(fetched.json()["sample"]["stale"])

    def test_pre_fetch_validation_and_engine_errors(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        first = self._sample(draft_id)["sample"]
        self.fetch_mock.reset_mock()
        bad_engine = self.client.post(
            f"/api/manual-drafts/{draft_id}/samples", json={"engine": "stealth"}
        )
        self.assertEqual(bad_engine.status_code, 422)
        self.assertEqual(bad_engine.json()["error"]["code"], "SAMPLE_UNSUPPORTED_ENGINE")
        self.fetch_mock.assert_not_called()
        self.assertFalse(
            self.client.get(f"/api/manual-drafts/{draft_id}/samples").json()["items"][0]["stale"]
        )
        bad_scope = self.client.post(
            f"/api/manual-drafts/{draft_id}/samples",
            json={"url": "https://evil.example/catalog"},
        )
        self.assertEqual(bad_scope.status_code, 422)
        self.assertEqual(bad_scope.json()["error"]["code"], "SAMPLE_SCOPE_DENIED")
        self.assertEqual(
            bad_scope.json()["error"]["details"].get("previous_sample_id"),
            first["sample_id"],
        )
        self.fetch_mock.assert_not_called()
        listed = self.client.get(f"/api/manual-drafts/{draft_id}/samples").json()["items"]
        self.assertTrue(listed[0]["stale"])
        self.assertEqual(len(listed), 1)

    def test_list_and_get_samples_and_delete_draft_cleans_files(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        first = self._sample(draft_id)["sample"]
        second = self._sample(draft_id)["sample"]
        first_file = self._sample_file(draft_id, first["sample_id"])
        second_file = self._sample_file(draft_id, second["sample_id"])
        self.assertTrue(first_file.is_file() and second_file.is_file())
        self.assertTrue(
            self._preview_file(draft_id, first["sample_id"]).is_file()
            and self._preview_file(draft_id, second["sample_id"]).is_file()
        )
        listing = self.client.get(f"/api/manual-drafts/{draft_id}/samples")
        self.assertEqual(listing.status_code, 200)
        items = listing.json()["items"]
        self.assertEqual(
            [item["sample_id"] for item in items],
            [second["sample_id"], first["sample_id"]],
        )
        self.assertNotIn("preview_html", items[0])
        self.assertNotIn("file_path", items[0])
        self.assertTrue(items[1]["stale"])
        self.assertFalse(items[0]["stale"])
        deleted = self.client.delete(f"/api/manual-drafts/{draft_id}")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(first_file.exists())
        self.assertFalse(second_file.exists())
        self.assertFalse(self._preview_file(draft_id, first["sample_id"]).exists())
        self.assertFalse(self._preview_file(draft_id, second["sample_id"]).exists())
        self.assertEqual(self.store.list_manual_samples(draft_id), [])
        self.assertEqual(
            self.client.get(
                f"/api/manual-drafts/{draft_id}/samples/{second['sample_id']}"
            ).status_code,
            404,
        )

    def test_retention_keeps_latest_five_samples_and_deletes_oldest_file(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        ids: list[str] = []
        for _ in range(MAX_SAMPLES_PER_DRAFT + 1):
            body = self._sample(draft_id)
            ids.append(body["sample"]["sample_id"])
        rows = self.store.list_manual_samples(draft_id)
        self.assertEqual(len(rows), MAX_SAMPLES_PER_DRAFT)
        self.assertEqual([row["sample_id"] for row in rows], list(reversed(ids[1:])))
        self.assertFalse(self._sample_file(draft_id, ids[0]).exists())
        self.assertFalse(self._preview_file(draft_id, ids[0]).exists())
        for sample_id in ids[1:]:
            self.assertTrue(self._sample_file(draft_id, sample_id).is_file())
        self.assertTrue(all(row["stale"] for row in rows[1:]))
        self.assertFalse(rows[0]["stale"])

    def test_selector_check_row_field_xpath_and_attr(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        created = self._sample(draft_id)["sample"]
        sample_id = created["sample_id"]

        def check(**payload: object) -> dict:
            response = self.client.post(
                f"/api/manual-drafts/{draft_id}/selector-check",
                json={"sample_id": sample_id, **payload},
            )
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        rows = check(scope="row", selector="ul.products > li.card")
        self.assertTrue(rows["valid"])
        self.assertEqual(rows["row_count"], 3)
        self.assertEqual(rows["matched"], 3)
        self.assertEqual(rows["match_count"], 3)
        self.assertEqual(rows["matched_rows"], 3)
        self.assertEqual(len(rows["rows"]), 3)
        self.assertTrue(rows["rows"][0]["value"].startswith("Alpha"))
        self.assertEqual(rows["sample_id"], sample_id)
        self.assertFalse(rows["sample_stale"])

        row_invalid = self.client.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={"sample_id": sample_id, "scope": "row", "selector": "li["},
        )
        self.assertEqual(row_invalid.status_code, 422)
        self.assertEqual(row_invalid.json()["error"]["code"], "VALIDATION_ERROR")
        issues = row_invalid.json()["error"]["details"]["issues"]
        self.assertIn("INVALID_SELECTOR", {i["code"] for i in issues})

        row_none = check(scope="row", selector=".does-not-exist")
        self.assertTrue(row_none["valid"])
        self.assertEqual(row_none["matched"], 0)
        self.assertIn("NO_ROWS", {i["code"] for i in row_none["issues"]})

        names = check(
            scope="field",
            selector=".name",
            row_selector="ul.products > li.card",
        )
        self.assertTrue(names["valid"])
        self.assertEqual(names["row_count"], 3)
        self.assertEqual(names["matched_rows"], 3)
        self.assertEqual([r["value"] for r in names["rows"]], ["Alpha", "Beta", "Gamma"])

        prices = check(
            scope="field",
            selector=".price",
            row_selector="ul.products > li.card",
        )
        self.assertEqual(prices["matched_rows"], 2)
        self.assertEqual(prices["match_count"], 2)
        self.assertEqual(
            [r["status"] for r in prices["rows"]], ["ok", "ok", "missing"]
        )

        tags = check(
            scope="field",
            selector=".tag",
            row_selector="ul.products > li.card",
        )
        self.assertEqual(tags["matched_rows"], 1)
        self.assertEqual(tags["match_count"], 2)
        self.assertEqual(tags["rows"][0]["matches"], 2)

        links = check(
            scope="field",
            selector="a",
            attr="href",
            row_selector="ul.products > li.card",
        )
        self.assertEqual(links["rows"][0]["value"], "https://shop.example/p/alpha")

        xpath = check(
            scope="field",
            selector_type="xpath",
            selector=".//h2",
            row_selector="ul.products > li.card",
        )
        self.assertTrue(xpath["valid"])
        self.assertEqual([r["value"] for r in xpath["rows"]], ["Alpha", "Beta", "Gamma"])

        missing_row_selector = self.client.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={"sample_id": sample_id, "scope": "field", "selector": ".name"},
        )
        self.assertEqual(missing_row_selector.status_code, 422)
        issue_paths = {
            i["path"]
            for i in missing_row_selector.json()["error"]["details"]["issues"]
        }
        self.assertIn("row_selector", issue_paths)

        invalid_row = self.client.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={
                "sample_id": sample_id,
                "scope": "field",
                "selector": ".name",
                "row_selector": "ul.products >",
            },
        )
        self.assertEqual(invalid_row.status_code, 422)
        self.assertEqual(invalid_row.json()["error"]["code"], "VALIDATION_ERROR")
        # Selector checks never create tasks, run results or extra samples.
        self.assertEqual(self.store.list_tasks(), [])
        self.assertEqual(len(self.store.list_manual_samples(draft_id)), 1)

    def test_selector_check_issues_truncation_and_no_mutation(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        rows = (
            '<li class="card"><span class="name">First</span>'
            '<span class="blank">   </span></li>'
        ) + "".join(
            f'<li class="card"><span class="name">Item {index}</span>'
            f'<span class="price">{index}</span></li>'
            for index in range(12)
        )
        raw = (
            f"<html><body><ul>{rows}</ul></body></html>"
        ).encode()
        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = make_result(body=raw)
        created = self._sample(draft_id)["sample"]
        sample_id = created["sample_id"]

        def post(payload: dict, expected: int = 200) -> dict:
            response = self.client.post(
                f"/api/manual-drafts/{draft_id}/selector-check",
                json={"sample_id": sample_id, **payload},
            )
            self.assertEqual(response.status_code, expected, response.text)
            return response.json()

        row_result = post({"scope": "row", "selector": "li.card"})
        self.assertEqual(row_result["matched"], 13)
        self.assertEqual(row_result["row_count"], 13)
        self.assertEqual(len(row_result["rows"]), 10)
        self.assertTrue(row_result["rows_truncated"])

        field_result = post(
            {
                "scope": "field",
                "selector": ".name",
                "row_selector": "li.card",
            }
        )
        self.assertEqual(field_result["row_count"], 13)
        self.assertEqual(field_result["matched_rows"], 13)
        self.assertEqual(field_result["matched"], 13)
        self.assertEqual(len(field_result["rows"]), 10)
        self.assertTrue(field_result["rows_truncated"])

        attr_missing = post(
            {
                "scope": "field",
                "selector": ".name",
                "attr": "data-missing",
                "row_selector": "li.card",
            }
        )
        self.assertIn("ATTRIBUTE_MISSING", attr_missing["rows"][0]["issue_codes"])
        self.assertIn("ATTRIBUTE_MISSING", {i["code"] for i in attr_missing["issues"]})

        empty_value = post(
            {
                "scope": "field",
                "selector": ".blank",
                "row_selector": "li.card",
            }
        )
        self.assertIn("EMPTY_VALUE", {i["code"] for i in empty_value["issues"]})
        self.assertEqual(empty_value["rows"][0]["status"], "empty")

        invalid_xpath = post(
            {
                "scope": "field",
                "selector": {"xpath": "//span"},
                "row_selector": "li.card",
            },
            422,
        )
        self.assertEqual(invalid_xpath["error"]["code"], "VALIDATION_ERROR")
        invalid_attr = post(
            {"scope": "row", "selector": "li.card", "attr": "bad attr"},
            422,
        )
        self.assertIn(
            "INVALID_SELECTOR",
            {i["code"] for i in invalid_attr["error"]["details"]["issues"]},
        )
        self.assertEqual(self.store.get_manual_draft(draft_id)["revision"], 1)
        self.assertEqual(len(self.store.list_manual_samples(draft_id)), 1)
        self.assertEqual(self.store.list_tasks(), [])

    def test_sample_stale_when_task_target_changes(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        created = self._sample(draft_id)["sample"]
        self.assertFalse(
            self.client.get(f"/api/manual-drafts/{draft_id}").json()["samples"][0]["stale"]
        )
        self.store.update_workbench_task(
            self.node_id, utc_now(), proxy="http://127.0.0.1:7891"
        )
        samples = self.client.get(f"/api/manual-drafts/{draft_id}").json()["samples"]
        self.assertTrue(samples[0]["stale"])
        checked = self.client.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={
                "sample_id": created["sample_id"],
                "scope": "row",
                "selector": "li.card",
            },
        )
        self.assertEqual(checked.status_code, 200, checked.text)
        self.assertTrue(checked.json()["sample_stale"])

    def test_legacy_delete_cleans_sample_files(self) -> None:
        legacy_document = legacy_empty_document(
            preset="custom", rule_id="manual-legacy"
        )
        self.store.create_manual_draft(
            draft_id="md-legacy",
            node_id=self.node_id,
            rule_id="manual-legacy",
            base_version="2026.12.20-2",
            document=legacy_document,
        )
        sample_id = "ms-legacy"
        relative = f"md-legacy/{sample_id}.html"
        sample_file = self.root / "manual_samples" / relative
        sample_file.parent.mkdir(parents=True, exist_ok=True)
        sample_file.write_bytes(SAMPLE_HTML)
        self.store.create_manual_sample(
            sample_id=sample_id,
            draft_id="md-legacy",
            node_id=self.node_id,
            requested_url="https://shop.example/catalog",
            final_url="https://shop.example/catalog",
            status=200,
            engine="static",
            content_type="text/html",
            byte_size=len(SAMPLE_HTML),
            sha256=hashlib.sha256(SAMPLE_HTML).hexdigest(),
            file_path=relative,
            target_fingerprint="legacy",
            fetched_at=utc_now(),
        )
        deleted = self.client.delete("/api/manual-drafts/md-legacy")
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(sample_file.exists())
        self.assertEqual(self.store.list_manual_samples("md-legacy"), [])

    def test_sample_missing_file_is_expired_and_other_draft_is_not_found(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        created = self._sample(draft_id)["sample"]
        sample_id = created["sample_id"]
        self._sample_file(draft_id, sample_id).unlink()
        missing = self.client.get(
            f"/api/manual-drafts/{draft_id}/samples/{sample_id}"
        )
        self.assertEqual(missing.status_code, 410)
        self.assertEqual(missing.json()["error"]["code"], "SAMPLE_EXPIRED")
        checked = self.client.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={
                "sample_id": sample_id,
                "scope": "row",
                "selector": "li.card",
            },
        )
        self.assertEqual(checked.status_code, 410)
        self.assertEqual(checked.json()["error"]["code"], "SAMPLE_EXPIRED")

        other_draft = self._draft()
        wrong = self.client.post(
            f"/api/manual-drafts/{other_draft['draft_id']}/selector-check",
            json={
                "sample_id": sample_id,
                "scope": "row",
                "selector": "li.card",
            },
        )
        self.assertEqual(wrong.status_code, 404)
        unknown = self.client.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={"sample_id": "ms-missing", "scope": "row", "selector": "li"},
        )
        self.assertEqual(unknown.status_code, 404)
        wrong_get = self.client.get(
            f"/api/manual-drafts/{other_draft['draft_id']}/samples/{sample_id}"
        )
        self.assertEqual(wrong_get.status_code, 404)

    def test_legacy_draft_cannot_create_samples_or_selector_check(self) -> None:
        self.store.create_manual_draft(
            draft_id="md-legacy",
            node_id=self.node_id,
            rule_id="manual-legacy",
            base_version="2026.12.20-2",
            document=legacy_empty_document(preset="custom", rule_id="manual-legacy"),
        )
        response = self.client.post("/api/manual-drafts/md-legacy/samples", json={})
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["error"]["code"], "LEGACY_DRAFT_READ_ONLY")
        self.fetch_mock.assert_not_called()

    def test_disabled_and_read_only_access_rules(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        created = self._sample(draft_id)["sample"]
        read_only = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir, read_only=True),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(read_only.close)
        listed = read_only.get(f"/api/manual-drafts/{draft_id}/samples")
        self.assertEqual(listed.status_code, 200)
        got = read_only.get(
            f"/api/manual-drafts/{draft_id}/samples/{created['sample_id']}"
        )
        self.assertEqual(got.status_code, 200)
        checked = read_only.post(
            f"/api/manual-drafts/{draft_id}/selector-check",
            json={
                "sample_id": created["sample_id"],
                "scope": "row",
                "selector": "ul.products > li.card",
            },
        )
        self.assertEqual(checked.status_code, 200, checked.text)
        blocked_create = read_only.post(
            f"/api/manual-drafts/{draft_id}/samples", json={}
        )
        self.assertEqual(blocked_create.status_code, 403)
        self.assertEqual(blocked_create.json()["error"]["code"], "READ_ONLY")

        self.client.put(
            "/api/system/manual-settings", json={"manual_collector_enabled": False}
        )
        for method, path, payload in (
            ("get", f"/api/manual-drafts/{draft_id}/samples", None),
            ("post", f"/api/manual-drafts/{draft_id}/samples", {}),
            (
                "get",
                f"/api/manual-drafts/{draft_id}/samples/{created['sample_id']}",
                None,
            ),
            (
                "post",
                f"/api/manual-drafts/{draft_id}/selector-check",
                {
                    "sample_id": created["sample_id"],
                    "scope": "row",
                    "selector": "li",
                },
            ),
        ):
            if method == "post":
                response = self.client.post(path, json=payload)
            else:
                response = self.client.get(path)
            self.assertEqual(response.status_code, 404, f"{method} {path}")
            self.assertEqual(response.json()["error"]["code"], "MANUAL_DISABLED")

    def test_sample_concurrency_limit_returns_busy(self) -> None:
        service = ManualDraftService(
            self.store,
            self.rules_dir,
            max_concurrent_samples=1,
        )
        draft = service.create_draft(self.node_id)
        acquired = service._sample_slots.acquire(blocking=False)
        self.assertTrue(acquired)
        try:
            with self.assertRaises(SampleError) as caught:
                service.create_sample(draft["draft_id"])
        finally:
            service._sample_slots.release()
        self.assertEqual(caught.exception.code, "SAMPLE_BUSY")
        self.assertEqual(caught.exception.status_code, 429)
        self.fetch_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
