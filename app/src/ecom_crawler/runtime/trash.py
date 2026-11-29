"""File quarantine helpers for deleted records.

The ledger owns the snapshot and the trash table.  This module only moves
task output directories and rule files into ``_trash`` and back, so the store
never needs to know about filesystem layout.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from .cleanup import remove_task_files


def trash_root(root: Path) -> Path:
    return Path(root) / "_trash"


def trash_relative(trash_id: str) -> str:
    return f"_trash/{trash_id}"


def _safe_child(root: Path, name: str) -> Path:
    root = Path(root).resolve()
    candidate = (root / name).resolve()
    if candidate.parent != root or candidate.name != name:
        raise ValueError(f"invalid trash path component: {name}")
    return candidate


def _path_stats(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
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


def move_run_dirs_to_trash(
    out_root: Path, task_ids: list[str], trash_id: str
) -> dict[str, Any]:
    """Move run directories to ``_trash/<trash_id>`` and drop process data.

    The whole directory is moved first so a failed move leaves the original
    run untouched.  Process files are then removed inside the quarantine;
    results, summaries and other files stay for restore.
    """

    root = Path(out_root)
    destination_root = trash_root(root) / trash_id
    moved: list[str] = []
    missing: list[str] = []
    residual_paths: list[str] = []
    errors: list[str] = []
    bytes_count = 0
    process_bytes = 0
    process_files = 0
    files_count = 0

    for task_id in task_ids:
        try:
            source = _safe_child(root, task_id)
        except ValueError as exc:
            residual_paths.append(task_id)
            errors.append(f"{task_id}: {exc}")
            continue
        if not source.exists():
            missing.append(task_id)
            continue
        destination = destination_root / task_id
        if destination.exists():
            residual_paths.append(f"{task_id}: trash destination already exists")
            errors.append(f"{task_id}: trash destination already exists")
            continue
        try:
            destination_root.mkdir(parents=True, exist_ok=True)
            os.replace(source, destination)
        except OSError as exc:
            residual_paths.append(task_id)
            errors.append(f"{task_id}: {exc}")
            continue
        moved.append(task_id)
        removed = remove_task_files(destination, "details")  # type: ignore[arg-type]
        process_bytes += int(removed["bytes"])
        process_files += int(removed["files"])
        residual_paths.extend(
            f"{task_id}/{item}" if item != "." else task_id
            for item in removed["residual_paths"]
        )
        errors.extend(f"{task_id}: {item}" for item in removed["errors"])
        kept_bytes, kept_files = _path_stats(destination)
        bytes_count += kept_bytes
        files_count += kept_files

    return {
        "moved": moved,
        "missing": missing,
        "bytes": bytes_count,
        "files": files_count,
        "process_bytes": process_bytes,
        "process_files": process_files,
        "residual_paths": residual_paths,
        "errors": errors,
    }


def restore_run_dirs_from_trash(
    out_root: Path, trash_id: str, task_ids: list[str]
) -> dict[str, Any]:
    root = Path(out_root)
    source_root = trash_root(root) / trash_id
    restored: list[str] = []
    missing: list[str] = []
    conflicts: list[str] = []
    for task_id in task_ids:
        source = source_root / task_id
        destination = _safe_child(root, task_id)
        if not source.exists():
            missing.append(task_id)
            continue
        if destination.exists():
            conflicts.append(task_id)
            continue
        os.replace(source, destination)
        restored.append(task_id)
    return {
        "restored": restored,
        "missing": missing,
        "conflicts": conflicts,
    }


def purge_trash_files(out_root: Path, trash_id: str) -> dict[str, Any]:
    path = trash_root(out_root) / trash_id
    if not path.exists():
        return {"bytes": 0, "files": 0, "residual_paths": [], "errors": []}
    bytes_count, files_count = _path_stats(path)
    residual_paths: list[str] = []
    errors: list[str] = []
    try:
        shutil.rmtree(path)
    except OSError as exc:
        residual_paths.append(str(path))
        errors.append(str(exc))
    return {
        "bytes": bytes_count,
        "files": files_count,
        "residual_paths": residual_paths,
        "errors": errors,
    }


def move_rule_file_to_trash(
    rules_root: Path, relative_path: str, trash_id: str
) -> dict[str, Any]:
    root = Path(rules_root).resolve()
    source = (root / relative_path).resolve()
    if not source.is_relative_to(root):
        raise ValueError("rule file is outside the rules directory")
    if not source.is_file():
        return {"moved": False, "bytes": 0, "missing": True}
    destination = trash_root(root) / trash_id / source.name
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        raise ValueError("trash destination already exists")
    bytes_count = source.stat().st_size
    os.replace(source, destination)
    return {"moved": True, "bytes": bytes_count, "missing": False}


def restore_rule_file(
    rules_root: Path, trash_id: str, relative_path: str
) -> dict[str, Any]:
    root = Path(rules_root).resolve()
    source = trash_root(root) / trash_id / Path(relative_path).name
    destination = (root / relative_path).resolve()
    if not destination.is_relative_to(root):
        raise ValueError("rule file is outside the rules directory")
    if not source.is_file():
        return {"restored": False, "missing": True}
    if destination.exists():
        return {"restored": False, "conflict": True}
    destination.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, destination)
    return {"restored": True, "missing": False}


def purge_rule_trash(rules_root: Path, trash_id: str) -> dict[str, Any]:
    path = trash_root(rules_root) / trash_id
    if not path.exists():
        return {"bytes": 0, "files": 0, "residual_paths": [], "errors": []}
    bytes_count, files_count = _path_stats(path)
    try:
        shutil.rmtree(path)
    except OSError as exc:
        return {
            "bytes": bytes_count,
            "files": files_count,
            "residual_paths": [str(path)],
            "errors": [str(exc)],
        }
    return {
        "bytes": bytes_count,
        "files": files_count,
        "residual_paths": [],
        "errors": [],
    }


def find_orphan_trash_dirs(root: Path, known_ids: set[str]) -> list[str]:
    base = trash_root(root)
    if not base.is_dir():
        return []
    return sorted(
        entry.name
        for entry in base.iterdir()
        if entry.is_dir() and entry.name not in known_ids and entry.name != "_orphan"
    )
