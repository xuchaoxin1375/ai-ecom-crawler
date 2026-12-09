from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import yaml

from ecom_crawler.executor.errors import PlanError
from ecom_crawler.executor.extract import HtmlPage, extract_field
from ecom_crawler.executor.transforms import (
    apply_transforms,
    validate_field_transforms,
    validate_transforms,
)
from ecom_crawler.runtime.rule import RuleError, load_rule

RULE_TEMPLATE = """\
schema_version: "1.4"
rule_id: "transform-fixture"
rule_version: "2026.11.29-1"
kind: declarative
status: candidate
site:
  name: "Fixture"
  entry_urls: ["https://example.test/"]
  allowed_origins: ["https://example.test"]
  allowed_path_prefixes: ["/"]
  market: "GB"
  locale: "en-GB"
  currency: "GBP"
scope:
  include: []
  exclude: []
capabilities:
  discovery: true
  product: true
discovery:
  strategies: ["entry_links"]
  entry_url: "https://example.test/"
  link_selector: "a"
  product_url_patterns: ['^/p\\.html$']
  url_identity: "canonical"
fetch:
  default_engine: "static"
  concurrency: 1
  delay_ms: 1000
  retry: {max_attempts: 1, backoff_ms: 1000}
  timeout_ms: 10000
  browser: false
  login: false
extract:
  fields:
    name:
      transforms:
        - {op: trim}
      fallbacks:
        - {type: css_text, selector: h1}
    price.amount:
      fallbacks:
        - {type: constant, value: 1}
    price.currency:
      fallbacks:
        - {type: constant, value: "GBP"}
    primary_image_url:
      fallbacks:
        - {type: constant, value: "https://example.test/a.jpg"}
    source_url:
      fallbacks:
        - {type: canonical}
normalize:
  price: {tax_basis: "exclusive_or_inclusive", choose: "smaller_public_pair", positive_only: true}
  description: {mode: "clean_html", statuses: ["complete", "partial", "not_provided", "failed"]}
  options: {exclude_quantity: true, strip_price_delta: true}
validate:
  required_fields:
    - "name"
    - "price.amount"
    - "price.currency"
    - "primary_image_url"
    - "source_url"
  assertions: []
output:
  url_list: {enabled: true}
  product_csv: {enabled: true}
compatibility:
  os: ["windows", "linux"]
  runtime: "python>=3.11"
"""


class TransformOperatorTests(unittest.TestCase):
    def test_basic_text_and_affix_operators(self) -> None:
        result = apply_transforms(
            "  My   Product  ",
            [
                {"op": "trim"},
                {"op": "collapse_whitespace"},
                {"op": "replace_literals", "values": {"Product": "Item"}},
                {"op": "prefix", "value": "["},
                {"op": "suffix", "value": "]"},
            ],
        )
        assert result is not None
        self.assertEqual(result.value, "[My Item]")
        self.assertEqual(
            result.applied,
            ("trim", "collapse_whitespace", "replace_literals", "prefix", "suffix"),
        )

    def test_regex_replace_supports_groups_and_case_flag(self) -> None:
        result = apply_transforms(
            "SIZE: LARGE",
            [
                {
                    "op": "regex_replace",
                    "pattern": r"^size:\s*(\w+)$",
                    "replacement": r"\1",
                    "ignore_case": True,
                }
            ],
        )
        assert result is not None
        self.assertEqual(result.value, "LARGE")

    def test_strip_prefix_and_suffix(self) -> None:
        result = apply_transforms(
            "Item - Oak -",
            [
                {"op": "strip_prefix", "values": ["Item - "]},
                {"op": "strip_suffix", "value": " -"},
            ],
        )
        assert result is not None
        self.assertEqual(result.value, "Oak")

        case_insensitive = apply_transforms(
            "PREFIXValueSUFFIX",
            [
                {
                    "op": "strip_prefix",
                    "value": "prefix",
                    "ignore_case": True,
                },
                {
                    "op": "strip_suffix",
                    "value": "suffix",
                    "ignore_case": True,
                },
            ],
        )
        assert case_insensitive is not None
        self.assertEqual(case_insensitive.value, "Value")

    def test_reject_and_accept_guards(self) -> None:
        self.assertIsNone(
            apply_transforms(
                "X Display 3 Weeks",
                [{"op": "reject_if", "pattern": r"^X Display\b"}],
            )
        )
        self.assertIsNone(
            apply_transforms(
                "No brand",
                [{"op": "accept_if", "pattern": r"^Brand\b"}],
            )
        )
        accepted = apply_transforms(
            "Brand Name",
            [{"op": "accept_if", "pattern": r"^Brand\b"}],
        )
        assert accepted is not None
        self.assertEqual(accepted.value, "Brand Name")

    def test_empty_result_is_rejected(self) -> None:
        self.assertIsNone(
            apply_transforms("   ", [{"op": "trim"}])
        )
        self.assertIsNone(
            apply_transforms(
                "Select:",
                [{"op": "regex_replace", "pattern": ".*", "replacement": ""}],
            )
        )


