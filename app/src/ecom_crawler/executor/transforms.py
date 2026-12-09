"""Safe, declarative post-processing for one extracted field value.

Transforms are intentionally a small operator set. They must not become a
second scripting language: no arbitrary code, no cross-field reads, no network
or file access. Every pattern is compiled while the rule is loaded.
"""

from __future__ import annotations

import base64
import binascii
import codecs
import html
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any
from urllib.parse import quote, quote_plus, unquote, unquote_plus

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
    # Codec operators (see docs/60). ``decode_entities`` is kept as an alias
    # of ``html_decode`` for documents written against the older name.
    "html_encode": {"quote"},
    "html_decode": set(),
    "decode_entities": set(),
    "url_encode": {"encoding", "safe", "plus_as_space"},
    "url_decode": {"encoding", "plus_as_space"},
    "unicode_encode": set(),
    "unicode_decode": set(),
    "js_string_encode": {"escape_non_ascii"},
    "js_string_decode": set(),
    "base64_encode": {"encoding", "urlsafe"},
    "base64_decode": {"encoding", "urlsafe"},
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
        elif op == "html_encode":
            text = html.escape(text, quote=_flag(transform, "quote", item_path, default=True))
        elif op in {"html_decode", "decode_entities"}:
            text = html.unescape(text)
        elif op == "url_encode":
            encoded = _url_encode(text, transform, item_path)
            if encoded is None:
                return None
            text = encoded
        elif op == "url_decode":
            text = _url_decode(text, transform, item_path)
        elif op == "unicode_encode":
            text = _encode_unicode_escapes(text)
        elif op == "unicode_decode":
            text = _decode_escapes(text)
        elif op == "js_string_encode":
            text = _encode_js_string(
                text, escape_non_ascii=_flag(transform, "escape_non_ascii", item_path)
            )
        elif op == "js_string_decode":
            text = _decode_escapes(text)
        elif op == "base64_encode":
            try:
                raw = text.encode(_codec_name(transform, item_path))
            except (UnicodeEncodeError, LookupError):
                return None
            encode = base64.urlsafe_b64encode if _flag(transform, "urlsafe", item_path) else base64.b64encode
            text = encode(raw).decode("ascii")
        elif op == "base64_decode":
            decoded = _decode_base64(text, transform, item_path)
            if decoded is None:
                return None
            text = decoded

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
    if op == "html_encode":
        _validate_boolean_flag(transform, "quote", path)
        return
    if op == "js_string_encode":
        _validate_boolean_flag(transform, "escape_non_ascii", path)
        return
    if op in {"url_encode", "url_decode", "base64_encode", "base64_decode"}:
        _codec_name(transform, path)
        _validate_boolean_flag(transform, "plus_as_space" if op.startswith("url") else "urlsafe", path)
        if op == "url_encode":
            safe = transform.get("safe", "")
            if not isinstance(safe, str) or len(safe) > 200:
                raise PlanError(f"{path}.safe must be a string of at most 200 characters")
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


# -- codec operators ---------------------------------------------------------
# Encoding parameters are validated at rule load time (codec must exist,
# flags must be booleans). Data-driven failures at apply time (text cannot be
# encoded in the chosen charset, invalid Base64 payload) reject the current
# candidate instead of raising, so the next fallback still gets a chance.

_ESCAPE_MAP = {
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "0": "\0",
    "\\": "\\",
    "/": "/",
    '"': '"',
    "'": "'",
}
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _is_hex(text: str) -> bool:
    return bool(text) and all(ch in _HEX_DIGITS for ch in text)


def _codec_name(transform: dict[str, Any], path: str) -> str:
    value = transform.get("encoding", "utf-8")
    if not isinstance(value, str) or not value.strip() or len(value) > 50:
        raise PlanError(f"{path}.encoding must be a codec name string")
    try:
        return codecs.lookup(value).name
    except LookupError as exc:
        raise PlanError(f"{path}.encoding is not a known codec: {value!r}") from exc


def _flag(transform: dict[str, Any], key: str, path: str, *, default: bool = False) -> bool:
    value = transform.get(key, default)
    if not isinstance(value, bool):
        raise PlanError(f"{path}.{key} must be a boolean")
    return value


def _url_encode(text: str, transform: dict[str, Any], path: str) -> str | None:
    encoding = _codec_name(transform, path)
    safe = transform.get("safe", "")
    if not isinstance(safe, str):
        raise PlanError(f"{path}.safe must be a string")
    encode = quote_plus if _flag(transform, "plus_as_space", path, default=True) else quote
    try:
        return encode(text, safe=safe, encoding=encoding, errors="strict")
    except (UnicodeEncodeError, LookupError, ValueError):
        return None


