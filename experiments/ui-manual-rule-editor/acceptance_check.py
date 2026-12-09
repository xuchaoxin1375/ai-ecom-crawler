"""Scroll-reachability acceptance check for the manual collector prototype (v2).

Checks, per viewport:
  - no page-level horizontal overflow
  - every [data-scroll-region] that has overflow can scroll its tagged
    reach-target fully into the region rect (this is the regression the
    v1 fixed-height workspace hid: content clipped by overflow:hidden
    with no scroll path)
  - sticky topbar does not cover a focused/scrolled-to control (narrow)
  - core interactions: preset switch, record-mode switch, add field,
    point-pick assignment, validation run, drawer

Usage (needs Playwright, e.g. the app venv):
  python acceptance_check.py --base-url http://127.0.0.1:8890/ --out <evidence-dir>
Exit code 0 = all checks passed.
"""

import argparse
import pathlib
import sys

from playwright.sync_api import sync_playwright

FAILURES: list[str] = []
PASSES: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    (PASSES if ok else FAILURES).append(f"{name} {detail}".strip())
    print(f"{'PASS' if ok else 'FAIL'}  {name}  {detail}")


def rect_inside(inner, outer, tol=2):
    return (
        inner["top"] >= outer["top"] - tol
        and inner["bottom"] <= outer["bottom"] + tol
        and inner["left"] >= outer["left"] - tol
        and inner["right"] <= outer["right"] + tol
    )


def probe_reach(page, region_sel: str, target_sel: str, label: str, viewport: str, expect_bottom: bool = False) -> None:
    """Scroll region so target is visible; assert it lands inside the region rect.

    expect_bottom: for targets taller than the region (long <pre>, full page),
    scroll the region to its max and assert the target's bottom edge aligns
    with the region's bottom edge instead of requiring the whole target inside.
    """
    result = page.evaluate(
        """([regionSel, targetSel, expectBottom]) => {
          const region = document.querySelector(regionSel);
          const target = document.querySelector(targetSel);
          if (!region || !target) return {found: false};
          if (expectBottom) region.scrollTop = region.scrollHeight;
          else target.scrollIntoView({block: 'nearest', inline: 'nearest'});
          const rr = region.getBoundingClientRect();
          const tr = target.getBoundingClientRect();
          const cs = getComputedStyle(region);
          return {
            found: true,
            overflowY: cs.overflowY,
            region: {top: rr.top, bottom: rr.bottom, left: rr.left, right: rr.right},
            target: {top: tr.top, bottom: tr.bottom, left: tr.left, right: tr.right},
            scrollTop: region.scrollTop, scrollH: region.scrollHeight, clientH: region.clientHeight,
          };
        }""",
        [region_sel, target_sel, expect_bottom],
    )
    if not result.get("found"):
        check(f"{viewport} reach:{label}", False, "region or target not found")
        return
    if expect_bottom:
        ok = abs(result["target"]["bottom"] - result["region"]["bottom"]) <= 3 or rect_inside(result["target"], result["region"])
    else:
        ok = rect_inside(result["target"], result["region"])
    check(
        f"{viewport} reach:{label}",
        ok,
        f"inside/bottom-aligned={ok} scrollTop={result['scrollTop']}/{result['scrollH'] - result['clientH']} overflowY={result['overflowY']}",
    )


def no_h_overflow(page, viewport: str) -> None:
    data = page.evaluate(
        "() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth, cw: document.documentElement.clientWidth})"
    )
    check(f"{viewport} no-h-overflow", data["sw"] <= data["iw"] + 1, f"scrollWidth={data['sw']} innerWidth={data['iw']}")


