"""Sanitized build-session traces for review and efficiency analysis.

The raw OpenCode export can contain full page text, file contents, commands and
provider metadata.  This module keeps the useful review surface - phases, tool
names, commands/selectors, truncated outputs, visible assistant messages and
token/cost/timing totals - while dropping private reasoning and secret-like
values.  Raw exports are never written to the repository by default.
"""

from __future__ import annotations

import difflib
import json
import re
from collections import Counter
from datetime import UTC, datetime
from typing import Any

from ..runtime.redaction import ANSI_RE, redact_text

OUTPUT_LIMIT = 2000
MESSAGE_LIMIT = 4000
COMMAND_LIMIT = 2000
REASONING_LIMIT = 12000
REASONING_TOTAL_LIMIT = 100000
CHANGE_MAX_LINES = 120
CHANGE_MAX_CHARS = 16000
CHANGE_MAX_HUNKS = 6
CHANGE_MAX_LINE_CHARS = 300
CHANGE_CONTEXT_LINES = 3
WRITE_MAX_LINES = 160
WRITE_MAX_CHARS = 6000
WRITE_MAX_LINE_CHARS = 300
HUNK_HEADER_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def _iso(value: Any) -> str | None:
    if not isinstance(value, (int, float)):
        return None
    return (
        datetime.fromtimestamp(float(value) / 1000, UTC)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z")
    )


def _truncate(value: Any, limit: int) -> str:
    text = str(value or "")
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n… truncated ({len(text)} chars total)"


def _trim_reasoning(
    parts: list[dict[str, Any]],
    *,
    limit: int = REASONING_TOTAL_LIMIT,
) -> list[dict[str, Any]]:
    """Keep the most recent reasoning when the total review budget is exceeded."""
    if not parts:
        return []
    total = sum(len(str(part.get("text") or "")) for part in parts)
    if total <= limit:
        return list(parts)
    trimmed = [dict(part) for part in parts]
    while trimmed and total > limit:
        excess = total - limit
        first = trimmed[0]
        text = str(first.get("text") or "")
        if len(text) <= excess:
            total -= len(text)
            trimmed.pop(0)
            continue
        first["text"] = "…" + text[excess + 1 :]
        total = limit
    return trimmed


def strip_ansi(value: Any) -> Any:
    """Remove terminal SGR/control sequences from display-bound values.

    Build agents run shell commands inside the workspace.  PowerShell writes
    colour and formatting escapes to captured stdout/stderr, which otherwise
    show up as ``□[31;1m`` in the timeline.  Strip them at the trace boundary
    and again for values read from older trace files.
    """
    if isinstance(value, str):
        return ANSI_RE.sub("", value)
    if isinstance(value, list):
        return [strip_ansi(item) for item in value]
    if isinstance(value, dict):
        return {key: strip_ansi(item) for key, item in value.items()}
    return value


def _redact(text: str) -> str:
    return redact_text(text)


def sanitize_visible_text(value: Any, limit: int = MESSAGE_LIMIT) -> str:
    """Redact and truncate text that is shown back to the operator.

    Prompts and briefs are host-generated except for manual continuation
    instructions, but they can still quote page text or credentials.  Keep the
    same redaction boundary as the trace so the conversation view never stores
    more than the existing review surface.
    """
    return _truncate(_redact(str(value or "")), limit)


def _tool_input(input_value: Any) -> Any:
    if not isinstance(input_value, dict):
        return _truncate(_redact(str(input_value)), COMMAND_LIMIT)
    if "command" in input_value:
        return {"command": _truncate(_redact(str(input_value["command"])), COMMAND_LIMIT)}
    if "url" in input_value:
        return {"url": _truncate(_redact(str(input_value["url"])), COMMAND_LIMIT)}
    if "filePath" in input_value or "path" in input_value:
        result: dict[str, Any] = {}
        for key in ("filePath", "path", "offset", "limit", "pattern", "glob"):
            if key in input_value:
                result[key] = _truncate(_redact(str(input_value[key])), COMMAND_LIMIT)
        for key in ("content", "newString", "oldString", "text"):
            if key in input_value:
                result[f"{key}_chars"] = len(str(input_value[key] or ""))
        return result
    result = {}
    for key, value in input_value.items():
        if key in {"content", "newString", "oldString", "text"}:
            result[f"{key}_chars"] = len(str(value or ""))
        else:
            result[key] = _truncate(_redact(str(value)), COMMAND_LIMIT)
    return result


