"""Local build checks shared by the workspace checker and the host.

The build agent runs ``work/check_rule.py`` before it answers.  The checker
uses the same manifest loader, selector preflight and description audit as
host validation, but reads only workspace files.  A schema error or a content
gap therefore surfaces inside the model turn instead of spending the single
host repair round.

Keep this module free of network and browser imports: the workspace checker
runs from ``work/`` with the host interpreter and must stay fast.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from lxml import html as lxml_html

from .executor.extract import HtmlPage, extract_product
from .executor.preflight import preflight_rule
from .runtime.rule import RuleError, load_rule

SAMPLE_SUFFIXES = {".html", ".htm"}
MAX_AUDIT_SAMPLES = 10
REQUIRED_SAMPLE_FIELDS = (
    "name",
    "price.amount",
    "price.currency",
    "primary_image_url",
    "source_url",
)

_VISUAL_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
_VISUAL_ROOT_PREFIX = "out/evidence/visual/"


def check_workspace(
    rule_path: str | Path,
    workspace: str | Path,
    *,
    samples_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Run the host-equivalent local checks for one build workspace."""

    root = Path(workspace).resolve()
    report = preflight_rule(rule_path)
    declared_blocks = _declared_audit_block_count(rule_path)
    samples = audit_saved_samples(
        rule_path,
        samples_dir or root / "work" / "samples",
        declared_blocks=declared_blocks,
        skip_reason=None if report.get("ok") else "rule preflight failed",
    )
    visual = visual_evidence_status(root)
    _merge_workspace_checks(report, samples, visual)
    return report


def audit_saved_samples(
    rule_path: str | Path,
    samples_dir: str | Path,
    *,
    declared_blocks: int = 0,
    skip_reason: str | None = None,
    limit: int = MAX_AUDIT_SAMPLES,
) -> dict[str, Any]:
    """Extract and audit the product HTML the agent saved under ``work/samples``."""

    directory = Path(samples_dir)
    result: dict[str, Any] = {
        "ok": True,
        "directory": str(directory),
        "declared_blocks": max(0, int(declared_blocks)),
        "audited": 0,
        "gaps": 0,
        "results": [],
        "skipped": skip_reason,
    }
    if skip_reason:
        result["ok"] = False
        return result
    files = (
        sorted(
            path
            for path in directory.iterdir()
            if path.is_file() and path.suffix.casefold() in SAMPLE_SUFFIXES
        )
        if directory.is_dir()
        else []
    )
    if not files:
        return result
    try:
        rule = load_rule(rule_path)
        plan = rule.product_plan()
    except (RuleError, OSError) as exc:
        result["ok"] = False
        result["skipped"] = f"{type(exc).__name__}: {exc}"
        return result

    for path in files[: max(1, int(limit))]:
        body = path.read_bytes()
        url = saved_sample_url(body, path)
        item: dict[str, Any] = {"file": path.name, "url": url}
        try:
            product = extract_product(HtmlPage(body, url), plan)
        except Exception as exc:  # noqa: BLE001 - one sample must not stop the audit
            item["error"] = f"{type(exc).__name__}: {exc}"
            result["results"].append(item)
            continue
        values = product.values
        amount = values.get("price.amount")
        item.update(
            {
                "name": str(values.get("name") or ""),
                "price": (
                    float(amount)
                    if isinstance(amount, (int, float))
                    and not isinstance(amount, bool)
                    else None
                ),
                "currency": str(values.get("price.currency") or ""),
                "description_status": product.description_status,
                "description_chars": len(str(values.get("description_html") or "")),
                "missing_fields": _missing_sample_fields(values),
                "missing_blocks": [
                    str(value)
                    for value in (
                        (product.extras.get("description_html") or {}).get("audit")
                        or {}
                    ).get("missing_blocks")
                    or []
                ],
            }
        )
        result["results"].append(item)

    result["audited"] = len(result["results"])
    result["gaps"] = sum(1 for item in result["results"] if item.get("missing_blocks"))
    result["ok"] = all(
        not item.get("error")
        and not item.get("missing_fields")
        and not item.get("missing_blocks")
        for item in result["results"]
    )
    return result


