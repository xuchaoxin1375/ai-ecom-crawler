from __future__ import annotations

import copy
import unittest

import yaml

from ecom_crawler.manual.schema import (
    ManualSchemaError,
    empty_document,
    load_document,
    validate_document,
)

VALID_DOCUMENT = {
    "schema_version": "manual-v0",
    "kind": "manual-experiment",
    "preset": "custom",
    "record": {"mode": "detail", "target_pattern": "^/journal/[a-z0-9-]+$"},
    "fields": {
        "title": {
            "label": "标题",
            "type": "text",
            "required": True,
            "output": "title",
            "sources": [
                {"type": "css_text", "selector": "h1.entry-title"},
                {"type": "xpath_text", "xpath": "//h1[contains(@class,'entry-title')]"},
            ],
            "transforms": [{"op": "trim"}, {"op": "strip_suffix", "value": " | Atelier Nord"}],
        },
        "published_at": {
            "label": "发布时间",
            "type": "date",
            "sources": [{"type": "css_attr", "selector": "time.entry-date", "attr": "datetime"}],
        },
        "source_url": {
            "label": "来源链接",
            "type": "url",
            "required": True,
            "sources": [{"type": "canonical"}],
        },
    },
    "helpers": {
        "_section": {
            "label": "栏目",
            "sources": [{"type": "breadcrumb", "selector": {"css": ".crumb a"}}],
        }
    },
    "output": {"format": "csv"},
}


def codes(doc, *, for_publish: bool = False) -> dict[str, str]:
    return {issue.path: issue.code for issue in validate_document(doc, for_publish=for_publish)}