def _looks_like_html(text: str) -> bool:
    head = text[:2000].lower()
    return "<!doctype html" in head or "<html" in head or "<head" in head


def _tool_output(state: dict[str, Any]) -> str:
    content = state.get("content")
    chunks: list[str] = []
    if isinstance(content, list):
        for item in content:
            if isinstance(item, dict) and item.get("type") == "text":
                chunks.append(str(item.get("text") or ""))
            elif isinstance(item, str):
                chunks.append(item)
    raw = "\n".join(chunks).strip()
    if _looks_like_html(raw):
        return f"[HTML output suppressed: {len(raw)} chars]"
    return _truncate(_redact(raw), OUTPUT_LIMIT)


def summarize_tool_input(value: Any) -> Any:
    """Return a safe, bounded tool-input summary for live timeline events.

    OpenCode streams the tool input as JSON text in ``session.tool.input.ended``;
    completed builds expose the parsed input on the tool part.  Both shapes are
    accepted here so the live timeline can show the same details as the trace.
    """
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in {"{", "["}:
            try:
                value = json.loads(text)
            except (TypeError, ValueError):
                return _truncate(_redact(text), COMMAND_LIMIT)
        else:
            return _truncate(_redact(text), COMMAND_LIMIT)
    return _tool_input(value)


def _change_input(input_value: Any) -> dict[str, Any] | None:
    """Accept parsed or JSON-string tool input for diff extraction."""
    if isinstance(input_value, str):
        text = input_value.strip()
        if not text.startswith("{"):
            return None
        try:
            input_value = json.loads(text)
        except (TypeError, ValueError):
            return None
    return input_value if isinstance(input_value, dict) else None


def _change_path(input_value: dict[str, Any]) -> str | None:
    for key in ("filePath", "path", "file_path"):
        value = input_value.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _change_line(value: str) -> tuple[str, bool]:
    text = strip_ansi(value)
    if len(text) <= CHANGE_MAX_LINE_CHARS:
        return text, False
    return text[:CHANGE_MAX_LINE_CHARS] + "…", True


def summarize_tool_change(tool_name: Any, input_value: Any) -> dict[str, Any] | None:
    """Return a bounded line diff for edit/patch tool input.

    OpenCode sends the full ``oldString``/``newString`` on the tool part, while
    live events may send the same payload as JSON text.  The trace's existing
    ``_tool_input`` keeps only character counts, so this function runs before
    that summary and emits a separate, display-oriented ``change`` object.

    Only edit/patch tools are considered.  The function never reads workspace
    files and never reconstructs old content from the final file.  Additions and
    deletions are counted from the complete diff; hunks and line text are then
    truncated to keep the timeline payload bounded.
    """
    name = str(tool_name or "").lower()
    if "edit" not in name and "patch" not in name:
        return None
    data = _change_input(input_value)
    if data is None:
        return None
    path = _change_path(data)
    if path is None:
        return None
    old_value = data.get("oldString", data.get("old_string"))
    new_value = data.get("newString", data.get("new_string"))
    if old_value is None or new_value is None:
        return None

    diff = list(
        difflib.unified_diff(
            str(old_value).splitlines(),
            str(new_value).splitlines(),
            fromfile="",
            tofile="",
            n=CHANGE_CONTEXT_LINES,
            lineterm="",
        )
    )
    additions = sum(
        1 for line in diff if line.startswith("+") and not line.startswith("+++")
    )
    deletions = sum(
        1 for line in diff if line.startswith("-") and not line.startswith("---")
    )

    hunks: list[dict[str, Any]] = []
    truncated = False
    total_chars = 0
    total_lines = 0
    current: dict[str, Any] | None = None
    old_line = 0
    new_line = 0

    for line in diff:
        header_match = HUNK_HEADER_RE.match(line)
        if header_match:
            if len(hunks) >= CHANGE_MAX_HUNKS:
                truncated = True
                break
            old_line = int(header_match.group(1))
            new_line = int(header_match.group(3))
            header = strip_ansi(line.strip())
            if total_chars + len(header) > CHANGE_MAX_CHARS:
                truncated = True
                break
            current = {"header": header, "lines": []}
            hunks.append(current)
            total_chars += len(header)
            continue
        if current is None:
            continue
        if line.startswith(("---", "+++")):
            continue
        if line.startswith("+"):
            kind = "add"
            old_number = None
            new_number = new_line
            new_line += 1
            text_value = line[1:]
        elif line.startswith("-"):
            kind = "remove"
            old_number = old_line
            new_number = None
            old_line += 1
            text_value = line[1:]
        elif line.startswith(" "):
            kind = "context"
            old_number = old_line
            new_number = new_line
            old_line += 1
            new_line += 1
            text_value = line[1:]
        else:
            continue

        text_value, clipped = _change_line(text_value)
        if clipped:
            truncated = True
        if (
            total_lines >= CHANGE_MAX_LINES
            or total_chars + len(text_value) > CHANGE_MAX_CHARS
        ):
            truncated = True
            break
        current["lines"].append(
            {
                "type": kind,
                "old_line": old_number,
                "new_line": new_number,
                "text": text_value,
            }
        )
        total_chars += len(text_value)
        total_lines += 1

    return {
        "path": path,
        "additions": additions,
        "deletions": deletions,
        "hunks": hunks,
        "truncated": truncated,
    }


