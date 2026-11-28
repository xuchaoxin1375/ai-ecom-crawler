from __future__ import annotations

import unittest

from ecom_crawler.executor.extract import HtmlPage, extract_field, extract_product
from ecom_crawler.executor.normalize import first_srcset_url

PLAN = {
    "site": {"name": "Fixture", "locale": "en-GB", "currency": "GBP"},
}


def _page(head: str, body: str) -> HtmlPage:
    return HtmlPage(
        f"<html><head>{head}</head><body>{body}</body></html>",
        "https://example.test/shop/p/1.html",
    )


def _image_plan(fallbacks: list[dict]) -> dict:
    return {
        **PLAN,
        "extract": {"fields": {"primary_image_url": {"fallbacks": fallbacks}}},
    }


def _image_hit(page: HtmlPage, fallback: dict):
    return extract_field(
        page,
        "primary_image_url",
        {"fallbacks": [fallback]},
        _image_plan([fallback]),
    )


class BaseHrefTests(unittest.TestCase):
    def test_absolute_base_changes_media_host(self) -> None:
        page = _page(
            '<base href="https://cdn.example.test/assets/">',
            '<img src="p/a.jpg">',
        )
        self.assertEqual(page.base_url, "https://cdn.example.test/assets/")
        hit = _image_hit(page, {"type": "css_attr", "selector": "img", "attr": "src"})
        assert hit is not None
        self.assertEqual(hit.value, "https://cdn.example.test/assets/p/a.jpg")

    def test_root_relative_base_changes_resolution_directory(self) -> None:
        page = _page('<base href="/">', '<img src="media/a.jpg">')
        hit = _image_hit(page, {"type": "css_attr", "selector": "img", "attr": "src"})
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/a.jpg")

    def test_protocol_relative_base_keeps_page_scheme(self) -> None:
        page = _page('<base href="//cdn.example.test/assets/">', "")
        self.assertEqual(page.base_url, "https://cdn.example.test/assets/")

    def test_non_http_base_is_ignored(self) -> None:
        page = _page('<base href="javascript:alert(1)">', '<img src="a.jpg">')
        self.assertEqual(page.base_url, page.url)

    def test_first_base_wins(self) -> None:
        page = _page(
            '<base href="https://cdn.example.test/one/">'
            '<base href="https://cdn.example.test/two/">',
            "",
        )
        self.assertEqual(page.base_url, "https://cdn.example.test/one/")

    def test_json_ld_relative_image_uses_base(self) -> None:
        page = _page(
            '<base href="https://cdn.example.test/assets/">',
            '<script type="application/ld+json">'
            '{"@context":"https://schema.org","@type":"Product",'
            '"name":"Example","image":"img/a.jpg"}</script>',
        )
        product = extract_product(
            page,
            _image_plan([{"type": "json_ld", "path": "image"}]),
        )
        self.assertEqual(
            product.values["primary_image_url"],
            "https://cdn.example.test/assets/img/a.jpg",
        )


class SrcsetParsingTests(unittest.TestCase):
    def test_first_srcset_url_ignores_descriptors(self) -> None:
        self.assertEqual(
            first_srcset_url(" /media/a.jpg 1x, /media/b.jpg 2x "),
            "/media/a.jpg",
        )
        self.assertEqual(first_srcset_url(""), "")

    def test_plain_srcset_rule_uses_first_url(self) -> None:
        page = _page("", '<img srcset="/media/a.jpg 1x, /media/b.jpg 2x">')
        hit = _image_hit(
            page,
            {"type": "css_attr", "selector": "img", "attr": "srcset"},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/a.jpg")

    def test_plain_data_srcset_rule_uses_first_url(self) -> None:
        page = _page("", '<img data-srcset="/media/a.jpg 300w, /media/b.jpg 1200w">')
        hit = _image_hit(
            page,
            {"type": "css_attr", "selector": "img", "attr": "data-srcset"},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/a.jpg")


if __name__ == "__main__":
    unittest.main()