def desktop_checks(page, out: pathlib.Path, viewport: str) -> None:
    page.goto(BASE_URL, wait_until="networkidle")
    page.wait_for_timeout(250)
    no_h_overflow(page, viewport)

    # editor: pipeline last row + add-op button must be scrollable into view
    probe_reach(page, ".editor-scroll", ".pipeline-row:last-of-type", "editor-pipeline-end", viewport)
    probe_reach(page, ".editor-scroll", "[data-reach='add-op']", "editor-add-op", viewport)
    # field list: last row (product preset has many fields; custom by default)
    probe_reach(page, ".field-list", ".field-row:last-of-type", "field-list-end", viewport)
    # preview pane: switch to validation tab, run button at the end
    page.locator("[data-ptab='validation']").click()
    page.wait_for_timeout(150)
    probe_reach(page, ".preview-scroll", "[data-reach='run-validation']", "validation-run-btn", viewport)
    probe_reach(page, ".preview-scroll", "#validationMeta", "validation-meta-end", viewport)
    # page preview tab: viewport internal scroll reaches the footnote/end of page
    page.locator("[data-ptab='page']").click()
    page.wait_for_timeout(150)
    probe_reach(page, ".page-viewport", ".fake-page", "page-viewport-end", viewport, expect_bottom=True)
    # drawer: open YAML tab, body scrolls
    page.locator("#viewYaml").click()
    page.wait_for_timeout(200)
    yaml_text = page.locator(".drawer-body .code-block").inner_text()
    check(f"{viewport} drawer-yaml", "manual-v0" in yaml_text, f"len={len(yaml_text)}")
    probe_reach(page, ".drawer-body", ".drawer-body .code-block", "drawer-yaml-end", viewport, expect_bottom=True)
    page.locator("#drawerToggle").click()
    page.wait_for_timeout(120)

    # interactions ------------------------------------------------------------
    # preset -> product (12 rows): field list must still reach its end
    page.locator("#presetSelect").select_option("product")
    page.wait_for_timeout(250)
    check(f"{viewport} preset-product", page.locator("#fieldCount").inner_text() == "10",
          f"fieldCount={page.locator('#fieldCount').inner_text()}")
    probe_reach(page, ".field-list", ".field-row:last-of-type", "product-field-list-end", viewport)
    probe_reach(page, ".editor-scroll", "[data-reach='add-op']", "product-editor-add-op", viewport)
    page.locator("#presetSelect").select_option("custom")
    page.wait_for_timeout(250)

    # record mode -> list: row selector card visible, list preview end reachable
    page.locator("[data-record-mode='list']").click()
    page.wait_for_timeout(250)
    has_row = page.locator("#rowSelector").count() == 1
    check(f"{viewport} record-mode-list", has_row)
    probe_reach(page, ".page-viewport", ".fake-card:last-of-type", "list-last-card", viewport)
    page.locator("[data-record-mode='single']").click()
    page.wait_for_timeout(200)

    # point-pick: enable, click h1, first source selector becomes the element selector
    page.locator("#pickModeBtn").click()
    page.wait_for_timeout(120)
    before = page.locator("#fieldEditor [data-prop='selector']").first.input_value()
    page.locator(".page-el[data-el='author']").first.click()
    page.wait_for_timeout(200)
    after = page.locator("#fieldEditor [data-prop='selector']").first.input_value()
    check(f"{viewport} point-pick", after != before and "author" in after, f"{before!r} -> {after!r}")
    page.locator("#pickModeBtn").click()
    page.wait_for_timeout(120)

    # add field via dialog
    page.locator("#addFieldBtn").click()
    page.locator("#newFieldLabel").fill("测试字段")
    page.locator("#newFieldKey").fill("test_field")
    page.locator("#fieldForm button[type=submit]").click()
    page.wait_for_timeout(250)
    has_new = page.locator(".field-row", has_text="测试字段").count() == 1
    check(f"{viewport} add-field", has_new)

    # screenshots: top, editor scrolled to pipeline, validation tab
    page.screenshot(path=str(out / f"{viewport}-top.png"))
    page.locator(".field-row[data-field-id='f_title']").click()
    page.wait_for_timeout(150)
    page.locator("[data-reach='add-op']").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    page.screenshot(path=str(out / f"{viewport}-editor-pipeline.png"))


def narrow_checks(page, out: pathlib.Path, viewport: str) -> None:
    page.goto(BASE_URL, wait_until="networkidle")
    page.wait_for_timeout(250)
    no_h_overflow(page, viewport)

    # page scrolls as one document: bottom of page (drawer bar) reachable
    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(250)
    bottom = page.evaluate(
        "() => { const d = document.querySelector('.drawer'); const r = d.getBoundingClientRect(); return {bottom: r.bottom, vh: innerHeight}; }"
    )
    check(f"{viewport} page-scroll-bottom", bottom["bottom"] <= bottom["vh"] + 2, f"drawer bottom={bottom['bottom']:.0f} vh={bottom['vh']}")

    # sticky topbar must not cover the first control scrolled to top (scroll-padding)
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(150)
    page.locator("#presetSelect").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    cover = page.evaluate(
        """() => {
          const bar = document.querySelector('.topbar').getBoundingClientRect();
          const el = document.querySelector('#presetSelect').getBoundingClientRect();
          const c = document.elementFromPoint(el.left + el.width/2, el.top + el.height/2);
          const sel = document.querySelector('#presetSelect');
          return {barBottom: bar.bottom, elTop: el.top, covered: !(c === sel || sel.contains(c) || c?.closest('.contextbar'))};
        }"""
    )
    check(f"{viewport} sticky-not-covering", not cover["covered"] and cover["elTop"] >= cover["barBottom"] - 2,
          f"elTop={cover['elTop']:.0f} barBottom={cover['barBottom']:.0f} covered={cover['covered']}")

    # editor add-op reachable by page scroll (no fixed-height clipping in narrow mode)
    page.locator("[data-reach='add-op']").scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    vis = page.evaluate(
        """() => { const el = document.querySelector('[data-reach="add-op"]'); const r = el.getBoundingClientRect();
          return {top: r.top, bottom: r.bottom, vh: innerHeight}; }"""
    )
    check(f"{viewport} narrow-add-op-reachable", vis["bottom"] <= vis["vh"] + 2 and vis["top"] >= 0,
          f"top={vis['top']:.0f} bottom={vis['bottom']:.0f} vh={vis['vh']}")
    page.screenshot(path=str(out / f"{viewport}-addop.png"))
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_timeout(150)
    page.screenshot(path=str(out / f"{viewport}-top.png"))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8890/")
    ap.add_argument("--out", default="manual-editor-evidence")
    args = ap.parse_args()
    global BASE_URL
    BASE_URL = args.base_url
    out = pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        errors: list[str] = []

        for name, vp in [("1280x800", {"width": 1280, "height": 800}), ("1280x600", {"width": 1280, "height": 600})]:
            page = browser.new_page(viewport=vp)
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            desktop_checks(page, out, name)
            page.close()

        for name, vp in [("390x844", {"width": 390, "height": 844}), ("320x700", {"width": 320, "height": 700})]:
            page = browser.new_page(viewport=vp)
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            narrow_checks(page, out, name)
            page.close()

        browser.close()

    check("console-errors", not errors, f"errors={errors[:3]}")
    print(f"\n== {len(PASSES)} passed, {len(FAILURES)} failed; evidence in {out} ==")
    for f in FAILURES:
        print("FAILED:", f)
    return 1 if FAILURES else 0


BASE_URL = "http://127.0.0.1:8890/"

if __name__ == "__main__":
    sys.exit(main())
