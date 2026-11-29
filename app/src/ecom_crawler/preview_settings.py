"""Server-wide product-preview display preferences.

List thumbnails go through the same-origin image endpoint.  Loading every
thumbnail can be expensive on long product lists, so operators can disable
list preloading while keeping on-demand image previews available.  The same
setting also controls how many products the workbench live panel reads first
and how many older products each scroll load appends.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

PREVIEW_SETTINGS_SETTING = "preview_settings"
REALTIME_LIMIT_MIN = 5
REALTIME_LIMIT_MAX = 200
DEFAULT_REALTIME_LIMIT = 5
DEFAULT_REALTIME_BATCH_SIZE = 50
DEFAULT_PREVIEW_SETTINGS: dict[str, Any] = {
    "thumbnails_enabled": True,
    "realtime_limit": DEFAULT_REALTIME_LIMIT,
    "realtime_batch_size": DEFAULT_REALTIME_BATCH_SIZE,
    "source_link_mode": "window",
}
SOURCE_LINK_MODES = ("window", "tab")
_FIELDS = set(DEFAULT_PREVIEW_SETTINGS)


class PreviewSettingsError(ValueError):
    """The preview display setting is malformed."""


def _realtime_value(
    payload: Mapping[str, Any],
    key: str,
    default: int,
) -> int:
    value = payload.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int):
        raise PreviewSettingsError(f"{key} 必须是整数")
    if not REALTIME_LIMIT_MIN <= value <= REALTIME_LIMIT_MAX:
        raise PreviewSettingsError(
            f"{key} 必须在 {REALTIME_LIMIT_MIN}–{REALTIME_LIMIT_MAX} 之间"
        )
    return value


def validate_preview_settings(payload: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, Mapping):
        raise PreviewSettingsError("列表与预览设置必须是对象")
    unknown = sorted(set(payload) - _FIELDS)
    if unknown:
        raise PreviewSettingsError(f"未知的列表与预览字段：{unknown[0]}")
    thumbnails = payload.get("thumbnails_enabled", True)
    if not isinstance(thumbnails, bool):
        raise PreviewSettingsError("thumbnails_enabled 必须是布尔值")
    mode = str(payload.get("source_link_mode") or "window").strip().lower()
    if mode not in SOURCE_LINK_MODES:
        raise PreviewSettingsError("source_link_mode 必须是 window 或 tab")
    return {
        "thumbnails_enabled": thumbnails,
        "realtime_limit": _realtime_value(
            payload,
            "realtime_limit",
            DEFAULT_REALTIME_LIMIT,
        ),
        "realtime_batch_size": _realtime_value(
            payload,
            "realtime_batch_size",
            DEFAULT_REALTIME_BATCH_SIZE,
        ),
        "source_link_mode": mode,
    }


def load_preview_settings(store: Any) -> dict[str, Any]:
    raw = store.get_setting(PREVIEW_SETTINGS_SETTING)
    if not raw:
        return dict(DEFAULT_PREVIEW_SETTINGS)
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        return dict(DEFAULT_PREVIEW_SETTINGS)
    if not isinstance(value, Mapping):
        return dict(DEFAULT_PREVIEW_SETTINGS)
    try:
        return validate_preview_settings(value)
    except PreviewSettingsError:
        return dict(DEFAULT_PREVIEW_SETTINGS)


def dump_preview_settings(setting: Mapping[str, Any]) -> str:
    return json.dumps(
        validate_preview_settings(setting),
        ensure_ascii=False,
        sort_keys=True,
    )
