"""Task runner: work-item loop, discovery/product handlers, checkpoint and output."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET
import zlib
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

from ecom_crawler.bridge import export_description_status
from ecom_crawler.executor.extract import (
    HtmlPage,
    apply_row_candidate,
    extract_product,
    extract_rows,
)
from ecom_crawler.executor.normalize import csv_safe, format_price
from ecom_crawler.executor.runner import (
    CSV_COLUMNS,
    build_record,
    discover_urls,
    summarize_content_audit,
    validate_product,
)
from ecom_crawler.model import OPTIONAL_QUALITY_FIELDS, brand_issue_reason
from ecom_crawler.robots import extract_sitemaps, robots_url_for

from .archive import ArchiveMissError
from .atomic import append_jsonl, write_json, write_text
from .fetcher import UnsupportedAdvanceError
from .models import Lease, Task, WorkItem, utc_now
from .resources import register_path, register_process
from .rule import RulePackage
from .shopify import (
    ShopifyProductSource,
    ShopifySourceError,
    parse_products_payload,
)
from .store import LeaseLostError, TaskStore
from .target import run_target_values, target_entry_mode, within_target_navigation

logger = logging.getLogger(__name__)

RUNTIME_VERSION = "r06-runtime/0.3"
UNLIMITED_ITEMS = 2**31 - 1
UNLIMITED_BATCHES = 100000
ADAPTER_SAFETY_SECONDS = 7 * 24 * 3600
ADAPTER_EXIT_GRACE_SECONDS = 5
MAX_SITEMAP_XML_BYTES = 50 * 1024 * 1024


def _decompress_sitemap(body: bytes) -> tuple[bytes | None, str | None, str | None]:
    """Read a gzip sitemap with a bounded decompressed size."""

    try:
        with gzip.GzipFile(fileobj=io.BytesIO(body)) as handle:
            data = handle.read(MAX_SITEMAP_XML_BYTES + 1)
    except (OSError, EOFError, zlib.error) as exc:
        return None, "sitemap_gzip_error", str(exc)
    if len(data) > MAX_SITEMAP_XML_BYTES:
        return (
            None,
            "sitemap_too_large",
            f"decompressed sitemap exceeds {MAX_SITEMAP_XML_BYTES} bytes",
        )
    return data, None, None


class StopTask(Exception):
    def __init__(
        self,
        reason: str,
        detail: str,
        *,
        detail_code: str | None = None,
        evidence: dict[str, Any] | None = None,
        failure_class: str = "permanent",
    ) -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.detail_code = detail_code
        self.evidence = dict(evidence or {})
        self.failure_class = failure_class


def _language_tag(value: Any) -> str:
    return str(value or "").strip().replace("_", "-")


def _primary_language(value: Any) -> str:
    tag = _language_tag(value).lower()
    return tag.split("-", 1)[0] if tag else ""


def _detect_document_language(
    page: HtmlPage, meta: dict[str, Any]
) -> tuple[str, str]:
    for key in ("content_language", "content-language"):
        value = meta.get(key)
        if value:
            return _language_tag(value), "content_language"
    try:
        values = page.tree.xpath("//html/@lang")
    except Exception:  # noqa: BLE001 - malformed documents must not stop a task
        values = []
    if values:
        return _language_tag(values[0]), "html_lang"
    try:
        values = page.tree.xpath(
            "//meta[translate(@http-equiv, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            "'abcdefghijklmnopqrstuvwxyz')='content-language']/@content"
        )
    except Exception:  # noqa: BLE001
        values = []
    if values:
        return _language_tag(values[0]), "meta_content_language"
    try:
        values = page.tree.xpath(
            "//meta[translate(@property, 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', "
            "'abcdefghijklmnopqrstuvwxyz')='og:locale']/@content"
        )
    except Exception:  # noqa: BLE001
        values = []
    if values:
        return _language_tag(values[0]), "og_locale"
    return "", ""


def _document_alternates(page: HtmlPage, base_url: str) -> list[dict[str, str]]:
    alternates: list[dict[str, str]] = []
    try:
        links = page.tree.xpath(
            "//link[contains(concat(' ', normalize-space(@rel), ' '), ' alternate ')]"
            "[@hreflang][@href]"
        )
    except Exception:  # noqa: BLE001
        return alternates
    for link in links:
        hreflang = _language_tag(link.get("hreflang"))
        href = (link.get("href") or "").strip()
        if not hreflang or not href:
            continue
        alternates.append(
            {"hreflang": hreflang, "url": urljoin(base_url, href)}
        )
        if len(alternates) >= 50:
            break
    return alternates


def _url_language_prefix(url: str) -> str:
    first = urlparse(url).path.strip("/").split("/", 1)[0]
    return first if re.fullmatch(r"[A-Za-z]{2}(?:[-_][A-Za-z]{2})?", first) else ""


class AdapterError(RuntimeError):
    def __init__(self, reason: str, detail: str, failure_class: str = "permanent") -> None:
        super().__init__(detail)
        self.reason = reason
        self.detail = detail
        self.failure_class = failure_class


class TaskRunner:
    def __init__(
        self,
        store: TaskStore,
        rule: RulePackage,
        task: Task,
        *,
        fetcher: Any,
        out_root: str | Path,
        lease: Lease,
        poll_interval: float = 0.1,
    ) -> None:
        self.store = store
        self.rule = rule
        self.task = task
        self.fetcher = fetcher
        self.lease = lease
        self.out_dir = Path(out_root) / task.task_id
        self.poll_interval = max(poll_interval, 0.02)
        self.products_path = self.out_dir / "products.jsonl"
        self.events_path = self.out_dir / "events.ndjson"
        self.items_path = self.out_dir / "items.jsonl"
        self.adapter_context_path = (self.out_dir / "adapter-context.json").resolve()
        self.adapter_ndjson_path = (self.out_dir / "adapter.ndjson").resolve()
        self.adapter_profile_dir = (self.out_dir / "adapter-browser-profile").resolve()
        self._adapter_use_profile = False
        self._adapter_stats: dict[str, Any] = {}
        self.task_result_path = self.out_dir / "task-result.json"
        self.progress_path = self.out_dir / "task-progress.json"
        self._products: list[dict[str, Any]] = []
        self._seen_canonical: set[str] = set()
        self._robots_url = ""
        self._robots_status = 0
        self._robots_sitemaps: list[str] = []
        self._started_monotonic = time.monotonic()
        self._run_seconds_base = float(task.counters.get("run_seconds") or 0)
        self._last_budget_checkpoint = self._started_monotonic
        self._stop_reason = "NATURAL_END"
        self._stop_detail = "declared discovery sources exhausted"
        self._stop_detail_code: str | None = None
        self._stop_evidence: dict[str, Any] = {}
        self._language_checked_types: set[str] = set()
        self._language_check: dict[str, Any] | None = None
        self._fetch_info: dict[str, dict[str, Any]] = {}
        target = task.input.get("target_entry")
        self._target_product = target if target_entry_mode(rule, target) == "product" else None
        if self._target_product:
            self._stop_detail = "submitted product URL processed"
        self._final_outcome: str | None = None
        self._write_lock = threading.Lock()
        self._recovery: dict[str, Any] = {}
        self._corrupt_products = 0
        self._uncommitted_products = 0
        self._missing_products = 0
        self._includes = [re.compile(pattern) for pattern in rule.scope.get("include", [])]
        self._excludes = [re.compile(pattern) for pattern in rule.scope.get("exclude", [])]
        self._product_patterns = [
            re.compile(pattern)
            for pattern in rule.discovery.get("product_url_patterns", [])
        ]
        self._refresh_discovery_caps()
        self._shopify = ShopifyProductSource.from_rule(rule)
        self._shopify_stats: dict[str, Any] = (
            {
                "pages": 0,
                "products_seen": 0,
                "items_added": 0,
                "direct": 0,
                "fallback": 0,
                "invalid": 0,
                "blocked": 0,
                "currency": self._shopify.currency,
            }
            if self._shopify
            else {}
        )

    def run(self) -> str:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.store.assert_lease(self.lease)
        current = self.store.get_task(self.task.task_id)
        if current is not None and current.state == "RUNNING":
            self._recovery = self.store.reconcile_task(
                self.task.task_id, self._max_attempts(), lease=self.lease
            )
        self._recovery["orphan_files_removed"] = self._cleanup_orphans()
        self._recovery["stale_result"] = self._quarantine_stale_result()
        self._recovery["corrupt_product_lines"] = self._load_products()
        self._recovery["uncommitted_product_lines"] = self._uncommitted_products
        self._recovery["missing_product_records"] = self._missing_products
        takeover = recovery_takeover(self.task)
        if any(takeover.values()):
            self._recovery["takeover"] = takeover
        started_at = self.task.started_at or utc_now()
        self.task.started_at = started_at
        current = self.store.get_task(self.task.task_id)
        if current is None or current.state != "RUNNING":
            return self._settle()
        if self._missing_products:
            self._stop_reason = "ENVIRONMENT_ERROR"
            self._stop_detail = f"缺少 {self._missing_products} 条已接纳商品明细，无法完整恢复结果"
            return self._settle()
        self._event("task_reconciled", **self._recovery)
        self._event(
            "task_started", task_type=self.task.task_type, plan_id=self.task.plan_id
        )
        try:
            if not self._target_product and self.task.input.get("discover", True) is not False:
                self._probe_robots_sitemaps()
            self._seed_sources()
            self._loop()
        except StopTask as exc:
            self._stop_reason = exc.reason
            self._stop_detail = exc.detail
            self._stop_detail_code = exc.detail_code
            self._stop_evidence = dict(exc.evidence)
            self._event(
                "task_stopping",
                reason=exc.reason,
                detail=exc.detail,
                detail_code=exc.detail_code,
            )
        except AdapterError as exc:
            self._stop_reason = "ADAPTER_FAILED"
            self._stop_detail = f"{exc.reason}: {exc.detail}"
            self._event(
                "adapter_failed",
                reason=exc.reason,
                detail=exc.detail,
                failure_class=exc.failure_class,
            )
        except ArchiveMissError as exc:
            self._stop_reason = "ARCHIVE_MISS"
            self._stop_detail = str(exc)
            self._event(
                "task_error",
                reason=self._stop_reason,
                detail=self._stop_detail,
            )
        except LeaseLostError:
            raise
        except Exception as exc:  # noqa: BLE001 - task boundary
            self._stop_reason = "ENVIRONMENT_ERROR"
            self._stop_detail = f"{type(exc).__name__}: {exc}"
            self._event("task_error", reason=self._stop_reason, detail=self._stop_detail)
        return self._settle()

    def _loop(self) -> str:
        if getattr(self.fetcher, "thread_affine", False):
            return self._loop_inline()
        concurrency = self._concurrency()
        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            futures: dict[Future[tuple[str, dict[str, Any]]], WorkItem] = {}
            while True:
                self.store.assert_lease(self.lease)
                if futures:
                    done, _ = wait(
                        futures, timeout=self.poll_interval, return_when=FIRST_COMPLETED
                    )
                    for future in done:
                        item = futures.pop(future)
                        try:
                            state, result = future.result()
                        except StopTask as exc:
                            self._stop_reason = exc.reason
                            self._stop_detail = exc.detail
                            self._stop_detail_code = exc.detail_code
                            self._stop_evidence = dict(exc.evidence)
                            self._finish_item(
                                item,
                                "FAILED",
                                self._stop_result(exc),
                            )
                            self._drain(futures)
                            return "FINISHED"
                        except LeaseLostError:
                            raise
                        except Exception as exc:  # noqa: BLE001 - item boundary
                            state = "FAILED"
                            result = {
                                "reason": f"item_error:{type(exc).__name__}",
                                "failure_class": "permanent",
                                "detail": str(exc),
                            }
                        self._finish_item(item, state, result)
                else:
                    time.sleep(self.poll_interval)

                current = self.store.get_task(self.task.task_id)
                if current is None:
                    raise RuntimeError(f"task disappeared: {self.task.task_id}")
                if current.state == "PAUSING":
                    self._drain(futures)
                    self._event("task_pausing", pending=len(futures))
                    return "PAUSED"
                if current.state == "CANCELLING":
                    self._drain(futures, reject=True)
                    self._event("task_cancelling", pending=len(futures))
                    return "CANCELLED"
                if current.state == "CANCELLED":
                    return "CANCELLED"
                if current.state == "PAUSED":
                    return "PAUSED"
                self._refresh_task_limits(current)
                self._checkpoint_run_seconds()
                if self._budget_exceeded():
                    self._stop_reason = "BUDGET_EXHAUSTED"
                    self._stop_detail = self._budget_stop_detail()
                    self._drain(futures)
                    return "FINISHED"

                free = concurrency - len(futures)
                if free > 0:
                    for item in self.store.claim_items(
                        self.task.task_id, free, lease=self.lease
                    ):
                        futures[pool.submit(self._process_item, item)] = item

                if not futures:
                    counts = self.store.item_counts(self.task.task_id)
                    if counts.get("PENDING", 0) == 0 and counts.get("IN_FLIGHT", 0) == 0:
                        return "FINISHED"

    def _loop_inline(self) -> str:
        """Process one item at a time in the task thread for thread-affine fetchers."""
        while True:
            self.store.assert_lease(self.lease)
            current = self.store.get_task(self.task.task_id)
            if current is None:
                raise RuntimeError(f"task disappeared: {self.task.task_id}")
            if current.state == "PAUSING":
                self._event("task_pausing", pending=0)
                return "PAUSED"
            if current.state == "CANCELLING":
                self._event("task_cancelling", pending=0)
                return "CANCELLED"
            if current.state == "CANCELLED":
                return "CANCELLED"
            if current.state == "PAUSED":
                return "PAUSED"
            self._refresh_task_limits(current)
            self._checkpoint_run_seconds()
            if self._budget_exceeded():
                self._stop_reason = "BUDGET_EXHAUSTED"
                self._stop_detail = self._budget_stop_detail()
                return "FINISHED"

            items = self.store.claim_items(self.task.task_id, 1, lease=self.lease)
            if not items:
                counts = self.store.item_counts(self.task.task_id)
                if counts.get("PENDING", 0) == 0 and counts.get("IN_FLIGHT", 0) == 0:
                    return "FINISHED"
                time.sleep(self.poll_interval)
                continue

            item = items[0]
            try:
                state, result = self._process_item(item)
            except StopTask as exc:
                self._finish_item(item, "FAILED", self._stop_result(exc))
                self._stop_reason = exc.reason
                self._stop_detail = exc.detail
                self._stop_detail_code = exc.detail_code
                self._stop_evidence = dict(exc.evidence)
                return "FINISHED"
            except LeaseLostError:
                raise
            except Exception as exc:  # noqa: BLE001 - item boundary
                state = "FAILED"
                result = {
                    "reason": f"item_error:{type(exc).__name__}",
                    "failure_class": "permanent",
                    "detail": str(exc),
                }
            self._finish_item(item, state, result)

    def _drain(
        self,
        futures: dict[Future[tuple[str, dict[str, Any]]], WorkItem],
        *,
        reject: bool = False,
    ) -> None:
        for future, item in list(futures.items()):
            try:
                state, result = future.result()
            except StopTask as exc:
                self._stop_reason = exc.reason
                self._stop_detail = exc.detail
                self._stop_detail_code = exc.detail_code
                self._stop_evidence = dict(exc.evidence)
                self._finish_item(
                    item,
                    "FAILED",
                    self._stop_result(exc),
                    accept=not reject,
                )
            except LeaseLostError:
                raise
            except Exception as exc:  # noqa: BLE001 - item boundary
                self._finish_item(
                    item,
                    "FAILED",
                    {
                        "reason": f"item_error:{type(exc).__name__}",
                        "failure_class": "permanent",
                    },
                    accept=not reject,
                )
            else:
                self._finish_item(item, state, result, accept=not reject)
            futures.pop(future, None)

    def _remember_fetch(self, item: WorkItem, result: Any) -> None:
        """Keep the final attempt summary for the item_finished event."""

        info: dict[str, Any] = {}
        status = getattr(result, "status", None)
        if status is not None:
            info["http_status"] = int(status or 0)
        meta = getattr(result, "meta", None) or {}
        if isinstance(meta, dict):
            engine = str(meta.get("engine") or "").strip()
            if engine:
                info["engine"] = engine
            duration = meta.get("duration_ms")
            if isinstance(duration, (int, float)):
                info["duration_ms"] = round(float(duration), 1)
            proxy = meta.get("proxy")
            if isinstance(proxy, str) and proxy:
                info["proxy"] = proxy
        if info:
            self._fetch_info[item.item_id] = info

    def _process_item(self, item: WorkItem) -> tuple[str, dict[str, Any]]:
        prefetch = item.result.get("shopify_prefetch")
        if not isinstance(prefetch, dict):
            prefetch = None
        if (
            prefetch is not None
            and item.item_type == "product"
            and item.result.get("shopify_direct")
        ):
            return self._finish_shopify_prefetch(item, prefetch)
        advance = (
            self._listing_advance(item)
            if item.discovered_from == "listing"
            else {}
        )
        try:
            if advance.get("type") in {"load_more", "infinite_scroll"}:
                get_listing = getattr(self.fetcher, "get_listing", None)
                if not callable(get_listing):
                    return self._failure(item, "permanent", "unsupported_advance")
                result = get_listing(
                    item.url,
                    advance=advance,
                    item_selector=self._listing_item_selector(item, advance),
                    item_type=item.item_type,
                )
            else:
                fetch_type = (
                    "shopify_json"
                    if item.discovered_from == "shopify_json" and item.item_type == "navigation"
                    else item.item_type
                )
                result = self.fetcher.get(item.url, item_type=fetch_type)
        except UnsupportedAdvanceError as exc:
            return self._failure(
                item, "permanent", "unsupported_advance", detail=str(exc)
            )
        except ArchiveMissError as exc:
            raise StopTask("ARCHIVE_MISS", str(exc)) from exc
        self._remember_fetch(item, result)
        if prefetch is not None and item.item_type == "product":
            if result.meta.get("challenge_suspected"):
                return self._finish_shopify_prefetch(
                    item, prefetch, fallback_reason="challenge"
                )
            if result.status == 0:
                return self._finish_shopify_prefetch(
                    item, prefetch, fallback_reason=result.error or "transport_error"
                )
            if result.status in {401, 403, 429} or 500 <= result.status < 600:
                return self._finish_shopify_prefetch(
                    item, prefetch, fallback_reason=f"http_{result.status}"
                )
        if item.item_type == "navigation" and item.discovered_from == "shopify_json":
            return self._process_shopify_json(item, result)
        if result.meta.get("challenge_suspected"):
            code = "challenge_unresolved"
            raise StopTask(
                "ACCESS_DENIED",
                f"challenge page for {item.url}",
                detail_code=code,
                evidence=self._access_evidence(item, result, code),
                failure_class="blocked",
            )
        if result.status == 0:
            return self._failure(
                item, "transient", "transport_error", error=result.error
            )
        if result.status in {401, 403}:
            code = f"http_{result.status}"
            raise StopTask(
                "ACCESS_DENIED",
                f"HTTP {result.status} for {item.url}",
                detail_code=code,
                evidence=self._access_evidence(item, result, code),
                failure_class="blocked",
            )
        if result.status == 429 or 500 <= result.status < 600:
            return self._failure(item, "transient", f"http_{result.status}")
        if not result.ok:
            return self._failure(item, "permanent", f"http_{result.status}")

        self._check_language(item, result)

        if (item.item_type == "navigation" and self.task.input.get("target_entry")
            and not self._navigation_allowed(result.url, item.result.get("advance"))):
            return self._failure(item, "permanent", "redirect_outside_target")

        if item.item_type == "navigation" and item.discovered_from == "listing":
            return self._process_listing(item, result)
        if item.item_type == "navigation" and item.discovered_from == "html_index":
            return self._process_html_index(item, result)
        if item.item_type == "navigation" and item.discovered_from == "public_json":
            return self._process_public_json(item, result)
        if item.item_type == "navigation" and item.discovered_from == "sitemap":
            return self._process_sitemap(item, result)

        page = HtmlPage(result.body, result.url)
        if item.item_type == "navigation":
            remaining = self._remaining_product_limit()
            if remaining <= 0:
                return "DONE", {"links": 0, "added": 0, "limit_reached": True}
            selector = None
            for source in self.rule.sources:
                if source["type"] != "entry_links":
                    continue
                source_url = str(source.get("url") or self.rule.entry_url)
                if _normalize_url(source_url) == item.normalized_url:
                    selector = source.get("link_selector")
                    break
            urls = discover_urls(page, self.rule.raw, limit=remaining, selector=selector)
            added = 0
            for url in urls:
                if self._add_product_item(url, parent=item.url):
                    added += 1
            return "DONE", {"links": len(urls), "added": added}

        plan = self.rule.product_plan()
        if prefetch is not None:
            try:
                html_product = extract_product(page, plan)
                row_candidate = item.result.get("row_candidate")
                if isinstance(row_candidate, dict):
                    html_product, _ = apply_row_candidate(
                        html_product, row_candidate
                    )
            except Exception as exc:  # noqa: BLE001 - JSON product remains usable
                return self._finish_shopify_prefetch(
                    item,
                    prefetch,
                    fallback_reason=f"html_extract_error:{type(exc).__name__}",
                )
            return self._finish_shopify_prefetch(
                item, prefetch, html_product=html_product
            )
        product = extract_product(page, plan)
        row_candidate = item.result.get("row_candidate")
        row_used: list[str] = []
        if isinstance(row_candidate, dict):
            product, row_used = apply_row_candidate(product, row_candidate)
        reasons = validate_product(product, plan)
        if reasons:
            business_reasons = [reason for reason in reasons if reason == "zero_or_missing_price"]
            field_errors = [reason for reason in reasons if reason != "zero_or_missing_price"]
            if field_errors:
                return self._failure(
                    item,
                    "permanent",
                    "validation_error",
                    reasons=reasons,
                )
            return "EXCLUDED", {"reasons": business_reasons}
        canonical = str(product.values.get("source_url") or result.url)
        if not self._is_allowed_url(canonical):
            canonical = result.url
        if canonical in self._seen_canonical:
            return "EXCLUDED", {"reasons": ["duplicate_canonical"]}
        self._seen_canonical.add(canonical)
        product.values["source_url"] = canonical
        record = build_record(product)
        payload = _record_payload(record)
        result_payload: dict[str, Any] = {
            "status": "valid",
            "name": record.name,
            "price_amount": record.price_amount,
            "price_currency": record.price_currency,
            "product": payload,
        }
        if isinstance(row_candidate, dict):
            result_payload["row_candidate"] = _row_candidate_summary(
                row_candidate, row_used
            )
        return "DONE", result_payload

    def _process_public_json(
        self, item: WorkItem, result: Any
    ) -> tuple[str, dict[str, Any]]:
        try:
            payload = json.loads(result.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return "FAILED", {
                "reason": "public_json_parse_error",
                "failure_class": "permanent",
                "error": str(exc),
            }
        items = _json_get(payload, str(item.result.get("items_path", "")))
        if not isinstance(items, list):
            return "FAILED", {
                "reason": "public_json_items_not_found",
                "failure_class": "permanent",
            }

        added = 0
        for entry in items:
            if not isinstance(entry, dict):
                continue
            raw_url: Any = None
            url_field = item.result.get("url_field")
            if url_field:
                raw_url = _json_get(entry, str(url_field))
            if raw_url is None and item.result.get("url_template"):
                try:
                    raw_url = str(item.result["url_template"]).format(**entry)
                except KeyError:
                    continue
            if not raw_url:
                continue
            absolute = urljoin(item.url, str(raw_url))
            if not self._is_product_candidate(absolute):
                continue
            if self._add_product_item(
                absolute, parent=item.url, source="public_json"
            ):
                added += 1

        pagination = item.result.get("pagination", {"type": "none"})
        pagination_type = pagination.get("type", "none")
        next_url, state = self._next_public_json_url(item, payload, pagination)
        stop = None
        if pagination_type != "none":
            if next_url is None:
                stop = "natural_end"
            elif not added and pagination_type != "cursor":
                stop = "no_new_items"
            else:
                stop = self._schedule_next_page(
                    item, next_url, state, max_pages=pagination.get("max_pages", 20)
                )
        elif not added:
            stop = "no_new_items"
        return "DONE", {
            "items": len(items),
            "added": added,
            "next": next_url,
            "stop": stop,
            "pagination": pagination,
        }

    def _next_public_json_url(
        self, item: WorkItem, payload: Any, pagination: dict[str, Any]
    ) -> tuple[str | None, dict[str, Any]]:
        pagination_type = str(pagination.get("type", "none"))
        if pagination_type == "none":
            return None, {}
        if pagination_type == "page_param":
            param = str(pagination.get("param", "page"))
            page = int(item.result.get("page", 1)) + 1
            return _with_query(item.url, {param: page}), {"page": page}
        if pagination_type == "offset":
            offset = int(item.result.get("offset", pagination.get("offset", 0)))
            page_size = int(pagination.get("page_size", 20))
            total = _json_get(payload, str(pagination.get("total_path", "")))
            if isinstance(total, int) and offset + page_size >= total:
                return None, {}
            next_offset = offset + page_size
            next_url = _with_query(
                item.url,
                {
                    str(pagination.get("offset_param", "offset")): next_offset,
                    str(pagination.get("limit_param", "limit")): page_size,
                },
            )
            return next_url, {
                "offset": next_offset,
                "page": int(item.result.get("page", 1)) + 1,
            }
        if pagination_type == "cursor":
            next_cursor = _json_get(
                payload, str(pagination.get("next_cursor_path", ""))
            )
            if not next_cursor:
                return None, {}
            next_url = _with_query(
                item.url,
                {str(pagination.get("cursor_param", "cursor")): next_cursor},
            )
            return next_url, {
                "cursor": next_cursor,
                "page": int(item.result.get("page", 1)) + 1,
            }
        return None, {}

    def _shopify_json_unavailable(
        self, item: WorkItem, reason: str
    ) -> tuple[str, dict[str, Any]]:
        self._shopify_stats["blocked"] = (
            int(self._shopify_stats.get("blocked", 0)) + 1
        )
        self._event(
            "shopify_json_unavailable",
            url=item.url,
            reason=reason,
        )
        return self._failure(
            item,
            "blocked",
            "shopify_json_unavailable",
            reason_detail=reason,
        )

    def _process_shopify_json(
        self, item: WorkItem, result: Any
    ) -> tuple[str, dict[str, Any]]:
        if self._shopify is None:
            return self._failure(item, "permanent", "shopify_source_not_configured")
        if result.meta.get("challenge_suspected"):
            return self._shopify_json_unavailable(item, "challenge")
        if result.status == 0:
            return self._shopify_json_unavailable(
                item, result.error or "transport_error"
            )
        if result.status in {401, 403, 429} or 500 <= result.status < 600:
            return self._shopify_json_unavailable(item, f"http_{result.status}")
        if not result.ok:
            return self._shopify_json_unavailable(item, f"http_{result.status}")
        try:
            payload = parse_products_payload(result.body)
            products = self._shopify.products(payload)
        except ShopifySourceError as exc:
            self._shopify_stats["blocked"] = (
                int(self._shopify_stats.get("blocked", 0)) + 1
            )
            self._event(
                "shopify_json_unavailable",
                url=item.url,
                reason=exc.reason,
                detail=exc.detail,
            )
            return self._failure(
                item,
                "blocked",
                "shopify_json_unavailable",
                reason_detail=exc.reason,
                detail=exc.detail,
            )

        page = int(item.result.get("page", 1))
        remaining = self._remaining_product_limit()
        added = 0
        direct = 0
        fallback = 0
        skipped = 0
        for entry in products:
            if remaining <= 0:
                break
            try:
                product = self._shopify.to_extracted(entry, base_url=item.url)
            except ShopifySourceError as exc:
                skipped += 1
                self._shopify_stats["invalid"] = (
                    int(self._shopify_stats.get("invalid", 0)) + 1
                )
                self._event(
                    "shopify_json_product_skipped",
                    url=item.url,
                    reason=exc.reason,
                    detail=exc.detail,
                )
                continue
            source_url = str(product.values.get("source_url") or "")
            if not source_url or not self._is_allowed_url(source_url):
                skipped += 1
                self._shopify_stats["invalid"] = (
                    int(self._shopify_stats.get("invalid", 0)) + 1
                )
                self._event(
                    "shopify_json_product_skipped",
                    url=item.url,
                    reason="source_url_not_allowed",
                    detail=source_url,
                )
                continue
            is_direct = product.description_status == "complete"
            if is_direct:
                reasons = validate_product(product, self.rule.product_plan())
                if reasons:
                    skipped += 1
                    self._shopify_stats["invalid"] = (
                        int(self._shopify_stats.get("invalid", 0)) + 1
                    )
                    self._event(
                        "shopify_json_product_skipped",
                        url=item.url,
                        reason="validation_error",
                        detail=", ".join(reasons),
                    )
                    continue
            if self._add_product_item(
                source_url,
                parent=item.url,
                source="shopify_json",
                result={
                    "shopify_prefetch": self._shopify.prefetch(product),
                    "shopify_direct": is_direct,
                },
            ):
                added += 1
                remaining -= 1
                if is_direct:
                    direct += 1
                else:
                    fallback += 1
            else:
                skipped += 1

        max_pages = (
            None
            if self.task.input.get("collection_mode") == "formal"
            else self._shopify.max_pages
        )
        next_url = None
        if (
            remaining > 0
            and products
            and (max_pages is None or page < max_pages)
            and (max_pages is not None or len(products) >= self._shopify.page_size)
        ):
            next_url = self._shopify.next_page_url(item.url, page + 1)
            self._add_navigation(
                next_url,
                source="shopify_json",
                parent=item.url,
                result={"page": page + 1, "limit": self._shopify.page_size},
            )

        if (
            max_pages is not None
            and page >= max_pages
            and len(products) >= self._shopify.page_size
        ):
            self._note_discovery_limit("Shopify product source reached max_pages")
        self._shopify_stats["pages"] = int(self._shopify_stats.get("pages", 0)) + 1
        self._shopify_stats["products_seen"] = (
            int(self._shopify_stats.get("products_seen", 0)) + len(products)
        )
        self._shopify_stats["items_added"] = (
            int(self._shopify_stats.get("items_added", 0)) + added
        )
        self._shopify_stats["direct"] = (
            int(self._shopify_stats.get("direct", 0)) + direct
        )
        self._shopify_stats["fallback"] = (
            int(self._shopify_stats.get("fallback", 0)) + fallback
        )
        self._event(
            "shopify_json_page",
            url=item.url,
            page=page,
            products=len(products),
            added=added,
            direct=direct,
            fallback=fallback,
            skipped=skipped,
            next=next_url,
        )
        return "DONE", {
            "page": page,
            "products": len(products),
            "added": added,
            "direct": direct,
            "fallback": fallback,
            "skipped": skipped,
            "next": next_url,
        }

    def _finish_shopify_prefetch(
        self,
        item: WorkItem,
        prefetch: dict[str, Any],
        *,
        html_product: Any = None,
        fallback_reason: str | None = None,
    ) -> tuple[str, dict[str, Any]]:
        if self._shopify is None:
            return self._failure(item, "permanent", "shopify_source_not_configured")
        try:
            product = self._shopify.from_prefetch(prefetch)
        except ShopifySourceError as exc:
            return self._failure(
                item, "permanent", "shopify_prefetch_invalid", detail=exc.detail
            )
        if html_product is not None:
            product = self._shopify.merge(product, html_product)
        if fallback_reason is not None:
            product = self._shopify.mark_fallback_failed(product, fallback_reason)
            self._event(
                "shopify_description_fallback_failed",
                url=item.url,
                reason=fallback_reason,
            )
        plan = self.rule.product_plan()
        reasons = validate_product(product, plan)
        if reasons:
            return self._failure(
                item,
                "permanent",
                "validation_error",
                reasons=reasons,
            )
        canonical = str(product.values.get("source_url") or item.url)
        if not self._is_allowed_url(canonical):
            return self._failure(
                item,
                "permanent",
                "source_url_not_allowed",
                url=canonical,
            )
        if canonical in self._seen_canonical:
            return "EXCLUDED", {"reasons": ["duplicate_canonical"]}
        self._seen_canonical.add(canonical)
        product.values["source_url"] = canonical
        record = build_record(product)
        payload = _record_payload(record)
        return "DONE", {
            "status": "valid",
            "name": record.name,
            "price_amount": record.price_amount,
            "price_currency": record.price_currency,
            "description_fallback": fallback_reason,
            "product": payload,
        }

    def _process_html_index(
        self, item: WorkItem, result: Any
    ) -> tuple[str, dict[str, Any]]:
        page = HtmlPage(result.body, result.url)
        selector = (
            item.result.get("link_selector")
            or self.rule.discovery.get("link_selector", "")
        )
        depth = int(item.result.get("depth", 0))
        max_depth = int(item.result.get("max_depth", 2))
        patterns = [
            re.compile(pattern)
            for pattern in item.result.get("category_patterns", [])
        ]
        products = 0
        categories = 0
        links = 0
        for element in page.select(selector, "discovery.html_index.link_selector"):
            href = element.get("href")
            if not href:
                continue
            absolute = urljoin(item.url, href.strip())
            if not self._is_allowed_url(absolute):
                continue
            links += 1
            if self._is_product_candidate(absolute):
                if self._add_product_item(
                    absolute, parent=item.url, source="html_index"
                ):
                    products += 1
                continue
            parsed = urlparse(absolute)
            if not any(pattern.search(parsed.path) for pattern in patterns):
                continue
            if depth >= max_depth:
                if self._is_new_navigation(absolute):
                    self._note_discovery_limit("HTML index reached max_depth")
                continue
            if self._add_navigation(
                absolute,
                source="html_index",
                parent=item.url,
                result={**item.result, "depth": depth + 1},
            ):
                categories += 1
        return "DONE", {
            "links": links,
            "added_products": products,
            "added_categories": categories,
            "depth": depth,
        }

    def _listing_advance(self, item: WorkItem) -> dict[str, Any]:
        """Return the listing advance config from the item or its source."""
        advance = item.result.get("advance")
        if isinstance(advance, dict) and advance:
            return advance
        for source in self.rule.sources:
            if str(source.get("type")) != "listing":
                continue
            source_url = str(source.get("url") or source.get("seed") or "")
            if source_url and _normalize_url(source_url) == item.normalized_url:
                source_advance = source.get("advance")
                if isinstance(source_advance, dict):
                    return dict(source_advance)
        return {}

    def _listing_selector(self, item: WorkItem) -> Any:
        """Return the listing link selector from the item or its source.

        Re-seeded or restored navigation items may not carry
        ``link_selector`` in ``item.result``; fall back to the matching rule
        source instead of requiring a top-level discovery selector.
        """
        selector = item.result.get("link_selector")
        if selector:
            return selector
        for source in self.rule.sources:
            if str(source.get("type")) != "listing":
                continue
            source_url = str(source.get("url") or source.get("seed") or "")
            if source_url and _normalize_url(source_url) == item.normalized_url:
                selector = source.get("product_link_selector")
                if selector:
                    return selector
        return self.rule.discovery.get("link_selector") or ""

    def _listing_row_config(self, item: WorkItem) -> dict[str, Any] | None:
        row = item.result.get("row_extract")
        if isinstance(row, dict) and row:
            return row
        for source in self.rule.sources:
            if str(source.get("type")) != "listing":
                continue
            source_url = str(source.get("url") or source.get("seed") or "")
            if source_url and _normalize_url(source_url) == item.normalized_url:
                source_row = source.get("row")
                if isinstance(source_row, dict):
                    return dict(source_row)
        return None

    def _listing_item_selector(
        self, item: WorkItem, advance: dict[str, Any]
    ) -> Any:
        row_config = self._listing_row_config(item)
        if row_config:
            return advance.get("item_selector") or row_config.get("selector") or ""
        return self._listing_selector(item)

    def _process_listing(
        self, item: WorkItem, result: Any
    ) -> tuple[str, dict[str, Any]]:
        page = HtmlPage(result.body, result.url)
        remaining = self._remaining_product_limit()
        if remaining <= 0:
            return "DONE", {"links": 0, "added": 0, "limit_reached": True}
        selector = self._listing_selector(item)
        row_config = self._listing_row_config(item)
        rows_stats: dict[str, int] | None = None
        if row_config:
            extracted = extract_rows(
                page,
                row_config,
                self.rule.product_plan(),
                link_selector=selector,
                limit=remaining,
            )
            rows_stats = dict(extracted.stats)
            urls = [candidate.source_url for candidate in extracted.candidates]
            added = 0
            for candidate in extracted.candidates:
                if self._add_product_item(
                    candidate.source_url,
                    parent=item.url,
                    source="listing",
                    result={"row_candidate": candidate.to_result()},
                ):
                    added += 1
        else:
            urls = discover_urls(
                page,
                self.rule.raw,
                limit=remaining,
                selector=selector or None,
            )
            added = 0
            for url in urls:
                if self._add_product_item(url, parent=item.url, source="listing"):
                    added += 1
        advance = self._listing_advance(item) or {"type": "none"}
        advance_type = advance.get("type")
        current = int(item.result.get("page", 1))
        next_url = (
            self._next_listing_url(item, page, advance)
            if added or advance_type == "next_link"
            else None
        )
        stop = "no_new_items" if not added else None
        if next_url:
            max_pages = advance.get("max_pages")
            if max_pages is None:
                max_pages = self.rule.discovery.get("limits", {}).get("max_pages")
            stop = self._schedule_next_page(
                item, next_url, {"page": current + 1}, max_pages=max_pages
            )
        elif advance_type == "next_link":
            stop = "natural_end"
        payload: dict[str, Any] = {
            "links": len(urls),
            "added": added,
            "next": next_url,
            "stop": stop,
            "advance": advance,
        }
        if rows_stats is not None:
            payload["rows"] = rows_stats
        advance_stats = result.meta.get("advance")
        if advance_stats:
            payload["advance"] = advance_stats
            if advance_stats.get("stop") == "MAX_STEPS":
                self._note_discovery_limit("browser listing reached its action limit")
        return "DONE", payload

    def _next_listing_url(
        self, item: WorkItem, page: HtmlPage, advance: dict[str, Any]
    ) -> str | None:
        advance_type = str(advance.get("type", "none"))
        if advance_type not in {"page_param", "next_link"}:
            return None
        current = int(item.result.get("page", 1))
        if advance_type == "page_param":
            param = str(advance.get("param", "page"))
            return _with_query(page.url or item.url, {param: current + 1})
        selector = advance.get("selector") or "a[rel=next]"
        elements = page.select(selector, "discovery.sources[].advance.selector")
        if not elements:
            return None
        href = elements[0].get("href")
        if not href:
            return None
        return urljoin(item.url, href.strip())

    def _process_sitemap(
        self, item: WorkItem, result: Any
    ) -> tuple[str, dict[str, Any]]:
        body = result.body
        compressed = body[:2] == b"\x1f\x8b"
        content_encoding = result.meta.get("content_encoding")
        sitemap_evidence = {
            "compressed": compressed,
            "compression": "gzip" if compressed else "none",
            "origin": item.result.get("origin"),
            "content_encoding": (
                str(content_encoding).strip() or None
                if content_encoding is not None
                else None
            ),
        }
        if compressed:
            body, gzip_reason, gzip_error = _decompress_sitemap(body)
            if gzip_reason is not None:
                return "FAILED", {
                    **sitemap_evidence,
                    "reason": gzip_reason,
                    "failure_class": "permanent",
                    "error": gzip_error,
                }
        if len(body) > MAX_SITEMAP_XML_BYTES:
            return "FAILED", {
                **sitemap_evidence,
                "reason": "sitemap_too_large",
                "failure_class": "permanent",
                "error": f"sitemap exceeds {MAX_SITEMAP_XML_BYTES} bytes",
            }
        try:
            root = ET.fromstring(body)
        except ET.ParseError as exc:
            return "FAILED", {
                **sitemap_evidence,
                "reason": "sitemap_parse_error",
                "failure_class": "permanent",
                "error": str(exc),
            }

        root_name = _local_name(root.tag).lower()
        locations = [
            element.text.strip()
            for element in root.iter()
            if _local_name(element.tag).lower() == "loc" and element.text
        ]
        if root_name == "sitemapindex":
            patterns = [
                re.compile(pattern)
                for pattern in item.result.get("sitemap_patterns", [])
            ]
            children = [
                location
                for location in locations
                if not patterns
                or any(pattern.search(location) for pattern in patterns)
            ]
            added = 0
            skipped = 0
            limit = self._max_sitemaps
            selected = children if limit is None else children[:limit]
            for location in selected:
                if not self._is_allowed_url(location):
                    skipped += 1
                    continue
                if self._add_navigation(
                    location,
                    source="sitemap",
                    parent=item.url,
                    result={
                        "sitemap_patterns": [],
                        "origin": "sitemap_index",
                    },
                ):
                    added += 1
                else:
                    skipped += 1
            if limit is not None and any(
                self._is_new_navigation(url) for url in children[limit:]
            ):
                self._note_discovery_limit("sitemap index reached max_sitemaps")
            return "DONE", {
                **sitemap_evidence,
                "sitemap_type": "index",
                "children": len(locations),
                "matched": len(children),
                "added": added,
                "skipped": skipped,
            }

        if root_name == "urlset":
            candidates = 0
            added = 0
            excluded = 0
            for location in locations:
                if not self._is_product_candidate(location):
                    excluded += 1
                    continue
                candidates += 1
                if self._add_product_item(
                    location, parent=item.url, source="sitemap"
                ):
                    added += 1
            return "DONE", {
                **sitemap_evidence,
                "sitemap_type": "urlset",
                "locations": len(locations),
                "product_candidates": candidates,
                "added": added,
                "excluded": excluded,
            }

        return "FAILED", {
            **sitemap_evidence,
            "reason": "unsupported_sitemap_root",
            "failure_class": "permanent",
            "root": root_name,
        }

    def _is_product_candidate(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        if not self._is_allowed_url(url):
            return False
        if self._includes and not any(
            pattern.search(parsed.path) for pattern in self._includes
        ):
            return False
        if any(pattern.search(url) for pattern in self._excludes):
            return False
        return not (
            self._product_patterns
            and not any(
                pattern.search(parsed.path) for pattern in self._product_patterns
            )
        )

    def _failure(
        self,
        item: WorkItem,
        failure_class: str,
        reason: str,
        **extra: Any,
    ) -> tuple[str, dict[str, Any]]:
        result = {
            "reason": reason,
            "failure_class": failure_class,
            "attempts": item.attempts,
            **extra,
        }
        if failure_class == "transient" and item.attempts < self._max_attempts():
            delay = self._retry_delay(item.attempts)
            if delay > 0:
                time.sleep(delay)
            result["retryable"] = True
            return "PENDING", result
        return "FAILED", result

    def _max_attempts(self) -> int:
        return max(1, int(self.task.limits.get("max_attempts", 2)))

    def _retry_delay(self, attempt: int) -> float:
        raw = self.task.limits.get("retry_backoff_ms")
        if raw is None:
            raw = self.rule.fetch.get("retry", {}).get("backoff_ms", 1000)
        base = max(float(raw), 0.0) / 1000
        return min(base * (2 ** max(attempt - 1, 0)), 5.0)

    def _seed_sources(self) -> None:
        if self._target_product:
            self._add_product_item(self._target_product, parent="seed", source="seed")
            return
        seeds = self.task.input.get("seed_urls")
        if isinstance(seeds, list):
            for raw in seeds:
                url = str(raw).strip()
                if not url or not self._is_allowed_url(url):
                    continue
                self._add_product_item(url, parent="seed", source="seed")
        if self.task.input.get("discover", True) is False:
            return
        if self._shopify is not None and self.task.task_type == "product":
            self._add_navigation(
                self._shopify.first_page_url(),
                source="shopify_json",
                result={"page": 1, "limit": self._shopify.page_size},
            )
        for source in self.rule.sources:
            source_type = str(source.get("type", "entry_links"))
            if source_type == "entry_links":
                self._add_navigation(
                    str(source.get("url") or self.rule.entry_url),
                    source="entry_links",
                )
            elif source_type == "adapter":
                self._seed_adapter(source)
            elif source_type == "sitemap":
                patterns = source.get("sitemap_patterns", [])
                seen: set[str] = set()
                for url in source.get("urls") or []:
                    key = _normalize_url(str(url))
                    if key in seen:
                        continue
                    seen.add(key)
                    self._add_navigation(
                        str(url),
                        source="sitemap",
                        result={
                            "sitemap_patterns": patterns,
                            "origin": "rule",
                        },
                    )
                for url in self._robots_sitemaps:
                    key = _normalize_url(url)
                    if key in seen:
                        continue
                    seen.add(key)
                    self._add_navigation(
                        url,
                        source="sitemap",
                        result={
                            "sitemap_patterns": patterns,
                            "origin": "robots",
                        },
                    )
            elif source_type == "listing":
                url = str(source.get("url") or source.get("seed") or "")
                if not url:
                    continue
                advance = dict(source.get("advance") or {"type": "none"})
                for key in ("max_pages", "start"):
                    if key in source and key not in advance:
                        advance[key] = source[key]
                page = int(advance.get("start", 1))
                if advance.get("type") == "page_param" and self.task.input.get("target_entry"):
                    param = str(advance.get("param", "page"))
                    query = dict(parse_qsl(urlparse(url).query, keep_blank_values=True))
                    value = query.get(param, "")
                    if re.fullmatch(r"[0-9]{1,9}", value) and int(value) > 0:
                        page = int(value)
                listing_result: dict[str, Any] = {
                    "advance": advance,
                    "page": page,
                    "link_selector": source.get("product_link_selector")
                    or self.rule.discovery.get("link_selector", ""),
                }
                if isinstance(source.get("row"), dict):
                    listing_result["row_extract"] = dict(source["row"])
                self._add_navigation(
                    url,
                    source="listing",
                    result=listing_result,
                )
            elif source_type == "html_index":
                url = str(source.get("url") or source.get("seed") or "")
                if not url:
                    continue
                self._add_navigation(
                    url,
                    source="html_index",
                    result={
                        "depth": 0,
                        "max_depth": int(source.get("max_depth", 2)),
                        "link_selector": source.get("link_selector")
                        or self.rule.discovery.get("link_selector", ""),
                        "category_patterns": source.get("category_patterns", []),
                    },
                )
            elif source_type == "public_json":
                url = str(source.get("url") or "")
                if not url:
                    continue
                pagination = source.get("pagination", {"type": "none"})
                self._add_navigation(
                    url,
                    source="public_json",
                    result={
                        "items_path": source.get("items_path"),
                        "url_field": source.get("url_field"),
                        "url_template": source.get("url_template"),
                        "pagination": pagination,
                        "page": int(pagination.get("start", 1)),
                        "offset": int(pagination.get("offset", 0)),
                        "cursor": None,
                    },
                )

    def _seed_adapter(self, source: dict[str, Any]) -> None:
        runtime = self.rule.runtime
        adapter_id = str(runtime.get("adapter_id") or "")
        adapter_version = str(runtime.get("adapter_version") or "")
        entrypoint_value = str(runtime.get("entrypoint") or "")
        entrypoint = (self.rule.path.parent / entrypoint_value).resolve()
        entry_url = str(source.get("url") or self.rule.entry_url)
        advance = source.get("advance") or {}
        if not isinstance(advance, dict):
            raise AdapterError("adapter_context", "source.advance must be an object")
        max_items = self._remaining_product_limit()
        if max_items <= 0:
            return
        raw_seconds = self.task.limits.get("max_seconds")
        task_seconds = (
            ADAPTER_SAFETY_SECONDS
            if raw_seconds is None
            else max(1, int(raw_seconds))
        )
        source_seconds = source.get("max_seconds")
        max_seconds = (
            min(task_seconds, int(source_seconds)) if source_seconds else task_seconds
        )
        max_batches = int(source.get("max_batches", advance.get("max_batches", 10)))
        item_key = "max_urls" if self.task.task_type == "discovery" else "max_products"
        if self.task.limits.get(item_key) is None:
            max_batches = max(max_batches, UNLIMITED_BATCHES)
        source_browser = source.get("browser")
        browser_config = (
            source_browser
            if isinstance(source_browser, dict)
            else self.rule.fetch.get("browser")
        )
        browser = dict(browser_config) if isinstance(browser_config, dict) else {}
        browser.setdefault("headless", True)
        profile_mode = str(browser.pop("profile_mode", "ephemeral")).strip().lower()
        if profile_mode not in {"ephemeral", "task"}:
            raise AdapterError(
                "adapter_context",
                f"unsupported browser.profile_mode {profile_mode!r}",
            )
        self._adapter_use_profile = profile_mode == "task"
        if self._adapter_use_profile:
            if self.adapter_profile_dir.exists():
                self._cleanup_adapter_profile()
            browser["profile_dir"] = str(self.adapter_profile_dir)
            register_path(
                self.store,
                self.task.task_id,
                self.adapter_profile_dir,
                resource_id="adapter-profile",
                lease_token=self.lease.token,
            )
        else:
            browser.pop("profile_dir", None)
        context = {
            "plan_id": self.rule.rule_id,
            "plan_version": self.rule.rule_version,
            "adapter_id": adapter_id,
            "adapter_version": adapter_version,
            "task_id": self.task.task_id,
            "task_type": self.task.task_type,
            "entry_url": entry_url,
            "scope": self.rule.scope,
            "limits": {
                "max_items": max_items,
                "max_batches": max_batches,
                "max_seconds": max_seconds,
            },
            "browser": browser,
            "advance": dict(advance),
        }
        write_json(self.adapter_context_path, context)
        command = (
            [sys.executable, str(entrypoint)]
            if entrypoint.suffix.lower() == ".py"
            else [str(entrypoint)]
        )
        command.extend(["--context", str(self.adapter_context_path)])
        self._event(
            "adapter_started",
            adapter_id=adapter_id,
            adapter_version=adapter_version,
            entry_url=entry_url,
            max_items=max_items,
            max_batches=max_batches,
            max_seconds=max_seconds,
        )
        popen_kwargs: dict[str, Any] = {}
        if os.name == "nt":
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            popen_kwargs["start_new_session"] = True
        try:
            process = subprocess.Popen(
                command,
                cwd=str(self.rule.path.parent),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **popen_kwargs,
            )
        except OSError as exc:
            self._cleanup_adapter_profile()
            raise AdapterError(
                "adapter_start", f"{type(exc).__name__}: {exc}", "transient"
            ) from exc
        register_process(
            self.store,
            self.task.task_id,
            process,
            resource_id="adapter-process",
            lease_token=self.lease.token,
        )
        try:
            stdout, stderr = process.communicate(timeout=max_seconds + ADAPTER_EXIT_GRACE_SECONDS)
        except subprocess.TimeoutExpired as exc:
            self._kill_adapter_tree(process)
            try:
                partial_stdout, _ = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                partial_stdout = ""
            write_text(self.adapter_ndjson_path, partial_stdout or "")
            raise AdapterError(
                "adapter_timeout",
                f"adapter exceeded {max_seconds} seconds",
                "transient",
            ) from exc
        finally:
            self.store.remove_resource(self.task.task_id, "adapter-process")
            self._cleanup_adapter_profile()
        stdout = stdout or ""
        stderr = stderr or ""
        write_text(self.adapter_ndjson_path, stdout)
        events = self._parse_adapter_events(stdout)
        errors = [event for event in events if event.get("event") == "error"]
        if errors:
            error = errors[0]
            raise AdapterError(
                str(error.get("reason") or "adapter_error"),
                str(error.get("detail") or error),
                str(error.get("failure_class") or "permanent"),
            )
        if process.returncode != 0:
            detail = stderr.strip() or f"adapter exited with {process.returncode}"
            raise AdapterError("adapter_exit", detail, "transient")
        discovered = next(
            (event for event in events if event.get("event") == "discovered"), None
        )
        done = next(
            (event for event in reversed(events) if event.get("event") == "done"),
            None,
        )
        if discovered is None or done is None:
            raise AdapterError(
                "adapter_incomplete",
                "adapter must emit discovered and done events",
            )
        urls = discovered.get("urls")
        if not isinstance(urls, list):
            raise AdapterError("adapter_invalid", "discovered.urls must be a list")
        added = 0
        skipped = 0
        for raw_url in urls:
            if not isinstance(raw_url, str):
                skipped += 1
                continue
            url = raw_url.strip()
            if not url or not self._is_product_candidate(url):
                skipped += 1
                continue
            if self._add_product_item(url, parent=entry_url, source="adapter"):
                added += 1
            else:
                skipped += 1
        stats = {
            "adapter_id": adapter_id,
            "adapter_version": adapter_version,
            "entrypoint": entrypoint_value,
            "protocol": runtime.get("protocol"),
            "entry_url": entry_url,
            "returncode": process.returncode,
            "stop": done.get("stop"),
            "batches": done.get("batches"),
            "items": done.get("items"),
            "rendered": done.get("rendered"),
            "recycled": done.get("recycled"),
            "requests": done.get("requests"),
            "elapsed_ms": done.get("elapsed_ms"),
            "url_changes": done.get("url_changes"),
            "discovered": len(urls),
            "added": added,
            "skipped": skipped,
            "context_path": str(self.adapter_context_path),
            "ndjson_path": str(self.adapter_ndjson_path),
            "profile_mode": profile_mode,
            "profile_dir": (
                str(self.adapter_profile_dir) if self._adapter_use_profile else None
            ),
            "profile_removed": (
                not self.adapter_profile_dir.exists()
                if self._adapter_use_profile
                else None
            ),
        }
        self._adapter_stats = stats
        self._event("adapter_finished", **stats)
        if done.get("stop") in {"MAX_STEPS", "MAX_BATCHES", "MAX_ITEMS", "MAX_REQUESTS", "BUDGET_EXHAUSTED"}:
            self._note_discovery_limit(f"discovery adapter reported {done['stop']}")
        if added == 0 and self.store.count_items(self.task.task_id, "product") == 0:
            raise AdapterError(
                "adapter_empty", "adapter returned no usable product URLs"
            )

    def _cleanup_adapter_profile(self) -> bool:
        if not self._adapter_use_profile:
            return True
        path = self.adapter_profile_dir
        if not path.exists():
            self.store.remove_resource(self.task.task_id, "adapter-profile")
            return True
        for attempt in range(2):
            try:
                shutil.rmtree(path)
                break
            except OSError:
                if attempt == 0:
                    self._kill_processes_using_path(path)
                    time.sleep(0.2)
        if path.exists():
            self._event("adapter_profile_left", path=str(path))
            return False
        self.store.remove_resource(self.task.task_id, "adapter-profile")
        return True

    @staticmethod
    def _kill_processes_using_path(path: Path) -> None:
        """Best-effort cleanup of Chromium processes holding an adapter profile."""
        target = str(path)
        if os.name == "nt":
            script = (
                "Get-CimInstance Win32_Process | "
                "Where-Object { $_.CommandLine -and "
                "$_.CommandLine.Contains($env:ECOM_ADAPTER_PROFILE) } | "
                "ForEach-Object { Stop-Process -Id $_.ProcessId -Force "
                "-ErrorAction SilentlyContinue }"
            )
            env = dict(os.environ)
            env["ECOM_ADAPTER_PROFILE"] = target
            try:
                subprocess.run(
                    [
                        "powershell",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        script,
                    ],
                    check=False,
                    capture_output=True,
                    timeout=10,
                    env=env,
                )
            except OSError:
                return
            return
        proc_root = Path("/proc")
        if proc_root.is_dir():
            for entry in proc_root.iterdir():
                if not entry.name.isdigit():
                    continue
                pid = int(entry.name)
                if pid in {os.getpid(), os.getppid()}:
                    continue
                try:
                    command = (entry / "cmdline").read_bytes()
                except OSError:
                    continue
                if target.encode() not in command:
                    continue
                try:
                    os.kill(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    continue
            return
        try:
            listing = subprocess.run(
                ["ps", "-eo", "pid=,args="],
                check=False,
                capture_output=True,
                text=True,
                timeout=10,
            ).stdout
        except OSError:
            return
        for line in listing.splitlines():
            pid_text, _, command = line.strip().partition(" ")
            if not pid_text.isdigit() or target not in command:
                continue
            pid = int(pid_text)
            if pid in {os.getpid(), os.getppid()}:
                continue
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                continue

    @staticmethod
    def _kill_adapter_tree(process: subprocess.Popen[str]) -> None:
        if process.poll() is not None:
            return
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                check=False,
                capture_output=True,
            )
            return
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            process.kill()

    @staticmethod
    def _parse_adapter_events(raw: str) -> list[dict[str, Any]]:
        events: list[dict[str, Any]] = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                raise AdapterError(
                    "adapter_invalid_ndjson", f"invalid NDJSON line: {exc}"
                ) from exc
            if not isinstance(payload, dict) or not payload.get("event"):
                raise AdapterError(
                    "adapter_invalid_ndjson", "each line needs an event field"
                )
            events.append(payload)
        return events

    def _schedule_next_page(
        self, item: WorkItem, url: str, state: dict[str, Any], *, max_pages: int | None
    ) -> str | None:
        if (
            self.task.input.get("collection_mode") != "formal"
            and max_pages is not None
            and int(item.result.get("page", 1)) >= max(1, int(max_pages))
        ):
            return "max_pages"
        return self._enqueue_navigation(
            url, source=item.discovered_from, parent=item.url, result={**item.result, **state}
        )

    def _add_navigation(
        self,
        url: str,
        *,
        source: str,
        parent: str | None = None,
        result: dict[str, Any] | None = None,
    ) -> bool:
        return self._enqueue_navigation(url, source=source, parent=parent, result=result) is None

    def _enqueue_navigation(
        self,
        url: str,
        *,
        source: str,
        parent: str | None,
        result: dict[str, Any] | None,
    ) -> str | None:
        """Queue a navigation item or report why it was not queued."""
        advance = (result or {}).get("advance")
        if not self._navigation_allowed(url, advance):
            return "next_outside_scope"
        if (
            self._max_navigation is not None
            and self.store.count_items(self.task.task_id, "navigation")
            >= self._max_navigation
        ):
            if self._is_new_navigation(url, advance):
                self._note_discovery_limit("navigation queue reached max_navigation")
            return "max_navigation"
        normalized = _normalize_url(url)
        item_id = hashlib.sha1(f"nav:{normalized}".encode()).hexdigest()[:16]
        added = self.store.add_item(
            WorkItem(
                task_id=self.task.task_id,
                item_id=item_id,
                item_type="navigation",
                url=url,
                normalized_url=normalized,
                stage="discover",
                state="PENDING",
                parent_url=parent,
                discovered_from=source,
                result=result or {},
            ),
            lease=self.lease,
        )
        return None if added else "next_already_scheduled"

    def _navigation_allowed(self, url: str, advance: dict[str, Any] | None = None) -> bool:
        target = self.task.input.get("target_entry")
        page_param = str(advance.get("param", "page")) if advance and advance.get("type") == "page_param" else None
        return self._is_allowed_url(url) and (
            not target or within_target_navigation(url, target, page_param=page_param)
        )

    def _is_new_navigation(self, url: str, advance: dict[str, Any] | None = None) -> bool:
        if self.task.input.get("collection_mode") != "formal" or not self._navigation_allowed(url, advance):
            return False
        if self.task.counters.get("discovery_limit"):
            return False
        normalized = _normalize_url(url)
        return all(
            item.normalized_url != normalized
            for item in self.store.items(self.task.task_id, "navigation")
        )

    def _note_discovery_limit(self, detail: str) -> None:
        if self.task.input.get("collection_mode") != "formal":
            return
        # Preserve the first proven truncation across pauses and worker replacement.
        with self._write_lock:
            if "discovery_limit" not in self.task.counters:
                self.task.counters["discovery_limit"] = detail
                self.store.update_task(self.task.task_id, lease=self.lease, counters=self.task.counters)

    def _add_product_item(
        self,
        url: str,
        *,
        parent: str,
        source: str = "entry_links",
        result: dict[str, Any] | None = None,
    ) -> bool:
        if self._remaining_product_limit() <= 0:
            return False
        normalized = _normalize_url(url)
        item_id = hashlib.sha1(normalized.encode()).hexdigest()[:16]
        discovery = self.task.task_type == "discovery"
        state = "DONE" if discovery else "PENDING"
        item_result = (
            {"status": "discovered", "source": parent}
            if discovery
            else dict(result or {})
        )
        item = WorkItem(
            task_id=self.task.task_id,
            item_id=item_id,
            item_type="product",
            url=url,
            normalized_url=normalized,
            stage="discover" if discovery else "fetch",
            state=state,
            parent_url=parent,
            discovered_from=source,
            result=item_result,
        )
        added = self.store.add_item(item, lease=self.lease)
        if added and discovery:
            self._append_jsonl(
                self.items_path,
                {
                    "ts": utc_now(),
                    "item_id": item.item_id,
                    "item_type": "product",
                    "url": url,
                    "state": state,
                    "result": item_result,
                },
            )
            self._event("url_discovered", url=url, source=parent)
        return added

    def _finish_item(
        self,
        item: WorkItem,
        state: str,
        result: dict[str, Any],
        *,
        accept: bool = True,
    ) -> None:
        self.store.assert_lease(self.lease)
        current = self.store.get_task(self.task.task_id)
        if accept and current is not None and current.state in {"CANCELLING", "CANCELLED"}:
            accept = False
        if not accept and state == "DONE":
            state = "FAILED"
            result = {"reason": "task_cancelled", "failure_class": "blocked"}
        product = result.pop("product", None) if state == "DONE" and accept else None
        if product is not None:
            result["source_url"] = product.get("source_url")
            result["product_preview"] = _preview_payload(product)
        failure_class = result.get("failure_class")
        stored_state = self.store.mark_item(
            item.task_id,
            item.item_id,
            state,
            {**result, "product_record": product} if product is not None else result,
            failure_class=failure_class,
            lease=self.lease,
        )
        if stored_state != state:
            state = stored_state
            failure_class = "blocked"
            result = {"reason": "task_cancelled", "failure_class": failure_class}
        elif product is not None:
            self._append_product(product)
        self._append_jsonl(
            self.items_path,
            {
                "ts": utc_now(),
                "item_id": item.item_id,
                "item_type": item.item_type,
                "url": item.url,
                "state": state,
                "failure_class": failure_class,
                "result": result,
            },
        )
        fetch_info = self._fetch_info.pop(item.item_id, None)
        event_payload: dict[str, Any] = {
            "item_type": item.item_type,
            "url": item.url,
            "state": state,
            "failure_class": failure_class,
            "source": item.discovered_from,
        }
        if fetch_info:
            event_payload.update(fetch_info)
        self._event("item_finished", **event_payload)

    def _stop_result(self, exc: StopTask) -> dict[str, Any]:
        result: dict[str, Any] = {
            "reason": exc.reason.lower(),
            "failure_class": exc.failure_class,
            "detail": exc.detail,
        }
        if exc.detail_code:
            result["detail_code"] = exc.detail_code
        if exc.evidence:
            result["evidence"] = dict(exc.evidence)
        return result

    def _access_evidence(
        self, item: WorkItem, result: Any, code: str
    ) -> dict[str, Any]:
        engine_info = self._engine_info()
        engine = str(result.meta.get("engine") or "")
        if not engine:
            engines = engine_info.get("engines_used") or []
            engine = ",".join(str(value) for value in engines)
        return {
            "code": code,
            "kind": "challenge" if code == "challenge_unresolved" else "http",
            "url": item.url,
            "status": result.status or None,
            "final_url": result.url or item.url,
            "engine": engine or None,
            "attempts": item.attempts,
            "retry_after": engine_info.get("last_retry_after"),
            "challenge_suspected": bool(result.meta.get("challenge_suspected")),
            "rate_limit_events": int(engine_info.get("rate_limit_events") or 0),
            "abandoned": True,
        }

    def _check_language(self, item: WorkItem, result: Any) -> None:
        if item.item_type in self._language_checked_types:
            return
        content_type = str(result.meta.get("content_type") or "").lower()
        body = result.body or b""
        head = body[:512].lstrip().lower()
        if not (
            "text/html" in content_type
            or head.startswith((b"<!doctype html", b"<html"))
        ):
            return
        self._language_checked_types.add(item.item_type)
        expected = _language_tag(
            run_target_values(self.task, self.rule.site)[1]
        )
        expected_primary = _primary_language(expected)
        url = result.url or item.url
        if not expected_primary:
            self._language_check = {
                "status": "skipped",
                "reason": "expected_language_missing",
                "url": url,
            }
            return
        page = HtmlPage(body, url)
        actual, source = _detect_document_language(page, result.meta)
        actual_primary = _primary_language(actual)
        alternates = _document_alternates(page, url)
        suggested_url = ""
        for alternate in alternates:
            if _primary_language(alternate["hreflang"]) != expected_primary:
                continue
            if alternate["hreflang"].lower() == expected.lower():
                suggested_url = alternate["url"]
                break
            if not suggested_url:
                suggested_url = alternate["url"]
        status = (
            "unknown"
            if not actual_primary
            else ("matched" if actual_primary == expected_primary else "mismatch")
        )
        self._language_check = {
            "status": status,
            "expected": expected or None,
            "expected_primary": expected_primary,
            "actual": actual or None,
            "actual_primary": actual_primary or None,
            "source": source or None,
            "url": url,
            "url_language": _url_language_prefix(url) or None,
            "multilingual": bool(alternates),
            "alternates": alternates,
            "suggested_url": suggested_url or None,
        }
        if status != "mismatch":
            return
        detail = f"expected language {expected} but page is {actual or 'unknown'}"
        if suggested_url:
            detail += f"; matching alternate: {suggested_url}"
        raise StopTask(
            "LANGUAGE_MISMATCH",
            detail,
            detail_code="language_mismatch",
            evidence={
                **self._language_check,
                "kind": "language",
                "abandoned": True,
                "attempts": item.attempts,
            },
            failure_class="permanent",
        )

    def _cleanup_orphans(self) -> int:
        removed = 0
        if not self.out_dir.is_dir():
            return removed
        for path in self.out_dir.iterdir():
            if path.is_file() and (
                path.name.endswith(".tmp") or path.name.endswith(".partial")
            ):
                try:
                    path.unlink()
                except OSError:
                    continue
                removed += 1
        return removed

    def _quarantine_stale_result(self) -> bool:
        if not self.task_result_path.is_file():
            return False
        backup = self.task_result_path.with_name("task-result.previous.json")
        try:
            backup.unlink(missing_ok=True)
            self.task_result_path.replace(backup)
        except OSError:
            return False
        return True

    def _probe_robots_sitemaps(self) -> None:
        """Probe robots opportunistically; keep only `Sitemap:` values.

        A missing or unreadable robots.txt is recorded and ignored. Other
        directives are never parsed, stored or enforced.
        """
        try:
            self._robots_url = robots_url_for(self.rule.entry_url)
            result = self.fetcher.get(self._robots_url)
        except Exception as exc:  # noqa: BLE001 - opportunistic probe boundary
            self._event(
                "robots_probe_failed",
                error=f"{type(exc).__name__}: {exc}",
            )
            return
        self._robots_status = result.status
        if not result.ok:
            self._event(
                "robots_probe_failed",
                url=self._robots_url,
                status=result.status,
                error=result.error,
            )
            return
        self._robots_sitemaps = extract_sitemaps(
            result.body, base_url=self.rule.entry_url
        )
        self._event(
            "robots_sitemaps_probed",
            url=self._robots_url,
            status=result.status,
            sitemaps=len(self._robots_sitemaps),
        )

    def _is_allowed_url(self, url: str) -> bool:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            return False
        origin = f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"
        allowed = {
            origin.rstrip("/") for origin in self.rule.site.get("allowed_origins", [])
        }
        if origin.rstrip("/") not in allowed:
            return False
        return any(
            parsed.path.startswith(prefix)
            for prefix in self.rule.site.get("allowed_path_prefixes", [])
        )

    def _remaining_product_limit(self) -> int:
        key = "max_urls" if self.task.task_type == "discovery" else "max_products"
        if key in self.task.limits:
            raw = self.task.limits[key]
            if raw is None:
                return UNLIMITED_ITEMS
        else:
            if (getattr(self.task, "input", None) or {}).get(
                "collection_mode"
            ) == "formal":
                return UNLIMITED_ITEMS
            raw = self.rule.task_defaults.get(key, 100)
            if raw is None:
                return UNLIMITED_ITEMS
        limit = int(raw)
        return max(limit - self.store.count_items(self.task.task_id, "product"), 0)

    def _concurrency(self) -> int:
        defaults = self.rule.task_defaults.get("concurrency", {})
        key = "navigation" if self.task.task_type == "discovery" else "product"
        fallback = defaults.get(key, self.rule.fetch.get("concurrency", 1))
        value = self.task.limits.get("concurrency", {}).get(key, fallback)
        limit = max(1, min(int(value), 8))
        if self._shopify is not None:
            limit = min(limit, self._shopify.fallback_concurrency)
        return limit

    def _refresh_discovery_caps(self) -> None:
        discovery_limits = self.rule.discovery.get("limits", {})
        raw_navigation = self.task.limits.get("max_navigation")
        if raw_navigation is not None:
            self._max_navigation = max(1, int(raw_navigation))
        elif self.task.input.get("collection_mode") == "formal":
            # Formal collection follows the declared sources to their natural
            # end; a rule-level navigation cap only bounds trial runs.
            self._max_navigation = None
        else:
            self._max_navigation = max(
                1, int(discovery_limits.get("max_navigation", 100))
            )
        raw_sitemaps = self.task.limits.get("max_sitemaps")
        self._max_sitemaps = (
            max(1, int(raw_sitemaps)) if raw_sitemaps is not None else None
        )

    def _refresh_task_limits(self, current: Task) -> None:
        if current.limits == self.task.limits:
            return
        self.task.limits = dict(current.limits)
        self._refresh_discovery_caps()
        self._event(
            "task_limits_updated",
            limits={
                "max_urls": self.task.limits.get("max_urls"),
                "max_products": self.task.limits.get("max_products"),
                "max_seconds": self.task.limits.get("max_seconds"),
                "max_attempts": self.task.limits.get("max_attempts"),
                "max_navigation": self._max_navigation,
                "max_sitemaps": self._max_sitemaps,
            },
        )

    def _elapsed_run_seconds(self) -> float:
        return max(
            0.0,
            self._run_seconds_base + (time.monotonic() - self._started_monotonic),
        )

    def _persist_run_seconds(self) -> None:
        self.task.counters["run_seconds"] = round(self._elapsed_run_seconds(), 3)
        self.store.update_task(
            self.task.task_id,
            lease=self.lease,
            counters=self.task.counters,
        )

    def _checkpoint_run_seconds(self) -> None:
        now = time.monotonic()
        if now - self._last_budget_checkpoint < 15:
            return
        self._last_budget_checkpoint = now
        try:
            self._persist_run_seconds()
        except LeaseLostError:
            raise
        except Exception:
            logger.debug("run seconds checkpoint failed", exc_info=True)

    def _budget_exceeded(self) -> bool:
        max_seconds = self.task.limits.get("max_seconds")
        if max_seconds is not None and self._elapsed_run_seconds() >= float(max_seconds):
            return True
        max_requests = self.task.limits.get("max_requests")
        if max_requests is not None:
            requests = int(getattr(self.fetcher, "requests", 0))
            if requests >= int(max_requests):
                return True
        limit_key = (
            "max_urls"
            if getattr(self.task, "task_type", "product") == "discovery"
            else "max_products"
        )
        limit = self.task.limits.get(limit_key)
        if limit is not None:
            counts = self.store.item_counts(self.task.task_id, "product")
            pending = counts.get("PENDING", 0) + counts.get("IN_FLIGHT", 0)
            if pending > 0:
                processed = (
                    counts.get("DONE", 0)
                    + counts.get("EXCLUDED", 0)
                    + counts.get("FAILED", 0)
                )
                if processed >= int(limit):
                    return True
        return False

    def _budget_stop_detail(self) -> str:
        max_seconds = self.task.limits.get("max_seconds")
        elapsed = self._elapsed_run_seconds()
        if max_seconds is not None and elapsed >= float(max_seconds):
            return (
                f"任务时长达到上限（已用 {elapsed:.0f} 秒 / "
                f"上限 {float(max_seconds):.0f} 秒）"
            )
        max_requests = self.task.limits.get("max_requests")
        if max_requests is not None:
            requests = int(getattr(self.fetcher, "requests", 0))
            if requests >= int(max_requests):
                return f"请求数达到上限（{requests}/{int(max_requests)}）"
        limit_key = (
            "max_urls"
            if getattr(self.task, "task_type", "product") == "discovery"
            else "max_products"
        )
        limit = self.task.limits.get(limit_key)
        if limit is not None:
            counts = self.store.item_counts(self.task.task_id, "product")
            processed = (
                counts.get("DONE", 0)
                + counts.get("EXCLUDED", 0)
                + counts.get("FAILED", 0)
            )
            label = "URL 数" if limit_key == "max_urls" else "商品数"
            return f"{label}达到上限（{processed}/{int(limit)}）"
        return "任务预算耗尽"

    def _settle(self) -> str:
        while (current := self.store.get_task(self.task.task_id)) is not None:
            self.store.assert_lease(self.lease)
            if current.state == "PAUSING":
                self.store.reconcile_task(self.task.task_id, self._max_attempts(), lease=self.lease)
                self.task.counters["run_seconds"] = round(self._elapsed_run_seconds(), 3)
                if self.store.update_task(
                    self.task.task_id,
                    lease=self.lease,
                    expected_state="PAUSING",
                    state="PAUSED",
                    counters=self.task.counters,
                ):
                    self._write_progress()
                    self._event("task_paused")
                    return "PAUSED"
            elif current.state == "CANCELLING":
                self.store.reconcile_task(self.task.task_id, self._max_attempts(), lease=self.lease, cancel=True)
                if self._finalize("CANCELLING", "CANCELLED", "CANCELLED", "USER_CANCELLED", "user cancelled"):
                    return "CANCELLED"
            elif current.state == "RUNNING":
                if self._finalize("RUNNING", "FINISHED", self._outcome(), self._stop_reason, self._stop_detail):
                    return "FINISHED"
            else:
                return current.state
        raise LeaseLostError(f"task {self.task.task_id} disappeared during settlement")

    def _outcome(self) -> str:
        if self._missing_products:
            return "PARTIAL" if self._products else "FAILED"
        counts = self.store.item_counts(self.task.task_id, "product")
        valid = counts.get("DONE", 0)
        pending = counts.get("PENDING", 0) + counts.get("IN_FLIGHT", 0)
        failed = counts.get("FAILED", 0)
        if self.task.input.get("collection_mode") == "formal" and self._stop_reason == "NATURAL_END":
            limit = self.task.counters.get("discovery_limit")
            if self._remaining_product_limit() <= 0:
                limit = limit or "formal collection reached its product limit"
            if limit:
                self._stop_reason = "BUDGET_EXHAUSTED"
                self._stop_detail = limit
            elif self.store.item_counts(self.task.task_id, "navigation").get("FAILED", 0):
                self._stop_reason = "OTHER"
                self._stop_detail = "one or more discovery sources failed"
                return "PARTIAL" if valid else "FAILED"
        if self._stop_reason in {
            "ACCESS_DENIED",
            "LANGUAGE_MISMATCH",
            "ADAPTER_FAILED",
            "ARCHIVE_MISS",
            "BUDGET_EXHAUSTED",
            "ENVIRONMENT_ERROR",
            "PLAN_ERROR",
        }:
            return "PARTIAL" if valid else "FAILED"
        if pending or failed:
            return "PARTIAL" if valid else "FAILED"
        if valid or counts.get("EXCLUDED", 0):
            return "COMPLETED"
        return "FAILED"

    def _finalize(
        self,
        expected_state: str,
        state: str,
        outcome: str,
        stop_reason: str,
        stop_detail: str,
    ) -> bool:
        self.store.assert_lease(self.lease)
        finished_at = utc_now()
        task_result = self._task_result(state, outcome, stop_reason, stop_detail, finished_at)
        completed_items = self.store.items(self.task.task_id, "product")

        def publish() -> None:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            write_task_csvs(self.out_dir, completed_items, self._products, lock=self._write_lock)
            _write_json(self.task_result_path, task_result)
        counters = dict(task_result["counts"])
        counters["run_seconds"] = round(self._elapsed_run_seconds(), 3)
        if "discovery_limit" in self.task.counters:
            counters["discovery_limit"] = self.task.counters["discovery_limit"]
        if not self.store.update_task(
            self.task.task_id,
            lease=self.lease,
            expected_state=expected_state,
            publish=publish,
            state=state,
            outcome=outcome,
            stop_reason=stop_reason,
            counters=counters,
            finished_at=finished_at,
        ):
            return False
        self._event("task_finished", state=state, outcome=outcome, stop_reason=stop_reason)
        return True

    def _write_progress(self) -> None:
        counts = self._counts()
        _write_json(
            self.progress_path,
            {
                "task_id": self.task.task_id,
                "task_type": self.task.task_type,
                "state": "PAUSED",
                "updated_at": utc_now(),
                "counts": counts,
            },
        )

    def _task_result(
        self,
        state: str,
        outcome: str,
        stop_reason: str,
        stop_detail: str,
        finished_at: str,
    ) -> dict[str, Any]:
        counts = self._counts()
        coverage_note = (
            "Coverage counts refer to candidates found within the declared discovery "
            "sources and task limits."
        )
        if self._target_product:
            coverage_note = "The submitted product URL is the entire requested scope."
        if self.task.task_type == "discovery":
            coverage = _coverage(
                counts["url_candidates"],
                counts["valid_urls"] + counts["excluded_urls"] + counts["failed_urls"],
                "declared-source URL candidates",
                notes=coverage_note,
            )
        else:
            coverage = _coverage(
                counts["product_candidates"],
                counts["processed_products"],
                "declared-source product candidates",
                notes=coverage_note,
            )
        quality_exceptions = [
            exception
            for product in self._products
            if (exception := quality_exception_payload(product)) is not None
        ]
        engine_info = self._engine_info()
        browser_launched = bool(engine_info.get("browser_launched"))
        limitations = [
            "Bounded to the declared discovery sources and limits; not full-site coverage.",
            (
                "Browser rendering was used for declared URL types; challenges, login and "
                "access-control bypass are not attempted."
                if browser_launched
                else "Static HTML only; no browser rendering, login or access-control bypass."
            ),
            "Runtime LLM calls: 0; no raw page HTML is retained.",
        ]
        limitations.extend(self.rule.raw.get("evidence", {}).get("limitations", []))
        limitations = list(dict.fromkeys(str(item) for item in limitations))
        stop_evidence = dict(self._stop_evidence)
        if stop_evidence:
            if self._stop_reason == "ACCESS_DENIED":
                stop_evidence["consecutive_blocks"] = max(
                    1, self._failure_classes().get("blocked", 0)
                )
            stop_evidence.setdefault("abandoned", True)
        market, locale = run_target_values(self.task, self.rule.site)
        return {
            "task_id": self.task.task_id,
            "task_type": self.task.task_type,
            "plan_id": self.task.plan_id,
            "plan_version": self.task.plan_version,
            "market": market,
            "locale": locale,
            "state": state,
            "outcome": outcome,
            "stop_reason": stop_reason,
            "stop_detail": stop_detail,
            "stop_detail_code": self._stop_detail_code,
            "stop_evidence": stop_evidence or None,
            "started_at": self.task.started_at,
            "finished_at": finished_at,
            "counts": counts,
            "failure_classes": self._failure_classes(),
            "language_check": self._language_check,
            "recovery": self._recovery,
            "coverage": coverage,
            "business_acceptance": {
                "status": "NOT_REVIEWED",
                "accepted_by": None,
                "accepted_at": None,
                "reason": "R06 runtime prototype; no business sign-off yet.",
                "scope": "discovery sources declared by the rule",
            },
            "quality_exceptions": quality_exceptions,
            "content_audit": summarize_content_audit(
                [
                    (
                        str(product.get("source_url") or ""),
                        product.get("description_audit") or {},
                    )
                    for product in self._products
                ]
            ),
            "pricing": {
                "policy": "Choose the smaller public pretax/gross pair per docs/02.",
                "products": [
                    {
                        "source_url": product["source_url"],
                        "displayed": product.get("price_displayed"),
                        "pretax": product.get("price_pretax"),
                        "chosen": round(product["price_amount"], 6),
                        "basis": product.get("tax_basis", "unspecified"),
                    }
                    for product in self._products
                ],
            },
            "runtime": {
                "executor": RUNTIME_VERSION,
                "llm_calls": 0,
                "raw_pages_retained": False,
                "http_engine": _engine_summary(engine_info),
                "fetch_engines": engine_info.get("engines_used", []),
                "archive": engine_info.get("archive"),
                "rate_limit": {
                    "events": int(engine_info.get("rate_limit_events") or 0),
                    "last_retry_after": engine_info.get("last_retry_after"),
                    "current_rps": engine_info.get("current_rps"),
                    "default_rps": engine_info.get("default_rps"),
                    "delay_ms": engine_info.get("delay_ms"),
                },
                "browser": {
                    "launched": browser_launched,
                    "headless": engine_info.get("browser_headless"),
                    "binary": engine_info.get("browser_binary"),
                    "version": engine_info.get("browser_version"),
                    "pid": engine_info.get("browser_pid"),
                    "profile": engine_info.get("browser_profile"),
                },
                **({"adapter": self._adapter_stats} if self._adapter_stats else {}),
                **(
                    {"shopify_json": dict(self._shopify_stats)}
                    if self._shopify is not None
                    else {}
                ),
            },
            "access": {
                "entry_url": self.rule.entry_url,
                "sources": [
                    *[str(source.get("type")) for source in self.rule.sources],
                    *(["shopify_json"] if self._shopify is not None else []),
                ],
                **(
                    {
                        "product_source": {
                            "type": "shopify_json",
                            "url": self._shopify.url,
                            "currency": self._shopify.currency,
                            "page_size": self._shopify.page_size,
                            "max_pages": self._shopify.max_pages,
                        }
                    }
                    if self._shopify is not None
                    else {}
                ),
                "robots_url": self._robots_url,
                "robots_status": self._robots_status,
                "robots_sitemaps": self._robots_sitemaps,
                "robots_policy": "sitemap_line_only",
                "delay_ms": self.task.limits.get(
                    "fetch_delay_ms",
                    self.rule.fetch.get("delay_ms", 1000),
                ),
                "concurrency": self.task.limits.get("concurrency"),
                "max_products": self.task.limits.get("max_products"),
                "max_urls": self.task.limits.get("max_urls"),
                "max_seconds": self.task.limits.get("max_seconds"),
                "max_attempts": self._max_attempts(),
                "browser_launched": browser_launched,
                "login_used": False,
            },
            "resources": {
                "browser_launched": browser_launched,
                "browser_pid": engine_info.get("browser_pid"),
                "browser_profile": engine_info.get("browser_profile"),
                "processes": (
                    [engine_info["browser_pid"]]
                    if engine_info.get("browser_pid")
                    else []
                ),
                "orphan_files_removed": self._recovery.get(
                    "orphan_files_removed", 0
                ),
            },
            "limitations": limitations,
        }

    def _engine_info(self) -> dict[str, Any]:
        describe = getattr(self.fetcher, "describe", None)
        if not callable(describe):
            return {}
        try:
            return dict(describe() or {})
        except Exception:  # noqa: BLE001 - reporting must not fail a task
            return {}

    def _failure_classes(self) -> dict[str, int]:
        counts = {"transient": 0, "permanent": 0, "blocked": 0, "unknown": 0}
        for item in self.store.items(self.task.task_id):
            if item.state != "FAILED":
                continue
            failure_class = item.failure_class or item.result.get("failure_class")
            if failure_class not in counts:
                failure_class = "unknown"
            counts[failure_class] += 1
        return counts

    def _counts(self) -> dict[str, int]:
        return task_counts(self.task, self.store.items(self.task.task_id), self._products)

    def _load_products(self) -> int:
        if self.task.task_type != "product":
            return 0
        items = self.store.items(self.task.task_id, "product")
        products, corrupt, uncommitted, missing, repair_log = committed_products(self.products_path, items)
        self._products = products
        self._seen_canonical = {str(product["source_url"]) for product in products}
        if repair_log:
            write_product_log(self.products_path, products)
        self._corrupt_products = corrupt
        self._uncommitted_products = uncommitted
        self._missing_products = missing
        return corrupt

    def _append_product(self, product: dict[str, Any]) -> None:
        self._products.append(product)
        self._append_jsonl(self.products_path, product)

    def _event(self, event_type: str, **payload: Any) -> None:
        self._append_jsonl(
            self.events_path,
            {"ts": utc_now(), "event": event_type, **payload},
        )

    def _append_jsonl(self, path: Path, payload: dict[str, Any]) -> None:
        append_jsonl(path, payload, lock=self._write_lock)


def _row_candidate_summary(
    candidate: dict[str, Any], used_fields: list[str]
) -> dict[str, Any]:
    summary: dict[str, Any] = {"used_fields": list(used_fields)}
    if "row_index" in candidate:
        summary["row_index"] = candidate["row_index"]
    if candidate.get("id"):
        summary["id"] = candidate["id"]
        summary["id_source"] = candidate.get("id_source") or ""
    return summary


def recovery_takeover(task: Task) -> dict[str, int]:
    """Counters recorded by the last lease-expiry takeover, if any."""
    return {
        "in_flight": int(task.output.get("recovery_takeover_in_flight") or 0),
        "reset": int(task.output.get("recovery_takeover_reset") or 0),
        "failed": int(task.output.get("recovery_takeover_failed") or 0),
    }


def quality_exception_payload(product: dict[str, Any]) -> dict[str, Any] | None:
    """Return a D02 quality exception for one product, or None when clean."""
    missing_reasons = product.get("missing_reasons") or {}
    quality_missing = {
        key: value
        for key, value in missing_reasons.items()
        if key not in OPTIONAL_QUALITY_FIELDS
    }
    brand_issue = brand_issue_reason(product.get("brand"))
    field_issues = {"brand": brand_issue} if brand_issue else {}
    if (
        str(product.get("description_status") or "").lower() == "complete"
        and not quality_missing
        and not field_issues
    ):
        return None
    exception = {
        "source_url": product["source_url"],
        "description_status": export_description_status(
            product.get("description_status") or "complete"
        ),
        "partial_reason": product.get("partial_reason"),
        "missing_reasons": quality_missing,
    }
    if field_issues:
        exception["field_issues"] = field_issues
    return exception


def task_counts(task: Task, items: list[WorkItem], products: list[dict[str, Any]]) -> dict[str, int]:
    navigation = [item for item in items if item.item_type == "navigation"]
    by_state = {state: 0 for state in ("PENDING", "IN_FLIGHT", "DONE", "EXCLUDED", "FAILED")}
    for item in items:
        if item.item_type == "product":
            by_state[item.state] += 1
    common = {"navigation_urls": len(navigation), "discovered_urls": len(items)}
    pending = by_state["PENDING"] + by_state["IN_FLIGHT"]
    if task.task_type == "discovery":
        return {
            **common,
            "url_candidates": sum(by_state.values()),
            "pending_urls": pending,
            "valid_urls": by_state["DONE"],
            "excluded_urls": by_state["EXCLUDED"],
            "failed_urls": by_state["FAILED"],
        }
    return {
        **common,
        "pending_navigation_entries": sum(item.state == "PENDING" for item in navigation),
        "product_candidates": sum(by_state.values()),
        "pending_products": by_state["PENDING"],
        "in_flight_products": by_state["IN_FLIGHT"],
        "processed_products": by_state["DONE"] + by_state["EXCLUDED"] + by_state["FAILED"],
        "valid_products": by_state["DONE"],
        "excluded_products": by_state["EXCLUDED"],
        "failed_products": by_state["FAILED"],
        "partial_description_products": sum(
            product.get("description_status") == "partial" for product in products
        ),
    }


def committed_products(
    path: Path, items: list[WorkItem],
) -> tuple[list[dict[str, Any]], int, int, int, bool]:
    done = [item for item in items if item.item_type == "product" and item.state == "DONE"]
    accepted = {
        _normalize_url(str(item.result.get("source_url") or item.normalized_url)): item
        for item in done
    }
    # Preserve legacy export order when the previous JSONL is available.
    records: dict[str, dict[str, Any]] = {}
    corrupt = 0
    uncommitted = 0
    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if not line.strip():
                continue
            try:
                product = json.loads(line)
            except json.JSONDecodeError:
                corrupt += 1
                continue
            if not isinstance(product, dict) or not product.get("source_url"):
                corrupt += 1
                continue
            key = _normalize_url(str(product["source_url"]))
            if key not in accepted or key in records:
                uncommitted += 1
                continue
            durable = accepted[key].result.get("product_record")
            records[key] = durable if isinstance(durable, dict) else product
    restored = 0
    for key, item in accepted.items():
        durable = item.result.get("product_record")
        if key not in records and isinstance(durable, dict) and durable.get("source_url"):
            records[key] = durable
            restored += 1
    return list(records.values()), corrupt, uncommitted, len(done) - len(records), bool(corrupt or uncommitted or restored)


def write_product_log(path: Path, products: list[dict[str, Any]]) -> None:
    write_text(path, "".join(json.dumps(product, ensure_ascii=False) + "\n" for product in products))


def write_task_csvs(
    directory: Path, items: list[WorkItem], products: list[dict[str, Any]],
    *, lock: threading.Lock | None = None,
) -> None:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(["url", "source", "status", "title"])
    for item in items:
        if item.item_type == "product" and item.state == "DONE":
            writer.writerow([
                csv_safe(item.url), csv_safe(item.parent_url or ""),
                csv_safe(str(item.result.get("status", ""))), csv_safe(str(item.result.get("name", ""))),
            ])
    write_text(directory / "urls.csv", buffer.getvalue(), lock=lock)

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for product in products:
        writer.writerow([
            format_price(float(product.get("price_amount", 0))) if column == "price_amount"
            else csv_safe(str(product.get(column, "")))
            for column in CSV_COLUMNS
        ])
    write_text(directory / "products.csv", buffer.getvalue(), lock=lock)


def _engine_summary(engine_info: dict[str, Any]) -> str:
    engines = engine_info.get("engines_used") or []
    if engine_info.get("browser_launched"):
        name = str(engine_info.get("browser_binary") or "chromium")
        version = str(engine_info.get("browser_version") or "").strip()
        mode = "headless" if engine_info.get("browser_headless") else "headful"
        browser = f"patchright CDP ({name}{(' ' + version) if version else ''}, {mode})"
        if "static" in engines:
            return "scrapling.FetcherSession (curl_cffi, static HTML) + " + browser
        return browser
    return "scrapling.FetcherSession (curl_cffi, static HTML)"


def _record_payload(record: Any) -> dict[str, Any]:
    return {
        "name": record.name,
        "price_amount": record.price_amount,
        "price_currency": record.price_currency,
        "primary_image_url": record.primary_image_url,
        "description_html": record.description_html,
        "category": record.category,
        "brand": record.brand,
        "attributes": record.attributes,
        "source_url": record.source_url,
        "description_status": record.description_status,
        "partial_reason": record.partial_reason,
        "missing_reasons": record.missing_reasons,
        "field_sources": record.field_sources,
        "price_displayed": record.price_displayed,
        "price_pretax": record.price_pretax,
        "tax_basis": record.tax_basis,
        "description_audit": record.description_audit,
        "field_issues": (
            {"brand": issue}
            if (issue := brand_issue_reason(record.brand))
            else {}
        ),
    }


def _preview_payload(product: dict[str, Any]) -> dict[str, Any]:
    """Keep a compact product preview in the work-item result.

    The API item list only returns the compact preview. The full record is
    committed alongside the work item so damaged exports can be rebuilt.
    """
    return {
        "name": product.get("name"),
        "price_amount": product.get("price_amount"),
        "price_currency": product.get("price_currency"),
        "primary_image_url": product.get("primary_image_url"),
        "category": product.get("category"),
        "brand": product.get("brand"),
        "description_status": product.get("description_status"),
        "partial_reason": product.get("partial_reason"),
        "missing_reasons": {
            key: value
            for key, value in (product.get("missing_reasons") or {}).items()
            if key not in OPTIONAL_QUALITY_FIELDS
        },
        "field_sources": product.get("field_sources") or {},
        "description_audit": product.get("description_audit") or {},
        "field_issues": (
            {"brand": issue}
            if (issue := brand_issue_reason(product.get("brand")))
            else {}
        ),
    }


def _json_get(value: Any, path: str) -> Any:
    if not path:
        return value
    current = value
    for part in path.split("."):
        if isinstance(current, dict):
            current = current.get(part)
        elif isinstance(current, list) and part.isdigit():
            index = int(part)
            current = current[index] if 0 <= index < len(current) else None
        else:
            return None
        if current is None:
            return None
    return current


def _with_query(url: str, values: dict[str, Any]) -> str:
    parsed = urlparse(url)
    query = [(key, value) for key, value in parse_qsl(parsed.query, keep_blank_values=True) if key not in values]
    query.extend((key, str(value)) for key, value in values.items())
    return urlunparse(
        (
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            urlencode(query, doseq=True),
            "",
        )
    )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _normalize_url(url: str) -> str:
    parsed = urlparse(url)
    return urlunparse(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path or "/",
            parsed.params,
            parsed.query,
            "",
        )
    )


def _coverage(
    denominator: int, covered: int, source: str, *, notes: str | None = None
) -> dict[str, Any]:
    if denominator <= 0:
        return {
            "status": "UNKNOWN",
            "denominator_source": None,
            "denominator": None,
            "covered": None,
            "notes": "No candidate URLs were discovered.",
        }
    return {
        "status": "PARTIAL",
        "denominator_source": source,
        "denominator": denominator,
        "covered": covered,
        "notes": notes or "Bounded sample from one entry page; not full-site coverage.",
    }


def _write_json(path: Path, payload: Any) -> None:
    write_json(path, payload)
