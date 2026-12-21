from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import jsonschema
import yaml

from ecom_crawler.builds import BuildManager
from ecom_crawler.cli import main
from ecom_crawler.execution import build_task
from ecom_crawler.executor.preflight import preflight_rule
from ecom_crawler.runtime.models import BuildRecord, RuleVersion
from ecom_crawler.runtime.rule import RuleError, load_rule
from ecom_crawler.runtime.store import RuleVersionError, TaskStore
from ecom_crawler.runtime.worker import Worker

DECLARATIVE_RULE = """\
schema_version: "1.1"
rule_id: "preflight-fixture"
rule_version: "2026.11.29-1"
kind: "declarative"
status: candidate

site:
  name: "Preflight fixture"
  entry_urls: ["http://example.test/"]
  allowed_origins: ["http://example.test"]
  allowed_path_prefixes: ["/"]
  market: "FR"
  locale: "fr-FR"
  currency: "EUR"

scope:
  include: ['^/product/']
  exclude: []

capabilities:
  discovery: true
  product: true

discovery:
  sources:
    - type: entry_links
      url: "http://example.test/"
      link_selector: "a.product"
  product_url_patterns: ['^/product/[^/]+\\.html$']
  url_identity: "canonical"

fetch:
  default_engine: "static"
  concurrency: 1
  delay_ms: 1000
  retry: {max_attempts: 1, backoff_ms: 0}
  timeout_ms: 1000
  browser: false

extract:
  fields:
    name:
      required: true
      fallbacks:
        - {type: css_text, selector: "h1", label: "h1"}
    price.amount:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:amount"]', attr: "content", label: "price"}
    price.currency:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:currency"]', attr: "content", label: "currency"}
    primary_image_url:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="og:image"]', attr: "content", label: "image"}
    source_url:
      required: true
      fallbacks:
        - {type: canonical, label: "canonical"}

normalize:
  price:
    tax_basis: "unspecified"
    choose: "smaller_public_pair"
    positive_only: true
  description:
    mode: "clean_html"
    statuses: ["complete", "partial", "fallback", "not_provided", "failed"]
  options:
    exclude_quantity: true
    strip_price_delta: true

validate:
  required_fields:
    - "name"
    - "price.amount"
    - "price.currency"
    - "primary_image_url"
    - "source_url"
  assertions:
    - {field: "price.amount", op: ">", value: 0}
  partial_description: "allowed_with_flag"

output:
  url_list: true
  product_csv: true
"""

HYBRID_RULE = """\
schema_version: "1.1"
rule_id: "package-digest-fixture"
rule_version: "2026.11.29-1"
kind: "hybrid"
status: candidate

site:
  name: "Package digest fixture"
  entry_urls: ["http://example.test/"]
  allowed_origins: ["http://example.test"]
  allowed_path_prefixes: ["/"]
  market: "FR"
  locale: "fr-FR"
  currency: "EUR"

scope:
  include: ['^/product/']
  exclude: []

capabilities:
  discovery: true
  product: true

discovery:
  sources:
    - type: adapter
      url: "http://example.test/"
      browser:
        headless: true
        timeout_ms: 1000
        wait_state: "attached"
      advance:
        item_selector: "a.product"
        settle_ms: 1
        no_new_stop: 1
      max_batches: 1
      max_seconds: 5
  product_url_patterns: ['^/product/[^/]+\\.html$']
  url_identity: "canonical"

runtime:
  adapter_id: "package-digest"
  adapter_version: "2026.11.29-1"
  entrypoint: "adapter.py"
  protocol: "ndjson-stdio-v1"
  capabilities: ["discovery"]
  package_files: ["data.json"]

fetch:
  default_engine: "static"
  concurrency: 1
  delay_ms: 1000
  retry: {max_attempts: 1, backoff_ms: 0}
  timeout_ms: 1000
  browser: false

extract:
  fields:
    name:
      required: true
      fallbacks:
        - {type: css_text, selector: "h1", label: "h1"}
    price.amount:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:amount"]', attr: "content", label: "price"}
    price.currency:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:currency"]', attr: "content", label: "currency"}
    primary_image_url:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="og:image"]', attr: "content", label: "image"}
    source_url:
      required: true
      fallbacks:
        - {type: canonical, label: "canonical"}

normalize:
  price:
    tax_basis: "unspecified"
    choose: "smaller_public_pair"
    positive_only: true
  description:
    mode: "clean_html"
    statuses: ["complete", "partial", "fallback", "not_provided", "failed"]
  options:
    exclude_quantity: true
    strip_price_delta: true

validate:
  required_fields:
    - "name"
    - "price.amount"
    - "price.currency"
    - "primary_image_url"
    - "source_url"
  assertions:
    - {field: "price.amount", op: ">", value: 0}
  partial_description: "allowed_with_flag"

output:
  url_list: true
  product_csv: true
"""


class PreflightTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def write_rule(self, name: str, payload: str) -> Path:
        package = self.root / name
        package.mkdir(parents=True)
        path = package / "rule.yaml"
        path.write_text(payload, encoding="utf-8")
        return path

    def write_hybrid(self) -> tuple[Path, Path, Path]:
        rule_path = self.write_rule("hybrid", HYBRID_RULE)
        (rule_path.parent / "adapter.py").write_text(
            "from helper import VALUE\n\nprint(VALUE)\n",
            encoding="utf-8",
        )
        helper = rule_path.parent / "helper.py"
        helper.write_text('VALUE = "one"\n', encoding="utf-8")
        data = rule_path.parent / "data.json"
        data.write_text('{"value": 1}\n', encoding="utf-8")
        return rule_path, helper, data


class PackageDigestTest(PreflightTestCase):
    def test_declarative_package_digest_keeps_yaml_hash(self) -> None:
        rule_path = self.write_rule("declarative", DECLARATIVE_RULE)
        rule = load_rule(rule_path)
        self.assertEqual(
            rule.package_sha256,
            hashlib.sha256(rule_path.read_bytes()).hexdigest(),
        )
        self.assertEqual(
            [item["path"] for item in rule.package_file_entries()],
            ["rule.yaml"],
        )

    def test_hybrid_digest_covers_imports_and_declared_files(self) -> None:
        rule_path, helper, data = self.write_hybrid()
        rule = load_rule(rule_path)
        first = rule.package_sha256
        self.assertEqual(
            {item["path"] for item in rule.package_file_entries()},
            {"rule.yaml", "adapter.py", "helper.py", "data.json"},
        )
        helper.write_text('VALUE = "two"\n', encoding="utf-8")
        self.assertNotEqual(load_rule(rule_path).package_sha256, first)
        second = load_rule(rule_path).package_sha256
        data.write_text('{"value": 2}\n', encoding="utf-8")
        self.assertNotEqual(load_rule(rule_path).package_sha256, second)

    def test_hybrid_digest_ignores_unlisted_files(self) -> None:
        rule_path, _helper, _data = self.write_hybrid()
        first = load_rule(rule_path).package_sha256
        (rule_path.parent / "README.md").write_text("changed\n", encoding="utf-8")
        (rule_path.parent / "notes.txt").write_text("changed\n", encoding="utf-8")
        self.assertEqual(load_rule(rule_path).package_sha256, first)

    def test_package_files_must_stay_inside_the_package(self) -> None:
        rule_path = self.write_rule("hybrid", HYBRID_RULE)
        (rule_path.parent / "adapter.py").write_text("print('ok')\n", encoding="utf-8")
        payload = yaml.safe_load(rule_path.read_text(encoding="utf-8"))
        payload["runtime"]["package_files"] = ["../outside.json"]
        rule_path.write_text(
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        with self.assertRaises(RuleError):
            load_rule(rule_path)


class PreflightReportTest(PreflightTestCase):
    def test_report_lists_selector_path_and_skips_browser_wait(self) -> None:
        payload = yaml.safe_load(DECLARATIVE_RULE)
        payload["extract"]["fields"]["name"]["fallbacks"][0]["selector"] = (
            "div:not(:first-of-type)"
        )
        payload["fetch"]["per_url_type"] = {
            "product": {"wait_selector": "text=Add to cart"}
        }
        rule_path = self.write_rule("declarative", yaml.safe_dump(payload, sort_keys=False))
        report = preflight_rule(rule_path)
        self.assertFalse(report["ok"])
        codes = {item["code"] for item in report["errors"]}
        self.assertIn("SELECTOR_INVALID", codes)
        self.assertTrue(
            any("extract.fields.name" in (item.get("path") or "") for item in report["errors"])
        )
        skipped = [item["path"] for item in report["selectors"]["skipped"]]
        self.assertIn("fetch.per_url_type.product.wait_selector", skipped)

    def test_report_engine_requirements_and_package(self) -> None:
        rule_path, _helper, _data = self.write_hybrid()
        report = preflight_rule(rule_path)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["rule_id"], "package-digest-fixture")
        self.assertEqual(report["engines"]["default"], "adapter")
        self.assertTrue(report["engines"]["requires_browser"])
        self.assertEqual(
            {item["path"] for item in report["package"]["files"]},
            {"rule.yaml", "adapter.py", "helper.py", "data.json"},
        )


