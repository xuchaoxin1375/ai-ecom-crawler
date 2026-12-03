from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from ecom_crawler.harness.efficiency import (
    build_efficiency_report,
    load_efficiency_report,
    render_efficiency_markdown,
    write_efficiency_report,
)


class EfficiencyReportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "build-test"
        (self.workspace / "input").mkdir(parents=True)
        (self.workspace / "out" / "plan").mkdir(parents=True)
        (self.workspace / "out" / "evidence").mkdir(parents=True)
        (self.workspace / "out" / "plan" / "rule.yaml").write_text(
            'rule_id: "fixture"\n', encoding="utf-8"
        )
        (self.workspace / "input" / "build-task.json").write_text(
            json.dumps(
                {
                    "limits": {"max_seconds": 120},
                    "engine_capabilities": {
                        "version": "2026.12.03-1",
                        "sha256": "a" * 64,
                        "injected": True,
                    },
                    "skills": {
                        "items": [
                            {"id": "scrapling-official", "sha256": "b" * 64}
                        ]
                    },
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def trace(self) -> dict:
        return {
            "build_id": "build-test",
            "model": {"providerID": "fixture", "id": "model"},
            "counts": {
                "tools": 10,
                "failed_tools": 3,
                "by_tool": {"shell": 6, "read": 4},
                "messages": 4,
            },
            "tools": [
                {"name": "shell", "status": "completed", "duration_ms": 1000},
                {"name": "shell", "status": "failed", "duration_ms": 12000},
                {"name": "read", "status": "completed", "duration_ms": 100},
            ],
            "phases": [{"phase": "plan"}, {"phase": "build"}],
            "repairs": [{"round": 1}],
            "repair_limit": 1,
            "validation": {
                "status": "FAILED",
                "status_reasons": ["selector_not_found"],
            },
            "tokens": {"input": 100, "output": 20},
            "cost": 0.01,
            "time": {
                "created_at": "2026-12-03T10:00:00Z",
                "updated_at": "2026-12-03T10:01:30Z",
            },
            "limitations": [],
        }

    def test_report_uses_trace_counts_and_emits_review_signals(self) -> None:
        report = build_efficiency_report(
            build_id="build-test",
            workspace=self.workspace,
            trace=self.trace(),
            record=None,
        )

        self.assertEqual(report["schema_version"], 3)
        self.assertEqual(report["llm_calls"], 0)
        self.assertFalse(report["runtime"]["recorded"])
        self.assertEqual(report["tools"]["total"], 10)
        self.assertEqual(report["tools"]["failed"], 3)
        self.assertEqual(report["tools"]["by_tool"], {"shell": 6, "read": 4})
        self.assertEqual(report["repairs"], {"rounds": 1, "limit": 1})
        self.assertEqual(report["validation"]["status"], "FAILED")
        self.assertTrue(report["engine_capabilities"]["injected"])
        self.assertTrue(report["skills"]["scrapling_official_available"])
        codes = {signal["code"] for signal in report["signals"]}
        self.assertIn("failed_tools", codes)
        self.assertIn("auto_repair_used", codes)
        self.assertIn("validation_failed", codes)
        self.assertNotIn("engine_card_missing", codes)

    def test_nonzero_exit_and_failed_self_check_are_reported(self) -> None:
        trace = self.trace()
        trace["counts"] = {
            "tools": 1,
            "failed_tools": 0,
            "by_tool": {"shell": 1},
            "messages": 1,
        }
        trace["tools"] = [
            {
                "name": "shell",
                "status": "completed",
                "exit": 1,
                "duration_ms": 10,
                "output": "ERROR: SAMPLE_BLOCK_GAP\nFAILED: fix the ERROR lines",
            }
        ]

        report = build_efficiency_report(
            build_id="build-test",
            workspace=self.workspace,
            trace=trace,
        )

        self.assertEqual(report["tools"]["failed"], 1)
        self.assertEqual(report["tools"]["nonzero_exit"], 1)
        codes = {signal["code"] for signal in report["signals"]}
        self.assertIn("failed_tools", codes)
        self.assertIn("self_check_failed", codes)

    def test_missing_dependency_and_missing_baseline_are_reported(self) -> None:
        (self.workspace / "input" / "runtime.json").write_text(
            json.dumps(
                {
                    "build_python": "C:/crawl-base/.venv/Scripts/python.exe",
                    "source": "host",
                    "available": True,
                    "crawl_baseline": {
                        "available": False,
                        "version": None,
                        "error": "baseline.json not found",
                        "packages": [],
                    },
                }
            ),
            encoding="utf-8",
        )
        trace = self.trace()
        trace["tools"] = [
            {
                "name": "shell",
                "status": "completed",
                "exit": 1,
                "output": "ModuleNotFoundError: No module named 'requests'",
            },
            {
                "name": "shell",
                "status": "completed",
                "exit": 1,
                "output": "ModuleNotFoundError: No module named \"yaml\"",
            },
        ]

        report = build_efficiency_report(
            build_id="build-test",
            workspace=self.workspace,
            trace=trace,
        )

        codes = {signal["code"] for signal in report["signals"]}
        self.assertIn("missing_dependency", codes)
        self.assertIn("crawl_baseline_missing", codes)
        dependency = next(
            signal for signal in report["signals"]
            if signal["code"] == "missing_dependency"
        )
        self.assertEqual(dependency["evidence"]["modules"], ["requests", "yaml"])
        self.assertEqual(
            report["runtime"]["crawl_baseline"]["error"],
            "baseline.json not found",
        )
        self.assertIn("shared crawl baseline unavailable", report["limitations"])

    def test_engine_card_version_mismatch_emits_stale_signal(self) -> None:
        current = SimpleNamespace(version="2026.12.03-9")
        with mock.patch(
            "ecom_crawler.harness.efficiency.load_engine_capabilities",
            return_value=(current, {"injected": True}),
        ):
            report = build_efficiency_report(
                build_id="build-test",
                workspace=self.workspace,
                trace=self.trace(),
            )

        codes = {signal["code"] for signal in report["signals"]}
        self.assertIn("engine_card_stale", codes)
        self.assertEqual(report["engine_capabilities"]["current_version"], "2026.12.03-9")

    def test_missing_card_trace_and_rule_do_not_fabricate_success(self) -> None:
        (self.workspace / "input" / "build-task.json").write_text(
            "{}", encoding="utf-8"
        )
        (self.workspace / "out" / "plan" / "rule.yaml").unlink()

        report = build_efficiency_report(
            build_id="build-empty",
            workspace=self.workspace,
            trace={},
        )

        codes = {signal["code"] for signal in report["signals"]}
        self.assertIn("trace_missing", codes)
        self.assertIn("engine_card_missing", codes)
        self.assertIn("no_rule_output", codes)
        self.assertFalse(report["engine_capabilities"]["injected"])
        self.assertIsNone(report["timing"]["time_to_rule_ms"])

    def test_report_files_are_bounded_and_round_trip(self) -> None:
        report = build_efficiency_report(
            build_id="build-test",
            workspace=self.workspace,
            trace=self.trace(),
        )
        json_path, markdown_path = write_efficiency_report(self.workspace, report)

        self.assertTrue(json_path.is_file())
        self.assertTrue(markdown_path.is_file())
        loaded = load_efficiency_report(self.workspace)
        self.assertEqual(loaded["build_id"], "build-test")
        self.assertIn("## Signals", markdown_path.read_text(encoding="utf-8"))
        self.assertNotIn("tool_input", json.dumps(loaded, ensure_ascii=False))
        self.assertNotIn("tool_output", json.dumps(loaded, ensure_ascii=False))

    def test_markdown_does_not_include_tool_inputs_or_outputs(self) -> None:
        trace = self.trace()
        trace["tools"] = [
            {
                "name": "shell",
                "status": "failed",
                "duration_ms": 12,
                "input": "curl https://example.test/?token=secret",
                "output": "<html>secret page</html>",
            }
        ]
        report = build_efficiency_report(
            build_id="build-test", workspace=self.workspace, trace=trace
        )
        text = render_efficiency_markdown(report)
        self.assertNotIn("secret", text)
        self.assertNotIn("<html>", text)
        self.assertNotIn("curl", text)


if __name__ == "__main__":
    unittest.main()
