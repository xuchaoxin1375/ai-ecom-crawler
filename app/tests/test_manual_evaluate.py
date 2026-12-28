from __future__ import annotations

import unittest

from ecom_crawler.executor.extract import HtmlPage
from ecom_crawler.manual.evaluate import evaluate_page, resolve_next_page
from ecom_crawler.manual.plan import compile_plan
from ecom_crawler.manual.schema import SCHEMA_VERSION

PAGE_URL = "https://shop.test/catalog/page-1?x=1"


def make_field(
    label: str,
    sources: list[dict],
    *,
    type: str = "text",
    required: bool = False,
    output: str | None = None,
    transforms: list[dict] | None = None,
) -> dict:
    field: dict = {
        "label": label,
        "type": type,
        "required": required,
        "sources": sources,
    }
    if output is not None:
        field["output"] = output
    if transforms is not None:
        field["transforms"] = transforms
    return field


def make_doc(
    fields: dict,
    *,
    selector: str | dict = "ul.products > li.product",
    key_fields: list[str] | None = None,
    advance: dict | None = None,
) -> dict:
    record: dict = {"mode": "rows", "selector": selector}
    if key_fields is not None:
        record["key_fields"] = key_fields
    return {
        "schema_version": SCHEMA_VERSION,
        "kind": "manual-experiment",
        "rule_id": "task-n-1234567890ab",
        "fetch": {"engine": "static"},
        "record": record,
        "fields": fields,
        "advance": advance or {"type": "none"},
        "output": {"format": "csv"},
    }


def compile_fields(fields: dict, **kwargs):
    return compile_plan(make_doc(fields, **kwargs))


class EvaluateRowIsolationTests(unittest.TestCase):
    def test_rows_are_evaluated_in_document_order_without_bleeding(self) -> None:
        html = """
        <html><body>
          <ul class="products">
            <li class="product"><span class="price">12,50 €</span>
              <a class="link" href="/p/1"> Alpha </a><span class="title">Alpha</span></li>
            <li class="product"><a class="link" href="/p/2">Beta</a>
              <span class="title">Beta</span></li>
            <li class="product"><span class="title">Gamma</span>
              <a class="link" href="/p/3">Gamma</a><span class="price">7,00 €</span></li>
          </ul>
        </body></html>
        """
        plan = compile_fields(
            {
                "name": make_field("名称", [{"type": "css_text", "selector": ".title"}]),
                "link": make_field(
                    "链接",
                    [{"type": "css_attr", "selector": "a.link", "attr": "href"}],
                    type="url",
                ),
                "price": make_field(
                    "现价",
                    [{"type": "css_text", "selector": ".price"}],
                    type="number",
                    transforms=[
                        {"op": "trim"},
                        {"op": "regex_replace", "pattern": "[^0-9,.-]", "replacement": ""},
                        {"op": "replace_literals", "values": {",": "."}},
                    ],
                ),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.columns, ("name", "link", "price"))
        self.assertEqual(result.matched, 3)
        self.assertEqual(result.row_count, 3)
        self.assertEqual([row.values["name"] for row in result.rows], ["Alpha", "Beta", "Gamma"])
        self.assertEqual(
            [row.values["link"] for row in result.rows],
            [
                "https://shop.test/p/1",
                "https://shop.test/p/2",
                "https://shop.test/p/3",
            ],
        )
        self.assertEqual(result.rows[0].values["price"], 12.5)
        self.assertIsNone(result.rows[1].values["price"])
        self.assertEqual(result.rows[1].cells["price"].status, "missing")
        self.assertEqual(result.rows[2].values["price"], 7.0)
        self.assertEqual(result.rows[2].cells["link"].value, "https://shop.test/p/3")
        self.assertEqual(result.duplicates, 0)
        self.assertFalse(result.truncated)
        self.assertEqual(result.blockers, ())
        self.assertEqual(result.warnings, ())

    def test_selector_excludes_non_matching_rows(self) -> None:
        html = """
        <ul class="products">
          <li class="product ad"><span class="title">Promo</span></li>
          <li class="product"><span class="title">Real</span></li>
        </ul>
        """
        plan = compile_fields(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".title"}])},
            selector="ul.products > li.product:not(.ad)",
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.matched, 1)
        self.assertEqual(result.rows[0].values["name"], "Real")

    def test_xpath_sources_are_relative_to_each_row(self) -> None:
        html = """
        <ul class="products">
          <li class="product"><span class="title">One</span></li>
          <li class="product"><span class="title">Two</span></li>
        </ul>
        """
        plan = compile_fields(
            {
                "name": make_field(
                    "名称", [{"type": "xpath_text", "xpath": ".//span[@class='title']"}]
                )
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual([row.values["name"] for row in result.rows], ["One", "Two"])

    def test_row_limit_reports_truncation(self) -> None:
        html = "<ul class='products'>" + "".join(
            f"<li class='product'><span class='title'>Item {i}</span></li>"
            for i in range(5)
        ) + "</ul>"
        plan = compile_fields(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".title"}])}
        )
        result = evaluate_page(plan, html, PAGE_URL, max_rows=2)
        self.assertEqual(result.matched, 5)
        self.assertEqual(result.row_count, 2)
        self.assertTrue(result.truncated)
        self.assertEqual([row.row_index for row in result.rows], [0, 1])
        with self.assertRaises(ValueError):
            evaluate_page(plan, html, PAGE_URL, max_rows=0)
        with self.assertRaises(ValueError):
            evaluate_page(plan, html, PAGE_URL, max_rows=True)