class XPathPreflightReportTest(PreflightTestCase):
    def _xpath_payload(self) -> dict:
        payload = yaml.safe_load(DECLARATIVE_RULE)
        payload["schema_version"] = "1.6"
        payload["discovery"]["sources"][0]["link_selector"] = {
            "xpath": "//a[contains(@class,'product')]"
        }
        payload["extract"]["fields"]["name"]["fallbacks"] = [
            {"type": "xpath_text", "xpath": "//h1", "label": "h1"}
        ]
        return payload

    def test_accepts_xpath_rule_with_schema_16(self) -> None:
        payload = self._xpath_payload()
        schema_path = (
            Path(__file__).resolve().parents[2] / "docs/schema/manifest.schema.json"
        )
        schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(
            {"$ref": "#/$defs/rulePackage", "$defs": schema["$defs"]}
        )
        self.assertEqual(
            list(validator.iter_errors(payload)),
            [],
            [error.message for error in validator.iter_errors(payload)],
        )
        rule_path = self.write_rule(
            "xpath", yaml.safe_dump(payload, allow_unicode=True, sort_keys=False)
        )
        report = preflight_rule(rule_path)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["schema_version"], "1.6")
        self.assertEqual(report["selectors"]["errors"], [])

    def test_accepts_xpath_selectors_in_options_compose_and_breadcrumb(self) -> None:
        payload = self._xpath_payload()
        fields = payload["extract"]["fields"]
        fields["category"] = {
            "fallbacks": [
                {
                    "type": "breadcrumb",
                    "selector": {"xpath": "//nav[@class='breadcrumb']//a"},
                    "drop_last": True,
                }
            ]
        }
        fields["options"] = {
            "fallbacks": [
                {
                    "type": "option_groups",
                    "group_selector": {"xpath": "//div[@class='option']"},
                    "label_selector": {"xpath": "./label"},
                    "option_selector": {"xpath": "./select/option"},
                }
            ]
        }
        fields["description_html"] = {
            "fallbacks": [
                {
                    "type": "compose",
                    "parts": [
                        {
                            "type": "xpath_html",
                            "xpath": "//div[@id='description']",
                        }
                    ],
                    "exclude_selectors": [
                        {"xpath": ".//span[@class='promo']"}
                    ],
                }
            ]
        }
        fields["price.amount"]["fallbacks"].append(
            {
                "type": "price_pair",
                "gross": {
                    "selector": {"xpath": "//meta[@property='product:price:amount']"},
                    "attr": "content",
                },
                "pretax": {
                    "selector": {
                        "xpath": "//meta[@property='product:pretax_price:amount']"
                    },
                    "attr": "content",
                },
            }
        )
        rule_path = self.write_rule(
            "xpath-fields",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        report = preflight_rule(rule_path)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["selectors"]["errors"], [])

    def test_rejects_xpath_under_schema_15(self) -> None:
        payload = self._xpath_payload()
        payload["schema_version"] = "1.5"
        rule_path = self.write_rule(
            "xpath-old", yaml.safe_dump(payload, allow_unicode=True, sort_keys=False)
        )
        report = preflight_rule(rule_path)
        self.assertFalse(report["ok"])
        messages = [item.get("message") or "" for item in report["errors"]]
        self.assertTrue(any("XPath" in message for message in messages), messages)

    def test_rejects_invalid_xpath_before_network(self) -> None:
        payload = self._xpath_payload()
        payload["discovery"]["sources"][0]["link_selector"] = {"xpath": "//a["}
        rule_path = self.write_rule(
            "xpath-invalid",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        report = preflight_rule(rule_path)
        self.assertFalse(report["ok"])
        self.assertTrue(
            any(
                item["code"] == "SELECTOR_INVALID"
                and item.get("syntax") == "xpath"
                for item in report["errors"]
            ),
            report["errors"],
        )


class ListingRowRuleReportTest(PreflightTestCase):
    def _payload(self) -> dict:
        payload = yaml.safe_load(DECLARATIVE_RULE)
        payload["schema_version"] = "1.8"
        payload["discovery"] = {
            "sources": [
                {
                    "type": "listing",
                    "url": "http://example.test/list",
                    "product_link_selector": "a.product",
                    "row": {
                        "selector": "tr.product",
                        "id": {
                            "fallbacks": [
                                {
                                    "type": "css_text",
                                    "selector": ".sku",
                                    "label": "row_sku",
                                }
                            ],
                            "transforms": [
                                {"op": "strip_prefix", "value": "Ref: "}
                            ],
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
                            "primary_image_url": {
                                "fallbacks": [
                                    {
                                        "type": "css_attr",
                                        "selector": "img",
                                        "attr": "src",
                                        "label": "card_image",
                                    }
                                ]
                            },
                        },
                    },
                }
            ],
            "product_url_patterns": [r"^/product/[^/]+\.html$"],
            "url_identity": "canonical",
        }
        return payload

    def _validator(self):
        schema_path = (
            Path(__file__).resolve().parents[2] / "docs/schema/manifest.schema.json"
        )
        schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        return jsonschema.Draft202012Validator(
            {"$ref": "#/$defs/rulePackage", "$defs": schema["$defs"]}
        )

    def test_accepts_listing_row_with_schema_18(self) -> None:
        payload = self._payload()
        payload["discovery"]["sources"][0]["product_link_selector"] = {
            "xpath": ".//a[@class='product']"
        }
        rule_path = self.write_rule(
            "listing-row",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        self.assertEqual(
            list(self._validator().iter_errors(payload)),
            [],
            [error.message for error in self._validator().iter_errors(payload)],
        )
        report = preflight_rule(rule_path)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["schema_version"], "1.8")
        self.assertEqual(report["selectors"]["errors"], [])

    def test_rejects_listing_row_under_schema_17(self) -> None:
        payload = self._payload()
        payload["schema_version"] = "1.7"
        rule_path = self.write_rule(
            "listing-row-old",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        with self.assertRaisesRegex(RuleError, "listing row extraction"):
            load_rule(rule_path)
        report = preflight_rule(rule_path)
        self.assertFalse(report["ok"])
        self.assertTrue(
            any(
                "listing row extraction" in (item.get("message") or "")
                for item in report["errors"]
            ),
            report["errors"],
        )
        errors = list(self._validator().iter_errors(payload))
        self.assertTrue(errors, "schema 1.7 must reject listing row extraction")

    def test_rejects_invalid_row_fields_extractors_and_selectors(self) -> None:
        cases: list[tuple[str, dict]] = []

        def mutated(mutate) -> dict:
            payload = self._payload()
            mutate(payload)
            return payload

        cases.append(
            (
                "empty fields",
                mutated(
                    lambda p: p["discovery"]["sources"][0]["row"].update(
                        {"fields": {}}
                    )
                ),
            )
        )
        cases.append(
            (
                "unsupported field",
                mutated(
                    lambda p: p["discovery"]["sources"][0]["row"]["fields"].update(
                        {
                            "description_html": {
                                "fallbacks": [
                                    {"type": "css_text", "selector": ".desc"}
                                ]
                            }
                        }
                    )
                ),
            )
        )
        cases.append(
            (
                "page-level extractor",
                mutated(
                    lambda p: p["discovery"]["sources"][0]["row"]["fields"]["name"].update(
                        {
                            "fallbacks": [
                                {
                                    "type": "embedded_json",
                                    "selector": "script",
                                    "path": "product.name",
                                }
                            ]
                        }
                    )
                ),
            )
        )
        cases.append(
            (
                "preset",
                mutated(
                    lambda p: p["discovery"]["sources"][0]["row"]["fields"][
                        "primary_image_url"
                    ].update({"fallbacks": [{"preset": "product_image"}]})
                ),
            )
        )
        cases.append(
            (
                "absolute row xpath",
                mutated(
                    lambda p: p["discovery"]["sources"][0]["row"]["fields"]["name"].update(
                        {
                            "fallbacks": [
                                {
                                    "type": "xpath_text",
                                    "xpath": "//span[@class='name']/text()",
                                }
                            ]
                        }
                    )
                ),
            )
        )
        cases.append(
            (
                "absolute link xpath",
                mutated(
                    lambda p: p["discovery"]["sources"][0].update(
                        {"product_link_selector": {"xpath": "//a[@class='product']"}}
                    )
                ),
            )
        )
        cases.append(
            (
                "unknown row key",
                mutated(
                    lambda p: p["discovery"]["sources"][0]["row"].update(
                        {"unexpected": True}
                    )
                ),
            )
        )
        cases.append(
            (
                "row on entry links",
                mutated(
                    lambda p: p["discovery"].update(
                        {
                            "sources": [
                                {
                                    "type": "entry_links",
                                    "url": "http://example.test/",
                                    "link_selector": "a.product",
                                    "row": {"selector": "div.product", "fields": {"name": {"fallbacks": [{"type": "css_text", "selector": ".name"}]}}},
                                }
                            ]
                        }
                    )
                ),
            )
        )
        for index, (label, payload) in enumerate(cases):
            with self.subTest(label=label):
                rule_path = self.write_rule(
                    f"listing-row-bad-{index}",
                    yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
                )
                with self.assertRaises(RuleError):
                    load_rule(rule_path)

    def test_preflight_reports_invalid_row_field_selector(self) -> None:
        payload = self._payload()
        payload["discovery"]["sources"][0]["row"]["fields"]["name"]["fallbacks"][0][
            "selector"
        ] = "span["
        rule_path = self.write_rule(
            "listing-row-bad-selector",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        report = preflight_rule(rule_path)
        self.assertFalse(report["ok"])
        self.assertTrue(
            any(
                item["code"] == "SELECTOR_INVALID"
                and "row.fields.name" in item.get("path", "")
                for item in report["errors"]
            ),
            report["errors"],
        )

    def test_schema_rejects_unknown_row_field(self) -> None:
        payload = self._payload()
        payload["discovery"]["sources"][0]["row"]["fields"]["description_html"] = {
            "fallbacks": [{"type": "css_text", "selector": ".desc"}]
        }
        errors = list(self._validator().iter_errors(payload))
        self.assertTrue(errors)


class EmbeddedJsonRuleReportTest(PreflightTestCase):
    def _payload(self) -> dict:
        payload = yaml.safe_load(DECLARATIVE_RULE)
        payload["schema_version"] = "1.7"
        payload["extract"]["fields"]["name"]["fallbacks"] = [
            {
                "type": "embedded_json",
                "selector": "script#__NEXT_DATA__",
                "path": "product.name",
                "label": "next_name",
            }
        ]
        payload["extract"]["fields"]["price.amount"]["fallbacks"] = [
            {
                "type": "embedded_json",
                "selector": {"xpath": "//script[@id='__NEXT_DATA__']"},
                "index": 0,
                "path": "product.offers.price",
                "take": "min_positive",
                "label": "next_price",
            }
        ]
        return payload

    def test_accepts_embedded_json_with_schema_17_and_xpath(self) -> None:
        payload = self._payload()
        rule_path = self.write_rule(
            "embedded-json",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        schema_path = (
            Path(__file__).resolve().parents[2] / "docs/schema/manifest.schema.json"
        )
        schema = yaml.safe_load(schema_path.read_text(encoding="utf-8"))
        validator = jsonschema.Draft202012Validator(
            {"$ref": "#/$defs/rulePackage", "$defs": schema["$defs"]}
        )
        self.assertEqual(
            list(validator.iter_errors(payload)),
            [],
            [error.message for error in validator.iter_errors(payload)],
        )
        report = preflight_rule(rule_path)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["schema_version"], "1.7")
        self.assertEqual(report["selectors"]["errors"], [])

    def test_rejects_embedded_json_under_schema_16(self) -> None:
        payload = self._payload()
        payload["schema_version"] = "1.6"
        payload["extract"]["fields"]["name"]["fallbacks"][0]["selector"] = (
            "script#__NEXT_DATA__"
        )
        rule_path = self.write_rule(
            "embedded-json-old",
            yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        )
        with self.assertRaisesRegex(RuleError, "embedded_json"):
            load_rule(rule_path)
        report = preflight_rule(rule_path)
        self.assertFalse(report["ok"])
        self.assertTrue(
            any("embedded_json" in (item.get("message") or "") for item in report["errors"]),
            report["errors"],
        )

    def test_rejects_invalid_embedded_json_path_index_take_and_selector(self) -> None:
        cases = []
        bad_path = self._payload()
        bad_path["extract"]["fields"]["name"]["fallbacks"][0]["path"] = "product..name"
        cases.append(bad_path)
        bad_index = self._payload()
        bad_index["extract"]["fields"]["name"]["fallbacks"][0]["index"] = True
        cases.append(bad_index)
        bad_take = self._payload()
        bad_take["extract"]["fields"]["name"]["fallbacks"][0]["take"] = "min_positive"
        cases.append(bad_take)
        bad_selector = self._payload()
        bad_selector["extract"]["fields"]["name"]["fallbacks"][0]["selector"] = {
            "xpath": "//script["
        }
        cases.append(bad_selector)
        for index, payload in enumerate(cases):
            with self.subTest(case=index):
                rule_path = self.write_rule(
                    f"embedded-json-bad-{index}",
                    yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
                )
                if index == len(cases) - 1:
                    report = preflight_rule(rule_path)
                    self.assertFalse(report["ok"])
                    self.assertTrue(
                        any(item["code"] == "SELECTOR_INVALID" for item in report["errors"]),
                        report["errors"],
                    )
                else:
                    with self.assertRaises(RuleError):
                        load_rule(rule_path)


class BuildInstallPackageTest(PreflightTestCase):
    def test_hybrid_install_copies_package_files_and_records_digest(self) -> None:
        rule_path, _helper, _data = self.write_hybrid()
        store = TaskStore(self.root / "tasks.db")
        record = BuildRecord(
            build_id="build-hybrid",
            site_key="example.test",
            state="VALIDATING",
            mode="build",
            request={
                "target": {
                    "name": "example.test",
                    "input_url": "https://example.test/",
                    "site_key": "example.test",
                    "domain": "example.test",
                }
            },
        )
        store.create_build(record)
        rules = self.root / "rules"
        manager = BuildManager(
            store,
            self.root / "out",
            rules,
            adapter=object(),
            validator=lambda *args, **kwargs: {},
            max_repair_rounds=0,
        )
        rule_id, version, rule_name, sha256, package_sha256, _summary = (
            manager._install_rule(rule_path, record, {}, {})
        )
        self.assertEqual((rule_id, version), ("package-digest-fixture", "2026.11.29-1"))
        installed = rules / rule_name
        self.assertTrue(installed.is_file())
        for name in ("adapter.py", "helper.py", "data.json"):
            self.assertTrue((installed.parent / name).is_file(), name)
        self.assertEqual(
            load_rule(installed).package_sha256,
            package_sha256,
        )
        self.assertEqual(
            hashlib.sha256(installed.read_bytes()).hexdigest(),
            sha256,
        )
        ledger = store.get_rule_version(rule_id, version)
        assert ledger is not None
        self.assertEqual(ledger.package_sha256, package_sha256)


class ActivationPackageDigestTest(PreflightTestCase):
    def test_activation_rejects_package_hash_mismatch(self) -> None:
        rule_path = self.write_rule("declarative", DECLARATIVE_RULE)
        digest = hashlib.sha256(rule_path.read_bytes()).hexdigest()
        store = TaskStore(self.root / "tasks.db")
        store.create_rule_version(
            RuleVersion(
                rule_id="preflight-fixture",
                rule_version="2026.11.29-1",
                sha256=digest,
                package_sha256="0" * 64,
                path="declarative/rule.yaml",
                status="candidate",
            )
        )
        with self.assertRaises(RuleVersionError):
            store.activate_rule(
                site_key="example.test",
                rule_id="preflight-fixture",
                rule_version="2026.11.29-1",
                sha256=digest,
                package_sha256="1" * 64,
                request_id="activate-package-mismatch",
            )


class WorkerPackageDigestTest(PreflightTestCase):
    def test_worker_rejects_package_change_after_enqueue(self) -> None:
        rule_path, helper, _data = self.write_hybrid()
        task = build_task(
            rule_path=rule_path,
            task_id="package-digest-task",
            task_type="discovery",
            max_urls=1,
            max_products=1,
            max_seconds=5,
            max_attempts=1,
        )
        store = TaskStore(self.root / "tasks.db")
        store.create_task(task)
        helper.write_text('VALUE = "changed"\n', encoding="utf-8")
        store.request_start(task.task_id)
        Worker(store, out_root=self.root / "out", max_tasks=1).run_once()
        record = store.get_task(task.task_id)
        assert record is not None
        self.assertEqual(record.state, "FINISHED")
        self.assertEqual(record.stop_reason, "PLAN_ERROR")
        result = (self.root / "out" / task.task_id / "task-result.json").read_text(
            encoding="utf-8"
        )
        self.assertIn("rule package hash mismatch", result)


class PreflightCliTest(PreflightTestCase):
    def test_cli_prints_json_and_returns_zero(self) -> None:
        rule_path, _helper, _data = self.write_hybrid()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["preflight", "--rule", str(rule_path), "--json"])
        self.assertEqual(code, 0)
        report = json.loads(output.getvalue())
        self.assertTrue(report["ok"])
        self.assertEqual(report["rule_id"], "package-digest-fixture")

    def test_cli_returns_one_for_invalid_selector(self) -> None:
        payload = yaml.safe_load(DECLARATIVE_RULE)
        payload["extract"]["fields"]["name"]["fallbacks"][0]["selector"] = (
            "div:not(:first-of-type)"
        )
        rule_path = self.write_rule(
            "declarative", yaml.safe_dump(payload, sort_keys=False)
        )
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["preflight", "--rule", str(rule_path)])
        self.assertEqual(code, 1)
        self.assertIn(
            "SELECTOR_INVALID",
            f"{stdout.getvalue()}{stderr.getvalue()}",
        )


if __name__ == "__main__":
    unittest.main()
