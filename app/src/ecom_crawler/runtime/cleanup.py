"""File-level helpers for the task data cleanup levels.

The ledger owns rows and markers; this module only classifies and removes
files inside a task output directory.  Keeping it separate lets the web layer
combine a preview with file statistics without giving the store knowledge of
the output root.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any, Literal

CleanupFileLevel = Literal["details", "results", "results_only", "full"]

CATEGORY_SUMMARY = "summary"
CATEGORY_RESULTS = "results"
CATEGORY_PROCESS = "process"
CATEGORY_OTHER = "other"
CATEGORIES = (
    CATEGORY_SUMMARY,
    CATEGORY_RESULTS,
    CATEGORY_PROCESS,
    CATEGORY_OTHER,
)

# The result summary is intentionally kept when only "results" is cleaned.
SUMMARY_FILES = frozenset(
    {
        "task-result.json",
        "task-result.previous.json",
        "run-summary.json",
    }
)
RESULT_FILES = frozenset({"products.csv", "records.jsonl", "urls.csv"})
RESULT_DIRS = frozenset({"diagnostics", "export"})
# ``products.jsonl`` is the runtime product stream; the final CSV and result
# summary are enough for a terminal run, so it belongs to process data.
PROCESS_FILES = frozenset(
    {
        "products.jsonl",
        "events.ndjson",
        "items.jsonl",
        "requests.ndjson",
        "task-progress.json",
        "adapter-context.json",
        "adapter.ndjson",
    }
)
PROCESS_DIRS = frozenset({"adapter-browser-profile"})

# Component-level cleanup is the target model.  The legacy category helpers
# above stay so old ``details``/``results`` requests and the trash path keep
# working while the UI migrates to component ids.
COMPONENTS: dict[str, dict[str, object]] = {
    "process.logs": {
        "label": "日志与事件",
        "parent": "process",
        "scope": "run",
        "space_class": "small",
        "space_hint": "通常较小",
        "blocks_continue": False,
        "deletes": ["events.ndjson"],
        "keeps": ["采集结果、运行摘要、运行记录"],
    },
    "process.products": {
        "label": "商品流与工作项",
        "parent": "process",
        "scope": "run",
        "space_class": "large",
        "space_hint": "随商品数增长",
        "blocks_continue": True,
        "deletes": ["products.jsonl", "items.jsonl", "task_items 行"],
        "keeps": ["采集结果、运行摘要、运行记录"],
    },
    "process.requests": {
        "label": "请求记录",
        "parent": "process",
        "scope": "run",
        "space_class": "medium",
        "space_hint": "随请求数增长",
        "blocks_continue": False,
        "deletes": ["requests.ndjson", "task_requests 行"],
        "keeps": ["采集结果、运行摘要、运行记录"],
    },
    "process.progress": {
        "label": "进度与适配器上下文",
        "parent": "process",
        "scope": "run",
        "space_class": "small",
        "space_hint": "通常较小",
        "blocks_continue": True,
        "deletes": ["task-progress.json", "adapter-context.json", "adapter.ndjson"],
        "keeps": ["采集结果、运行摘要、运行记录"],
    },
    "process.cache": {
        "label": "浏览器缓存",
        "parent": "process",
        "scope": "run",
        "space_class": "large",
        "space_hint": "任务输出中通常最大",
        "blocks_continue": False,
        "deletes": ["adapter-browser-profile/"],
        "keeps": ["采集结果、运行摘要、运行记录"],
    },
    "results.csv": {
        "label": "商品 CSV",
        "parent": "results",
        "scope": "run",
        "space_class": "deliverable",
        "space_hint": "可交付结果",
        "blocks_continue": True,
        "deletes": ["products.csv"],
        "keeps": ["过程数据、运行摘要、运行记录"],
    },
    "results.records": {
        "label": "明细与 URL",
        "parent": "results",
        "scope": "run",
        "space_class": "medium",
        "space_hint": "可交付明细",
        "blocks_continue": True,
        "deletes": ["records.jsonl", "urls.csv"],
        "keeps": ["过程数据、运行摘要、运行记录"],
    },
    "results.export": {
        "label": "导出文件",
        "parent": "results",
        "scope": "run",
        "space_class": "large",
        "space_hint": "可能是重复副本",
        "blocks_continue": False,
        "deletes": ["export/"],
        "keeps": ["商品 CSV、过程数据、运行摘要、运行记录"],
    },
    "results.diagnostics": {
        "label": "诊断文件",
        "parent": "results",
        "scope": "run",
        "space_class": "medium",
        "space_hint": "排查用，可能较大",
        "blocks_continue": False,
        "deletes": ["diagnostics/"],
        "keeps": ["商品 CSV、过程数据、运行摘要、运行记录"],
    },
    "summary.current": {
        "label": "当前运行摘要",
        "parent": "summary",
        "scope": "run",
        "space_class": "medium",
        "space_hint": "可能较大，建议保留",
        "blocks_continue": False,
        "deletes": ["task-result.json"],
        "keeps": ["过程数据、采集结果、运行记录"],
    },
    "summary.previous": {
        "label": "上一次运行摘要",
        "parent": "summary",
        "scope": "run",
        "space_class": "small",
        "space_hint": "通常较小",
        "blocks_continue": False,
        "deletes": ["task-result.previous.json"],
        "keeps": ["过程数据、采集结果、运行记录"],
    },
    "summary.run": {
        "label": "运行摘要副本",
        "parent": "summary",
        "scope": "run",
        "space_class": "small",
        "space_hint": "通常较小",
        "blocks_continue": False,
        "deletes": ["run-summary.json"],
        "keeps": ["过程数据、采集结果、运行记录"],
    },
    "other": {
        "label": "其他文件",
        "parent": "other",
        "scope": "run",
        "space_class": "unknown",
        "space_hint": "未分类文件",
        "blocks_continue": False,
        "deletes": ["未分类文件"],
        "keeps": ["已分类文件"],
    },
    "feedback": {
        "label": "验收反馈",
        "parent": "links",
        "scope": "run",
        "space_class": "none",
        "space_hint": "不占文件空间",
        "blocks_continue": False,
        "deletes": ["quality_feedback 行"],
        "keeps": ["运行、结果、过程数据"],
    },
    "batch_links": {
        "label": "分组关联",
        "parent": "links",
        "scope": "run",
        "space_class": "none",
        "space_hint": "不占文件空间",
        "blocks_continue": False,
        "deletes": ["batch_sites 指针"],
        "keeps": ["批次本身、运行、结果"],
    },
    "run_record": {
        "label": "运行记录",
        "parent": "records",
        "scope": "run",
        "space_class": "total",
        "space_hint": "含该运行的全部数据",
        "blocks_continue": False,
        "deletes": ["tasks 行、运行映射、运行级组件"],
        "keeps": ["任务配置（除非同时删除）"],
    },
    "task_config": {
        "label": "任务配置和树节点",
        "parent": "records",
        "scope": "task",
        "space_class": "none",
        "space_hint": "不占文件空间",
        "blocks_continue": False,
        "deletes": ["workbench_task_defs、workbench_nodes"],
        "keeps": ["运行、结果、过程数据"],
    },
    "rule_files": {
        "label": "规则文件",
        "parent": "rule",
        "scope": "shared",
        "space_class": "key",
        "space_hint": "关键但通常很小",
        "blocks_continue": False,
        "deletes": ["规则 YAML 和版本记录"],
        "keeps": ["构建记录、审计"],
    },
    "build_workspace": {
        "label": "构建工作区",
        "parent": "build",
        "scope": "build",
        "space_class": "large",
        "space_hint": "单个 2–50 MB",
        "blocks_continue": False,
        "deletes": ["out/builds/<build_id>"],
        "keeps": ["构建记录、已激活规则文件"],
    },
}

COMPONENT_ORDER: tuple[str, ...] = (
    "process.logs",
    "process.products",
    "process.requests",
    "process.progress",
    "process.cache",
    "results.csv",
    "results.records",
    "results.export",
    "results.diagnostics",
    "summary.current",
    "summary.previous",
    "summary.run",
    "other",
    "feedback",
    "batch_links",
    "run_record",
    "task_config",
    "rule_files",
    "build_workspace",
)

PROCESS_COMPONENTS: tuple[str, ...] = (
    "process.logs",
    "process.products",
    "process.requests",
    "process.progress",
    "process.cache",
)
RESULT_COMPONENTS: tuple[str, ...] = (
    "results.csv",
    "results.records",
    "results.export",
    "results.diagnostics",
)
SUMMARY_COMPONENTS: tuple[str, ...] = (
    "summary.current",
    "summary.previous",
    "summary.run",
)
RUN_FILE_COMPONENTS: tuple[str, ...] = (
    *PROCESS_COMPONENTS,
    *RESULT_COMPONENTS,
    *SUMMARY_COMPONENTS,
    "other",
)

COMPONENT_CATEGORY: dict[str, str] = {
    **{component: "process" for component in PROCESS_COMPONENTS},
    **{component: "results" for component in RESULT_COMPONENTS},
    **{component: "summary" for component in SUMMARY_COMPONENTS},
    "other": "other",
}

COMPONENT_FILE_TARGETS: dict[str, frozenset[str]] = {
    "process.logs": frozenset({"events.ndjson"}),
    "process.products": frozenset({"products.jsonl", "items.jsonl"}),
    "process.requests": frozenset({"requests.ndjson"}),
    "process.progress": frozenset(
        {"task-progress.json", "adapter-context.json", "adapter.ndjson"}
    ),
    "results.csv": frozenset({"products.csv"}),
    "results.records": frozenset({"records.jsonl", "urls.csv"}),
    "summary.current": frozenset({"task-result.json"}),
    "summary.previous": frozenset({"task-result.previous.json"}),
    "summary.run": frozenset({"run-summary.json"}),
}

COMPONENT_DIR_TARGETS: dict[str, frozenset[str]] = {
    "process.cache": frozenset({"adapter-browser-profile"}),
    "results.export": frozenset({"export"}),
    "results.diagnostics": frozenset({"diagnostics"}),
}

LEVEL_COMPONENTS: dict[str, tuple[str, ...]] = {
    "details": PROCESS_COMPONENTS,
    "results_only": RESULT_COMPONENTS,
    "results": (*PROCESS_COMPONENTS, *RESULT_COMPONENTS),
}



def classify_relative(path: Path) -> str:
    """Return the retention category for a task-relative file path."""

    parts = path.parts
    if not parts:
        return CATEGORY_OTHER
    if len(parts) > 1:
        if parts[0] in RESULT_DIRS:
            return CATEGORY_RESULTS
        if parts[0] in PROCESS_DIRS:
            return CATEGORY_PROCESS
        return CATEGORY_OTHER
    name = parts[0]
    if name in SUMMARY_FILES:
        return CATEGORY_SUMMARY
    if name in RESULT_FILES:
        return CATEGORY_RESULTS
    if name in PROCESS_FILES:
        return CATEGORY_PROCESS
    return CATEGORY_OTHER


def _empty_categories() -> dict[str, dict[str, int]]:
    return {category: {"bytes": 0, "files": 0} for category in CATEGORIES}


def _directory_stats(path: Path) -> tuple[int, int]:
    total_bytes = 0
    files = 0
    for directory, _, filenames in os.walk(path):
        for filename in filenames:
            try:
                total_bytes += (Path(directory) / filename).stat().st_size
                files += 1
            except OSError:
                continue
    return total_bytes, files


def scan_task_dir(task_dir: Path) -> dict[str, Any]:
    """Classify every file below ``task_dir`` without following symlinks."""

    task_dir = Path(task_dir)
    categories = _empty_categories()
    if not task_dir.exists():
        return {
            "bytes": 0,
            "files": 0,
            "categories": categories,
        }

    total_bytes = 0
    total_files = 0
    for directory, _, filenames in os.walk(task_dir):
        for filename in filenames:
            path = Path(directory) / filename
            try:
                size = path.stat().st_size
            except OSError:
                continue
            category = classify_relative(path.relative_to(task_dir))
            categories[category]["bytes"] += size
            categories[category]["files"] += 1
            total_bytes += size
            total_files += 1
    return {
        "bytes": total_bytes,
        "files": total_files,
        "categories": categories,
    }


def classify_component(relative: Path) -> str:
    """Return the cleanup component for a task-relative file path."""

    parts = relative.parts
    if not parts:
        return "other"
    first = parts[0]
    for component, dirs in COMPONENT_DIR_TARGETS.items():
        if first in dirs:
            return component
    if len(parts) == 1:
        for component, files in COMPONENT_FILE_TARGETS.items():
            if first in files:
                return component
    return "other"


KNOWN_TOP_LEVEL_NAMES = frozenset(
    {
        *(
            name
            for names in COMPONENT_FILE_TARGETS.values()
            for name in names
        ),
        *(
            name
            for names in COMPONENT_DIR_TARGETS.values()
            for name in names
        ),
    }
)


def scan_task_components(task_dir: Path) -> dict[str, Any]:
    """Classify every file below ``task_dir`` by cleanup component."""

    task_dir = Path(task_dir)
    components = {
        component: {"bytes": 0, "files": 0}
        for component in RUN_FILE_COMPONENTS
    }
    categories = _empty_categories()
    total_bytes = 0
    total_files = 0
    if not task_dir.exists():
        return {
            "bytes": 0,
            "files": 0,
            "components": components,
            "categories": categories,
        }

    for directory, _, filenames in os.walk(task_dir):
        for filename in filenames:
            path = Path(directory) / filename
            try:
                size = path.stat().st_size
            except OSError:
                continue
            component = classify_component(path.relative_to(task_dir))
            bucket = components.setdefault(component, {"bytes": 0, "files": 0})
            bucket["bytes"] += size
            bucket["files"] += 1
            category = COMPONENT_CATEGORY.get(component, "other")
            categories[category]["bytes"] += size
            categories[category]["files"] += 1
            total_bytes += size
            total_files += 1
    return {
        "bytes": total_bytes,
        "files": total_files,
        "components": components,
        "categories": categories,
    }


def component_targets(task_dir: Path, components: list[str] | tuple[str, ...]) -> list[Path]:
    """Resolve top-level files/directories for the requested components."""

    task_dir = Path(task_dir)
    wanted_files: set[str] = set()
    wanted_dirs: set[str] = set()
    include_other = False
    for component in components:
        if component == "other":
            include_other = True
            continue
        wanted_files.update(COMPONENT_FILE_TARGETS.get(component, frozenset()))
        wanted_dirs.update(COMPONENT_DIR_TARGETS.get(component, frozenset()))

    targets: list[Path] = []
    seen: set[str] = set()
    if not task_dir.is_dir():
        return targets
    for path in sorted(task_dir.iterdir(), key=lambda item: item.name):
        if path.name in seen:
            continue
        is_dir_target = (
            path.is_dir()
            and not path.is_symlink()
            and path.name in wanted_dirs
        )
        is_file_target = path.name in wanted_files and (
            path.is_file() or path.is_symlink()
        )
        is_other_target = (
            include_other
            and path.name not in KNOWN_TOP_LEVEL_NAMES
            and (path.is_file() or path.is_symlink() or path.is_dir())
        )
        if is_dir_target or is_file_target or is_other_target:
            targets.append(path)
            seen.add(path.name)
    return targets


def remove_task_components(
    task_dir: Path, components: list[str] | tuple[str, ...]
) -> dict[str, Any]:
    """Remove exactly the requested component files and directories."""

    task_dir = Path(task_dir)
    targets = component_targets(task_dir, components)
    removed_bytes = 0
    removed_files = 0
    residual_paths: list[str] = []
    errors: list[str] = []

    for target in targets:
        try:
            if target.is_symlink() or target.is_file():
                size = target.stat().st_size
                target.unlink()
                removed_bytes += size
                removed_files += 1
            elif target.is_dir():
                size, files = _directory_stats(target)
                shutil.rmtree(target)
                removed_bytes += size
                removed_files += files
        except OSError as exc:
            try:
                relative = str(target.relative_to(task_dir)) or "."
            except ValueError:
                relative = str(target)
            residual_paths.append(relative)
            errors.append(f"{relative}: {exc}")

    return {
        "bytes": removed_bytes,
        "files": removed_files,
        "residual_paths": residual_paths,
        "errors": errors,
        "status": "PARTIAL" if residual_paths else "DONE",
    }


def level_components(level: str) -> tuple[str, ...]:
    """Map a legacy cleanup level to the component set it used to remove."""

    if level == "full":
        return RUN_FILE_COMPONENTS
    return LEVEL_COMPONENTS.get(level, ())


def _targets_for_level(task_dir: Path, level: CleanupFileLevel) -> list[Path]:
    if level == "full":
        return [task_dir] if task_dir.exists() else []

    wanted_files = set(PROCESS_FILES)
    wanted_dirs = set(PROCESS_DIRS)
    if level == "results":
        wanted_files.update(RESULT_FILES)
        wanted_dirs.update(RESULT_DIRS)
    elif level == "results_only":
        wanted_files = set(RESULT_FILES)
        wanted_dirs = set(RESULT_DIRS)

    targets: list[Path] = []
    if not task_dir.is_dir():
        return targets
    for path in sorted(task_dir.iterdir(), key=lambda item: item.name):
        is_dir_target = (
            path.is_dir()
            and not path.is_symlink()
            and path.name in wanted_dirs
        )
        is_file_target = path.name in wanted_files and (
            path.is_file() or path.is_symlink()
        )
        if is_dir_target or is_file_target:
            targets.append(path)
    return targets


def remove_task_files(task_dir: Path, level: CleanupFileLevel) -> dict[str, Any]:
    """Remove files for ``details``/``results``/``results_only``, or the whole run directory.

    Partial failures are reported instead of raised so the web layer can write
    an audit record and return a readable residual list.
    """

    task_dir = Path(task_dir)
    targets = _targets_for_level(task_dir, level)
    removed_bytes = 0
    removed_files = 0
    residual_paths: list[str] = []
    errors: list[str] = []

    for target in targets:
        try:
            if target.is_symlink() or target.is_file():
                size = target.stat().st_size
                target.unlink()
                removed_bytes += size
                removed_files += 1
            elif target.is_dir():
                size, files = _directory_stats(target)
                shutil.rmtree(target)
                removed_bytes += size
                removed_files += files
        except OSError as exc:
            try:
                relative = str(target.relative_to(task_dir)) or "."
            except ValueError:
                relative = str(target)
            residual_paths.append(relative)
            errors.append(f"{relative}: {exc}")

    return {
        "bytes": removed_bytes,
        "files": removed_files,
        "residual_paths": residual_paths,
        "errors": errors,
        "status": "PARTIAL" if residual_paths else "DONE",
    }
