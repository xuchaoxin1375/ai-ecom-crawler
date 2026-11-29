#!/usr/bin/env python3
"""live_probe.py - 结构化读取开发实例的任务、构建和 JSON-LD。

stdout 只放一个 JSON 报告，进度和错误写 stderr；原始响应通过 --out 落盘。
这样终端输出保持稳定、可管道化，空结果和失败不会退化成空白。

用法:
    python scripts/live_probe.py health
    python scripts/live_probe.py task web-...
    python scripts/live_probe.py wait-build build-... --timeout 900 --out evidence/build.json
    python scripts/live_probe.py jsonld https://example.com/p/1 --proxy http://127.0.0.1:7897
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterable
from pathlib import Path
from typing import Any

DEFAULT_BASE_URL = "http://127.0.0.1:8765"
TERMINAL_TASK_STATES = frozenset({"FINISHED", "CANCELLED"})
TERMINAL_BUILD_STATES = frozenset({"FINISHED", "CANCELLED"})
PRODUCT_TYPES = frozenset({"Product", "ProductGroup"})
JSONLD_PATTERN = re.compile(
    r'<script\b[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
LOGGER = logging.getLogger("live_probe")


class ProbeError(Exception):
    """可预期的探测失败；报告给 stdout，进程返回 2。"""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        hint: str | None = None,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.status = status

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.hint:
            payload["hint"] = self.hint
        if self.status is not None:
            payload["status"] = self.status
        return payload


def configure_stdio() -> None:
    """固定 UTF-8，避免中文 Windows 下 stdout/stderr 编码不一致。"""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8")


def configure_logging(quiet: bool) -> None:
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    )
    LOGGER.handlers[:] = [handler]
    LOGGER.propagate = False
    LOGGER.setLevel(logging.WARNING if quiet else logging.INFO)


def emit(report: dict[str, Any], pretty: bool) -> None:
    """stdout 是数据通道，只输出最终 JSON。"""
    text = json.dumps(report, ensure_ascii=False, indent=2 if pretty else None)
    sys.stdout.write(text + "\n")
    sys.stdout.flush()


def api_url(base_url: str, path: str) -> str:
    parsed = urllib.parse.urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProbeError(
            "INVALID_BASE_URL",
            f"base URL must be absolute http(s): {base_url}",
            hint="例如 --base-url http://127.0.0.1:8765",
        )
    return base_url.rstrip("/") + path


def request_json(url: str, timeout: float) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
    except urllib.error.HTTPError as exc:
        body = exc.read()
        code, message = parse_error_body(body, default_code="HTTP_ERROR")
        raise ProbeError(
            code,
            message,
            hint=f"请求 {url} 返回 HTTP {exc.code}",
            status=exc.code,
        ) from exc
    except urllib.error.URLError as exc:
        raise ProbeError(
            "CONNECTION_ERROR",
            f"无法连接 {url}: {exc.reason}",
            hint="确认 serve 已启动，并检查 --base-url",
        ) from exc
    except TimeoutError as exc:
        raise ProbeError(
            "TIMEOUT",
            f"请求超时: {url}",
            hint="增大 --request-timeout 或检查服务负载",
        ) from exc
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProbeError(
            "INVALID_JSON",
            f"响应不是 UTF-8 JSON: {url}",
            hint=f"响应前 {min(len(body), 200)!r}",
        ) from exc
    if not isinstance(payload, dict):
        raise ProbeError("INVALID_JSON", f"响应不是 JSON 对象: {url}")
    return payload


def parse_error_body(body: bytes, *, default_code: str) -> tuple[str, str]:
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        text = body.decode("utf-8", errors="replace").strip()
        return default_code, text[:500] or "服务返回空错误响应"
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            code = error.get("code") or default_code
            message = error.get("message") or error.get("detail") or default_code
            return str(code), str(message)
        if payload.get("detail"):
            return default_code, str(payload["detail"])
    return default_code, json.dumps(payload, ensure_ascii=False)[:500]


def fetch_text(url: str, timeout: float, proxy: str | None) -> str:
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ProbeError(
            "INVALID_URL",
            f"URL must be absolute http(s): {url}",
        )
    handlers: list[Any] = []
    if proxy:
        handlers.append(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    opener = urllib.request.build_opener(*handlers)
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "text/html,application/xhtml+xml",
            "User-Agent": "ecom-crawler-live-probe/1.0",
        },
    )
    try:
        with opener.open(request, timeout=timeout) as response:
            body = response.read()
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as exc:
        raise ProbeError(
            "HTTP_ERROR",
            f"抓取失败: {url}",
            hint=f"HTTP {exc.code}",
            status=exc.code,
        ) from exc
    except urllib.error.URLError as exc:
        raise ProbeError(
            "CONNECTION_ERROR",
            f"抓取失败: {url}: {exc.reason}",
            hint="检查网络、代理或站点可达性",
        ) from exc
    except TimeoutError as exc:
        raise ProbeError("TIMEOUT", f"抓取超时: {url}") from exc
    try:
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


def write_artifact(path: str | None, content: str) -> dict[str, str]:
    if not path:
        return {}
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"out": str(target.resolve())}


def raw_json_text(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2) + "\n"


def summarize_task(payload: dict[str, Any]) -> dict[str, Any]:
    counts = payload.get("counts")
    if not isinstance(counts, dict):
        counts = {}
    rule = payload.get("rule")
    if not isinstance(rule, dict):
        rule = {}
    workbench = payload.get("workbench")
    if not isinstance(workbench, dict):
        workbench = None
    quality = payload.get("quality_exceptions")
    if not isinstance(quality, list):
        quality = []
    field_issues = [
        {
            "source_url": item.get("source_url"),
            "issues": item.get("field_issues"),
        }
        for item in quality
        if isinstance(item, dict) and item.get("field_issues")
    ]
    return {
        "task_id": payload.get("task_id"),
        "state": payload.get("state"),
        "outcome": payload.get("outcome"),
        "stop_reason": payload.get("stop_reason"),
        "stop_detail_code": payload.get("stop_detail_code"),
        "counts": counts,
        "quality": {
            "exception_count": len(quality),
            "field_issue_count": len(field_issues),
            "field_issue_samples": field_issues[:3],
        },
        "can_continue": bool(payload.get("can_continue")),
        "recovery_state": payload.get("recovery_state"),
        "rule": {
            "rule_id": rule.get("rule_id"),
            "rule_version": rule.get("rule_version"),
            "stale": rule.get("stale"),
            "active_version": rule.get("active_version"),
        },
        "workbench": (
            {
                "node_id": workbench.get("node_id"),
                "name": workbench.get("name"),
                "can_start": workbench.get("can_start"),
                "blocked_reason": workbench.get("blocked_reason"),
                "sample_url": workbench.get("sample_url"),
            }
            if workbench is not None
            else None
        ),
        "timestamps": {
            "created_at": payload.get("created_at"),
            "started_at": payload.get("started_at"),
            "finished_at": payload.get("finished_at"),
            "updated_at": payload.get("updated_at"),
        },
    }


def summarize_build(payload: dict[str, Any]) -> dict[str, Any]:
    model = payload.get("model")
    if not isinstance(model, dict):
        model = {}
    validation = payload.get("validation")
    if not isinstance(validation, dict):
        validation = {}
    smoke = validation.get("candidate_smoke")
    if not isinstance(smoke, dict):
        smoke = None
    regression = validation.get("regression")
    if not isinstance(regression, dict):
        regression = {}
    issue_checks = validation.get("issue_checks")
    if not isinstance(issue_checks, list):
        issue_checks = []
    status_reasons = validation.get("status_reasons")
    if not isinstance(status_reasons, list):
        status_reasons = []
    regressions = regression.get("regressions")
    if not isinstance(regressions, list):
        regressions = []
    diff = validation.get("diff")
    if not isinstance(diff, dict):
        diff = {}
    changed_fields = diff.get("changed_fields")
    if not isinstance(changed_fields, list):
        changed_fields = []
    token_usage = payload.get("token_usage")
    if not isinstance(token_usage, dict):
        token_usage = {}
    rule = payload.get("rule")
    if not isinstance(rule, dict):
        rule = {}
    source_rule = payload.get("source_rule")
    if not isinstance(source_rule, dict):
        source_rule = {}
    candidate_rule = payload.get("candidate_rule")
    if not isinstance(candidate_rule, dict):
        candidate_rule = {}
    repairs = payload.get("repairs")
    if not isinstance(repairs, list):
        repairs = []
    return {
        "build_id": payload.get("build_id"),
        "state": payload.get("state"),
        "outcome": payload.get("outcome"),
        "mode": payload.get("mode"),
        "error": payload.get("error"),
        "error_class": payload.get("error_class"),
        "model": {
            "provider": model.get("providerID"),
            "id": model.get("id"),
            "variant": model.get("variant"),
        },
        "rule": {
            "rule_id": rule.get("rule_id"),
            "rule_version": rule.get("rule_version"),
        },
        "source_rule_version": source_rule.get("rule_version"),
        "candidate_rule_version": candidate_rule.get("rule_version"),
        "repair": {
            "round": payload.get("repair_round"),
            "limit": payload.get("repair_limit"),
            "count": len(repairs),
        },
        "validation": {
            "status": validation.get("status"),
            "status_reasons": status_reasons,
            "candidate_smoke": (
                {
                    "valid_products": smoke.get("valid_products"),
                    "failed_products": smoke.get("failed_products"),
                    "excluded_products": smoke.get("excluded_products"),
                    "currencies": smoke.get("currencies"),
                }
                if smoke is not None
                else None
            ),
            "issue_check_count": len(issue_checks),
            "regression": {
                "required": regression.get("required"),
                "executed": regression.get("executed"),
                "checked": regression.get("checked"),
                "regression_count": len(regressions),
                "sample": (
                    regressions[0].get("sample")
                    if regressions and isinstance(regressions[0], dict)
                    else None
                ),
            },
            "changed_fields": changed_fields,
        },
        "token_usage": {
            "input": token_usage.get("input"),
            "output": token_usage.get("output"),
            "reasoning": token_usage.get("reasoning"),
            "cache": token_usage.get("cache"),
        },
        "timestamps": {
            "created_at": payload.get("created_at"),
            "started_at": payload.get("started_at"),
            "finished_at": payload.get("finished_at"),
            "elapsed_seconds": payload.get("elapsed_seconds"),
        },
    }


def build_warnings(summary: dict[str, Any]) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    if summary["state"] == "FINISHED" and summary["outcome"] == "failed":
        warnings.append(
            {
                "code": "BUILD_FAILED",
                "message": summary["error"] or "构建失败",
            }
        )
    validation = summary["validation"]
    if validation["status"] in {"FAILED", "INCOMPLETE"}:
        reasons = validation.get("status_reasons") or []
        warnings.append(
            {
                "code": "VALIDATION_BLOCKED",
                "message": (
                    f"验证状态 {validation['status']}"
                    + (f"：{'；'.join(str(item) for item in reasons)}" if reasons else "")
                ),
            }
        )
    return warnings


def summarize_health(payload: dict[str, Any]) -> dict[str, Any]:
    frontend = payload.get("frontend")
    if not isinstance(frontend, dict):
        frontend = {}
    return {
        "status": payload.get("status"),
        "version": payload.get("version"),
        "pid": payload.get("pid"),
        "port": payload.get("port"),
        "read_only": payload.get("read_only"),
        "tasks": payload.get("tasks"),
        "worker": payload.get("worker"),
        "rules_configured": payload.get("rules_configured"),
        "builds_available": payload.get("builds_available"),
        "db": payload.get("db"),
        "git": payload.get("git"),
        "frontend": {
            "kind": frontend.get("kind"),
            "mounted": frontend.get("mounted"),
            "built_at": frontend.get("built_at"),
        },
    }


def _walk_jsonld(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from _walk_jsonld(child)
    elif isinstance(value, list):
        for child in value:
            yield from _walk_jsonld(child)


def _jsonld_types(node: dict[str, Any]) -> set[str]:
    raw = node.get("@type")
    if isinstance(raw, str):
        return {raw}
    if isinstance(raw, list):
        return {str(item) for item in raw if isinstance(item, str)}
    return set()


def _text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped or None
    if isinstance(value, list):
        for item in value:
            text = _text(item)
            if text:
                return text
        return None
    if isinstance(value, dict):
        for key in ("name", "@value", "value"):
            text = _text(value.get(key))
            if text:
                return text
        return None
    return str(value).strip() or None


def _offer_fields(node: dict[str, Any]) -> dict[str, Any]:
    offers = node.get("offers")
    if isinstance(offers, list):
        offers = offers[0] if offers else None
    if not isinstance(offers, dict):
        return {"price": None, "currency": None, "availability": None}
    price = offers.get("price", offers.get("lowPrice", offers.get("highPrice")))
    currency = offers.get("priceCurrency")
    availability = offers.get("availability")
    return {
        "price": str(price) if price is not None else None,
        "currency": str(currency) if currency is not None else None,
        "availability": str(availability) if availability is not None else None,
    }


def extract_jsonld(html: str) -> dict[str, Any]:
    blocks = JSONLD_PATTERN.findall(html)
    nodes: list[dict[str, Any]] = []
    parsed_blocks = 0
    for block in blocks:
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        parsed_blocks += 1
        nodes.extend(_walk_jsonld(data))
    items: list[dict[str, Any]] = []
    for node in nodes:
        if not (_jsonld_types(node) & PRODUCT_TYPES):
            continue
        offer = _offer_fields(node)
        items.append(
            {
                "type": sorted(_jsonld_types(node) & PRODUCT_TYPES),
                "name": _text(node.get("name")),
                "brand": _text(node.get("brand")),
                "category": _text(node.get("category")),
                "sku": _text(node.get("sku")),
                "gtin": _text(node.get("gtin")),
                "mpn": _text(node.get("mpn")),
                "url": _text(node.get("url")),
                **offer,
            }
        )
    return {
        "blocks": len(blocks),
        "parsed_blocks": parsed_blocks,
        "count": len(items),
        "items": items,
    }


def build_jsonld_data(html: str, *, limit: int) -> dict[str, Any]:
    parsed = extract_jsonld(html)
    items = parsed["items"]
    if not items:
        raise ProbeError(
            "EMPTY_RESULT",
            "没有找到 Product/ProductGroup JSON-LD",
            hint=(
                f"共 {parsed['blocks']} 个 ld+json 块，"
                f"解析成功 {parsed['parsed_blocks']} 个；"
                "可检查页面结构或改用 htmlmini"
            ),
        )
    truncated = len(items) > limit
    return {
        "blocks": parsed["blocks"],
        "parsed_blocks": parsed["parsed_blocks"],
        "count": len(items),
        "truncated": truncated,
        "items": items[:limit],
    }


def wait_for_task(
    task_id: str,
    *,
    base_url: str,
    request_timeout: float,
    timeout: float,
    interval: float,
) -> dict[str, Any]:
    url = api_url(base_url, f"/api/tasks/{urllib.parse.quote(task_id)}")
    deadline = time.monotonic() + timeout
    previous: tuple[Any, Any] | None = None
    while True:
        payload = request_json(url, request_timeout)
        summary = summarize_task(payload)
        current = (summary["state"], summary["outcome"])
        if current != previous:
            LOGGER.info(
                "task %s: state=%s outcome=%s valid=%s failed=%s",
                task_id,
                summary["state"],
                summary["outcome"],
                (summary["counts"] or {}).get("valid_products"),
                (summary["counts"] or {}).get("failed_products"),
            )
            previous = current
        if summary["state"] in TERMINAL_TASK_STATES:
            return payload
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProbeError(
                "TIMEOUT",
                f"等待任务超时: {task_id}",
                hint=f"最后状态 {summary['state']}/{summary['outcome']}",
            )
        time.sleep(min(interval, remaining))


def wait_for_build(
    build_id: str,
    *,
    base_url: str,
    request_timeout: float,
    timeout: float,
    interval: float,
) -> dict[str, Any]:
    url = api_url(base_url, f"/api/builds/{urllib.parse.quote(build_id)}")
    deadline = time.monotonic() + timeout
    previous: tuple[Any, Any] | None = None
    while True:
        payload = request_json(url, request_timeout)
        summary = summarize_build(payload.get("build") or payload)
        current = (summary["state"], summary["outcome"])
        if current != previous:
            LOGGER.info(
                "build %s: state=%s outcome=%s repair=%s/%s",
                build_id,
                summary["state"],
                summary["outcome"],
                summary["repair"]["round"],
                summary["repair"]["limit"],
            )
            previous = current
        if summary["state"] in TERMINAL_BUILD_STATES:
            return payload
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ProbeError(
                "TIMEOUT",
                f"等待构建超时: {build_id}",
                hint=f"最后状态 {summary['state']}/{summary['outcome']}",
            )
        time.sleep(min(interval, remaining))


def report(
    operation: str,
    target: str | None,
    data: dict[str, Any],
    *,
    artifacts: dict[str, str] | None = None,
    warnings: list[dict[str, Any]] | None = None,
    next_step: str | None = None,
) -> dict[str, Any]:
    return {
        "ok": True,
        "operation": operation,
        "target": target,
        "observed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "data": data,
        "warnings": warnings or [],
        "artifacts": artifacts or {},
        "next": next_step,
    }


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--base-url",
        default=DEFAULT_BASE_URL,
        help=f"serve 入口，默认 {DEFAULT_BASE_URL}",
    )
    common.add_argument(
        "--request-timeout",
        type=float,
        default=20.0,
        help="单次 HTTP 请求超时秒数，默认 20",
    )
    common.add_argument(
        "--out",
        help="把原始响应或 HTML 写到该文件；只写文件，不回显全文",
    )
    common.add_argument(
        "--pretty",
        action="store_true",
        help="缩进输出 JSON；默认单行，便于管道处理",
    )
    common.add_argument(
        "--quiet",
        action="store_true",
        help="不输出等待进度，只保留最终报告",
    )

    parser = argparse.ArgumentParser(
        prog="live_probe.py",
        description="以固定 JSON 契约读取任务、构建和 JSON-LD，避免整页或空输出。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python scripts/live_probe.py health\n"
            "  python scripts/live_probe.py task web-abc123 --out evidence/task.json\n"
            "  python scripts/live_probe.py wait-build build-abc123 --timeout 900\n"
            "  python scripts/live_probe.py jsonld https://example.com/p/1 "
            "--proxy http://127.0.0.1:7897 --out evidence/page.html\n"
        ),
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("health", parents=[common], help="读取 /api/health")

    task = subparsers.add_parser("task", parents=[common], help="读取任务摘要")
    task.add_argument("task_id")

    build = subparsers.add_parser("build", parents=[common], help="读取构建摘要")
    build.add_argument("build_id")

    wait_task = subparsers.add_parser(
        "wait-task", parents=[common], help="等待任务进入 FINISHED/CANCELLED"
    )
    wait_task.add_argument("task_id")
    wait_task.add_argument("--timeout", type=float, default=900.0, help="等待上限秒数")
    wait_task.add_argument("--interval", type=float, default=5.0, help="轮询间隔秒数")

    wait_build = subparsers.add_parser(
        "wait-build", parents=[common], help="等待构建进入 FINISHED/CANCELLED"
    )
    wait_build.add_argument("build_id")
    wait_build.add_argument("--timeout", type=float, default=900.0, help="等待上限秒数")
    wait_build.add_argument("--interval", type=float, default=5.0, help="轮询间隔秒数")

    jsonld = subparsers.add_parser(
        "jsonld", parents=[common], help="提取页面 Product/ProductGroup JSON-LD"
    )
    jsonld.add_argument("url")
    jsonld.add_argument("--proxy", help="HTTP(S) 代理，例如 http://127.0.0.1:7897")
    jsonld.add_argument("--limit", type=int, default=5, help="最多输出的商品条数，默认 5")
    return parser


def dispatch(args: argparse.Namespace) -> dict[str, Any]:
    if args.command == "health":
        payload = request_json(api_url(args.base_url, "/api/health"), args.request_timeout)
        artifacts = write_artifact(args.out, raw_json_text(payload))
        return report("health", args.base_url, summarize_health(payload), artifacts=artifacts)

    if args.command in {"task", "build"}:
        kind = args.command
        item_id = args.task_id if kind == "task" else args.build_id
        path = f"/api/{kind}s/{urllib.parse.quote(item_id)}"
        payload = request_json(api_url(args.base_url, path), args.request_timeout)
        data = (
            summarize_task(payload)
            if kind == "task"
            else summarize_build(payload.get("build") or payload)
        )
        artifacts = write_artifact(args.out, raw_json_text(payload))
        warnings = build_warnings(data) if kind == "build" else []
        return report(kind, item_id, data, artifacts=artifacts, warnings=warnings)

    if args.command == "wait-task":
        payload = wait_for_task(
            args.task_id,
            base_url=args.base_url,
            request_timeout=args.request_timeout,
            timeout=args.timeout,
            interval=args.interval,
        )
        artifacts = write_artifact(args.out, raw_json_text(payload))
        return report(
            "wait-task",
            args.task_id,
            summarize_task(payload),
            artifacts=artifacts,
        )

    if args.command == "wait-build":
        payload = wait_for_build(
            args.build_id,
            base_url=args.base_url,
            request_timeout=args.request_timeout,
            timeout=args.timeout,
            interval=args.interval,
        )
        artifacts = write_artifact(args.out, raw_json_text(payload))
        summary = summarize_build(payload.get("build") or payload)
        return report(
            "wait-build",
            args.build_id,
            summary,
            artifacts=artifacts,
            warnings=build_warnings(summary),
        )

    if args.command == "jsonld":
        html = fetch_text(args.url, args.request_timeout, args.proxy)
        artifacts = write_artifact(args.out, html)
        return report(
            "jsonld",
            args.url,
            build_jsonld_data(html, limit=max(1, min(args.limit, 20))),
            artifacts=artifacts,
        )

    raise ProbeError("UNKNOWN_COMMAND", f"未知命令: {args.command}")


def main(argv: list[str] | None = None) -> int:
    configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    configure_logging(args.quiet)
    try:
        result = dispatch(args)
    except ProbeError as exc:
        LOGGER.error("%s: %s", exc.code, exc.message)
        emit(
            {
                "ok": False,
                "operation": args.command,
                "target": getattr(
                    args,
                    "task_id",
                    getattr(args, "build_id", getattr(args, "url", None)),
                ),
                "error": exc.as_dict(),
            },
            args.pretty,
        )
        return 2
    except KeyboardInterrupt:
        LOGGER.error("已中断")
        emit(
            {
                "ok": False,
                "operation": args.command,
                "error": {"code": "INTERRUPTED", "message": "用户中断"},
            },
            args.pretty,
        )
        return 130
    emit(result, args.pretty)
    return 0


if __name__ == "__main__":
    sys.exit(main())
