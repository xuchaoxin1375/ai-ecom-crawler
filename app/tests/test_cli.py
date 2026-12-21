from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import yaml

from ecom_crawler.cli import _resolve_serve_access, _serve_urls, main
from ecom_crawler.model import ContractError
from ecom_crawler.runtime.models import (
    BuildRecord,
    RuleVersion,
    WorkbenchNode,
    WorkbenchTaskDef,
)
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.access import (
    SETTING_LAN_ENABLED,
    SETTING_TOKEN,
    create_session,
    parse_token_setting,
    reset_token_setting,
    stored_token_available,
    token_setting,
    verify_session,
    verify_token,
)
from tests.support import base_task, candidate


class RuleTrialCliTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        ref = (
            Path(__file__).resolve().parents[1]
            / "src/ecom_crawler/harness/resources/reference-rule.yaml"
        )
        rule = yaml.safe_load(ref.read_text(encoding="utf-8"))
        rule["schema_version"] = "1.6"
        rule["extract"]["fields"]["name"]["fallbacks"] = [
            {"type": "css_text", "selector": ".missing"},
            {"type": "css_text", "selector": ".unusable"},
            {"type": "css_text", "selector": ".related", "label": "related", "transforms": [
                {"op": "reject_if", "pattern": "^Related"},
            ]},
            {"type": "xpath_text", "xpath": "//h1/text()", "label": "title", "transforms": [
                {"op": "strip_prefix", "value": "Product: "},
            ]},
        ]
        self.rule = self.root / "rule.yaml"
        self.rule.write_text(yaml.safe_dump(rule), encoding="utf-8")
        self.html = self.root / "sample.html"
        self.html.write_text(
            '<html><head><script type="application/ld+json">'
            '{"@type":"Product","sku":"TEST",'
            '"offers":[{"price":25,"priceCurrency":"USD"},{"price":19,"priceCurrency":"EUR"}],'
            '"image":"https://example.com/image.jpg?trace=private-value"}</script></head>'
            '<body><p class="unusable"> </p><p class="related">Related product</p>'
            '<p class="related">Another product</p>'
            '<h1>Product: Sample Pack</h1></body></html>',
            encoding="utf-8",
        )

    def _run(self, url: str = "https://example.com/products/pack", *options: str):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["rule-test", "--rule", str(self.rule), "--html", str(self.html),
                         "--url", url, *options])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_default_diagnosis_is_read_only_and_omits_sample_values(self) -> None:
        with (
            mock.patch("socket.getaddrinfo", side_effect=AssertionError("no network")),
            mock.patch("ecom_crawler.cli.TaskStore", side_effect=AssertionError("no ledger")),
        ):
            code, output, error = self._run("https://example.com/products/pack?ref=private-value")
        self.assertEqual((code, error), (0, ""))
        self.assertEqual({path.name for path in self.root.iterdir()}, {"rule.yaml", "sample.html"})
        report = json.loads(output)
        self.assertEqual(report["url"], "https://example.com/products/pack")
        self.assertNotIn("private-value", output)
        self.assertNotIn("Sample Pack", output)
        field = report["fields"]["name"]
        self.assertEqual(field["source"], "title")
        self.assertEqual(
            [(item["matches"], item["status"]) for item in field["candidates"]],
            [(0, "no_match"), (1, "no_value"), (2, "transform_rejected"), (1, "selected")],
        )
        self.assertEqual(report["fields"]["price.amount"]["quote_path"], ["offers", 0, "price"])

    def test_opt_in_previews_show_transforms_and_strip_url_query(self) -> None:
        code, output, error = self._run("https://example.com/products/pack", "--show-values")
        self.assertEqual((code, error), (0, ""))
        fields = json.loads(output)["fields"]
        self.assertEqual(fields["name"]["candidates"][-1]["before"], "Product: Sample Pack")
        self.assertEqual(fields["name"]["candidates"][-1]["after"], "Sample Pack")
        self.assertEqual(fields["name"]["value"], "Sample Pack")
        self.assertEqual(fields["primary_image_url"]["value"], "https://example.com/image.jpg")
        self.assertNotIn("private-value", output)

    def test_out_of_scope_url_and_large_sample_return_input_error(self) -> None:
        code, output, error = self._run("https://other.example/products/pack")
        self.assertEqual((code, output), (2, ""))
        self.assertIn("outside the rule", error)
        with mock.patch("ecom_crawler.rule_trial.MAX_SAMPLE_BYTES", 8):
            code, output, error = self._run()
        self.assertEqual((code, output), (2, ""))
        self.assertIn("exceeds 8 bytes", error)

    def test_gzip_archive_has_the_same_result_and_decoded_limit(self) -> None:
        code, plain, error = self._run()
        self.assertEqual((code, error), (0, ""))
        body = self.html.read_bytes()
        self.html = self.root / "sample.html.gz"
        self.html.write_bytes(gzip.compress(body))
        self.assertEqual(self._run(), (0, plain, ""))
        with mock.patch("ecom_crawler.rule_trial.MAX_SAMPLE_BYTES", len(body) - 1):
            code, output, error = self._run()
        self.assertEqual((code, output), (2, ""))
        self.assertIn("exceeds", error)

    def test_missing_fields_and_challenge_return_nonzero_report(self) -> None:
        self.html.write_text("<html><body>Empty product</body></html>", encoding="utf-8")
        code, output, error = self._run()
        self.assertEqual((code, error), (1, ""))
        self.assertIn("missing_name", json.loads(output)["validation_reasons"])
        self.html.write_text("<html><title>Just a moment...</title></html>", encoding="utf-8")
        code, output, error = self._run()
        self.assertEqual((code, error), (1, ""))
        self.assertEqual(json.loads(output)["validation_reasons"], ["challenge_page"])


class EmbeddedJsonRuleTrialCliTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        ref = (
            Path(__file__).resolve().parents[1]
            / "src/ecom_crawler/harness/resources/reference-rule.yaml"
        )
        rule = yaml.safe_load(ref.read_text(encoding="utf-8"))
        rule["schema_version"] = "1.7"
        selector = 'script#__NEXT_DATA__'
        fields = rule["extract"]["fields"]
        fields["name"]["fallbacks"] = [
            {"type": "embedded_json", "selector": selector, "path": "product.title",
             "label": "next_title"},
        ]
        fields["price.amount"]["fallbacks"] = [
            {"type": "embedded_json", "selector": selector, "path": "product.price",
             "take": "min_positive", "label": "next_price"},
        ]
        fields["price.currency"]["fallbacks"] = [
            {"type": "embedded_json", "selector": selector, "path": "product.currency",
             "label": "next_currency"},
        ]
        fields["primary_image_url"]["fallbacks"] = [
            {"type": "embedded_json", "selector": selector, "path": "product.image",
             "label": "next_image"},
        ]
        self.rule = self.root / "rule.yaml"
        self.rule.write_text(yaml.safe_dump(rule, allow_unicode=True, sort_keys=False), encoding="utf-8")
        self.html = self.root / "sample.html"
        self.html.write_text(
            '<html><head><script id="__NEXT_DATA__" type="application/json">'
            '{"product":{"title":"Sample Pack","price":25,"currency":"USD",'
            '"image":"https://example.com/image.jpg?trace=private-value"}}'
            '</script></head><body><h1>Ignored DOM</h1></body></html>',
            encoding="utf-8",
        )

    def _run(self, *options: str):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(["rule-test", "--rule", str(self.rule), "--html", str(self.html),
                         "--url", "https://example.com/products/pack", *options])
        return code, stdout.getvalue(), stderr.getvalue()

    def test_embedded_json_trial_reports_diagnostics_and_previews(self) -> None:
        with (
            mock.patch("socket.getaddrinfo", side_effect=AssertionError("no network")),
            mock.patch("ecom_crawler.cli.TaskStore", side_effect=AssertionError("no ledger")),
        ):
            code, output, error = self._run()
        self.assertEqual((code, error), (0, ""))
        report = json.loads(output)
        self.assertEqual(report["ok"], True)
        field = report["fields"]["name"]
        self.assertEqual(field["source"], "next_title")
        self.assertEqual(
            [(item["extractor"], item["matches"], item["status"]) for item in field["candidates"]],
            [("embedded_json", 1, "selected")],
        )
        self.assertEqual(report["fields"]["price.amount"]["quote_path"], ["product", "price"])
        self.assertNotIn("Sample Pack", output)
        self.assertNotIn("private-value", output)
        code, output, error = self._run("--show-values")
        self.assertEqual((code, error), (0, ""))
        fields = json.loads(output)["fields"]
        self.assertEqual(fields["name"]["value"], "Sample Pack")
        self.assertEqual(fields["price.amount"]["value"], 25)
        self.assertEqual(fields["primary_image_url"]["value"], "https://example.com/image.jpg")
        self.assertNotIn("private-value", output)

    def test_embedded_json_trial_surfaces_invalid_json_status(self) -> None:
        self.html.write_text(
            '<html><head><script id="__NEXT_DATA__" type="application/json">'
            '{broken</script></head><body></body></html>',
            encoding="utf-8",
        )
        code, output, error = self._run()
        self.assertEqual((code, error), (1, ""))
        report = json.loads(output)
        self.assertEqual(
            report["fields"]["name"]["candidates"][0]["status"], "invalid_json"
        )
        self.assertIn("missing_name", report["validation_reasons"])


class ListingRowRuleTrialCliTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(directory)
        ref = (
            Path(__file__).resolve().parents[1]
            / "src/ecom_crawler/harness/resources/reference-rule.yaml"
        )
        rule = yaml.safe_load(ref.read_text(encoding="utf-8"))
        rule["schema_version"] = "1.8"
        rule["discovery"] = {
            "sources": [
                {
                    "type": "listing",
                    "url": "https://example.com/list",
                    "product_link_selector": "a.product-link",
                    "row": {
                        "selector": "div.row",
                        "id": {
                            "fallbacks": [
                                {
                                    "type": "css_text",
                                    "selector": ".sku",
                                    "label": "row_sku",
                                }
                            ]
                        },
                        "fields": {
                            "name": {
                                "fallbacks": [
                                    {
                                        "type": "css_text",
                                        "selector": ".name",
                                        "label": "card_name",
                                    }
                                ]
                            },
                            "price.amount": {
                                "fallbacks": [
                                    {
                                        "type": "css_text",
                                        "selector": ".price",
                                        "label": "card_price",
                                    }
                                ]
                            },
                            "price.currency": {
                                "fallbacks": [
                                    {
                                        "type": "css_text",
                                        "selector": ".currency",
                                        "label": "card_currency",
                                    }
                                ]
                            },
                            "primary_image_url": {
                                "fallbacks": [
                                    {
                                        "type": "css_attr",
                                        "selector": "img",
                                        "attr": "src",
                                        "label": "card_image",
                                    }
                                ]
                            },
                        },
                    },
                }
            ],
            "product_url_patterns": ["/products/[^/]+$"],
            "url_identity": "canonical",
        }
        self.rule = self.root / "rule.yaml"
        self.rule.write_text(
            yaml.safe_dump(rule, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        self.html = self.root / "listing.html"
        self.html.write_text(
            '<html><body>'
            '<div class="row"><span class="sku">SKU-A</span>'
            '<a class="product-link" href="/products/a?ref=private-value">'
            '<span class="name">Alpha Secret</span></a>'
            '<span class="price">12.50</span><span class="currency">USD</span>'
            '<img src="/img/a.jpg"></div>'
            '<div class="row"><span class="sku">SKU-DUP</span>'
            '<a class="product-link" href="/products/a?ref=private-value">'
            '<span class="name">Duplicate Secret</span></a>'
            '<span class="price">99.00</span><span class="currency">USD</span></div>'
            '<div class="row"><span class="sku">SKU-NOLINK</span>'
            '<span class="name">No Link</span></div>'
            '</body></html>',
            encoding="utf-8",
        )

    def _run(self, *options: str):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = main(
                [
                    "rule-test",
                    "--rule",
                    str(self.rule),
                    "--html",
                    str(self.html),
                    "--url",
                    "https://example.com/list",
                    *options,
                ]
            )
        return code, stdout.getvalue(), stderr.getvalue()

    def test_rows_scope_reports_diagnostics_and_hides_values_by_default(self) -> None:
        with (
            mock.patch("socket.getaddrinfo", side_effect=AssertionError("no network")),
            mock.patch("ecom_crawler.cli.TaskStore", side_effect=AssertionError("no ledger")),
        ):
            code, output, error = self._run("--scope", "rows")
        self.assertEqual((code, error), (0, ""))
        self.assertEqual(
            {path.name for path in self.root.iterdir()},
            {"rule.yaml", "listing.html"},
        )
        report = json.loads(output)
        self.assertTrue(report["ok"])
        self.assertEqual(report["scope"], "rows")
        rows = report["rows"]
        self.assertEqual(rows["matched"], 3)
        self.assertEqual(rows["candidates"], 1)
        self.assertEqual(rows["stats"]["duplicate_link"], 1)
        self.assertEqual(rows["stats"]["missing_link"], 1)
        self.assertEqual(
            [(item["row_index"], item["status"]) for item in rows["items"]],
            [(0, "candidate"), (1, "duplicate_link"), (2, "missing_link")],
        )
        first = rows["items"][0]["fields"]
        self.assertEqual(first["name"]["source"], "card_name")
        self.assertEqual(first["name"]["candidates"][0]["status"], "selected")
        self.assertEqual(first["price.amount"]["candidates"][0]["status"], "selected")
        self.assertEqual(first["id"]["source"], "row_sku")
        self.assertNotIn("value", first["name"])
        for secret in ("Alpha Secret", "Duplicate Secret", "SKU-A", "private-value", "12.5"):
            self.assertNotIn(secret, output)

    def test_rows_scope_show_values_previews_and_sanitizes_urls(self) -> None:
        code, output, error = self._run("--scope", "rows", "--show-values")
        self.assertEqual((code, error), (0, ""))
        report = json.loads(output)
        item = report["rows"]["items"][0]
        fields = item["fields"]
        self.assertEqual(fields["name"]["value"], "Alpha Secret")
        self.assertEqual(fields["price.amount"]["value"], 12.5)
        self.assertEqual(fields["price.currency"]["value"], "USD")
        self.assertEqual(fields["id"]["value"], "SKU-A")
        self.assertEqual(fields["primary_image_url"]["value"], "https://example.com/img/a.jpg")
        self.assertEqual(item["url"], "https://example.com/products/a")
        self.assertEqual(item["id"], "SKU-A")
        self.assertNotIn("private-value", output)
        duplicate = report["rows"]["items"][1]
        self.assertEqual(duplicate["status"], "duplicate_link")
        self.assertEqual(duplicate["id"], "SKU-DUP")

    def test_rows_scope_requires_row_configuration(self) -> None:
        rule = yaml.safe_load(self.rule.read_text(encoding="utf-8"))
        rule["discovery"].pop("sources")
        rule["discovery"]["strategies"] = ["entry_links"]
        rule["discovery"]["entry_url"] = "https://example.com/"
        rule["discovery"]["link_selector"] = "a.product-link"
        self.rule.write_text(
            yaml.safe_dump(rule, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        code, output, error = self._run("--scope", "rows")
        self.assertEqual((code, output), (2, ""))
        self.assertIn("no listing row extraction", error)


class CliTests(unittest.TestCase):
    def test_export_validate_and_force(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            run_dir = root / "run"
            out_dir = root / "out"
            run_dir.mkdir()
            (run_dir / "task.json").write_text(json.dumps(base_task()), encoding="utf-8")
            (run_dir / "candidates.jsonl").write_text(
                json.dumps(candidate(), ensure_ascii=False) + "\n", encoding="utf-8"
            )

            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                self.assertEqual(
                    main(["export", "--run-dir", str(run_dir), "--out-dir", str(out_dir)]),
                    0,
                )
                self.assertIn("exported: 1 valid", stdout.getvalue())
                self.assertEqual(
                    main(["validate", "--run-dir", str(out_dir)]),
                    0,
                )
                self.assertEqual(
                    main(
                        [
                            "validate",
                            "--task-result",
                            str(out_dir / "task-result.json"),
                        ]
                    ),
                    0,
                )
                self.assertEqual(
                    main(["export", "--run-dir", str(run_dir), "--out-dir", str(out_dir)]),
                    2,
                )
                self.assertEqual(
                    main(
                        [
                            "export",
                            "--run-dir",
                            str(run_dir),
                            "--out-dir",
                            str(out_dir),
                            "--force",
                        ]
                    ),
                    0,
                )

    def test_missing_run_directory_returns_usage_error(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                code = main(
                    [
                        "export",
                        "--run-dir",
                        str(root / "missing"),
                        "--out-dir",
                        str(root / "out"),
                    ]
                )
            self.assertEqual(code, 2)
            self.assertIn("run directory not found", stderr.getvalue())

    def test_serve_rejects_non_loopback_host_without_token(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            stderr = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"ECOM_SERVE_TOKEN": ""}),
                contextlib.redirect_stderr(stderr),
            ):
                code = main(
                    [
                        "serve",
                        "--db",
                        str(root / "tasks.db"),
                        "--out-root",
                        str(root / "tasks"),
                        "--host",
                        "0.0.0.0",
                    ]
                )
            self.assertEqual(code, 2)
            self.assertIn("requires --access-token", stderr.getvalue())

    def test_serve_passes_dev_no_auth_flag(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            state = SimpleNamespace(
                auth_required=True,
                dev_no_auth_active=True,
                dev_no_auth_forced=True,
            )
            stdout = io.StringIO()
            with (
                mock.patch(
                    "ecom_crawler.web.app.create_app",
                    return_value=SimpleNamespace(state=state),
                ) as factory,
                mock.patch("uvicorn.run") as run,
                contextlib.redirect_stdout(stdout),
            ):
                code = main(
                    [
                        "serve",
                        "--db",
                        str(root / "tasks.db"),
                        "--out-root",
                        str(root / "tasks"),
                        "--no-worker",
                        "--dev-no-auth",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertTrue(factory.call_args.kwargs["dev_no_auth"])
            self.assertIn("developer mode", stdout.getvalue())
            run.assert_called_once()


class ServeAccessTests(unittest.TestCase):
    def test_loopback_needs_no_token(self) -> None:
        with mock.patch.dict(os.environ, {"ECOM_SERVE_TOKEN": ""}):
            host, token, allowed = _resolve_serve_access("127.0.0.1", None, [])
        self.assertEqual(host, "127.0.0.1")
        self.assertIsNone(token)
        self.assertEqual(allowed, frozenset())

    def test_lan_uses_environment_token_and_extra_hosts(self) -> None:
        with (
            mock.patch.dict(
                os.environ, {"ECOM_SERVE_TOKEN": "0123456789abcdef"}
            ),
            mock.patch(
                "ecom_crawler.cli._local_host_names",
                return_value={"192.168.1.20"},
            ),
        ):
            _host, token, allowed = _resolve_serve_access(
                "0.0.0.0",
                None,
                ["my-pc.local", "192.168.1.20:8765"],
            )
            self.assertNotIn("ECOM_SERVE_TOKEN", os.environ)
        self.assertEqual(token, "0123456789abcdef")
        self.assertIn("my-pc.local", allowed)
        self.assertIn("192.168.1.20", allowed)

    def test_non_loopback_requires_token(self) -> None:
        with (
            mock.patch.dict(os.environ, {"ECOM_SERVE_TOKEN": ""}),
            self.assertRaisesRegex(ContractError, "requires --access-token"),
        ):
            _resolve_serve_access("0.0.0.0", None, [])

    def test_simple_key_is_accepted(self) -> None:
        _host, token, _allowed = _resolve_serve_access("0.0.0.0", "a", [])
        self.assertEqual(token, "a")

    def test_empty_token_is_rejected(self) -> None:
        with self.assertRaisesRegex(ContractError, "must not be empty"):
            _resolve_serve_access("0.0.0.0", "   ", [])

    def test_control_characters_are_rejected(self) -> None:
        with self.assertRaisesRegex(ContractError, "control characters"):
            _resolve_serve_access("0.0.0.0", "abc\ndef", [])

    def test_overlong_token_is_rejected(self) -> None:
        with self.assertRaisesRegex(ContractError, "at most 256 characters"):
            _resolve_serve_access("0.0.0.0", "x" * 257, [])

    def test_allow_host_requires_non_loopback_bind(self) -> None:
        with self.assertRaisesRegex(ContractError, "requires a non-loopback"):
            _resolve_serve_access("127.0.0.1", None, ["my-pc.local"])

    def test_allow_host_rejects_urls(self) -> None:
        with self.assertRaisesRegex(ContractError, "not a URL"):
            _resolve_serve_access(
                "0.0.0.0",
                "0123456789abcdef",
                ["http://my-pc.local"],
            )

    def test_primary_lan_address_is_listed_first(self) -> None:
        with mock.patch(
            "ecom_crawler.cli._primary_lan_address",
            return_value="192.168.1.20",
        ):
            urls = _serve_urls(
                "0.0.0.0",
                8765,
                frozenset({"172.17.0.1", "192.168.1.20"}),
            )
        self.assertEqual(urls[0], "http://192.168.1.20:8765/")

    def test_stored_token_allows_non_loopback_without_token(self) -> None:
        with mock.patch(
            "ecom_crawler.cli._local_host_names",
            return_value={"192.168.1.20"},
        ):
            _host, token, allowed = _resolve_serve_access(
                "0.0.0.0",
                None,
                [],
                stored_token=True,
            )
        self.assertIsNone(token)
        self.assertIn("192.168.1.20", allowed)

    def test_stored_token_setting_is_detected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = Path(temporary) / "tasks.db"
            self.assertFalse(stored_token_available(db_path))
            store = TaskStore(db_path)
            store.set_setting(
                SETTING_TOKEN,
                token_setting(
                    "00" * 16,
                    "11" * 32,
                    "2026-11-25T00:00:00Z",
                ),
            )
            self.assertTrue(stored_token_available(db_path))


class ResetAccessKeyTests(unittest.TestCase):
    def _ledger(self, root: Path) -> Path:
        db_path = root / "tasks.db"
        store = TaskStore(db_path)
        store.set_setting(SETTING_LAN_ENABLED, "1")
        return db_path

    def test_reset_writes_hash_and_preserves_lan(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = self._ledger(Path(temporary))
            salt, digest, _ = reset_token_setting(
                db_path,
                "abc",
                updated_at="2026-11-25T00:00:00Z",
            )
            setting = parse_token_setting(TaskStore(db_path).get_setting(SETTING_TOKEN))
            self.assertIsNotNone(setting)
            assert setting is not None
            self.assertEqual(setting[0], salt)
            self.assertEqual(setting[1], digest)
            self.assertTrue(verify_token("abc", setting[0], setting[1]))
            self.assertTrue(stored_token_available(db_path))
            self.assertEqual(
                TaskStore(db_path).get_setting(SETTING_LAN_ENABLED),
                "1",
            )

    def test_cli_reset_generates_key(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = self._ledger(Path(temporary))
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                code = main(["reset-access-key", "--db", str(db_path)])
            self.assertEqual(code, 0)
            lines = output.getvalue().splitlines()
            token = next(
                line.split("access key: ", 1)[1]
                for line in lines
                if line.startswith("access key: ")
            )
            setting = parse_token_setting(TaskStore(db_path).get_setting(SETTING_TOKEN))
            self.assertIsNotNone(setting)
            assert setting is not None
            self.assertTrue(verify_token(token, setting[0], setting[1]))

    def test_cli_reset_custom_key_and_rejects_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = self._ledger(Path(temporary))
            with contextlib.redirect_stdout(io.StringIO()):
                code = main(
                    ["reset-access-key", "--db", str(db_path), "--key", "home"]
                )
            self.assertEqual(code, 0)
            setting = parse_token_setting(TaskStore(db_path).get_setting(SETTING_TOKEN))
            self.assertIsNotNone(setting)
            assert setting is not None
            self.assertTrue(verify_token("home", setting[0], setting[1]))

            error = io.StringIO()
            with contextlib.redirect_stderr(error):
                code = main(
                    ["reset-access-key", "--db", str(db_path), "--key", "   "]
                )
            self.assertEqual(code, 2)
            self.assertIn("must not be empty", error.getvalue())

    def test_reset_invalidates_old_session(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            db_path = self._ledger(Path(temporary))
            _, old_digest, _ = reset_token_setting(
                db_path,
                "old",
                updated_at="2026-11-25T00:00:00Z",
            )
            old_session = create_session(old_digest)
            _, new_digest, _ = reset_token_setting(
                db_path,
                "new",
                updated_at="2026-11-25T00:01:00Z",
            )
            self.assertFalse(verify_session(old_session, new_digest))
            self.assertTrue(verify_session(create_session(new_digest), new_digest))

    def test_cli_reset_missing_ledger(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            missing = Path(temporary) / "missing.db"
            error = io.StringIO()
            with contextlib.redirect_stderr(error):
                code = main(["reset-access-key", "--db", str(missing)])
            self.assertEqual(code, 2)
            self.assertIn("task ledger not found", error.getvalue())


    def test_reset_content_dry_run_and_execute(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            db_path = root / "tasks.db"
            rules_dir = root / "rules"
            rules_dir.mkdir()
            (rules_dir / "old.yaml").write_text("rule_id: old\n", encoding="utf-8")
            store = TaskStore(db_path)
            store.set_setting("keep-me", "yes")
            store.create_rule_version(
                RuleVersion(
                    rule_id="task-n-1",
                    rule_version="2026.11.21-1",
                    sha256="a" * 64,
                    path="tasks/n-1/2026.11.21-1.yaml",
                )
            )
            store.create_build(
                BuildRecord(
                    build_id="build-old",
                    site_key="keep.example",
                    origin_task_id="n-1",
                )
            )
            store.create_workbench_task(
                WorkbenchNode(node_id="n-1", node_type="task", name="task"),
                WorkbenchTaskDef(
                    node_id="n-1",
                    input_url="https://keep.example/",
                    domain="keep.example",
                    site_key="keep.example",
                    rule_id="task-n-1",
                    rule_version="2026.11.21-1",
                    rule_path="tasks/n-1/2026.11.21-1.yaml",
                ),
            )

            with contextlib.redirect_stdout(io.StringIO()):
                code = main(
                    [
                        "reset-content",
                        "--db",
                        str(db_path),
                        "--rules-dir",
                        str(rules_dir),
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(len(store.list_workbench_task_defs()), 1)
            self.assertEqual(store.get_setting("keep-me"), "yes")
            self.assertTrue((rules_dir / "old.yaml").is_file())

            with contextlib.redirect_stdout(io.StringIO()):
                code = main(
                    [
                        "reset-content",
                        "--db",
                        str(db_path),
                        "--rules-dir",
                        str(rules_dir),
                        "--backup-dir",
                        str(root / "backups"),
                        "--yes",
                    ]
                )
            self.assertEqual(code, 0)
            self.assertEqual(store.list_workbench_task_defs(), [])
            self.assertEqual(store.list_rule_versions("task-n-1")[0], [])
            self.assertIsNone(store.get_build("build-old"))
            self.assertEqual(store.get_setting("keep-me"), "yes")
            self.assertEqual(list(rules_dir.iterdir()), [])
            backups = list((root / "backups").iterdir())
            self.assertTrue(backups)
            ledger_backup = next(
                item for item in backups if item.name.startswith(db_path.name)
            )
            backup_connection = sqlite3.connect(ledger_backup)
            try:
                kept = backup_connection.execute(
                    "SELECT value FROM app_settings WHERE key = 'keep-me'"
                ).fetchone()
            finally:
                backup_connection.close()
            self.assertEqual(kept, ("yes",))


if __name__ == "__main__":
    unittest.main()
