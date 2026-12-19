#!/usr/bin/env python3
"""Check page-shell geometry for standard and full-bleed routes.

This is a browser-level delivery gate, not a replacement for component tests.
It catches route-shell regressions such as a child route inheriting a parent's
full-bleed layout and losing the standard page padding.

Example:
    python scripts/check_frontend_shell.py --base-url http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

DEFAULT_STANDARD_ROUTES = (
    "/workbench/tasks/__shell_check__",
    "/tasks/__shell_check__",
    "/builds/__shell_check__",
)
DEFAULT_FULL_BLEED_ROUTES = ("/workbench",)
DEFAULT_WIDTHS = (1280, 390)
EXPECTED_PADDING = {1280: 32.0, 390: 16.0}
TOLERANCE_PX = 0.75


@dataclass
class Geometry:
    route: str
    width: int
    title: str
    container_left: float
    container_right: float
    padding_left: float
    padding_right: float
    max_width: str
    content_left: float
    content_right: float
    overflow_x: bool


def route_url(base_url: str, route: str) -> str:
    base = base_url.rstrip("/")
    path = route if route.startswith("/") else f"/{route}"
    return f"{base}{path}"


def measure(page, base_url: str, route: str, width: int) -> Geometry:
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(route_url(base_url, route), wait_until="domcontentloaded")
    page.wait_for_selector("main", state="attached", timeout=15_000)
    page.wait_for_timeout(350)
    data = page.evaluate(
        """
        () => {
          const main = document.querySelector('main');
          const container = main?.querySelector(':scope > div');
          const rect = container?.getBoundingClientRect();
          const style = container ? getComputedStyle(container) : null;
          const paddingLeft = style ? parseFloat(style.paddingLeft) : 0;
          const paddingRight = style ? parseFloat(style.paddingRight) : 0;
          return {
            title: document.title,
            left: rect ? rect.left : 0,
            right: rect ? rect.right : 0,
            paddingLeft,
            paddingRight,
            maxWidth: style ? style.maxWidth : '',
            overflowX: document.documentElement.scrollWidth > innerWidth + 1,
          };
        }
        """
    )
    content_left = data["left"] + data["paddingLeft"]
    content_right = data["right"] - data["paddingRight"]
    return Geometry(
        route=route,
        width=width,
        title=data["title"],
        container_left=data["left"],
        container_right=data["right"],
        padding_left=data["paddingLeft"],
        padding_right=data["paddingRight"],
        max_width=data["maxWidth"],
        content_left=content_left,
        content_right=content_right,
        overflow_x=data["overflowX"],
    )


def check(
    geometries: Iterable[Geometry], *, expected_padding: float, full_bleed: bool
) -> list[str]:
    failures: list[str] = []
    for item in geometries:
        prefix = f"{item.route} @ {item.width}px"
        if item.overflow_x:
            failures.append(f"{prefix}: page-level horizontal overflow")
        if full_bleed:
            if abs(item.padding_left) > TOLERANCE_PX or abs(item.padding_right) > TOLERANCE_PX:
                failures.append(
                    f"{prefix}: full-bleed route should have 0px padding, "
                    f"got {item.padding_left:.1f}/{item.padding_right:.1f}px"
                )
            continue
        if abs(item.padding_left - expected_padding) > TOLERANCE_PX:
            failures.append(
                f"{prefix}: padding-left {item.padding_left:.1f}px, "
                f"expected {expected_padding:.0f}px"
            )
        if abs(item.padding_right - expected_padding) > TOLERANCE_PX:
            failures.append(
                f"{prefix}: padding-right {item.padding_right:.1f}px, "
                f"expected {expected_padding:.0f}px"
            )
        if item.max_width == "none":
            failures.append(f"{prefix}: page container has no max-width")
        if item.content_left >= item.content_right:
            failures.append(f"{prefix}: page content area is not positive")
    return failures


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8765",
        help="running app base URL (default: http://127.0.0.1:8765)",
    )
    parser.add_argument(
        "--standard-route",
        action="append",
        dest="standard_routes",
        help="standard page route; repeatable",
    )
    parser.add_argument(
        "--full-bleed-route",
        action="append",
        dest="full_bleed_routes",
        help="full-bleed page route; repeatable",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="print machine-readable geometry instead of a table",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    standard_routes = tuple(args.standard_routes or DEFAULT_STANDARD_ROUTES)
    full_bleed_routes = tuple(args.full_bleed_routes or DEFAULT_FULL_BLEED_ROUTES)
    results: list[Geometry] = []
    failures: list[str] = []

    with sync_playwright() as playwright:
        try:
            browser = playwright.chromium.launch(headless=True)
        except PlaywrightError as exc:
            print(
                "无法启动 Chromium；先安装浏览器："
                "python -m playwright install chromium",
                file=sys.stderr,
            )
            print(str(exc), file=sys.stderr)
            return 2

        try:
            page = browser.new_page()
            for route in standard_routes:
                for width in DEFAULT_WIDTHS:
                    item = measure(page, args.base_url, route, width)
                    results.append(item)
                    failures.extend(
                        check(
                            [item],
                            expected_padding=EXPECTED_PADDING[width],
                            full_bleed=False,
                        )
                    )
            for route in full_bleed_routes:
                for width in DEFAULT_WIDTHS:
                    item = measure(page, args.base_url, route, width)
                    results.append(item)
                    failures.extend(
                        check([item], expected_padding=0.0, full_bleed=True)
                    )
        finally:
            browser.close()

    if args.json:
        print(
            json.dumps(
                [
                    {
                        "route": item.route,
                        "width": item.width,
                        "title": item.title,
                        "paddingLeft": item.padding_left,
                        "paddingRight": item.padding_right,
                        "maxWidth": item.max_width,
                        "contentLeft": item.content_left,
                        "contentRight": item.content_right,
                        "overflowX": item.overflow_x,
                    }
                    for item in results
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print("route                                         width  padding  max-width  overflow")
        for item in results:
            print(
                f"{item.route:<45} {item.width:>5}  "
                f"{item.padding_left:>3.0f}/{item.padding_right:<3.0f}  "
                f"{item.max_width:<9}  {'yes' if item.overflow_x else 'no'}"
            )

    if failures:
        print("\n页面外壳检查失败：", file=sys.stderr)
        for failure in failures:
            print(f"- {failure}", file=sys.stderr)
        return 1
    print("\n页面外壳检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
