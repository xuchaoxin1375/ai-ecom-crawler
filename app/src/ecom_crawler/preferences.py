"""Portable preferences export and import.

The app ledger is not a backup format. This module deliberately exposes a
small allowlist of user-facing preferences: the build model pool, its budget,
collection defaults, preview display settings and the optional image proxy.
Credentials, access control, paths and task data are never included.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .build_models import BuildModelPool, ModelPoolError
from .builds import (
    MODEL_DEFAULT_SETTING,
    MODEL_POOL_SETTING,
    ONBOARDING_BUDGET_SETTING,
)
from .collection_policy import (
    COLLECTION_POLICY_SETTING,
    CollectionPolicyError,
    dump_collection_policy,
    load_collection_policy,
    validate_collection_policy,
)
from .image_proxy import (
    IMAGE_PROXY_SETTING,
    ImageProxyConfigError,
    dump_image_proxy,
    load_image_proxy,
    validate_image_proxy,
)
from .preview_settings import (
    PREVIEW_SETTINGS_SETTING,
    PreviewSettingsError,
    dump_preview_settings,
    load_preview_settings,
    validate_preview_settings,
)

logger = logging.getLogger(__name__)

PREFERENCES_SCHEMA = "ai-ecom-crawler.preferences"
PREFERENCES_VERSION = 1
MAX_PREFERENCES_BYTES = 1024 * 1024

MODEL_POOL_SECTION = "model_pool"
BUILD_BUDGET_SECTION = "build_budget"
COLLECTION_POLICY_SECTION = "collection_policy"
PREVIEW_SETTINGS_SECTION = "preview_settings"
IMAGE_PROXY_SECTION = "image_proxy"

PORTABLE_SECTIONS = (
    MODEL_POOL_SECTION,
    BUILD_BUDGET_SECTION,
    COLLECTION_POLICY_SECTION,
    PREVIEW_SETTINGS_SECTION,
    IMAGE_PROXY_SECTION,
)
DEFAULT_EXPORT_SECTIONS = (
    MODEL_POOL_SECTION,
    BUILD_BUDGET_SECTION,
    COLLECTION_POLICY_SECTION,
    PREVIEW_SETTINGS_SECTION,
)
MODEL_SECTIONS = frozenset({MODEL_POOL_SECTION, BUILD_BUDGET_SECTION})

# Never accept these from a file. They are either secrets, security state,
# machine paths or data that belongs to the ledger/task workflow.
FORBIDDEN_SECTIONS = frozenset(
    {
        "access",
        "auth",
        "security",
        "secrets",
        "secret",
        "token",
        "session",
        "paths",
        "desktop",
    }
)

_BUDGET_FIELDS = ("max_seconds", "max_input_tokens", "max_output_tokens")
_BUDGET_RANGES = {
    "max_seconds": (60, 7200),
    "max_input_tokens": (1000, 100_000_000),
    "max_output_tokens": (1000, 10_000_000),
}


class PreferencesError(ValueError):
    """A preference file cannot be exported or imported safely."""


@dataclass(frozen=True)
class PreferencesIssue:
    section: str | None
    code: str
    message: str

    def as_dict(self) -> dict[str, str]:
        row = {"code": self.code, "message": self.message}
        if self.section:
            row["section"] = self.section
        return row


@dataclass
class PreferencesValidation:
    sections: dict[str, Any] = field(default_factory=dict)
    warnings: list[PreferencesIssue] = field(default_factory=list)
    errors: list[PreferencesIssue] = field(default_factory=list)
    model_pool: BuildModelPool | None = None

    @property
    def valid(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "sections": self.sections,
            "warnings": [item.as_dict() for item in self.warnings],
            "errors": [item.as_dict() for item in self.errors],
        }


@dataclass
class PreferencesImportResult:
    applied: list[str]
    warnings: list[PreferencesIssue]
    backup: Path
    settings: dict[str, Any]


class PreferencesValidationError(ValueError):
    def __init__(self, validation: PreferencesValidation) -> None:
        self.validation = validation
        super().__init__("preferences validation failed")


def _now_iso() -> str:
    return (
        datetime.now(UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%SZ")


def _issue(
    section: str | None, code: str, message: str
) -> PreferencesIssue:
    return PreferencesIssue(section=section, code=code, message=message)


def _section_set(
    sections: Sequence[str] | None,
    *,
    default: Sequence[str] = DEFAULT_EXPORT_SECTIONS,
) -> list[str]:
    if sections is None:
        return list(default)
    if isinstance(sections, (str, bytes)) or not isinstance(sections, Sequence):
        raise PreferencesError("sections must be a list")
    result: list[str] = []
    for item in sections:
        if not isinstance(item, str) or item not in PORTABLE_SECTIONS:
            raise PreferencesError(f"unknown preference section: {item!r}")
        if item in result:
            raise PreferencesError(f"duplicate preference section: {item}")
        result.append(item)
    if not result:
        raise PreferencesError("at least one preference section is required")
    return result


def _validate_model_pool(
    value: Any, build_manager: Any
) -> tuple[dict[str, Any], BuildModelPool]:
    if not isinstance(value, Mapping):
        raise PreferencesError("model_pool must be an object")
    unknown = sorted(set(value) - {"refs", "default_ref"})
    if unknown:
        raise PreferencesError(f"unknown model_pool field: {unknown[0]}")
    refs = value.get("refs")
    if not isinstance(refs, list):
        raise PreferencesError("model_pool.refs must be a list")
    if len(refs) > 16:
        raise PreferencesError("model_pool allows at most 16 models")
    if any(not isinstance(item, str) or not item.strip() for item in refs):
        raise PreferencesError("model_pool.refs must contain non-empty strings")
    default_ref = value.get("default_ref")
    if default_ref is not None and not isinstance(default_ref, str):
        raise PreferencesError("model_pool.default_ref must be a string or null")
    inherit_env = not bool(getattr(build_manager, "isolate_env", True))
    try:
        candidate = BuildModelPool(
            ",".join(refs), inherit_env=inherit_env
        )
        candidate.set_default(default_ref)
    except ModelPoolError as exc:
        raise PreferencesError(str(exc)) from exc
    return (
        {"refs": candidate.refs(), "default_ref": candidate.default_ref},
        candidate,
    )


def _validate_build_budget(value: Any) -> dict[str, int] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise PreferencesError("build_budget must be an object or null")
    unknown = sorted(set(value) - set(_BUDGET_FIELDS))
    if unknown:
        raise PreferencesError(f"unknown build_budget field: {unknown[0]}")
    result: dict[str, int] = {}
    for key in _BUDGET_FIELDS:
        item = value.get(key)
        minimum, maximum = _BUDGET_RANGES[key]
        if isinstance(item, bool) or not isinstance(item, int):
            raise PreferencesError(f"build_budget.{key} must be an integer")
        if item < minimum or item > maximum:
            raise PreferencesError(
                f"build_budget.{key} must be between {minimum} and {maximum}"
            )
        result[key] = item
    return result


def _validate_section(
    name: str,
    value: Any,
    build_manager: Any,
) -> tuple[Any, BuildModelPool | None]:
    if name == MODEL_POOL_SECTION:
        return _validate_model_pool(value, build_manager)
    if name == BUILD_BUDGET_SECTION:
        return _validate_build_budget(value), None
    if name == COLLECTION_POLICY_SECTION:
        if not isinstance(value, Mapping):
            raise PreferencesError("collection_policy must be an object")
        return validate_collection_policy(value), None
    if name == PREVIEW_SETTINGS_SECTION:
        if not isinstance(value, Mapping):
            raise PreferencesError("preview_settings must be an object")
        return validate_preview_settings(value), None
    if name == IMAGE_PROXY_SECTION:
        if not isinstance(value, Mapping):
            raise PreferencesError("image_proxy must be an object")
        return validate_image_proxy(value), None
    raise PreferencesError(f"unknown preference section: {name}")


def validate_bundle(
    bundle: Any,
    sections: Sequence[str] | None,
    *,
    build_manager: Any = None,
    model_available: bool = True,
) -> PreferencesValidation:
    """Validate a preference bundle without writing anything."""
    result = PreferencesValidation()
    try:
        selected = _section_set(sections)
    except PreferencesError as exc:
        result.errors.append(_issue(None, "INVALID_SELECTION", str(exc)))
        return result

    if not isinstance(bundle, Mapping):
        result.errors.append(
            _issue(None, "INVALID_BUNDLE", "偏好文件必须是 JSON 对象")
        )
        return result
    if bundle.get("schema") != PREFERENCES_SCHEMA:
        result.errors.append(
            _issue(None, "UNSUPPORTED_SCHEMA", "无法识别的偏好文件类型")
        )
    version = bundle.get("version")
    if version != PREFERENCES_VERSION:
        result.errors.append(
            _issue(
                None,
                "UNSUPPORTED_VERSION",
                f"不支持的偏好版本：{version!r}；当前只支持 {PREFERENCES_VERSION}",
            )
        )
    raw_sections = bundle.get("sections")
    if not isinstance(raw_sections, Mapping):
        result.errors.append(
            _issue(None, "INVALID_SECTIONS", "偏好文件的 sections 必须是对象")
        )
        return result

    forbidden = sorted(set(raw_sections) & FORBIDDEN_SECTIONS)
    if forbidden:
        result.errors.append(
            _issue(
                None,
                "FORBIDDEN_SECTION",
                f"偏好文件包含不允许导入的安全分区：{forbidden[0]}",
            )
        )
        return result

    unknown = sorted(set(raw_sections) - set(PORTABLE_SECTIONS))
    for name in unknown:
        result.warnings.append(
            _issue(name, "UNKNOWN_SECTION", f"忽略未知分区：{name}")
        )

    if not model_available:
        for name in selected:
            if name in MODEL_SECTIONS:
                result.errors.append(
                    _issue(
                        name,
                        "MODEL_UNAVAILABLE",
                        "构建服务未启用，不能导入模型池或接入预算",
                    )
                )

    for name in selected:
        if name not in raw_sections:
            result.errors.append(
                _issue(name, "MISSING_SECTION", f"文件缺少选中分区：{name}")
            )
            continue
        if name in MODEL_SECTIONS and not model_available:
            continue
        try:
            normalized, candidate = _validate_section(
                name, raw_sections[name], build_manager
            )
        except (
            PreferencesError,
            CollectionPolicyError,
            PreviewSettingsError,
            ImageProxyConfigError,
        ) as exc:
            result.errors.append(
                _issue(name, "INVALID_SECTION", str(exc))
            )
            continue
        result.sections[name] = normalized
        if candidate is not None:
            result.model_pool = candidate

    if IMAGE_PROXY_SECTION in selected and IMAGE_PROXY_SECTION in result.sections:
        result.warnings.append(
            _issue(
                IMAGE_PROXY_SECTION,
                "DEVICE_RELATED",
                "图片代理可能与目标设备的网络环境不匹配，请确认后再使用",
            )
        )
    if not result.errors:
        logger.debug("preferences validation passed: %s", selected)
    return result


def export_bundle(
    store: Any,
    build_manager: Any,
    sections: Sequence[str] | None = None,
    *,
    app_version: str | None = None,
    strict: bool = False,
) -> tuple[dict[str, Any], list[PreferencesIssue]]:
    """Build a portable bundle from the current settings.

    ``strict`` makes unavailable sections an error; the download endpoint uses
    it so a requested model section cannot silently disappear. The settings
    snapshot endpoint uses the lenient form and reports a warning instead.
    """
    selected = _section_set(sections)
    warnings: list[PreferencesIssue] = []
    payload: dict[str, Any] = {}

    for name in selected:
        if name in MODEL_SECTIONS and build_manager is None:
            message = "构建服务未启用，无法导出模型配置"
            if strict:
                raise PreferencesError(message)
            warnings.append(_issue(name, "MODEL_UNAVAILABLE", message))
            continue
        if name == MODEL_POOL_SECTION:
            payload[name] = {
                "refs": build_manager.model_pool.refs(),
                "default_ref": build_manager.model_pool.default_ref,
            }
            if build_manager.model_pool_source == "env":
                warnings.append(
                    _issue(
                        name,
                        "MODEL_SOURCE_ENV",
                        "当前模型池来自环境变量；导入后会成为页面配置",
                    )
                )
        elif name == BUILD_BUDGET_SECTION:
            budget, override = build_manager.onboarding_budget()
            payload[name] = budget if override else None
        elif name == COLLECTION_POLICY_SECTION:
            payload[name] = load_collection_policy(store)
        elif name == PREVIEW_SETTINGS_SECTION:
            payload[name] = load_preview_settings(store)
        elif name == IMAGE_PROXY_SECTION:
            payload[name] = load_image_proxy(store)

    return (
        {
            "schema": PREFERENCES_SCHEMA,
            "version": PREFERENCES_VERSION,
            "exported_at": _now_iso(),
            "app_version": app_version,
            "sections": payload,
        },
        warnings,
    )


def _write_backup(backup_dir: Path, bundle: Mapping[str, Any]) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    base = f"preferences-{_stamp()}"
    path = backup_dir / f"{base}.json"
    counter = 1
    while path.exists():
        path = backup_dir / f"{base}-{counter}.json"
        counter += 1
    path.write_text(
        json.dumps(bundle, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path


def import_preferences(
    store: Any,
    build_manager: Any,
    bundle: Any,
    sections: Sequence[str] | None,
    *,
    app_version: str | None = None,
    backup_dir: Path | None = None,
    model_available: bool = True,
) -> PreferencesImportResult:
    """Validate and atomically replace the selected settings sections."""
    if getattr(store, "read_only", False):
        raise PreferencesError("task ledger is read-only")
    validation = validate_bundle(
        bundle,
        sections,
        build_manager=build_manager,
        model_available=model_available,
    )
    if not validation.valid:
        raise PreferencesValidationError(validation)

    selected = list(validation.sections)
    current, _ = export_bundle(
        store,
        build_manager,
        selected,
        app_version=app_version,
        strict=True,
    )
    target_dir = backup_dir or (Path(store.path).parent / "backups")
    try:
        backup = _write_backup(target_dir, current)
    except OSError as exc:
        raise PreferencesError(f"无法写入导入备份：{exc}") from exc

    changes: dict[str, str | None] = {}
    if MODEL_POOL_SECTION in validation.sections:
        pool = validation.sections[MODEL_POOL_SECTION]
        changes[MODEL_POOL_SETTING] = ",".join(pool["refs"])
        changes[MODEL_DEFAULT_SETTING] = pool["default_ref"]
    if BUILD_BUDGET_SECTION in validation.sections:
        budget = validation.sections[BUILD_BUDGET_SECTION]
        changes[ONBOARDING_BUDGET_SETTING] = (
            json.dumps(budget) if budget is not None else None
        )
    if COLLECTION_POLICY_SECTION in validation.sections:
        changes[COLLECTION_POLICY_SETTING] = dump_collection_policy(
            validation.sections[COLLECTION_POLICY_SECTION]
        )
    if PREVIEW_SETTINGS_SECTION in validation.sections:
        changes[PREVIEW_SETTINGS_SETTING] = dump_preview_settings(
            validation.sections[PREVIEW_SETTINGS_SECTION]
        )
    if IMAGE_PROXY_SECTION in validation.sections:
        changes[IMAGE_PROXY_SETTING] = dump_image_proxy(
            validation.sections[IMAGE_PROXY_SECTION]
        )

    store.apply_settings(changes)
    if validation.model_pool is not None:
        build_manager.install_model_pool(validation.model_pool)

    settings, _ = export_bundle(
        store,
        build_manager,
        selected,
        app_version=app_version,
        strict=True,
    )
    logger.info(
        "preferences imported: sections=%s backup=%s",
        ",".join(selected),
        backup,
    )
    return PreferencesImportResult(
        applied=selected,
        warnings=validation.warnings,
        backup=backup,
        settings=settings,
    )
