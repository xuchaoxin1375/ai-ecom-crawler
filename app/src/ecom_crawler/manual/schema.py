"""Manual collector document schema (``manual-v1`` plus legacy ``manual-v0``).

``manual-v1`` is the list-row schema described in docs/127 and SPEC-127B.
It is deliberately separate from the product rule schema in
``runtime/rule.py``: product validation (fixed fields, ``validate_product``,
TRANSFORMABLE_FIELDS) must not be widened to accommodate user-defined fields.

Two validation levels exist for both versions:

- structural (default): safe to save as a draft while the user is mid-edit
  (empty field list / missing sources / unfinished advance are allowed);
- publish (``for_publish=True``): completeness rules enforced before a draft
  may become a candidate rule version.

``manual-v0`` is the legacy detail-page draft line. Its validator and loader
remain available so already stored drafts can be read, but new code compiles
only ``manual-v1`` plans (see ``manual.plan``). Transforms validation reuses
``executor.transforms.validate_transforms`` (the operator/parameter rules)
without the product field restriction.
"""

from __future__ import annotations

import copy
import hashlib
import re
from dataclasses import dataclass
from typing import Any

import yaml
from lxml import etree
from lxml.cssselect import CSSSelector, SelectorError

from ecom_crawler.executor.errors import PlanError
from ecom_crawler.executor.transforms import validate_transforms

SCHEMA_VERSION = "manual-v1"
SCHEMA_KIND = "manual-experiment"
LEGACY_SCHEMA_VERSION = "manual-v0"
PRESETS = frozenset({"custom", "article", "product"})
FIELD_TYPES = frozenset({"text", "number", "date", "url", "html", "list"})
V1_FIELD_TYPES = frozenset({"text", "number", "date", "url", "html"})
OUTPUT_FORMATS = frozenset({"csv", "json"})
DEFAULT_MULTIPLE_SEPARATOR = "；"

MAX_FIELDS = 50
MAX_HELPERS = 20
MAX_SOURCES = 10
MAX_TRANSFORMS = 20
MAX_LABEL_LENGTH = 100
MAX_SELECTOR_LENGTH = 1000
MAX_XPATH_LENGTH = 2000
MAX_PATTERN_LENGTH = 500
MAX_TARGET_PATTERN_LENGTH = 200
MAX_FIELD_KEY_LENGTH = 40
MAX_OUTPUT_LENGTH = 60
MAX_KEY_FIELDS = 5
MAX_DOCUMENT_BYTES = 256 * 1024

_FIELD_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_HELPER_KEY_RE = re.compile(r"^_[a-z][a-z0-9_]*$")
_OUTPUT_KEY_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_RULE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
_ATTR_RE = re.compile(r"^[a-zA-Z][a-zA-Z0-9_-]*$")
_JSON_PATH_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")

# Source type -> (allowed extra keys in declaration order, required keys).
SOURCE_SPECS: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
    "css_text": (("selector",), frozenset({"selector"})),
    "css_html": (("selector", "exclude_selectors"), frozenset({"selector"})),
    "css_attr": (("selector", "attr", "absolute"), frozenset({"selector", "attr"})),
    "xpath_text": (("xpath",), frozenset({"xpath"})),
    "xpath_html": (("xpath", "exclude_selectors"), frozenset({"xpath"})),
    "xpath_attr": (("xpath", "attr", "absolute"), frozenset({"xpath", "attr"})),
    "json_ld": (("path",), frozenset({"path"})),
    "title": ((), frozenset()),
    "breadcrumb": (("selector", "drop_last", "exclude"), frozenset({"selector"})),
    "canonical": ((), frozenset()),
    "constant": (("value",), frozenset({"value"})),
}
# Recognised engine source types that manual-v0 deliberately does not accept in P0.
UNSUPPORTED_SOURCE_TYPES = frozenset({"compose", "option_groups", "price_pair", "regex", "between"})
EXPERIMENTAL_OPS = frozenset(
    {
        "python_postprocess",
        "http_request",
        "ai_extract",
        "random_insert",
        "field_ref",
        "default_if_empty",
        "map_values",
        "html_fragment",
        "json_path",
        "unicode_unescape",
    }
)

_TOP_LEVEL_KEYS = frozenset(
    {"schema_version", "kind", "rule_id", "preset", "record", "site", "fields", "helpers", "output"}
)
_FIELD_KEYS = frozenset({"label", "type", "required", "multiple", "output", "sources", "transforms"})
_HELPER_KEYS = frozenset({"label", "type", "sources", "transforms"})
_RECORD_KEYS = frozenset({"mode", "target_pattern"})
_SITE_KEYS = ("allowed_origins", "allowed_path_prefixes", "entry_urls")
_OUTPUT_KEYS = frozenset({"format", "multiple_separator"})

# -- manual-v1 schema ---------------------------------------------------------
V1_TOP_LEVEL_KEYS = frozenset(
    {"schema_version", "kind", "rule_id", "fetch", "record", "fields", "advance", "output"}
)
V1_FIELD_KEYS = frozenset({"label", "type", "required", "output", "sources", "transforms"})
V1_RECORD_KEYS = frozenset({"mode", "selector", "key_fields"})
V1_FETCH_KEYS = frozenset({"engine"})
V1_ADVANCE_KEYS = frozenset({"type", "selector", "rel", "param", "start"})
V1_OUTPUT_KEYS = frozenset({"format"})
V1_FETCH_ENGINES = frozenset({"static", "browser"})
V1_ADVANCE_TYPES = frozenset({"none", "next_link", "page_param"})
V1_SOURCE_SPECS: dict[str, tuple[tuple[str, ...], frozenset[str]]] = {
    "css_text": (("selector",), frozenset({"selector"})),
    "css_html": (("selector", "exclude_selectors"), frozenset({"selector"})),
    "css_attr": (("selector", "attr", "absolute"), frozenset({"selector", "attr"})),
    "xpath_text": (("xpath",), frozenset({"xpath"})),
    "xpath_html": (("xpath", "exclude_selectors"), frozenset({"xpath"})),
    "xpath_attr": (("xpath", "attr", "absolute"), frozenset({"xpath", "attr"})),
    "constant": (("value",), frozenset({"value"})),
}
V1_RULE_ID_RE = re.compile(r"^task-[a-z0-9][a-z0-9_-]{0,79}$")
_REL_TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass(frozen=True)
class SchemaIssue:
    path: str
    code: str
    message: str

    def __str__(self) -> str:
        return f"{self.path} [{self.code}] {self.message}" if self.path else f"[{self.code}] {self.message}"


