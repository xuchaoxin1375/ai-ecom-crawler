"""T-03 probe (SPEC-127): can manual-v0 field specs ride executor.extract_field?

Verifies, against synthetic fixtures:
  1. manual sources (css/xpath/attr/html/title/breadcrumb/canonical/constant)
     work unchanged through extract_field with field-level transforms;
  2. json_ld behaviour on Article vs Product blocks (known limitation check);
  3. max_length rejection continues to the next fallback;
  4. a prototype CSS-selector generator for the element list (uniqueness
     verified by re-querying the tree);
  5. subtree-as-page extraction for future list rows, and multi-match
     first-wins semantics.

Run: app\\ .venv\\Scripts\\python.exe -X utf8 experiments/manual-engine-probes/probe_t03_extract_elements.py
Exit 0 = all behaviour cases pass (FINDING lines are documented limitations,
not probe failures).
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app" / "src"))

from ecom_crawler.executor.extract import HtmlPage, extract_field
from lxml import etree

ARTICLE_HTML = """
<html><head><meta charset="utf-8">
<title>Matières et lumière | Atelier Nord</title>
<link rel="canonical" href="https://atelier-nord.fr/journal/matieres-et-lumiere">
<script type="application/ld+json">
{"@type":"Article","headline":"Matières et lumière","author":{"@type":"Person","name":"Camille Martin"}}
</script>
</head><body>
<nav class="crumb"><ol><li><a>Accueil</a></li><li><a>Journal</a></li><li><a>Matieres et lumière</a></li></ol></nav>
<h1 class="entry-title">Matières et lumière</h1>
<div class="byline"><span class="author">Camille Martin</span><time class="entry-date" datetime="2026-12-08">8 décembre 2026</time></div>
<article class="entry-content"><p>La lumière révèle la matière.</p></article>
<ul class="entry-tags"><li><a>Design</a></li><li><a>Artisanat</a></li></ul>
<section class="list">
  <article class="entry-card"><h2><a href="/journal/a">Card A</a></h2><p class="summary">Résumé A</p></article>
  <article class="entry-card"><h2><a href="/journal/b">Card B</a></h2><p class="summary">Résumé B</p></article>
  <article class="entry-card"><h2><a href="/journal/c">Card C</a></h2><p class="summary">Résumé C</p></article>
</section>
</body></html>
"""

PRODUCT_HTML = """
<html><head><meta charset="utf-8"><title>Jersey bio rayé</title>
<script type="application/ld+json">
{"@type":"Product","name":"Jersey bio rayé","brand":{"@type":"Brand","name":"Atelier Nord"}}
</script>
</head><body><h1 class="product-title">Jersey bio rayé</h1></body></html>
"""

PLAN = {"site": {"name": "Atelier Nord", "locale": "fr-FR"}}

results: list[tuple[str, str, str]] = []


def record(name: str, status: str, detail: str = "") -> None:
    results.append((name, status, detail))
    print(f"{status:9} {name}  {detail}")


def hit_value(page: HtmlPage, field: str, sources: list[dict], transforms: list[dict] | None = None):
    hit = extract_field(page, field, {"fallbacks": sources, "transforms": transforms or []}, PLAN)
    return None if hit is None else hit.value


def generate_selector(el, tree) -> str:
    """Prototype: #id when unique, else tag/class/nth-of-type path from root."""
    el_id = el.get("id")
    if el_id and tree.cssselect(f"#{el_id}").__len__() == 1:
        return f"#{el_id}"
    ident = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_")
    parts: list[str] = []
    cur = el
    while cur is not None and isinstance(cur.tag, str) and cur.tag != "html":
        segment = cur.tag
        classes = [c for c in (cur.get("class") or "").split() if c and all(ch in ident for ch in c)]
        if classes:
            segment += "." + ".".join(classes)
        parent = cur.getparent()
        if parent is not None:
            same = [s for s in parent if isinstance(s.tag, str) and s.tag == cur.tag]
            if len(same) > 1:
                segment += f":nth-of-type({same.index(cur) + 1})"
        parts.append(segment)
        cur = parent
    return " > ".join(reversed(parts))