def _url_decode(text: str, transform: dict[str, Any], path: str) -> str:
    encoding = _codec_name(transform, path)
    decode = unquote_plus if _flag(transform, "plus_as_space", path) else unquote
    return decode(text, encoding=encoding, errors="replace")


def _decode_base64(text: str, transform: dict[str, Any], path: str) -> str | None:
    encoding = _codec_name(transform, path)
    urlsafe = _flag(transform, "urlsafe", path)
    compact = "".join(text.split())
    compact += "=" * (-len(compact) % 4)
    try:
        payload = compact.encode("ascii")
        raw = (
            base64.urlsafe_b64decode(payload)
            if urlsafe
            else base64.b64decode(payload, validate=True)
        )
    except (binascii.Error, ValueError, UnicodeEncodeError):
        return None
    try:
        return raw.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        return None


def _unicode_escape_char(ch: str) -> str:
    code = ord(ch)
    if code <= 0xFFFF:
        return f"\\u{code:04X}"
    offset = code - 0x10000
    high = 0xD800 + (offset >> 10)
    low = 0xDC00 + (offset & 0x3FF)
    return f"\\u{high:04X}\\u{low:04X}"


def _encode_unicode_escapes(text: str) -> str:
    out: list[str] = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 32 or ord(ch) == 127 or ord(ch) > 127:
            out.append(_unicode_escape_char(ch))
        else:
            out.append(ch)
    return "".join(out)


def _encode_js_string(text: str, *, escape_non_ascii: bool) -> str:
    named = {'"': '\\"', "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t", "\b": "\\b", "\f": "\\f", "\v": "\\v"}
    out: list[str] = []
    for ch in text:
        if ch in named:
            out.append(named[ch])
        elif ch in "<>&" or ord(ch) < 32 or ord(ch) == 127 or escape_non_ascii and ord(ch) > 127:
            out.append(_unicode_escape_char(ch))
        else:
            out.append(ch)
    return "".join(out)


def _decode_escapes(text: str) -> str:
    """Decode \\uXXXX / \\u{...} / \\UXXXXXXXX / \\xXX and simple escapes.

    Malformed \\u or \\x sequences and unknown escapes are kept literally so
    ordinary backslashes in page text (paths, prices) survive a decode pass.
    """
    out: list[str] = []
    i = 0
    size = len(text)
    while i < size:
        ch = text[i]
        if ch != "\\" or i + 1 >= size:
            out.append(ch)
            i += 1
            continue
        nxt = text[i + 1]
        if nxt == "u" and i + 2 < size and text[i + 2] == "{":
            end = text.find("}", i + 3)
            digits = text[i + 3 : end] if end != -1 else ""
            if end != -1 and 1 <= len(digits) <= 6 and _is_hex(digits) and int(digits, 16) <= 0x10FFFF:
                out.append(chr(int(digits, 16)))
                i = end + 1
                continue
        elif nxt == "u" and i + 6 <= size and _is_hex(text[i + 2 : i + 6]):
            code = int(text[i + 2 : i + 6], 16)
            if (
                0xD800 <= code <= 0xDBFF
                and text[i + 6 : i + 8] == "\\u"
                and i + 12 <= size
                and _is_hex(text[i + 8 : i + 12])
            ):
                low = int(text[i + 8 : i + 12], 16)
                if 0xDC00 <= low <= 0xDFFF:
                    out.append(chr(0x10000 + ((code - 0xD800) << 10) + (low - 0xDC00)))
                    i += 12
                    continue
            out.append(chr(code))
            i += 6
            continue
        elif nxt == "U" and i + 10 <= size and _is_hex(text[i + 2 : i + 10]):
            code = int(text[i + 2 : i + 10], 16)
            if code <= 0x10FFFF:
                out.append(chr(code))
                i += 10
                continue
        elif nxt == "x" and i + 4 <= size and _is_hex(text[i + 2 : i + 4]):
            out.append(chr(int(text[i + 2 : i + 4], 16)))
            i += 4
            continue
        elif nxt == "\n":
            i += 2
            continue
        elif nxt in _ESCAPE_MAP:
            out.append(_ESCAPE_MAP[nxt])
            i += 2
            continue
        out.append("\\")
        out.append(nxt)
        i += 2
    return "".join(out)
