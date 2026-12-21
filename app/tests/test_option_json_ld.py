from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import yaml

from ecom_crawler.executor.extract import HtmlPage, extract_field
from ecom_crawler.runtime.rule import RuleError, load_rule
from tests.test_transforms import RULE_TEMPLATE

PLAN = {"site": {"name": "Fixture", "locale": "en-GB"}}


def _group(label: str, options: list[tuple[str, str]]) -> str:
    rendered = "".join(
        f'<option value="{value}">{text}</option>' for value, text in options
    )
    return (
        '<div class="option">'
        f'<div class="label"><b><label>{label}</label></b></div>'
        f"<select>{rendered}</select>"
        "</div>"
    )


def _page(
    groups: list[str],
    variants: list[dict],
    *,
    ld_type: str = "ProductGroup",
) -> HtmlPage:
    payload = {
        "@context": "https://schema.org",
        "@type": ld_type,
        "hasVariant": variants,
    }
    body = (
        "<html><head>"
        '<script type="application/ld+json">'
        + json.dumps(payload)
        + "</script></head><body>"
        '<div id="options">'
        + "".join(groups)
        + "</div></body></html>"
    )
    return HtmlPage(body, "https://example.test/p/1.html")


def _spec(**extra) -> dict:
    return {
        "fallbacks": [
            {
                "type": "option_groups",
                "group_selector": "#options .option",
                **extra,
            }
        ]
    }


def _hit(page: HtmlPage, spec: dict):
    return extract_field(page, "options", spec, PLAN)


def _prop(name: str, value: str) -> dict:
    return {"@type": "PropertyValue", "name": name, "value": value}


def _variant(size: str, top: str, frame: str) -> dict:
    return {
        "@type": "Product",
        "size": size,
        "additionalProperty": [
            _prop("Top", top),
            _prop("Frame", frame),
            _prop("Shape", "Rectangle"),
            _prop("Style", "Extending"),
        ],
    }


class JsonLdOptionExtractionTests(unittest.TestCase):
    def test_unrelated_group_cannot_supply_options_for_page_product(self) -> None:
        nodes = [
            {
                "@type": "ProductGroup",
                "hasVariant": [_variant("Small", "Unrelated", "Unrelated")],
            },
            {"@type": "Product", "url": "/p/1.html", "sku": "MAIN"},
        ]
        html = (
            '<script type="application/ld+json">' + json.dumps(nodes) + '</script>'
            '<div id="options">' + _group("Top", [("main", "Main")]) + '</div>'
        )
        page = HtmlPage(html, "https://example.test/p/1.html")
        hit = _hit(page, _spec(json_ld=True))
        assert hit is not None
        self.assertEqual(hit.value, "Top#Main")

    def test_dependent_group_is_filled_from_product_group(self) -> None:
        page = _page(
            [
                _group(
                    "Top",
                    [
                        ("NULL_", "Select First:"),
                        ("V1", "Ceramic: Matt Arenaria Brown"),
                    ],
                ),
                _group("Frame", [("NULL_", "Select:")]),
            ],
            [_variant("", "Ceramic: Matt Arenaria Brown", "Wood: Smoke")],
        )
        hit = _hit(page, _spec(json_ld=True))
        assert hit is not None
        self.assertEqual(
            hit.value,
            "Top#Ceramic: Matt Arenaria Brown~Frame#Wood: Smoke",
        )

    def test_size_and_values_follow_dom_group_order(self) -> None:
        page = _page(
            [
                _group(
                    "Size",
                    [
                        ("NULL_", "Select First:"),
                        ("S1", "Extending - W: 180-240cm"),
                        ("S2", "Extending - W: 220-280cm"),
                    ],
                ),
                _group("Top", [("NULL_", "Select:")]),
                _group("Frame", [("NULL_", "Select:")]),
            ],
            [
                _variant(size, top, frame)
                for size in ("Extending - W: 180-240cm", "Extending - W: 220-280cm")
                for top in ("Ceramic: Lead Grey", "Ceramic: Salt White")
                for frame in ("Metal: Matt Black", "Metal: Matt Lava")
            ],
        )
        hit = _hit(page, _spec(json_ld=True))
        assert hit is not None
        self.assertEqual(
            hit.value,
            "Size#Extending - W: 180-240cm|Extending - W: 220-280cm"
            "~Top#Ceramic: Lead Grey|Ceramic: Salt White"
            "~Frame#Metal: Matt Black|Metal: Matt Lava",
        )
        self.assertNotIn("Shape#", hit.value)
        self.assertNotIn("Style#", hit.value)

    def test_static_values_are_kept_before_json_ld_values(self) -> None:
        page = _page(
            [
                _group(
                    "Top",
                    [
                        ("NULL_", "Select:"),
                        ("V1", "Ceramic: Legacy"),
                    ],
                )
            ],
            [_variant("", "Ceramic: New", "Wood: Smoke")],
        )
        hit = _hit(page, _spec(json_ld=True))
        assert hit is not None
        self.assertEqual(hit.value, "Top#Ceramic: Legacy|Ceramic: New")

    def test_flag_off_keeps_static_only_behavior(self) -> None:
        page = _page(
            [
                _group(
                    "Top",
                    [("NULL_", "Select First:"), ("V1", "Ceramic: Brown")],
                ),
                _group("Frame", [("NULL_", "Select:")]),
            ],
            [_variant("", "Ceramic: Brown", "Wood: Smoke")],
        )
        hit = _hit(page, _spec())
        assert hit is not None
        self.assertEqual(hit.value, "Top#Ceramic: Brown")

    def test_product_node_without_product_group_falls_back_to_dom(self) -> None:
        page = _page(
            [
                _group(
                    "Top",
                    [("NULL_", "Select First:"), ("V1", "Ceramic: Brown")],
                ),
                _group("Frame", [("NULL_", "Select:")]),
            ],
            [_variant("", "Ceramic: Brown", "Wood: Smoke")],
            ld_type="Product",
        )
        hit = _hit(page, _spec(json_ld=True))
        assert hit is not None
        self.assertEqual(hit.value, "Top#Ceramic: Brown")