class ManualSchemaError(ValueError):
    """Raised by :func:`load_document`; carries every collected issue."""

    def __init__(self, issues: list[SchemaIssue]) -> None:
        self.issues: tuple[SchemaIssue, ...] = tuple(issues)
        preview = "; ".join(str(i) for i in self.issues[:5])
        super().__init__(f"invalid manual document ({len(self.issues)} issue(s)): {preview}")


@dataclass(frozen=True)
class ManualDocument:
    """A validated, normalized manual document ready to store or publish."""

    document: dict[str, Any]

    @property
    def schema_version(self) -> str:
        return str(self.document.get("schema_version") or "")

    @property
    def fields(self) -> dict[str, Any]:
        return self.document.get("fields") or {}

    @property
    def helpers(self) -> dict[str, Any]:
        return self.document.get("helpers") or {}

    @property
    def output_format(self) -> str:
        return (self.document.get("output") or {}).get("format", "csv")

    @property
    def multiple_separator(self) -> str:
        return (self.document.get("output") or {}).get(
            "multiple_separator", DEFAULT_MULTIPLE_SEPARATOR
        )

    def to_canonical_yaml(self) -> str:
        return yaml.safe_dump(
            self.document, sort_keys=False, allow_unicode=True, width=4096
        )

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.to_canonical_yaml().encode("utf-8")).hexdigest()


def empty_document(*, preset: str = "custom", rule_id: str | None = None) -> dict[str, Any]:
    """Skeleton for a legacy manual-v0 draft. Kept until the draft service migrates."""
    doc: dict[str, Any] = {
        "schema_version": LEGACY_SCHEMA_VERSION,
        "kind": SCHEMA_KIND,
        "preset": preset,
        "record": {"mode": "detail"},
        "fields": {},
        "output": {"format": "csv", "multiple_separator": DEFAULT_MULTIPLE_SEPARATOR},
    }
    if rule_id:
        doc["rule_id"] = rule_id
    return doc


def empty_v1_document(*, rule_id: str | None = None) -> dict[str, Any]:
    """Skeleton for a new manual-v1 draft. Structurally valid, not publishable yet."""
    doc: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": SCHEMA_KIND,
    }
    if rule_id:
        doc["rule_id"] = rule_id
    doc.update(
        {
            "fetch": {"engine": "static"},
            "record": {"mode": "rows"},
            "fields": {},
            "advance": {"type": "none"},
            "output": {"format": "csv"},
        }
    )
    return doc


def validate_document(doc: Any, *, for_publish: bool = False) -> list[SchemaIssue]:
    """Collect all schema issues without raising. See module docstring for levels."""
    if isinstance(doc, dict) and doc.get("schema_version") == LEGACY_SCHEMA_VERSION:
        validator: _Validator | _V1Validator = _Validator(for_publish=for_publish)
        validator.run(doc)
        return validator.issues
    v1_validator = _V1Validator(for_publish=for_publish)
    v1_validator.run(doc)
    issues = v1_validator.issues
    if not issues and isinstance(doc, dict) and doc.get("schema_version") == SCHEMA_VERSION:
        normalized = _normalize_v1(doc)
        encoded = yaml.safe_dump(
            normalized, sort_keys=False, allow_unicode=True, width=4096
        ).encode("utf-8")
        if len(encoded) > MAX_DOCUMENT_BYTES:
            issues.append(
                SchemaIssue(
                    "",
                    "DOCUMENT_TOO_LARGE",
                    f"serialized document exceeds {MAX_DOCUMENT_BYTES} bytes",
                )
            )
    return issues


def load_document(doc: Any, *, for_publish: bool = False) -> ManualDocument:
    issues = validate_document(doc, for_publish=for_publish)
    if issues:
        raise ManualSchemaError(issues)
    if isinstance(doc, dict) and doc.get("schema_version") == LEGACY_SCHEMA_VERSION:
        return ManualDocument(_normalize(doc))
    return ManualDocument(_normalize_v1(doc))


def load_yaml_document(text: str, *, for_publish: bool = False) -> ManualDocument:
    """Parse one YAML document and validate it through :func:`load_document`."""
    try:
        parsed = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ManualSchemaError(
            [SchemaIssue("", "INVALID_YAML", f"invalid YAML: {exc}")]
        ) from exc
    return load_document(parsed, for_publish=for_publish)