def summarize_tool_write(tool_name: Any, input_value: Any) -> dict[str, Any] | None:
    """Return a bounded code preview for a ``write`` tool input.

    The trace otherwise keeps only ``content_chars`` for file writes.  This
    preview exists so the operator can inspect the written code; it is capped
    by both line and character limits and never reconstructed from disk.
    """

    name = str(tool_name or "").lower()
    if "write" not in name or "edit" in name or "patch" in name:
        return None
    data = _change_input(input_value)
    if data is None:
        return None
    path = _change_path(data)
    if path is None or "content" not in data:
        return None
    text = strip_ansi(str(data.get("content") or ""))
    lines = text.splitlines()
    bounded: list[str] = []
    truncated = len(lines) > WRITE_MAX_LINES
    for line in lines[:WRITE_MAX_LINES]:
        clipped, line_truncated = _change_line(line)
        truncated = truncated or line_truncated
        bounded.append(clipped)
    content = "\n".join(bounded)
    if len(content) > WRITE_MAX_CHARS:
        content = content[:WRITE_MAX_CHARS] + "…"
        truncated = True
    return {
        "path": path,
        "content": content,
        "line_count": len(lines),
        "truncated": truncated,
    }


def summarize_tool_output(value: Any) -> str:
    """Return a safe, bounded tool-output summary for live timeline events."""
    if value is None:
        return ""
    if isinstance(value, dict):
        if "content" in value or "output" in value or "result" in value:
            raw = value.get("content", value.get("output", value.get("result")))
        else:
            raw = value
    else:
        raw = value
    if isinstance(raw, list):
        return _tool_output({"content": raw})
    if isinstance(raw, dict):
        return _truncate(_redact(json.dumps(raw, ensure_ascii=False)), OUTPUT_LIMIT)
    text = str(raw or "")
    if _looks_like_html(text):
        return f"[HTML output suppressed: {len(text)} chars]"
    return _truncate(_redact(text), OUTPUT_LIMIT)


def _tool_trace(part: dict[str, Any]) -> dict[str, Any]:
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    timing = part.get("time") if isinstance(part.get("time"), dict) else {}
    created = timing.get("created")
    completed = timing.get("completed")
    duration_ms = None
    if isinstance(created, (int, float)) and isinstance(completed, (int, float)):
        duration_ms = max(0, int(completed - created))
    metadata = state.get("metadata") if isinstance(state.get("metadata"), dict) else {}
    name = str(part.get("name") or "unknown")
    result: dict[str, Any] = {
        "name": name,
        "status": str(state.get("status") or ""),
        "input": _tool_input(state.get("input")),
        "output": _tool_output(state),
        "exit": metadata.get("exit"),
        "truncated": bool(metadata.get("truncated")),
        "created_at": _iso(created),
        "completed_at": _iso(completed),
        "duration_ms": duration_ms,
    }
    change = summarize_tool_change(name, state.get("input"))
    if change is not None:
        result["change"] = change
    write = summarize_tool_write(name, state.get("input"))
    if write is not None:
        result["write"] = write
    return result