def saved_sample_url(body: bytes, path: Path) -> str:
    """Return the page URL for a saved sample, best effort.

    Prefer a ``<slug>.url`` sidecar, then the page canonical/``og:url``.  The
    fallback host keeps relative URLs resolvable without pretending to be the
    real page.
    """

    sidecar = path.with_suffix(".url")
    if sidecar.is_file():
        try:
            for line in sidecar.read_text(encoding="utf-8").splitlines():
                value = line.strip()
                if value.startswith(("http://", "https://")):
                    return value
        except OSError:
            pass
    try:
        tree = lxml_html.document_fromstring(body)
        for link in tree.iter("link"):
            rels = (link.get("rel") or "").casefold().split()
            href = (link.get("href") or "").strip()
            if "canonical" in rels and href:
                return href
        for meta in tree.iter("meta"):
            if (meta.get("property") or "").casefold() == "og:url":
                content = (meta.get("content") or "").strip()
                if content:
                    return content
    except (ValueError, TypeError):
        pass
    return f"https://saved.invalid/{path.stem}"


def visual_evidence_status(workspace_root: str | Path) -> dict[str, Any]:
    """Inspect the build's visual evidence without failing the build.

    Visual evidence is a soft requirement in the current pilot.  The host only
    reports missing, unreadable or explicitly blocked evidence so the operator
    can see the gap; the agent's ``PASSED`` result is not rewritten into a
    visual review.
    """

    root = Path(workspace_root) / "out" / "evidence" / "visual"
    missing: list[str] = []
    screenshot = ""
    product_image = ""
    review_status = ""
    blocker = ""
    baseline = root / "baseline.json"
    compare = root / "compare.md"
    if not baseline.is_file():
        missing.append("baseline.json")
    if not compare.is_file():
        missing.append("compare.md")
    if baseline.is_file():
        try:
            payload = json.loads(baseline.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            missing.append("baseline.json (unreadable)")
            payload = {}
        if isinstance(payload, dict):
            capture = payload.get("capture")
            capture = capture if isinstance(capture, dict) else {}
            screenshot = _normalize_visual_capture_path(
                _visual_capture_value(capture, payload, "screenshot")
            )
            product_image = _normalize_visual_capture_path(
                _visual_capture_value(capture, payload, "product_image")
            )
            review = payload.get("review")
            review = review if isinstance(review, dict) else {}
            review_status = str(review.get("status") or "").strip()
            for source in (capture, review):
                raw_blocker = source.get("blocker")
                if isinstance(raw_blocker, str) and raw_blocker.strip():
                    blocker = raw_blocker.strip()
                    break
    for label, value in (
        ("capture.screenshot", screenshot),
        ("capture.product_image", product_image),
    ):
        if not value:
            missing.append(f"{label} (missing field)")
            continue
        candidate = Path(value)
        if candidate.is_absolute() or ".." in candidate.parts:
            missing.append(f"{label} (must be relative)")
            continue
        path = root / candidate
        if not path.is_file():
            missing.append(f"{label} ({value})")
            continue
        if path.suffix.casefold() not in _VISUAL_IMAGE_SUFFIXES:
            missing.append(f"{label} (unsupported image type)")
    if not screenshot and not product_image:
        images = [
            path
            for path in root.glob("*")
            if path.is_file() and path.suffix.casefold() in _VISUAL_IMAGE_SUFFIXES
        ]
        if not images:
            missing.append("screenshot/image file")
    if missing and blocker:
        status = "blocked"
    elif missing:
        status = "missing"
    else:
        status = "complete"
    return {
        "status": status,
        "root": str(root),
        "missing": missing,
        "screenshot": screenshot,
        "product_image": product_image,
        "review_status": review_status,
        "blocker": blocker,
    }


def _visual_capture_value(
    capture: dict[str, Any], payload: dict[str, Any], key: str
) -> str:
    """Read a capture path as a string.

    The documented contract uses ``capture.screenshot`` and
    ``capture.product_image`` strings.  A real build wrote top-level
    ``screenshot.path`` / ``image.path`` objects before the brief spelled out
    the exact shape; accepting both keeps already-captured evidence readable.
    """

    candidates = [capture.get(key), payload.get(key)]
    if key == "screenshot":
        candidates.extend(
            [capture.get("screenshot_path"), payload.get("screenshot_path")]
        )
    if key == "product_image":
        candidates.extend(
            [
                capture.get("image"),
                payload.get("image"),
                capture.get("product_image_path"),
                payload.get("product_image_path"),
            ]
        )
    for value in candidates:
        if isinstance(value, dict):
            value = value.get("path")
        if value:
            return str(value).strip()
    return ""


def _normalize_visual_capture_path(value: str) -> str:
    """Return a path relative to the visual evidence root, or an empty string."""

    normalized = value.replace("\\", "/").strip()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized.removeprefix(_VISUAL_ROOT_PREFIX)


def _missing_sample_fields(values: dict[str, Any]) -> list[str]:
    missing: list[str] = []
    if not str(values.get("name") or "").strip():
        missing.append("name")
    amount = values.get("price.amount")
    if (
        not isinstance(amount, (int, float))
        or isinstance(amount, bool)
        or amount <= 0
    ):
        missing.append("price.amount")
    currency = str(values.get("price.currency") or "").strip()
    if len(currency) != 3 or not currency.isalpha():
        missing.append("price.currency")
    if not str(values.get("primary_image_url") or "").strip():
        missing.append("primary_image_url")
    if not str(values.get("source_url") or "").strip():
        missing.append("source_url")
    return missing


def _declared_audit_block_count(rule_path: str | Path) -> int:
    try:
        payload = yaml.safe_load(Path(rule_path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError, UnicodeDecodeError):
        return 0
    if not isinstance(payload, dict):
        return 0
    extract = payload.get("extract")
    fields = extract.get("fields") if isinstance(extract, dict) else None
    spec = fields.get("description_html") if isinstance(fields, dict) else None
    audit = spec.get("audit") if isinstance(spec, dict) else None
    blocks = audit.get("blocks") if isinstance(audit, dict) else None
    return len(blocks) if isinstance(blocks, list) else 0


def _merge_workspace_checks(
    report: dict[str, Any],
    samples: dict[str, Any],
    visual: dict[str, Any],
) -> None:
    """Attach local findings to the preflight report and recompute ``ok``."""

    errors: list[dict[str, Any]] = report.setdefault("errors", [])
    warnings: list[dict[str, Any]] = report.setdefault("warnings", [])
    report["samples"] = samples
    report["visual"] = visual

    if samples.get("skipped"):
        errors.append(
            {
                "code": "SAMPLES_SKIPPED",
                "message": (
                    "saved sample audit did not run: "
                    f"{samples.get('skipped')}"
                ),
            }
        )
    elif not samples.get("audited"):
        message = (
            "no saved product HTML under "
            f"{Path(str(samples.get('directory'))).name}/; save every inspected "
            "product page to work/samples/ so audit.blocks can be checked"
        )
        if int(samples.get("declared_blocks") or 0) > 0:
            errors.append(
                {
                    "code": "SAMPLES_MISSING",
                    "message": (
                        f"{samples.get('declared_blocks')} audit block(s) are "
                        "declared but " + message
                    ),
                }
            )
        else:
            warnings.append({"code": "SAMPLES_ABSENT", "message": message})
    for item in samples.get("results") or []:
        label = f"{item.get('file')} ({item.get('url')})"
        if item.get("error"):
            errors.append(
                {
                    "code": "SAMPLE_ERROR",
                    "message": f"{label}: {item['error']}",
                }
            )
            continue
        if item.get("missing_fields"):
            errors.append(
                {
                    "code": "SAMPLE_FIELDS",
                    "message": (
                        f"{label}: missing core field(s): "
                        f"{', '.join(item['missing_fields'])}"
                    ),
                }
            )
        if item.get("missing_blocks"):
            errors.append(
                {
                    "code": "SAMPLE_BLOCK_GAP",
                    "message": (
                        f"{label}: declared block(s) not merged into "
                        f"description_html: {', '.join(item['missing_blocks'])}"
                    ),
                }
            )
    if visual.get("status") == "missing":
        warnings.append(
            {
                "code": "VISUAL_EVIDENCE_MISSING",
                "message": (
                    "visual evidence is incomplete: "
                    + "; ".join(visual.get("missing") or [])
                ),
            }
        )
    report["ok"] = not errors
