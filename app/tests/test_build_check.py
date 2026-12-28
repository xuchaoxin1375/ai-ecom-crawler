from __future__ import annotations

import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ecom_crawler.build_check import (
    _merge_workspace_checks,
    check_workspace,
    saved_sample_url,
)
from ecom_crawler.builds import BuildManager
from ecom_crawler.cli import main
from ecom_crawler.harness import BuildWorkspace

RULE = """\
schema_version: "1.4"
rule_id: "self-check-fixture"
rule_version: "2026.12.01-1"
kind: "declarative"
status: candidate

site:
  name: "Self check fixture"
  entry_urls: ["https://example.test/"]
  allowed_origins: ["https://example.test"]
  allowed_path_prefixes: ["/"]
  market: "FR"
  locale: "fr-FR"
  currency: "EUR"

scope:
  include: ['^/product/']
  exclude: []
  max_products: 3
  max_seconds: 60
  notes: "fixture"

capabilities:
  discovery: true
  product: true

discovery:
  sources:
    - type: entry_links
      url: "https://example.test/"
      link_selector: "a.product"
  product_url_patterns: ['^/product/[^/]+\\.html$']
  url_identity: "canonical"

fetch:
  default_engine: "static"
  concurrency: 1
  delay_ms: 1000
  retry: {max_attempts: 1, backoff_ms: 0}
  timeout_ms: 1000
  browser: false

extract:
  fields:
    name:
      required: true
      fallbacks:
        - {type: css_text, selector: "h1", label: "h1"}
    price.amount:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:amount"]', attr: "content", label: "price"}
    price.currency:
      required: true
      fallbacks:
        - {type: css_attr, selector: 'meta[property="product:price:currency"]', attr: "content", label: "currency"}
    primary_image_url:
      required: true
      fallbacks:
        - {preset: product_image}
    source_url:
      required: true
      fallbacks:
        - {type: canonical, label: "canonical"}
    description_html:
      required: false
      fallbacks:
        - type: compose
          label: "description"
          description_status: "complete"
          parts:
            - {type: css_html, selector: "#product_description"}
{extra_parts}      audit:
        blocks:
          - {selector: "#product_description", label: "narrative"}
          - {selector: "#product_specifications", label: "specifications"}

normalize:
  price:
    tax_basis: "unspecified"
    choose: "smaller_public_pair"
    positive_only: true
  description:
    mode: "clean_html"
    statuses: ["complete", "partial", "not_provided", "failed"]
  options:
    exclude_quantity: true
    strip_price_delta: true

validate:
  required_fields:
    - "name"
    - "price.amount"
    - "price.currency"
    - "primary_image_url"
    - "source_url"
  assertions:
    - {field: "price.amount", op: ">", value: 0}
  partial_description: "allowed_with_flag"

output:
  url_list: true
  product_csv: true
"""

SPEC_PART = "            - {type: css_html, selector: \"#product_specifications\"}\n"

SAMPLE_HTML = """\
<!doctype html>
<html>
<head>
<link rel="canonical" href="https://example.test/product/widget.html">
<meta property="product:price:amount" content="49.95">
<meta property="product:price:currency" content="EUR">
<meta property="og:image" content="https://example.test/widget.jpg">
</head>
<body>
<h1>Widget</h1>
<div id="product_description">
  <p>The widget has a soft cotton shell and a reinforced frame for everyday use.</p>
</div>
<div id="product_specifications">
  <p>Composition: 100 percent cotton. Weight: 200 grams. Made in France.</p>
</div>
</body>
</html>
"""


