from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ecom_crawler.runtime.identity import code_fingerprint, frontend_info, git_info


class IdentityTests(unittest.TestCase):
    def test_code_fingerprint_tracks_python_content(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "pkg"
            root.mkdir()
            source = root / "module.py"
            source.write_text("VALUE = 1\n", encoding="utf-8")
            code_fingerprint.cache_clear()
            first = code_fingerprint(root)
            self.assertEqual(len(first), 16)
            self.assertEqual(code_fingerprint(root), first)
            source.write_text("VALUE = 2\n", encoding="utf-8")
            code_fingerprint.cache_clear()
            self.assertNotEqual(code_fingerprint(root), first)

    def test_frontend_info_reports_missing_and_built_index(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            dist = Path(temporary) / "dist"
            self.assertEqual(
                frontend_info(dist),
                {"exists": False, "sha256": None, "built_at": None},
            )
            dist.mkdir()
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            info = frontend_info(dist)
            self.assertTrue(info["exists"])
            self.assertEqual(len(info["sha256"]), 16)
            self.assertTrue(str(info["built_at"]).endswith("Z"))

    def test_git_info_reads_head_and_changes_from_one_status(self) -> None:
        oid = "a" * 40
        self.addCleanup(git_info.cache_clear)
        for head, branch, change, dirty in (
            (oid, "main", "", False),
            (oid, "(detached)", "1 .M N... 100644 100644 100644 a b file\n", True),
            (oid, "main", "? untracked.txt\n", True),
            ("(initial)", "main", "", False),
            ("(initial)", "main", "? first.txt\n", True),
        ):
            with self.subTest(head=head, branch=branch, change=change), patch(
                "ecom_crawler.runtime.identity.subprocess.run"
            ) as run:
                run.return_value = subprocess.CompletedProcess(
                    [], 0, stdout=f"# branch.oid {head}\n# branch.head {branch}\n{change}"
                )
                git_info.cache_clear()
                root = Path("fixture")
                expected = {"commit": None if head == "(initial)" else oid, "dirty": dirty}
                self.assertEqual(git_info(root), expected)
                self.assertEqual(git_info(root), expected)
                run.assert_called_once()
                self.assertIn("--porcelain=v2", run.call_args.args[0])
                self.assertIn("--branch", run.call_args.args[0])

    def test_git_info_keeps_commit_if_status_fails(self) -> None:
        oid = "b" * 40

        def git(args, **kwargs):
            if "status" in args:
                return subprocess.CompletedProcess(args, 1, stdout="")
            return subprocess.CompletedProcess(args, 0, stdout=oid + "\n")

        self.addCleanup(git_info.cache_clear)
        with patch("ecom_crawler.runtime.identity.subprocess.run", side_effect=git):
            self.assertEqual(git_info("failed-status"), {"commit": oid, "dirty": None})

    def test_git_info_outside_repository_is_null(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            info = git_info(temporary)
            self.assertIsNone(info["commit"])
            self.assertIsNone(info["dirty"])


if __name__ == "__main__":
    unittest.main()
