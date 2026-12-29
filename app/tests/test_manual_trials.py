from __future__ import annotations

import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from ecom_crawler.manual.plan import compile_plan
from ecom_crawler.manual.sampling import SampleError
from ecom_crawler.manual.schema import (
    ManualSchemaError,
    load_document,
)
from ecom_crawler.manual.schema import (
    empty_document as legacy_empty_document,
)
from ecom_crawler.manual.trials import (
    MAX_TRIAL_PAGES,
    MAX_TRIAL_ROWS,
    MAX_TRIAL_SECONDS,
    ManualRulePackageError,
    manual_rule_schema_version,
    run_trial,
    validate_manual_rule_package,
)
from ecom_crawler.runtime.models import (
    FetchResult,
    RuleVersion,
    WorkbenchNode,
    WorkbenchTaskDef,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}

SAMPLE_HTML = b"""<!doctype html><html><head><title>Shop</title></head><body>
<ul class="products">
  <li class="card"><h2 class="title">Alpha</h2><a href="/p/alpha">Voir</a><span class="price">10.00</span></li>
  <li class="card"><h2 class="title">Beta</h2><a href="/p/beta">Voir</a><span class="price">20.00</span></li>
  <li class="card"><h2 class="title">Gamma</h2><a href="/p/gamma">Voir</a></li>
</ul>
<a class="next" href="/catalog?page=2">Suivant</a>
</body></html>"""


def page_html(rows: list[tuple[str, str, str]], *, next_href: str | None = None) -> bytes:
    cards = "".join(
        f'<li class="card"><h2 class="title">{title}</h2>'
        f'<a href="/p/{slug}">Voir</a><span class="price">{price}</span></li>'
        for title, slug, price in rows
    )
    link = (
        f'<a class="next" href="{next_href}">Suivant</a>' if next_href else ""
    )
    return (
        f'<!doctype html><html><body><ul class="products">{cards}</ul>{link}</body></html>'
    ).encode()


def trial_document(
    rule_id: str,
    *,
    advance: dict | None = None,
    price_required: bool = False,
    title_label: str = "标题",
    engine: str = "static",
) -> dict:
    return {
        "schema_version": "manual-v1",
        "kind": "manual-experiment",
        "rule_id": rule_id,
        "fetch": {"engine": engine},
        "record": {
            "mode": "rows",
            "selector": "ul.products > li.card",
            "key_fields": ["title"],
        },
        "fields": {
            "title": {
                "label": title_label,
                "type": "text",
                "required": True,
                "output": "title",
                "sources": [{"type": "css_text", "selector": "h2.title"}],
                "transforms": [{"op": "trim"}],
            },
            "source_url": {
                "label": "来源链接",
                "type": "url",
                "required": True,
                "output": "source_url",
                "sources": [{"type": "css_attr", "selector": "a", "attr": "href"}],
            },
            "price": {
                "label": "价格",
                "type": "number",
                "required": price_required,
                "output": "price",
                "sources": [{"type": "css_text", "selector": "span.price"}],
            },
        },
        "advance": advance or {"type": "none"},
        "output": {"format": "csv"},
    }