class BuildCheckTest(unittest.TestCase):
    def _workspace(self, root: Path, *, compose_specs: bool) -> Path:
        workspace = root / "workspace"
        rule_path = workspace / "out" / "plan" / "rule.yaml"
        rule_path.parent.mkdir(parents=True)
        rule_path.write_text(
            RULE.replace("{extra_parts}", SPEC_PART if compose_specs else ""),
            encoding="utf-8",
        )
        return rule_path

    def _sample(self, workspace: Path, name: str = "widget.html") -> Path:
        samples = workspace / "work" / "samples"
        samples.mkdir(parents=True, exist_ok=True)
        path = samples / name
        path.write_text(SAMPLE_HTML, encoding="utf-8")
        return path

    def test_sample_audit_reports_declared_but_unmerged_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=False)
            self._sample(workspace)

            report = check_workspace(rule_path, workspace)

            self.assertFalse(report["ok"])
            self.assertEqual(report["samples"]["audited"], 1)
            self.assertEqual(report["samples"]["gaps"], 1)
            item = report["samples"]["results"][0]
            self.assertEqual(item["missing_blocks"], ["specifications"])
            self.assertEqual(item["url"], "https://example.test/product/widget.html")
            codes = {error["code"] for error in report["errors"]}
            self.assertIn("SAMPLE_BLOCK_GAP", codes)

    def test_sample_audit_passes_when_compose_merges_every_block(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=True)
            self._sample(workspace)

            report = check_workspace(rule_path, workspace)

            self.assertFalse(report["errors"])
            self.assertTrue(report["ok"])
            self.assertEqual(report["samples"]["gaps"], 0)
            codes = {warning["code"] for warning in report["warnings"]}
            self.assertIn("VISUAL_EVIDENCE_MISSING", codes)

    def test_complete_attribute_groups_do_not_raise_gap_warning(self) -> None:
        report: dict[str, object] = {}
        samples = {
            "audited": 1,
            "results": [
                {
                    "attribute_gaps": [
                        {
                            "group": "Color",
                            "status": "complete",
                            "visible_values": ["Negro", "Blanco"],
                            "extracted_values": ["Negro", "Blanco"],
                        }
                    ]
                }
            ],
        }
        _merge_workspace_checks(
            report,
            samples,
            {"status": "complete"},
            {"status": "complete"},
        )
        codes = {
            warning["code"]
            for warning in report.get("warnings") or []
            if isinstance(warning, dict)
        }
        self.assertNotIn("SAMPLE_ATTRIBUTE_GAP", codes)

    def test_attribute_audit_evidence_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=True)
            self._sample(workspace)
            evidence = workspace / "out" / "evidence" / "attributes.json"
            evidence.parent.mkdir(parents=True)
            evidence.write_text(
                """
                {
                  "groups": [
                    {
                      "label": "Talla",
                      "kind": "option",
                      "values": ["S", "M"],
                      "extracted_values": ["S", "M"],
                      "status": "complete"
                    }
                  ]
                }
                """,
                encoding="utf-8",
            )

            report = check_workspace(rule_path, workspace)

            self.assertTrue(report["attribute_audit"]["available"])
            self.assertEqual(report["attribute_audit"]["status"], "complete")
            codes = {warning["code"] for warning in report["warnings"]}
            self.assertNotIn("ATTRIBUTE_AUDIT_MISSING", codes)

    def test_missing_attribute_audit_is_a_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=True)
            self._sample(workspace)

            report = check_workspace(rule_path, workspace)

            codes = {warning["code"] for warning in report["warnings"]}
            self.assertIn("ATTRIBUTE_AUDIT_MISSING", codes)

    def test_audit_blocks_without_samples_is_an_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=True)

            report = check_workspace(rule_path, workspace)

            self.assertFalse(report["ok"])
            codes = {error["code"] for error in report["errors"]}
            self.assertIn("SAMPLES_MISSING", codes)

    def test_preset_with_label_fails_preflight(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=True)
            payload = rule_path.read_text(encoding="utf-8").replace(
                "- {preset: product_image}",
                '- {preset: product_image, label: "image"}',
            )
            rule_path.write_text(payload, encoding="utf-8")

            report = check_workspace(rule_path, workspace)

            self.assertFalse(report["ok"])
            text = " ".join(
                str(error.get("message") or "") for error in report["errors"]
            )
            self.assertIn("preset only accepts transforms", text)

    def test_saved_sample_url_prefers_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "widget.html"
            path.write_text("<html><head></head></html>", encoding="utf-8")
            path.with_suffix(".url").write_text(
                "https://example.test/sidecar.html\n", encoding="utf-8"
            )
            self.assertEqual(
                saved_sample_url(path.read_bytes(), path),
                "https://example.test/sidecar.html",
            )

    def test_generated_workspace_script_runs_on_host_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = BuildWorkspace(Path(tmp), "build-self-check")
            rule_path = workspace.out_dir / "plan" / "rule.yaml"
            rule_path.parent.mkdir(parents=True)
            rule_path.write_text(
                RULE.replace("{extra_parts}", SPEC_PART), encoding="utf-8"
            )
            samples = workspace.work_dir / "samples"
            samples.mkdir(parents=True)
            (samples / "widget.html").write_text(SAMPLE_HTML, encoding="utf-8")
            BuildManager._write_workspace_check(workspace, sys.executable)
            script = (workspace.work_dir / "check_rule.py").read_text(
                encoding="utf-8"
            )
            self.assertIn("os.execv", script)
            self.assertIn(repr(str(Path(sys.executable))), script)
            probe = workspace.work_dir / "probe.py"
            self.assertTrue(probe.is_file())
            probe_script = probe.read_text(encoding="utf-8")
            self.assertIn("ecom_crawler.build_tools", probe_script)
            help_result = subprocess.run(
                [sys.executable, str(probe), "--help"],
                cwd=workspace.work_dir,
                capture_output=True,
                text=True,
                env={**os.environ},
                timeout=120,
                check=False,
            )
            self.assertEqual(
                help_result.returncode,
                0,
                f"{help_result.stdout}\n{help_result.stderr}",
            )
            self.assertIn("capture", help_result.stdout)
            self.assertIn("inspect", help_result.stdout)
            self.assertIn("sources", help_result.stdout)
            self.assertIn("sitemap", help_result.stdout)

            result = subprocess.run(
                [sys.executable, str(workspace.work_dir / "check_rule.py")],
                cwd=workspace.work_dir,
                capture_output=True,
                text=True,
                env={**os.environ},
                timeout=120,
                check=False,
            )

            self.assertEqual(
                result.returncode,
                0,
                f"{result.stdout}\n{result.stderr}",
            )
            self.assertIn("samples: 1 audited", result.stdout)
            self.assertIn("OK", result.stdout)

    def test_cli_workspace_check_returns_one_for_gap(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            rule_path = self._workspace(workspace, compose_specs=False)
            self._sample(workspace)
            stdout = io.StringIO()
            stderr = io.StringIO()
            with (
                contextlib.redirect_stdout(stdout),
                contextlib.redirect_stderr(stderr),
            ):
                code = main(
                    [
                        "preflight",
                        "--rule",
                        str(rule_path),
                        "--workspace",
                        str(workspace),
                    ]
                )
            self.assertEqual(code, 1)
            output = f"{stdout.getvalue()}{stderr.getvalue()}"
            self.assertIn("SAMPLE_BLOCK_GAP", output)
            self.assertIn("FAILED", output)


if __name__ == "__main__":
    unittest.main()
