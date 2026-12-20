"""Select complete application jobs from the Git range for one Actions event."""

import logging
import os
import re
import subprocess
from collections.abc import Iterable

logger = logging.getLogger(__name__)


def select_jobs(paths: Iterable[str]) -> str:
    backend = frontend = False
    seen = False
    for path in paths:
        seen = True
        if path.startswith(("app/src/ecom_crawler/web/", "app/schemas/", "docs/schema/")):
            # API and schema changes can affect both the server and its clients.
            return "all"
        if path.startswith("app/frontend/"):
            # Ruff scans all of app, including any future Python frontend tooling.
            if path.endswith((".py", ".pyi", ".ipynb")):
                return "all"
            frontend = True
        elif path.startswith(
            ("app/src/", "app/tests/", "app/tools/", "experiments/", "docs/示例/", "docs/engine/")
        ) or path in {"app/pyproject.toml", "app/uv.lock", "scripts/live_probe.py"}:
            backend = True
        elif path.startswith("desktop/") or (
            path.endswith(".md") and (path.startswith("docs/") or "/" not in path)
        ):
            continue
        else:
            # Shared configuration, this selector, workflows and unclassified inputs.
            return "all"

    if not seen or (backend and frontend):
        return "all"
    if backend:
        return "backend"
    if frontend:
        return "frontend"
    return "none"


def event_plan(event: str, base: str, head: str) -> str:
    if event not in {"push", "pull_request"}:
        return "all"
    if any(not re.fullmatch(r"[0-9a-f]{40}", sha) or sha == "0" * 40 for sha in (base, head)):
        return "all"

    # PRs include all changes since the fork point. Pushes cover the entire batch.
    revisions = f"{base}...{head}" if event == "pull_request" else f"{base}..{head}"
    try:
        raw = subprocess.check_output(
            ["git", "diff", "--name-only", "--no-renames", "-z", revisions, "--"]
        )
        # Preserve both sides of renames, non-ASCII paths and embedded newlines.
        if not raw.endswith(b"\0"):
            return "all"
        return select_jobs(raw[:-1].decode("utf-8").split("\0"))
    except (OSError, subprocess.CalledProcessError, UnicodeDecodeError):
        logger.info("Cannot determine changed paths. Running both application suites.")
        return "all"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    plan = event_plan(
        os.environ["GITHUB_EVENT_NAME"],
        os.environ.get("BASE_SHA", ""),
        os.environ.get("HEAD_SHA", ""),
    )
    print(f"Application CI plan: {plan}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        print(f"plan={plan}", file=output)
