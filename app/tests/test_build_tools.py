import contextlib
import gzip
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

from ecom_crawler.build_tools import (
    _image_selector_from_checks,
    _split_check_selector,
    build_parser,
    image_file_name,
    main,
    parse_viewport,
    read_title,
    redact_text,
    safe_output_name,
    suffix_for_content_type,
)


class BuildToolParserTests(unittest.TestCase):
    def test_fetch_accepts_browser_engine_options(self) -> None:
        args = build_parser().parse_args(
            [
                "fetch",
                "--url",
                "https://example.test/product",
                "--out",
                "samples/product.html",
                "--engine",
                "browser",
                "--wait-selector",
                "h1",
                "--locale",
                "es-ES",
                "--timeout-ms",
                "12345",
            ]
        )
        self.assertEqual(args.engine, "browser")
        self.assertEqual(args.wait_selector, "h1")
        self.assertEqual(args.locale, "es-ES")
        self.assertEqual(args.timeout_ms, 12345)

    def test_sitemap_accepts_browser_engine(self) -> None:
        args = build_parser().parse_args(
            [
                "sitemap",
                "--url",
                "https://example.test/sitemap.xml",
                "--engine",
                "browser",
            ]
        )
        self.assertEqual(args.engine, "browser")

    def test_capture_has_bounded_image_timeout(self) -> None:
        args = build_parser().parse_args(
            [
                "capture",
                "--url",
                "https://example.test/product",
                "--image-timeout-ms",
                "15000",
            ]
        )
        self.assertEqual(args.image_timeout_ms, 15000)


class FakeResponse:
    status_code = 200
    url = "https://example.test/product"
    headers: ClassVar[dict[str, str]] = {
        "content-type": "text/html; charset=utf-8"
    }
    content = b"<html><head><title>Demo &amp; Co</title></head></html>"
    encoding = "utf-8"


class FakeSession:
    def get(self, *args, **kwargs):
        return FakeResponse()


class FakeRequests(types.SimpleNamespace):
    RequestException = RuntimeError
    Session = FakeSession


class FakeSitemapResponse:
    def __init__(
        self,
        content: bytes,
        *,
        status_code: int = 200,
        headers: dict[str, str] | None = None,
        url: str = "https://example.test/sitemap.xml",
    ) -> None:
        self.content = content
        self.status_code = status_code
        self.headers = headers or {"content-type": "application/xml"}
        self.url = url
        self.encoding = "utf-8"


class FakeSitemapSession:
    def __init__(self, response: FakeSitemapResponse) -> None:
        self.response = response
        self.calls: list[dict[str, object]] = []

    def get(self, *args, **kwargs):
        self.calls.append({"args": args, "kwargs": kwargs})
        return self.response


class FakeSitemapRequests(types.SimpleNamespace):
    RequestException = RuntimeError

    def __init__(self, response: FakeSitemapResponse) -> None:
        self.Session = lambda: FakeSitemapSession(response)


class FakePageResponse:
    def __init__(
        self,
        body: bytes,
        *,
        status: int = 200,
        url: str = "https://example.test/",
        headers: dict[str, str] | None = None,
    ) -> None:
        self.body = body
        self.status = status
        self.url = url
        self.headers = headers or {"content-type": "text/html"}


class FakeApiResponse:
    def __init__(
        self,
        body: bytes,
        *,
        status: int = 200,
        url: str = "https://example.test/sitemap.xml",
        headers: dict[str, str] | None = None,
    ) -> None:
        self._body = body
        self.status = status
        self.url = url
        self.headers = headers or {"content-type": "application/xml"}

    def body(self) -> bytes:
        return self._body


class FakeContextRequest:
    def __init__(
        self,
        response: FakeApiResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, object]] = []

    def get(self, url: str, **kwargs):
        self.calls.append({"url": url, **kwargs})
        if self.error is not None:
            raise self.error
        return self.response


def stealth_modules(session_class: type) -> dict[str, types.ModuleType]:
    scrapling = types.ModuleType("scrapling")
    fetchers = types.ModuleType("scrapling.fetchers")
    fetchers.StealthySession = session_class
    scrapling.fetchers = fetchers
    return {"scrapling": scrapling, "scrapling.fetchers": fetchers}


class FakeNode:
    def __init__(self, text="Product", attributes=None):
        self.text = text
        self.attributes = attributes or {}

    def get_text(self, *args, **kwargs):
        return self.text

    def get(self, key):
        return self.attributes.get(key)