class EvaluateSourceTests(unittest.TestCase):
    def test_source_types_and_exclusions(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="t"> Name <b>One</b> </span>
          <div class="h">Hello <em>World</em><script>bad()</script></div>
          <a class="u" href="/item/1">link</a>
          <img class="img" src="/img/1.jpg" data-src="/lazy.jpg">
          <span class="x">Xpath Text</span>
          <div class="xh"><p>One</p><style>hidden()</style></div>
          <span data-id="A-1" class="code"></span>
        </li></ul>
        """
        plan = compile_fields(
            {
                "text": make_field("文本", [{"type": "css_text", "selector": ".t"}]),
                "html": make_field(
                    "HTML",
                    [
                        {
                            "type": "css_html",
                            "selector": ".h",
                            "exclude_selectors": ["script"],
                        }
                    ],
                ),
                "url": make_field(
                    "链接",
                    [{"type": "css_attr", "selector": "a.u", "attr": "href"}],
                    type="url",
                ),
                "image": make_field(
                    "图片",
                    [
                        {
                            "type": "css_attr",
                            "selector": "img.img",
                            "attr": "data-src",
                            "absolute": True,
                        }
                    ],
                    type="url",
                ),
                "xtext": make_field(
                    "XPath 文本", [{"type": "xpath_text", "xpath": ".//span[@class='x']"}]
                ),
                "xhtml": make_field(
                    "XPath HTML",
                    [
                        {
                            "type": "xpath_html",
                            "xpath": ".//div[@class='xh']",
                            "exclude_selectors": [{"xpath": ".//style"}],
                        }
                    ],
                ),
                "xattr": make_field(
                    "XPath 属性",
                    [
                        {
                            "type": "xpath_attr",
                            "xpath": ".//span[@data-id]",
                            "attr": "data-id",
                        }
                    ],
                ),
                "const": make_field("常量", [{"type": "constant", "value": "fixed"}]),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.matched, 1)
        values = result.rows[0].values
        self.assertEqual(values["text"], "Name One")
        self.assertIn("Hello", values["html"])
        self.assertIn("<em>World</em>", values["html"])
        self.assertNotIn("bad()", values["html"])
        self.assertEqual(values["url"], "https://shop.test/item/1")
        self.assertEqual(values["image"], "https://shop.test/lazy.jpg")
        self.assertEqual(values["xtext"], "Xpath Text")
        self.assertIn("<p>One</p>", values["xhtml"])
        self.assertNotIn("hidden()", values["xhtml"])
        self.assertEqual(values["xattr"], "A-1")
        self.assertEqual(values["const"], "fixed")
        self.assertEqual(result.warnings, ())

    def test_source_fallback_and_transform_rejection(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="missing-source"></span>
          <span class="empty">   </span>
          <span class="bad">REJECT</span>
          <span class="stop">STOP</span>
          <span class="good">Good</span>
        </li></ul>
        """
        plan = compile_fields(
            {
                "name": make_field(
                    "名称",
                    [
                        {"type": "css_text", "selector": ".nope"},
                        {"type": "css_text", "selector": ".empty"},
                        {"type": "css_text", "selector": ".good"},
                    ],
                ),
                "with_transform": make_field(
                    "回退",
                    [
                        {"type": "css_text", "selector": ".bad"},
                        {"type": "css_text", "selector": ".stop"},
                        {"type": "css_text", "selector": ".good"},
                    ],
                    transforms=[
                        {"op": "reject_if", "pattern": "^REJECT$"},
                        {"op": "strip_prefix", "value": "STOP"},
                    ],
                ),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        row = result.rows[0]
        name_cell = row.cells["name"]
        self.assertEqual(name_cell.value, "Good")
        self.assertEqual(name_cell.source_index, 2)
        self.assertEqual(row.values["with_transform"], "Good")
        self.assertEqual(row.cells["with_transform"].source_index, 2)
        codes = [issue.code for issue in result.issues]
        self.assertEqual(codes.count("TRANSFORM_REJECTED"), 2)
        self.assertEqual(result.warnings[0].field, "with_transform")
        self.assertEqual(result.warnings[0].source_index, 0)
        self.assertEqual(result.warnings[0].raw_value, "REJECT")
        self.assertEqual(result.warnings[1].source_index, 1)
        self.assertIn("TRANSFORM_REJECTED", row.cells["with_transform"].issue_codes)

    def test_transform_result_is_applied_to_selected_source(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="price">89,00 €</span>
        </li></ul>
        """
        plan = compile_fields(
            {
                "price": make_field(
                    "现价",
                    [{"type": "css_text", "selector": ".price"}],
                    type="number",
                    transforms=[
                        {"op": "trim"},
                        {"op": "regex_replace", "pattern": "[^0-9,.-]", "replacement": ""},
                        {"op": "replace_literals", "values": {",": "."}},
                    ],
                )
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.rows[0].values["price"], 89.0)
        self.assertEqual(result.rows[0].cells["price"].raw_value, "89.00")
        self.assertEqual(result.rows[0].cells["price"].status, "ok")

    def test_multi_match_uses_first_in_document_order_and_warns(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="multi">First</span><span class="multi">Second</span>
          <p class="x">XPath First</p><p class="x">XPath Second</p>
        </li></ul>
        """
        plan = compile_fields(
            {
                "css": make_field("CSS", [{"type": "css_text", "selector": ".multi"}]),
                "xpath": make_field("XPath", [{"type": "xpath_text", "xpath": ".//p[@class='x']"}]),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        row = result.rows[0]
        self.assertEqual(row.values["css"], "First")
        self.assertEqual(row.cells["css"].matches, 2)
        self.assertEqual(row.values["xpath"], "XPath First")
        self.assertEqual(row.cells["xpath"].matches, 2)
        multi = [issue for issue in result.issues if issue.code == "MULTI_MATCH"]
        self.assertEqual([issue.field for issue in multi], ["css", "xpath"])
        self.assertEqual([issue.matches for issue in multi], [2, 2])
        self.assertIn("MULTI_MATCH", row.cells["css"].issue_codes)


class EvaluateTypeTests(unittest.TestCase):
    def test_number_date_url_types_and_mismatches(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="int">42</span>
          <span class="dec">-12.50</span>
          <span class="comma">1,234</span>
          <span class="currency">12 €</span>
          <span class="date">2026-12-29</span>
          <span class="dt">2026-12-29T10:15:30Z</span>
          <span class="offset">2026-12-29T10:15:30+01:00</span>
          <span class="bad-date">29/12/2026</span>
          <span class="bad-calendar">2026-02-30</span>
          <span class="rel">item/2</span>
          <span class="proto">//cdn.shop.test/a.png</span>
          <span class="mail">mailto:a@shop.test</span>
          <span class="js">javascript:alert(1)</span>
        </li></ul>
        """
        fields = {
            "int_value": make_field(
                "整数", [{"type": "css_text", "selector": ".int"}], type="number"
            ),
            "dec_value": make_field(
                "小数", [{"type": "css_text", "selector": ".dec"}], type="number"
            ),
            "comma_value": make_field(
                "逗号", [{"type": "css_text", "selector": ".comma"}], type="number"
            ),
            "currency_value": make_field(
                "货币", [{"type": "css_text", "selector": ".currency"}], type="number"
            ),
            "date_value": make_field(
                "日期", [{"type": "css_text", "selector": ".date"}], type="date"
            ),
            "dt_value": make_field(
                "日期时间", [{"type": "css_text", "selector": ".dt"}], type="date"
            ),
            "offset_value": make_field(
                "带时区", [{"type": "css_text", "selector": ".offset"}], type="date"
            ),
            "bad_date": make_field(
                "坏日期", [{"type": "css_text", "selector": ".bad-date"}], type="date"
            ),
            "bad_calendar": make_field(
                "非法日期", [{"type": "css_text", "selector": ".bad-calendar"}], type="date"
            ),
            "rel_url": make_field(
                "相对链接", [{"type": "css_text", "selector": ".rel"}], type="url"
            ),
            "proto_url": make_field(
                "协议链接", [{"type": "css_text", "selector": ".proto"}], type="url"
            ),
            "mail_url": make_field(
                "邮件", [{"type": "css_text", "selector": ".mail"}], type="url"
            ),
            "js_url": make_field(
                "脚本", [{"type": "css_text", "selector": ".js"}], type="url"
            ),
        }
        result = evaluate_page(compile_fields(fields), html, PAGE_URL)
        values = result.rows[0].values
        self.assertEqual(values["int_value"], 42)
        self.assertIsInstance(values["int_value"], int)
        self.assertEqual(values["dec_value"], -12.5)
        self.assertIsInstance(values["dec_value"], float)
        self.assertIsNone(values["comma_value"])
        self.assertIsNone(values["currency_value"])
        self.assertEqual(values["date_value"], "2026-12-29")
        self.assertEqual(values["dt_value"], "2026-12-29T10:15:30Z")
        self.assertEqual(values["offset_value"], "2026-12-29T10:15:30+01:00")
        self.assertIsNone(values["bad_date"])
        self.assertIsNone(values["bad_calendar"])
        self.assertEqual(values["rel_url"], "https://shop.test/catalog/item/2")
        self.assertEqual(values["proto_url"], "https://cdn.shop.test/a.png")
        self.assertIsNone(values["mail_url"])
        self.assertIsNone(values["js_url"])
        mismatches = [issue for issue in result.issues if issue.code == "TYPE_MISMATCH"]
        mismatch_fields = {issue.field for issue in mismatches}
        self.assertEqual(
            mismatch_fields,
            {
                "comma_value",
                "currency_value",
                "bad_date",
                "bad_calendar",
                "mail_url",
                "js_url",
            },
        )
        comma_issue = next(issue for issue in mismatches if issue.field == "comma_value")
        self.assertEqual(comma_issue.row_index, 0)
        self.assertEqual(comma_issue.raw_value, "1,234")
        self.assertEqual(comma_issue.severity, "warning")
        self.assertEqual(result.rows[0].cells["comma_value"].status, "type_mismatch")
        self.assertEqual(result.rows[0].cells["comma_value"].raw_value, "1,234")
        self.assertEqual(result.rows[0].cells["comma_value"].source_index, 0)

    def test_type_mismatch_does_not_fall_back_to_next_source(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="first">not-a-number</span>
          <span class="second">42</span>
        </li></ul>
        """
        html = html.replace(
            '<ul class="products"><li class="product">',
            '<ul class="products"><li class="product"><span class="id">row-1</span>',
        )
        plan = compile_fields(
            {
                "id": make_field("编号", [{"type": "css_text", "selector": ".id"}]),
                "price": make_field(
                    "现价",
                    [
                        {"type": "css_text", "selector": ".first"},
                        {"type": "css_text", "selector": ".second"},
                    ],
                    type="number",
                ),
            },
            key_fields=["id"],
        )
        result = evaluate_page(plan, html, PAGE_URL)
        row = result.rows[0]
        self.assertIsNone(row.values["price"])
        self.assertEqual(row.cells["price"].status, "type_mismatch")
        self.assertEqual(row.cells["price"].source_index, 0)
        self.assertEqual(row.cells["price"].raw_value, "not-a-number")
        self.assertEqual(len(result.rows), 1)
        self.assertEqual([issue.code for issue in result.issues], ["TYPE_MISMATCH"])

    def test_output_columns_follow_field_order(self) -> None:
        html = """
        <ul class="products"><li class="product">
          <span class="name">Widget</span><span class="price">9.50</span>
        </li></ul>
        """
        plan = compile_fields(
            {
                "price": make_field(
                    "现价",
                    [{"type": "css_text", "selector": ".price"}],
                    type="number",
                    output="现价",
                ),
                "name": make_field(
                    "名称", [{"type": "css_text", "selector": ".name"}], output="名称"
                ),
                "note": make_field(
                    "备注", [{"type": "constant", "value": "new"}], output="备注列"
                ),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.columns, ("现价", "名称", "备注列"))
        self.assertEqual(result.field_keys, ("price", "name", "note"))
        self.assertEqual(list(result.rows[0].values), ["price", "name", "note"])

    def test_accepts_parsed_html_page_and_requires_url_for_raw_html(self) -> None:
        html = "<ul class='products'><li class='product'><span class='t'>Ok</span></li></ul>"
        plan = compile_fields(
            {"t": make_field("文本", [{"type": "css_text", "selector": ".t"}])}
        )
        result = evaluate_page(plan, HtmlPage(html, PAGE_URL))
        self.assertEqual(result.rows[0].values["t"], "Ok")
        with self.assertRaises(ValueError):
            evaluate_page(plan, html)


class EvaluateRequiredAndKeyTests(unittest.TestCase):
    def test_zero_rows_is_a_blocker(self) -> None:
        plan = compile_fields(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".title"}])}
        )
        result = evaluate_page(plan, "<ul class='products'></ul>", PAGE_URL)
        self.assertEqual(result.matched, 0)
        self.assertEqual(result.rows, ())
        self.assertEqual([issue.code for issue in result.blockers], ["NO_ROWS"])
        self.assertEqual(result.blockers[0].path, "record.selector")
        self.assertEqual(result.warnings, ())

    def test_required_field_all_missing_blocks_and_partial_warns(self) -> None:
        html_all_missing = """
        <ul class="products">
          <li class="product"><span class="name">A</span></li>
          <li class="product"><span class="name">B</span></li>
        </ul>
        """
        fields = {
            "name": make_field("名称", [{"type": "css_text", "selector": ".name"}]),
            "price": make_field(
                "现价",
                [{"type": "css_text", "selector": ".price"}],
                type="number",
                required=True,
            ),
        }
        plan = compile_fields(fields)
        result = evaluate_page(plan, html_all_missing, PAGE_URL)
        self.assertEqual(result.row_count, 2)
        blockers = [issue for issue in result.blockers if issue.field == "price"]
        self.assertEqual(len(blockers), 1)
        self.assertEqual(blockers[0].code, "REQUIRED_FIELD_MISSING")
        self.assertEqual(blockers[0].path, "fields.price")
        self.assertTrue(blockers[0].details["all_missing"])
        self.assertEqual(blockers[0].details["missing"], 2)
        self.assertEqual(blockers[0].details["rows"], 2)

        html_partial = """
        <ul class="products">
          <li class="product"><span class="name">A</span><span class="price">1.00</span></li>
          <li class="product"><span class="name">B</span></li>
        </ul>
        """
        result = evaluate_page(plan, html_partial, PAGE_URL)
        warnings = [issue for issue in result.warnings if issue.field == "price"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0].code, "REQUIRED_FIELD_MISSING")
        self.assertEqual(warnings[0].severity, "warning")
        self.assertEqual(warnings[0].details["missing"], 1)
        self.assertEqual(result.blockers, ())

    def test_optional_missing_field_has_no_required_issue(self) -> None:
        html = "<ul class='products'><li class='product'><span class='name'>A</span></li></ul>"
        plan = compile_fields(
            {
                "name": make_field("名称", [{"type": "css_text", "selector": ".name"}]),
                "price": make_field(
                    "现价",
                    [{"type": "css_text", "selector": ".price"}],
                    type="number",
                ),
            },
            key_fields=["name"],
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.issues, ())

    def test_dedupe_by_exact_key_and_outputs_with_conflicts(self) -> None:
        html = """
        <ul class="products">
          <li class="product"><span class="name">A</span><a class="link" href="/p/1"></a></li>
          <li class="product"><span class="name">A</span><a class="link" href="/p/1"></a></li>
          <li class="product"><span class="name">B</span><a class="link" href="/p/1"></a></li>
          <li class="product"><span class="name">C</span><a class="link" href="/p/2"></a></li>
          <li class="product"><span class="name">C</span><a class="link" href="/p/2"></a></li>
        </ul>
        """
        plan = compile_fields(
            {
                "name": make_field("名称", [{"type": "css_text", "selector": ".name"}]),
                "link": make_field(
                    "链接",
                    [{"type": "css_attr", "selector": "a.link", "attr": "href"}],
                    type="url",
                ),
            }
        )
        self.assertEqual(plan.key_fields, ("link",))
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.matched, 5)
        self.assertEqual(result.duplicates, 2)
        self.assertEqual(result.row_count, 3)
        self.assertEqual([row.row_index for row in result.rows], [0, 2, 3])
        self.assertEqual([row.values["name"] for row in result.rows], ["A", "B", "C"])
        self.assertIn("KEY_CONFLICT", result.rows[0].issue_codes)
        self.assertIn("KEY_CONFLICT", result.rows[1].issue_codes)
        self.assertEqual(result.rows[2].issue_codes, ())
        conflicts = [issue for issue in result.warnings if issue.code == "KEY_CONFLICT"]
        self.assertEqual({issue.row_index for issue in conflicts}, {0, 2})
        self.assertTrue(all(issue.severity == "warning" for issue in conflicts))

    def test_missing_key_warns_and_rows_are_not_merged(self) -> None:
        html = """
        <ul class="products">
          <li class="product"><span class="name">Same</span></li>
          <li class="product"><span class="name">Same</span></li>
        </ul>
        """
        plan = compile_fields(
            {
                "name": make_field("名称", [{"type": "css_text", "selector": ".name"}]),
                "link": make_field(
                    "链接",
                    [{"type": "css_text", "selector": ".link"}],
                    type="url",
                ),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertEqual(result.row_count, 2)
        self.assertEqual(result.duplicates, 0)
        self.assertFalse(result.rows[0].key_complete)
        self.assertIn("KEY_MISSING", result.rows[0].issue_codes)
        missing = [issue for issue in result.warnings if issue.code == "KEY_MISSING"]
        self.assertEqual([issue.row_index for issue in missing], [0, 1])
        self.assertEqual(missing[0].details["missing"], ["link"])

    def test_explicit_key_fields_and_all_fields_default(self) -> None:
        html = """
        <ul class="products">
          <li class="product"><span class="name">Same</span><span class="code">1</span></li>
          <li class="product"><span class="name">Same</span><span class="code">2</span></li>
        </ul>
        """
        fields = {
            "name": make_field("名称", [{"type": "css_text", "selector": ".name"}]),
            "code": make_field("编码", [{"type": "css_text", "selector": ".code"}]),
        }
        explicit = compile_fields(fields, key_fields=["name"])
        result = evaluate_page(explicit, html, PAGE_URL)
        self.assertEqual(result.key_fields, ("name",))
        self.assertEqual(result.row_count, 2)
        self.assertEqual(result.duplicates, 0)
        self.assertEqual(
            [issue.code for issue in result.warnings].count("KEY_CONFLICT"), 2
        )

        identical = """
        <ul class="products">
          <li class="product"><span class="name">Same</span><span class="code">1</span></li>
          <li class="product"><span class="name">Same</span><span class="code">1</span></li>
        </ul>
        """
        result = evaluate_page(explicit, identical, PAGE_URL)
        self.assertEqual(result.row_count, 1)
        self.assertEqual(result.duplicates, 1)

        all_fields = compile_fields(fields)
        self.assertEqual(all_fields.key_fields, ("name", "code"))
        result = evaluate_page(all_fields, html, PAGE_URL)
        self.assertEqual(result.row_count, 2)
        self.assertEqual(result.duplicates, 0)
        self.assertEqual(result.warnings, ())
        result = evaluate_page(all_fields, identical, PAGE_URL)
        self.assertEqual(result.row_count, 1)
        self.assertEqual(result.duplicates, 1)

    def test_key_type_mismatch_becomes_missing_key(self) -> None:
        html = """
        <ul class="products">
          <li class="product"><span class="name">A</span><span class="link">mailto:x@y.test</span></li>
        </ul>
        """
        plan = compile_fields(
            {
                "name": make_field("名称", [{"type": "css_text", "selector": ".name"}]),
                "link": make_field(
                    "链接", [{"type": "css_text", "selector": ".link"}], type="url"
                ),
            }
        )
        result = evaluate_page(plan, html, PAGE_URL)
        self.assertIn("KEY_MISSING", result.rows[0].issue_codes)
        self.assertIn("TYPE_MISMATCH", result.rows[0].issue_codes)
        self.assertEqual(
            [issue.code for issue in result.warnings],
            ["TYPE_MISMATCH", "KEY_MISSING"],
        )


class EvaluateNextPageTests(unittest.TestCase):
    def test_page_param_preserves_other_parameters(self) -> None:
        doc = make_doc(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".name"}])},
            advance={"type": "page_param", "param": "page", "start": 1},
        )
        plan = compile_plan(doc)
        page = HtmlPage("<html></html>", "https://shop.test/list?sort=asc&page=1")
        step = resolve_next_page(plan, page)
        self.assertEqual(step.reason, "page_param")
        self.assertEqual(step.url, "https://shop.test/list?sort=asc&page=2")
        step = resolve_next_page(plan, page, current_page_number=5)
        self.assertEqual(step.url, "https://shop.test/list?sort=asc&page=6")

    def test_page_param_uses_start_for_first_page(self) -> None:
        doc = make_doc(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".name"}])},
            advance={"type": "page_param", "param": "p", "start": 0},
        )
        plan = compile_plan(doc)
        page = HtmlPage("<html></html>", "https://shop.test/list")
        self.assertEqual(resolve_next_page(plan, page).url, "https://shop.test/list?p=1")

    def test_next_link_selector_and_rel(self) -> None:
        doc = make_doc(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".name"}])},
            advance={"type": "next_link", "selector": "a.next"},
        )
        plan = compile_plan(doc)
        page = HtmlPage(
            "<a class='next' href='/list?page=2'>Next</a>",
            "https://shop.test/list?page=1",
        )
        step = resolve_next_page(plan, page)
        self.assertEqual(step.reason, "next_link")
        self.assertEqual(step.url, "https://shop.test/list?page=2")

        doc["advance"] = {"type": "next_link", "rel": "next"}
        plan = compile_plan(doc)
        page = HtmlPage(
            "<link rel='next' href='/list?page=3'>",
            "https://shop.test/list?page=2",
        )
        step = resolve_next_page(plan, page)
        self.assertEqual(step.url, "https://shop.test/list?page=3")

    def test_next_link_missing_empty_and_invalid(self) -> None:
        doc = make_doc(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".name"}])},
            advance={"type": "next_link", "selector": "a.next"},
        )
        plan = compile_plan(doc)
        page = HtmlPage("<html></html>", "https://shop.test/list")
        step = resolve_next_page(plan, page)
        self.assertIsNone(step.url)
        self.assertEqual(step.reason, "no_next_link")
        page = HtmlPage("<a class='next' href='  '></a>", "https://shop.test/list")
        self.assertIsNone(resolve_next_page(plan, page).url)
        page = HtmlPage(
            "<a class='next' href='javascript:alert(1)'></a>",
            "https://shop.test/list",
        )
        step = resolve_next_page(plan, page)
        self.assertIsNone(step.url)
        self.assertEqual(step.reason, "invalid_next_link")

    def test_advance_none_returns_no_next_page(self) -> None:
        plan = compile_fields(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".name"}])}
        )
        page = HtmlPage("<html></html>", "https://shop.test/list")
        step = resolve_next_page(plan, page)
        self.assertIsNone(step.url)
        self.assertEqual(step.reason, "advance_none")


