from __future__ import annotations

import json
import unittest
from unittest import mock

from ecom_crawler.executor.extract import (
    ExtractedProduct,
    FieldDiagnostics,
    HtmlPage,
    apply_row_candidate,
    extract_field,
    extract_product,
    extract_rows,
)


def _page(offers: list[float]) -> HtmlPage:
    payload = {
        "@context": "https://schema.org",
        "@type": "Product",
        "name": "Example Pack",
        "image": "https://example.test/pack.jpg",
        "offers": {"priceCurrency": "USD"},
        "hasVariant": [{"offers": {"price": price}} for price in offers],
    }
    body = (
        "<html><head><script type='application/ld+json'>"
        + json.dumps(payload)
        + "</script></head><body></body></html>"
    )
    return HtmlPage(body, "https://example.test/products/pack")


class JsonLdTakeTests(unittest.TestCase):
    def _plan(self, take: str) -> dict:
        return {
            "site": {"locale": "en-US"},
            "extract": {
                "fields": {
                    "name": {
                        "fallbacks": [
                            {"type": "json_ld", "path": "name", "label": "name"}
                        ]
                    },
                    "price.amount": {
                        "fallbacks": [
                            {
                                "type": "json_ld",
                                "path": "hasVariant.offers.price",
                                "label": "first_variant",
                                "take": take,
                            }
                        ]
                    },
                    "price.currency": {
                        "fallbacks": [
                            {
                                "type": "json_ld",
                                "path": "offers.priceCurrency",
                                "label": "currency",
                            }
                        ]
                    },
                    "primary_image_url": {
                        "fallbacks": [
                            {
                                "type": "json_ld",
                                "path": "image",
                                "label": "image",
                            }
                        ]
                    },
                }
            },
        }

    def test_first_positive_skips_zero_and_keeps_order(self) -> None:
        product = extract_product(_page([0, 25, 19]), self._plan("first_positive"))
        self.assertEqual(product.values["price.amount"], 25)

    def test_min_positive_keeps_existing_minimum_behavior(self) -> None:
        product = extract_product(_page([0, 25, 19]), self._plan("min_positive"))
        self.assertEqual(product.values["price.amount"], 19)


class OptionGroupPlaceholderTests(unittest.TestCase):
    HTML = """
    <html><body>
      <div id="options">
        <div class="option">
          <label>Top</label>
          <select name="top">
            <option value="NULL_" selected>Select First:</option>
            <option value="V0">-- Select --</option>
            <option value="V1">Ceramic: Matt Arenaria Brown</option>
            <option value="V2" disabled>Ceramic: Discontinued</option>
          </select>
        </div>
        <div class="option">
          <label>Frame</label>
          <select name="frame">
            <option value="NULL_">Select:</option>
          </select>
        </div>
        <div class="option">
          <label>Size</label>
          <select name="size">
            <option value="">Small</option>
            <option value="M">Medium</option>
          </select>
        </div>
        <div class="option">
          <label>Finish</label>
          <select name="finish">
            <option value="DEFAULT">Oak</option>
            <option>Select a finish</option>
            <option>Walnut</option>
          </select>
        </div>
        <div class="option">
          <label>Engraving</label>
          <select name="engraving">
            <option value="none">None</option>
            <option value="name">Name</option>
          </select>
        </div>
      </div>
    </body></html>
    """

    def _plan(self, options: dict | None = None) -> dict:
        plan = {
            "site": {"locale": "en-GB"},
            "extract": {
                "fields": {
                    "options": {
                        "fallbacks": [
                            {
                                "type": "option_groups",
                                "group_selector": "#options .option",
                                "label": "option_groups",
                            }
                        ]
                    }
                }
            },
        }
        if options is not None:
            plan["normalize"] = {"options": options}
        return plan

    def _product(self, options: dict | None = None):
        return extract_product(
            HtmlPage(self.HTML, "https://example.test/products/table"),
            self._plan(options),
        )

    def test_placeholder_prompts_and_disabled_options_are_removed(self) -> None:
        product = self._product()
        self.assertEqual(
            product.values["options"],
            "Top#Ceramic: Matt Arenaria Brown~Size#Small|Medium"
            "~Finish#Oak|Walnut~Engraving#None|Name",
        )

    def test_disabling_placeholder_filter_keeps_prompt_labels(self) -> None:
        product = self._product({"exclude_placeholders": False})
        self.assertEqual(
            product.values["options"],
            "Top#Select First:|-- Select --|Ceramic: Matt Arenaria Brown"
            "~Frame#Select:~Size#Small|Medium~Finish#Oak|Select a finish|Walnut"
            "~Engraving#None|Name",
        )

    def test_custom_placeholder_values_and_texts_are_applied(self) -> None:
        product = self._product(
            {
                "placeholder_values": ["DEFAULT"],
                "placeholder_texts": ["Select a finish"],
            }
        )
        self.assertNotIn("Oak", product.values["options"])
        self.assertNotIn("Select a finish", product.values["options"])
        self.assertIn("Walnut", product.values["options"])

    def test_addition_container_is_a_separate_option_source(self) -> None:
        html = """
        <html><body>
          <div id="options">
            <div class="option">
              <label>Size</label>
              <select name="size">
                <option value="">Small</option>
                <option value="M">Medium</option>
              </select>
            </div>
          </div>
          <div id="additions">
            <div class="addition">
              <label>Frame</label>
              <select name="additionv[1954]">
                <option value="">Select:</option>
                <option value="56504">Metal: White</option>
                <option value="56518">Metal: Glossy Black:&nbsp; + &pound;35.00</option>
                <option value="56519">Metal: Gold:&nbsp; + &pound;1,132.00</option>
              </select>
            </div>
          </div>
        </body></html>
        """
        plan = self._plan()
        plan["extract"]["fields"]["options"]["fallbacks"][0]["group_selector"] = (
            "#options .option, #additions .addition"
        )
        product = extract_product(
            HtmlPage(html, "https://example.test/products/table"), plan
        )
        self.assertEqual(
            product.values["options"],
            "Size#Small|Medium~Frame#Metal: White|Metal: Glossy Black|Metal: Gold",
        )


