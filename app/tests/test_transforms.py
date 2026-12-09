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


class CodecTransformTests(unittest.TestCase):
    def apply_one(self, value: str, transform: dict):
        result = apply_transforms(value, [transform])
        return None if result is None else result.value

    def test_html_decode_and_encode(self) -> None:
        self.assertEqual(
            self.apply_one("Tom &amp; Jerry &lt;3 &#x4E2D;", {"op": "html_decode"}),
            "Tom & Jerry <3 中",
        )
        # decode_entities is an alias with identical behaviour.
        self.assertEqual(
            self.apply_one("Tom &amp; Jerry", {"op": "decode_entities"}), "Tom & Jerry"
        )
        self.assertEqual(
            self.apply_one('<a href="x">&</a>', {"op": "html_encode"}),
            "&lt;a href=&quot;x&quot;&gt;&amp;&lt;/a&gt;",
        )
        self.assertEqual(
            self.apply_one("it's", {"op": "html_encode", "quote": False}), "it's"
        )

    def test_url_decode_percent_and_plus(self) -> None:
        self.assertEqual(
            self.apply_one("caf%C3%A9+%E4%B8%AD%E6%96%87", {"op": "url_decode"}),
            "café+中文",
        )
        self.assertEqual(
            self.apply_one("a+b%20c", {"op": "url_decode", "plus_as_space": True}),
            "a b c",
        )
        # Malformed percent sequences survive literally; invalid bytes are replaced.
        self.assertEqual(self.apply_one("100% sure %FF", {"op": "url_decode"}), "100% sure �")

    def test_url_decode_with_declared_charset(self) -> None:
        from urllib.parse import quote_from_bytes

        encoded = quote_from_bytes("中文标题".encode("gbk"))
        self.assertEqual(
            self.apply_one(encoded, {"op": "url_decode", "encoding": "gbk"}), "中文标题"
        )

    def test_url_encode(self) -> None:
        self.assertEqual(self.apply_one("a b/中文", {"op": "url_encode"}), "a+b%2F%E4%B8%AD%E6%96%87")
        self.assertEqual(
            self.apply_one("a b/c", {"op": "url_encode", "plus_as_space": False, "safe": "/"}),
            "a%20b/c",
        )

    def test_unicode_decode_variants(self) -> None:
        self.assertEqual(self.apply_one(r"\u4e2d\u6587", {"op": "unicode_decode"}), "中文")
        self.assertEqual(self.apply_one(r"\uD83D\uDE00", {"op": "unicode_decode"}), "\U0001F600")
        self.assertEqual(self.apply_one(r"smile \u{1F600}", {"op": "unicode_decode"}), "smile \U0001F600")
        self.assertEqual(self.apply_one(r"caf\xe9", {"op": "unicode_decode"}), "café")
        # Malformed escapes stay literal instead of eating the backslash.
        self.assertEqual(self.apply_one(r"bad \uZZZZ path", {"op": "unicode_decode"}), r"bad \uZZZZ path")
        self.assertEqual(self.apply_one(r"C:\data\qfile", {"op": "unicode_decode"}), r"C:\data\qfile")

    def test_unicode_encode_round_trip(self) -> None:
        encoded = self.apply_one("中文\\test\n", {"op": "unicode_encode"})
        self.assertEqual(encoded, r"\u4E2D\u6587\\test\n")
        self.assertEqual(self.apply_one(encoded or "", {"op": "unicode_decode"}), "中文\\test\n")

    def test_js_string_round_trip(self) -> None:
        raw = 'say "hi" <b>\n中文'
        encoded = self.apply_one(raw, {"op": "js_string_encode"})
        self.assertEqual(encoded, 'say \\"hi\\" \\u003Cb\\u003E\\n中文')
        self.assertEqual(self.apply_one(encoded or "", {"op": "js_string_decode"}), raw)
        ascii_only = self.apply_one("中文", {"op": "js_string_encode", "escape_non_ascii": True})
        self.assertEqual(ascii_only, r"\u4E2D\u6587")
        # Existing JS escapes found in pages decode through the same operator.
        self.assertEqual(self.apply_one(r"a\/b\x41", {"op": "js_string_decode"}), "a/bA")

    def test_base64_round_trip_and_invalid_payload_rejection(self) -> None:
        encoded = self.apply_one("中文 hello", {"op": "base64_encode"})
        self.assertEqual(encoded, "5Lit5paHIGhlbGxv")
        self.assertEqual(self.apply_one(encoded or "", {"op": "base64_decode"}), "中文 hello")
        urlsafe = self.apply_one("???", {"op": "base64_encode", "urlsafe": True})
        self.assertEqual(urlsafe, "Pz8_")
        self.assertEqual(
            self.apply_one(urlsafe or "", {"op": "base64_decode", "urlsafe": True}), "???"
        )
        # Invalid Base64 rejects the candidate (next fallback wins), not a crash.
        self.assertIsNone(self.apply_one("!!!not-base64!!!", {"op": "base64_decode"}))

    def test_codec_parameter_validation(self) -> None:
        bad_transforms = [
            {"op": "url_decode", "encoding": "no-such-codec"},
            {"op": "url_decode", "plus_as_space": "yes"},
            {"op": "url_encode", "safe": 1},
            {"op": "html_encode", "quote": "yes"},
            {"op": "base64_decode", "urlsafe": 1},
            {"op": "url_decode", "encoding": ""},
        ]
        for transform in bad_transforms:
            with self.subTest(transform=transform), self.assertRaises(PlanError):
                validate_transforms([transform], "name.transforms")  # type: ignore[arg-type]

    def test_codec_ops_work_inside_extraction_chain(self) -> None:
        hit = extract_field(
            HtmlPage(
                "<html><head><meta charset='utf-8'></head><body>"
                "<span class='t'>%E4%B8%AD%E6%96%87 &amp; co</span></body></html>",
                "https://example.test/p",
            ),
            "name",
            {
                "fallbacks": [{"type": "css_text", "selector": ".t"}],
                "transforms": [{"op": "url_decode"}, {"op": "html_decode"}],
            },
            {"site": {"name": "Fixture", "locale": "en-GB"}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "中文 & co")
