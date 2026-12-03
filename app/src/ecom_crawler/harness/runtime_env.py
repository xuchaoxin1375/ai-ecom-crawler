"""Resolve the Python runtime used by build workspaces.

Build agents need the shared crawl baseline, not the host application's
runtime.  The baseline is created by ``scripts/setup_crawl_env.py`` and keeps
requests/httpx/parsers/browser libraries out of the app environment.  This
module only reads local metadata; it never installs packages.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CRAWL_BASE_ENV = "CRAWL_BASE_HOME"
BUILD_PYTHON_ENV = "ECOM_BUILD_PYTHON"
RUNTIME_SCHEMA_VERSION = 1
MAX_PACKAGES = 100

# The names most likely to be reached for in a build.  They are filtered
# against the actual baseline manifest so the prompt never promises a package
# that is not installed.
PACKAGE_HINTS = (
    "requests",
    "httpx",
    "beautifulsoup4",
    "lxml",
    "cssselect",
    "selectolax",
    "scrapling",
    "playwright",
    "patchright",
    "pyyaml",
    "pydantic",
    "curl-cffi",
    "browserforge",
)


@dataclass(frozen=True)
class CrawlBaseline:
    home: Path
    python: Path
    launcher: Path | None
    version: str | None
    package_count: int | None
    browser: str | None
    packages: tuple[str, ...]
    error: str | None = None

    @property
    def available(self) -> bool:
        return self.error is None and self.python.is_file()


@dataclass(frozen=True)
class BuildPython:
    path: Path
    source: str
    baseline: CrawlBaseline
    warnings: tuple[str, ...] = ()

    @property
    def available(self) -> bool:
        return self.path.is_file()

    @property
    def baseline_available(self) -> bool:
        return self.baseline.available


def default_crawl_base_home() -> Path:
    """Return the same default path used by ``setup_crawl_env.py``."""

    override = os.environ.get(CRAWL_BASE_ENV)
    if override:
        return Path(override).expanduser()
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            return Path(local) / "crawl-base"
        return Path.home() / ".crawl-base"
    data = os.environ.get("XDG_DATA_HOME")
    if data:
        return Path(data) / "crawl-base"
    return Path.home() / ".local" / "share" / "crawl-base"


def _venv_python(home: Path) -> Path:
    if os.name == "nt":
        return home / ".venv" / "Scripts" / "python.exe"
    return home / ".venv" / "bin" / "python"


def _launcher(home: Path) -> Path | None:
    candidate = home / "bin" / (
        "crawl-python.cmd" if os.name == "nt" else "crawl-python"
    )
    return candidate if candidate.is_file() else None


def _package_names(payload: dict[str, Any]) -> tuple[str, ...]:
    raw = payload.get("packages")
    if not isinstance(raw, list):
        return ()
    names: list[str] = []
    for item in raw[:MAX_PACKAGES]:
        if isinstance(item, dict):
            name = item.get("name")
        else:
            name = item
        if isinstance(name, str) and name.strip():
            names.append(name.strip())
    return tuple(names)


def read_crawl_baseline(home: str | Path | None = None) -> CrawlBaseline:
    """Read ``baseline.json`` without creating or repairing anything."""

    base = (
        Path(home).expanduser()
        if home is not None
        else default_crawl_base_home()
    )
    baseline_path = base / "baseline.json"
    try:
        raw = json.loads(baseline_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return CrawlBaseline(
            home=base,
            python=_venv_python(base),
            launcher=_launcher(base),
            version=None,
            package_count=None,
            browser=None,
            packages=(),
            error="baseline.json not found",
        )
    except (OSError, json.JSONDecodeError) as exc:
        return CrawlBaseline(
            home=base,
            python=_venv_python(base),
            launcher=_launcher(base),
            version=None,
            package_count=None,
            browser=None,
            packages=(),
            error=f"baseline.json is not readable: {exc}",
        )
    if not isinstance(raw, dict):
        return CrawlBaseline(
            home=base,
            python=_venv_python(base),
            launcher=_launcher(base),
            version=None,
            package_count=None,
            browser=None,
            packages=(),
            error="baseline.json is not an object",
        )

    raw_python = raw.get("python")
    if isinstance(raw_python, str) and raw_python.strip():
        python_path = Path(raw_python).expanduser()
        if not python_path.is_absolute():
            python_path = base / python_path
    else:
        python_path = _venv_python(base)
    python_path = python_path.resolve()

    packages = _package_names(raw)
    package_count = raw.get("package_count")
    if not isinstance(package_count, int) or isinstance(package_count, bool):
        package_count = len(packages) or None
    version = raw.get("baseline")
    browser = raw.get("browser")
    error = None
    if not python_path.is_file():
        error = f"baseline Python not found: {python_path}"

    return CrawlBaseline(
        home=base.resolve(),
        python=python_path,
        launcher=_launcher(base),
        version=str(version) if version else None,
        package_count=package_count,
        browser=str(browser) if browser else None,
        packages=packages,
        error=error,
    )


def resolve_build_python(
    explicit: str | Path | None = None,
) -> BuildPython:
    """Resolve the interpreter used by the build agent.

    Precedence: explicit manager override, ``ECOM_BUILD_PYTHON``, the shared
    crawl baseline, then the host app interpreter.  An invalid explicit value
    or environment override raises so a misconfiguration is not silent.
    """

    baseline = read_crawl_baseline()
    warnings: list[str] = []

    if explicit is not None:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ValueError(f"build Python is not a file: {path}")
        return BuildPython(
            path=path.resolve(),
            source="explicit",
            baseline=baseline,
            warnings=tuple(warnings),
        )

    configured = os.environ.get(BUILD_PYTHON_ENV, "").strip()
    if configured:
        path = Path(configured).expanduser()
        if not path.is_file():
            raise ValueError(f"{BUILD_PYTHON_ENV} is not a file: {path}")
        return BuildPython(
            path=path.resolve(),
            source="env",
            baseline=baseline,
            warnings=tuple(warnings),
        )

    if baseline.available:
        return BuildPython(
            path=baseline.python,
            source="crawl_baseline",
            baseline=baseline,
            warnings=tuple(warnings),
        )

    warnings.append(
        "shared crawl baseline unavailable; using the host app Python"
    )
    return BuildPython(
        path=Path(sys.executable).resolve(),
        source="host",
        baseline=baseline,
        warnings=tuple(warnings),
    )


def package_hints(build_python: BuildPython) -> list[str]:
    if not build_python.baseline_available:
        return []
    installed = set(build_python.baseline.packages)
    return [name for name in PACKAGE_HINTS if name in installed]


def runtime_payload(build_python: BuildPython) -> dict[str, Any]:
    baseline = build_python.baseline
    return {
        "schema_version": RUNTIME_SCHEMA_VERSION,
        "build_python": str(build_python.path),
        "source": build_python.source,
        "available": build_python.available,
        "package_hints": package_hints(build_python),
        "warnings": list(build_python.warnings),
        "crawl_baseline": {
            "available": baseline.available,
            "home": str(baseline.home),
            "version": baseline.version,
            "python": str(baseline.python),
            "launcher": str(baseline.launcher) if baseline.launcher else None,
            "package_count": baseline.package_count,
            "browser": baseline.browser,
            "packages": list(baseline.packages[:MAX_PACKAGES]),
            "error": baseline.error,
        },
        "host_python": sys.executable,
    }


def child_environment_overlay(
    build_python: BuildPython, base_path: str | None = None
) -> dict[str, str]:
    """Return the build-shell environment overlay.

    Prepending the interpreter directory makes bare ``python`` resolve to the
    build runtime, including for one-off probe scripts the agent writes.
    """

    base = os.environ.get("PATH", "") if base_path is None else base_path
    directory = str(build_python.path.parent)
    return {
        "PATH": f"{directory}{os.pathsep}{base}" if base else directory,
        BUILD_PYTHON_ENV: str(build_python.path),
    }


def format_agent_rules(build_python: BuildPython) -> str:
    baseline = build_python.baseline
    if build_python.source == "crawl_baseline":
        source = (
            "shared crawl baseline "
            f"`{baseline.version or 'unknown'}`"
            f" ({baseline.package_count or '?'} packages)"
        )
    elif build_python.source == "env":
        source = f"explicit `{BUILD_PYTHON_ENV}`"
    elif build_python.source == "explicit":
        source = "build manager override"
    else:
        source = "host app Python fallback; shared crawl baseline is unavailable"

    hints = package_hints(build_python)
    hint_text = ", ".join(hints) if hints else "none recorded"
    lines = [
        "## Python runtime",
        "",
        f"- Build Python: `{build_python.path}` ({source}).",
        "- Use this interpreter for every Python probe, fetch, parser and",
        "  screenshot script. The build shell puts it first on `PATH`, so",
        "  `python` should resolve to it; prefer the explicit path in reusable",
        "  commands.",
        f"- Key crawl libraries: {hint_text}.",
        "- `check_rule.py` switches to this interpreter and only reads workspace",
        "  files. Do not install packages into it; if a package is genuinely",
        "  missing, use `request_dependency` or record the blocker.",
    ]
    if not build_python.baseline_available:
        lines.extend(
            [
                "- The shared crawl baseline is missing or invalid. Do not create",
                "  a venv or install globally; report the missing runtime and use",
                "  `request_dependency` if it is allowed.",
            ]
        )
    return "\n".join(lines) + "\n"


def format_brief_line(build_python: BuildPython) -> str:
    return (
        f"- Runtime: build Python is `{build_python.path}`; see `AGENTS.md` "
        "for available crawl libraries. Do not install packages."
    )