class _Validator:
    def __init__(self, *, for_publish: bool) -> None:
        self.for_publish = for_publish
        self.issues: list[SchemaIssue] = []
        self._seen_outputs: dict[str, str] = {}

    def add(self, path: str, code: str, message: str) -> None:
        self.issues.append(SchemaIssue(path, code, message))

    # -- top level ---------------------------------------------------------
    def run(self, doc: Any) -> None:
        if not isinstance(doc, dict):
            self.add("", "INVALID_VALUE", "document must be an object")
            return
        for key in doc:
            if key not in _TOP_LEVEL_KEYS:
                self.add(str(key), "UNKNOWN_KEY", f"unknown top-level key {key!r}")
        if doc.get("schema_version") != LEGACY_SCHEMA_VERSION:
            self.add(
                "schema_version",
                "INVALID_VALUE",
                f"schema_version must be {LEGACY_SCHEMA_VERSION!r}",
            )
        if doc.get("kind") != SCHEMA_KIND:
            self.add("kind", "INVALID_VALUE", f"kind must be {SCHEMA_KIND!r}")
        rule_id = doc.get("rule_id")
        if rule_id is not None and (
            not isinstance(rule_id, str) or not _RULE_ID_RE.match(rule_id)
        ):
            self.add("rule_id", "INVALID_VALUE", "rule_id must match ^[a-z0-9][a-z0-9_-]{0,63}$")
        preset = doc.get("preset", "custom")
        if preset not in PRESETS:
            self.add("preset", "INVALID_VALUE", f"preset must be one of {sorted(PRESETS)}")
        self._record(doc.get("record"))
        self._site(doc.get("site"))
        self._fields(doc.get("fields"))
        self._helpers(doc.get("helpers"))
        self._output(doc.get("output"))

    def _record(self, record: Any) -> None:
        if record is None:
            if self.for_publish:
                self.add("record", "REQUIRED", "record is required for publishing")
            return
        if not isinstance(record, dict):
            self.add("record", "INVALID_VALUE", "record must be an object")
            return
        for key in record:
            if key not in _RECORD_KEYS:
                self.add(f"record.{key}", "UNKNOWN_KEY", f"unknown record key {key!r}")
        mode = record.get("mode", "detail")
        if mode == "list":
            self.add("record.mode", "UNSUPPORTED_IN_P0", "multi-record (list) mode is a later slice (P1)")
        elif mode != "detail":
            self.add("record.mode", "INVALID_VALUE", "record.mode must be 'detail' in P0")
        pattern = record.get("target_pattern")
        if pattern is not None:
            if not isinstance(pattern, str) or len(pattern) > MAX_TARGET_PATTERN_LENGTH:
                self.add("record.target_pattern", "INVALID_VALUE", "target_pattern must be a string of at most 200 characters")
            else:
                try:
                    re.compile(pattern)
                except re.error as exc:
                    self.add("record.target_pattern", "INVALID_REGEX", f"invalid regular expression: {exc}")

    def _site(self, site: Any) -> None:
        if site is None:
            return
        if not isinstance(site, dict):
            self.add("site", "INVALID_VALUE", "site must be an object")
            return
        for key in site:
            if key not in _SITE_KEYS:
                self.add(f"site.{key}", "UNKNOWN_KEY", f"unknown site key {key!r}")
        for key in _SITE_KEYS:
            value = site.get(key)
            if value is None:
                continue
            if not isinstance(value, list) or len(value) > 20:
                self.add(f"site.{key}", "INVALID_VALUE", f"site.{key} must be a list of at most 20 strings")
                continue
            for index, item in enumerate(value):
                if not isinstance(item, str) or not item or len(item) > 500:
                    self.add(f"site.{key}[{index}]", "INVALID_VALUE", "entries must be non-empty strings of at most 500 characters")

    # -- fields & helpers ---------------------------------------------------
    def _check_label(self, definition: dict[str, Any], path: str) -> None:
        label = definition.get("label")
        if not isinstance(label, str) or not label.strip():
            self.add(f"{path}.label", "REQUIRED", "label is required and must be a non-empty string")
        elif len(label) > MAX_LABEL_LENGTH:
            self.add(f"{path}.label", "INVALID_VALUE", f"label supports at most {MAX_LABEL_LENGTH} characters")

    def _check_type(self, definition: dict[str, Any], path: str) -> None:
        value = definition.get("type", "text")
        if value not in FIELD_TYPES:
            self.add(f"{path}.type", "INVALID_VALUE", f"type must be one of {sorted(FIELD_TYPES)}")

    def _check_bool(self, definition: dict[str, Any], key: str, path: str) -> None:
        if key in definition and not isinstance(definition[key], bool):
            self.add(f"{path}.{key}", "INVALID_VALUE", f"{key} must be a boolean")

    def _fields(self, fields: Any) -> None:
        if fields is None:
            fields = {}
        if not isinstance(fields, dict):
            self.add("fields", "INVALID_VALUE", "fields must be an object")
            return
        if len(fields) > MAX_FIELDS:
            self.add("fields", "TOO_MANY", f"at most {MAX_FIELDS} fields are supported")
        if self.for_publish and not fields:
            self.add("fields", "REQUIRED", "at least one output field is required for publishing")
        for key, definition in fields.items():
            path = f"fields.{key}"
            if not isinstance(key, str) or not _FIELD_KEY_RE.match(key):
                self.add(path, "INVALID_KEY", "field key must match ^[a-z][a-z0-9_]*$ (use helpers for _-prefixed names)")
            if not isinstance(definition, dict):
                self.add(path, "INVALID_VALUE", "field definition must be an object")
                continue
            for extra in definition:
                if extra not in _FIELD_KEYS:
                    self.add(f"{path}.{extra}", "UNKNOWN_KEY", f"unknown field key {extra!r}")
            self._check_label(definition, path)
            self._check_type(definition, path)
            self._check_bool(definition, "required", path)
            self._check_bool(definition, "multiple", path)
            output = definition.get("output", key)
            if not isinstance(output, str) or not _OUTPUT_KEY_RE.match(output):
                self.add(f"{path}.output", "INVALID_VALUE", "output column must match ^[a-z][a-z0-9_]*$")
            elif output in self._seen_outputs:
                self.add(
                    f"{path}.output",
                    "DUPLICATE_OUTPUT",
                    f"output column {output!r} is also used by field {self._seen_outputs[output]!r}",
                )
            else:
                self._seen_outputs[output] = str(key)
            self._sources(definition.get("sources"), f"{path}.sources")
            self._transforms(definition.get("transforms"), f"{path}.transforms")

    def _helpers(self, helpers: Any) -> None:
        if helpers is None:
            return
        if not isinstance(helpers, dict):
            self.add("helpers", "INVALID_VALUE", "helpers must be an object")
            return
        if len(helpers) > MAX_HELPERS:
            self.add("helpers", "TOO_MANY", f"at most {MAX_HELPERS} helpers are supported")
        for key, definition in helpers.items():
            path = f"helpers.{key}"
            if not isinstance(key, str) or not _HELPER_KEY_RE.match(key):
                self.add(path, "INVALID_KEY", "helper key must match ^_[a-z][a-z0-9_]*$")
            if not isinstance(definition, dict):
                self.add(path, "INVALID_VALUE", "helper definition must be an object")
                continue
            for extra in definition:
                if extra in {"required", "multiple", "output"}:
                    self.add(f"{path}.{extra}", "INVALID_VALUE", "helpers cannot declare required/multiple/output")
                elif extra not in _HELPER_KEYS:
                    self.add(f"{path}.{extra}", "UNKNOWN_KEY", f"unknown helper key {extra!r}")
            self._check_label(definition, path)
            self._check_type(definition, path)
            self._sources(definition.get("sources"), f"{path}.sources")
            self._transforms(definition.get("transforms"), f"{path}.transforms")

    # -- sources -------------------------------------------------------------
    def _sources(self, sources: Any, path: str) -> None:
        if sources is None:
            if self.for_publish:
                self.add(path, "REQUIRED", "at least one source is required for publishing")
            return
        if not isinstance(sources, list):
            self.add(path, "INVALID_VALUE", "sources must be a list")
            return
        if len(sources) > MAX_SOURCES:
            self.add(path, "TOO_MANY", f"at most {MAX_SOURCES} sources per field are supported")
        if self.for_publish and not sources:
            self.add(path, "REQUIRED", "at least one source is required for publishing")
        for index, source in enumerate(sources):
            self._source(source, f"{path}[{index}]")

    def _source(self, source: Any, path: str) -> None:
        if not isinstance(source, dict):
            self.add(path, "INVALID_VALUE", "source must be an object")
            return
        stype = source.get("type")
        if not isinstance(stype, str) or not stype:
            self.add(f"{path}.type", "REQUIRED", "source type is required")
            return
        if stype in UNSUPPORTED_SOURCE_TYPES:
            self.add(f"{path}.type", "UNSUPPORTED_IN_P0", f"source type {stype!r} is not supported in P0")
            return
        if stype not in SOURCE_SPECS:
            self.add(f"{path}.type", "UNKNOWN_SOURCE_TYPE", f"unknown source type {stype!r}")
            return
        allowed, required = SOURCE_SPECS[stype]
        for key in source:
            if key != "type" and key not in allowed:
                self.add(f"{path}.{key}", "UNKNOWN_KEY", f"unknown {stype} source key {key!r}")
        for key in sorted(required):
            if key not in source:
                self.add(f"{path}.{key}", "REQUIRED", f"{stype} source requires {key!r}")
        if stype in {"css_text", "css_html", "css_attr"}:
            self._check_css(source.get("selector"), f"{path}.selector")
        if stype.startswith("xpath_"):
            self._check_xpath(source.get("xpath"), f"{path}.xpath")
        if "attr" in allowed and "attr" in source:
            attr = source["attr"]
            if not isinstance(attr, str) or not _ATTR_RE.match(attr):
                self.add(f"{path}.attr", "INVALID_VALUE", "attr must be a valid attribute name")
        if "absolute" in allowed and "absolute" in source and not isinstance(source["absolute"], bool):
            self.add(f"{path}.absolute", "INVALID_VALUE", "absolute must be a boolean")
        if "exclude_selectors" in allowed and "exclude_selectors" in source:
            self._check_selector_list(source["exclude_selectors"], f"{path}.exclude_selectors")
        if stype == "json_ld" and "path" in source:
            value = source["path"]
            if not isinstance(value, str) or not value or len(value) > 200 or not _JSON_PATH_RE.match(value):
                self.add(f"{path}.path", "INVALID_VALUE", "json_ld path must be a dotted identifier path of at most 200 characters")
        if stype == "breadcrumb":
            if "selector" in source:
                self._check_unified_selector(source["selector"], f"{path}.selector")
            if "drop_last" in source and not isinstance(source["drop_last"], bool):
                self.add(f"{path}.drop_last", "INVALID_VALUE", "drop_last must be a boolean")
            exclude = source.get("exclude")
            if exclude is not None and (
                not isinstance(exclude, list) or len(exclude) > 20 or not all(isinstance(x, str) and x for x in exclude)
            ):
                self.add(f"{path}.exclude", "INVALID_VALUE", "exclude must be a list of at most 20 non-empty strings")
        if stype == "constant" and "value" in source:
            value = source["value"]
            if not isinstance(value, str) or len(value) > MAX_SELECTOR_LENGTH:
                self.add(f"{path}.value", "INVALID_VALUE", f"constant value must be a string of at most {MAX_SELECTOR_LENGTH} characters")

    def _check_css(self, value: Any, path: str) -> None:
        if not isinstance(value, str) or not value.strip():
            self.add(path, "REQUIRED", "selector is required")
            return
        if len(value) > MAX_SELECTOR_LENGTH:
            self.add(path, "INVALID_VALUE", f"selector supports at most {MAX_SELECTOR_LENGTH} characters")
            return
        try:
            CSSSelector(value)
        except (SelectorError, ValueError) as exc:
            self.add(path, "INVALID_SELECTOR", f"invalid CSS selector: {exc}")

    def _check_xpath(self, value: Any, path: str) -> None:
        if not isinstance(value, str) or not value.strip():
            self.add(path, "REQUIRED", "xpath is required")
            return
        if len(value) > MAX_XPATH_LENGTH:
            self.add(path, "INVALID_VALUE", f"xpath supports at most {MAX_XPATH_LENGTH} characters")
            return
        try:
            etree.XPath(value)
        except etree.XPathSyntaxError as exc:
            self.add(path, "INVALID_SELECTOR", f"invalid XPath expression: {exc}")

    def _check_unified_selector(self, value: Any, path: str) -> None:
        if isinstance(value, str):
            self._check_css(value, path)
            return
        if isinstance(value, dict) and len(value) == 1:
            kind, inner = next(iter(value.items()))
            if kind == "css":
                self._check_css(inner, path)
                return
            if kind == "xpath":
                self._check_xpath(inner, path)
                return
        self.add(path, "INVALID_VALUE", "selector must be a CSS string or a single-key {css|xpath} object")

    def _check_selector_list(self, value: Any, path: str) -> None:
        if not isinstance(value, list) or len(value) > 10:
            self.add(path, "INVALID_VALUE", "exclude_selectors must be a list of at most 10 selectors")
            return
        for index, item in enumerate(value):
            self._check_unified_selector(item, f"{path}[{index}]")

    # -- transforms & output --------------------------------------------------
    def _transforms(self, transforms: Any, path: str) -> None:
        if transforms is None:
            return
        if isinstance(transforms, list):
            for index, item in enumerate(transforms):
                if isinstance(item, dict) and item.get("op") in EXPERIMENTAL_OPS:
                    self.add(
                        f"{path}[{index}].op",
                        "EXPERIMENTAL_NOT_IN_P0",
                        f"transform {item.get('op')!r} is experimental and not available in P0",
                    )
        try:
            validate_transforms(transforms, path)
        except PlanError as exc:
            self.add(path, "INVALID_TRANSFORM", str(exc))

    def _output(self, output: Any) -> None:
        if output is None:
            return
        if not isinstance(output, dict):
            self.add("output", "INVALID_VALUE", "output must be an object")
            return
        for key in output:
            if key not in _OUTPUT_KEYS:
                self.add(f"output.{key}", "UNKNOWN_KEY", f"unknown output key {key!r}")
        fmt = output.get("format", "csv")
        if fmt not in OUTPUT_FORMATS:
            self.add("output.format", "INVALID_VALUE", f"format must be one of {sorted(OUTPUT_FORMATS)}")
        separator = output.get("multiple_separator", DEFAULT_MULTIPLE_SEPARATOR)
        if not isinstance(separator, str) or not separator or len(separator) > 10:
            self.add("output.multiple_separator", "INVALID_VALUE", "multiple_separator must be a string of 1-10 characters")


