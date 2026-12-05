from __future__ import annotations

import json
import unittest

from ecom_crawler.harness.opencode_events import normalize_event
from ecom_crawler.harness.trace import (
    REASONING_TOTAL_LIMIT,
    build_trace,
    render_trace_markdown,
    strip_ansi,
    summarize_tool_change,
    summarize_tool_write,
)


def export_payload() -> dict:
    return {
        "info": {
            "model": {
                "providerID": "opencode-go",
                "id": "deepseek-v4.1-flash",
                "variant": "high",
            },
            "outcome": "succeeded",
            "tokens": {"input": 10, "output": 2, "reasoning": 3},
            "cost": 0,
            "time": {"created": 1795377284047, "updated": 1795377287602},
        },
        "messages": [
            {"type": "user", "time": {"created": 1795377284047}},
            {
                "type": "assistant",
                "time": {"created": 1795377285000},
                "content": [
                    {
                        "type": "reasoning",
                        "text": "private thought api_key=abc123",
                        "time": {"created": 1795377285100},
                    },
                    {
                        "type": "tool",
                        "name": "shell",
                        "time": {
                            "created": 1795377285200,
                            "completed": 1795377286200,
                        },
                        "state": {
                            "status": "completed",
                            "input": {"command": "curl https://example.test"},
                            "content": [{"type": "text", "text": "ok"}],
                            "metadata": {"exit": 0, "truncated": False},
                        },
                    },
                    {"type": "text", "text": "DONE token=secret"},
                    {"type": "unknown", "text": "drop me"},
                ],
            },
        ],
    }


