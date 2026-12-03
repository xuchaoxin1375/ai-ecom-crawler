"""Deterministic efficiency report for build-agent traces.

The report intentionally contains counts, tool names, bounded status/reason
text and evidence indexes only. It does not copy reasoning, full tool output,
page HTML or secrets from the trace.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .capabilities import load_engine_capabilities
from .trace import sanitize_visible_text

SCHEMA_VERSION = 3
REPORT_MAX_BYTES = 64 * 1024
FAILURE_RATE_REVIEW = 0.20
BUDGET_REVIEW_RATIO = 0.90
SIGNAL_SEVERITIES = {"info", "review", "high"}
RUNTIME_MAX_PACKAGES = 20
MISSING_MODULE_RE = re.compile(r"No module named ['\"]([^'\"]+)['\"]")


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return default


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return None


def _parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC)


def _elapsed_ms(start: Any, end: Any) -> int | None:
    first = _parse_time(start)
    last = _parse_time(end)
    if first is None or last is None or last < first:
        return None
    return int((last - first).total_seconds() * 1000)


def _safe_text(value: Any, limit: int = 200) -> str:
    return sanitize_visible_text(value, limit=limit)


def _signal(
    code: str,
    severity: str,
    summary: str,
    **evidence: Any,
) -> dict[str, Any]:
    if severity not in SIGNAL_SEVERITIES:
        severity = "review"
    return {
        "code": code,
        "severity": severity,
        "summary": summary,
        "evidence": {key: value for key, value in evidence.items() if value is not None},
    }


def _tool_failure_indexes(tools: list[dict[str, Any]]) -> list[int]:
    return [
        index
        for index, tool in enumerate(tools)
        if str(tool.get("status") or "") not in {"completed", ""}
        or (
            isinstance(tool.get("exit"), int)
            and not isinstance(tool.get("exit"), bool)
            and tool.get("exit") != 0
        )
    ]


def _nonzero_exit_indexes(tools: list[dict[str, Any]]) -> list[int]:
    return [
        index
        for index, tool in enumerate(tools)
        if isinstance(tool.get("exit"), int)
        and not isinstance(tool.get("exit"), bool)
        and tool.get("exit") != 0
    ]


def _self_check_failure_indexes(tools: list[dict[str, Any]]) -> list[int]:
    indexes: list[int] = []
    for index, tool in enumerate(tools):
        if str(tool.get("name") or "") not in {"shell", "execute"}:
            continue
        exit_code = tool.get("exit")
        if not isinstance(exit_code, int) or isinstance(exit_code, bool):
            continue
        if exit_code == 0:
            continue
        output = str(tool.get("output") or "")
        if "ERROR:" in output or "FAILED:" in output:
            indexes.append(index)
    return indexes


def _missing_modules(
    tools: list[dict[str, Any]],
) -> tuple[list[str], list[int]]:
    modules: list[str] = []
    indexes: list[int] = []
    for index, tool in enumerate(tools):
        output = tool.get("output")
        if not isinstance(output, str):
            continue
        found = MISSING_MODULE_RE.findall(output[:8000])
        if not found:
            continue
        indexes.append(index)
        for name in found:
            if name not in modules:
                modules.append(name)
    return modules[:10], indexes


def _runtime_payload(workspace: Path) -> dict[str, Any]:
    raw = _read_json(workspace / "input" / "runtime.json", None)
    if not isinstance(raw, dict):
        return {
            "recorded": False,
            "available": None,
            "build_python": None,
            "source": None,
            "package_hints": [],
            "crawl_baseline": None,
        }
    baseline = raw.get("crawl_baseline")
    if not isinstance(baseline, dict):
        baseline = {}
    packages = baseline.get("packages")
    if not isinstance(packages, list):
        packages = []
    hints = raw.get("package_hints")
    if not isinstance(hints, list):
        hints = []
    return {
        "recorded": True,
        "available": bool(raw.get("available")),
        "build_python": _safe_text(raw.get("build_python"), limit=300) or None,
        "source": str(raw.get("source") or "") or None,
        "package_hints": [str(name) for name in hints[:20]],
        "crawl_baseline": {
            "available": bool(baseline.get("available")),
            "version": str(baseline.get("version") or "") or None,
            "package_count": _as_int(baseline.get("package_count")),
            "browser": str(baseline.get("browser") or "") or None,
            "home": _safe_text(baseline.get("home"), limit=300) or None,
            "error": _safe_text(baseline.get("error"), limit=200) or None,
            "packages": [
                str(name) for name in packages[:RUNTIME_MAX_PACKAGES]
            ],
        },
    }


def _slowest_tools(tools: list[dict[str, Any]], limit: int = 5) -> list[dict[str, Any]]:
    rows: list[tuple[int, dict[str, Any]]] = []
    for index, tool in enumerate(tools):
        duration = tool.get("duration_ms")
        if isinstance(duration, (int, float)) and not isinstance(duration, bool):
            rows.append((index, tool))
    rows.sort(key=lambda item: float(item[1].get("duration_ms") or 0), reverse=True)
    return [
        {
            "tool": str(tool.get("name") or "unknown"),
            "duration_ms": _as_int(tool.get("duration_ms")),
            "trace_index": index,
        }
        for index, tool in rows[:limit]
    ]


def _rule_timing(
    workspace: Path, started_at: str | None
) -> tuple[int | None, bool]:
    rule_path = workspace / "out" / "plan" / "rule.yaml"
    if not rule_path.is_file():
        return None, False
    start = _parse_time(started_at)
    if start is None:
        return None, True
    try:
        modified = datetime.fromtimestamp(rule_path.stat().st_mtime, UTC)
    except OSError:
        return None, True
    return max(0, int((modified - start).total_seconds() * 1000)), True


def _validation_payload(
    workspace: Path, trace: dict[str, Any], validation: dict[str, Any] | None
) -> dict[str, Any]:
    raw = validation or trace.get("validation")
    if not isinstance(raw, dict) or not raw:
        raw = _read_json(workspace / "validation.json", {})
    if not isinstance(raw, dict):
        raw = {}
    reasons = raw.get("status_reasons") or raw.get("reasons") or []
    if not isinstance(reasons, list):
        reasons = [reasons]
    return {
        "status": str(raw.get("status") or "") or None,
        "reasons": [_safe_text(item, limit=200) for item in reasons[:10]],
    }


def _skills_payload(build_task: dict[str, Any]) -> dict[str, Any]:
    skills = build_task.get("skills")
    if not isinstance(skills, dict):
        return {"recorded": False, "scrapling_official_available": False}
    items = skills.get("items")
    if not isinstance(items, list):
        items = []
    available = any(
        isinstance(item, dict) and str(item.get("id") or "") == "scrapling-official"
        for item in items
    )
    return {
        "recorded": True,
        "scrapling_official_available": available,
        "count": len(items),
    }


def build_efficiency_report(
    *,
    build_id: str,
    workspace: str | Path,
    trace: dict[str, Any],
    build_task: dict[str, Any] | None = None,
    validation: dict[str, Any] | None = None,
    record: Any | None = None,
) -> dict[str, Any]:
    workspace_path = Path(workspace)
    task = build_task
    if not isinstance(task, dict):
        task = _read_json(workspace_path / "input" / "build-task.json", {})
    if not isinstance(task, dict):
        task = {}
    tools = trace.get("tools")
    if not isinstance(tools, list):
        tools = []
    counts = trace.get("counts")
    if not isinstance(counts, dict):
        counts = {}
    tool_total = _as_int(counts.get("tools"))
    if tool_total is None:
        tool_total = len(tools)
    counted_failed = _as_int(counts.get("failed_tools"))
    failure_indexes = _tool_failure_indexes(tools)
    nonzero_exit_indexes = _nonzero_exit_indexes(tools)
    self_check_failure_indexes = _self_check_failure_indexes(tools)
    missing_modules, missing_module_indexes = _missing_modules(tools)
    runtime_payload = _runtime_payload(workspace_path)
    if tool_total and tool_total == len(tools):
        failed_tools = len(failure_indexes)
    elif counted_failed is not None:
        failed_tools = counted_failed
    else:
        failed_tools = len(failure_indexes)
    failure_rate = (failed_tools / tool_total) if tool_total else None

    started_at = (
        getattr(record, "started_at", None)
        or getattr(record, "created_at", None)
        or ((trace.get("time") or {}).get("created_at") if isinstance(trace.get("time"), dict) else None)
    )
    time_to_rule_ms, has_rule = _rule_timing(workspace_path, started_at)
    validation_payload = _validation_payload(workspace_path, trace, validation)
    repairs = trace.get("repairs")
    if not isinstance(repairs, list):
        repairs = []
    repair_limit = _as_int(trace.get("repair_limit")) or 0

    max_seconds = None
    limits = task.get("limits")
    if isinstance(limits, dict):
        max_seconds = _as_int(limits.get("max_seconds"))
    if max_seconds is None:
        scope = task.get("scope")
        if isinstance(scope, dict):
            max_seconds = _as_int(scope.get("max_seconds"))
    duration_ms = _elapsed_ms(
        (trace.get("time") or {}).get("created_at")
        if isinstance(trace.get("time"), dict)
        else None,
        (trace.get("time") or {}).get("updated_at")
        if isinstance(trace.get("time"), dict)
        else None,
    )
    if duration_ms is None and record is not None:
        duration_ms = _elapsed_ms(
            getattr(record, "started_at", None),
            getattr(record, "finished_at", None),
        )
    used_seconds = round(duration_ms / 1000, 3) if duration_ms is not None else None
    used_ratio = (
        (used_seconds / max_seconds)
        if used_seconds is not None and max_seconds and max_seconds > 0
        else None
    )

    capability_meta = task.get("engine_capabilities")
    if not isinstance(capability_meta, dict):
        capability_meta = {}
    injected = bool(capability_meta.get("injected"))
    current_card, _ = load_engine_capabilities()
    current_version = current_card.version if current_card is not None else None
    build_version = capability_meta.get("version")
    skills_payload = _skills_payload(task)
    has_trace = bool(tools or trace.get("messages") or counts)

    signals: list[dict[str, Any]] = []
    if not has_trace:
        signals.append(
            _signal(
                "trace_missing",
                "info",
                "没有可用的 trace 工具或消息记录，只能查看构建结果",
            )
        )
    if not injected:
        signals.append(
            _signal(
                "engine_card_missing",
                "review",
                "本次构建没有能力卡版本或注入记录，可能缺少引擎能力边界",
            )
        )
    elif (
        current_version
        and build_version
        and str(build_version) != current_version
    ):
        signals.append(
            _signal(
                "engine_card_stale",
                "review",
                f"本次能力卡版本 {build_version} 与当前 {current_version} 不一致",
                build_version=str(build_version),
                current_version=current_version,
            )
        )
    if not has_rule:
        signals.append(
            _signal("no_rule_output", "high", "构建终态没有 out/plan/rule.yaml")
        )
    if failed_tools:
        severity = (
            "high"
            if tool_total >= 5
            and failure_rate is not None
            and failure_rate >= FAILURE_RATE_REVIEW
            else "review"
        )
        signals.append(
            _signal(
                "failed_tools",
                severity,
                f"{failed_tools} 次工具失败或非零退出，共 {tool_total} 次工具调用",
                trace_indexes=failure_indexes,
            )
        )
    if missing_modules:
        signals.append(
            _signal(
                "missing_dependency",
                "review",
                "工具输出显示缺少 Python 模块："
                + ", ".join(missing_modules),
                modules=missing_modules,
                trace_indexes=missing_module_indexes,
            )
        )
    baseline_payload = runtime_payload.get("crawl_baseline")
    if (
        runtime_payload.get("recorded")
        and isinstance(baseline_payload, dict)
        and not baseline_payload.get("available")
    ):
        signals.append(
            _signal(
                "crawl_baseline_missing",
                "review",
                "本次构建没有可用的共享 crawl 基线，采集库可能缺失",
                error=baseline_payload.get("error"),
            )
        )
    if self_check_failure_indexes:
        signals.append(
            _signal(
                "self_check_failed",
                "high",
                "自检命令非零退出，并输出了 ERROR/FAILED",
                trace_indexes=self_check_failure_indexes,
            )
        )
    if (
        time_to_rule_ms is not None
        and max_seconds
        and time_to_rule_ms >= max_seconds * 800
    ):
        signals.append(
            _signal(
                "late_rule_output",
                "review",
                "规则首次出现时已使用至少 80% 的时长预算",
                time_to_rule_ms=time_to_rule_ms,
                max_seconds_ratio=round(time_to_rule_ms / (max_seconds * 1000), 3),
            )
        )
    if repairs:
        signals.append(
            _signal(
                "auto_repair_used",
                "review",
                f"构建使用 {len(repairs)} 轮自动修复",
                repair_rounds=len(repairs),
            )
        )
    if validation_payload["status"] and validation_payload["status"] != "PASSED":
        signals.append(
            _signal(
                "validation_failed",
                "review",
                f"主机验证状态为 {validation_payload['status']}",
                reasons=validation_payload["reasons"],
            )
        )
    if used_ratio is not None and used_ratio >= BUDGET_REVIEW_RATIO:
        signals.append(
            _signal(
                "budget_exhausted",
                "review",
                f"构建使用约 {round(used_ratio * 100)}% 的时长预算",
                used_ratio=round(used_ratio, 3),
            )
        )
    if skills_payload["recorded"] and not skills_payload["scrapling_official_available"]:
        signals.append(
            _signal(
                "scrapling_skill_unavailable",
                "info",
                "本次 skills 清单没有记录 scrapling-official",
            )
        )

    limitations: list[str] = []
    if not has_trace:
        limitations.append("trace unavailable or empty")
    if not trace.get("reasoning_retained"):
        limitations.append("reasoning not retained")
    if not injected:
        limitations.append("engine capability card not injected")
    if not skills_payload["recorded"]:
        limitations.append("skills manifest unavailable")
    if (
        runtime_payload.get("recorded")
        and isinstance(runtime_payload.get("crawl_baseline"), dict)
        and not runtime_payload["crawl_baseline"].get("available")
    ):
        limitations.append("shared crawl baseline unavailable")

    return {
        "schema_version": SCHEMA_VERSION,
        "build_id": build_id,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds").replace(
            "+00:00", "Z"
        ),
        "generated_by": "host",
        "llm_calls": 0,
        "available": True,
        "engine_capabilities": {
            "version": capability_meta.get("version"),
            "current_version": current_version,
            "sha256": capability_meta.get("sha256"),
            "injected": injected,
        },
        "skills": skills_payload,
        "runtime": runtime_payload,
        "model": trace.get("model"),
        "tools": {
            "total": tool_total,
            "failed": failed_tools,
            "nonzero_exit": len(nonzero_exit_indexes),
            "failure_rate": round(failure_rate, 4) if failure_rate is not None else None,
            "by_tool": counts.get("by_tool") if isinstance(counts.get("by_tool"), dict) else {},
            "slowest": _slowest_tools(tools),
        },
        "messages": _as_int(counts.get("messages")) or 0,
        "phases": len(trace.get("phases") or []) if isinstance(trace.get("phases"), list) else 0,
        "timing": {
            "time_to_rule_ms": time_to_rule_ms,
            "duration_ms": duration_ms,
        },
        "repairs": {"rounds": len(repairs), "limit": repair_limit},
        "validation": validation_payload,
        "budget": {
            "max_seconds": max_seconds,
            "used_seconds": used_seconds,
            "used_ratio": round(used_ratio, 4) if used_ratio is not None else None,
            "exhausted": bool(used_ratio is not None and used_ratio >= 1),
        },
        "tokens": trace.get("tokens"),
        "cost": trace.get("cost"),
        "signals": signals,
        "limitations": limitations,
    }


def render_efficiency_markdown(report: dict[str, Any]) -> str:
    tools = report.get("tools") if isinstance(report.get("tools"), dict) else {}
    timing = report.get("timing") if isinstance(report.get("timing"), dict) else {}
    validation = (
        report.get("validation") if isinstance(report.get("validation"), dict) else {}
    )
    runtime = report.get("runtime") if isinstance(report.get("runtime"), dict) else {}
    baseline = (
        runtime.get("crawl_baseline")
        if isinstance(runtime.get("crawl_baseline"), dict)
        else {}
    )
    if runtime.get("recorded") and baseline.get("available"):
        runtime_label = (
            f"crawl baseline {baseline.get('version') or 'unknown'} "
            f"({baseline.get('package_count') or '?'} packages)"
        )
    elif runtime.get("recorded"):
        runtime_label = (
            f"crawl baseline unavailable: "
            f"{baseline.get('error') or 'not recorded'}"
        )
    else:
        runtime_label = "not recorded"
    lines = [
        f"# Agent efficiency: {report.get('build_id') or '-'}",
        "",
        f"- Generated by: `{report.get('generated_by') or 'host'}`",
        f"- LLM calls: `{report.get('llm_calls', 0)}`",
        f"- Engine card: `{(report.get('engine_capabilities') or {}).get('version') or 'not injected'}`",
        f"- Runtime: `{runtime_label}`",
        f"- Tools: `{tools.get('total', 0)}` (failed: `{tools.get('failed', 0)}`)",
        f"- Validation: `{validation.get('status') or 'unavailable'}`",
        f"- Time to rule: `{timing.get('time_to_rule_ms')}` ms",
        "",
        "## Signals",
        "",
    ]
    signals = report.get("signals") or []
    if signals:
        lines.extend(["| Code | Severity | Summary |", "| --- | --- | --- |"])
        for signal in signals:
            lines.append(
                f"| `{signal.get('code')}` | `{signal.get('severity')}` | "
                f"{signal.get('summary') or ''} |"
            )
    else:
        lines.append("- No review signals.")
    lines.extend(["", "## Limitations", ""])
    limitations = report.get("limitations") or []
    if limitations:
        lines.extend(f"- {item}" for item in limitations)
    else:
        lines.append("- None recorded.")
    return "\n".join(lines) + "\n"


def write_efficiency_report(
    workspace: str | Path, report: dict[str, Any]
) -> tuple[Path, Path]:
    evidence = Path(workspace) / "out" / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    json_path = evidence / "agent-efficiency.json"
    markdown_path = evidence / "agent-efficiency.md"
    payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if len(payload.encode("utf-8")) > REPORT_MAX_BYTES:
        report = dict(report)
        report["signals"] = (report.get("signals") or [])[:20]
        report["limitations"] = [
            *(report.get("limitations") or []),
            "report truncated to size limit",
        ]
        payload = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    json_path.write_text(payload, encoding="utf-8")
    markdown_path.write_text(
        render_efficiency_markdown(report), encoding="utf-8"
    )
    return json_path, markdown_path


def load_efficiency_report(workspace: str | Path) -> dict[str, Any] | None:
    path = Path(workspace) / "out" / "evidence" / "agent-efficiency.json"
    report = _read_json(path, None)
    return report if isinstance(report, dict) else None
