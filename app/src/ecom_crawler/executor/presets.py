"""Reusable fallback candidate lists for common product fields.

Presets are expanded at extraction time so a rule can start from a curated,
ordered list of common sources without copying the same selectors and filters
into every site rule. They are opt-in and must be followed by explicit
site-specific fallbacks when the site has a known gallery structure.
"""

from __future__ import annotations

from typing import Any

from .errors import PlanError

IMAGE_REJECTION_PATTERNS = (
    r"^data:",
    (
        r"(?i)(?:^|/)(?:logo|logos|icon|icons|sprite|sprites|favicon|placeholder|"
        r"no[-_]?image|coming[-_]?soon|loading|spinner|pixel|tracking|avatar)"
        r"(?:[./_-]|$)"
    ),
    r"(?i)\.svg(?:$|\?)",
)

_IMAGE_TRANSFORMS = tuple(
    {"op": "reject_if", "pattern": pattern, "ignore_case": True}
    for pattern in IMAGE_REJECTION_PATTERNS
)


def _image_candidate(label: str, **spec: Any) -> dict[str, Any]:
    candidate = dict(spec)
    candidate["label"] = f"preset_image_{label}"
    candidate["transforms"] = [dict(item) for item in _IMAGE_TRANSFORMS]
    return candidate


def _srcset_candidate(
    label: str, selector: str, *, attr: str = "srcset"
) -> dict[str, Any]:
    return _image_candidate(
        label,
        type="css_attr",
        selector=selector,
        attr=attr,
        absolute=True,
    )


PRODUCT_IMAGE_FALLBACKS = (
    _image_candidate("json_ld", type="json_ld", path="image"),
    _image_candidate(
        "og_image",
        type="css_attr",
        selector='meta[property="og:image"]',
        attr="content",
        absolute=True,
    ),
    _image_candidate(
        "og_image_secure",
        type="css_attr",
        selector='meta[property="og:image:secure_url"]',
        attr="content",
        absolute=True,
    ),
    _image_candidate(
        "twitter_image",
        type="css_attr",
        selector='meta[name="twitter:image"]',
        attr="content",
        absolute=True,
    ),
    _image_candidate(
        "twitter_image_src",
        type="css_attr",
        selector='meta[name="twitter:image:src"]',
        attr="content",
        absolute=True,
    ),
    _image_candidate(
        "image_src",
        type="css_attr",
        selector='link[rel="image_src"]',
        attr="href",
        absolute=True,
    ),
    _image_candidate(
        "itemprop_meta",
        type="css_attr",
        selector='meta[itemprop="image"]',
        attr="content",
        absolute=True,
    ),
    _image_candidate(
        "itemprop_img",
        type="css_attr",
        selector='img[itemprop="image"]',
        attr="src",
        absolute=True,
    ),
    _image_candidate(
        "woo_large",
        type="css_attr",
        selector="img[data-large_image]",
        attr="data-large_image",
        absolute=True,
    ),
    _image_candidate(
        "zoom",
        type="css_attr",
        selector="img[data-zoom-image]",
        attr="data-zoom-image",
        absolute=True,
    ),
    _image_candidate(
        "old_hires",
        type="css_attr",
        selector="img[data-old-hires]",
        attr="data-old-hires",
        absolute=True,
    ),
    _image_candidate(
        "data_src",
        type="css_attr",
        selector="img[data-src]",
        attr="data-src",
        absolute=True,
    ),
    _image_candidate(
        "data_lazy_src",
        type="css_attr",
        selector="img[data-lazy-src]",
        attr="data-lazy-src",
        absolute=True,
    ),
    _srcset_candidate("data_srcset", "img[data-srcset]", attr="data-srcset"),
    _srcset_candidate("source_data_srcset", "source[data-srcset]", attr="data-srcset"),
    _srcset_candidate("srcset", "picture source[srcset]"),
    _image_candidate(
        "gallery_woo",
        type="css_attr",
        selector=".woocommerce-product-gallery__image img",
        attr="src",
        absolute=True,
    ),
    _image_candidate(
        "gallery_product",
        type="css_attr",
        selector=".product-gallery img",
        attr="src",
        absolute=True,
    ),
    _image_candidate(
        "gallery_images",
        type="css_attr",
        selector=".product-images img",
        attr="src",
        absolute=True,
    ),
    _image_candidate(
        "gallery_media",
        type="css_attr",
        selector=".product__media img",
        attr="src",
        absolute=True,
    ),
    _image_candidate(
        "gallery_broad",
        type="css_attr",
        selector='[class*="product-gallery"] img',
        attr="src",
        absolute=True,
    ),
    _image_candidate(
        "gallery_data",
        type="css_attr",
        selector="[data-product-image] img",
        attr="src",
        absolute=True,
    ),
    _srcset_candidate("img_srcset", "img[srcset]"),
)

FALLBACK_PRESETS: dict[str, dict[str, Any]] = {
    "product_image": {
        "fields": frozenset({"primary_image_url"}),
        "fallbacks": PRODUCT_IMAGE_FALLBACKS,
    }
}


def expand_fallback(fallback: dict[str, Any]) -> list[dict[str, Any]]:
    """Expand a ``preset`` entry into its ordered fallback candidates."""
    preset_name = fallback.get("preset")
    if not preset_name:
        return [fallback]
    preset = FALLBACK_PRESETS.get(str(preset_name))
    if preset is None:
        raise PlanError(
            f"unknown fallback preset {preset_name!r}; "
            f"use one of {sorted(FALLBACK_PRESETS)}"
        )
    extra = set(fallback) - {"preset", "transforms"}
    if extra:
        raise PlanError(
            f"fallback preset {preset_name!r} only accepts transforms; "
            f"remove: {', '.join(sorted(extra))}"
        )
    shared_transforms = list(fallback.get("transforms") or [])
    expanded: list[dict[str, Any]] = []
    for candidate in preset["fallbacks"]:
        item = dict(candidate)
        if shared_transforms:
            item["transforms"] = [
                *list(item.get("transforms") or []),
                *shared_transforms,
            ]
        expanded.append(item)
    return expanded
