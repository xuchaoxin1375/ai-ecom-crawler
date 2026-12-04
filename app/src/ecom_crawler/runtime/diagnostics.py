"""Bounded, redacted diagnostic bundles for support and post-mortems.

The bundle is built in memory, limited by uncompressed size, and only includes
whitelisted process evidence.  It never includes the ledger, rules, product
exports, page archives or browser profiles.
"""

from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .redaction import redact_text

SCHEMA = "ai-ecom-crawler.diagnostics"
VERSION = 1
MAX_TOTAL_BYTES = 20 * 1024 * 1024
MAX_TEXT_BYTES = 2 * 1024 * 1024
MAX_JSON_BYTES = 2 * 1024 * 1024

README = """AI Ecom Crawler diagnostics
===========================

This archive is a bounded, best-effort redacted snapshot for troubleshooting.
It is not a database backup and does not contain the task ledger, rules,
product CSV, page archives, browser profiles, cookies or request headers.

Contents vary by request:
- manifest.json: archive metadata and truncation/omission notes
- health.json: /api/health response at export time
- system.json: sanitized /api/system summary
- identity.json: process, version and startup identity
- logs/: recent application, access, startup and optional process logs
- task/: optional task summary, terminal result, event and request tails
- build/: optional build summary, trace, efficiency report and harness log

Limits:
- total uncompressed evidence: 20 MiB
- one text/JSON file: 2 MiB
- larger files are truncated or omitted; see manifest.json

Redaction is best-effort.  Review the archive before sharing it outside the
machine; page text and command output can still contain business information.
"""


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _tail_bytes(path: Path, limit: int) -> tuple[bytes, bool]:
    marker = b"... [truncated] ...\n"
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size > limit:
            read_limit = max(0, limit - len(marker))
            handle.seek(size - read_limit)
            data = handle.read()
            return marker + data, True
        return handle.read(), False


def _text_tail(path: Path, limit: int) -> tuple[str, bool]:
    data, truncated = _tail_bytes(path, limit)
    return redact_text(data.decode("utf-8", errors="replace")), truncated


def _json_bytes(payload: Any, limit: int) -> tuple[bytes, bool]:
    text = json.dumps(payload, ensure_ascii=False, indent=2, default=str) + "\n"
    if len(text.encode("utf-8")) <= limit:
        return redact_text(text).encode("utf-8"), False
    summary = {
        "truncated": True,
        "reason": "size",
        "original_bytes": len(text.encode("utf-8")),
    }
    return (
        json.dumps(summary, ensure_ascii=False, indent=2).encode("utf-8"),
        True,
    )


@dataclass
class _Bundle:
    max_total_bytes: int = MAX_TOTAL_BYTES
    reserve_bytes: int = 128 * 1024
    buffer: io.BytesIO = field(default_factory=io.BytesIO)
    archive: zipfile.ZipFile | None = None
    used: int = 0
    included: list[dict[str, Any]] = field(default_factory=list)
    omitted: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.archive = zipfile.ZipFile(self.buffer, "w", zipfile.ZIP_DEFLATED)

    def add_bytes(
        self,
        name: str,
        data: bytes,
        *,
        required: bool = False,
        truncated: bool = False,
        source: str | None = None,
    ) -> bool:
        if self.archive is None:
            return False
        if len(data) > MAX_TEXT_BYTES:
            data = data[:MAX_TEXT_BYTES] + b"\n... [truncated] ...\n"
            truncated = True
        limit = self.max_total_bytes if required else max(
            0, self.max_total_bytes - self.reserve_bytes
        )
        remaining = limit - self.used
        if len(data) > remaining:
            if not required:
                self.omitted.append(
                    {
                        "name": name,
                        "reason": "total_size_limit",
                        "bytes": len(data),
                    }
                )
                return False
            data = data[: max(0, remaining)]
            truncated = True
        if not data:
            self.omitted.append(
                {"name": name, "reason": "empty_or_no_space", "bytes": 0}
            )
            return False
        assert self.archive is not None
        self.archive.writestr(name, data)
        self.used += len(data)
        self.included.append(
            {
                "name": name,
                "bytes": len(data),
                "truncated": truncated,
                **({"source": source} if source else {}),
            }
        )
        return True

    def add_text(
        self,
        name: str,
        text: str,
        *,
        required: bool = False,
        truncated: bool = False,
        source: str | None = None,
    ) -> bool:
        return self.add_bytes(
            name,
            text.encode("utf-8"),
            required=required,
            truncated=truncated,
            source=source,
        )

    def add_json(
        self,
        name: str,
        payload: Any,
        *,
        required: bool = False,
        source: str | None = None,
    ) -> bool:
        data, truncated = _json_bytes(payload, MAX_JSON_BYTES)
        return self.add_bytes(
            name,
            data,
            required=required,
            truncated=truncated,
            source=source,
        )

    def add_tail(
        self,
        name: str,
        path: Path,
        *,
        required: bool = False,
        source: str | None = None,
    ) -> bool:
        if not path.is_file():
            self.omitted.append({"name": name, "reason": "missing", "source": str(path)})
            return False
        try:
            text, truncated = _text_tail(path, MAX_TEXT_BYTES)
        except OSError as exc:
            self.omitted.append(
                {
                    "name": name,
                    "reason": f"read_error: {type(exc).__name__}",
                    "source": str(path),
                }
            )
            return False
        return self.add_text(
            name,
            text,
            required=required,
            truncated=truncated,
            source=source or str(path),
        )

    def finish(self, manifest: dict[str, Any]) -> bytes:
        assert self.archive is not None
        self.add_text("README.txt", README, required=True)
        self.add_json(
            "manifest.json",
            {
                **manifest,
                "included": self.included,
                "omitted": self.omitted,
                "used_bytes": self.used,
                "limits": {
                    "max_total_bytes": self.max_total_bytes,
                    "max_text_bytes": MAX_TEXT_BYTES,
                    "max_json_bytes": MAX_JSON_BYTES,
                },
            },
            required=True,
            source="generated",
        )
        self.archive.close()
        return self.buffer.getvalue()