class TransformExtractionTests(unittest.TestCase):
    HTML = """
    <html><body>
      <h1>  My   Product | Fixture  </h1>
      <span class="brand-placeholder">X Display 3 Weeks</span>
      <span class="brand">Real Brand</span>
    </body></html>
    """

    def _page(self) -> HtmlPage:
        return HtmlPage(self.HTML, "https://example.test/p")

    def _plan(self) -> dict:
        return {"site": {"name": "Fixture", "locale": "en-GB"}}

    def test_field_transforms_run_after_fallback_and_keep_source(self) -> None:
        hit = extract_field(
            self._page(),
            "name",
            {
                "transforms": [
                    {"op": "strip_suffix", "value": " | Fixture"},
                ],
                "fallbacks": [
                    {
                        "type": "css_text",
                        "selector": "h1",
                        "transforms": [
                            {"op": "trim"},
                            {"op": "collapse_whitespace"},
                        ],
                    }
                ],
            },
            self._plan(),
        )
        assert hit is not None
        self.assertEqual(hit.value, "My Product")
        self.assertEqual(hit.source, "css_text")
        self.assertEqual(hit.extra["transforms"], ["trim", "collapse_whitespace", "strip_suffix"])

    def test_rejected_fallback_continues_to_next_candidate(self) -> None:
        hit = extract_field(
            self._page(),
            "brand",
            {
                "fallbacks": [
                    {
                        "type": "css_text",
                        "selector": ".brand-placeholder",
                        "transforms": [
                            {"op": "reject_if", "pattern": "^X Display\\b"},
                        ],
                    },
                    {"type": "css_text", "selector": ".brand"},
                ]
            },
            self._plan(),
        )
        assert hit is not None
        self.assertEqual(hit.value, "Real Brand")
        self.assertEqual(hit.source, "css_text")

    def test_transform_that_empties_value_continues_fallback(self) -> None:
        hit = extract_field(
            self._page(),
            "name",
            {
                "fallbacks": [
                    {
                        "type": "css_text",
                        "selector": "h1",
                        "transforms": [{"op": "reject_if", "pattern": "."}],
                    },
                    {"type": "constant", "value": "Fallback Name"},
                ]
            },
            self._plan(),
        )
        assert hit is not None
        self.assertEqual(hit.value, "Fallback Name")


class TransformValidationTests(unittest.TestCase):
    def test_unknown_operator_and_bad_regex_are_rejected(self) -> None:
        with self.assertRaises(PlanError):
            validate_field_transforms("name", [{"op": "explode"}], "name.transforms")
        with self.assertRaises(PlanError):
            validate_field_transforms(
                "name",
                [{"op": "regex_replace", "pattern": "["}],
                "name.transforms",
            )

    def test_options_and_price_cannot_be_transformed(self) -> None:
        for field in ("options", "price.amount"):
            with self.subTest(field=field), self.assertRaises(PlanError):
                validate_field_transforms(
                    field,
                    [{"op": "trim"}],
                    f"{field}.transforms",
                )

    def test_transforms_require_schema_1_4(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule_path = Path(temporary) / "rule.yaml"
            for version, should_load in (("1.4", True), ("1.3", False)):
                with self.subTest(version=version):
                    rule_path.write_text(
                        RULE_TEMPLATE.replace(
                            'schema_version: "1.4"', f'schema_version: "{version}"'
                        ),
                        encoding="utf-8",
                    )
                    if should_load:
                        rule = load_rule(rule_path)
                        self.assertEqual(rule.raw["schema_version"], version)
                    else:
                        with self.assertRaises(RuleError):
                            load_rule(rule_path)

    def test_rule_loader_rejects_invalid_transform(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            rule_path = Path(temporary) / "rule.yaml"
            text = RULE_TEMPLATE.replace(
                "{op: trim}", '{op: regex_replace, pattern: "["}'
            )
            rule_path.write_text(text, encoding="utf-8")
            with self.assertRaises(RuleError):
                load_rule(rule_path)

    def test_schema_document_accepts_1_4_transform_rule(self) -> None:
        try:
            import jsonschema
        except ImportError:  # pragma: no cover - dev dependency is present in CI
            self.skipTest("jsonschema is not installed")
        schema_path = (
            Path(__file__).resolve().parents[2] / "docs/schema/manifest.schema.json"
        )
        validator = jsonschema.Draft202012Validator(
            yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        )
        rule = yaml.safe_load(RULE_TEMPLATE)
        self.assertEqual(list(validator.iter_errors(rule)), [])


class MaxLengthTransformTests(unittest.TestCase):
    def test_overlong_value_is_rejected_so_next_fallback_wins(self) -> None:
        hit = extract_field(
            HtmlPage("<html><body><h1>TooLongIndeed</h1></body></html>", "https://example.test/p"),
            "name",
            {
                "transforms": [{"op": "max_length", "value": 5}],
                "fallbacks": [
                    {"type": "css_text", "selector": "h1"},
                    {"type": "constant", "value": "Short"},
                ],
            },
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "Short")

    def test_value_at_limit_passes(self) -> None:
        result = apply_transforms("12345", [{"op": "max_length", "value": 5}])
        assert result is not None
        self.assertEqual(result.value, "12345")
        self.assertEqual(result.applied, ("max_length",))

    def test_invalid_limits_are_rejected_at_validation(self) -> None:
        for bad in (0, -1, "10", True, 100001, None):
            with self.subTest(value=bad), self.assertRaises(PlanError):
                validate_transforms([{"op": "max_length", "value": bad}], "name.transforms")  # type: ignore[arg-type]
        with self.assertRaises(PlanError):
            validate_transforms([{"op": "max_length"}], "name.transforms")