class JsonLdProductSelectionTests(unittest.TestCase):
    @staticmethod
    def _page(*nodes: dict) -> HtmlPage:
        scripts = "".join(
            "<script type='application/ld+json'>" + json.dumps(node) + "</script>"
            for node in nodes
        )
        return HtmlPage(
            "<html><head><link rel='canonical' href='/products/pack'>"
            f"{scripts}</head><body><h1>DOM Pack</h1></body></html>",
            "https://example.test/products/pack",
        )

    def test_page_product_wins_in_either_order(self) -> None:
        pack = {
            "@type": "Product", "name": "Pack", "sku": "PACK",
            "url": "/products/pack", "offers": {"price": 25, "priceCurrency": "USD"},
        }
        related = {
            "@type": "Product", "name": "Related", "sku": "RELATED",
            "url": "/products/related", "offers": {"price": 12, "priceCurrency": "USD"},
        }
        for nodes in ((related, pack), (pack, related)):
            with self.subTest(first=nodes[0]["sku"]):
                self.assertEqual(self._page(*nodes).json_ld_product(), pack)

    def test_ambiguous_products_use_dom_fallback(self) -> None:
        nodes = [
            {"@type": "Product", "name": sku, "sku": sku, "offers": {"price": 25}}
            for sku in ("PACK", "RELATED")
        ]
        hit = extract_field(
            self._page(*nodes), "name",
            {"fallbacks": [
                {"type": "json_ld", "path": "name"},
                {"type": "css_text", "selector": "h1"},
            ]},
            {"site": {}},
        )
        assert hit is not None
        self.assertEqual((hit.value, hit.source), ("DOM Pack", "css_text"))

    def test_main_entity_reference_links_a_variant_to_its_group(self) -> None:
        related = {
            "@type": "ProductGroup", "@id": "#related-group",
            "hasVariant": [{"@type": "Product", "sku": "UNRELATED"}],
        }
        variant = {"@type": "Product", "@id": "#pack", "sku": "PACK"}
        group = {
            "@type": "ProductGroup", "@id": "#pack-group",
            "hasVariant": [{"@id": "#pack"}],
        }
        page_node = {
            "@type": "WebPage", "@id": "/products/pack#page",
            "mainEntity": {"@id": "#pack"},
        }
        page = self._page({"@graph": [related, page_node, group, variant]})
        self.assertEqual(page.json_ld_product(), variant)
        self.assertEqual(page.json_ld_group(), {**group, "hasVariant": [variant]})

    def test_out_of_scope_canonical_cannot_select_a_foreign_market_product(self) -> None:
        node = {"@type": "Product", "sku": "DE-PACK", "url": "/de/pack"}
        body = (
            '<link rel="canonical" href="/de/pack">'
            '<script type="application/ld+json">' + json.dumps(node) + '</script>'
            '<h1>French Pack</h1>'
        )
        page = HtmlPage(body, "https://example.test/fr/pack")
        plan = {"site": {"allowed_path_prefixes": ["/fr/"]}}
        hit = extract_field(page, "name", {"fallbacks": [
            {"type": "json_ld", "path": "sku"},
            {"type": "css_text", "selector": "h1"},
        ]}, plan)
        assert hit is not None
        self.assertEqual((hit.value, hit.source), ("French Pack", "css_text"))

    def test_offer_product_wins_over_name_only_widget(self) -> None:
        widget = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Example Shop",
            "image": "https://example.test/avatar.jpg",
        }
        product = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Example Pack",
            "image": "https://example.test/pack.jpg",
            "offers": {"price": "1.75", "priceCurrency": "GBP"},
        }
        chosen = self._page(widget, product).json_ld_product()
        assert chosen is not None
        self.assertEqual(chosen["name"], "Example Pack")
        self.assertEqual(chosen["image"], "https://example.test/pack.jpg")

    def test_identity_product_wins_when_offer_is_absent(self) -> None:
        widget = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Example Shop",
        }
        product = {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Example Pack",
            "sku": "PACK-1",
        }
        chosen = self._page(widget, product).json_ld_product()
        assert chosen is not None
        self.assertEqual(chosen["name"], "Example Pack")


class JsonLdOfferBindingTests(unittest.TestCase):
    @staticmethod
    def _plan(currency: str = "") -> dict:
        return {
            "site": {"currency": currency},
            "extract": {"fields": {
                "price.currency": {"fallbacks": [
                    {"type": "json_ld", "path": "offers.priceCurrency"},
                ]},
                "price.amount": {"fallbacks": [
                    {"type": "json_ld", "path": "offers.price", "take": "min_positive"},
                ]},
            }},
        }

    @staticmethod
    def _page(*offers: dict) -> HtmlPage:
        return JsonLdProductSelectionTests._page({"@type": "Product", "offers": list(offers)})

    def test_multiple_currencies_choose_one_offer_in_target_market(self) -> None:
        page = self._page(
            {"price": "25", "priceCurrency": "USD"},
            {"price": "19", "priceCurrency": "EUR"},
        )
        for currency, amount in (("USD", 25), ("EUR", 19)):
            with self.subTest(currency=currency):
                plan = self._plan(currency)
                product = extract_product(page, plan)
                self.assertEqual((product.price_amount, product.price_currency), (amount, currency))
                hit = extract_field(page, "price.currency", plan["extract"]["fields"]["price.currency"], plan)
                assert hit is not None
                self.assertEqual(hit.value, currency)

    def test_multiple_currencies_without_matching_market_have_no_price(self) -> None:
        page = self._page(
            {"price": "25", "priceCurrency": "USD"},
            {"price": "19", "priceCurrency": "EUR"},
        )
        for currency in ("", "GBP"):
            with self.subTest(currency=currency):
                product = extract_product(page, self._plan(currency))
                self.assertIsNone(product.price_amount)
                self.assertEqual(product.price_currency, "")

    def test_explicit_region_selects_between_offers_in_the_same_currency(self) -> None:
        page = self._page(
            {"price": 19, "priceCurrency": "EUR", "eligibleRegion": "DE"},
            {"price": 25, "priceCurrency": "EUR", "eligibleRegion": {"addressCountry": "FR"}},
            {"price": 15, "priceCurrency": "EUR", "ineligibleRegion": ["FR"]},
        )
        plan = self._plan("EUR")
        plan["site"]["market"] = "FR"
        product = extract_product(page, plan)
        self.assertEqual((product.price_amount, product.price_currency), (25, "EUR"))

    def test_nested_price_specification_binds_currency_unit_and_tax_basis(self) -> None:
        page = self._page({
            "priceCurrency": "USD",
            "priceSpecification": [
                {"price": 10, "priceCurrency": "EUR", "priceType": "https://schema.org/StrikethroughPrice"},
                {
                    "price": 19, "priceCurrency": "EUR", "valueAddedTaxIncluded": False,
                    "referenceQuantity": {"value": 2, "unitCode": "KGM"},
                },
            ],
        })
        plan = self._plan("EUR")
        amount = plan["extract"]["fields"]["price.amount"]["fallbacks"][0]
        amount["path"] = "offers.priceSpecification.price"
        product = extract_product(page, plan)
        self.assertEqual((product.price_amount, product.price_currency), (19, "EUR"))
        quote = product.extras["price.amount"]["json_ld_quote"]
        self.assertEqual(quote["path"], ("offers", 0, "priceSpecification", 1, "price"))
        self.assertEqual(quote["unit"], {"value": "2", "unitCode": "KGM"})
        self.assertEqual(product.extras["price.amount"]["basis"], "exclusive")

    def test_zero_quote_in_another_currency_still_requires_market_evidence(self) -> None:
        page = self._page(
            {"price": 25, "priceCurrency": "USD"},
            {"price": 0, "priceCurrency": "EUR"},
        )
        self.assertIsNone(extract_product(page, self._plan()).price_amount)
        self.assertEqual(extract_product(page, self._plan("USD")).price_amount, 25)

    def test_minimum_does_not_compare_incompatible_units(self) -> None:
        page = self._page(
            {"price": 25, "priceCurrency": "USD", "unitText": "lb"},
            {"price": 19, "priceCurrency": "USD", "unitText": "box"},
        )
        product = extract_product(page, self._plan("USD"))
        self.assertIsNone(product.price_amount)

    def test_unknown_currency_with_multiple_offers_uses_dom_pair(self) -> None:
        body = """
        <script type="application/ld+json">
        {"@type":"Product","offers":[{"price":9},{"price":25,"priceCurrency":"USD"}]}
        </script>
        <p class="price">17</p><p class="currency">EUR</p>
        """
        page = HtmlPage(body, "https://example.test/products/pack")
        plan = self._plan("EUR")
        fields = plan["extract"]["fields"]
        fields["price.amount"]["fallbacks"].append({"type": "css_text", "selector": ".price"})
        fields["price.currency"]["fallbacks"].append({"type": "css_text", "selector": ".currency"})
        product = extract_product(page, plan)
        self.assertEqual((product.price_amount, product.price_currency), (17, "EUR"))
        self.assertEqual(product.sources, {"price.amount": "css_text", "price.currency": "css_text"})

    def test_trace_explains_quote_fallback_without_changing_product(self) -> None:
        page = HtmlPage(
            '<script type="application/ld+json">'
            '{"@type":"Product","offers":[{"price":25,"priceCurrency":"USD"},'
            '{"price":19,"priceCurrency":"EUR"}]}</script>'
            '<p class="price">17</p><p class="currency">EUR</p>',
            "https://example.test/products/pack",
        )
        plan = self._plan()
        fields = plan["extract"]["fields"]
        fields["price.amount"]["fallbacks"].append({"type": "css_text", "selector": ".price"})
        fields["price.currency"]["fallbacks"].append({"type": "css_text", "selector": ".currency"})
        traced = FieldDiagnostics(show_values=True)
        self.assertEqual(extract_product(page, plan, diagnostics=traced), extract_product(page, plan))
        self.assertEqual(
            [(item.matches, item.status) for item in traced.candidates["price.amount"]],
            [(2, "ambiguous_offer_currency"), (1, "selected")],
        )
        self.assertEqual(
            [item.status for item in traced.candidates["price.currency"]],
            ["ambiguous_offer_currency", "selected"],
        )

    def test_currency_fallback_cannot_override_a_bound_quote(self) -> None:
        page = self._page({"price": 25, "priceCurrency": "USD"})
        plan = self._plan("USD")
        plan["extract"]["fields"]["price.currency"]["fallbacks"].insert(
            0, {"type": "constant", "value": "EUR"},
        )
        product = extract_product(page, plan)
        self.assertEqual((product.price_amount, product.price_currency), (25, "USD"))
        self.assertEqual(product.sources["price.currency"], "json_ld")


