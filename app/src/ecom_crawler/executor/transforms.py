"""Safe, declarative post-processing for one extracted field value.

Transforms are intentionally a small operator set. They must not become a
second scripting language: no arbitrary code, no cross-field reads, no network
or file access. Every pattern is compiled while the rule is loaded.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from .errors import PlanError

MAX_TRANSFORMS = 20
MAX_PATTERN_LENGTH = 500
MAX_REPLACEMENT_LENGTH = 500
MAX_LITERALS = 50
MAX_AFFIXES = 20
MAX_AFFIX_LENGTH = 200
MAX_PREFIX_SUFFIX_LENGTH = 1000

TRANSFORMABLE_FIELDS = frozenset(
    {
        "name",
        "brand",
        "category",
        "description_html",
        "primary_image_url",
        "source_url",
    }
)

_OPERATOR_KEYS: dict[str, set[str]] = {
    "trim": set(),
    "collapse_whitespace": set(),
    "regex_replace": {"pattern", "replacement", "ignore_case"},
    "replace_literals": {"values"},
    "strip_prefix": {"value", "values", "ignore_case"},
    "strip_suffix": {"value", "values", "ignore_case"},
    "prefix": {"value"},
    "suffix": {"value"},
    "reject_if": {"pattern", "ignore_case"},
    "accept_if": {"pattern", "ignore_case"},
    "max_length": {"value"},
}


@dataclass(frozen=True)
class TransformResult:
    value: str
    applied: tuple[str, ...]


def validate_transforms(value: Any, path: str) -> None:
    """Validate a field- or fallback-level transform list at rule load time."""
    if value is None:
        return
    transforms = _require_list(value, path)
    if len(transforms) > MAX_TRANSFORMS:
        raise PlanError(f"{path} supports at most {MAX_TRANSFORMS} transforms")
    for index, transform in enumerate(transforms):
        item_path = f"{path}[{index}]"
        transform = _require_mapping(transform, item_path)
        op = _require_string(transform.get("op"), f"{item_path}.op")
        if op not in _OPERATOR_KEYS:
            raise PlanError(
                f"unsupported transform {op!r} at {item_path}; "
                f"use one of {sorted(_OPERATOR_KEYS)}"
            )
        unknown = set(transform) - {"op"} - _OPERATOR_KEYS[op]
        if unknown:
            raise PlanError(
                f"unknown {op} transform keys at {item_path}: "
                f"{', '.join(sorted(unknown))}"
            )
        _validate_operator(op, transform, item_path)


def validate_field_transforms(field_name: str, value: Any, path: str) -> None:
    """Reject transforms on fields whose value is not a clean text candidate."""
    if value in (None, []):
        return
    if field_name not in TRANSFORMABLE_FIELDS:
        raise PlanError(
            f"{path} is not supported for field {field_name!r}; "
            f"allowed fields: {sorted(TRANSFORMABLE_FIELDS)}"
        )
    validate_transforms(value, path)


def apply_transforms(
    value: Any,
    transforms: list[dict[str, Any]] | None,
    *,
    path: str = "transforms",
) -> TransformResult | None:
    """Apply the ordered chain; return None when a candidate is rejected."""
    if not transforms:
        return TransformResult(str(value), ())
    if not isinstance(value, str):
        raise PlanError(f"{path} can only process string values")
    text = value
    if not text:
        return None

    applied: list[str] = []
    for index, transform in enumerate(transforms):
        item_path = f"{path}[{index}]"
        if not isinstance(transform, dict):
            raise PlanError(f"{item_path} must be a mapping")
        op = str(transform.get("op") or "")
        if op not in _OPERATOR_KEYS:
            raise PlanError(f"unsupported transform {op!r} at {item_path}")
        applied.append(op)

        if op == "trim":
            text = text.strip()
        elif op == "collapse_whitespace":
            text = re.sub(r"\s+", " ", text)
        elif op == "regex_replace":
            text = _pattern(
                _require_string(transform.get("pattern"), f"{item_path}.pattern"),
                bool(transform.get("ignore_case", False)),
            ).sub(
                _require_string(
                    transform.get("replacement", ""),
                    f"{item_path}.replacement",
                    allow_empty=True,
                ),
                text,
            )
        elif op == "replace_literals":
            for old, new in _literal_items(transform.get("values"), item_path):
                text = text.replace(old, new)
        elif op == "strip_prefix":
            text = _strip_affix(
                text,
                _affix_values(transform, item_path),
                bool(transform.get("ignore_case", False)),
                prefix=True,
            )
        elif op == "strip_suffix":
            text = _strip_affix(
                text,
                _affix_values(transform, item_path),
                bool(transform.get("ignore_case", False)),
                prefix=False,
            )
        elif op == "prefix":
            text = _require_string(
                transform.get("value"), f"{item_path}.value"
            ) + text
        elif op == "suffix":
            text = text + _require_string(
                transform.get("value"), f"{item_path}.value"
            )
        elif op == "reject_if":
            if _pattern(
                _require_string(transform.get("pattern"), f"{item_path}.pattern"),
                bool(transform.get("ignore_case", False)),
            ).search(text):
                return None
        elif op == "accept_if" and not _pattern(
            _require_string(transform.get("pattern"), f"{item_path}.pattern"),
            bool(transform.get("ignore_case", False)),
        ).search(text):
            return None
        elif op == "max_length":
            limit = transform.get("value")
            if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
                raise PlanError(f"{item_path}.value must be a positive integer")
            if len(text) > limit:
                return None

        if not text:
            return None

    return TransformResult(text, tuple(applied))


def _validate_operator(op: str, transform: dict[str, Any], path: str) -> None:
    if op == "regex_replace":
        _validate_pattern(transform.get("pattern"), f"{path}.pattern")
        replacement = transform.get("replacement", "")
        if not isinstance(replacement, str):
            raise PlanError(f"{path}.replacement must be a string")
        if len(replacement) > MAX_REPLACEMENT_LENGTH:
            raise PlanError(
                f"{path}.replacement supports at most {MAX_REPLACEMENT_LENGTH} characters"
            )
        _validate_boolean_flag(transform, "ignore_case", path)
        return
    if op in {"reject_if", "accept_if"}:
        _validate_pattern(transform.get("pattern"), f"{path}.pattern")
        _validate_boolean_flag(transform, "ignore_case", path)
        return
    if op in {"strip_prefix", "strip_suffix"}:
        _affix_values(transform, path)
        _validate_boolean_flag(transform, "ignore_case", path)
        return
    if op in {"prefix", "suffix"}:
        value = _require_string(transform.get("value"), f"{path}.value")
        if len(value) > MAX_PREFIX_SUFFIX_LENGTH:
            raise PlanError(
                f"{path}.value supports at most {MAX_PREFIX_SUFFIX_LENGTH} characters"
            )
        return
    if op == "replace_literals":
        _literal_items(transform.get("values"), path)
        return
    if op == "max_length":
        limit = transform.get("value")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100000:
            raise PlanError(f"{path}.value must be an integer between 1 and 100000")
        return


def _affix_values(
    transform: dict[str, Any],
    path: str,
) -> list[str]:
    has_value = "value" in transform
    has_values = "values" in transform
    if has_value == has_values:
        raise PlanError(f"{path} needs exactly one of value or values")
    if has_value:
        values = [_require_string(transform.get("value"), f"{path}.value")]
    else:
        raw = _require_list(transform.get("values"), f"{path}.values")
        if not raw or len(raw) > MAX_AFFIXES:
            raise PlanError(
                f"{path}.values must contain 1-{MAX_AFFIXES} strings"
            )
        values = [
            _require_string(item, f"{path}.values[{index}]")
            for index, item in enumerate(raw)
        ]
    for value in values:
        if len(value) > MAX_AFFIX_LENGTH:
            raise PlanError(
                f"{path} affix supports at most {MAX_AFFIX_LENGTH} characters"
            )
    return values


def _literal_items(value: Any, path: str) -> list[tuple[str, str]]:
    if not isinstance(value, dict) or not value:
        raise PlanError(f"{path}.values must be a non-empty mapping")
    if len(value) > MAX_LITERALS:
        raise PlanError(f"{path}.values supports at most {MAX_LITERALS} entries")
    items: list[tuple[str, str]] = []
    for old, new in value.items():
        if not isinstance(old, str) or not old:
            raise PlanError(f"{path}.values keys must be non-empty strings")
        if not isinstance(new, str):
            raise PlanError(f"{path}.values values must be strings")
        items.append((old, new))
    return items


def _strip_affix(
    text: str,
    values: list[str],
    ignore_case: bool,
    *,
    prefix: bool,
) -> str:
    for value in values:
        if not value:
            continue
        if ignore_case:
            pattern = re.compile(
                rf"^{re.escape(value)}" if prefix else rf"{re.escape(value)}$",
                re.IGNORECASE,
            )
            match = pattern.match(text) if prefix else pattern.search(text)
            if match:
                return text[match.end() :] if prefix else text[: match.start()]
        elif (text.startswith(value) if prefix else text.endswith(value)):
            return text[len(value) :] if prefix else text[: -len(value)]
    return text


@lru_cache(maxsize=256)
def _pattern(pattern: str, ignore_case: bool) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE if ignore_case else 0)


def _validate_pattern(value: Any, path: str) -> None:
    pattern = _require_string(value, path)
    if len(pattern) > MAX_PATTERN_LENGTH:
        raise PlanError(f"{path} supports at most {MAX_PATTERN_LENGTH} characters")
    try:
        _pattern(pattern, False)
    except re.error as exc:
        raise PlanError(f"invalid regex at {path}: {exc}") from exc


def _validate_boolean_flag(transform: dict[str, Any], key: str, path: str) -> None:
    value = transform.get(key, False)
    if not isinstance(value, bool):
        raise PlanError(f"{path}.{key} must be a boolean")


def _require_string(value: Any, path: str, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or (not allow_empty and not value.strip()):
        raise PlanError(f"{path} must be a non-empty string")
    return value


def _require_mapping(value: Any, path: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise PlanError(f"{path} must be a mapping")
    return value


def _require_list(value: Any, path: str) -> list[Any]:
    if not isinstance(value, list):
        raise PlanError(f"{path} must be a list")
    return value
