"""Compile a validated ``manual-v1`` document into an immutable evaluation plan.

The same compiled plan is intended for selector checks, page trials, paging
trials and formal ``manual`` runs. The evaluator in ``manual.evaluate`` is the
only place that interprets the plan; no second preview extractor exists.
"""

from __future__ import annotations

import copy
import hashlib
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from .schema import (
    SCHEMA_VERSION,
    ManualDocument,
    ManualSchemaError,
    SchemaIssue,
    load_document,
    load_yaml_document,
)

COMPILER_VERSION = "manual-v1-compiler-1"


@dataclass(frozen=True)
class SourcePlan:
    type: str
    selector: Any = None
    xpath: str | None = None
    attr: str | None = None
    absolute: bool = False
    exclude_selectors: tuple[Any, ...] = ()
    value: str | None = None


@dataclass(frozen=True)
class FieldPlan:
    key: str
    label: str
    type: str
    required: bool
    output: str
    column_index: int
    sources: tuple[SourcePlan, ...]
    transforms: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class AdvancePlan:
    type: str = "none"
    selector: Any = None
    rel: str | None = None
    param: str = "page"
    start: int = 1


@dataclass(frozen=True)
class ManualPlan:
    rule_id: str | None
    schema_version: str
    kind: str
    fetch_engine: str
    record_selector: Any | None
    key_fields: tuple[str, ...]
    fields: tuple[FieldPlan, ...]
    advance: AdvancePlan
    output_format: str
    canonical_yaml: str
    document_sha256: str
    compiler_version: str = COMPILER_VERSION

    @property
    def columns(self) -> tuple[str, ...]:
        return tuple(field.output for field in self.fields)

    @property
    def field_keys(self) -> tuple[str, ...]:
        return tuple(field.key for field in self.fields)

    def field(self, key: str) -> FieldPlan | None:
        for field in self.fields:
            if field.key == key:
                return field
        return None

    def next_page_param_url(
        self, current_url: str, current_page_number: int | None = None
    ) -> str | None:
        """Return the next URL for ``page_param`` advance (``None`` otherwise)."""
        if self.advance.type != "page_param":
            return None
        current = self.advance.start if current_page_number is None else current_page_number
        return with_query_param(current_url, self.advance.param, current + 1)


def with_query_param(url: str, param: str, value: Any) -> str:
    """Replace/append one query parameter while preserving the other parameters."""
    parsed = urlparse(url)
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if key != param
    ]
    query.append((param, str(value)))
    return urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(query, doseq=True),
            "",
        )
    )


def compile_plan(
    document: dict[str, Any] | ManualDocument, *, for_publish: bool = False
) -> ManualPlan:
    """Validate and compile one ``manual-v1`` document into an immutable plan."""
    if isinstance(document, ManualDocument):
        raw = document.document
    else:
        raw = document
    if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
        raise ManualSchemaError(
            [
                SchemaIssue(
                    "schema_version",
                    "INVALID_VALUE",
                    f"manual plan requires schema_version {SCHEMA_VERSION!r}",
                )
            ]
        )
    loaded = load_document(raw, for_publish=for_publish)
    return _plan_from_document(loaded)


def compile_plan_yaml(text: str, *, for_publish: bool = False) -> ManualPlan:
    """Parse one YAML document and compile it as ``manual-v1``."""
    loaded = load_yaml_document(text, for_publish=for_publish)
    if loaded.schema_version != SCHEMA_VERSION:
        raise ManualSchemaError(
            [
                SchemaIssue(
                    "schema_version",
                    "INVALID_VALUE",
                    f"manual plan requires schema_version {SCHEMA_VERSION!r}",
                )
            ]
        )
    return _plan_from_document(loaded)


def canonical_document_sha256(
    document: dict[str, Any] | ManualDocument, *, for_publish: bool = False
) -> str:
    loaded = (
        document
        if isinstance(document, ManualDocument)
        else load_document(document, for_publish=for_publish)
    )
    return loaded.sha256


def _plan_from_document(loaded: ManualDocument) -> ManualPlan:
    doc = loaded.document
    canonical_yaml = loaded.to_canonical_yaml()
    document_sha256 = hashlib.sha256(canonical_yaml.encode("utf-8")).hexdigest()
    fields: list[FieldPlan] = []
    for index, (key, definition) in enumerate((doc.get("fields") or {}).items()):
        sources = tuple(_source_plan(source) for source in definition.get("sources") or [])
        transforms = tuple(copy.deepcopy(item) for item in definition.get("transforms") or [])
        fields.append(
            FieldPlan(
                key=key,
                label=definition["label"],
                type=definition["type"],
                required=bool(definition.get("required", False)),
                output=definition["output"],
                column_index=index,
                sources=sources,
                transforms=transforms,
            )
        )
    record = doc.get("record") or {}
    advance_in = doc.get("advance") or {}
    advance = AdvancePlan(
        type=advance_in.get("type", "none"),
        selector=copy.deepcopy(advance_in.get("selector")),
        rel=advance_in.get("rel"),
        param=advance_in.get("param", "page"),
        start=advance_in.get("start", 1),
    )
    key_fields = _effective_key_fields(record.get("key_fields"), fields)
    return ManualPlan(
        rule_id=doc.get("rule_id"),
        schema_version=doc["schema_version"],
        kind=doc["kind"],
        fetch_engine=(doc.get("fetch") or {}).get("engine", "static"),
        record_selector=copy.deepcopy(record.get("selector")),
        key_fields=key_fields,
        fields=tuple(fields),
        advance=advance,
        output_format=(doc.get("output") or {}).get("format", "csv"),
        canonical_yaml=canonical_yaml,
        document_sha256=document_sha256,
    )


def _source_plan(source: dict[str, Any]) -> SourcePlan:
    return SourcePlan(
        type=source["type"],
        selector=copy.deepcopy(source.get("selector")),
        xpath=source.get("xpath"),
        attr=source.get("attr"),
        absolute=bool(source.get("absolute", False)),
        exclude_selectors=tuple(copy.deepcopy(item) for item in source.get("exclude_selectors") or []),
        value=source.get("value"),
    )


def _effective_key_fields(
    explicit: Any, fields: list[FieldPlan]
) -> tuple[str, ...]:
    if isinstance(explicit, list) and explicit:
        return tuple(str(item) for item in explicit)
    if not fields:
        return ()
    for field in fields:
        if field.type == "url":
            return (field.key,)
    return tuple(field.key for field in fields)
