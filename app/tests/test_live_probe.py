from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "live_probe", ROOT / "scripts" / "live_probe.py"
)
assert SPEC is not None and SPEC.loader is not None
live_probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(live_probe)


TASK_PAYLOAD = {
    "task_id": "web-1",
    "state": "FINISHED",
    "outcome": "PARTIAL",
    "stop_reason": "BUDGET_EXHAUSTED",
    "stop_detail_code": "budget_max_products",
    "counts": {"valid_products": 1, "failed_products": 0},
    "can_continue": False,
    "rule": {
        "rule_id": "fixture-rule",
        "rule_version": "2026.11.29-1",
        "stale": None,
        "active_version": "2026.11.29-1",
    },
    "workbench": {
        "node_id": "n-1",
        "name": "Fixture task",
        "can_start": True,
        "blocked_reason": None,
        "sample_url": None,
        "definition": {"rule_id": "fixture-rule"},
    },
    "created_at": "2026-11-29T01:00:00Z",
    "started_at": "2026-11-29T01:00:01Z",
    "finished_at": "2026-11-29T01:00:02Z",
    "updated_at": "2026-11-29T01:00:02Z",
}


BUILD_PAYLOAD = {
    "build": {
        "build_id": "build-1",
        "state": "FINISHED",
        "outcome": "succeeded",
        "mode": "repair",
        "error": None,
        "error_class": None,
        "model": {
            "id": "deepseek-v4.1-flash",
            "providerID": "commandcode",
            "variant": "high",
        },
        "rule": {"rule_id": "fixture-rule", "rule_version": "2026.11.29-2"},
        "source_rule": {"rule_version": "2026.11.29-1"},
        "candidate_rule": {"rule_version": "2026.11.29-2"},
        "repair_round": 0,
        "repair_limit": 1,
        "repairs": [],
        "validation": {
            "status": "PASSED",
            "candidate_smoke": {
                "valid_products": 6,
                "failed_products": 0,
                "excluded_products": 0,
                "currencies": {"GBP": 6},
            },
        },
        "token_usage": {
            "input": 1000,
            "output": 200,
            "reasoning": 50,
            "cache": {"read": 20, "write": 0},
        },
        "created_at": "2026-11-29T01:00:00Z",
        "started_at": "2026-11-29T01:00:01Z",
        "finished_at": "2026-11-29T01:00:10Z",
        "elapsed_seconds": 9,
    }
}


class ProbeSummaryTests(unittest.TestCase):
    def test_task_summary_keeps_counts_and_workbench_context(self) -> None:
        summary = live_probe.summarize_task(TASK_PAYLOAD)

        self.assertEqual(summary["state"], "FINISHED")
        self.assertEqual(summary["counts"]["valid_products"], 1)
        self.assertTrue(summary["workbench"]["can_start"])
        self.assertEqual(summary["workbench"]["node_id"], "n-1")
        self.assertEqual(summary["rule"]["rule_version"], "2026.11.29-1")
        self.assertEqual(summary["quality"]["exception_count"], 0)

    def test_task_summary_surfaces_field_issue_samples(self) -> None:
        payload = {
            **TASK_PAYLOAD,
            "quality_exceptions": [
                {
                    "source_url": "https://example.test/p/1",
                    "field_issues": {"brand": "looks_like_availability_text"},
                }
            ],
        }
        summary = live_probe.summarize_task(payload)

        self.assertEqual(summary["quality"]["exception_count"], 1)
        self.assertEqual(summary["quality"]["field_issue_count"], 1)
        self.assertEqual(
            summary["quality"]["field_issue_samples"][0]["issues"],
            {"brand": "looks_like_availability_text"},
        )

    def test_build_summary_normalizes_model_and_validation(self) -> None:
        summary = live_probe.summarize_build(BUILD_PAYLOAD["build"])

        self.assertEqual(summary["model"]["provider"], "commandcode")
        self.assertEqual(summary["model"]["id"], "deepseek-v4.1-flash")
        self.assertEqual(summary["validation"]["status"], "PASSED")
        self.assertEqual(
            summary["validation"]["candidate_smoke"]["valid_products"], 6
        )
        self.assertEqual(summary["validation"]["status_reasons"], [])
        self.assertEqual(summary["token_usage"]["input"], 1000)

    def test_blocked_validation_is_reported_as_warning(self) -> None:
        blocked = {
            **BUILD_PAYLOAD["build"],
            "validation": {
                "status": "FAILED",
                "status_reasons": ["cross-version regression detected"],
                "candidate_smoke": {
                    "valid_products": 6,
                    "failed_products": 0,
                    "excluded_products": 0,
                    "currencies": {"GBP": 6},
                },
                "regression": {
                    "required": True,
                    "executed": True,
                    "checked": 5,
                    "regressions": [{"sample": "https://example.test/p/1"}],
                },
            },
        }
        summary = live_probe.summarize_build(blocked)
        warnings = live_probe.build_warnings(summary)

        self.assertEqual(summary["validation"]["regression"]["regression_count"], 1)
        self.assertEqual(warnings[0]["code"], "VALIDATION_BLOCKED")
        self.assertIn("cross-version regression", warnings[0]["message"])

    def test_health_summary_survives_missing_sections(self) -> None:
        summary = live_probe.summarize_health({"status": "ok"})

        self.assertEqual(summary["status"], "ok")
        self.assertIsNone(summary["frontend"]["kind"])