def _message_trace(message: dict[str, Any]) -> dict[str, Any] | None:
    content = message.get("content")
    if not isinstance(content, list):
        return None
    texts = [
        str(part.get("text") or "")
        for part in content
        if isinstance(part, dict) and part.get("type") == "text"
    ]
    if not texts:
        return None
    return {
        "created_at": _iso((message.get("time") or {}).get("created")),
        "text": _truncate(_redact("\n".join(texts).strip()), MESSAGE_LIMIT),
    }


def build_trace(
    export: dict[str, Any] | None,
    *,
    build_id: str,
    model: dict[str, Any] | None,
    events: list[dict[str, Any]] | None = None,
    validation: dict[str, Any] | None = None,
    repairs: list[dict[str, Any]] | None = None,
    repair_limit: int = 0,
    error: str | None = None,
    capture_reasoning: bool = False,
    reasoning_limit: int = REASONING_LIMIT,
    reasoning_total_limit: int = REASONING_TOTAL_LIMIT,
) -> dict[str, Any]:
    """Convert a raw OpenCode export into a review-safe trace.

    Only ``tool`` and visible ``text`` content is retained by default.
    Reasoning parts are included only with ``capture_reasoning``; they are
    truncated and marked local-review-only.  Tool outputs and messages are
    truncated and secret-like values are redacted.
    """
    export = export or {}
    info = export.get("info") if isinstance(export.get("info"), dict) else {}
    messages = export.get("messages") if isinstance(export.get("messages"), list) else []

    tools: list[dict[str, Any]] = []
    visible: list[dict[str, Any]] = []
    reasoning_parts: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        if message.get("type") == "assistant":
            content = message.get("content")
            if isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    part_type = part.get("type")
                    if part_type == "tool":
                        tools.append(_tool_trace(part))
                    elif part_type == "text":
                        text = str(part.get("text") or "").strip()
                        if text:
                            visible.append(
                                {
                                    "created_at": _iso(
                                        (message.get("time") or {}).get("created")
                                    ),
                                    "text": _truncate(_redact(text), MESSAGE_LIMIT),
                                }
                            )
                    elif part_type == "reasoning" and capture_reasoning:
                        text = str(part.get("text") or "").strip()
                        if not text:
                            continue
                        reasoning_parts.append(
                            {
                                "created_at": _iso(
                                    (part.get("time") or {}).get("created")
                                ),
                                "text": _truncate(_redact(text), reasoning_limit),
                            }
                        )
            continue
        if message.get("type") == "user":
            item = _message_trace(message)
            if item is not None:
                visible.append({"role": "user", **item})

    reasoning = _trim_reasoning(
        reasoning_parts,
        limit=reasoning_total_limit,
    )
    reasoning_chars = sum(len(str(item.get("text") or "")) for item in reasoning)
    by_tool = Counter(tool["name"] for tool in tools)
    failed_tools = sum(1 for tool in tools if tool["status"] not in {"completed", ""})
    phases = [
        {
            "type": str(event.get("type") or ""),
            "phase": str((event.get("data") or {}).get("phase") or ""),
            "created_at": event.get("created_at"),
        }
        for event in (events or [])
        if event.get("type") in {"phase_changed", "finished", "error"}
    ]
    return {
        "build_id": build_id,
        "model": model or info.get("model"),
        "agent_outcome": info.get("outcome"),
        "outcome": "failed" if error else info.get("outcome"),
        "error": error,
        "tokens": info.get("tokens"),
        "cost": info.get("cost"),
        "time": {
            "created_at": _iso((info.get("time") or {}).get("created")),
            "updated_at": _iso((info.get("time") or {}).get("updated")),
            "created_ms": (info.get("time") or {}).get("created"),
            "updated_ms": (info.get("time") or {}).get("updated"),
        },
        "counts": {
            "tools": len(tools),
            "failed_tools": failed_tools,
            "by_tool": dict(sorted(by_tool.items())),
            "messages": len(visible),
            "reasoning_parts": len(reasoning),
            "reasoning_chars": reasoning_chars,
        },
        "phases": phases,
        "tools": tools,
        "messages": visible,
        "reasoning": reasoning,
        "reasoning_retained": bool(reasoning),
        "validation": validation,
        "repairs": repairs or [],
        "repair_limit": int(repair_limit or 0),
        "limitations": [
            (
                "Trace is sanitized and truncated; reasoning from the most "
                "recent turns is retained only because capture_reasoning was "
                "explicitly enabled."
                if reasoning
                else "Trace is sanitized and truncated; private reasoning is not retained."
            ),
            "Raw OpenCode export, full page HTML and file contents are not stored in this trace.",
        ],
    }


