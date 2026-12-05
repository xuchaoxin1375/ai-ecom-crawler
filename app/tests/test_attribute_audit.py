from __future__ import annotations

import unittest

from ecom_crawler.attribute_audit import (
    compare_option_groups,
    inventory_html,
    parse_option_groups,
    table_flattening_warnings,
)

SAMPLE = """\
<!doctype html>
<html><body>
<div class="product_selector">
  <div role="radiogroup" aria-label="Color">
    <div role="radio" aria-label="Negro"></div>
    <div role="radio" aria-label="Blanco"></div>
  </div>
  <div role="radiogroup" aria-label="Talla">
    <div role="radio" aria-label="XS-S"></div>
    <div role="radio" aria-label="S-M"></div>
    <div role="radio" aria-label="L-XL"></div>
  </div>
  <div id="model_specifications">
    <table>
      <tr><th>Modelo</th><th>Medición interior</th><th>Peso</th></tr>
      <tr><td>XS-S</td><td>48cm</td><td>400g</td></tr>
    </table>
  </div>
</div>
</body></html>
"""

RULE = {
    "extract": {
        "fields": {
            "description_html": {
                "fallbacks": [
                    {
                        "type": "compose",
                        "parts": [
                            {
                                "type": "css_text",
                                "selector": "#model_specifications",
                                "label": "model_specifications",
                            }
                        ],
                    }
                ]
            }
        }
    }
}


class AttributeAuditTests(unittest.TestCase):
    def test_inventory_finds_radio_groups_and_tables(self) -> None:
        result = inventory_html(SAMPLE, url="https://example.test/product")

        labels = [group["label"] for group in result["groups"]]
        self.assertIn("Color", labels)
        self.assertIn("Talla", labels)
        self.assertEqual(result["summary"]["option_groups"], 2)
        self.assertEqual(result["tables"][0]["rows"], 2)
        self.assertEqual(result["tables"][0]["columns"], 3)

    def test_compare_reports_missing_and_partial_groups(self) -> None:
        inventory = inventory_html(SAMPLE, url="https://example.test/product")

        missing = compare_option_groups(inventory, "")
        self.assertEqual({item["group"] for item in missing}, {"Color", "Talla"})
        self.assertTrue(all(item["status"] == "missing" for item in missing))

        partial = compare_option_groups(inventory, "Color#Negro~Talla#XS-S|S-M")
        by_group = {item["group"]: item for item in partial}
        self.assertEqual(by_group["Color"]["status"], "partial")
        self.assertEqual(by_group["Color"]["missing_values"], ["Blanco"])
        self.assertEqual(by_group["Talla"]["status"], "partial")
        self.assertEqual(by_group["Talla"]["missing_values"], ["L-XL"])

    def test_parse_option_groups_keeps_escaped_values(self) -> None:
        parsed = parse_option_groups(r"Color#Negro\|Rojo|Azul~Talla#S|M")
        self.assertEqual(parsed[0]["values"], ["Negro|Rojo", "Azul"])
        self.assertEqual(parsed[1]["values"], ["S", "M"])

    def test_table_flattening_warns_for_css_text(self) -> None:
        warnings = table_flattening_warnings(RULE, SAMPLE)
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["selector"], "#model_specifications")
        self.assertEqual(warnings[0]["rows"], 2)
        self.assertEqual(warnings[0]["columns"], 3)


if __name__ == "__main__":
    unittest.main()
