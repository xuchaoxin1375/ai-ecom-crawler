"""Normalize OpenCode events into the stable build-session vocabulary."""

from __future__ import annotations

import json
from typing import Any

from .models import HarnessEvent, utc_now
from .trace import (
    summarize_tool_change,
    summarize_tool_input,
    summarize_tool_output,
    summarize_tool_write,
)

# OpenCode event names are experimental; keep the mapping in one place so an
# upstream rename fails tests instead of leaking into the build UI.
EVENT_MAP: dict[str, tuple[str, dict[str, Any]]] = {
    "server.connected": ("server_connected", {}),
    "session.created": ("progress", {"phase": "created"}),
    "session.execution.started": ("phase_changed", {"phase": "executing"}),
    "session.execution.succeeded": ("finished", {"outcome": "succeeded"}),
    "session.execution.failed": ("error", {"outcome": "failed"}),
    "session.execution.interrupted": ("finished", {"outcome": "interrupted"}),
    "session.step.started": ("progress", {"phase": "step_started"}),
    "session.step.ended": ("progress", {"phase": "step_ended"}),
    "session.step.failed": ("error", {"phase": "step_failed"}),
    "session.tool.called": ("tool_started", {}),
    "session.tool.input.started": ("tool_input", {}),
    "session.tool.input.ended": ("tool_input", {}),
    "session.tool.success": ("tool_finished", {"status": "success"}),
    "session.tool.failed": ("tool_finished", {"status": "failed"}),
    "permission.asked": ("permission_requested", {}),
    "permission.replied": ("permission_replied", {}),
    "session.text.delta": ("message_delta", {}),
    "session.text.started": ("progress", {"phase": "text_started"}),
    "session.text.ended": ("progress", {"phase": "text_ended"}),
    "session.idle": ("progress", {"phase": "idle"}),
    "session.status": ("progress", {}),
}

REASONING_PREFIX = "session.reasoning."


def _data_of(raw: dict[str, Any]) -> dict[str, Any]:
    data = raw.get("data")
    if isinstance(data, dict):
        return data
    properties = raw.get("properties")
    if isinstance(properties, dict):
        return properties
    return {}


def _session_id(data: dict[str, Any], raw: dict[str, Any]) -> str | None:
    for source in (data, raw):
        value = source.get("sessionID") or source.get("session_id")
        if value:
            return str(value)
    return None


def _tool_name(data: dict[str, Any]) -> str | None:
    native = data.get("native")
    if isinstance(native, dict):
        for key in ("name", "tool", "id"):
            value = native.get(key)
            if value:
                return str(value)
    for key in ("name", "tool", "id"):
        value = data.get(key)
        if value:
            return str(value)
    return None


def _tool_input_value(data: dict[str, Any]) -> Any:
    """Return the raw input payload from either parsed or streamed shape."""
    for key in ("input", "text", "args"):
        value = data.get(key)
        if value not in (None, ""):
            return value
    return None


def _tool_input_object(value: Any) -> dict[str, Any] | None:
    """Parse a tool input that may arrive as a JSON string or a mapping."""
    if isinstance(value, str):
        text = value.strip()
        if not text.startswith("{"):
            return None
        try:
            value = json.loads(text)
        except (TypeError, ValueError):
            return None
    return value if isinstance(value, dict) else None


def _infer_tool_name(raw_input: Any) -> str | None:
    """Infer the tool name from its input when the event only carries a call id.

    OpenCode emits ``session.tool.input.started`` with the real tool name, then
    later events with only the call id.  The live timeline sees the events in
    that order, so the ended/finished payloads need a stable fallback.  These
    shapes are the current tool contracts; an unknown shape stays unnamed rather
    than being guessed.
    """

    data = _tool_input_object(raw_input)
    if data is None:
        return None
    if "command" in data:
        return "shell"
    if (
        "oldString" in data
        or "old_string" in data
        or "newString" in data
        or "new_string" in data
    ):
        return "edit"
    if "patchText" in data or "patch_text" in data:
        return "patch"
    if "pattern" in data:
        return "grep"
    if "glob" in data:
        return "glob"
    if "query" in data:
        return "search"
    path = data.get("path") or data.get("filePath") or data.get("file_path")
    if path and "content" in data:
        return "write"
    if path:
        return "read"
    if "url" in data:
        return "webfetch"
    if set(data) <= {"id"}:
        return "skill"
    if "prompt" in data or "description" in data:
        return "task"
    return None


def _effective_tool_name(data: dict[str, Any], raw_input: Any) -> str | None:
    """Prefer the streamed name, then infer from the input shape."""
    name = _tool_name(data)
    if name and not name.startswith("call_"):
        return name
    return _infer_tool_name(raw_input) or name


