"""Server-wide build trace retention settings.

The defaults are intentionally generous: a long multi-turn build should keep
its recent reasoning instead of losing it to an early-turn budget.  Operators
can lower the limits when they prefer smaller evidence files.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

BUILD_TRACE_SETTINGS_SETTING = "build_trace_settings"
REASONING_LIMIT_MIN = 1000
REASONING_LIMIT_MAX = 100000
REASONING_TOTAL_MIN = 10000
REASONING_TOTAL_MAX = 1000000
DEFAULT_BUILD_TRACE_SETTINGS: dict[str, int] = {
    "reasoning_limit": 12000,
    "reasoning_total_limit": 100000,
}
_FIELDS = set(DEFAULT_BUILD_TRACE_SETTINGS)


class BuildTraceSettingsError(ValueError):
    """The build trace retention setting is malformed."""


def _integer_value(
    payload: Mapping[str, Any],
    key: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise BuildTraceSettingsError(f"{key} 必须是整数")
    if not minimum <= value <= maximum:
        raise BuildTraceSettingsError(f"{key} 必须在 {minimum}–{maximum} 之间")
    return value


def validate_build_trace_settings(payload: Mapping[str, Any]) -> dict[str, int]:
    if not isinstance(payload, Mapping):
        raise BuildTraceSettingsError("构建 trace 限制必须是对象")
    unknown = sorted(set(payload) - _FIELDS)
    if unknown:
        raise BuildTraceSettingsError(f"未知的构建 trace 字段：{unknown[0]}")
    reasoning_limit = _integer_value(
        payload,
        "reasoning_limit",
        DEFAULT_BUILD_TRACE_SETTINGS["reasoning_limit"],
        REASONING_LIMIT_MIN,
        REASONING_LIMIT_MAX,
    )
    reasoning_total_limit = _integer_value(
        payload,
        "reasoning_total_limit",
        DEFAULT_BUILD_TRACE_SETTINGS["reasoning_total_limit"],
        REASONING_TOTAL_MIN,
        REASONING_TOTAL_MAX,
    )
    if reasoning_total_limit < reasoning_limit:
        raise BuildTraceSettingsError("思考总量上限不能小于单段思考上限")
    return {
        "reasoning_limit": reasoning_limit,
        "reasoning_total_limit": reasoning_total_limit,
    }


def load_build_trace_settings(store: Any) -> dict[str, int]:
    raw = store.get_setting(BUILD_TRACE_SETTINGS_SETTING)
    if not raw:
        return dict(DEFAULT_BUILD_TRACE_SETTINGS)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return dict(DEFAULT_BUILD_TRACE_SETTINGS)
    if not isinstance(value, Mapping):
        return dict(DEFAULT_BUILD_TRACE_SETTINGS)
    try:
        return validate_build_trace_settings(value)
    except BuildTraceSettingsError:
        return dict(DEFAULT_BUILD_TRACE_SETTINGS)


def dump_build_trace_settings(setting: Mapping[str, Any]) -> str:
    return json.dumps(
        validate_build_trace_settings(setting),
        ensure_ascii=False,
        sort_keys=True,
    )
