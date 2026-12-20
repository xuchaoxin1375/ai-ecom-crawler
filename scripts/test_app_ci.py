"""Regression checks for the job selector, run directly by app.yml."""

import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path
from unittest.mock import patch

from app_ci import event_plan, select_jobs


class SelectionTests(unittest.TestCase):
    def test_single_layer_inputs(self) -> None:
        for plan, paths in {
            "frontend": ["app/frontend/README.md", "app/frontend/src/page.tsx"],
            "backend": [
                "app/tests/test_web.py",
                "app/src/ecom_crawler/runtime/store.py",
                "app/pyproject.toml",
                "app/uv.lock",
                "app/tools/export_openapi.py",
                "docs/示例/example.json",
                "docs/engine/engine-capabilities.md",
                "experiments/r06/tests/test_schema.py",
                "scripts/live_probe.py",
            ],
            "none": ["docs/23-测试策略.md", "desktop/package.json", "README.md"],
        }.items():
            for path in paths:
                with self.subTest(path=path):
                    self.assertEqual(select_jobs([path, "docs/specs/README.md"]), plan)

    def test_shared_unknown_and_mixed_inputs_run_everything(self) -> None:
        for path in (
            "docs/schema/manifest.schema.json",
            "app/schemas/openapi.json",
            "app/src/ecom_crawler/web/app.py",
            "app/.python-version",
            ".nvmrc",
            ".github/workflows/app.yml",
            "scripts/app_ci.py",
            "scripts/test_app_ci.py",
            "app/frontend/tools/check.py",
            "app/new-layer/input",
            "unknown.config",
        ):
            with self.subTest(path=path):
                self.assertEqual(select_jobs([path]), "all")
        self.assertEqual(select_jobs([]), "all")
        self.assertEqual(select_jobs(["app/frontend/a.ts", "app/tests/test_b.py"]), "all")
        docs = [f"docs/{i}.md" for i in range(310)]
        self.assertEqual(select_jobs([*docs, "scripts/live_probe.py"]), "backend")

    def test_missing_or_unusable_ranges_run_everything(self) -> None:
        for event in ("merge_group", "workflow_dispatch", "unknown"):
            self.assertEqual(event_plan(event, "a" * 40, "b" * 40), "all")
        for base in ("0" * 40, "", "bad-range"):
            self.assertEqual(event_plan("push", base, "b" * 40), "all")
        with patch(
            "app_ci.subprocess.check_output", side_effect=subprocess.CalledProcessError(1, "git")
        ):
            self.assertEqual(event_plan("push", "a" * 40, "b" * 40), "all")

    def test_git_preserves_unicode_and_newlines(self) -> None:
        for output, plan in (
            ("docs/示例/含 空格.json\0".encode(), "backend"),
            (b"app/frontend/a\nb.ts\0", "frontend"),
            (b"app/frontend/x.js\0incomplete", "all"),
            (b"app/frontend/\xff\0", "all"),
        ):
            with patch("app_ci.subprocess.check_output", return_value=output):
                self.assertEqual(event_plan("push", "a" * 40, "b" * 40), plan)

    def test_real_history_covers_push_pr_rename_and_delete(self) -> None:
        def git(*args: str) -> str:
            return subprocess.check_output(
                [
                    "git",
                    "-c",
                    "user.name=Fixture",
                    "-c",
                    "user.email=test@example.invalid",
                    "-c",
                    "commit.gpgSign=false",
                    "-c",
                    "core.hooksPath=disabled-hooks",
                    *args,
                ],
                text=True,
            ).strip()

        def commit() -> str:
            git("add", "-A")
            git("commit", "-qm", "fixture")
            return git("rev-parse", "HEAD")

        with tempfile.TemporaryDirectory() as root, chdir(root):
            git("init", "-q")
            Path("README.md").write_text("start", encoding="utf-8")
            start = commit()
            Path("app/frontend").mkdir(parents=True)
            Path("app/frontend/a.js").write_text("one", encoding="utf-8")
            base = commit()

            git("checkout", "-q", "--detach", start)
            example = Path("docs/示例/input.json")
            example.parent.mkdir(parents=True)
            example.write_text("{}", encoding="utf-8")
            commit()
            Path("README.md").write_text("updated", encoding="utf-8")
            head = commit()
            self.assertEqual(event_plan("push", start, head), "backend")
            self.assertEqual(event_plan("pull_request", base, head), "backend")
            self.assertEqual(event_plan("push", base, head), "all")

            target = Path("app/frontend/data.json")
            target.parent.mkdir(parents=True, exist_ok=True)
            example.rename(target)
            moved = commit()
            self.assertEqual(event_plan("push", head, moved), "all")
            target.unlink()
            self.assertEqual(event_plan("push", moved, commit()), "frontend")


if __name__ == "__main__":
    unittest.main()