def render_trace_markdown(trace: dict[str, Any]) -> str:
    """Render a compact human-readable review sheet."""
    lines = [
        f"# Build trace: {trace.get('build_id')}",
        "",
        f"- Build outcome: `{trace.get('outcome') or '-'}`",
        f"- Agent outcome: `{trace.get('agent_outcome') or '-'}`",
        f"- Model: `{json.dumps(trace.get('model'), ensure_ascii=False)}`",
        (
            f"- Tools: {trace.get('counts', {}).get('tools', 0)} "
            f"(failed: {trace.get('counts', {}).get('failed_tools', 0)})"
        ),
        f"- Messages: {trace.get('counts', {}).get('messages', 0)}",
    ]
    tokens = trace.get("tokens")
    if tokens:
        lines.append(f"- Tokens: `{json.dumps(tokens, ensure_ascii=False)}`")
    cost = trace.get("cost")
    if cost is not None:
        lines.append(f"- Cost: `{cost}`")
    if trace.get("error"):
        lines.append(f"- Error: `{trace['error']}`")
    lines.extend(["", "## Tools", "", "| Time | Tool | Status | Duration | Input |", "| --- | --- | --- | --- | --- |"])
    for tool in trace.get("tools", []):
        input_value = tool.get("input")
        if isinstance(input_value, dict):
            input_text = json.dumps(input_value, ensure_ascii=False)
        else:
            input_text = str(input_value or "")
        input_text = input_text.replace("|", "\\|").replace("\n", " ")[:240]
        lines.append(
            f"| {tool.get('created_at') or '-'} | {tool.get('name')} | "
            f"{tool.get('status') or '-'} | {tool.get('duration_ms') or '-'} ms | "
            f"`{input_text}` |"
        )
    if trace.get("validation"):
        lines.extend(
            [
                "",
                "## Host validation",
                "",
                "```json",
                json.dumps(trace["validation"], ensure_ascii=False, indent=2),
                "```",
            ]
        )
    if trace.get("repairs"):
        lines.extend(
            [
                "",
                f"## Automatic repair rounds ({trace.get('repair_limit', 0)} allowed)",
                "",
            ]
        )
        for repair in trace["repairs"]:
            status = "resolved" if repair.get("resolved") else "not resolved"
            lines.append(
                f"- Round {repair.get('round')} ({status}, "
                f"{repair.get('started_at') or '-'}): {repair.get('error')}"
            )
    if trace.get("messages"):
        lines.extend(["", "## Visible messages", ""])
        for message in trace["messages"]:
            lines.append(f"- {message.get('created_at') or '-'}: {message.get('text')}")
    if trace.get("reasoning"):
        lines.extend(
            [
                "",
                "## Reasoning (local review only)",
                "",
                (
                    "> Explicitly enabled; truncated. Do not commit if it contains "
                    "private or proprietary content."
                ),
                "",
            ]
        )
        for item in trace["reasoning"]:
            lines.append(f"- {item.get('created_at') or '-'}: {item.get('text')}")
    lines.extend(
        [
            "",
            "> Sanitized trace: raw page HTML and file contents are not retained.",
            "",
        ]
    )
    return "\n".join(lines)
