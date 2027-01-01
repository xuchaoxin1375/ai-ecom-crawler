#!/usr/bin/env python3
"""Check table geometry and page overflow for the workbench UI.

This is the repeatable part of the screenshot acceptance gate. It checks the
things that are easy to miss in a static screenshot review:

- page-level horizontal overflow;
- sticky table headers inside their scroller;
- `thead th` and first-row `td` x/width alignment;
- header/first-row overlap;
- console errors during the run.

The script does not decide visual quality; it produces geometry evidence that
must be read alongside the screenshots. Run it against the user-facing 8765
instance, not a temporary port.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlencode, urljoin, urlsplit, urlunsplit

from patchright.sync_api import TimeoutError as PlaywrightTimeoutError
from patchright.sync_api import sync_playwright

DEFAULT_PATHS = [
    "/proxies?view=groups",
    "/proxies?view=listeners",
    "/proxies?view=connections",
    "/proxies?view=providers",
    "/proxies?tab=pools",
]
VIEWPORT_RE = re.compile(r"^(?P<width>\d+)x(?P<height>\d+)$")
TOLERANCE_PX = 1.0


@dataclass
class TableReport:
    index: int
    caption: str
    header_offset: float
    columns: int
    violations: list[str] = field(default_factory=list)


@dataclass
class RunReport:
    viewport: str
    path: str
    url: str
    page_overflow: float
    scroll_y: float
    table_count: int
    detail_table_count: int
    tables: list[TableReport] = field(default_factory=list)
    console_errors: list[str] = field(default_factory=list)
    screenshot: str | None = None
    violations: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.violations


def parse_viewports(value: str) -> list[tuple[int, int]]:
    viewports: list[tuple[int, int]] = []
    for item in value.split(","):
        item = item.strip()
        if not item:
            continue
        match = VIEWPORT_RE.match(item)
        if not match:
            raise argparse.ArgumentTypeError(
                f"viewport 必须是 WIDTHxHEIGHT，例如 1280x900：{item}"
            )
        width = int(match.group("width"))
        height = int(match.group("height"))
        if width < 1 or height < 1:
            raise argparse.ArgumentTypeError(f"viewport 尺寸必须为正数：{item}")
        viewports.append((width, height))
    if not viewports:
        raise argparse.ArgumentTypeError("至少需要一个 viewport")
    return viewports


def with_instance(path: str, instance: str) -> str:
    if not instance:
        return path
    parsed = urlsplit(path)
    query = parsed.query
    if "instance=" in query:
        return path
    extra = urlencode({"instance": instance})
    query = f"{query}&{extra}" if query else extra
    return urlunsplit(("", "", parsed.path or "/", query, parsed.fragment))


def join_url(base_url: str, path: str) -> str:
    return urljoin(base_url.rstrip("/") + "/", path.lstrip("/"))


def safe_name(path: str) -> str:
    parsed = urlsplit(path)
    query = parsed.query.replace("&", "-").replace("=", "-")
    name = f"{parsed.path.strip('/') or 'root'}-{query}" if query else parsed.path.strip("/")
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-") or "root"


GEOMETRY_JS = """
() => {
  const round = (value) => Math.round(value * 100) / 100;
  const rect = (element) => {
    const box = element.getBoundingClientRect();
    return {
      x: round(box.x),
      y: round(box.y),
      width: round(box.width),
      height: round(box.height),
      top: round(box.top),
      bottom: round(box.bottom),
    };
  };
  const tables = [...document.querySelectorAll("table.ecom-data-table")].map(
    (table, index) => {
      const caption = table.querySelector("caption")?.textContent?.trim() ?? "";
      const thead = table.querySelector("thead");
      const ths = [...table.querySelectorAll("thead th")];
      const firstRow = table.querySelector("tbody tr");
      const emptyRow = firstRow?.querySelector("td[colspan]");
      const tds = firstRow && !emptyRow ? [...firstRow.querySelectorAll("td")] : [];
      return {
        index,
        caption,
        thead: thead ? rect(thead) : null,
        headerOffset: thead && ths.length ? round(ths[0].getBoundingClientRect().top - thead.getBoundingClientRect().top) : null,
        ths: ths.map(rect),
        tds: tds.map(rect),
      };
    },
  );
  const doc = document.documentElement;
  return {
    pageOverflow: round(doc.scrollWidth - doc.clientWidth),
    scrollY: round(window.scrollY),
    tableCount: tables.length,
    detailTableCount: document.querySelectorAll("[role=tabpanel] table.ecom-data-table").length,
    tables,
  };
}
"""


def check_table(table: dict[str, Any]) -> TableReport:
    report = TableReport(
        index=int(table["index"]),
        caption=str(table["caption"]),
        header_offset=float(table["headerOffset"] or 0),
        columns=len(table["ths"]),
    )
    ths = table["ths"]
    tds = table["tds"]
    if not ths:
        report.violations.append("表格没有表头")
        return report
    if abs(report.header_offset) > TOLERANCE_PX:
        report.violations.append(
            f"表头相对 scroller 偏移 {report.header_offset:g}px；应为 0px"
        )
    if not tds:
        # Empty-state tables render one colspan cell; header geometry still
        # matters, but there is no first data row to compare against.
        return report
    if len(ths) != len(tds):
        report.violations.append(
            f"表头 {len(ths)} 列与首行 {len(tds)} 列数量不一致"
        )
    for index, (th, td) in enumerate(zip(ths, tds)):
        label = f"第 {index + 1} 列"
        if abs(float(th["x"]) - float(td["x"])) > TOLERANCE_PX:
            report.violations.append(
                f"{label} x 不对齐：表头 {th['x']:g}，首行 {td['x']:g}"
            )
        if abs(float(th["width"]) - float(td["width"])) > TOLERANCE_PX:
            report.violations.append(
                f"{label} 宽度不一致：表头 {th['width']:g}，首行 {td['width']:g}"
            )
        if float(th["bottom"]) > float(td["top"]) + TOLERANCE_PX:
            report.violations.append(
                f"{label} 表头压住首行：th.bottom={th['bottom']:g}，td.top={td['top']:g}"
            )
    return report


def run_viewport(
    page: Any,
    *,
    width: int,
    height: int,
    paths: list[str],
    base_url: str,
    instance: str,
    wait_ms: int,
    timeout: int,
    screenshot_dir: Path | None,
    require_tables: bool,
) -> list[RunReport]:
    reports: list[RunReport] = []
    console_errors: list[str] = []

    def on_console(message: Any) -> None:
        if message.type == "error":
            text = message.text
            if "favicon" in text.lower():
                return
            # The pinned metacubexd build is same-origin with the app.  Its
            # optional control-center probe calls /api/control/info, which is
            # not an app route; that 404 is the panel's, not the app's.
            location = message.location or {}
            source = str(location.get("url") or "")
            if "/api/control/" in source:
                return
            # External resources the panel probes (GitHub release check,
            # latency URL) are also not app failures.  Keep errors with no
            # source URL so app failures are not silently dropped.
            if source and "127.0.0.1:8765" not in source and "localhost:8765" not in source:
                return
            console_errors.append(text)

    for raw_path in paths:
        path = with_instance(raw_path, instance)
        url = join_url(base_url, path)
        console_errors.clear()
        page.on("console", on_console)
        # 旧任务详情页与代理详情页的 view= 参数会渲染 [role=tabpanel]；
        # 工作台任务详情的 ?view=data 是普通页面页签，没有 tabpanel 容器。
        detail_view = "view=" in raw_path and not urlsplit(raw_path).path.startswith(
            "/workbench/tasks/"
        )
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=timeout)
            page.wait_for_selector("h1", timeout=timeout)
            if detail_view:
                page.wait_for_selector("[role=tabpanel]", timeout=timeout)
                if require_tables and width >= 700:
                    page.wait_for_selector(
                        "[role=tabpanel] table.ecom-data-table",
                        timeout=timeout,
                    )
                else:
                    page.wait_for_timeout(wait_ms)
            elif require_tables and width >= 700:
                page.wait_for_selector("table.ecom-data-table", timeout=timeout)
            else:
                page.wait_for_timeout(wait_ms)
        except PlaywrightTimeoutError as exc:
            reports.append(
                RunReport(
                    viewport=f"{width}x{height}",
                    path=raw_path,
                    url=url,
                    page_overflow=0,
                    scroll_y=0,
                    table_count=0,
                    detail_table_count=0,
                    console_errors=list(console_errors),
                    violations=[f"页面或表格加载超时：{exc}"],
                )
            )
            page.remove_listener("console", on_console)
            continue

        geometry = page.evaluate(GEOMETRY_JS)
        report = RunReport(
            viewport=f"{width}x{height}",
            path=raw_path,
            url=url,
            page_overflow=float(geometry["pageOverflow"]),
            scroll_y=float(geometry["scrollY"]),
            table_count=int(geometry["tableCount"]),
            detail_table_count=int(geometry["detailTableCount"]),
            console_errors=list(console_errors),
        )
        if report.page_overflow > TOLERANCE_PX:
            report.violations.append(
                f"页面横向溢出 {report.page_overflow:g}px（scrollWidth - clientWidth）"
            )
        if (
            require_tables
            and width >= 700
            and (report.detail_table_count == 0 if detail_view else report.table_count == 0)
        ):
            scope = "详情页" if detail_view else "页面"
            report.violations.append(
                f"{scope}在该宽度下没有渲染表格；可能是错误切到卡片视图或页面未加载"
            )
        for table in geometry["tables"]:
            report.tables.append(check_table(table))
        report.violations.extend(
            violation
            for table in report.tables
            for violation in table.violations
        )
        if report.console_errors:
            report.violations.extend(
                f"控制台错误：{text}" for text in report.console_errors
            )

        if screenshot_dir is not None:
            screenshot_dir.mkdir(parents=True, exist_ok=True)
            selector = "table.ecom-data-table" if report.table_count else "ul[aria-label]"
            target = page.locator(selector).first
            if target.count():
                target.scroll_into_view_if_needed(timeout=timeout)
                page.wait_for_timeout(150)
            screenshot_path = screenshot_dir / f"{width}x{height}-{safe_name(path)}.png"
            page.screenshot(path=str(screenshot_path), full_page=False)
            report.screenshot = str(screenshot_path)

        page.remove_listener("console", on_console)
        reports.append(report)
    return reports


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "检查 workbench 页面在指定 viewport 下的页面横向溢出、表格表头偏移、"
            "表头/首行对齐和控制台错误。"
        )
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8765",
        help="用户实际入口，默认 http://127.0.0.1:8765",
    )
    parser.add_argument(
        "--path",
        action="append",
        dest="paths",
        help="要检查的路径，可重复；默认检查 /proxies 的分组/监听/连接/订阅和代理池页签",
    )
    parser.add_argument(
        "--instance",
        default="",
        help="可选 mihomo 实例 id；默认使用页面的当前实例",
    )
    parser.add_argument(
        "--viewports",
        default="1280x900",
        help="逗号分隔的 WIDTHxHEIGHT，默认 1280x900；窄屏仅在任务需要时显式传入",
    )
    parser.add_argument(
        "--wait-ms",
        type=int,
        default=800,
        help="页面加载后等待毫秒数，默认 800",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=30000,
        help="单页超时毫秒数，默认 30000",
    )
    parser.add_argument(
        "--screenshot-dir",
        type=Path,
        default=None,
        help="可选截图目录；截图是辅助证据，仍需 Agent 实际查看",
    )
    parser.add_argument(
        "--require-tables",
        action="store_true",
        help="桌面宽度（>=700px）必须渲染表格；用于防止误切卡片视图",
    )
    parser.add_argument(
        "--json",
        type=Path,
        default=None,
        help="可选 JSON 报告输出路径；默认只打印摘要",
    )
    args = parser.parse_args()

    try:
        viewports = parse_viewports(args.viewports)
    except argparse.ArgumentTypeError as exc:
        parser.error(str(exc))

    paths = args.paths or DEFAULT_PATHS
    all_reports: list[RunReport] = []
    setup_error: str | None = None
    with sync_playwright() as playwright:
        browser = None
        for launch_kwargs in ({"channel": "chrome"}, {}):
            try:
                browser = playwright.chromium.launch(headless=True, **launch_kwargs)
                break
            except Exception as exc:  # noqa: BLE001 - report the launch failure below
                setup_error = f"{type(exc).__name__}: {exc}"
        if browser is None:
            print(f"启动浏览器失败：{setup_error}", file=sys.stderr)
            return 2
        try:
            for width, height in viewports:
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                all_reports.extend(
                    run_viewport(
                        page,
                        width=width,
                        height=height,
                        paths=paths,
                        base_url=args.base_url,
                        instance=args.instance,
                        wait_ms=args.wait_ms,
                        timeout=args.timeout,
                        screenshot_dir=args.screenshot_dir,
                        require_tables=args.require_tables,
                    )
                )
                context.close()
        finally:
            browser.close()

    for report in all_reports:
        status = "PASS" if report.ok else "FAIL"
        table_text = ", ".join(
            f"{table.caption or 'table'}[{table.columns}]" for table in report.tables
        )
        print(
            f"{status} {report.viewport} {report.path} "
            f"overflow={report.page_overflow:g}px tables={report.table_count} "
            f"detail={report.detail_table_count}"
            f"{f' ({table_text})' if table_text else ''}"
        )
        for violation in report.violations:
            print(f"  - {violation}")

    payload = {
        "base_url": args.base_url,
        "paths": paths,
        "viewports": [f"{width}x{height}" for width, height in viewports],
        "ok": all(report.ok for report in all_reports),
        "results": [asdict(report) for report in all_reports],
    }
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        "UI geometry:",
        "PASS" if payload["ok"] else "FAIL",
        f"({len(all_reports)} page/viewport checks)",
    )
    return 0 if payload["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
