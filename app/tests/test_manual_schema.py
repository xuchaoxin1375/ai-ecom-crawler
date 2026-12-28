from __future__ import annotations

import copy
import unittest

import yaml

from ecom_crawler.manual.plan import (
    COMPILER_VERSION,
    canonical_document_sha256,
    compile_plan,
    compile_plan_yaml,
    with_query_param,
)
from ecom_crawler.manual.schema import (
    MAX_DOCUMENT_BYTES,
    SCHEMA_VERSION,
    ManualSchemaError,
    empty_v1_document,
    load_document,
    load_yaml_document,
    validate_document,
)

VALID_DOCUMENT = {
    "schema_version": SCHEMA_VERSION,
    "kind": "manual-experiment",
    "rule_id": "task-n-1234567890ab",
    "fetch": {"engine": "static"},
    "record": {
        "mode": "rows",
        "selector": "ul.product-grid > li.product-card",
        "key_fields": ["link"],
    },
    "fields": {
        "name": {
            "label": "名称",
            "type": "text",
            "required": True,
            "output": "名称",
            "sources": [
                {"type": "css_text", "selector": ".product-title"},
                {"type": "xpath_text", "xpath": ".//h3"},
            ],
            "transforms": [{"op": "trim"}, {"op": "collapse_whitespace"}],
        },
        "link": {
            "label": "详情链接",
            "type": "url",
            "required": True,
            "output": "链接",
            "sources": [
                {
                    "type": "css_attr",
                    "selector": "a.product-link",
                    "attr": "href",
                    "absolute": True,
                }
            ],
        },
        "price": {
            "label": "现价",
            "type": "number",
            "required": False,
            "output": "现价",
            "sources": [{"type": "css_text", "selector": ".price-now"}],
            "transforms": [
                {"op": "trim"},
                {"op": "regex_replace", "pattern": "[^0-9,.-]", "replacement": ""},
                {"op": "replace_literals", "values": {",": "."}},
            ],
        },
    },
    "advance": {"type": "next_link", "selector": "a[rel='next']"},
    "output": {"format": "csv"},
}


def codes(doc, *, for_publish: bool = False) -> dict[str, str]:
    return {issue.path: issue.code for issue in validate_document(doc, for_publish=for_publish)}