class FakeSoup:
    def __init__(self, data, parser):
        self.data = data
        self.parser = parser

    def select(self, selector):
        if selector == "missing":
            return []
        return [FakeNode(), FakeNode("Second")]


class FakeBs4(types.SimpleNamespace):
    BeautifulSoup = FakeSoup


class BuildToolsTest(unittest.TestCase):
    def test_viewport_and_safe_output_names(self) -> None:
        self.assertEqual(parse_viewport("1704x903"), (1704, 903))
        for value in ("1704", "1704x", "x903", "100x100", "20000x900"):
            with self.assertRaises(ValueError):
                parse_viewport(value)

        self.assertEqual(safe_output_name("product-viewport.png"), "product-viewport.png")
        for value in ("../escape.png", "nested/escape.png", r"nested\escape.png", "..", ""):
            with self.assertRaises(ValueError):
                safe_output_name(value)

    def test_image_names_and_content_types(self) -> None:
        self.assertEqual(suffix_for_content_type("image/jpeg; charset=binary"), ".jpg")
        self.assertEqual(suffix_for_content_type("image/png"), ".png")
        self.assertEqual(suffix_for_content_type(None, "https://x.test/a.webp"), ".webp")
        with self.assertRaises(ValueError):
            suffix_for_content_type("text/html")
        self.assertEqual(image_file_name("product-image", ".jpg"), "product-image.jpg")
        self.assertEqual(image_file_name("product-image.png", ".jpg"), "product-image.jpg")

    def test_selects_product_image_wait_target(self) -> None:
        self.assertEqual(
            _image_selector_from_checks(["name=h1", "image=img.pro_gallery_item"]),
            "img.pro_gallery_item",
        )
        self.assertIsNone(_image_selector_from_checks(["name=h1", "price=.price"]))
        self.assertEqual(
            _split_check_selector("div.current-price span[itemprop='price']"),
            (
                "div.current-price span[itemprop='price']",
                "div.current-price span[itemprop='price']",
            ),
        )
        self.assertEqual(
            _split_check_selector("image=img.pro_gallery_item"),
            ("image", "img.pro_gallery_item"),
        )

    def test_title_redaction_and_parser(self) -> None:
        self.assertEqual(
            read_title(b"<html><title> Demo &amp; Co </title></html>"),
            "Demo & Co",
        )
        self.assertEqual(
            redact_text("Cookie=secret; Authorization=Bearer"),
            "Cookie=[redacted]; Authorization=[redacted]",
        )
        parser = build_parser()
        args = parser.parse_args(
            [
                "fetch",
                "--url",
                "https://example.test/",
                "--out",
                "samples/a.html",
            ]
        )
        self.assertEqual(args.command, "fetch")

    def test_fetch_saves_bytes_and_prints_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "samples" / "page.html"
            stdout = io.StringIO()
            with (
                patch.dict(sys.modules, {"requests": FakeRequests()}),
                contextlib.redirect_stdout(stdout),
            ):
                code = main(
                    [
                        "fetch",
                        "--url",
                        FakeResponse.url,
                        "--out",
                        str(out),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(out.read_bytes(), FakeResponse.content)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["status"], 200)
            self.assertEqual(payload["title"], "Demo & Co")
            self.assertEqual(len(payload["sha256"]), 64)

    def test_sitemap_gzip_urlset_filters_full_urls(self) -> None:
        xml = (
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://example.test/de/p1</loc></url>"
            b"<url><loc>https://example.test/fr/p2</loc></url>"
            b"<url><loc>https://example.test/product?lang=de</loc></url>"
            b"</urlset>"
        )
        response = FakeSitemapResponse(
            gzip.compress(xml),
            headers={"content-type": "application/gzip", "content-encoding": "gzip"},
            url="https://example.test/sitemap.xml.gz",
        )
        stdout = io.StringIO()
        with (
            patch.dict(sys.modules, {"requests": FakeSitemapRequests(response)}),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(
                [
                    "sitemap",
                    "--url",
                    "https://example.test/sitemap.xml.gz",
                    "--pattern",
                    "/de/",
                    "--pattern",
                    r"[?&]lang=de(?:&|$)",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["compressed"])
        self.assertEqual(payload["compression"], "gzip")
        self.assertEqual(payload["sitemap_type"], "urlset")
        self.assertEqual(payload["locations"], 3)
        self.assertEqual(payload["matches"], 2)
        self.assertEqual(payload["language_prefixes"], {"de": 1, "fr": 1})
        self.assertEqual(len(payload["pattern_counts"]), 2)

    def test_sitemap_index_and_structured_failures(self) -> None:
        index_xml = (
            b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<sitemap><loc>https://example.test/sitemap-de.xml</loc></sitemap>"
            b"<sitemap><loc>https://example.test/sitemap-fr.xml</loc></sitemap>"
            b"</sitemapindex>"
        )
        cases = [
            (FakeSitemapResponse(index_xml), {}, 0, None),
            (
                FakeSitemapResponse(b"\x1f\x8bnot-gzip"),
                {},
                1,
                "gzip_error",
            ),
            (
                FakeSitemapResponse(b"<html><title>Challenge</title></html>"),
                {},
                1,
                "not_xml",
            ),
            (
                FakeSitemapResponse(gzip.compress(b"x" * 64)),
                {"--max-xml-bytes": "32"},
                1,
                "too_large",
            ),
            (
                FakeSitemapResponse(b"x" * 64),
                {"--max-bytes": "32"},
                2,
                "too_large",
            ),
        ]
        for response, extra, expected_code, expected_reason in cases:
            with self.subTest(reason=expected_reason or "index"):
                argv = ["sitemap", "--url", "https://example.test/sitemap.xml"]
                for key, value in extra.items():
                    argv.extend([key, value])
                stdout = io.StringIO()
                with (
                    patch.dict(sys.modules, {"requests": FakeSitemapRequests(response)}),
                    contextlib.redirect_stdout(stdout),
                ):
                    code = main(argv)
                payload = json.loads(stdout.getvalue())
                self.assertEqual(code, expected_code)
                if expected_reason is None:
                    self.assertTrue(payload["ok"])
                    self.assertEqual(payload["sitemap_type"], "index")
                    self.assertEqual(payload["children"], 2)
                else:
                    self.assertFalse(payload["ok"])
                    self.assertEqual(payload["reason"], expected_reason)

    def test_sitemap_parser_accepts_pattern_and_limit(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "sitemap",
                "--url",
                "https://example.test/sitemap.xml",
                "--pattern",
                "/de/",
                "--limit",
                "3",
            ]
        )
        self.assertEqual(args.command, "sitemap")
        self.assertEqual(args.patterns, ["/de/"])
        self.assertEqual(args.limit, 3)

    def test_sitemap_stealth_warms_then_uses_context(self) -> None:
        url = "https://example.test/sitemap.xml.gz"
        xml = (
            b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<url><loc>https://example.test/de/p1</loc></url>"
            b"</urlset>"
        )
        gz_body = gzip.compress(xml)

        class Session:
            def __init__(self, **kwargs: Any) -> None:
                self.kwargs = kwargs
                self.page_calls: list[str] = []
                self.context = types.SimpleNamespace(
                    request=FakeContextRequest(
                        FakeApiResponse(
                            gz_body,
                            url=url,
                            headers={"content-type": "application/gzip"},
                        )
                    )
                )
                self.closed = False

            def start(self) -> None:
                pass

            def close(self) -> None:
                self.closed = True

            def fetch(self, target: str, **kwargs: Any) -> FakePageResponse:
                self.page_calls.append(target)
                return FakePageResponse(
                    b"<html><title>Home</title></html>",
                    url=target,
                )

        stdout = io.StringIO()
        with (
            patch.dict(sys.modules, stealth_modules(Session)),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(
                [
                    "sitemap",
                    "--url",
                    url,
                    "--engine",
                    "stealth",
                    "--warm-url",
                    "https://example.test/",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["engine"], "stealth")
        self.assertEqual(payload["warm_status"], 200)
        self.assertTrue(payload["compressed"])
        self.assertEqual(payload["sitemap_type"], "urlset")
        self.assertEqual(payload["locations"], 1)
        self.assertEqual(payload["profile_dir"], "stealth-profile")
        self.assertEqual(payload["warm_url"], "https://example.test/")

    def test_sitemap_stealth_challenge_and_header_gate(self) -> None:
        class Session:
            def __init__(self, **kwargs: Any) -> None:
                self.page_calls: list[str] = []
                self.context = types.SimpleNamespace(request=FakeContextRequest())

            def start(self) -> None:
                pass

            def close(self) -> None:
                pass

            def fetch(self, target: str, **kwargs: Any) -> FakePageResponse:
                self.page_calls.append(target)
                return FakePageResponse(
                    b"<html><title>Just a moment...</title></html>",
                    url=target,
                )

        stdout = io.StringIO()
        with (
            patch.dict(sys.modules, stealth_modules(Session)),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(
                [
                    "sitemap",
                    "--url",
                    "https://example.test/sitemap.xml",
                    "--engine",
                    "stealth",
                    "--warm-url",
                    "https://example.test/",
                ]
            )
        self.assertEqual(code, 1)
        payload = json.loads(stdout.getvalue())
        self.assertFalse(payload["ok"])
        self.assertEqual(payload["reason"], "challenge_unresolved")
        self.assertEqual(payload["engine"], "stealth")

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(
                [
                    "sitemap",
                    "--url",
                    "https://example.test/sitemap.xml",
                    "--engine",
                    "stealth",
                    "--header",
                    "Cookie: secret",
                ]
            )
        self.assertEqual(code, 2)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["reason"], "unsupported_option")

        stdout = io.StringIO()
        with (
            patch.dict(sys.modules, {"scrapling.fetchers": None}),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(
                [
                    "sitemap",
                    "--url",
                    "https://example.test/sitemap.xml",
                    "--engine",
                    "stealth",
                ]
            )
        self.assertEqual(code, 2)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["reason"], "stealth_unavailable")

    def test_sitemap_stealth_falls_back_to_page_for_non_gzip(self) -> None:
        url = "https://example.test/sitemap.xml"
        xml = (
            b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            b"<sitemap><loc>https://example.test/child.xml</loc></sitemap>"
            b"</sitemapindex>"
        )

        class Session:
            def __init__(self, **kwargs: Any) -> None:
                self.page_calls: list[str] = []
                self.context = types.SimpleNamespace(
                    request=FakeContextRequest(error=RuntimeError("context failed"))
                )

            def start(self) -> None:
                pass

            def close(self) -> None:
                pass

            def fetch(self, target: str, **kwargs: Any) -> FakePageResponse:
                self.page_calls.append(target)
                if target == "https://example.test/":
                    return FakePageResponse(
                        b"<html><title>Home</title></html>",
                        url=target,
                    )
                return FakePageResponse(
                    xml,
                    url=target,
                    headers={"content-type": "application/xml"},
                )

        stdout = io.StringIO()
        with (
            patch.dict(sys.modules, stealth_modules(Session)),
            contextlib.redirect_stdout(stdout),
        ):
            code = main(
                [
                    "sitemap",
                    "--url",
                    url,
                    "--engine",
                    "stealth",
                    "--warm-url",
                    "https://example.test/",
                ]
            )
        self.assertEqual(code, 0)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["sitemap_type"], "index")
        self.assertEqual(payload["children"], 1)

    def test_inspect_counts_matches_and_missing_selector(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "page.html"
            html_path.write_text("<html></html>", encoding="utf-8")
            stdout = io.StringIO()
            with (
                patch.dict(sys.modules, {"bs4": FakeBs4()}),
                contextlib.redirect_stdout(stdout),
            ):
                code = main(
                    [
                        "inspect",
                        "--html",
                        str(html_path),
                        "--selector",
                        "h1.product_name",
                        "--selector",
                        "missing",
                    ]
                )
            self.assertEqual(code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["results"][0]["count"], 2)
            self.assertEqual(payload["results"][1]["count"], 0)

    def test_attributes_inventory_finds_option_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            html_path = Path(tmp) / "page.html"
            html_path.write_text(
                """
                <html><body>
                <div role="radiogroup" aria-label="Talla">
                  <div role="radio" aria-label="XS-S"></div>
                  <div role="radio" aria-label="S-M"></div>
                </div>
                </body></html>
                """,
                encoding="utf-8",
            )
            stdout = io.StringIO()
            with contextlib.redirect_stdout(stdout):
                code = main(["attributes", "--html", str(html_path)])
            self.assertEqual(code, 0)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["groups"][0]["label"], "Talla")
            self.assertEqual(payload["groups"][0]["values"], ["XS-S", "S-M"])

    def test_capture_rejects_invalid_output_name_before_browser(self) -> None:
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = main(
                [
                    "capture",
                    "--url",
                    "https://example.test/product",
                    "--screenshot-name",
                    "../escape.png",
                ]
            )
        self.assertEqual(code, 2)
        payload = json.loads(stdout.getvalue())
        self.assertFalse(payload["ok"])
        self.assertIn("simple name", payload["error"])


if __name__ == "__main__":
    unittest.main()