class TrialUnitTests(unittest.TestCase):
    def _plan(self, **kwargs):
        return compile_plan(trial_document("task-n1", **kwargs))

    def test_page_trial_returns_rows_cells_issues_and_checks(self) -> None:
        plan = self._plan(price_required=True)
        summary = run_trial(
            plan,
            initial_html=SAMPLE_HTML,
            initial_url="https://shop.example/catalog",
        )
        self.assertEqual(summary["columns"], ["title", "source_url", "price"])
        self.assertEqual(summary["matched"], 3)
        self.assertEqual(summary["row_count"], 3)
        self.assertEqual(len(summary["rows"]), 3)
        self.assertEqual(summary["rows"][0]["values"]["title"], "Alpha")
        self.assertEqual(summary["rows"][0]["values"]["price"], 10)
        self.assertEqual(summary["rows"][0]["cells"]["title"]["status"], "ok")
        self.assertEqual(summary["rows"][2]["cells"]["price"]["status"], "missing")
        self.assertEqual(summary["rows"][0]["page_index"], 1)
        self.assertEqual(summary["rows"][0]["page_url"], "https://shop.example/catalog")
        codes = {issue["code"] for issue in summary["warnings"]}
        self.assertIn("REQUIRED_FIELD_MISSING", codes)
        self.assertEqual(summary["blockers"], [])
        self.assertTrue(summary["passed"])
        self.assertTrue(summary["checks"]["passed"])
        advance = summary["advance"]
        self.assertEqual(advance["type"], "none")
        self.assertTrue(advance["verified"])
        self.assertTrue(advance["natural_end"])
        self.assertEqual(advance["stop_reason"], "advance_none")
        self.assertEqual(advance["pages_scanned"], 1)

    def test_zero_rows_and_required_all_missing_are_blockers(self) -> None:
        plan = self._plan()
        empty = run_trial(
            plan,
            initial_html=b"<html><body><ul class='products'></ul></body></html>",
            initial_url="https://shop.example/catalog",
        )
        self.assertEqual(empty["row_count"], 0)
        self.assertFalse(empty["passed"])
        self.assertIn("NO_ROWS", {i["code"] for i in empty["blockers"]})

        required_missing_plan = compile_plan(
            trial_document("task-n1", price_required=True)
        )
        html = page_html([("Alpha", "alpha", "")])
        missing = run_trial(
            required_missing_plan,
            initial_html=html,
            initial_url="https://shop.example/catalog",
        )
        self.assertFalse(missing["passed"])
        blockers = [i for i in missing["blockers"] if i["code"] == "REQUIRED_FIELD_MISSING"]
        self.assertEqual(len(blockers), 1)
        self.assertEqual(blockers[0]["details"]["all_missing"], True)

    def test_next_link_paging_natural_end_and_transitions(self) -> None:
        plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        page1 = page_html(
            [("Alpha", "alpha", "10"), ("Beta", "beta", "20")],
            next_href="/catalog?page=2",
        )
        page2 = page_html([("Gamma", "gamma", "30"), ("Delta", "delta", "40")])
        calls: list[str] = []

        def fetch(url: str, timeout: float) -> FetchResult:
            calls.append(url)
            self.assertLessEqual(timeout, MAX_TRIAL_SECONDS)
            return FetchResult(
                status=200,
                url="https://shop.example/catalog?page=2",
                body=page2,
                meta={"content_type": "text/html"},
            )

        summary = run_trial(
            plan,
            initial_html=page1,
            initial_url="https://shop.example/catalog",
            fetch_page=fetch,
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertEqual(calls, ["https://shop.example/catalog?page=2"])
        self.assertEqual(summary["row_count"], 4)
        self.assertEqual([row["values"]["title"] for row in summary["rows"]], [
            "Alpha", "Beta", "Gamma", "Delta",
        ])
        self.assertEqual(summary["pages"][1]["added"], 2)
        self.assertEqual(summary["pages"][1]["duplicates"], 0)
        self.assertEqual(
            summary["pages"][0]["next_url"],
            "https://shop.example/catalog?page=2",
        )
        self.assertEqual(summary["pages"][0]["next_reason"], "next_link")
        self.assertIsNone(summary["pages"][1]["next_url"])
        self.assertEqual(summary["pages"][1]["next_reason"], "no_next_link")
        self.assertEqual(summary["advance"]["transitions"], [
            {
                "from_page_index": 1,
                "from_url": "https://shop.example/catalog",
                "to_page_index": 2,
                "to_url": "https://shop.example/catalog?page=2",
                "added": 2,
                "duplicates": 0,
                "conflicts": 0,
            }
        ])
        self.assertTrue(summary["advance"]["verified"])
        self.assertTrue(summary["advance"]["natural_end"])
        self.assertFalse(summary["advance"]["limited"])
        self.assertEqual(summary["advance"]["stop_reason"], "no_next_link")
        self.assertTrue(summary["passed"])

    def test_next_link_without_next_is_single_page_warning_and_invalid_link(self) -> None:
        plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        no_next = run_trial(
            plan,
            initial_html=page_html([("Alpha", "alpha", "10")]),
            initial_url="https://shop.example/catalog",
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertTrue(no_next["passed"])
        self.assertTrue(no_next["advance"]["natural_end"])
        self.assertEqual(no_next["advance"]["stop_reason"], "no_next_link")
        self.assertIn(
            "SINGLE_PAGE_RESULT",
            {i["code"] for i in no_next["warnings"]},
        )

        invalid_html = b"""<html><body><ul class="products">
        <li class="card"><h2 class="title">Alpha</h2><a href="/p/alpha">V</a>
        <span class="price">1</span></li></ul>
        <a class="next" href="javascript:void(0)">Next</a></body></html>"""
        invalid = run_trial(
            plan,
            initial_html=invalid_html,
            initial_url="https://shop.example/catalog",
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertTrue(invalid["passed"])
        self.assertTrue(invalid["advance"]["natural_end"])
        self.assertEqual(invalid["advance"]["stop_reason"], "invalid_next_link")
        self.assertIn("NEXT_LINK_INVALID", {i["code"] for i in invalid["warnings"]})

    def test_page_trial_without_verify_advance_blocks_publish(self) -> None:
        plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        summary = run_trial(
            plan,
            initial_html=SAMPLE_HTML,
            initial_url="https://shop.example/catalog",
            verify_advance=False,
        )
        self.assertFalse(summary["passed"])
        self.assertFalse(summary["advance"]["verified"])
        self.assertEqual(summary["advance"]["stop_reason"], "not_requested")
        self.assertIn(
            "ADVANCE_NOT_VERIFIED",
            {i["code"] for i in summary["blockers"]},
        )

    def test_page_param_no_new_rows_and_url_loop_and_empty_page(self) -> None:
        plan = self._plan(advance={"type": "page_param", "param": "page", "start": 1})
        html = page_html(
            [("Alpha", "alpha", "10"), ("Beta", "beta", "20")],
            next_href=None,
        )
        calls: list[str] = []

        def same_page(url: str, timeout: float) -> FetchResult:
            calls.append(url)
            return FetchResult(
                status=200, url=url, body=html, meta={"content_type": "text/html"}
            )

        duplicate = run_trial(
            plan,
            initial_html=html,
            initial_url="https://shop.example/catalog?filter=x",
            fetch_page=same_page,
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertEqual(calls, ["https://shop.example/catalog?filter=x&page=2"])
        self.assertTrue(duplicate["passed"])
        self.assertTrue(duplicate["advance"]["natural_end"])
        self.assertEqual(duplicate["advance"]["stop_reason"], "no_new_rows")
        self.assertEqual(duplicate["duplicates"], 2)
        self.assertEqual(duplicate["pages"][1]["duplicates"], 2)
        self.assertEqual(duplicate["row_count"], 2)

        empty_page = run_trial(
            plan,
            initial_html=html,
            initial_url="https://shop.example/catalog",
            fetch_page=lambda url, timeout: FetchResult(
                status=200,
                url=url,
                body=b"<html><body><ul class='products'></ul></body></html>",
                meta={"content_type": "text/html"},
            ),
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertTrue(empty_page["passed"])
        self.assertTrue(empty_page["advance"]["natural_end"])
        self.assertEqual(empty_page["advance"]["stop_reason"], "empty_page")
        self.assertIn("PAGE_EMPTY", {i["code"] for i in empty_page["warnings"]})

        loop_plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        loop_html = page_html(
            [("Alpha", "alpha", "10")], next_href="/catalog"
        )
        loop = run_trial(
            loop_plan,
            initial_html=loop_html,
            initial_url="https://shop.example/catalog",
            fetch_page=lambda url, timeout: self.fail("loop must stop before fetching"),
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertTrue(loop["passed"])
        self.assertTrue(loop["advance"]["natural_end"])
        self.assertEqual(loop["advance"]["stop_reason"], "url_loop")

    def test_paging_limits_page_row_and_time(self) -> None:
        plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        rows_by_page = {
            1: [("A1", "a1", "1")],
            2: [("B1", "b1", "2")],
            3: [("C1", "c1", "3")],
            4: [("D1", "d1", "4")],
        }
        page_urls = ["https://shop.example/catalog"]
        fetch_count = 0

        def fetch_chain(url: str, timeout: float) -> FetchResult:
            nonlocal fetch_count
            fetch_count += 1
            page_number = int(url.rsplit("=", 1)[-1])
            page_urls.append(url)
            body = page_html(
                rows_by_page[page_number],
                next_href=f"/catalog?page={page_number + 1}",
            )
            return FetchResult(
                status=200, url=url, body=body, meta={"content_type": "text/html"}
            )

        page_limited = run_trial(
            plan,
            initial_html=page_html(
                rows_by_page[1], next_href="/catalog?page=2"
            ),
            initial_url="https://shop.example/catalog",
            fetch_page=fetch_chain,
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertEqual(fetch_count, MAX_TRIAL_PAGES - 1)
        self.assertEqual(page_limited["advance"]["pages_scanned"], MAX_TRIAL_PAGES)
        self.assertTrue(page_limited["advance"]["limited"])
        self.assertFalse(page_limited["advance"]["natural_end"])
        self.assertTrue(page_limited["advance"]["verified"])
        self.assertEqual(page_limited["advance"]["stop_reason"], "page_limit")
        self.assertIn(
            "ADVANCE_SAMPLE_LIMIT",
            {i["code"] for i in page_limited["warnings"]},
        )
        self.assertTrue(page_limited["passed"])

        page1_rows = [(f"A{i}", f"a{i}", str(i)) for i in range(60)]
        page2_rows = [(f"B{i}", f"b{i}", str(i)) for i in range(60)]
        row_calls: list[str] = []

        def fetch_rows(url: str, timeout: float) -> FetchResult:
            row_calls.append(url)
            return FetchResult(
                status=200,
                url=url,
                body=page_html(page2_rows, next_href="/catalog?page=3"),
                meta={"content_type": "text/html"},
            )

        row_limited = run_trial(
            plan,
            initial_html=page_html(page1_rows, next_href="/catalog?page=2"),
            initial_url="https://shop.example/catalog",
            fetch_page=fetch_rows,
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertEqual(row_calls, ["https://shop.example/catalog?page=2"])
        self.assertEqual(row_limited["row_count"], MAX_TRIAL_ROWS)
        self.assertTrue(row_limited["rows_truncated"])
        self.assertTrue(row_limited["advance"]["limited"])
        self.assertEqual(row_limited["advance"]["stop_reason"], "row_limit")
        self.assertIn(
            "ADVANCE_SAMPLE_LIMIT",
            {i["code"] for i in row_limited["warnings"]},
        )

        ticks = iter([0.0, MAX_TRIAL_SECONDS + 0.1, MAX_TRIAL_SECONDS + 0.2, MAX_TRIAL_SECONDS + 0.3])
        time_limited = run_trial(
            plan,
            initial_html=page_html(
                [("Alpha", "alpha", "10")], next_href="/catalog?page=2"
            ),
            initial_url="https://shop.example/catalog",
            fetch_page=lambda url, timeout: self.fail("time limit must stop before fetch"),
            verify_advance=True,
            validate_next_url=lambda value: value,
            clock=lambda: next(ticks),
        )
        self.assertTrue(time_limited["advance"]["limited"])
        self.assertEqual(time_limited["advance"]["stop_reason"], "time_limit")
        self.assertEqual(time_limited["row_count"], 1)

    def test_out_of_scope_and_fetch_failures_keep_partial_rows(self) -> None:
        plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        html = page_html([("Alpha", "alpha", "10")], next_href="https://evil.example/next")

        def deny_scope(url: str) -> str:
            raise SampleError(
                "SAMPLE_SCOPE_DENIED",
                "范围外",
                status_code=422,
                details={"reason": "host_not_allowed"},
            )

        out_of_scope = run_trial(
            plan,
            initial_html=html,
            initial_url="https://shop.example/catalog",
            fetch_page=lambda url, timeout: self.fail("scope must stop before fetch"),
            verify_advance=True,
            validate_next_url=deny_scope,
        )
        self.assertEqual(out_of_scope["row_count"], 1)
        self.assertFalse(out_of_scope["passed"])
        self.assertFalse(out_of_scope["advance"]["verified"])
        blocker = next(
            issue for issue in out_of_scope["blockers"]
            if issue["code"] == "ADVANCE_FAILED"
        )
        self.assertEqual(blocker["details"]["stop_reason"], "out_of_scope")
        self.assertEqual(blocker["details"]["reason"], "host_not_allowed")

        cases = [
            (
                SampleError(
                    "SAMPLE_FETCH_FAILED",
                    "失败",
                    status_code=502,
                    details={"reason": "http_status", "http_status": 500},
                ),
                "fetch_failed",
                "http_status",
            ),
            (
                SampleError(
                    "SAMPLE_BLOCKED",
                    "挑战",
                    status_code=409,
                    details={"reason": "challenge", "http_status": 403},
                ),
                "blocked",
                "challenge",
            ),
        ]
        for exc, expected_stop, expected_reason in cases:
            with self.subTest(expected_stop=expected_stop):
                failed = run_trial(
                    plan,
                    initial_html=page_html(
                        [("Alpha", "alpha", "10")], next_href="/catalog?page=2"
                    ),
                    initial_url="https://shop.example/catalog",
                    fetch_page=lambda url, timeout, error=exc: (_ for _ in ()).throw(error),
                    verify_advance=True,
                    validate_next_url=lambda value: value,
                )
                self.assertEqual(failed["row_count"], 1)
                blocker = next(
                    issue for issue in failed["blockers"]
                    if issue["code"] == "ADVANCE_FAILED"
                )
                self.assertEqual(blocker["details"]["stop_reason"], expected_stop)
                self.assertEqual(blocker["details"]["reason"], expected_reason)

    def test_cross_page_duplicate_and_conflict_counts(self) -> None:
        plan = self._plan(advance={"type": "next_link", "selector": "a.next"})
        page1 = page_html(
            [("Alpha", "alpha", "10"), ("Beta", "beta", "20")],
            next_href="/catalog?page=2",
        )
        page2 = page_html(
            [("Alpha", "alpha", "99"), ("Beta", "beta", "20"), ("Gamma", "gamma", "30")]
        )
        summary = run_trial(
            plan,
            initial_html=page1,
            initial_url="https://shop.example/catalog",
            fetch_page=lambda url, timeout: FetchResult(
                status=200, url=url, body=page2, meta={"content_type": "text/html"}
            ),
            verify_advance=True,
            validate_next_url=lambda value: value,
        )
        self.assertEqual(summary["row_count"], 4)
        self.assertEqual(summary["duplicates"], 1)
        self.assertEqual(summary["conflicts"], 2)
        self.assertIn("KEY_CONFLICT", {
            issue["code"] for issue in summary["warnings"]
        })
        alpha_rows = [
            row for row in summary["rows"] if row["values"]["title"] == "Alpha"
        ]
        self.assertEqual(len(alpha_rows), 2)
        self.assertTrue(all("KEY_CONFLICT" in row["issue_codes"] for row in alpha_rows))

    def test_manual_rule_schema_and_package_validation(self) -> None:
        document = trial_document("task-n1")
        loaded = load_document(document)
        canonical = loaded.to_canonical_yaml()
        self.assertEqual(manual_rule_schema_version(canonical), "manual-v1")
        self.assertEqual(
            manual_rule_schema_version("schema_version: '1.8'\nrule_id: x\n"), "1.8"
        )
        self.assertIsNone(manual_rule_schema_version("not: [valid"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        self.assertEqual(loaded.sha256, digest)
        self.assertEqual(
            validate_manual_rule_package(
                canonical,
                expected_sha256=digest,
                expected_package_sha256=digest,
            ),
            digest,
        )
        with self.assertRaises(ManualRulePackageError):
            validate_manual_rule_package(canonical, expected_sha256="0" * 64)
        with self.assertRaises(ManualRulePackageError):
            validate_manual_rule_package("schema_version: manual-v1\nkind: bad\n", expected_sha256=digest)
        with self.assertRaises(ManualSchemaError):
            load_document({"schema_version": "manual-v1"}, for_publish=True)


class ManualTrialApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.rules_dir = self.root / "rules"
        self.store = TaskStore(self.db_path)
        self.node_id = "n-trial"
        self.store.create_workbench_task(
            WorkbenchNode(node_id=self.node_id, node_type="task", name="Trial Shop"),
            WorkbenchTaskDef(
                node_id=self.node_id,
                input_url="https://shop.example/catalog",
                domain="shop.example",
                site_key="shop.example",
                rule_id=f"task-{self.node_id}",
                rule_version="2026.12.20-2",
                rule_path="",
                country="FR",
                language="fr",
                market="FR",
                proxy=None,
                limits={"per_domain_rps": 2.5, "delay_ms": 120},
            ),
        )
        self.guard = mock.patch(
            "ecom_crawler.manual.sampling.validate_public_http_url",
            side_effect=lambda value, **kwargs: value,
        )
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.fetch_patch = mock.patch("ecom_crawler.manual.service.fetch_sample_page")
        self.fetch_mock = self.fetch_patch.start()
        self.addCleanup(self.fetch_patch.stop)
        self.fetch_mock.side_effect = self._fetch_default
        self.client = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(self.client.close)
        self._enable()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    @staticmethod
    def _fetch_default(url: str, **kwargs: object) -> FetchResult:
        return FetchResult(
            status=200,
            url=url,
            body=SAMPLE_HTML,
            meta={
                "content_type": "text/html",
                "engine": kwargs.get("engine", "static"),
                "headers": {"Set-Cookie": "secret-cookie"},
            },
        )

    def _enable(self) -> None:
        response = self.client.put(
            "/api/system/manual-settings", json={"manual_collector_enabled": True}
        )
        self.assertEqual(response.status_code, 200, response.text)

    def _draft(self) -> dict:
        response = self.client.post(f"/api/tasks/{self.node_id}/manual-drafts", json={})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _update_draft(
        self, draft_id: str, document: dict, revision: int = 1
    ) -> dict:
        response = self.client.put(
            f"/api/manual-drafts/{draft_id}",
            json={"document": document, "revision": revision},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _sample(
        self,
        draft_id: str,
        *,
        html: bytes = SAMPLE_HTML,
        engine: str | None = None,
    ) -> dict:
        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = FetchResult(
            status=200,
            url="https://shop.example/catalog",
            body=html,
            meta={"content_type": "text/html", "engine": engine or "static"},
        )
        payload = {"engine": engine} if engine is not None else {}
        response = self.client.post(
            f"/api/manual-drafts/{draft_id}/samples", json=payload
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["sample"]

    def _trial(
        self,
        draft_id: str,
        *,
        revision: int,
        sample_id: str,
        verify_advance: bool = False,
        expect_status: int = 201,
    ) -> dict:
        response = self.client.post(
            f"/api/manual-drafts/{draft_id}/trials",
            json={
                "revision": revision,
                "sample_id": sample_id,
                "verify_advance": verify_advance,
            },
        )
        self.assertEqual(response.status_code, expect_status, response.text)
        return response.json()

    def _publish_ready(
        self,
        *,
        document: dict | None = None,
        html: bytes = SAMPLE_HTML,
        verify_advance: bool = False,
        price_required: bool = False,
        advance: dict | None = None,
    ) -> tuple[dict, dict, dict, dict]:
        draft = self._draft()
        doc = document or trial_document(
            draft["rule_id"],
            advance=advance,
            price_required=price_required,
        )
        updated = self._update_draft(draft["draft_id"], doc, 1)
        sample = self._sample(draft["draft_id"], html=html)
        trial = self._trial(
            draft["draft_id"],
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=verify_advance,
        )
        return draft, updated, sample, trial

    def test_trial_persists_evidence_without_task_or_sample_html(self) -> None:
        draft = self._draft()
        document = trial_document(draft["rule_id"])
        updated = self._update_draft(draft["draft_id"], document)
        secret_html = SAMPLE_HTML.replace(
            b"</body>", b"<div data-secret='sample-secret-marker'>x</div></body>"
        )
        sample = self._sample(draft["draft_id"], html=secret_html)
        self.fetch_mock.reset_mock()
        trial = self._trial(
            draft["draft_id"],
            revision=updated["revision"],
            sample_id=sample["sample_id"],
        )
        self.fetch_mock.assert_not_called()
        self.assertTrue(trial["trial_id"].startswith("mt-"))
        self.assertEqual(trial["draft_id"], draft["draft_id"])
        self.assertEqual(trial["revision"], 2)
        self.assertEqual(trial["sample_id"], sample["sample_id"])
        self.assertEqual(trial["document_sha256"], load_document(document).sha256)
        self.assertEqual(trial["columns"], ["title", "source_url", "price"])
        self.assertEqual(trial["row_count"], 3)
        self.assertEqual(len(trial["rows"]), 3)
        self.assertTrue(trial["passed"])
        self.assertTrue(trial["advance"]["verified"])
        self.assertEqual(trial["advance"]["stop_reason"], "advance_none")
        self.assertIn("checks", trial)
        self.assertTrue(trial["checks"]["passed"])
        self.assertNotIn("sample-secret-marker", str(trial))
        self.assertEqual(self.store.list_tasks(), [])
        self.assertFalse(
            [path for path in self.out_root.rglob("*") if path.is_file()]
        )

        stored = self.store.get_manual_trial(trial["trial_id"])
        self.assertIsNotNone(stored)
        assert stored is not None
        self.assertEqual(stored["sample_sha256"], sample["sha256"])
        self.assertNotIn("sample-secret-marker", str(stored["summary"]))
        self.assertNotIn("<html", str(stored["summary"]).lower())
        listed = self.store.list_manual_trials(draft["draft_id"])
        self.assertEqual([item["trial_id"] for item in listed], [trial["trial_id"]])

    def test_get_draft_hydrates_latest_trial_and_reports_staleness(self) -> None:
        draft, updated, sample, trial = self._publish_ready()
        draft_id = draft["draft_id"]
        response = self.client.get(f"/api/manual-drafts/{draft_id}")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        latest = payload["latest_trial"]
        self.assertEqual(latest["trial_id"], trial["trial_id"])
        self.assertEqual(latest["revision"], updated["revision"])
        self.assertEqual(latest["sample_id"], sample["sample_id"])
        self.assertFalse(latest["stale"])
        self.assertEqual(latest["stale_reasons"], [])
        self.assertEqual(latest["row_count"], 3)

        changed = trial_document(draft["rule_id"], title_label="商品标题")
        updated_again = self._update_draft(
            draft_id, changed, revision=updated["revision"]
        )
        stale = self.client.get(f"/api/manual-drafts/{draft_id}").json()
        latest_stale = stale["latest_trial"]
        self.assertTrue(latest_stale["stale"])
        codes = {reason["code"] for reason in latest_stale["stale_reasons"]}
        self.assertIn("REVISION_CHANGED", codes)
        self.assertIn("DOCUMENT_CHANGED", codes)
        self.assertEqual(latest_stale["revision"], updated["revision"])
        self.assertGreater(updated_again["revision"], updated["revision"])

        blank = self._draft()
        blank_payload = self.client.get(
            f"/api/manual-drafts/{blank['draft_id']}"
        ).json()
        self.assertIsNone(blank_payload["latest_trial"])

    def test_trial_request_validation_and_access_gates(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        document = trial_document(draft["rule_id"])
        self._update_draft(draft_id, document)
        sample = self._sample(draft_id)

        stale_revision = self._trial(
            draft_id, revision=1, sample_id=sample["sample_id"], expect_status=409
        )
        self.assertEqual(stale_revision["error"]["code"], "TRIAL_STALE")
        self.assertEqual(stale_revision["error"]["details"]["current_revision"], 2)

        self.client.post(
            f"/api/manual-drafts/{draft_id}/samples", json={}
        )  # marks sample stale
        stale_sample = self._trial(
            draft_id, revision=2, sample_id=sample["sample_id"], expect_status=409
        )
        self.assertEqual(stale_sample["error"]["code"], "TRIAL_STALE")
        self.assertEqual(stale_sample["error"]["details"]["reason"], "sample_stale")

        fresh = self.client.post(
            f"/api/manual-drafts/{draft_id}/samples", json={}
        )
        self.assertEqual(fresh.status_code, 201, fresh.text)
        fresh_id = fresh.json()["sample"]["sample_id"]
        other = self._draft()
        wrong_draft = self._trial(
            other["draft_id"],
            revision=1,
            sample_id=fresh_id,
            expect_status=404,
        )
        self.assertEqual(wrong_draft["error"]["code"], "NOT_FOUND")
        missing = self._trial(
            draft_id, revision=2, sample_id="ms-missing", expect_status=404
        )
        self.assertEqual(missing["error"]["code"], "NOT_FOUND")

        sample_file = (
            self.root / "manual_samples" / draft_id / f"{fresh_id}.html"
        )
        self.assertTrue(sample_file.is_file())
        sample_file.unlink()
        expired = self._trial(
            draft_id, revision=2, sample_id=fresh_id, expect_status=410
        )
        self.assertEqual(expired["error"]["code"], "SAMPLE_EXPIRED")

        self.store.create_manual_draft(
            draft_id="md-legacy",
            node_id=self.node_id,
            rule_id="manual-legacy",
            base_version="2026.12.20-2",
            document=legacy_empty_document(preset="custom", rule_id="manual-legacy"),
        )
        legacy = self._trial(
            "md-legacy",
            revision=1,
            sample_id=fresh_id,
            expect_status=409,
        )
        self.assertEqual(legacy["error"]["code"], "LEGACY_DRAFT_READ_ONLY")

        read_only = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir, read_only=True),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(read_only.close)
        blocked = read_only.post(
            f"/api/manual-drafts/{draft_id}/trials",
            json={"revision": 2, "sample_id": fresh_id},
        )
        self.assertEqual(blocked.status_code, 403)
        self.assertEqual(blocked.json()["error"]["code"], "READ_ONLY")

        self.client.put(
            "/api/system/manual-settings", json={"manual_collector_enabled": False}
        )
        disabled = self._trial(
            draft_id, revision=2, sample_id=fresh_id, expect_status=404
        )
        self.assertEqual(disabled["error"]["code"], "MANUAL_DISABLED")

    def test_trial_paging_reuses_fetch_chain_scope_and_engine(self) -> None:
        self.store.update_workbench_task(
            self.node_id, "2026-12-29T00:00:00Z", proxy="http://127.0.0.1:7890"
        )
        draft = self._draft()
        document = trial_document(
            draft["rule_id"],
            advance={"type": "next_link", "selector": "a.next"},
        )
        updated = self._update_draft(draft["draft_id"], document)
        sample = self._sample(draft["draft_id"])
        page2 = page_html([("Gamma", "gamma", "30"), ("Delta", "delta", "40")])

        def fetch_side_effect(url: str, **kwargs: object) -> FetchResult:
            self.assertEqual(url, "https://shop.example/catalog?page=2")
            self.assertEqual(kwargs["proxy"], "http://127.0.0.1:7890")
            self.assertEqual(kwargs["delay_ms"], 120)
            self.assertIsNotNone(kwargs["limiter"])
            self.assertIsNone(kwargs["out_root"])
            self.assertLessEqual(kwargs["timeout_seconds"], MAX_TRIAL_SECONDS)
            return FetchResult(
                status=200,
                url=url,
                body=page2,
                meta={"content_type": "text/html"},
            )

        self.fetch_mock.side_effect = fetch_side_effect
        trial = self._trial(
            draft["draft_id"],
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=True,
        )
        self.assertEqual(trial["row_count"], 5)
        self.assertEqual(len(trial["pages"]), 2)
        self.assertEqual(
            trial["advance"]["transitions"][0]["from_url"],
            "https://shop.example/catalog",
        )
        self.assertEqual(
            trial["advance"]["transitions"][0]["to_url"],
            "https://shop.example/catalog?page=2",
        )
        self.assertTrue(trial["advance"]["natural_end"])
        self.assertEqual(trial["advance"]["stop_reason"], "no_next_link")
        self.assertTrue(trial["passed"])
        self.assertEqual(self.store.list_tasks(), [])

        # Redirect/final URL outside task scope becomes a structured blocker
        # while keeping the initial rows as partial evidence.
        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = FetchResult(
            status=200,
            url="https://evil.example/landing",
            body=page2,
            meta={"content_type": "text/html"},
        )
        out_of_scope = self._trial(
            draft["draft_id"],
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=True,
        )
        self.assertEqual(out_of_scope["row_count"], 3)
        self.assertFalse(out_of_scope["passed"])
        blocker = next(
            issue for issue in out_of_scope["blockers"]
            if issue["code"] == "ADVANCE_FAILED"
        )
        self.assertEqual(blocker["details"]["stop_reason"], "out_of_scope")
        self.assertEqual(blocker["details"]["reason"], "host_out_of_scope")

        challenge = FetchResult(
            status=403,
            url="https://shop.example/catalog?page=2",
            body=b"<html><title>Just a moment</title><div class='challenge-platform'></div></html>",
            meta={"content_type": "text/html"},
        )
        self.fetch_mock.return_value = challenge
        blocked = self._trial(
            draft["draft_id"],
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=True,
        )
        blocker = next(
            issue for issue in blocked["blockers"]
            if issue["code"] == "ADVANCE_FAILED"
        )
        self.assertEqual(blocker["details"]["stop_reason"], "blocked")
        self.assertEqual(blocker["details"]["reason"], "challenge")

    def test_publish_blockers_require_fresh_trial_and_allow_warnings(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        blocked = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(blocked.status_code, 422)
        self.assertEqual(blocked.json()["error"]["code"], "PUBLISH_BLOCKED")

        document = trial_document(draft["rule_id"])
        updated = self._update_draft(draft_id, document, 1)
        sample = self._sample(draft_id)
        no_evidence = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(no_evidence.status_code, 422)
        details = no_evidence.json()["error"]["details"]
        self.assertIn("TRIAL_REQUIRED", {i["code"] for i in details["blockers"]})
        self.assertEqual(details["warnings"], [])

        paged = trial_document(
            draft["rule_id"],
            advance={"type": "next_link", "selector": "a.next"},
            price_required=True,
        )
        updated = self._update_draft(draft_id, paged, updated["revision"])
        page_only = self._trial(
            draft_id,
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=False,
        )
        self.assertFalse(page_only["passed"])
        page_blocked = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(page_blocked.status_code, 422)
        self.assertIn(
            "ADVANCE_NOT_VERIFIED",
            {i["code"] for i in page_blocked.json()["error"]["details"]["blockers"]},
        )

        self.fetch_mock.side_effect = None
        self.fetch_mock.return_value = FetchResult(
            status=200,
            url="https://shop.example/catalog?page=2",
            body=page_html([("Gamma", "gamma", "30")]),
            meta={"content_type": "text/html"},
        )
        verified = self._trial(
            draft_id,
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=True,
        )
        self.assertTrue(verified["passed"])
        self.assertIn(
            "REQUIRED_FIELD_MISSING",
            {i["code"] for i in verified["warnings"]},
        )
        published = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={"note": "warned"}
        )
        self.assertEqual(published.status_code, 200, published.text)
        body = published.json()
        self.assertFalse(body["deduped"])
        self.assertEqual(body["trial_id"], verified["trial_id"])
        self.assertIn(
            "REQUIRED_FIELD_MISSING",
            {i["code"] for i in body["warnings"]},
        )
        record = self.store.get_rule_version(draft["rule_id"], body["rule_version"])
        self.assertIsNotNone(record)
        assert record is not None
        self.assertIn("warned", record.notes or "")
        self.assertIn("REQUIRED_FIELD_MISSING", record.notes or "")
        self.assertIn(verified["trial_id"], record.notes or "")
        self.assertEqual(record.source_build_id, None)
        stored = self.store.get_manual_trial(verified["trial_id"])
        assert stored is not None
        self.assertEqual(stored["published_rule_version"], body["rule_version"])
        self.assertEqual(stored["published_rule_sha256"], body["sha256"])

        again = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={"note": "dup"}
        )
        self.assertEqual(again.status_code, 200, again.text)
        self.assertTrue(again.json()["deduped"])
        self.assertEqual(again.json()["rule_version"], body["rule_version"])
        self.assertIn(
            "REQUIRED_FIELD_MISSING",
            {i["code"] for i in again.json()["warnings"]},
        )

    def test_publish_staleness_zero_rows_and_required_missing_blockers(self) -> None:
        draft, updated, sample, _trial = self._publish_ready()
        draft_id = draft["draft_id"]

        changed = trial_document(draft["rule_id"], title_label="标题（修订）")
        updated2 = self._update_draft(draft_id, changed, updated["revision"])
        stale_revision = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(stale_revision.status_code, 422)
        stale_blockers = stale_revision.json()["error"]["details"]["blockers"]
        stale = next(i for i in stale_blockers if i["code"] == "TRIAL_STALE")
        self.assertIn(
            "REVISION_CHANGED",
            {r["code"] for r in stale["details"]["reasons"]},
        )

        trial2 = self._trial(
            draft_id, revision=updated2["revision"], sample_id=sample["sample_id"]
        )
        self.assertTrue(trial2["passed"])

        self.store.update_workbench_task(
            self.node_id, "2026-12-29T00:00:00Z", country="DE"
        )
        target_changed = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(target_changed.status_code, 422)
        stale = next(
            i for i in target_changed.json()["error"]["details"]["blockers"]
            if i["code"] == "TRIAL_STALE"
        )
        self.assertIn(
            "TARGET_CHANGED",
            {r["code"] for r in stale["details"]["reasons"]},
        )
        self.store.update_workbench_task(
            self.node_id, "2026-12-29T00:00:00Z", country="FR"
        )

        self._sample(draft_id)  # new sample marks the previous one stale
        sample_stale = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(sample_stale.status_code, 422)
        stale = next(
            i for i in sample_stale.json()["error"]["details"]["blockers"]
            if i["code"] == "TRIAL_STALE"
        )
        self.assertIn(
            "SAMPLE_STALE",
            {r["code"] for r in stale["details"]["reasons"]},
        )

        zero_draft = self._draft()
        self._update_draft(
            zero_draft["draft_id"],
            trial_document(zero_draft["rule_id"]),
            1,
        )
        empty_sample = self._sample(
            zero_draft["draft_id"],
            html=b"<html><body><ul class='products'></ul></body></html>",
        )
        zero_trial = self._trial(
            zero_draft["draft_id"],
            revision=2,
            sample_id=empty_sample["sample_id"],
        )
        self.assertIn("NO_ROWS", {i["code"] for i in zero_trial["blockers"]})
        zero_publish = self.client.post(
            f"/api/manual-drafts/{zero_draft['draft_id']}/publish", json={}
        )
        self.assertEqual(zero_publish.status_code, 422)
        self.assertIn(
            "NO_ROWS",
            {i["code"] for i in zero_publish.json()["error"]["details"]["blockers"]},
        )

        missing_draft = self._draft()
        self._update_draft(
            missing_draft["draft_id"],
            trial_document(missing_draft["rule_id"], price_required=True),
            1,
        )
        missing_sample = self._sample(
            missing_draft["draft_id"],
            html=page_html([("Alpha", "alpha", ""), ("Beta", "beta", "")]),
        )
        missing_trial = self._trial(
            missing_draft["draft_id"],
            revision=2,
            sample_id=missing_sample["sample_id"],
        )
        self.assertIn(
            "REQUIRED_FIELD_MISSING",
            {i["code"] for i in missing_trial["blockers"]},
        )
        missing_publish = self.client.post(
            f"/api/manual-drafts/{missing_draft['draft_id']}/publish", json={}
        )
        self.assertEqual(missing_publish.status_code, 422)
        self.assertIn(
            "REQUIRED_FIELD_MISSING",
            {
                i["code"]
                for i in missing_publish.json()["error"]["details"]["blockers"]
            },
        )

    def test_delete_draft_cleans_unpublished_trials_and_keeps_published(self) -> None:
        draft, updated, sample, trial = self._publish_ready()
        draft_id = draft["draft_id"]
        published = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={}
        )
        self.assertEqual(published.status_code, 200, published.text)
        unpublished = self._trial(
            draft_id,
            revision=updated["revision"],
            sample_id=sample["sample_id"],
        )
        self.assertNotEqual(unpublished["trial_id"], trial["trial_id"])

        deleted = self.client.delete(f"/api/manual-drafts/{draft_id}")
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertIsNotNone(self.store.get_manual_trial(trial["trial_id"]))
        self.assertIsNone(self.store.get_manual_trial(unpublished["trial_id"]))
        self.assertEqual(self.store.list_manual_samples(draft_id), [])

        record = self.store.get_rule_version(
            draft["rule_id"], published.json()["rule_version"]
        )
        assert record is not None
        self.store.purge_rule_version(
            draft["rule_id"],
            record.rule_version,
            request_id="purge-manual-candidate",
            sha256=record.sha256,
            path=record.path,
        )
        self.assertIsNone(self.store.get_manual_trial(trial["trial_id"]))

    def test_limited_advance_warning_allows_publish(self) -> None:
        draft = self._draft()
        draft_id = draft["draft_id"]
        document = trial_document(
            draft["rule_id"],
            advance={"type": "next_link", "selector": "a.next"},
        )
        updated = self._update_draft(draft_id, document, 1)
        sample = self._sample(draft_id)

        def fetch_side_effect(url: str, **kwargs: object) -> FetchResult:
            page_number = int(url.rsplit("=", 1)[-1])
            body = page_html(
                [(f"Title{page_number}", f"p{page_number}", str(page_number))],
                next_href=f"/catalog?page={page_number + 1}",
            )
            return FetchResult(
                status=200, url=url, body=body, meta={"content_type": "text/html"}
            )

        self.fetch_mock.side_effect = fetch_side_effect
        trial = self._trial(
            draft_id,
            revision=updated["revision"],
            sample_id=sample["sample_id"],
            verify_advance=True,
        )
        self.assertTrue(trial["passed"])
        self.assertTrue(trial["advance"]["limited"])
        self.assertEqual(trial["advance"]["stop_reason"], "page_limit")
        self.assertEqual(trial["advance"]["pages_scanned"], MAX_TRIAL_PAGES)
        self.assertIn(
            "ADVANCE_SAMPLE_LIMIT",
            {i["code"] for i in trial["warnings"]},
        )
        published = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={"note": "limited"}
        )
        self.assertEqual(published.status_code, 200, published.text)
        body = published.json()
        self.assertIn(
            "ADVANCE_SAMPLE_LIMIT",
            {i["code"] for i in body["warnings"]},
        )
        record = self.store.get_rule_version(draft["rule_id"], body["rule_version"])
        assert record is not None
        self.assertIn("ADVANCE_SAMPLE_LIMIT", record.notes or "")

    def test_legacy_manual_v0_candidate_is_not_activatable(self) -> None:
        legacy_doc = legacy_empty_document(
            preset="custom", rule_id=f"task-{self.node_id}"
        )
        canonical = load_document(legacy_doc).to_canonical_yaml()
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        self.rules_dir.mkdir(parents=True, exist_ok=True)
        filename = f"task-{self.node_id}-2026.12.20-legacy.yaml"
        (self.rules_dir / filename).write_text(
            canonical, encoding="utf-8", newline="\n"
        )
        self.store.create_rule_version(
            RuleVersion(
                rule_id=f"task-{self.node_id}",
                rule_version="2026.12.20-legacy",
                sha256=digest,
                package_sha256=digest,
                path=filename,
                status="candidate",
                source_build_id=None,
            )
        )
        response = self.client.post(
            f"/api/workbench/tasks/{self.node_id}/rule/activate",
            json={
                "request_id": "activate-legacy-v0",
                "rule_version": "2026.12.20-legacy",
                "expected_current_version": "2026.12.20-2",
            },
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["error"]["code"], "VALIDATION_REQUIRED")
        definition = self.store.get_workbench_task_def(self.node_id)
        assert definition is not None
        self.assertEqual(definition.rule_version, "2026.12.20-2")

    def test_manual_candidate_activation_gate_and_evidence_invalidation(self) -> None:
        draft, updated, _sample, _trial = self._publish_ready()
        draft_id = draft["draft_id"]
        published = self.client.post(
            f"/api/manual-drafts/{draft_id}/publish", json={"note": "candidate"}
        )
        self.assertEqual(published.status_code, 200, published.text)
        version = published.json()["rule_version"]

        payload = {
            "request_id": "manual-activate-1",
            "rule_version": version,
            "expected_current_version": "2026.12.20-2",
        }
        activated = self.client.post(
            f"/api/workbench/tasks/{self.node_id}/rule/activate", json=payload
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        body = activated.json()
        self.assertTrue(body["activated"])
        self.assertEqual(body["task"]["current"]["rule_version"], version)
        self.assertEqual(body["activation"]["node_id"], self.node_id)
        self.assertEqual(body["activation"]["to_version"], version)
        definition = self.store.get_workbench_task_def(self.node_id)
        assert definition is not None
        self.assertEqual(definition.rule_version, version)
        record = self.store.get_rule_version(draft["rule_id"], version)
        assert record is not None
        self.assertEqual(record.status, "active")

        replay = self.client.post(
            f"/api/workbench/tasks/{self.node_id}/rule/activate", json=payload
        )
        self.assertEqual(replay.status_code, 200, replay.text)
        self.assertEqual(
            replay.json()["activation"]["activation_id"],
            body["activation"]["activation_id"],
        )
        self.assertEqual(len(self.store.list_task_rule_activations(self.node_id)), 1)

        # A newer draft revision invalidates the trial evidence for activation.
        changed = trial_document(draft["rule_id"], title_label="标题（修订）")
        self._update_draft(draft_id, changed, updated["revision"])
        stale = self.client.post(
            f"/api/workbench/tasks/{self.node_id}/rule/activate",
            json={
                "request_id": "manual-activate-stale",
                "rule_version": version,
                "expected_current_version": version,
            },
        )
        self.assertEqual(stale.status_code, 409, stale.text)
        self.assertEqual(stale.json()["error"]["code"], "EVIDENCE_STALE")

    def test_manual_activation_rejects_target_sample_and_file_changes(self) -> None:
        for case in ("target", "sample", "file", "no_trial"):
            with self.subTest(case=case):
                root = Path(tempfile.mkdtemp(prefix="manual-activation-"))
                self.addCleanup(lambda path=root: __import__("shutil").rmtree(path, ignore_errors=True))
                db_path = root / "tasks.db"
                out_root = root / "out"
                rules_dir = root / "rules"
                store = TaskStore(db_path)
                node_id = f"n-{case}"
                store.create_workbench_task(
                    WorkbenchNode(node_id=node_id, node_type="task", name="Shop"),
                    WorkbenchTaskDef(
                        node_id=node_id,
                        input_url="https://shop.example/catalog",
                        domain="shop.example",
                        site_key="shop.example",
                        rule_id=f"task-{node_id}",
                        rule_version="2026.12.20-2",
                        rule_path="",
                        country="FR",
                        language="fr",
                        market="FR",
                        proxy=None,
                    ),
                )
                client = TestClient(
                    create_app(db_path, out_root, rules_dir),
                    headers=CLIENT_HEADERS,
                )
                self.addCleanup(client.close)
                enable = client.put(
                    "/api/system/manual-settings",
                    json={"manual_collector_enabled": True},
                )
                self.assertEqual(enable.status_code, 200, enable.text)
                draft = client.post(f"/api/tasks/{node_id}/manual-drafts", json={}).json()
                draft_id = draft["draft_id"]
                document = trial_document(draft["rule_id"])
                updated = client.put(
                    f"/api/manual-drafts/{draft_id}",
                    json={"document": document, "revision": 1},
                )
                self.assertEqual(updated.status_code, 200, updated.text)
                self.fetch_mock.side_effect = None
                self.fetch_mock.return_value = FetchResult(
                    status=200,
                    url="https://shop.example/catalog",
                    body=SAMPLE_HTML,
                    meta={"content_type": "text/html"},
                )
                sample_resp = client.post(
                    f"/api/manual-drafts/{draft_id}/samples", json={}
                )
                self.assertEqual(sample_resp.status_code, 201, sample_resp.text)
                sample_id = sample_resp.json()["sample"]["sample_id"]
                trial_resp = client.post(
                    f"/api/manual-drafts/{draft_id}/trials",
                    json={"revision": 2, "sample_id": sample_id},
                )
                self.assertEqual(trial_resp.status_code, 201, trial_resp.text)
                if case == "no_trial":
                    published = client.post(
                        f"/api/manual-drafts/{draft_id}/publish", json={}
                    )
                    self.assertEqual(published.status_code, 200, published.text)
                    version = published.json()["rule_version"]
                    record = store.get_rule_version(draft["rule_id"], version)
                    assert record is not None
                    rule_path = rules_dir / record.path
                    # Recreate a manual-v1 candidate without any evidence binding.
                    rule_path.write_text(
                        load_document(document).to_canonical_yaml(), encoding="utf-8"
                    )
                    with store._connect() as connection:
                        connection.execute(
                            "UPDATE manual_trials SET published_rule_version = NULL,"
                            " published_rule_sha256 = NULL, published_at = NULL"
                        )
                else:
                    published = client.post(
                        f"/api/manual-drafts/{draft_id}/publish", json={}
                    )
                    self.assertEqual(published.status_code, 200, published.text)
                    version = published.json()["rule_version"]
                    if case == "target":
                        store.update_workbench_task(
                            node_id,
                            "2026-12-29T00:00:00Z",
                            input_url="https://shop.example/other",
                        )
                    elif case == "sample":
                        client.post(
                            f"/api/manual-drafts/{draft_id}/samples", json={}
                        )
                    elif case == "file":
                        record = store.get_rule_version(draft["rule_id"], version)
                        assert record is not None
                        rule_path = rules_dir / record.path
                        rule_path.write_text(
                            rule_path.read_text(encoding="utf-8") + "\n# tampered\n",
                            encoding="utf-8",
                        )
                response = client.post(
                    f"/api/workbench/tasks/{node_id}/rule/activate",
                    json={
                        "request_id": f"activate-{case}",
                        "rule_version": version,
                        "expected_current_version": "2026.12.20-2",
                    },
                )
                self.assertEqual(response.status_code, 409, response.text)
                expected_code = (
                    "RULE_HASH_MISMATCH" if case == "file" else "EVIDENCE_STALE"
                )
                self.assertEqual(response.json()["error"]["code"], expected_code)
                definition = store.get_workbench_task_def(node_id)
                assert definition is not None
                self.assertEqual(definition.rule_version, "2026.12.20-2")


if __name__ == "__main__":
    unittest.main()
