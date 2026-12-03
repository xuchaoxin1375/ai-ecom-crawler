from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ecom_crawler.harness.runtime_env import (
    child_environment_overlay,
    format_agent_rules,
    format_brief_line,
    read_crawl_baseline,
    resolve_build_python,
    runtime_payload,
)


class BuildRuntimeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name) / "crawl-base"
        self.home.mkdir(parents=True)
        self.python = Path(sys.executable).resolve()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def write_baseline(self, *, packages: list[dict[str, str]] | None = None) -> None:
        payload = {
            "baseline": "2026.11.20",
            "python": str(self.python),
            "browser": "installed",
            "package_count": 3,
            "packages": packages
            or [
                {"name": "requests", "version": "2.34.2"},
                {"name": "lxml", "version": "6.1.3"},
                {"name": "cssselect", "version": "1.6.0"},
            ],
        }
        (self.home / "baseline.json").write_text(
            json.dumps(payload), encoding="utf-8"
        )

    def environment(self) -> dict[str, str]:
        return {
            "CRAWL_BASE_HOME": str(self.home),
            "ECOM_BUILD_PYTHON": "",
        }

    def test_reads_baseline_and_prefers_it_over_host(self) -> None:
        self.write_baseline()
        with mock.patch.dict(os.environ, self.environment(), clear=False):
            baseline = read_crawl_baseline()
            build = resolve_build_python()

        self.assertTrue(baseline.available)
        self.assertEqual(baseline.version, "2026.11.20")
        self.assertEqual(baseline.package_count, 3)
        self.assertEqual(build.source, "crawl_baseline")
        self.assertEqual(build.path, self.python)
        payload = runtime_payload(build)
        self.assertEqual(payload["source"], "crawl_baseline")
        self.assertTrue(payload["crawl_baseline"]["available"])
        self.assertIn("requests", payload["package_hints"])

    def test_missing_baseline_falls_back_to_host_with_warning(self) -> None:
        with mock.patch.dict(os.environ, self.environment(), clear=False):
            build = resolve_build_python()

        self.assertEqual(build.source, "host")
        self.assertFalse(build.baseline_available)
        self.assertTrue(build.warnings)
        self.assertIn("crawl baseline", format_agent_rules(build))

    def test_explicit_python_wins_and_invalid_environment_is_rejected(self) -> None:
        self.write_baseline()
        build = resolve_build_python(self.python)
        self.assertEqual(build.source, "explicit")

        with (
            mock.patch.dict(
                os.environ,
                {
                    "CRAWL_BASE_HOME": str(self.home),
                    "ECOM_BUILD_PYTHON": str(self.home / "missing-python.exe"),
                },
                clear=False,
            ),
            self.assertRaises(ValueError),
        ):
            resolve_build_python()

    def test_environment_overlay_puts_build_python_first(self) -> None:
        self.write_baseline()
        with mock.patch.dict(os.environ, self.environment(), clear=False):
            build = resolve_build_python()
        overlay = child_environment_overlay(build, base_path="C:/base-path")

        self.assertEqual(overlay["PATH"].split(os.pathsep)[0], str(self.python.parent))
        self.assertEqual(overlay["ECOM_BUILD_PYTHON"], str(self.python))

    def test_agent_rules_and_brief_name_the_build_python(self) -> None:
        self.write_baseline()
        with mock.patch.dict(os.environ, self.environment(), clear=False):
            build = resolve_build_python()

        rules = format_agent_rules(build)
        brief = format_brief_line(build)
        self.assertIn(str(self.python), rules)
        self.assertIn("Do not install packages", rules)
        self.assertIn("requests", rules)
        self.assertIn(str(self.python), brief)
        self.assertIn("Do not install packages", brief)


if __name__ == "__main__":
    unittest.main()