def _summary(raw_type: str, data: dict[str, Any]) -> dict[str, Any]:
    if raw_type == "server.connected":
        return {}
    if raw_type in {"session.usage.updated", "session.step.ended"}:
        summary: dict[str, Any] = {}
        tokens = data.get("tokens")
        if isinstance(tokens, dict):
            allowed = {"input", "output", "reasoning", "cache"}
            summary["tokens"] = {
                key: value for key, value in tokens.items() if key in allowed
            }
        cost = data.get("cost")
        if type(cost) in {int, float}:
            summary["cost"] = cost
        for key in ("finish", "rawFinish"):
            value = data.get(key)
            if isinstance(value, str) and value:
                summary[key] = value
        return summary
    if raw_type in {"session.tool.called", "session.tool.input.started"}:
        raw_input = _tool_input_value(data)
        name = _effective_tool_name(data, raw_input)
        summary: dict[str, Any] = {"tool": name}
        if "id" in data:
            summary["call_id"] = data["id"]
        tool_input = summarize_tool_input(raw_input)
        if tool_input is not None:
            summary["input"] = tool_input
        change = summarize_tool_change(name, raw_input)
        if change is not None:
            summary["change"] = change
        write = summarize_tool_write(name, raw_input)
        if write is not None:
            summary["write"] = write
        return summary
    if raw_type == "session.tool.input.ended":
        raw_input = _tool_input_value(data)
        name = _effective_tool_name(data, raw_input)
        summary = {"tool": name}
        if "id" in data:
            summary["call_id"] = data["id"]
        tool_input = summarize_tool_input(raw_input)
        if tool_input is not None:
            summary["input"] = tool_input
        change = summarize_tool_change(name, raw_input)
        if change is not None:
            summary["change"] = change
        write = summarize_tool_write(name, raw_input)
        if write is not None:
            summary["write"] = write
        return summary
    if raw_type in {"session.tool.success", "session.tool.failed"}:
        raw_input = _tool_input_value(data)
        name = _effective_tool_name(data, raw_input)
        summary = {"tool": name}
        if "id" in data:
            summary["call_id"] = data["id"]
        output = summarize_tool_output(
            data.get("content")
            if "content" in data
            else data.get("output")
            if "output" in data
            else data.get("result")
        )
        if output:
            summary["output"] = output
        change = summarize_tool_change(name, raw_input)
        if change is not None:
            summary["change"] = change
        write = summarize_tool_write(name, raw_input)
        if write is not None:
            summary["write"] = write
        return summary
    if raw_type == "session.text.delta":
        delta = str(data.get("delta") or "")
        return {"delta": delta[:2000], "truncated": len(delta) > 2000}
    if raw_type == "permission.asked":
        return {
            key: data[key]
            for key in ("id", "action", "resources", "save", "message")
            if key in data
        }
    if raw_type == "permission.replied":
        return {
            key: data[key]
            for key in ("requestID", "reply")
            if key in data
        }
    if raw_type in {
        "session.execution.succeeded",
        "session.execution.failed",
        "session.execution.interrupted",
    }:
        return {
            key: data[key]
            for key in ("outcome", "error", "message")
            if key in data
        }
    if raw_type == "session.status":
        status = data.get("status")
        return {"status": status} if status is not None else {}
    # Unknown or low-value events: keep a short, explicit summary rather than
    # the entire payload, which can contain prompts, tool output or reasoning.
    return {
        "keys": sorted(str(key) for key in data)[:40],
    }


def normalize_event(
    raw: dict[str, Any],
    *,
    capture_reasoning: bool = False,
) -> HarnessEvent:
    """Map one raw OpenCode event to a stable build event.

    Reasoning deltas are redacted by default.  With ``capture_reasoning`` they
    are retained as truncated text for an explicit local review trace; callers
    must not persist that option by default.
    """
    raw_type = str(raw.get("type") or raw.get("event") or "unknown")
    data = _data_of(raw)
    session_id = _session_id(data, raw)
    created_at = utc_now()
    if isinstance(raw.get("created"), (int, float)):
        from datetime import UTC, datetime

        created_at = (
            datetime.fromtimestamp(float(raw["created"]) / 1000, UTC)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z")
        )

    if raw_type.startswith(REASONING_PREFIX):
        if capture_reasoning:
            delta = str(data.get("delta") or data.get("text") or "")
            return HarnessEvent(
                type="reasoning",
                source_type=raw_type,
                session_id=session_id,
                data={
                    "delta": delta[:4000],
                    "truncated": len(delta) > 4000,
                },
                created_at=created_at,
            )
        return HarnessEvent(
            type="reasoning_event",
            source_type=raw_type,
            session_id=session_id,
            data={"redacted": True},
            created_at=created_at,
        )

    normalized, extra = EVENT_MAP.get(raw_type, ("other", {}))
    summary = _summary(raw_type, data)
    summary.update(extra)
    return HarnessEvent(
        type=normalized,
        source_type=raw_type,
        session_id=session_id,
        data=summary,
        created_at=created_at,
        raw=None,
    )