def main() -> int:
    page = HtmlPage(ARTICLE_HTML, "https://atelier-nord.fr/journal/matieres-et-lumiere")
    product_page = HtmlPage(PRODUCT_HTML, "https://atelier-nord.fr/produits/jersey-bio-raye")

    cases = [
        ("css_text title", hit_value(page, "title", [{"type": "css_text", "selector": "h1.entry-title"}]), "Matières et lumière"),
        ("xpath_text fallback", hit_value(page, "title", [
            {"type": "css_text", "selector": ".missing"},
            {"type": "xpath_text", "xpath": "//h1[contains(@class,'entry-title')]"},
        ]), "Matières et lumière"),
        ("css_attr date", hit_value(page, "published_at", [{"type": "css_attr", "selector": "time.entry-date", "attr": "datetime"}]), "2026-12-08"),
        ("css_html body", hit_value(page, "body_html", [{"type": "css_html", "selector": "article.entry-content"}]), "<p>La lumière révèle la matière.</p>"),
        ("canonical", hit_value(page, "source_url", [{"type": "canonical"}]), "https://atelier-nord.fr/journal/matieres-et-lumiere"),
        ("breadcrumb last", hit_value(page, "category", [{"type": "breadcrumb", "selector": ".crumb a"}]), "Matieres et lumière"),
        ("title type", hit_value(page, "title", [{"type": "title"}]), "Matières et lumière"),
        ("constant fallback", hit_value(page, "x", [
            {"type": "css_text", "selector": ".missing"},
            {"type": "constant", "value": "fallback"},
        ]), "fallback"),
        ("field transforms trim+strip", hit_value(
            page, "title",
            [{"type": "css_text", "selector": "title"}],
            [{"op": "trim"}, {"op": "strip_suffix", "value": " | Atelier Nord"}],
        ), "Matières et lumière"),
        ("max_length rejects to fallback", hit_value(
            page, "title",
            [{"type": "css_text", "selector": "h1.entry-title"}, {"type": "constant", "value": "Short"}],
            [{"op": "max_length", "value": 5}],
        ), "Short"),
        ("json_ld Product block", hit_value(product_page, "name", [{"type": "json_ld", "path": "name"}]), "Jersey bio rayé"),
    ]
    for name, got, want in cases:
        record(name, "PASS" if got == want else "FAIL", f"got={got!r} want={want!r}")

    article_jsonld = hit_value(page, "headline", [{"type": "json_ld", "path": "headline"}])
    record(
        "json_ld Article block",
        "FINDING" if article_jsonld is None else "PASS",
        f"got={article_jsonld!r}; extractor only resolves Product/ProductGroup blocks, Article blocks return None",
    )

    multi = hit_value(page, "title", [{"type": "css_text", "selector": ".entry-card h2 a"}])
    record("multi-match first wins", "FINDING", f"got={multi!r}; whole-page css_text silently takes first match (test API must report match count)")

    # Element selector generation + uniqueness proof.
    tree = page.tree
    targets = {
        "h1": tree.cssselect("h1.entry-title")[0],
        "author span": tree.cssselect(".byline .author")[0],
        "time": tree.cssselect("time.entry-date")[0],
        "second card link": tree.cssselect(".entry-card")[1].cssselect("a")[0],
        "first tag link": tree.cssselect(".entry-tags a")[0],
    }
    for label, el in targets.items():
        selector = generate_selector(el, tree)
        found = tree.cssselect(selector)
        ok = len(found) == 1 and found[0] is el
        record(f"selector[{label}]", "PASS" if ok else "FAIL", selector)

    # Subtree-as-page feasibility for future list rows.
    first_card = tree.cssselect(".entry-card")[0]
    printable = etree.tostring(first_card, encoding="unicode")
    card_page = HtmlPage(printable, "https://atelier-nord.fr/journal")
    card_title = hit_value(card_page, "title", [{"type": "css_text", "selector": "h2 a"}])
    card_href = hit_value(card_page, "source_url", [{"type": "css_attr", "selector": "h2 a", "attr": "href"}])
    ok = card_title == "Card A" and card_href == "https://atelier-nord.fr/journal/a"
    record("subtree-as-page", "PASS" if ok else "FAIL", f"title={card_title!r} href={card_href!r} (caller must pass the listing URL as base)")

    failed = [r for r in results if r[1] == "FAIL"]
    print(f"\n== {len(results) - len(failed)} ok ({sum(1 for r in results if r[1] == 'FINDING')} findings), {len(failed)} failed ==")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