class ProductGroupJsonLdTests(unittest.TestCase):
    def _plan(self) -> dict:
        return {
            "site": {"locale": "en-GB"},
            "extract": {
                "fields": {
                    "name": {
                        "fallbacks": [
                            {"type": "json_ld", "path": "name", "label": "name"}
                        ]
                    },
                    "price.amount": {
                        "fallbacks": [
                            {
                                "type": "json_ld",
                                "path": "hasVariant.offers.price",
                                "label": "variant_min",
                                "take": "min_positive",
                            }
                        ]
                    },
                    "price.currency": {
                        "fallbacks": [
                            {
                                "type": "json_ld",
                                "path": "hasVariant.0.offers.priceCurrency",
                                "label": "variant_currency",
                            }
                        ]
                    },
                    "primary_image_url": {
                        "fallbacks": [
                            {
                                "type": "json_ld",
                                "path": "image",
                                "label": "image",
                            }
                        ]
                    },
                }
            },
        }

    def test_group_variant_min_price_and_currency(self) -> None:
        group = {
            "@context": "https://schema.org",
            "@type": "ProductGroup",
            "name": "Brandon Sofa",
            "image": "https://example.test/sofa.jpg",
            "brand": {"@type": "Brand", "name": "Sits"},
            "hasVariant": [
                {
                    "@type": "Product",
                    "name": "Brandon Sofa",
                    "offers": {"price": "1232.00", "priceCurrency": "GBP"},
                },
                {
                    "@type": "Product",
                    "name": "Brandon Sofa",
                    "offers": {"price": "858.00", "priceCurrency": "GBP"},
                },
            ],
        }
        body = (
            "<html><head><script type='application/ld+json'>"
            + json.dumps(group)
            + "</script></head><body></body></html>"
        )
        product = extract_product(
            HtmlPage(body, "https://example.test/sofas/brandon"),
            self._plan(),
        )
        self.assertEqual(product.values["name"], "Brandon Sofa")
        self.assertEqual(product.values["price.amount"], 858)
        self.assertEqual(product.values["price.currency"], "GBP")

    def test_group_currency_path_follows_the_selected_variant(self) -> None:
        group = {
            "@type": "ProductGroup", "name": "Sofa",
            "hasVariant": [
                {"@type": "Product", "offers": {"price": 25, "priceCurrency": "USD"}},
                {"@type": "Product", "offers": {"price": 19, "priceCurrency": "EUR"}},
            ],
        }
        plan = self._plan()
        plan["site"]["currency"] = "EUR"
        product = extract_product(JsonLdProductSelectionTests._page(group), plan)
        self.assertEqual((product.price_amount, product.price_currency), (19, "EUR"))

    def test_iso_8859_1_json_ld_script_is_readable(self) -> None:
        name = "Café" + "\x92" + "s Chair"
        payload = (
            '{"@context":"https://schema.org","@type":"Product",'
            '"name":"'
            + name
            + '","image":"https://example.test/chair.jpg",'
            '"offers":{"price":"19.00","priceCurrency":"GBP"}}'
        )
        body = (
            "<html><head><meta charset='iso-8859-1'>"
            "<script type='application/ld+json'>"
            + payload
            + "</script></head><body><h1>"
            + name
            + "</h1></body></html>"
        ).encode("latin-1")
        page = HtmlPage(body, "https://example.test/products/chair")
        product = page.json_ld_product()
        assert product is not None
        self.assertEqual(product["name"], name)
        self.assertEqual(page.first("h1").text_content(), name)


class ComposeDescriptionTests(unittest.TestCase):
    HTML = """
    <html><head>
      <meta itemprop="description" content="100% coton">
    </head><body>
      <div id="tabs-1">
        <p>Soft cotton fabric for dresses and skirts.</p>
        <span class="promo">REDUCTION 20</span>
      </div>
      <ul class="feature-list">
        <li><span>Compositions: </span>80% coton 20% viscose</li>
        <li><span>Poids: </span>500g/m</li>
      </ul>
      <div id="tabs-2">
        <ul class="feature-list">
          <li><span>Compositions: </span>80% coton 20% viscose</li>
          <li><span>Poids: </span>500g/m</li>
        </ul>
      </div>
    </body></html>
    """

    def _plan(self, *, compose: bool) -> dict:
        description = {
            "fallbacks": [
                {
                    "type": "compose",
                    "label": "description_blocks",
                    "parts": [
                        {
                            "type": "css_html",
                            "selector": "#tabs-1",
                            "exclude_selectors": [".promo"],
                        },
                        {"type": "css_html", "selector": "ul.feature-list"},
                        {"type": "css_html", "selector": "#tabs-2"},
                    ],
                },
                {
                    "type": "css_attr",
                    "selector": 'meta[itemprop="description"]',
                    "attr": "content",
                    "label": "microdata_description",
                },
            ],
            "audit": {
                "blocks": [
                    {
                        "selector": "#tabs-1",
                        "label": "narrative",
                        "exclude_selectors": [".promo"],
                    },
                    {"selector": "ul.feature-list", "label": "specs"},
                    {"selector": "#tabs-2", "label": "spec_tab"},
                ]
            },
        }
        if not compose:
            description["fallbacks"] = description["fallbacks"][1:]
        return {
            "site": {"locale": "fr-FR"},
            "extract": {
                "fields": {
                    "name": {
                        "fallbacks": [{"type": "constant", "value": "Fabric"}]
                    },
                    "price.amount": {
                        "fallbacks": [{"type": "constant", "value": 10}]
                    },
                    "price.currency": {
                        "fallbacks": [{"type": "constant", "value": "EUR"}]
                    },
                    "primary_image_url": {
                        "fallbacks": [{"type": "constant", "value": "https://x.test/a.jpg"}]
                    },
                    "source_url": {
                        "fallbacks": [{"type": "constant", "value": "https://x.test/p"}]
                    },
                    "description_html": description,
                }
            },
        }

    def test_compose_merges_narrative_and_specs_without_promo(self) -> None:
        product = extract_product(
            HtmlPage(self.HTML, "https://x.test/p"), self._plan(compose=True)
        )
        description = product.values["description_html"]
        self.assertIn("Soft cotton fabric", description)
        self.assertIn("80% coton 20% viscose", description)
        self.assertIn("500g/m", description)
        self.assertNotIn("REDUCTION", description)
        self.assertEqual(product.description_status, "complete")
        self.assertEqual(product.extras["description_html"]["audit"]["missing_blocks"], [])

    def test_audit_flags_blocks_when_only_microdata_is_used(self) -> None:
        product = extract_product(
            HtmlPage(self.HTML, "https://x.test/p"), self._plan(compose=False)
        )
        self.assertEqual(product.values["description_html"], "<p>100% coton</p>")
        self.assertEqual(product.description_status, "partial")
        self.assertEqual(
            product.missing_reasons["description_html"],
            "DESCRIPTION_BLOCKS_MISSING",
        )
        self.assertIn(
            "specs",
            product.extras["description_html"]["audit"]["missing_blocks"],
        )


class XPathExtractorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = {"site": {"name": "Example", "locale": "en-US"}}

    def test_breadcrumb_uses_xpath_union_and_excludes_home(self) -> None:
        page = HtmlPage(
            '<nav class="breadcrumb">'
            "<a>Home</a><a>Toys</a><span>Outdoor</span><span>Product</span>"
            "</nav>",
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "breadcrumb",
                    "selector": {
                        "xpath": (
                            "//nav[contains(@class,'breadcrumb')]//a"
                            " | //nav[contains(@class,'breadcrumb')]//span"
                        )
                    },
                    "drop_last": True,
                    "exclude": ["Home"],
                }
            ]
        }
        hit = extract_field(page, "category", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "Outdoor")

    def test_xpath_text_strips_site_suffix(self) -> None:
        page = HtmlPage("<h1>Widget - Example</h1>", "https://example.test/p")
        field = {
            "fallbacks": [
                {
                    "type": "xpath_text",
                    "xpath": "//h1",
                    "strip_site_suffix": True,
                }
            ]
        }
        hit = extract_field(page, "name", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "Widget")

    def test_xpath_text_accepts_string_result(self) -> None:
        page = HtmlPage("<h1>Widget</h1>", "https://example.test/p")
        field = {
            "fallbacks": [
                {
                    "type": "xpath_text",
                    "xpath": "string(//h1)",
                }
            ]
        }
        hit = extract_field(page, "name", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "Widget")

    def test_xpath_attr_resolves_absolute_url(self) -> None:
        page = HtmlPage(
            '<meta property="og:image" content="/img/a.jpg">',
            "https://example.test/p/1",
        )
        field = {
            "fallbacks": [
                {
                    "type": "xpath_attr",
                    "xpath": '//meta[@property="og:image"]',
                    "attr": "content",
                    "absolute": True,
                }
            ]
        }
        hit = extract_field(page, "primary_image_url", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "https://example.test/img/a.jpg")

    def test_xpath_html_applies_xpath_excludes(self) -> None:
        page = HtmlPage(
            '<div id="desc"><p>Hello</p><span class="promo">Sale</span></div>',
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "xpath_html",
                    "xpath": '//div[@id="desc"]',
                    "exclude_selectors": [
                        {"xpath": './/span[contains(@class,"promo")]'}
                    ],
                }
            ]
        }
        hit = extract_field(page, "description_html", field, self.plan)
        assert hit is not None
        self.assertIn("Hello", hit.value)
        self.assertNotIn("Sale", hit.value)

    def test_compose_part_accepts_xpath_html(self) -> None:
        page = HtmlPage(
            '<div id="narrative"><p>Main copy</p></div>'
            '<div id="specs"><table><tr><td>500g</td></tr></table></div>',
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "compose",
                    "parts": [
                        {"type": "xpath_html", "xpath": '//div[@id="narrative"]'},
                        {"type": "xpath_html", "xpath": '//div[@id="specs"]'},
                    ],
                }
            ]
        }
        hit = extract_field(page, "description_html", field, self.plan)
        assert hit is not None
        self.assertIn("Main copy", hit.value)
        self.assertIn("500g", hit.value)

    def test_option_groups_read_aria_label_when_text_is_missing(self) -> None:
        page = HtmlPage(
            '<div class="colors" role="radiogroup" aria-label="Color">'
            '<div role="radio" aria-label="Negro"></div>'
            '<div role="radio" aria-label="Blanco"></div></div>',
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "option_groups",
                    "group_selector": {"xpath": "//div[@class='colors']"},
                    "radio_selector": {
                        "xpath": ".//div[@role='radio']"
                    },
                }
            ]
        }
        hit = extract_field(page, "options", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "Color#Negro|Blanco")

    def test_option_groups_accept_xpath_selectors(self) -> None:
        page = HtmlPage(
            '<div class="option"><label>Size</label>'
            "<select><option>S</option><option>M</option></select></div>",
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "option_groups",
                    "group_selector": {
                        "xpath": "//div[contains(@class,'option')]"
                    },
                    "label_selector": {"xpath": "./label"},
                    "option_selector": {"xpath": "./select/option"},
                }
            ]
        }
        hit = extract_field(page, "options", field, self.plan)
        assert hit is not None
        self.assertIn("Size", hit.value)
        self.assertIn("M", hit.value)


class CategoryFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = {"site": {"name": "Example", "locale": "en-US"}}
        self.field = {
            "fallbacks": [
                {
                    "type": "breadcrumb",
                    "selector": {
                        "xpath": "//nav[contains(@class,'breadcrumb')]//a"
                    },
                    "drop_last": True,
                },
                {"type": "json_ld", "path": "category"},
            ]
        }

    def test_category_falls_back_to_json_ld_when_breadcrumb_is_missing(self) -> None:
        payload = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Widget",
                "category": "JSON Toys",
            }
        )
        page = HtmlPage(
            "<html><head><script type='application/ld+json'>"
            + payload
            + "</script></head><body><h1>Widget</h1></body></html>",
            "https://example.test/p",
        )
        hit = extract_field(page, "category", self.field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "JSON Toys")

    def test_category_with_only_home_and_product_falls_back_to_json_ld(self) -> None:
        payload = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Widget",
                "category": "JSON Toys",
            }
        )
        page = HtmlPage(
            "<html><head><script type='application/ld+json'>"
            + payload
            + "</script></head><body>"
            '<nav class="breadcrumb"><a>Home</a><a>Widget</a></nav>'
            "</body></html>",
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "breadcrumb",
                    "selector": {
                        "xpath": "//nav[contains(@class,'breadcrumb')]//a"
                    },
                    "drop_last": True,
                    "exclude": ["Home"],
                },
                {"type": "json_ld", "path": "category"},
            ]
        }
        hit = extract_field(page, "category", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "JSON Toys")

    def test_category_breadcrumb_wins_when_both_sources_exist(self) -> None:
        payload = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Widget",
                "category": "JSON Toys",
            }
        )
        page = HtmlPage(
            "<html><head><script type='application/ld+json'>"
            + payload
            + "</script></head><body>"
            '<nav class="breadcrumb"><a>Home</a><a>Toys</a>'
            "<a>Widget</a></nav></body></html>",
            "https://example.test/p",
        )
        hit = extract_field(page, "category", self.field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "Toys")

    def test_category_is_none_when_all_fallbacks_miss(self) -> None:
        page = HtmlPage(
            "<html><body><h1>Widget</h1></body></html>",
            "https://example.test/p",
        )
        self.assertIsNone(extract_field(page, "category", self.field, self.plan))


class FieldFallbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = {"site": {"name": "Example", "locale": "en-US"}}

    def test_empty_image_source_falls_back_to_next_rule(self) -> None:
        payload = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": "Widget",
                "image": "https://cdn.example.test/widget.jpg",
            }
        )
        page = HtmlPage(
            '<html><head><meta property="og:image" content="">'
            "<script type='application/ld+json'>"
            + payload
            + "</script></head><body><h1>Widget</h1></body></html>",
            "https://example.test/p",
        )
        field = {
            "fallbacks": [
                {
                    "type": "css_attr",
                    "selector": 'meta[property="og:image"]',
                    "attr": "content",
                    "absolute": True,
                    "label": "og_image",
                },
                {"type": "json_ld", "path": "image", "label": "json_ld_image"},
            ]
        }
        hit = extract_field(page, "primary_image_url", field, self.plan)
        assert hit is not None
        self.assertEqual(hit.value, "https://cdn.example.test/widget.jpg")
        self.assertEqual(hit.source, "json_ld_image")


class EmbeddedJsonExtractionTests(unittest.TestCase):
    @staticmethod
    def _page(payload: object, *, extra_head: str = "", body: str = "") -> HtmlPage:
        raw = payload if isinstance(payload, str) else json.dumps(payload)
        return HtmlPage(
            "<html><head>"
            f'<script id="__NEXT_DATA__" type="application/json">{raw}</script>'
            f"{extra_head}</head><body>{body}</body></html>",
            "https://example.test/products/pack",
        )

    @staticmethod
    def _field(fallback: dict, *rest: dict) -> dict:
        return {"fallbacks": [fallback, *rest]}

    def test_scalar_list_and_field_types(self) -> None:
        payload = {
            "page": {
                "product": {
                    "title": "  Sample   Pack  ",
                    "brandName": "Acme",
                    "category": ["Toys", "Games"],
                    "description": "<p>Hello <iframe>bad()</iframe><strong>world</strong></p>",
                    "source": "/products/pack?from=json",
                    "image": "/img/pack.jpg",
                    "offers": [
                        {"price": "25.00", "currency": "usd"},
                        {"price": 19.5, "currency": "USD"},
                    ],
                }
            }
        }
        selector = 'script#__NEXT_DATA__'
        fields = {
            "name": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.title", "label": "next_name",
            }),
            "brand": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.brandName", "label": "next_brand",
            }),
            "category": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.category", "label": "next_category",
            }),
            "description_html": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.description", "label": "next_description",
                "description_status": "complete",
            }),
            "primary_image_url": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.image", "label": "next_image",
            }),
            "source_url": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.source", "label": "next_source",
            }),
            "price.amount": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.offers.price", "take": "min_positive",
                "label": "next_price",
            }),
            "price.currency": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "page.product.offers.currency", "label": "next_currency",
            }),
        }
        plan = {
            "site": {"locale": "en-US", "currency": "USD"},
            "extract": {"fields": fields},
        }
        page = self._page(payload)
        diagnostics = FieldDiagnostics(show_values=True)
        product = extract_product(page, plan, diagnostics=diagnostics)
        self.assertEqual(
            product,
            extract_product(page, plan),
        )
        self.assertEqual(product.values["name"], "Sample Pack")
        self.assertEqual(product.values["brand"], "Acme")
        self.assertEqual(product.values["category"], "Toys")
        self.assertIn("<strong>world</strong>", product.values["description_html"])
        self.assertNotIn("bad()", product.values["description_html"])
        self.assertEqual(product.values["primary_image_url"], "https://example.test/img/pack.jpg")
        self.assertEqual(product.values["source_url"], "https://example.test/products/pack?from=json")
        self.assertEqual((product.price_amount, product.price_currency), (19.5, "USD"))
        self.assertEqual(
            product.sources,
            {
                "name": "next_name",
                "brand": "next_brand",
                "category": "next_category",
                "description_html": "next_description",
                "primary_image_url": "next_image",
                "source_url": "next_source",
                "price.amount": "next_price",
                "price.currency": "next_currency",
            },
        )
        quote = product.extras["price.amount"]["embedded_json_quote"]
        self.assertEqual(quote["path"], ("page", "product", "offers", 1, "price"))
        self.assertEqual(quote["currency"], "USD")
        prices = diagnostics.candidates["price.amount"]
        self.assertEqual([(item.matches, item.status) for item in prices], [(2, "selected")])
        self.assertEqual(diagnostics.candidates["name"][0].before, "Sample Pack")
        self.assertEqual(diagnostics.candidates["name"][0].status, "selected")

    def test_site_currency_filters_quotes_and_binds_currency(self) -> None:
        payload = {
            "product": {
                "offers": [
                    {"price": 25, "currency": "USD"},
                    {"price": 19, "currency": "EUR"},
                    {"price": 0, "currency": "EUR"},
                ]
            }
        }
        fields = {
            "price.amount": self._field({
                "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                "path": "product.offers.price", "take": "min_positive",
                "label": "next_price",
            }),
            "price.currency": self._field({
                "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                "path": "product.offers.currency", "label": "next_currency",
            }),
        }
        plan = {
            "site": {"locale": "en-US", "currency": "EUR"},
            "extract": {"fields": fields},
        }
        diagnostics = FieldDiagnostics(show_values=True)
        product = extract_product(self._page(payload), plan, diagnostics=diagnostics)
        self.assertEqual((product.price_amount, product.price_currency), (19, "EUR"))
        quote = product.extras["price.amount"]["embedded_json_quote"]
        self.assertEqual(quote["path"], ("product", "offers", 1, "price"))
        self.assertEqual(quote["currency"], "EUR")
        self.assertEqual(
            [item.status for item in diagnostics.candidates["price.currency"]],
            ["selected"],
        )

    def test_ambiguous_currencies_do_not_compare_across_markets(self) -> None:
        payload = {
            "product": {
                "offers": [
                    {"price": 25, "currency": "USD"},
                    {"price": 19, "currency": "EUR"},
                ]
            }
        }
        page = self._page(
            payload,
            body='<p class="price">17</p><p class="currency">EUR</p>',
        )
        plan = {
            "site": {"currency": ""},
            "extract": {
                "fields": {
                    "price.amount": self._field(
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.offers.price", "take": "min_positive",
                            "label": "next_price",
                        },
                        {"type": "css_text", "selector": ".price", "label": "dom_price"},
                    ),
                    "price.currency": self._field({
                        "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                        "path": "product.offers.currency", "label": "next_currency",
                    }, {"type": "css_text", "selector": ".currency", "label": "dom_currency"}),
                }
            },
        }
        diagnostics = FieldDiagnostics()
        product = extract_product(page, plan, diagnostics=diagnostics)
        self.assertEqual((product.price_amount, product.price_currency), (17, "EUR"))
        self.assertEqual(product.sources["price.amount"], "dom_price")
        self.assertEqual(
            [item.status for item in diagnostics.candidates["price.amount"]],
            ["ambiguous_offer_currency", "selected"],
        )
        self.assertEqual(
            [item.status for item in diagnostics.candidates["price.currency"]],
            ["ambiguous_offer_currency", "selected"],
        )

    def test_site_currency_mismatch_falls_back_to_dom(self) -> None:
        payload = {"product": {"offers": [{"price": 25, "currency": "USD"}]}}
        page = self._page(
            payload,
            body='<p class="price">17</p><p class="currency">EUR</p>',
        )
        plan = {
            "site": {"currency": "EUR"},
            "extract": {
                "fields": {
                    "price.amount": self._field(
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.offers.price", "take": "min_positive",
                            "label": "next_price",
                        },
                        {"type": "css_text", "selector": ".price", "label": "dom_price"},
                    ),
                    "price.currency": self._field(
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.offers.currency", "label": "next_currency",
                        },
                        {"type": "css_text", "selector": ".currency", "label": "dom_currency"},
                    ),
                }
            },
        }
        diagnostics = FieldDiagnostics()
        product = extract_product(page, plan, diagnostics=diagnostics)
        self.assertEqual((product.price_amount, product.price_currency), (17, "EUR"))
        self.assertEqual(
            [item.status for item in diagnostics.candidates["price.amount"]],
            ["offer_currency_mismatch", "selected"],
        )

    def test_path_selects_target_product_not_sibling_products(self) -> None:
        payload = {
            "related": {"name": "Other", "price": 5, "currency": "USD"},
            "product": {"name": "Target", "price": 25, "currency": "EUR"},
        }
        selector = 'script#__NEXT_DATA__'
        fields = {
            "name": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "product.name", "label": "target_name",
            }),
            "price.amount": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "product.price", "label": "target_price",
            }),
            "price.currency": self._field({
                "type": "embedded_json", "selector": selector,
                "path": "product.currency", "label": "target_currency",
            }),
        }
        product = extract_product(
            self._page(payload),
            {"site": {"currency": "EUR"}, "extract": {"fields": fields}},
        )
        self.assertEqual(product.values["name"], "Target")
        self.assertEqual((product.price_amount, product.price_currency), (25, "EUR"))
        self.assertEqual(product.sources["price.amount"], "target_price")

    def test_missing_path_wrong_type_and_invalid_value_continue_fallback(self) -> None:
        payload = {
            "product": {
                "name": {"nested": "bad"},
                "price": "abc",
                "currency": 123,
            }
        }
        page = self._page(
            payload,
            body='<h1>DOM Pack</h1><p class="price">17</p><p class="currency">EUR</p>',
        )
        plan = {
            "site": {"currency": "EUR"},
            "extract": {
                "fields": {
                    "name": self._field(
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.missing", "label": "missing",
                        },
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.name", "label": "wrong_type",
                        },
                        {"type": "css_text", "selector": "h1", "label": "dom_name"},
                    ),
                    "price.amount": self._field(
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.price", "label": "invalid_price",
                        },
                        {"type": "css_text", "selector": ".price", "label": "dom_price"},
                    ),
                    "price.currency": self._field(
                        {
                            "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                            "path": "product.currency", "label": "wrong_currency",
                        },
                        {"type": "css_text", "selector": ".currency", "label": "dom_currency"},
                    ),
                }
            },
        }
        diagnostics = FieldDiagnostics()
        product = extract_product(page, plan, diagnostics=diagnostics)
        self.assertEqual(product.values["name"], "DOM Pack")
        self.assertEqual((product.price_amount, product.price_currency), (17, "EUR"))
        self.assertEqual(
            [item.status for item in diagnostics.candidates["name"]],
            ["missing_path", "wrong_type", "selected"],
        )
        self.assertEqual(diagnostics.candidates["name"][0].matches, 0)
        self.assertIn(
            "invalid_value",
            [item.status for item in diagnostics.candidates["price.amount"]],
        )
        self.assertEqual(
            [item.status for item in diagnostics.candidates["price.currency"]],
            ["wrong_type", "selected"],
        )

    def test_multiple_script_blocks_selection_and_boundaries(self) -> None:
        html = (
            '<script id="other" type="application/json">{"product":{"name":"Other"}}</script>'
            '<script id="target" type="application/json">{"product":{"name":"Target"}}</script>'
            '<script id="js">window.__STATE__ = {"product":{"name":"Assignment"}}</script>'
            '<div id="box">not script</div>'
        )
        page = HtmlPage(html, "https://example.test/products/pack")
        plan = {"site": {}}

        def extract(selector, path: str = "product.name", index: int | None = None):
            fallback = {
                "type": "embedded_json", "selector": selector, "path": path,
                "label": "embedded",
            }
            if index is not None:
                fallback["index"] = index
            diagnostics = FieldDiagnostics()
            hit = extract_field(
                page, "name", {"fallbacks": [fallback]}, plan, diagnostics=diagnostics
            )
            return hit, diagnostics.candidates.get("name", [])

        hit, traces = extract('script[type="application/json"]', index=1)
        assert hit is not None
        self.assertEqual((hit.value, hit.source), ("Target", "embedded"))
        self.assertEqual((traces[0].matches, traces[0].status), (1, "selected"))

        hit, traces = extract('script[type="application/json"]', index=2)
        self.assertIsNone(hit)
        self.assertEqual((traces[0].matches, traces[0].status), (2, "index_out_of_range"))

        hit, traces = extract("script#js")
        self.assertIsNone(hit)
        self.assertEqual((traces[0].matches, traces[0].status), (1, "invalid_json"))

        hit, traces = extract("div#box")
        self.assertIsNone(hit)
        self.assertEqual((traces[0].matches, traces[0].status), (1, "not_script_node"))

        hit, traces = extract("script#missing")
        self.assertIsNone(hit)
        self.assertEqual((traces[0].matches, traces[0].status), (0, "no_match"))

    def test_malformed_json_does_not_skip_to_later_script_block(self) -> None:
        html = (
            '<script id="bad" type="application/json">{broken</script>'
            '<script id="good" type="application/json">{"product":{"name":"Good"}}</script>'
        )
        page = HtmlPage(html, "https://example.test/products/pack")
        diagnostics = FieldDiagnostics()
        hit = extract_field(
            page,
            "name",
            {"fallbacks": [{
                "type": "embedded_json",
                "selector": 'script[type="application/json"]',
                "path": "product.name",
            }]},
            {"site": {}},
            diagnostics=diagnostics,
        )
        self.assertIsNone(hit)
        self.assertEqual(
            [(item.matches, item.status) for item in diagnostics.candidates["name"]],
            [(2, "invalid_json")],
        )

    def test_strict_json_size_limit_empty_script_and_xpath_selector(self) -> None:
        for raw in ("{not-json}", '{"product":{"price":NaN}}', '{"product":{"price":Infinity}}'):
            with self.subTest(raw=raw):
                page = self._page(raw)
                diagnostics = FieldDiagnostics()
                hit = extract_field(
                    page,
                    "name",
                    {"fallbacks": [{
                        "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                        "path": "product.name",
                    }]},
                    {"site": {}},
                    diagnostics=diagnostics,
                )
                self.assertIsNone(hit)
                self.assertEqual(diagnostics.candidates["name"][0].status, "invalid_json")
        empty = HtmlPage(
            '<script id="empty" type="application/json">  </script>',
            "https://example.test/products/pack",
        )
        diagnostics = FieldDiagnostics()
        self.assertIsNone(extract_field(
            empty,
            "name",
            {"fallbacks": [{
                "type": "embedded_json", "selector": "script#empty", "path": "product.name",
            }]},
            {"site": {}},
            diagnostics=diagnostics,
        ))
        self.assertEqual(
            (diagnostics.candidates["name"][0].matches, diagnostics.candidates["name"][0].status),
            (1, "no_value"),
        )
        page = self._page(
            {"product": {"name": "Oversized value"}},
            body="<h1>DOM Pack</h1>",
        )
        diagnostics = FieldDiagnostics()
        with mock.patch("ecom_crawler.executor.extract.MAX_EMBEDDED_JSON_BYTES", 16):
            hit = extract_field(
                page,
                "name",
                {"fallbacks": [
                    {
                        "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                        "path": "product.name", "label": "embedded",
                    },
                    {"type": "css_text", "selector": "h1", "label": "dom"},
                ]},
                {"site": {}},
                diagnostics=diagnostics,
            )
        assert hit is not None
        self.assertEqual((hit.value, hit.source), ("DOM Pack", "dom"))
        self.assertEqual(
            [item.status for item in diagnostics.candidates["name"]],
            ["payload_too_large", "selected"],
        )
        xpath_page = HtmlPage(
            '<script id="data" type="application/json">{"product":{"name":"XPath Pack"}}</script>',
            "https://example.test/products/pack",
        )
        hit = extract_field(
            xpath_page,
            "name",
            {"fallbacks": [{
                "type": "embedded_json",
                "selector": {"xpath": "//script[@id='data']"},
                "path": "product.name",
            }]},
            {"site": {}},
        )
        assert hit is not None
        self.assertEqual(hit.value, "XPath Pack")

    def test_transforms_rejected_embedded_value_continues_fallback(self) -> None:
        page = self._page(
            {"product": {"name": "Related product"}},
            body="<h1>Pack</h1>",
        )
        diagnostics = FieldDiagnostics()
        hit = extract_field(
            page,
            "name",
            {"fallbacks": [
                {
                    "type": "embedded_json", "selector": 'script#__NEXT_DATA__',
                    "path": "product.name",
                    "transforms": [{"op": "reject_if", "pattern": "^Related"}],
                },
                {"type": "css_text", "selector": "h1", "label": "dom"},
            ]},
            {"site": {}},
            diagnostics=diagnostics,
        )
        assert hit is not None
        self.assertEqual(hit.value, "Pack")
        self.assertEqual(
            [item.status for item in diagnostics.candidates["name"]],
            ["transform_rejected", "selected"],
        )


