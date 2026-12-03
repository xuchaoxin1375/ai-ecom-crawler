from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CARD_MAX_BYTES = 8 * 1024
CARD_ENV = "ECOM_ENGINE_CAPABILITIES"
CARD_RELATIVE_PATH = Path("docs") / "engine" / "engine-capabilities.md"


def _parse_frontmatter(text: str) -> dict[str, str]:
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end < 0:
        return {}
    values: dict[str, str] = {}
    for line in text[3:end].splitlines():
        key, separator, value = line.partition(":")
        if not separator:
            continue
        cleaned = value.strip().strip("\"'")
        if key.strip():
            values[key.strip()] = cleaned
    return values


def _candidate_paths() -> list[Path]:
    candidates: list[Path] = []
    configured = os.environ.get(CARD_ENV, "").strip()
    if configured:
        candidates.append(Path(configured).expanduser())
    # app/src/ecom_crawler/harness/capabilities.py -> repository root
    repo_root = Path(__file__).resolve().parents[4]
    candidates.append(repo_root / CARD_RELATIVE_PATH)
    candidates.append(Path.cwd() / CARD_RELATIVE_PATH)
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in candidates:
        resolved = path.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        unique.append(resolved)
    return unique


@dataclass(frozen=True)
class EngineCapabilities:
    version: str
    updated: str
    sha256: str
    source_path: str
    text: str

    def metadata(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "updated": self.updated or None,
            "sha256": self.sha256,
            "source_path": self.source_path,
            "injected": True,
        }


def load_engine_capabilities() -> tuple[EngineCapabilities | None, dict[str, Any]]:
    """Load the repository engine capability card without failing a build."""
    for path in _candidate_paths():
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except OSError as exc:
            return None, {"injected": False, "reason": f"read_error: {exc}"}
        if len(raw) > CARD_MAX_BYTES:
            return None, {
                "injected": False,
                "reason": "too_large",
                "source_path": path.as_posix(),
            }
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            return None, {
                "injected": False,
                "reason": "invalid_utf8",
                "source_path": path.as_posix(),
            }
        meta = _parse_frontmatter(text)
        version = meta.get("version", "").strip()
        if not version:
            return None, {
                "injected": False,
                "reason": "version_missing",
                "source_path": path.as_posix(),
            }
        return (
            EngineCapabilities(
                version=version,
                updated=meta.get("updated", "").strip(),
                sha256=hashlib.sha256(raw).hexdigest(),
                source_path=path.as_posix(),
                text=text,
            ),
            {
                "version": version,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "source_path": path.as_posix(),
                "injected": True,
            },
        )
    return None, {"injected": False, "reason": "missing"}