class EvaluateIncompletePlanTests(unittest.TestCase):
    def test_missing_selector_and_fields_return_blockers(self) -> None:
        doc = make_doc(
            {"name": make_field("名称", [{"type": "css_text", "selector": ".name"}])}
        )
        del doc["record"]["selector"]
        plan = compile_plan(doc)
        result = evaluate_page(plan, "<html></html>", PAGE_URL)
        self.assertEqual(result.matched, 0)
        self.assertEqual([issue.path for issue in result.blockers], ["record.selector"])

        doc = make_doc({})
        plan = compile_plan(doc)
        result = evaluate_page(plan, "<ul class='products'><li class='product'></li></ul>", PAGE_URL)
        self.assertEqual(result.columns, ())
        self.assertEqual(len(result.rows), 1)
        self.assertEqual([issue.path for issue in result.blockers], ["fields"])

    def test_result_carries_document_digest_and_compiler_version(self) -> None:
        plan = compile_fields(
            {
                "name": make_field(
                    "名称", [{"type": "css_text", "selector": ".name"}]
                )
            }
        )
        result = evaluate_page(
            plan,
            "<ul class='products'><li class='product'><span class='name'>A</span></li></ul>",
            PAGE_URL,
        )
        self.assertEqual(result.rule_id, "task-n-1234567890ab")
        self.assertEqual(result.document_sha256, plan.document_sha256)
        self.assertEqual(result.compiler_version, plan.compiler_version)
        self.assertEqual(len(result.document_sha256), 64)


if __name__ == "__main__":
    unittest.main()