class RowExtractionTests(unittest.TestCase):
    BASE = "https://example.test"

    def _plan(self, *, currency: str = "EUR") -> dict:
        return {
            "site": {
                "name": "Shop",
                "locale": "en-US",
                "currency": currency,
                "allowed_origins": [self.BASE],
                "allowed_path_prefixes": ["/"],
            },
            "scope": {"include": [], "exclude": []},
            "discovery": {
                "product_url_patterns": [r"^/products/[^/]+\.html$"],
            },
            "extract": {"fields": {}},
        }

    def _row_config(self) -> dict:
        return {
            "selector": "table.products tbody tr.item",
            "id": {
                "fallbacks": [
                    {"type": "css_text", "selector": ".sku", "label": "row_sku"}
                ]
            },
            "fields": {
                "name": {
                    "fallbacks": [
                        {"type": "css_text", "selector": ".name", "label": "card_name"}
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
        }

    def test_rows_keep_identity_link_and_quote_bound_to_each_row(self) -> None:
        html = """
        <table class="products"><tbody>
          <tr class="item"><td class="sku">SKU-A</td>
            <td><a class="product" href="/products/a.html"><span class="name">Alpha</span></a></td>
            <td class="price">10,50</td><td class="currency">EUR</td>
            <td><img src="/img/a.jpg"></td></tr>
          <tr class="item"><td class="sku">SKU-B</td>
            <td><a class="product" href="/products/b.html"><span class="name">Beta</span></a></td>
            <td></td><td></td><td><img src="/img/b.jpg"></td></tr>
          <tr class="item"><td class="currency">USD</td><td class="sku">SKU-C</td>
            <td class="price">30.00</td>
            <td><a class="product" href="/products/c.html"><span class="name">Gamma</span></a></td>
            <td><img src="/img/c.jpg"></td></tr>
          <tr class="item"><td class="sku">SKU-A2</td>
            <td><a class="product" href="/products/a.html"><span class="name">Alpha again</span></a></td>
            <td class="price">99</td><td class="currency">EUR</td></tr>
          <tr class="item"><td class="sku">SKU-N</td><td class="name">No link</td></tr>
          <tr class="item"><td class="sku">SKU-X</td>
            <td><a class="product" href="/category/other.html"><span class="name">Outside</span></a></td></tr>
        </tbody></table>
        """
        page = HtmlPage(html, f"{self.BASE}/list")
        result = extract_rows(
            page,
            self._row_config(),
            self._plan(),
            link_selector="a.product",
            collect_diagnostics=True,
        )
        self.assertEqual(result.matched, 6)
        self.assertEqual(result.stats["candidates"], 3)
        self.assertEqual(result.stats["duplicate_link"], 1)
        self.assertEqual(result.stats["missing_link"], 1)
        self.assertEqual(result.stats["out_of_scope_link"], 1)
        self.assertEqual(
            [(item.source_url, item.identity) for item in result.candidates],
            [
                (f"{self.BASE}/products/a.html", "SKU-A"),
                (f"{self.BASE}/products/b.html", "SKU-B"),
                (f"{self.BASE}/products/c.html", "SKU-C"),
            ],
        )
        first, second, third = result.candidates
        self.assertEqual(
            first.values,
            {
                "name": "Alpha",
                "price.amount": 10.5,
                "price.currency": "EUR",
                "primary_image_url": f"{self.BASE}/img/a.jpg",
            },
        )
        self.assertEqual(second.values.get("name"), "Beta")
        self.assertNotIn("price.amount", second.values)
        self.assertNotIn("price.currency", second.values)
        self.assertEqual(
            third.values,
            {
                "name": "Gamma",
                "price.amount": 30.0,
                "price.currency": "USD",
                "primary_image_url": f"{self.BASE}/img/c.jpg",
            },
        )
        self.assertEqual(
            [(item.row_index, item.status) for item in result.diagnostics],
            [
                (0, "candidate"),
                (1, "candidate"),
                (2, "candidate"),
                (3, "duplicate_link"),
                (4, "missing_link"),
                (5, "out_of_scope_link"),
            ],
        )
        self.assertEqual(
            [
                item.status
                for item in result.diagnostics[0].field_diagnostics.candidates["name"]
            ],
            ["selected"],
        )
        self.assertEqual(
            result.diagnostics[1].field_diagnostics.candidates["price.amount"][0].status,
            "no_match",
        )

    def test_xpath_row_fields_are_relative_and_transforms_apply(self) -> None:
        html = """
        <div class="row"><span class="sku">Ref: A-1</span>
          <span class="name">Row One</span>
          <a class="product" href="/products/one.html">open</a></div>
        <div class="row"><span class="sku">Ref: B-2</span>
          <span class="name">Row Two</span>
          <a class="product" href="/products/two.html">open</a></div>
        """
        page = HtmlPage(html, f"{self.BASE}/list")
        row_config = {
            "selector": "div.row",
            "id": {
                "fallbacks": [
                    {
                        "type": "xpath_text",
                        "xpath": ".//span[@class='sku']/text()",
                        "label": "row_sku",
                    }
                ],
                "transforms": [{"op": "strip_prefix", "value": "Ref: "}],
            },
            "fields": {
                "name": {
                    "fallbacks": [
                        {
                            "type": "xpath_text",
                            "xpath": ".//span[@class='name']/text()",
                            "label": "card_name",
                        }
                    ]
                }
            },
        }
        result = extract_rows(
            page,
            row_config,
            self._plan(),
            link_selector="a.product",
        )
        self.assertEqual(
            [(item.identity, item.values.get("name")) for item in result.candidates],
            [("A-1", "Row One"), ("B-2", "Row Two")],
        )

    def test_incomplete_or_invalid_row_quote_is_not_kept(self) -> None:
        html = """
        <div class="row"><a class="product" href="/products/a.html">A</a>
          <span class="price">12.00</span></div>
        <div class="row"><a class="product" href="/products/b.html">B</a>
          <span class="currency">EUR</span></div>
        <div class="row"><a class="product" href="/products/c.html">C</a>
          <span class="price">0</span><span class="currency">EUR</span></div>
        <div class="row"><a class="product" href="/products/d.html">D</a>
          <span class="price">8.00</span><span class="currency">EURO</span></div>
        """
        page = HtmlPage(html, f"{self.BASE}/list")
        row_config = {
            "selector": "div.row",
            "fields": {
                "price.amount": {
                    "fallbacks": [
                        {"type": "css_text", "selector": ".price", "label": "price"}
                    ]
                },
                "price.currency": {
                    "fallbacks": [
                        {
                            "type": "css_text",
                            "selector": ".currency",
                            "label": "currency",
                        }
                    ]
                },
            },
        }
        result = extract_rows(
            page,
            row_config,
            self._plan(),
            link_selector="a.product",
            collect_diagnostics=True,
        )
        self.assertEqual(len(result.candidates), 4)
        for candidate in result.candidates:
            self.assertNotIn("price.amount", candidate.values)
            self.assertNotIn("price.currency", candidate.values)
        statuses = [
            item.field_diagnostics.candidates.get("price.amount", [None])[0].status
            if item.field_diagnostics.candidates.get("price.amount")
            else None
            for item in result.diagnostics[:2]
        ]
        self.assertEqual(statuses[0], "selected_without_currency")
        self.assertEqual(statuses[1], "no_match")
        self.assertEqual(
            result.diagnostics[2].field_diagnostics.candidates["price.amount"][0].status,
            "invalid_value",
        )
        self.assertEqual(
            result.diagnostics[3].field_diagnostics.candidates["price.currency"][0].status,
            "invalid_value",
        )

    def test_limit_stops_after_available_candidates(self) -> None:
        html = """
        <div class="row"><a class="product" href="/products/a.html">A</a></div>
        <div class="row"><a class="product" href="/products/b.html">B</a></div>
        <div class="row"><a class="product" href="/products/c.html">C</a></div>
        """
        page = HtmlPage(html, f"{self.BASE}/list")
        result = extract_rows(
            page,
            {"selector": "div.row", "fields": {
                "name": {"fallbacks": [{"type": "css_text", "selector": "a"}]},
            }},
            self._plan(),
            link_selector="a.product",
            limit=2,
        )
        self.assertEqual(result.matched, 3)
        self.assertEqual(
            [item.source_url for item in result.candidates],
            [f"{self.BASE}/products/a.html", f"{self.BASE}/products/b.html"],
        )


class RowCandidateMergeTests(unittest.TestCase):
    def _product(self, **values: object) -> ExtractedProduct:
        base: dict[str, object] = {
            "name": "",
            "price.amount": None,
            "price.currency": "",
            "primary_image_url": "",
            "description_html": "",
            "category": "",
            "brand": "",
            "options": "",
            "source_url": "https://example.test/products/a.html",
        }
        base.update(values)
        return ExtractedProduct(
            values=base,
            sources={key: "css_text" for key, value in base.items() if value},
            extras={"price.amount": {"basis": "inclusive"}},
            description_status="not_provided",
            partial_reason=None,
            missing_reasons={"category": "NOT_FOUND"},
        )

    def _candidate(self, **values: object) -> dict:
        base = {
            "name": "Row Name",
            "price.amount": 12.5,
            "price.currency": "EUR",
            "primary_image_url": "https://example.test/row.jpg",
        }
        base.update(values)
        return {
            "row_index": 3,
            "id": "SKU-3",
            "values": {key: value for key, value in base.items() if value is not None},
            "sources": {
                "name": "card_name",
                "price.amount": "card_price",
                "price.currency": "card_currency",
                "primary_image_url": "card_image",
            },
            "extras": {"price.amount": {"basis": "unspecified", "machine": False}},
        }

    def test_detail_values_win_and_row_fills_missing_core_fields(self) -> None:
        product = self._product(
            name="Detail Name", **{"price.amount": 99.0, "price.currency": "USD"}
        )
        merged, used = apply_row_candidate(product, self._candidate())
        self.assertEqual(merged.values["name"], "Detail Name")
        self.assertEqual(merged.values["price.amount"], 99.0)
        self.assertEqual(merged.values["price.currency"], "USD")
        self.assertEqual(merged.values["primary_image_url"], "https://example.test/row.jpg")
        self.assertEqual(merged.sources["primary_image_url"], "row:card_image")
        self.assertEqual(used, ["primary_image_url"])
        self.assertEqual(merged.missing_reasons, {"category": "NOT_FOUND"})

    def test_missing_detail_quote_uses_complete_row_quote_atomically(self) -> None:
        product = self._product(
            name="Detail Name",
            primary_image_url="https://example.test/detail.jpg",
            **{"price.amount": 50.0, "price.currency": ""},
        )
        merged, used = apply_row_candidate(product, self._candidate())
        self.assertEqual(merged.values["price.amount"], 12.5)
        self.assertEqual(merged.values["price.currency"], "EUR")
        self.assertEqual(merged.sources["price.amount"], "row:card_price")
        self.assertEqual(merged.sources["price.currency"], "row:card_currency")
        self.assertEqual(merged.extras["price.amount"]["basis"], "unspecified")
        self.assertEqual(used, ["price.amount", "price.currency"])

    def test_invalid_detail_quote_is_not_replaced_and_incomplete_row_quote_is_ignored(self) -> None:
        product = self._product(
            name="Detail Name", **{"price.amount": 0.0, "price.currency": "USD"}
        )
        merged, _ = apply_row_candidate(product, self._candidate())
        self.assertEqual((merged.values["price.amount"], merged.values["price.currency"]), (0.0, "USD"))
        product = self._product(name="Detail Name")
        merged, _ = apply_row_candidate(
            product,
            self._candidate(**{"price.amount": None, "price.currency": None}),
        )
        self.assertIsNone(merged.values["price.amount"])
        self.assertEqual(merged.values["price.currency"], "")
        self.assertEqual(merged.values["name"], "Detail Name")


if __name__ == "__main__":
    unittest.main()
