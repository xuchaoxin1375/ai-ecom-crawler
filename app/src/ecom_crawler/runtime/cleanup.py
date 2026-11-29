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

CleanupFileLevel = Literal["details", "results", "full"]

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


def _targets_for_level(task_dir: Path, level: CleanupFileLevel) -> list[Path]:
    if level == "full":
        return [task_dir] if task_dir.exists() else []

    wanted_files = set(PROCESS_FILES)
    wanted_dirs = set(PROCESS_DIRS)
    if level == "results":
        wanted_files.update(RESULT_FILES)
        wanted_dirs.update(RESULT_DIRS)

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
    """Remove files for ``details``/``results``, or the whole run directory.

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
