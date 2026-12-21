from __future__ import annotations

import json
import unittest

from ecom_crawler.executor.extract import FieldDiagnostics, HtmlPage, extract_field, extract_product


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


if __name__ == "__main__":
    unittest.main()