class ManualSchemaValidTests(unittest.TestCase):
    def test_valid_document_loads_with_defaults_normalized(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["fields"]["price"]["output"]
        del doc["fields"]["price"]["required"]
        del doc["fields"]["name"]["transforms"]
        loaded = load_document(doc, for_publish=True)
        fields = loaded.document["fields"]
        self.assertEqual(loaded.schema_version, SCHEMA_VERSION)
        self.assertEqual(fields["name"]["transforms"], [])
        self.assertFalse(fields["price"]["required"])
        self.assertEqual(fields["price"]["output"], "price")
        self.assertEqual(loaded.document["fields"]["link"]["output"], "链接")
        self.assertEqual(loaded.document["advance"], {"type": "next_link", "selector": "a[rel='next']"})

    def test_canonical_yaml_round_trips_and_digest_matches(self) -> None:
        loaded = load_document(copy.deepcopy(VALID_DOCUMENT), for_publish=True)
        parsed = yaml.safe_load(loaded.to_canonical_yaml())
        self.assertEqual(parsed, loaded.document)
        self.assertEqual(
            loaded.sha256,
            canonical_document_sha256(copy.deepcopy(VALID_DOCUMENT), for_publish=True),
        )
        yaml_loaded = load_yaml_document(loaded.to_canonical_yaml(), for_publish=True)
        self.assertEqual(yaml_loaded.document, loaded.document)
        self.assertEqual(yaml_loaded.sha256, loaded.sha256)

    def test_empty_v1_skeleton_is_structurally_valid_draft(self) -> None:
        skeleton = empty_v1_document(rule_id="task-n-1")
        self.assertEqual(validate_document(skeleton), [])
        found = codes(skeleton, for_publish=True)
        self.assertEqual(found["fields"], "REQUIRED")
        self.assertEqual(found["record.selector"], "REQUIRED")
        self.assertEqual(skeleton["advance"], {"type": "none"})
        loaded = load_document(skeleton)
        self.assertEqual(loaded.document["record"], {"mode": "rows"})
        self.assertEqual(loaded.document["fetch"], {"engine": "static"})
        self.assertEqual(loaded.document["advance"], {"type": "none"})

    def test_fetch_record_advance_output_defaults_are_normalized(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["fetch"]
        doc["record"]["mode"] = "rows"
        del doc["advance"]
        del doc["output"]
        loaded = load_document(doc, for_publish=True)
        self.assertEqual(loaded.document["fetch"], {"engine": "static"})
        self.assertEqual(loaded.document["advance"], {"type": "none"})
        self.assertEqual(loaded.document["output"], {"format": "csv"})

    def test_manual_fields_may_use_transforms_unlike_product_fields(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["author"] = {
            "label": "作者",
            "sources": [{"type": "css_text", "selector": ".byline"}],
            "transforms": [{"op": "max_length", "value": 50}],
        }
        self.assertNotIn("fields.author.transforms", codes(doc))

    def test_page_param_advance_defaults(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "page_param"}
        loaded = load_document(doc, for_publish=True)
        self.assertEqual(
            loaded.document["advance"],
            {"type": "page_param", "param": "page", "start": 1},
        )
        doc["advance"] = {"type": "page_param", "param": "p", "start": 0}
        loaded = load_document(doc, for_publish=True)
        self.assertEqual(loaded.document["advance"]["param"], "p")
        self.assertEqual(loaded.document["advance"]["start"], 0)

    def test_next_link_accepts_rel_and_xpath_selector(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "next_link", "rel": "next"}
        self.assertEqual(validate_document(doc, for_publish=True), [])
        loaded = load_document(doc, for_publish=True)
        self.assertEqual(loaded.document["advance"], {"type": "next_link", "rel": "next"})
        doc["advance"] = {"type": "next_link", "selector": {"xpath": "//a[@rel='next']"}}
        self.assertEqual(validate_document(doc, for_publish=True), [])

    def test_record_selector_accepts_xpath_object(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["record"]["selector"] = {"xpath": "//table[@id='list']//tbody/tr"}
        loaded = load_document(doc, for_publish=True)
        self.assertEqual(
            loaded.document["record"]["selector"],
            {"xpath": "//table[@id='list']//tbody/tr"},
        )

    def test_legacy_v0_document_still_loads_through_legacy_dispatch(self) -> None:
        legacy = {
            "schema_version": "manual-v0",
            "kind": "manual-experiment",
            "preset": "custom",
            "record": {"mode": "detail"},
            "fields": {},
            "output": {"format": "csv", "multiple_separator": "；"},
        }
        self.assertEqual(validate_document(legacy), [])
        loaded = load_document(legacy)
        self.assertEqual(loaded.schema_version, "manual-v0")
        self.assertEqual(codes(legacy, for_publish=True)["fields"], "REQUIRED")


class ManualSchemaInvalidTests(unittest.TestCase):
    def test_unknown_top_level_and_wrong_identity(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["surprise"] = 1
        doc["schema_version"] = "1.6"
        doc["kind"] = "declarative"
        found = codes(doc)
        self.assertEqual(found["surprise"], "UNKNOWN_KEY")
        self.assertEqual(found["schema_version"], "INVALID_VALUE")
        self.assertEqual(found["kind"], "INVALID_VALUE")

        v1 = copy.deepcopy(VALID_DOCUMENT)
        v1["preset"] = "custom"
        v1["helpers"] = {}
        found = codes(v1)
        self.assertEqual(found["preset"], "UNKNOWN_KEY")
        self.assertEqual(found["helpers"], "UNKNOWN_KEY")

    def test_rule_id_must_be_task_rule_id(self) -> None:
        for bad in ("manual-abc", "task-", 123, ""):
            doc = copy.deepcopy(VALID_DOCUMENT)
            doc["rule_id"] = bad
            with self.subTest(rule_id=bad):
                self.assertEqual(codes(doc)["rule_id"], "INVALID_VALUE")
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["rule_id"] = "task-n-ff444e03c9a6"
        self.assertEqual(validate_document(doc), [])

    def test_unknown_nested_keys_are_rejected(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fetch"]["timeout_ms"] = 10
        doc["record"]["target_pattern"] = "^/x$"
        doc["fields"]["name"]["multiple"] = True
        doc["fields"]["name"]["sources"][0]["timeout"] = 1
        doc["output"]["multiple_separator"] = "；"
        doc["advance"]["max_pages"] = 3
        found = codes(doc)
        self.assertEqual(found["fetch.timeout_ms"], "UNKNOWN_KEY")
        self.assertEqual(found["record.target_pattern"], "UNKNOWN_KEY")
        self.assertEqual(found["fields.name.multiple"], "UNKNOWN_KEY")
        self.assertEqual(found["fields.name.sources[0].timeout"], "UNKNOWN_KEY")
        self.assertEqual(found["output.multiple_separator"], "UNKNOWN_KEY")
        self.assertEqual(found["advance.max_pages"], "UNKNOWN_KEY")

    def test_field_key_label_type_and_output_rules(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["Bad-Key"] = {"label": "x", "sources": [{"type": "constant", "value": "a"}]}
        doc["fields"]["a" * 41] = {"label": "x", "sources": [{"type": "constant", "value": "a"}]}
        doc["fields"]["_hidden"] = {"label": "x", "sources": [{"type": "constant", "value": "a"}]}
        found = codes(doc)
        self.assertEqual(found["fields.Bad-Key"], "INVALID_KEY")
        self.assertEqual(found["fields." + "a" * 41], "INVALID_KEY")
        self.assertEqual(found["fields._hidden"], "INVALID_KEY")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["label"] = " "
        doc["fields"]["name"]["type"] = "list"
        doc["fields"]["price"]["type"] = 3
        found = codes(doc)
        self.assertEqual(found["fields.name.label"], "REQUIRED")
        self.assertEqual(found["fields.name.type"], "INVALID_VALUE")
        self.assertEqual(found["fields.price.type"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["label"] = "x" * 101
        self.assertEqual(codes(doc)["fields.name.label"], "INVALID_VALUE")

    def test_duplicate_and_invalid_output_columns(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = " 名称 "
        self.assertEqual(codes(doc)["fields.price.output"], "DUPLICATE_OUTPUT")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = ""
        self.assertEqual(codes(doc)["fields.price.output"], "INVALID_VALUE")
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = "x" * 61
        self.assertEqual(codes(doc)["fields.price.output"], "INVALID_VALUE")
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = "现\n价"
        self.assertEqual(codes(doc)["fields.price.output"], "INVALID_VALUE")
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = 3
        self.assertEqual(codes(doc)["fields.price.output"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = "价格（含税）"
        self.assertEqual(validate_document(doc), [])

    def test_non_bool_required_is_rejected(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["required"] = "yes"
        self.assertEqual(codes(doc)["fields.name.required"], "INVALID_VALUE")

    def test_source_requirements_and_selector_compilation(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["sources"] = [
            {"type": "css_text"},
            {"type": "css_attr", "selector": "img.cover"},
            {"type": "css_text", "selector": "h1 >>"},
            {"type": "xpath_text", "xpath": "//h1["},
            {"type": "xpath_text", "xpath": "//h1"},
            {"type": "nope", "selector": "h1"},
            {"type": "compose", "parts": []},
            {"type": "json_ld", "path": "name"},
            {"type": "constant"},
            {"type": "constant", "value": "x" * 1001},
        ]
        found = codes(doc)
        base = "fields.name.sources"
        self.assertEqual(found[f"{base}[0].selector"], "REQUIRED")
        self.assertEqual(found[f"{base}[1].attr"], "REQUIRED")
        self.assertEqual(found[f"{base}[2].selector"], "INVALID_SELECTOR")
        self.assertEqual(found[f"{base}[3].xpath"], "INVALID_SELECTOR")
        self.assertEqual(found[f"{base}[4].xpath"], "INVALID_SELECTOR")
        self.assertEqual(found[f"{base}[5].type"], "UNKNOWN_SOURCE_TYPE")
        self.assertEqual(found[f"{base}[6].type"], "UNSUPPORTED_IN_P0")
        self.assertEqual(found[f"{base}[7].type"], "UNKNOWN_SOURCE_TYPE")
        self.assertEqual(found[f"{base}[8].value"], "REQUIRED")
        self.assertEqual(found[f"{base}[9].value"], "INVALID_VALUE")

    def test_source_attributes_and_exclude_selectors(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["sources"] = [
            {"type": "css_html", "selector": "div", "exclude_selectors": ["script", {"xpath": ".//style"}]},
            {"type": "css_attr", "selector": "a", "attr": "bad attr", "absolute": "yes"},
            {"type": "xpath_html", "xpath": ".//div", "exclude_selectors": "script"},
        ]
        found = codes(doc)
        self.assertEqual(found["fields.name.sources[1].attr"], "INVALID_VALUE")
        self.assertEqual(found["fields.name.sources[1].absolute"], "INVALID_VALUE")
        self.assertEqual(found["fields.name.sources[2].exclude_selectors"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["sources"] = [
            {"type": "css_html", "selector": "div", "exclude_selectors": [{"xpath": "//style"}]}
        ]
        self.assertEqual(
            codes(doc)["fields.name.sources[0].exclude_selectors[0]"], "INVALID_SELECTOR"
        )

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["sources"] = [
            {"type": "css_html", "selector": "div", "exclude_selectors": ["a"] * 11}
        ]
        self.assertEqual(
            codes(doc)["fields.name.sources[0].exclude_selectors"], "INVALID_VALUE"
        )

    def test_unknown_and_experimental_transforms(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["transforms"] = [{"op": "python_postprocess"}]
        found = codes(doc)
        self.assertEqual(found["fields.name.transforms[0].op"], "EXPERIMENTAL_NOT_IN_P0")
        doc["fields"]["name"]["transforms"] = [{"op": "explode"}]
        self.assertIn("fields.name.transforms", codes(doc))
        doc["fields"]["name"]["transforms"] = [{"op": "trim", "extra": 1}]
        self.assertIn("fields.name.transforms", codes(doc))

    def test_invalid_regex_and_parameter_rules(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["transforms"] = [{"op": "regex_replace", "pattern": "["}]
        self.assertEqual(codes(doc)["fields.name.transforms"], "INVALID_TRANSFORM")
        for bad in (0, "50", True):
            doc = copy.deepcopy(VALID_DOCUMENT)
            doc["fields"]["name"]["transforms"] = [{"op": "max_length", "value": bad}]
            with self.subTest(value=bad):
                self.assertEqual(codes(doc)["fields.name.transforms"], "INVALID_TRANSFORM")

    def test_publish_requires_sources_and_record_selector(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"] = {
            "label": "标题",
            "sources": [],
        }
        del doc["fields"]["name"]["sources"]
        self.assertEqual(validate_document(doc), [])
        found = codes(doc, for_publish=True)
        self.assertEqual(found["fields.title.sources"], "REQUIRED")
        self.assertEqual(found["fields.name.sources"], "REQUIRED")

        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["record"]["selector"]
        self.assertEqual(validate_document(doc), [])
        self.assertEqual(codes(doc, for_publish=True)["record.selector"], "REQUIRED")
        doc["record"]["selector"] = ""
        self.assertEqual(codes(doc)["record.selector"], "REQUIRED")

    def test_record_selector_rejects_wrong_forms(self) -> None:
        for bad in ("", "li >>", {"css": "li"}, {"xpath": "//li["}, 3):
            doc = copy.deepcopy(VALID_DOCUMENT)
            doc["record"]["selector"] = bad
            with self.subTest(selector=bad):
                self.assertIn("record.selector", codes(doc))
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["record"]["mode"] = "detail"
        self.assertEqual(codes(doc)["record.mode"], "INVALID_VALUE")

    def test_key_fields_rules(self) -> None:
        cases = [
            (["missing"], "record.key_fields[0]", "UNKNOWN_FIELD"),
            ([], "record.key_fields", "INVALID_VALUE"),
            (["link", "link"], "record.key_fields[1]", "DUPLICATE_KEY"),
            (["link", "name", "price", "x", "y", "z"], "record.key_fields", "INVALID_VALUE"),
            ("link", "record.key_fields", "INVALID_VALUE"),
        ]
        for key_fields, path, code in cases:
            doc = copy.deepcopy(VALID_DOCUMENT)
            doc["record"]["key_fields"] = key_fields
            with self.subTest(key_fields=key_fields):
                self.assertEqual(codes(doc)[path], code)
        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["record"]["key_fields"]
        self.assertEqual(validate_document(doc, for_publish=True), [])

    def test_fetch_rules(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fetch"] = {"engine": "stealth"}
        self.assertEqual(codes(doc)["fetch.engine"], "INVALID_VALUE")
        doc["fetch"] = "browser"
        self.assertEqual(codes(doc)["fetch"], "INVALID_VALUE")
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fetch"] = {"engine": "browser"}
        self.assertEqual(validate_document(doc), [])

    def test_advance_rules(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "load_more"}
        self.assertEqual(codes(doc)["advance.type"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {}
        self.assertEqual(codes(doc)["advance.type"], "REQUIRED")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "none", "selector": "a.next"}
        self.assertEqual(codes(doc)["advance.selector"], "UNKNOWN_KEY")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "next_link"}
        self.assertEqual(validate_document(doc), [])
        self.assertEqual(codes(doc, for_publish=True)["advance.selector"], "REQUIRED")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "next_link", "selector": "a >>"}
        self.assertEqual(codes(doc)["advance.selector"], "INVALID_SELECTOR")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "next_link", "rel": "next link"}
        self.assertEqual(codes(doc)["advance.rel"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "page_param", "param": "bad param", "start": -1}
        found = codes(doc)
        self.assertEqual(found["advance.param"], "INVALID_VALUE")
        self.assertEqual(found["advance.start"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "page_param", "start": True}
        self.assertEqual(codes(doc)["advance.start"], "INVALID_VALUE")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "page_param", "param": "p"}
        self.assertEqual(validate_document(doc, for_publish=True), [])

    def test_output_rules(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["output"] = {"format": "xml"}
        self.assertEqual(codes(doc)["output.format"], "INVALID_VALUE")
        doc["output"] = "csv"
        self.assertEqual(codes(doc)["output"], "INVALID_VALUE")
        doc["output"] = {"format": "json"}
        self.assertEqual(validate_document(doc, for_publish=True), [])

    def test_field_and_source_counts(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        for index in range(51):
            doc["fields"][f"f{index}"] = {
                "label": str(index),
                "sources": [{"type": "constant", "value": "x"}],
            }
        self.assertEqual(codes(doc)["fields"], "TOO_MANY")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["sources"] = [
            {"type": "constant", "value": str(index)} for index in range(11)
        ]
        self.assertEqual(codes(doc)["fields.name.sources"], "TOO_MANY")

        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["transforms"] = [{"op": "trim"} for _ in range(21)]
        self.assertEqual(codes(doc)["fields.name.transforms"], "INVALID_TRANSFORM")

    def test_selector_length_limits(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["name"]["sources"] = [
            {"type": "css_text", "selector": "a" * 1001},
            {"type": "xpath_text", "xpath": ".//" + "a" * 2001},
        ]
        found = codes(doc)
        self.assertEqual(found["fields.name.sources[0].selector"], "INVALID_VALUE")
        self.assertEqual(found["fields.name.sources[1].xpath"], "INVALID_VALUE")

    def test_document_size_limit(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["record"]["key_fields"]
        doc["fields"] = {}
        for index in range(50):
            doc["fields"][f"f{index}"] = {
                "label": str(index),
                "sources": [
                    {"type": "constant", "value": "测" * 1000} for _ in range(10)
                ],
            }
        self.assertGreater(len(yaml.safe_dump(doc, allow_unicode=True).encode("utf-8")), MAX_DOCUMENT_BYTES)
        self.assertEqual(codes(doc)[""], "DOCUMENT_TOO_LARGE")

    def test_load_document_error_carries_all_issues(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["price"]["output"] = "现\n价"
        doc["output"] = {"format": "xml"}
        with self.assertRaises(ManualSchemaError) as ctx:
            load_document(doc)
        paths = {issue.path for issue in ctx.exception.issues}
        self.assertIn("fields.price.output", paths)
        self.assertIn("output.format", paths)

    def test_invalid_yaml_is_reported(self) -> None:
        with self.assertRaises(ManualSchemaError) as ctx:
            load_yaml_document("schema_version: [\n")
        self.assertEqual(ctx.exception.issues[0].code, "INVALID_YAML")


class PlanCompileTests(unittest.TestCase):
    def test_compile_plan_preserves_field_order_and_digest(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["fields"]["price"]["output"]
        loaded = load_document(doc, for_publish=True)
        plan = compile_plan(doc, for_publish=True)
        self.assertEqual(plan.compiler_version, COMPILER_VERSION)
        self.assertEqual(plan.rule_id, "task-n-1234567890ab")
        self.assertEqual(plan.schema_version, SCHEMA_VERSION)
        self.assertEqual(plan.kind, "manual-experiment")
        self.assertEqual(plan.fetch_engine, "static")
        self.assertEqual(plan.record_selector, "ul.product-grid > li.product-card")
        self.assertEqual(plan.field_keys, ("name", "link", "price"))
        self.assertEqual(plan.columns, ("名称", "链接", "price"))
        self.assertEqual(plan.key_fields, ("link",))
        self.assertEqual(plan.output_format, "csv")
        self.assertEqual(plan.advance.type, "next_link")
        self.assertEqual(plan.advance.selector, "a[rel='next']")
        self.assertEqual(plan.document_sha256, loaded.sha256)
        self.assertEqual(plan.canonical_yaml, loaded.to_canonical_yaml())
        self.assertEqual(plan.field("price").sources[0].type, "css_text")
        self.assertEqual(plan.field("price").transforms[-1]["op"], "replace_literals")
        self.assertEqual(
            canonical_document_sha256(doc, for_publish=True), plan.document_sha256
        )
        yaml_plan = compile_plan_yaml(loaded.to_canonical_yaml(), for_publish=True)
        self.assertEqual(yaml_plan.document_sha256, plan.document_sha256)
        self.assertEqual(yaml_plan.columns, plan.columns)

    def test_default_key_fields_first_url_else_all_fields(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        del doc["record"]["key_fields"]
        plan = compile_plan(doc, for_publish=False)
        self.assertEqual(plan.key_fields, ("link",))

        doc["fields"]["link"]["type"] = "text"
        doc["fields"]["link"]["sources"] = [{"type": "css_text", "selector": "a"}]
        plan = compile_plan(doc, for_publish=False)
        self.assertEqual(plan.key_fields, ("name", "link", "price"))

    def test_structural_compile_allows_incomplete_draft(self) -> None:
        plan = compile_plan(empty_v1_document(rule_id="task-n-1"))
        self.assertIsNone(plan.record_selector)
        self.assertEqual(plan.fields, ())
        self.assertEqual(plan.columns, ())
        self.assertEqual(plan.key_fields, ())
        with self.assertRaises(ManualSchemaError) as ctx:
            compile_plan(empty_v1_document(rule_id="task-n-1"), for_publish=True)
        paths = {issue.path for issue in ctx.exception.issues}
        self.assertIn("fields", paths)
        self.assertIn("record.selector", paths)

    def test_compile_rejects_non_v1_document(self) -> None:
        legacy = {
            "schema_version": "manual-v0",
            "kind": "manual-experiment",
            "preset": "custom",
            "record": {"mode": "detail"},
            "fields": {},
            "output": {"format": "csv"},
        }
        with self.assertRaises(ManualSchemaError) as ctx:
            compile_plan(legacy)
        self.assertEqual(ctx.exception.issues[0].path, "schema_version")

    def test_with_query_param_and_page_param_url(self) -> None:
        self.assertEqual(
            with_query_param("https://shop.test/list?sort=asc&page=1#frag", "page", 2),
            "https://shop.test/list?sort=asc&page=2",
        )
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["advance"] = {"type": "page_param", "param": "p", "start": 3}
        plan = compile_plan(doc)
        self.assertEqual(
            plan.next_page_param_url("https://shop.test/list?sort=asc"),
            "https://shop.test/list?sort=asc&p=4",
        )
        self.assertEqual(
            plan.next_page_param_url("https://shop.test/list?sort=asc", 7),
            "https://shop.test/list?sort=asc&p=8",
        )
        doc["advance"] = {"type": "none"}
        self.assertIsNone(compile_plan(doc).next_page_param_url("https://shop.test/list"))


if __name__ == "__main__":
    unittest.main()