def _normalize_source(source: dict[str, Any]) -> dict[str, Any]:
    stype = source["type"]
    allowed, _ = SOURCE_SPECS[stype]
    normalized: dict[str, Any] = {"type": stype}
    for key in allowed:
        if key in source:
            normalized[key] = copy.deepcopy(source[key])
    return normalized


def _normalize_field(key: str, definition: dict[str, Any], *, helper: bool) -> dict[str, Any]:
    normalized: dict[str, Any] = {
        "label": str(definition.get("label", "")).strip(),
        "type": definition.get("type", "text"),
    }
    if not helper:
        normalized["required"] = bool(definition.get("required", False))
        normalized["multiple"] = bool(definition.get("multiple", False))
        normalized["output"] = definition.get("output", key)
    normalized["sources"] = [_normalize_source(s) for s in definition.get("sources") or []]
    normalized["transforms"] = copy.deepcopy(definition.get("transforms") or [])
    return normalized


def _normalize(doc: dict[str, Any]) -> dict[str, Any]:
    """Build the canonical legacy manual-v0 document. Assumes validation passed."""
    normalized: dict[str, Any] = {
        "schema_version": LEGACY_SCHEMA_VERSION,
        "kind": SCHEMA_KIND,
    }
    if doc.get("rule_id"):
        normalized["rule_id"] = doc["rule_id"]
    normalized["preset"] = doc.get("preset", "custom")
    record_in = doc.get("record") or {}
    record: dict[str, Any] = {"mode": "detail"}
    if record_in.get("target_pattern"):
        record["target_pattern"] = record_in["target_pattern"]
    normalized["record"] = record
    site_in = doc.get("site") or {}
    site = {key: copy.deepcopy(site_in[key]) for key in _SITE_KEYS if key in site_in}
    if site:
        normalized["site"] = site
    normalized["fields"] = {
        key: _normalize_field(key, definition, helper=False)
        for key, definition in (doc.get("fields") or {}).items()
    }
    helpers_in = doc.get("helpers") or {}
    if helpers_in:
        normalized["helpers"] = {
            key: _normalize_field(key, definition, helper=True)
            for key, definition in helpers_in.items()
        }
    else:
        normalized["helpers"] = {}
    output_in = doc.get("output") or {}
    normalized["output"] = {
        "format": output_in.get("format", "csv"),
        "multiple_separator": output_in.get("multiple_separator", DEFAULT_MULTIPLE_SEPARATOR),
    }
    return normalized