def build_diagnostics_bundle(
    *,
    app_version: str,
    identity: dict[str, Any],
    health: dict[str, Any],
    system: dict[str, Any],
    log_paths: Any,
    process_log: str | Path | None = None,
    task: dict[str, Any] | None = None,
    task_dir: str | Path | None = None,
    build: dict[str, Any] | None = None,
    build_dir: str | Path | None = None,
    max_total_bytes: int = MAX_TOTAL_BYTES,
) -> bytes:
    """Build one diagnostics zip.  Missing optional files become manifest notes."""

    bundle = _Bundle(max_total_bytes=max(1024, int(max_total_bytes)))
    generated_at = utc_now()
    bundle.add_json("health.json", health, required=True, source="/api/health")
    bundle.add_json("system.json", system, required=True, source="/api/system")
    bundle.add_json("identity.json", identity, required=True, source="runtime")

    log_dir = Path(log_paths.log_dir)
    bundle.add_tail("logs/startup.ndjson", Path(log_paths.startup), required=True)
    bundle.add_tail("logs/app.log", Path(log_paths.app), required=True)
    bundle.add_tail("logs/access.log", Path(log_paths.access))
    if process_log not in (None, ""):
        bundle.add_tail("logs/process.log", Path(str(process_log)))

    if task is not None:
        bundle.add_json("task/task.json", task, source="ledger")
    if task_dir is not None:
        directory = Path(task_dir)
        bundle.add_tail("task/task-result.json", directory / "task-result.json")
        bundle.add_tail("task/events.tail.ndjson", directory / "events.ndjson")
        bundle.add_tail("task/requests.tail.ndjson", directory / "requests.ndjson")
        bundle.add_tail("task/run-summary.json", directory / "run-summary.json")

    if build is not None:
        bundle.add_json("build/build.json", build, source="ledger")
    if build_dir is not None:
        directory = Path(build_dir)
        bundle.add_tail("build/trace.md", directory / "out" / "trace.md")
        bundle.add_tail(
            "build/agent-efficiency.json",
            directory / "out" / "evidence" / "agent-efficiency.json",
        )
        bundle.add_tail(
            "build/agent-efficiency.md",
            directory / "out" / "evidence" / "agent-efficiency.md",
        )
        bundle.add_tail("build/result.json", directory / "out" / "result.json")
        bundle.add_tail(
            "build/build-notes.md",
            directory / "out" / "evidence" / "build-notes.md",
        )
        bundle.add_tail("build/opencode.tail.log", directory / "logs" / "opencode.log")

    manifest = {
        "schema": SCHEMA,
        "version": VERSION,
        "generated_at": generated_at,
        "app_version": app_version,
        "log_dir": str(log_dir),
        "task_id": (task or {}).get("task_id"),
        "build_id": (build or {}).get("build_id"),
        "redaction": "best-effort; review before sharing",
    }
    return bundle.finish(manifest)