class JsonLdOptionValidationTests(unittest.TestCase):
    @staticmethod
    def _rule(schema: str = "1.5", json_ld=True) -> str:
        data = yaml.safe_load(RULE_TEMPLATE)
        data["schema_version"] = schema
        data["extract"]["fields"]["options"] = {
            "fallbacks": [
                {
                    "type": "option_groups",
                    "group_selector": "#options .option",
                    "json_ld": json_ld,
                }
            ]
        }
        return yaml.safe_dump(data, sort_keys=False)

    def test_loader_accepts_1_5_with_transforms(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(self._rule(), encoding="utf-8")
            loaded = load_rule(rule)
            self.assertEqual(loaded.raw["schema_version"], "1.5")
            self.assertTrue(
                loaded.raw["extract"]["fields"]["options"]["fallbacks"][0][
                    "json_ld"
                ]
            )

    def test_loader_rejects_1_4_json_ld(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(self._rule(schema="1.4"), encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule)

    def test_loader_rejects_non_boolean_json_ld(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(self._rule(json_ld="yes"), encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule)

    def test_loader_rejects_json_ld_on_other_extractors(self) -> None:
        data = yaml.safe_load(self._rule())
        data["extract"]["fields"]["name"]["fallbacks"][0]["json_ld"] = True
        with tempfile.TemporaryDirectory() as temporary:
            rule = Path(temporary) / "rule.yaml"
            rule.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule)

    def test_schema_accepts_1_5_json_ld_rule(self) -> None:
        try:
            import jsonschema
        except ImportError:  # pragma: no cover
            self.skipTest("jsonschema is not installed")
        schema_path = (
            Path(__file__).resolve().parents[2] / "docs/schema/manifest.schema.json"
        )
        schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(
            {"$ref": "#/$defs/rulePackage", "$defs": schema["$defs"]}
        )
        rule = yaml.safe_load(self._rule())
        self.assertEqual(list(validator.iter_errors(rule)), [])


if __name__ == "__main__":
    unittest.main()