# -- manual-v1 validation -----------------------------------------------------
class _V1Validator:
    def __init__(self, *, for_publish: bool) -> None:
        self.for_publish = for_publish
        self.issues: list[SchemaIssue] = []
        self._seen_outputs: dict[str, str] = {}

    def add(self, path: str, code: str, message: str) -> None:
        self.issues.append(SchemaIssue(path, code, message))

    def run(self, doc: Any) -> None:
        if not isinstance(doc, dict):
            self.add("", "INVALID_VALUE", "document must be an object")
            return
        for key in doc:
            if key not in V1_TOP_LEVEL_KEYS:
                self.add(str(key), "UNKNOWN_KEY", f"unknown top-level key {key!r}")
        if doc.get("schema_version") != SCHEMA_VERSION:
            self.add(
                "schema_version",
                "INVALID_VALUE",
                f"schema_version must be {SCHEMA_VERSION!r}",
            )
        if doc.get("kind") != SCHEMA_KIND:
            self.add("kind", "INVALID_VALUE", f"kind must be {SCHEMA_KIND!r}")
        rule_id = doc.get("rule_id")
        if rule_id is None:
            if self.for_publish:
                self.add("rule_id", "REQUIRED", "rule_id is required for publishing")
        elif not isinstance(rule_id, str) or not V1_RULE_ID_RE.match(rule_id):
            self.add(
                "rule_id",
                "INVALID_VALUE",
                "rule_id must be the task rule id (task-<node_id>)",
            )
        self._fetch(doc.get("fetch"))
        self._record(doc.get("record"), doc.get("fields"))
        self._fields(doc.get("fields"))
        self._advance(doc.get("advance"))
        self._output(doc.get("output"))

    # -- fetch / record / output ---------------------------------------------
    def _fetch(self, fetch: Any) -> None:
        if fetch is None:
            return
        if not isinstance(fetch, dict):
            self.add("fetch", "INVALID_VALUE", "fetch must be an object")
            return
        for key in fetch:
            if key not in V1_FETCH_KEYS:
                self.add(f"fetch.{key}", "UNKNOWN_KEY", f"unknown fetch key {key!r}")
        engine = fetch.get("engine", "static")
        if not isinstance(engine, str) or engine not in V1_FETCH_ENGINES:
            self.add(
                "fetch.engine",
                "INVALID_VALUE",
                f"fetch.engine must be one of {sorted(V1_FETCH_ENGINES)}",
            )

    def _record(self, record: Any, fields: Any) -> None:
        if record is None:
            if self.for_publish:
                self.add("record", "REQUIRED", "record is required for publishing")
            return
        if not isinstance(record, dict):
            self.add("record", "INVALID_VALUE", "record must be an object")
            return
        for key in record:
            if key not in V1_RECORD_KEYS:
                self.add(f"record.{key}", "UNKNOWN_KEY", f"unknown record key {key!r}")
        mode = record.get("mode", "rows")
        if mode != "rows":
            self.add("record.mode", "INVALID_VALUE", "record.mode must be 'rows' in manual-v1")
        selector = record.get("selector")
        if selector is None:
            if self.for_publish:
                self.add("record.selector", "REQUIRED", "record.selector is required for publishing")
        else:
            self._check_selector(selector, "record.selector")
        if "key_fields" in record:
            self._key_fields(record["key_fields"], fields)

    def _key_fields(self, key_fields: Any, fields: Any) -> None:
        if (
            not isinstance(key_fields, list)
            or not key_fields
            or len(key_fields) > MAX_KEY_FIELDS
        ):
            self.add(
                "record.key_fields",
                "INVALID_VALUE",
                f"key_fields must be a non-empty list of at most {MAX_KEY_FIELDS} field keys",
            )
            return
        declared = set(fields) if isinstance(fields, dict) else set()
        seen: set[str] = set()
        for index, item in enumerate(key_fields):
            path = f"record.key_fields[{index}]"
            if not isinstance(item, str) or not item:
                self.add(path, "INVALID_VALUE", "key field must be a non-empty field key")
                continue
            if item in seen:
                self.add(path, "DUPLICATE_KEY", f"key field {item!r} is listed more than once")
                continue
            seen.add(item)
            if item not in declared:
                self.add(path, "UNKNOWN_FIELD", f"key field {item!r} is not a declared field")

    def _output(self, output: Any) -> None:
        if output is None:
            return
        if not isinstance(output, dict):
            self.add("output", "INVALID_VALUE", "output must be an object")
            return
        for key in output:
            if key not in V1_OUTPUT_KEYS:
                self.add(f"output.{key}", "UNKNOWN_KEY", f"unknown output key {key!r}")
        fmt = output.get("format", "csv")
        if not isinstance(fmt, str) or fmt not in OUTPUT_FORMATS:
            self.add(
                "output.format",
                "INVALID_VALUE",
                f"format must be one of {sorted(OUTPUT_FORMATS)}",
            )

    # -- fields / sources / transforms ---------------------------------------
    def _fields(self, fields: Any) -> None:
        if fields is None:
            fields = {}
        if not isinstance(fields, dict):
            self.add("fields", "INVALID_VALUE", "fields must be an object")
            return
        if len(fields) > MAX_FIELDS:
            self.add("fields", "TOO_MANY", f"at most {MAX_FIELDS} fields are supported")
        if self.for_publish and not fields:
            self.add("fields", "REQUIRED", "at least one output field is required for publishing")
        for key, definition in fields.items():
            path = f"fields.{key}"
            if (
                not isinstance(key, str)
                or len(key) > MAX_FIELD_KEY_LENGTH
                or not _FIELD_KEY_RE.match(key)
            ):
                self.add(
                    path,
                    "INVALID_KEY",
                    "field key must match ^[a-z][a-z0-9_]*$ and be at most "
                    f"{MAX_FIELD_KEY_LENGTH} characters",
                )
            if not isinstance(definition, dict):
                self.add(path, "INVALID_VALUE", "field definition must be an object")
                continue
            for extra in definition:
                if extra not in V1_FIELD_KEYS:
                    self.add(f"{path}.{extra}", "UNKNOWN_KEY", f"unknown field key {extra!r}")
            self._check_label(definition, path)
            field_type = definition.get("type", "text")
            if not isinstance(field_type, str) or field_type not in V1_FIELD_TYPES:
                self.add(
                    f"{path}.type",
                    "INVALID_VALUE",
                    f"type must be one of {sorted(V1_FIELD_TYPES)}",
                )
            if "required" in definition and not isinstance(definition["required"], bool):
                self.add(f"{path}.required", "INVALID_VALUE", "required must be a boolean")
            self._output_column(key, definition, path)
            self._sources(definition.get("sources"), f"{path}.sources")
            self._transforms(definition.get("transforms"), f"{path}.transforms")

    def _check_label(self, definition: dict[str, Any], path: str) -> None:
        label = definition.get("label")
        if not isinstance(label, str) or not label.strip():
            self.add(f"{path}.label", "REQUIRED", "label is required and must be a non-empty string")
        elif len(label) > MAX_LABEL_LENGTH:
            self.add(
                f"{path}.label",
                "INVALID_VALUE",
                f"label supports at most {MAX_LABEL_LENGTH} characters",
            )

    def _output_column(self, key: Any, definition: dict[str, Any], path: str) -> None:
        output = definition.get("output", key)
        if not isinstance(output, str):
            self.add(f"{path}.output", "INVALID_VALUE", "output column must be a string")
            return
        normalized = output.strip()
        if not normalized or len(normalized) > MAX_OUTPUT_LENGTH:
            self.add(
                f"{path}.output",
                "INVALID_VALUE",
                f"output column must be 1-{MAX_OUTPUT_LENGTH} characters after trimming",
            )
            return
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in normalized):
            self.add(
                f"{path}.output",
                "INVALID_VALUE",
                "output column must not contain control characters or newlines",
            )
            return
        if normalized in self._seen_outputs:
            self.add(
                f"{path}.output",
                "DUPLICATE_OUTPUT",
                f"output column {normalized!r} is also used by field "
                f"{self._seen_outputs[normalized]!r}",
            )
            return
        self._seen_outputs[normalized] = str(key)

    def _sources(self, sources: Any, path: str) -> None:
        if sources is None:
            if self.for_publish:
                self.add(path, "REQUIRED", "at least one source is required for publishing")
            return
        if not isinstance(sources, list):
            self.add(path, "INVALID_VALUE", "sources must be a list")
            return
        if len(sources) > MAX_SOURCES:
            self.add(path, "TOO_MANY", f"at most {MAX_SOURCES} sources per field are supported")
        if self.for_publish and not sources:
            self.add(path, "REQUIRED", "at least one source is required for publishing")
        for index, source in enumerate(sources):
            self._source(source, f"{path}[{index}]")

    def _source(self, source: Any, path: str) -> None:
        if not isinstance(source, dict):
            self.add(path, "INVALID_VALUE", "source must be an object")
            return
        stype = source.get("type")
        if stype is None or stype == "":
            self.add(f"{path}.type", "REQUIRED", "source type is required")
            return
        if not isinstance(stype, str):
            self.add(f"{path}.type", "UNKNOWN_SOURCE_TYPE", "source type must be a string")
            return
        if stype in UNSUPPORTED_SOURCE_TYPES:
            self.add(
                f"{path}.type",
                "UNSUPPORTED_IN_P0",
                f"source type {stype!r} is not supported in P0",
            )
            return
        if stype not in V1_SOURCE_SPECS:
            self.add(f"{path}.type", "UNKNOWN_SOURCE_TYPE", f"unknown source type {stype!r}")
            return
        allowed, required = V1_SOURCE_SPECS[stype]
        for key in source:
            if key != "type" and key not in allowed:
                self.add(f"{path}.{key}", "UNKNOWN_KEY", f"unknown {stype} source key {key!r}")
        for key in sorted(required):
            if key not in source or source[key] is None:
                self.add(f"{path}.{key}", "REQUIRED", f"{stype} source requires {key!r}")
        if stype in {"css_text", "css_html", "css_attr"} and source.get("selector") is not None:
            self._check_css(source["selector"], f"{path}.selector")
        if stype.startswith("xpath_") and source.get("xpath") is not None:
            self._check_xpath(source["xpath"], f"{path}.xpath", require_relative=True)
        if "attr" in allowed and source.get("attr") is not None:
            attr = source["attr"]
            if not isinstance(attr, str) or not _ATTR_RE.match(attr):
                self.add(f"{path}.attr", "INVALID_VALUE", "attr must be a valid attribute name")
        if (
            "absolute" in allowed
            and "absolute" in source
            and not isinstance(source["absolute"], bool)
        ):
            self.add(f"{path}.absolute", "INVALID_VALUE", "absolute must be a boolean")
        if "exclude_selectors" in allowed and source.get("exclude_selectors") is not None:
            self._selector_list(source["exclude_selectors"], f"{path}.exclude_selectors")
        if stype == "constant" and source.get("value") is not None:
            value = source["value"]
            if not isinstance(value, str) or len(value) > MAX_SELECTOR_LENGTH:
                self.add(
                    f"{path}.value",
                    "INVALID_VALUE",
                    f"constant value must be a string of at most {MAX_SELECTOR_LENGTH} characters",
                )

    def _check_css(self, value: Any, path: str) -> None:
        if not isinstance(value, str) or not value.strip():
            self.add(path, "REQUIRED", "selector is required")
            return
        if len(value) > MAX_SELECTOR_LENGTH:
            self.add(
                path,
                "INVALID_VALUE",
                f"selector supports at most {MAX_SELECTOR_LENGTH} characters",
            )
            return
        try:
            CSSSelector(value)
        except (SelectorError, ValueError) as exc:
            self.add(path, "INVALID_SELECTOR", f"invalid CSS selector: {exc}")

    def _check_xpath(self, value: Any, path: str, *, require_relative: bool) -> None:
        if not isinstance(value, str) or not value.strip():
            self.add(path, "REQUIRED", "xpath is required")
            return
        if len(value) > MAX_XPATH_LENGTH:
            self.add(
                path,
                "INVALID_VALUE",
                f"xpath supports at most {MAX_XPATH_LENGTH} characters",
            )
            return
        expression = value.strip()
        if require_relative and not expression.startswith("."):
            self.add(
                path,
                "INVALID_SELECTOR",
                "field source xpath must be relative to the row and start with '.'",
            )
        try:
            etree.XPath(expression)
        except etree.XPathSyntaxError as exc:
            self.add(path, "INVALID_SELECTOR", f"invalid XPath expression: {exc}")

    def _check_selector(self, value: Any, path: str) -> None:
        if isinstance(value, str):
            self._check_css(value, path)
            return
        if isinstance(value, dict) and len(value) == 1 and "xpath" in value:
            self._check_xpath(value["xpath"], path, require_relative=False)
            return
        self.add(
            path,
            "INVALID_VALUE",
            "selector must be a CSS string or a single-key {xpath: '...'} object",
        )

    def _selector_list(self, value: Any, path: str) -> None:
        if not isinstance(value, list) or len(value) > 10:
            self.add(path, "INVALID_VALUE", "exclude_selectors must be a list of at most 10 selectors")
            return
        for index, item in enumerate(value):
            selector_path = f"{path}[{index}]"
            if isinstance(item, str):
                self._check_css(item, selector_path)
            elif isinstance(item, dict) and len(item) == 1 and "xpath" in item:
                self._check_xpath(item["xpath"], selector_path, require_relative=True)
            else:
                self.add(
                    selector_path,
                    "INVALID_VALUE",
                    "selector must be a CSS string or a single-key {xpath: '...'} object",
                )

    def _transforms(self, transforms: Any, path: str) -> None:
        if transforms is None:
            return
        if isinstance(transforms, list):
            for index, item in enumerate(transforms):
                if isinstance(item, dict) and item.get("op") in EXPERIMENTAL_OPS:
                    self.add(
                        f"{path}[{index}].op",
                        "EXPERIMENTAL_NOT_IN_P0",
                        f"transform {item.get('op')!r} is experimental and not available in P0",
                    )
        try:
            validate_transforms(transforms, path)
        except PlanError as exc:
            self.add(path, "INVALID_TRANSFORM", str(exc))

    # -- advance --------------------------------------------------------------
    def _advance(self, advance: Any) -> None:
        if advance is None:
            return
        if not isinstance(advance, dict):
            self.add("advance", "INVALID_VALUE", "advance must be an object")
            return
        atype = advance.get("type")
        if atype is None:
            self.add("advance.type", "REQUIRED", "advance.type is required")
        elif not isinstance(atype, str) or atype not in V1_ADVANCE_TYPES:
            self.add(
                "advance.type",
                "INVALID_VALUE",
                f"advance.type must be one of {sorted(V1_ADVANCE_TYPES)}",
            )
        for key in advance:
            if key not in V1_ADVANCE_KEYS:
                self.add(f"advance.{key}", "UNKNOWN_KEY", f"unknown advance key {key!r}")
        if atype == "none":
            for key in advance:
                if key != "type":
                    self.add(
                        f"advance.{key}",
                        "UNKNOWN_KEY",
                        f"advance key {key!r} is not used by type 'none'",
                    )
            return
        if atype == "next_link":
            for key in advance:
                if key not in {"type", "selector", "rel"}:
                    self.add(
                        f"advance.{key}",
                        "UNKNOWN_KEY",
                        f"advance key {key!r} is not used by type 'next_link'",
                    )
            has_selector = advance.get("selector") is not None
            has_rel = advance.get("rel") is not None
            if has_selector:
                self._check_selector(advance["selector"], "advance.selector")
            if has_rel:
                rel = advance["rel"]
                if (
                    not isinstance(rel, str)
                    or not rel.strip()
                    or not _REL_TOKEN_RE.match(rel.strip())
                ):
                    self.add(
                        "advance.rel",
                        "INVALID_VALUE",
                        "rel must be a non-empty rel token (letters, digits, '_' or '-')",
                    )
            if self.for_publish and not has_selector and not has_rel:
                self.add(
                    "advance.selector",
                    "REQUIRED",
                    "next_link advance requires selector or rel",
                )
            return
        if atype == "page_param":
            for key in advance:
                if key not in {"type", "param", "start"}:
                    self.add(
                        f"advance.{key}",
                        "UNKNOWN_KEY",
                        f"advance key {key!r} is not used by type 'page_param'",
                    )
            param = advance.get("param", "page")
            if (
                not isinstance(param, str)
                or not param.strip()
                or len(param.strip()) > 100
                or any(ch.isspace() or ch in "&=#?" for ch in param.strip())
            ):
                self.add(
                    "advance.param",
                    "INVALID_VALUE",
                    "param must be a non-empty query parameter name of at most 100 characters",
                )
            start = advance.get("start", 1)
            if isinstance(start, bool) or not isinstance(start, int) or start < 0:
                self.add("advance.start", "INVALID_VALUE", "start must be a non-negative integer")