class ManualSchemaValidTests(unittest.TestCase):
    def test_valid_document_loads_with_defaults_normalized(self) -> None:
        loaded = load_document(copy.deepcopy(VALID_DOCUMENT), for_publish=True)
        fields = loaded.document["fields"]
        self.assertEqual(fields["published_at"]["output"], "published_at")
        self.assertFalse(fields["published_at"]["required"])
        self.assertFalse(fields["published_at"]["multiple"])
        self.assertEqual(loaded.document["output"]["multiple_separator"], "；")
        self.assertNotIn("required", loaded.document["helpers"]["_section"])

    def test_canonical_yaml_round_trips(self) -> None:
        loaded = load_document(copy.deepcopy(VALID_DOCUMENT), for_publish=True)
        parsed = yaml.safe_load(loaded.to_canonical_yaml())
        self.assertEqual(parsed, loaded.document)

    def test_empty_skeleton_is_structurally_valid_draft(self) -> None:
        self.assertEqual(validate_document(empty_document()), [])
        with self.assertRaises(ManualSchemaError):
            load_document(empty_document(), for_publish=True)

    def test_manual_fields_may_use_transforms_unlike_product_fields(self) -> None:
        # Independence from the product TRANSFORMABLE_FIELDS restriction is the
        # point: a user-defined field name must not be rejected here.
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["author"] = {
            "label": "作者",
            "sources": [{"type": "css_text", "selector": ".byline"}],
            "transforms": [{"op": "max_length", "value": 50}],
        }
        self.assertNotIn("fields.author.transforms", codes(doc))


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

    def test_field_and_helper_key_rules(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["Bad-Key"] = {"label": "x", "sources": [{"type": "title"}]}
        doc["fields"]["_hidden"] = {"label": "y", "sources": [{"type": "title"}]}
        doc["helpers"]["section"] = {"label": "z", "sources": [{"type": "title"}]}
        found = codes(doc)
        self.assertEqual(found["fields.Bad-Key"], "INVALID_KEY")
        self.assertEqual(found["fields._hidden"], "INVALID_KEY")
        self.assertEqual(found["helpers.section"], "INVALID_KEY")

    def test_duplicate_output_column_is_rejected(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["published_at"]["output"] = "title"
        self.assertEqual(codes(doc)["fields.published_at.output"], "DUPLICATE_OUTPUT")

    def test_helper_cannot_be_required_or_output(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["helpers"]["_section"]["required"] = True
        doc["helpers"]["_section"]["output"] = "section"
        found = codes(doc)
        self.assertEqual(found["helpers._section.required"], "INVALID_VALUE")
        self.assertEqual(found["helpers._section.output"], "INVALID_VALUE")

    def test_unknown_and_experimental_transforms(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["transforms"] = [{"op": "python_postprocess"}]
        found = codes(doc)
        self.assertEqual(found["fields.title.transforms[0].op"], "EXPERIMENTAL_NOT_IN_P0")
        doc["fields"]["title"]["transforms"] = [{"op": "explode"}]
        self.assertIn("fields.title.transforms", codes(doc))

    def test_invalid_regex_in_transform_is_reported(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["transforms"] = [{"op": "regex_replace", "pattern": "["}]
        self.assertEqual(codes(doc)["fields.title.transforms"], "INVALID_TRANSFORM")

    def test_max_length_parameter_rules(self) -> None:
        for bad in (0, "50", True):
            doc = copy.deepcopy(VALID_DOCUMENT)
            doc["fields"]["title"]["transforms"] = [{"op": "max_length", "value": bad}]
            with self.subTest(value=bad):
                self.assertEqual(codes(doc)["fields.title.transforms"], "INVALID_TRANSFORM")

    def test_source_requirements_and_selector_compilation(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["sources"] = [
            {"type": "css_text"},  # missing selector
            {"type": "css_attr", "selector": "img.cover"},  # missing attr
            {"type": "css_text", "selector": "h1 >>"},  # invalid CSS
            {"type": "xpath_text", "xpath": "//h1["},  # invalid XPath
            {"type": "nope", "selector": "h1"},
            {"type": "compose", "parts": []},
            {"type": "constant"},  # missing value
            {"type": "json_ld", "path": "bad path!"},  # invalid path characters
        ]
        found = codes(doc)
        base = "fields.title.sources"
        self.assertEqual(found[f"{base}[0].selector"], "REQUIRED")
        self.assertEqual(found[f"{base}[1].attr"], "REQUIRED")
        self.assertEqual(found[f"{base}[2].selector"], "INVALID_SELECTOR")
        self.assertEqual(found[f"{base}[3].xpath"], "INVALID_SELECTOR")
        self.assertEqual(found[f"{base}[4].type"], "UNKNOWN_SOURCE_TYPE")
        self.assertEqual(found[f"{base}[5].type"], "UNSUPPORTED_IN_P0")
        self.assertEqual(found[f"{base}[6].value"], "REQUIRED")
        self.assertEqual(found[f"{base}[7].path"], "INVALID_VALUE")

    def test_unknown_source_key_is_rejected(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["sources"] = [{"type": "css_text", "selector": "h1", "timeout": 1}]
        self.assertEqual(codes(doc)["fields.title.sources[0].timeout"], "UNKNOWN_KEY")

    def test_list_mode_and_bad_target_pattern(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["record"] = {"mode": "list", "target_pattern": "["}
        found = codes(doc)
        self.assertEqual(found["record.mode"], "UNSUPPORTED_IN_P0")
        self.assertEqual(found["record.target_pattern"], "INVALID_REGEX")

    def test_publish_requires_sources(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["sources"] = []
        # Draft editing tolerates it; publishing must not.
        self.assertEqual(validate_document(doc), [])
        self.assertEqual(
            codes(doc, for_publish=True)["fields.title.sources"], "REQUIRED"
        )

    def test_invalid_output_format_and_separator(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["output"] = {"format": "xml", "multiple_separator": ""}
        found = codes(doc)
        self.assertEqual(found["output.format"], "INVALID_VALUE")
        self.assertEqual(found["output.multiple_separator"], "INVALID_VALUE")

    def test_non_bool_flags_and_bad_type(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["required"] = "yes"
        doc["fields"]["title"]["type"] = "blob"
        found = codes(doc)
        self.assertEqual(found["fields.title.required"], "INVALID_VALUE")
        self.assertEqual(found["fields.title.type"], "INVALID_VALUE")

    def test_load_document_error_carries_all_issues(self) -> None:
        doc = copy.deepcopy(VALID_DOCUMENT)
        doc["fields"]["title"]["output"] = "Bad Name"
        doc["output"] = {"format": "xml"}
        with self.assertRaises(ManualSchemaError) as ctx:
            load_document(doc)
        paths = {issue.path for issue in ctx.exception.issues}
        self.assertIn("fields.title.output", paths)
        self.assertIn("output.format", paths)


if __name__ == "__main__":
    unittest.main()