class JsonLdTests(unittest.TestCase):
    def test_extracts_product_group_and_brand(self) -> None:
        html = """
        <html><body>
        <script type="application/ld+json">
        {"@graph": [
          {"@type": "ProductGroup", "name": "Gate Table",
           "brand": {"@type": "Brand", "name": "X Display 3 Weeks"},
           "category": null,
           "offers": {"price": "1999.00", "priceCurrency": "GBP"}}
        ]}
        </script>
        <script type="application/ld+json">{not-json</script>
        </body></html>
        """
        parsed = live_probe.extract_jsonld(html)

        self.assertEqual(parsed["blocks"], 2)
        self.assertEqual(parsed["parsed_blocks"], 1)
        self.assertEqual(parsed["count"], 1)
        item = parsed["items"][0]
        self.assertEqual(item["name"], "Gate Table")
        self.assertEqual(item["brand"], "X Display 3 Weeks")
        self.assertEqual(item["price"], "1999.00")
        self.assertEqual(item["currency"], "GBP")

    def test_empty_product_jsonld_is_an_explicit_error(self) -> None:
        with self.assertRaises(live_probe.ProbeError) as ctx:
            live_probe.build_jsonld_data("<html><body>no data</body></html>", limit=5)

        self.assertEqual(ctx.exception.code, "EMPTY_RESULT")
        self.assertIn("0 个 ld+json", ctx.exception.hint or "")

    def test_limit_marks_truncated(self) -> None:
        payload = {
            "@type": "Product",
            "name": "one",
        }
        html = (
            '<script type="application/ld+json">'
            + json.dumps([payload, {**payload, "name": "two"}])
            + "</script>"
        )
        data = live_probe.build_jsonld_data(html, limit=1)

        self.assertTrue(data["truncated"])
        self.assertEqual(len(data["items"]), 1)


class WaitTests(unittest.TestCase):
    def test_wait_task_returns_final_payload(self) -> None:
        responses = [
            {"task_id": "web-1", "state": "RUNNING", "counts": {}},
            TASK_PAYLOAD,
        ]
        with (
            mock.patch.object(live_probe, "request_json", side_effect=responses),
            mock.patch.object(live_probe.time, "sleep"),
        ):
            payload = live_probe.wait_for_task(
                "web-1",
                base_url="http://127.0.0.1:8765",
                request_timeout=1,
                timeout=5,
                interval=0,
            )

        self.assertEqual(payload["state"], "FINISHED")

    def test_wait_task_timeout_reports_last_state(self) -> None:
        with (
            mock.patch.object(
                live_probe,
                "request_json",
                return_value={"task_id": "web-1", "state": "RUNNING", "counts": {}},
            ),
            mock.patch.object(live_probe.time, "sleep"),
            mock.patch.object(live_probe.time, "monotonic", side_effect=[0, 0, 2]),
            self.assertRaises(live_probe.ProbeError) as ctx,
        ):
            live_probe.wait_for_task(
                "web-1",
                base_url="http://127.0.0.1:8765",
                request_timeout=1,
                timeout=1,
                interval=0,
            )

        self.assertEqual(ctx.exception.code, "TIMEOUT")
        self.assertIn("RUNNING", ctx.exception.hint or "")


if __name__ == "__main__":
    unittest.main()
