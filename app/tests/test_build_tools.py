import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import ClassVar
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
