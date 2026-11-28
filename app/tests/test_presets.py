from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from ecom_crawler.executor.errors import PlanError
from ecom_crawler.executor.extract import HtmlPage, extract_field
from ecom_crawler.executor.presets import (
    FALLBACK_PRESETS,
    PRODUCT_IMAGE_FALLBACKS,
    expand_fallback,
)
from ecom_crawler.runtime.rule import RuleError, load_rule
from tests.test_transforms import RULE_TEMPLATE


def _page(body: str) -> HtmlPage:
    return HtmlPage(f"<html><body>{body}</body></html>", "https://example.test/p")


class PresetExpansionTests(unittest.TestCase):
    def test_product_image_preset_expands_to_ordered_candidates(self) -> None:
        candidates = expand_fallback({"preset": "product_image"})
        self.assertEqual(len(candidates), len(PRODUCT_IMAGE_FALLBACKS))
        self.assertEqual(
            candidates[0]["label"], "preset_image_json_ld"
        )
        self.assertEqual(candidates[-1]["type"], "css_attr")

    def test_unknown_preset_and_extra_keys_are_rejected(self) -> None:
        with self.assertRaises(PlanError):
            expand_fallback({"preset": "missing"})
        with self.assertRaises(PlanError):
            expand_fallback({"preset": "product_image", "selector": "img"})

    def test_shared_transforms_are_appended_to_every_candidate(self) -> None:
        candidates = expand_fallback(
            {
                "preset": "product_image",
                "transforms": [{"op": "trim"}],
            }
        )
        for candidate in candidates:
            self.assertEqual(candidate["transforms"][-1], {"op": "trim"})


class PresetExtractionTests(unittest.TestCase):
    def test_og_image_is_used_before_dom_gallery(self) -> None:
        hit = extract_field(
            _page(
                '<meta property="og:image" content="/media/main.jpg">'
                '<div class="product-gallery"><img src="/media/gallery.jpg"></div>'
            ),
            "primary_image_url",
            {"fallbacks": [{"preset": "product_image"}]},
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/main.jpg")
        self.assertEqual(hit.source, "preset_image_og_image")

    def test_logo_meta_is_rejected_and_lazy_product_image_wins(self) -> None:
        hit = extract_field(
            _page(
                '<meta property="og:image" content="/assets/logo.svg">'
                '<img data-src="/media/product-main.jpg">'
            ),
            "primary_image_url",
            {"fallbacks": [{"preset": "product_image"}]},
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/product-main.jpg")
        self.assertEqual(hit.source, "preset_image_data_src")

    def test_srcset_uses_the_first_url(self) -> None:
        hit = extract_field(
            _page(
                '<picture><source srcset="/media/a.jpg 1x, /media/b.jpg 2x"></picture>'
            ),
            "primary_image_url",
            {"fallbacks": [{"preset": "product_image"}]},
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/a.jpg")
        self.assertEqual(hit.source, "preset_image_srcset")

    def test_img_srcset_is_used_when_gallery_has_no_src(self) -> None:
        hit = extract_field(
            _page(
                '<div class="product-gallery">'
                '<img srcset="/media/a.jpg 1x, /media/b.jpg 2x"></div>'
            ),
            "primary_image_url",
            {"fallbacks": [{"preset": "product_image"}]},
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/a.jpg")
        self.assertEqual(hit.source, "preset_image_img_srcset")

    def test_lazy_data_srcset_wins_over_gallery_src(self) -> None:
        hit = extract_field(
            _page(
                '<picture><source data-srcset="/media/big.jpg 1200w"></picture>'
                '<div class="product-gallery"><img src="/media/small.jpg"></div>'
            ),
            "primary_image_url",
            {"fallbacks": [{"preset": "product_image"}]},
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/media/big.jpg")
        self.assertEqual(hit.source, "preset_image_source_data_srcset")



class PresetValidationTests(unittest.TestCase):
    @staticmethod
    def _rule_with_preset(preset: str = "product_image", schema: str = "1.4") -> str:
        data = yaml.safe_load(RULE_TEMPLATE)
        data["schema_version"] = schema
        data["extract"]["fields"]["primary_image_url"] = {
            "fallbacks": [{"preset": preset}]
        }
        return yaml.safe_dump(data, sort_keys=False)

    def test_loader_accepts_1_4_preset(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(self._rule_with_preset(), encoding="utf-8")
            loaded = load_rule(rule)
            self.assertEqual(
                loaded.raw["extract"]["fields"]["primary_image_url"]["fallbacks"][0][
                    "preset"
                ],
                "product_image",
            )

    def test_loader_rejects_preset_before_1_4(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(self._rule_with_preset(schema="1.3"), encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule)

    def test_loader_rejects_unknown_preset_and_wrong_field(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(self._rule_with_preset(preset="missing"), encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule)

            data = yaml.safe_load(RULE_TEMPLATE)
            data["extract"]["fields"]["name"]["fallbacks"] = [
                {"preset": "product_image"}
            ]
            rule.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule)

    def test_schema_accepts_preset(self) -> None:
        try:
            import jsonschema
        except ImportError:  # pragma: no cover
            self.skipTest("jsonschema is not installed")
        schema_path = (
            Path(__file__).resolve().parents[2] / "docs/schema/manifest.schema.json"
        )
        validator = jsonschema.Draft202012Validator(
            yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        )
        rule = yaml.safe_load(self._rule_with_preset())
        self.assertEqual(list(validator.iter_errors(rule)), [])

    def test_preset_is_registered_for_image_only(self) -> None:
        self.assertEqual(
            FALLBACK_PRESETS["product_image"]["fields"],
            frozenset({"primary_image_url"}),
        )