# -- manual-v1 normalization --------------------------------------------------
def _normalize_v1_selector(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        return {key: inner.strip() if isinstance(inner, str) else copy.deepcopy(inner)
                for key, inner in value.items()}
    return copy.deepcopy(value)


def _normalize_v1_source(source: dict[str, Any]) -> dict[str, Any]:
    stype = source["type"]
    allowed, _ = V1_SOURCE_SPECS[stype]
    normalized: dict[str, Any] = {"type": stype}
    for key in allowed:
        if key not in source:
            continue
        value = source[key]
        if key in {"selector", "xpath"} and isinstance(value, str):
            value = value.strip()
        elif key == "exclude_selectors":
            value = [_normalize_v1_selector(item) for item in value]
        elif key in {"attr", "rel", "param"} and isinstance(value, str):
            value = value.strip()
        else:
            value = copy.deepcopy(value)
        normalized[key] = value
    return normalized


def _normalize_v1_field(key: str, definition: dict[str, Any]) -> dict[str, Any]:
    return {
        "label": definition["label"].strip(),
        "type": definition.get("type", "text"),
        "required": bool(definition.get("required", False)),
        "output": definition.get("output", key).strip(),
        "sources": [
            _normalize_v1_source(source) for source in definition.get("sources") or []
        ],
        "transforms": copy.deepcopy(definition.get("transforms") or []),
    }


def _normalize_v1(doc: dict[str, Any]) -> dict[str, Any]:
    """Build the canonical manual-v1 document. Assumes validation already passed."""
    normalized: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "kind": SCHEMA_KIND,
    }
    if doc.get("rule_id"):
        normalized["rule_id"] = doc["rule_id"]
    fetch_in = doc.get("fetch") or {}
    normalized["fetch"] = {"engine": fetch_in.get("engine", "static")}
    record_in = doc.get("record") or {}
    record: dict[str, Any] = {"mode": "rows"}
    if record_in.get("selector") is not None:
        record["selector"] = _normalize_v1_selector(record_in["selector"])
    if "key_fields" in record_in:
        record["key_fields"] = list(record_in["key_fields"])
    normalized["record"] = record
    normalized["fields"] = {
        key: _normalize_v1_field(key, definition)
        for key, definition in (doc.get("fields") or {}).items()
    }
    advance_in = doc.get("advance") or {}
    atype = advance_in.get("type", "none")
    advance: dict[str, Any] = {"type": atype}
    if atype == "next_link":
        if advance_in.get("selector") is not None:
            advance["selector"] = _normalize_v1_selector(advance_in["selector"])
        if advance_in.get("rel") is not None:
            advance["rel"] = advance_in["rel"].strip()
    elif atype == "page_param":
        advance["param"] = advance_in.get("param", "page").strip()
        advance["start"] = advance_in.get("start", 1)
    normalized["advance"] = advance
    output_in = doc.get("output") or {}
    normalized["output"] = {"format": output_in.get("format", "csv")}
    return normalized