class TraceTests(unittest.TestCase):
    def test_default_trace_drops_reasoning_and_redacts(self) -> None:
        trace = build_trace(
            export_payload(),
            build_id="build-1",
            model=None,
        )
        self.assertEqual(trace["counts"]["tools"], 1)
        self.assertEqual(trace["counts"]["reasoning_parts"], 0)
        self.assertEqual(trace["reasoning"], [])
        self.assertEqual(trace["tools"][0]["name"], "shell")
        self.assertIn("curl", trace["tools"][0]["input"]["command"])
        self.assertIn("DONE", trace["messages"][0]["text"])
        self.assertNotIn("abc123", str(trace))
        self.assertNotIn("private thought", str(trace))
        self.assertEqual(trace["model"]["variant"], "high")

    def test_event_normalization_reasoning_switch(self) -> None:
        raw = {
            "type": "session.reasoning.delta",
            "data": {"delta": "private thought"},
        }
        hidden = normalize_event(raw)
        self.assertEqual(hidden.type, "reasoning_event")
        self.assertEqual(hidden.data, {"redacted": True})
        shown = normalize_event(raw, capture_reasoning=True)
        self.assertEqual(shown.type, "reasoning")
        self.assertEqual(shown.data["delta"], "private thought")

    def test_html_tool_output_is_suppressed(self) -> None:
        payload = export_payload()
        payload["messages"][1]["content"][1]["state"]["content"] = [
            {"type": "text", "text": "<!doctype html><html><body>page</body></html>"}
        ]
        trace = build_trace(payload, build_id="build-1", model=None)
        output = trace["tools"][0]["output"]
        self.assertIn("HTML output suppressed", output)
        self.assertNotIn("<html", output)

    def test_ansi_control_sequences_are_removed_from_tool_output(self) -> None:
        payload = export_payload()
        payload["messages"][1]["content"][1]["state"]["content"] = [
            {
                "type": "text",
                "text": "\x1b[31;1mParserError:\x1b[0m\n\x1b[32;1mOK\x1b[0m",
            }
        ]
        trace = build_trace(payload, build_id="build-1", model=None)
        output = trace["tools"][0]["output"]
        self.assertEqual(output, "ParserError:\nOK")
        self.assertNotIn("\x1b", str(trace))
        self.assertEqual(strip_ansi("\x1b[33;1mwarn\x1b[0m"), "warn")

    def test_usage_event_keeps_tokens_and_cost(self) -> None:
        event = normalize_event(
            {
                "type": "session.usage.updated",
                "data": {
                    "sessionID": "ses_1",
                    "tokens": {
                        "input": 10,
                        "output": 2,
                        "reasoning": 1,
                        "cache": {"read": 5, "write": 0},
                    },
                    "cost": 0.25,
                },
            }
        )
        self.assertEqual(event.type, "other")
        self.assertEqual(event.data["tokens"]["input"], 10)
        self.assertEqual(event.data["tokens"]["cache"]["read"], 5)
        self.assertEqual(event.data["cost"], 0.25)

    def test_capture_reasoning_keeps_truncated_reasoning(self) -> None:
        trace = build_trace(
            export_payload(),
            build_id="build-1",
            model=None,
            capture_reasoning=True,
        )
        self.assertEqual(trace["counts"]["reasoning_parts"], 1)
        self.assertTrue(trace["reasoning_retained"])
        self.assertIn("private thought", trace["reasoning"][0]["text"])
        self.assertNotIn("abc123", str(trace))
        markdown = render_trace_markdown(trace)
        self.assertIn("Reasoning (local review only)", markdown)
        self.assertIn("build-1", markdown)

    def test_reasoning_total_cap_keeps_recent_parts(self) -> None:
        payload = export_payload()
        payload["messages"] = [
            {
                "type": "assistant",
                "time": {"created": 1795377285000 + index * 1000},
                "content": [
                    {
                        "type": "reasoning",
                        "text": f"part-{index} " + "x" * 10990,
                        "time": {"created": 1795377285100 + index * 1000},
                    }
                ],
            }
            for index in range(10)
        ]
        trace = build_trace(
            payload,
            build_id="build-1",
            model=None,
            capture_reasoning=True,
        )

        self.assertLessEqual(
            sum(len(item["text"]) for item in trace["reasoning"]),
            REASONING_TOTAL_LIMIT,
        )
        self.assertEqual(
            trace["counts"]["reasoning_chars"],
            sum(len(item["text"]) for item in trace["reasoning"]),
        )
        self.assertIn("part-9", trace["reasoning"][-1]["text"])
        self.assertNotIn("part-0", str(trace["reasoning"]))
        self.assertTrue(trace["reasoning"][0]["text"].startswith("…"))

    def test_trace_records_repair_rounds(self) -> None:
        trace = build_trace(
            export_payload(),
            build_id="build-1",
            model=None,
            repairs=[
                {
                    "round": 1,
                    "error": "BuildError: invalid CSS selector",
                    "resolved": True,
                    "started_at": "2026-11-23T04:00:00Z",
                    "finished_at": "2026-11-23T04:01:00Z",
                }
            ],
            repair_limit=1,
        )
        self.assertEqual(trace["repair_limit"], 1)
        self.assertEqual(trace["repairs"][0]["round"], 1)
        markdown = render_trace_markdown(trace)
        self.assertIn("Automatic repair rounds", markdown)
        self.assertIn("Round 1 (resolved", markdown)

    def test_summarize_tool_change_builds_line_hunks(self) -> None:
        change = summarize_tool_change(
            "edit",
            {
                "filePath": "out/plan/rule.yaml",
                "oldString": "alpha\nbeta\ngamma\ndelta\n",
                "newString": "alpha\nbeta changed\ngamma\ndelta\n",
            },
        )
        self.assertIsNotNone(change)
        assert change is not None
        self.assertEqual(change["path"], "out/plan/rule.yaml")
        self.assertEqual(change["additions"], 1)
        self.assertEqual(change["deletions"], 1)
        self.assertFalse(change["truncated"])
        self.assertEqual(len(change["hunks"]), 1)
        lines = change["hunks"][0]["lines"]
        removed = next(line for line in lines if line["type"] == "remove")
        added = next(line for line in lines if line["type"] == "add")
        self.assertEqual(removed["old_line"], 2)
        self.assertIsNone(removed["new_line"])
        self.assertEqual(added["new_line"], 2)
        self.assertIsNone(added["old_line"])
        self.assertEqual(removed["text"], "beta")

    def test_summarize_tool_change_accepts_json_and_snake_case(self) -> None:
        change = summarize_tool_change(
            "apply_patch",
            json.dumps(
                {
                    "path": "out/plan/rule.yaml",
                    "old_string": "\x1b[31mold\x1b[0m\nsame",
                    "new_string": "new\nsame",
                }
            ),
        )
        self.assertIsNotNone(change)
        assert change is not None
        self.assertEqual(change["additions"], 1)
        self.assertEqual(change["deletions"], 1)
        self.assertNotIn("\x1b", json.dumps(change))

    def test_summarize_tool_change_ignores_other_tools_and_missing_fields(self) -> None:
        self.assertIsNone(
            summarize_tool_change(
                "write",
                {"path": "out/plan/rule.yaml", "oldString": "a", "newString": "b"},
            )
        )
        self.assertIsNone(summarize_tool_change("edit", {"path": "out/plan/rule.yaml"}))
        self.assertIsNone(
            summarize_tool_change("edit", {"oldString": "a", "newString": "b"})
        )

    def test_summarize_tool_change_truncates_large_diffs(self) -> None:
        old = "\n".join(f"line {index}" for index in range(240))
        new = "\n".join(f"changed {index}" for index in range(240))
        change = summarize_tool_change(
            "edit",
            {
                "path": "out/plan/rule.yaml",
                "oldString": old,
                "newString": new,
                "padding": "x" * 1000,
            },
        )
        self.assertIsNotNone(change)
        assert change is not None
        self.assertEqual(change["additions"], 240)
        self.assertEqual(change["deletions"], 240)
        self.assertTrue(change["truncated"])
        self.assertLessEqual(len(change["hunks"]), 6)
        self.assertLessEqual(
            sum(len(hunk["lines"]) for hunk in change["hunks"]), 120
        )

    def test_summarize_tool_change_truncates_long_lines(self) -> None:
        change = summarize_tool_change(
            "edit",
            {
                "path": "out/plan/rule.yaml",
                "oldString": "short",
                "newString": "x" * 900,
            },
        )
        self.assertIsNotNone(change)
        assert change is not None
        self.assertTrue(change["truncated"])
        added = next(
            line
            for hunk in change["hunks"]
            for line in hunk["lines"]
            if line["type"] == "add"
        )
        self.assertLessEqual(len(added["text"]), 301)
        self.assertTrue(added["text"].endswith("…"))

    def test_summarize_tool_write_builds_bounded_preview(self) -> None:
        write = summarize_tool_write(
            "write",
            {
                "path": "work/fetch.py",
                "content": "\x1b[31mprint(1)\x1b[0m\n" + "x" * 500,
            },
        )
        self.assertIsNotNone(write)
        assert write is not None
        self.assertEqual(write["path"], "work/fetch.py")
        self.assertEqual(write["line_count"], 2)
        self.assertTrue(write["truncated"])
        self.assertNotIn("\x1b", write["content"])
        self.assertLessEqual(len(write["content"].splitlines()[1]), 301)

    def test_summarize_tool_write_ignores_other_tools_and_missing_content(self) -> None:
        self.assertIsNone(
            summarize_tool_write(
                "edit",
                {"path": "out/plan/rule.yaml", "content": "x"},
            )
        )
        self.assertIsNone(
            summarize_tool_write("write", {"path": "work/fetch.py"})
        )

    def test_build_trace_keeps_write_preview_separate_from_input_summary(self) -> None:
        payload = export_payload()
        payload["messages"][1]["content"].append(
            {
                "type": "tool",
                "name": "write",
                "time": {"created": 1795377285300, "completed": 1795377285400},
                "state": {
                    "status": "completed",
                    "input": {
                        "path": "work/fetch.py",
                        "content": "import requests\nprint('ok')\n",
                    },
                    "content": [{"type": "text", "text": "Created file"}],
                },
            }
        )
        trace = build_trace(payload, build_id="build-1", model=None)
        write = next(tool for tool in trace["tools"] if tool["name"] == "write")
        self.assertEqual(write["write"]["path"], "work/fetch.py")
        self.assertIn("import requests", write["write"]["content"])
        self.assertEqual(
            write["input"]["content_chars"],
            len("import requests\nprint('ok')\n"),
        )

    def test_build_trace_keeps_edit_change_separate_from_input_summary(self) -> None:
        payload = export_payload()
        payload["messages"][1]["content"].append(
            {
                "type": "tool",
                "name": "edit",
                "time": {"created": 1795377285300, "completed": 1795377285400},
                "state": {
                    "status": "completed",
                    "input": {
                        "path": "out/plan/rule.yaml",
                        "oldString": "old body",
                        "newString": "new body",
                    },
                    "content": [{"type": "text", "text": "Edited"}],
                },
            }
        )
        trace = build_trace(payload, build_id="build-1", model=None)
        edit = next(tool for tool in trace["tools"] if tool["name"] == "edit")
        self.assertEqual(edit["change"]["path"], "out/plan/rule.yaml")
        self.assertEqual(edit["change"]["additions"], 1)
        self.assertEqual(edit["change"]["deletions"], 1)
        self.assertEqual(edit["input"]["newString_chars"], len("new body"))
        self.assertNotIn("old body", json.dumps(edit["input"]))
        self.assertNotIn("change", trace["tools"][0])


if __name__ == "__main__":
    unittest.main()
