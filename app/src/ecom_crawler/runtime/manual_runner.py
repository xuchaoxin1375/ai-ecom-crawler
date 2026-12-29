"""Formal ``manual`` task execution and generic-record persistence (SPEC-127B T-04).

A manual run reuses the existing task ledger, lease/heartbeat contract, rate
limiter and fetch engines.  It evaluates one page at a time with the shared
``manual.evaluate`` evaluator, commits each page's records and checkpoint in a
single SQLite transaction, then advances according to ``advance``.  It never
writes product ``task_items`` or the product 9-column CSV.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from ecom_crawler.executor.extract import HtmlPage
from ecom_crawler.manual.evaluate import (
    EvaluationIssue,
    RowResult,
    evaluate_page,
    resolve_next_page,
)
from ecom_crawler.manual.export import (
    build_manual_result,
    count_issue_code,
    manual_counts,
    manual_snapshot,
    output_snapshot,
    write_manual_outputs,
)
from ecom_crawler.manual.plan import ManualPlan, compile_plan_yaml
from ecom_crawler.manual.sampling import (
    SampleError,
    scope_from_target,
    validate_fetched_page,
    validate_sample_url,
)
from ecom_crawler.manual.schema import ManualSchemaError
from ecom_crawler.manual.trials import manual_rule_schema_version

from .atomic import append_jsonl, write_json, write_text
from .models import Lease, Task, utc_now
from .store import LeaseLostError, TaskStore
from .store_base import TaskTransitionError

logger = logging.getLogger(__name__)


class ManualRuleError(ValueError):
    """A task's manual-v1 rule file or locked snapshot cannot be used to run."""


def validate_manual_task_rule(
    task: Task,
    rule_path: str | Path,
    raw: bytes | None = None,
) -> tuple[ManualPlan, dict[str, Any]]:
    """Compile the locked manual-v1 rule and verify the task snapshot/hashes."""
    path = Path(rule_path)
    data = raw if raw is not None else path.read_bytes()
    if manual_rule_schema_version(data) != "manual-v1":
        raise ManualRuleError("manual task requires a manual-v1 rule file")
    try:
        text = data.decode("utf-8")
        plan = compile_plan_yaml(text, for_publish=True)
    except (UnicodeDecodeError, ManualSchemaError) as exc:
        raise ManualRuleError(f"manual rule file is invalid: {exc}") from exc
    if plan.rule_id != task.plan_id:
        raise ManualRuleError(
            "manual rule id mismatch: "
            f"task={task.plan_id} rule={plan.rule_id}"
        )
    actual_sha256 = hashlib.sha256(data).hexdigest()
    if task.rule_sha256 and actual_sha256 != task.rule_sha256:
        raise ManualRuleError(
            "manual rule file hash mismatch: "
            f"task={task.rule_sha256[:12]} file={actual_sha256[:12]}"
        )
    if task.rule_package_sha256 and task.rule_package_sha256 != plan.document_sha256:
        raise ManualRuleError(
            "manual rule package hash mismatch: "
            f"task={task.rule_package_sha256[:12]} package={plan.document_sha256[:12]}"
        )
    snapshot = manual_snapshot(task)
    if not snapshot:
        raise ManualRuleError("manual task has no locked output-column snapshot")
    if list(snapshot.get("columns") or []) != list(plan.columns):
        raise ManualRuleError(
            "manual output columns changed after task start; "
            "the locked snapshot no longer matches the rule"
        )
    snapshot_fields = snapshot.get("fields")
    if isinstance(snapshot_fields, list):
        expected = [
            (field.key, field.output, field.type, bool(field.required))
            for field in plan.fields
        ]
        locked = [
            (
                str(item.get("key") or ""),
                str(item.get("output") or ""),
                str(item.get("type") or ""),
                bool(item.get("required")),
            )
            for item in snapshot_fields
            if isinstance(item, dict)
        ]
        if locked != expected:
            raise ManualRuleError(
                "manual field snapshot changed after task start"
            )
    return plan, snapshot


@dataclass(frozen=True)
class ManualFetchRule:
    """Duck-typed rule view consumed by the existing worker fetcher factory."""

    plan: ManualPlan
    max_attempts: int = 2
    retry_backoff_ms: int = 1000
    timeout_ms: int = 45000

    @classmethod
    def from_task(cls, plan: ManualPlan, task: Task) -> ManualFetchRule:
        limits = task.limits if isinstance(task.limits, dict) else {}
        raw_attempts = limits.get("max_attempts")
        raw_backoff = limits.get("retry_backoff_ms")
        return cls(
            plan=plan,
            max_attempts=max(1, int(raw_attempts if raw_attempts is not None else 2)),
            retry_backoff_ms=max(
                0, int(raw_backoff if raw_backoff is not None else 1000)
            ),
        )

    @property
    def kind(self) -> str:
        return "declarative"

    @property
    def product_source(self) -> dict[str, Any]:
        return {}

    @property
    def fetch(self) -> dict[str, Any]:
        return {
            "default_engine": self.plan.fetch_engine,
            "timeout_ms": self.timeout_ms,
            "retry": {
                "max_attempts": self.max_attempts,
                "backoff_ms": self.retry_backoff_ms,
            },
        }

    @property
    def site(self) -> dict[str, Any]:
        return {}


def build_manual_task(
    *,
    rule_path: str | Path,
    rule_version: str,
    task_id: str,
    plan: ManualPlan,
    entry_url: str,
    max_urls: int | None,
    max_products: int | None,
    max_seconds: int | None,
    max_attempts: int,
    proxy: str | None = None,
    concurrency: int | None = None,
    delay_ms: int | None = None,
    retry_backoff_ms: int | None = None,
    rate_policy: dict[str, Any] | None = None,
    browser_assist: bool | None = None,
    market: str | None = None,
    locale: str | None = None,
    site_key: str | None = None,
    domain_key: str | None = None,
    collection_mode: str = "formal",
    rule_bytes: bytes | None = None,
) -> Task:
    """Build a task for an activated manual-v1 rule with locked output columns."""
    path = Path(rule_path).resolve()
    raw = rule_bytes if rule_bytes is not None else path.read_bytes()
    entry = str(entry_url or "").strip()
    snapshot = output_snapshot(plan)
    task_input: dict[str, Any] = {
        "rule_path": str(path),
        "entry_url": entry,
        "input_url": entry,
        "collection_mode": collection_mode,
        "run_scope": "full",
    }
    if proxy:
        task_input["proxy"] = proxy
    if rate_policy is not None:
        task_input["rate_policy"] = dict(rate_policy)
    if browser_assist is not None:
        task_input["browser_assist"] = bool(browser_assist)
    if market:
        task_input["market"] = market
    if locale:
        task_input["locale"] = locale
    effective_delay_ms = (
        max(0, int(delay_ms))
        if delay_ms is not None
        else max(0, int((rate_policy or {}).get("delay_ms") or 0))
    )
    effective_concurrency = max(1, int(concurrency if concurrency is not None else 1))
    hostname = urlsplit(entry).hostname or ""
    return Task(
        task_id=task_id,
        plan_id=plan.rule_id or "",
        plan_version=rule_version,
        task_type="manual",
        state="DRAFT",
        input=task_input,
        limits={
            "max_urls": max_urls,
            "max_products": max_products,
            "max_seconds": max_seconds,
            "max_attempts": int(max_attempts),
            "retry_backoff_ms": (
                1000 if retry_backoff_ms is None else int(retry_backoff_ms)
            ),
            "concurrency": {"navigation": 1, "product": effective_concurrency},
            "fetch_delay_ms": effective_delay_ms,
        },
        output={
            "url_list": False,
            "product_csv": False,
            "manual": snapshot,
        },
        site_key=site_key or hostname or plan.rule_id,
        domain_key=domain_key or hostname,
        market=market,
        rule_path=str(path),
        rule_sha256=hashlib.sha256(raw).hexdigest(),
        rule_package_sha256=plan.document_sha256,
    )


def recovery_takeover(task: Task) -> dict[str, int]:
    output = task.output if isinstance(task.output, dict) else {}
    return {
        "in_flight": int(output.get("recovery_takeover_in_flight") or 0),
        "reset": int(output.get("recovery_takeover_reset") or 0),
        "failed": int(output.get("recovery_takeover_failed") or 0),
    }


def _normalize_page_url(value: str) -> str:
    text = str(value or "").strip()
    try:
        parsed = urlsplit(text)
    except ValueError:
        return text
    return urlunsplit(
        (
            parsed.scheme.lower(),
            parsed.netloc.lower(),
            parsed.path,
            parsed.query,
            "",
        )
    )


def _is_missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value == "")


def _value_token(value: Any, field_type: str) -> Any:
    if field_type == "number" and isinstance(value, (int, float)) and not isinstance(
        value, bool
    ):
        return ["number", float(value)]
    return [field_type, value]


def _row_identity(
    plan: ManualPlan, row: RowResult
) -> tuple[str | None, str | None]:
    if not row.key_complete or not plan.key_fields:
        return None, None
    key_tokens: list[Any] = []
    for key in plan.key_fields:
        field_plan = plan.field(key)
        key_tokens.append(
            _value_token(row.key.get(key), field_plan.type if field_plan else "")
        )
    output_tokens: list[Any] = [
        _value_token(row.values.get(field_plan.key), field_plan.type)
        for field_plan in plan.fields
    ]
    return (
        _token_json(key_tokens),
        _token_json(output_tokens),
    )


def _tokens_for_values(
    plan: ManualPlan, key: dict[str, Any], values: dict[str, Any]
) -> tuple[str | None, str | None]:
    if not plan.key_fields:
        return None, None
    if any(_is_missing(key.get(item)) for item in plan.key_fields):
        return None, None
    key_tokens: list[Any] = []
    for item in plan.key_fields:
        field_plan = plan.field(item)
        key_tokens.append(
            _value_token(key.get(item), field_plan.type if field_plan else "")
        )
    output_tokens: list[Any] = [
        _value_token(values.get(field_plan.key), field_plan.type)
        for field_plan in plan.fields
    ]
    return _token_json(key_tokens), _token_json(output_tokens)


def _token_json(tokens: list[Any]) -> str:
    import json

    return json.dumps(tokens, ensure_ascii=False, separators=(",", ":"))


def _short_hash(token: str | None) -> str | None:
    if not token:
        return None
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _issue_dict(issue: EvaluationIssue) -> dict[str, Any]:
    return asdict(issue)


def _conflict_issue(
    *,
    key: dict[str, Any],
    path: str,
    row_index: int | None = None,
) -> dict[str, Any]:
    return {
        "path": path,
        "code": "KEY_CONFLICT",
        "message": "same key has different output values; rows were kept",
        "severity": "warning",
        "field": None,
        "row_index": row_index,
        "source_index": None,
        "raw_value": None,
        "matches": None,
        "details": {"key": dict(key)},
    }


def _record_has_code(record: dict[str, Any], code: str) -> bool:
    return count_issue_code(record.get("issues"), code)


class ManualTaskRunner:
    def __init__(
        self,
        store: TaskStore,
        plan: ManualPlan,
        task: Task,
        *,
        snapshot: dict[str, Any],
        fetcher: Any,
        out_root: str | Path,
        lease: Lease,
        poll_interval: float = 0.05,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.store = store
        self.plan = plan
        self.task = task
        self.snapshot = snapshot
        self.fetcher = fetcher
        self.lease = lease
        self.out_dir = Path(out_root) / task.task_id
        self.events_path = self.out_dir / "events.ndjson"
        self.progress_path = self.out_dir / "task-progress.json"
        self.poll_interval = max(0.01, float(poll_interval))
        self._clock = clock
        self._started_monotonic = clock()
        counters = task.counters if isinstance(task.counters, dict) else {}
        self._run_seconds_base = float(counters.get("run_seconds") or 0)
        self._last_budget_checkpoint = self._started_monotonic
        self._write_lock = threading.Lock()
        self._records: list[dict[str, Any]] = []
        self._key_index: dict[str, dict[str, int]] = {}
        self._seen_urls: set[str] = set()
        self._checkpoint: dict[str, Any] = {}
        self._stop_evidence: dict[str, Any] = {}
        input_data = task.input if isinstance(task.input, dict) else {}
        self._entry_url = str(
            input_data.get("entry_url")
            or input_data.get("target_entry")
            or input_data.get("input_url")
            or ""
        ).strip()
        self.scope = scope_from_target(
            entry_url=self._entry_url,
            domain=task.domain_key,
            site_key=task.site_key,
        )

    # -- events / state helpers ---------------------------------------------
    def _event(self, event_type: str, **payload: Any) -> None:
        try:
            append_jsonl(
                self.events_path,
                {"ts": utc_now(), "event": event_type, **payload},
                lock=self._write_lock,
            )
        except OSError:
            logger.debug("manual event append failed", exc_info=True)

    def _write_progress(self, counts: dict[str, Any]) -> None:
        try:
            write_json(
                self.progress_path,
                {
                    "task_id": self.task.task_id,
                    "task_type": "manual",
                    "state": "PAUSED",
                    "updated_at": utc_now(),
                    "counts": counts,
                },
                lock=self._write_lock,
            )
        except OSError:
            logger.debug("manual progress write failed", exc_info=True)

    def _reload_task(self) -> Task:
        current = self.store.get_task(self.task.task_id)
        if current is None:
            raise RuntimeError(f"task disappeared: {self.task.task_id}")
        return current

    def _elapsed_run_seconds(self) -> float:
        return max(
            0.0,
            self._run_seconds_base + (self._clock() - self._started_monotonic),
        )

    def _current_counts(
        self, checkpoint: dict[str, Any] | None = None
    ) -> dict[str, int]:
        cp = checkpoint if checkpoint is not None else self._checkpoint
        return manual_counts(
            self._records,
            pages=int(cp.get("pages_scanned") or 0),
            matched=int(cp.get("matched") or 0),
            duplicates=int(cp.get("duplicates") or 0),
        )

    def _initial_checkpoint(self) -> dict[str, Any]:
        page_number = (
            int(self.plan.advance.start)
            if self.plan.advance.type == "page_param"
            else None
        )
        seen = [_normalize_page_url(self._entry_url)] if self._entry_url else []
        return {
            "version": 1,
            "page_index": 0,
            "next_page_index": 1,
            "page_number": page_number,
            "next_url": self._entry_url,
            "pages_scanned": 0,
            "matched": 0,
            "duplicates": 0,
            "records": 0,
            "conflicts": 0,
            "seen_urls": seen,
            "last_page_url": None,
            "last_http_status": None,
            "pending_stop": None,
        }

    def _load_state(self) -> None:
        self._records = self.store.list_manual_records(self.task.task_id)
        self._key_index = {}
        for index, record in enumerate(self._records):
            key = record.get("key") if isinstance(record.get("key"), dict) else {}
            values = (
                record.get("values")
                if isinstance(record.get("values"), dict)
                else {}
            )
            key_token, output_token = _tokens_for_values(self.plan, key, values)
            if key_token is not None and output_token is not None:
                self._key_index.setdefault(key_token, {})[output_token] = index
        counters = self.task.counters if isinstance(self.task.counters, dict) else {}
        stored = counters.get("manual_checkpoint")
        if isinstance(stored, dict):
            self._checkpoint = {**self._initial_checkpoint(), **stored}
        else:
            self._checkpoint = self._initial_checkpoint()
        seen = self._checkpoint.get("seen_urls")
        self._seen_urls = {
            _normalize_page_url(str(item))
            for item in (seen if isinstance(seen, list) else [])
            if str(item or "").strip()
        }
        if self._entry_url:
            self._seen_urls.add(_normalize_page_url(self._entry_url))

    def _counters(
        self,
        current: Task,
        checkpoint: dict[str, Any],
        counts: dict[str, int],
    ) -> dict[str, Any]:
        counters = dict(current.counters or {})
        counters.update(counts)
        counters["run_seconds"] = round(self._elapsed_run_seconds(), 3)
        counters["manual_checkpoint"] = checkpoint
        return counters

    # -- budget ---------------------------------------------------------------
    def _budget_stop(
        self,
        *,
        records: int,
        pages: int,
        requests: int,
        elapsed: float,
        limits: dict[str, Any],
    ) -> tuple[str, str, str] | None:
        max_seconds = limits.get("max_seconds")
        if max_seconds is not None and elapsed >= float(max_seconds):
            return (
                "BUDGET_EXHAUSTED",
                (
                    f"任务时长达到上限（已用 {elapsed:.0f} 秒 / "
                    f"上限 {float(max_seconds):.0f} 秒）"
                ),
                "max_seconds",
            )
        max_requests = limits.get("max_requests")
        if max_requests is not None and requests >= int(max_requests):
            return (
                "BUDGET_EXHAUSTED",
                f"请求数达到上限（{requests}/{int(max_requests)}）",
                "max_requests",
            )
        max_urls = limits.get("max_urls")
        if max_urls is not None and pages >= int(max_urls):
            return (
                "BUDGET_EXHAUSTED",
                f"URL 数达到上限（{pages}/{int(max_urls)}）",
                "max_urls",
            )
        max_products = limits.get("max_products")
        if max_products is not None and records >= int(max_products):
            return (
                "BUDGET_EXHAUSTED",
                f"记录数达到上限（{records}/{int(max_products)}）",
                "max_products",
            )
        return None

    def _requests_count(self) -> int:
        try:
            return int(getattr(self.fetcher, "requests", 0) or 0)
        except (TypeError, ValueError):
            return 0

    # -- fetch / row processing ----------------------------------------------
    def _fetch_page(self, url: str) -> tuple[str, bytes, int]:
        validated_url = validate_sample_url(url, self.scope)
        try:
            result = self.fetcher.get(validated_url, item_type="manual_page")
        except SampleError:
            raise
        except Exception as exc:
            raise SampleError(
                "SAMPLE_FETCH_FAILED",
                "抓取失败",
                status_code=502,
                details={
                    "reason": "fetch_client_error",
                    "engine": self.plan.fetch_engine,
                },
            ) from exc
        page = validate_fetched_page(
            result,
            requested_url=validated_url,
            scope=self.scope,
            engine=self.plan.fetch_engine,
        )
        return page.final_url, page.body, page.status

    def _process_rows(
        self,
        evaluation: Any,
        *,
        page_index: int,
        page_url: str,
        requested_url: str,
        http_status: int,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int, int]:
        existing_count = len(self._records)
        new_records: list[dict[str, Any]] = []
        updates: list[dict[str, Any]] = []
        page_added = 0
        page_duplicates = int(evaluation.duplicates)
        issues_by_row: dict[int, list[dict[str, Any]]] = {}
        for issue in evaluation.issues:
            if issue.row_index is None:
                continue
            issues_by_row.setdefault(int(issue.row_index), []).append(
                _issue_dict(issue)
            )
        for row in evaluation.rows:
            key_token, output_token = _row_identity(self.plan, row)
            issues = list(issues_by_row.get(row.row_index, []))
            codes = list(row.issue_codes)
            if key_token is not None and output_token is not None:
                group = self._key_index.get(key_token)
                if group is None:
                    self._key_index[key_token] = {output_token: len(self._records)}
                elif output_token in group:
                    page_duplicates += 1
                    continue
                else:
                    if not any(item.get("code") == "KEY_CONFLICT" for item in issues):
                        issues.append(
                            _conflict_issue(
                                key=dict(row.key),
                                path=f"rows.{row.row_index}.key",
                                row_index=row.row_index,
                            )
                        )
                    if "KEY_CONFLICT" not in codes:
                        codes.append("KEY_CONFLICT")
                    existing_group = list(group.values())
                    for existing_index in existing_group:
                        existing = self._records[existing_index]
                        if _record_has_code(existing, "KEY_CONFLICT"):
                            continue
                        existing_issues = list(existing.get("issues") or [])
                        existing_issues.append(
                            _conflict_issue(
                                key=dict(row.key),
                                path=(
                                    f"rows.{existing.get('row_index')}.key"
                                    if existing.get("row_index") is not None
                                    else "rows.key"
                                ),
                                row_index=existing.get("row_index"),
                            )
                        )
                        existing["issues"] = existing_issues
                        if existing_index < existing_count:
                            updates.append(
                                {
                                    "page_index": existing.get("page_index"),
                                    "row_index": existing.get("row_index"),
                                    "issues": existing_issues,
                                }
                            )
                    group[output_token] = len(self._records)
            record = {
                "page_index": page_index,
                "page_url": page_url,
                "requested_url": requested_url,
                "http_status": http_status,
                "row_index": row.row_index,
                "key": dict(row.key),
                "values": dict(row.values),
                "issues": issues,
                "key_hash": _short_hash(key_token),
                "output_hash": _short_hash(output_token),
            }
            self._records.append(record)
            new_records.append(record)
            page_added += 1
        return new_records, updates, page_added, page_duplicates

    def _next_step(
        self,
        *,
        evaluation: Any,
        body: bytes,
        final_url: str,
        page_index: int,
        page_number: int | None,
        page_added: int,
    ) -> tuple[str | None, int | None, dict[str, str] | None]:
        """Resolve the next page URL or a terminal stop descriptor."""
        if self.plan.advance.type == "none":
            return (
                None,
                None,
                {
                    "kind": "natural",
                    "stop_reason": "NATURAL_END",
                    "stop_detail": "单页规则，已完成当前页",
                    "stop_detail_code": "advance_none",
                },
            )
        if page_index == 1 and evaluation.matched == 0:
            return (
                None,
                None,
                {
                    "kind": "error",
                    "stop_reason": "OTHER",
                    "stop_detail": "首页没有匹配行",
                    "stop_detail_code": "no_rows",
                },
            )
        if page_index > 1 and page_added == 0:
            return (
                None,
                None,
                {
                    "kind": "natural",
                    "stop_reason": "NATURAL_END",
                    "stop_detail": "下一页没有新增记录",
                    "stop_detail_code": "no_new_rows",
                },
            )
        page = HtmlPage(body, final_url)
        next_page = resolve_next_page(
            self.plan,
            page,
            current_page_number=page_number,
        )
        if next_page.url is None:
            if next_page.reason == "unsupported_advance":
                return (
                    None,
                    None,
                    {
                        "kind": "error",
                        "stop_reason": "OTHER",
                        "stop_detail": "规则使用了不支持的翻页方式",
                        "stop_detail_code": "unsupported_advance",
                    },
                )
            details = {
                "no_next_link": ("没有找到下一页链接", "no_next_link"),
                "invalid_next_link": ("下一页链接无效", "invalid_next_link"),
                "advance_none": ("单页规则，已完成当前页", "advance_none"),
            }
            detail, code = details.get(
                next_page.reason, ("翻页自然结束", next_page.reason or "natural_end")
            )
            return (
                None,
                None,
                {
                    "kind": "natural",
                    "stop_reason": "NATURAL_END",
                    "stop_detail": detail,
                    "stop_detail_code": code,
                },
            )
        next_url = next_page.url
        normalized_next = _normalize_page_url(next_url)
        if normalized_next in self._seen_urls:
            return (
                None,
                None,
                {
                    "kind": "natural",
                    "stop_reason": "NATURAL_END",
                    "stop_detail": "下一页指向已访问过的地址（循环）",
                    "stop_detail_code": "url_loop",
                },
            )
        try:
            validate_sample_url(next_url, self.scope)
        except SampleError as exc:
            return (
                None,
                None,
                {
                    "kind": "error",
                    "stop_reason": "OTHER",
                    "stop_detail": (
                        "下一页地址超出任务站点范围"
                        if exc.code == "SAMPLE_SCOPE_DENIED"
                        else "下一页地址无效"
                    ),
                    "stop_detail_code": (
                        "advance_out_of_scope"
                        if exc.code == "SAMPLE_SCOPE_DENIED"
                        else "invalid_next_url"
                    ),
                },
            )
        next_page_number = (
            int(page_number or self.plan.advance.start) + 1
            if self.plan.advance.type == "page_param"
            else None
        )
        return next_url, next_page_number, None

    def _checkpoint_next(
        self,
        *,
        page_index: int,
        next_url: str | None,
        next_page_number: int | None,
        pages_delta: int,
        matched_delta: int,
        duplicates_delta: int,
        seen_add: list[str],
        pending_stop: dict[str, str] | None,
        last_page_url: str,
        http_status: int,
    ) -> dict[str, Any]:
        previous = self._checkpoint
        seen = list(previous.get("seen_urls") or [])
        for value in seen_add:
            normalized = _normalize_page_url(value)
            if normalized and normalized not in seen:
                seen.append(normalized)
                self._seen_urls.add(normalized)
        pending = pending_stop if isinstance(pending_stop, dict) else None
        return {
            **previous,
            "page_index": int(page_index),
            "next_page_index": int(page_index) + 1,
            "page_number": next_page_number,
            "next_url": None if pending else next_url,
            "pages_scanned": int(previous.get("pages_scanned") or 0) + int(pages_delta),
            "matched": int(previous.get("matched") or 0) + int(matched_delta),
            "duplicates": int(previous.get("duplicates") or 0)
            + int(duplicates_delta),
            "records": len(self._records),
            "conflicts": sum(
                1
                for record in self._records
                if _record_has_code(record, "KEY_CONFLICT")
            ),
            "seen_urls": seen,
            "last_page_url": last_page_url,
            "last_http_status": int(http_status),
            "pending_stop": pending,
        }

    def _commit_page(
        self,
        current: Task,
        *,
        page_index: int,
        page_url: str,
        requested_url: str,
        http_status: int,
        new_records: list[dict[str, Any]],
        updates: list[dict[str, Any]],
        checkpoint: dict[str, Any],
    ) -> None:
        counts = self._current_counts(checkpoint)
        self.store.commit_manual_page(
            self.task.task_id,
            lease=self.lease,
            page_index=page_index,
            page_url=page_url,
            requested_url=requested_url,
            http_status=http_status,
            records=new_records,
            update_records=updates,
            counters=self._counters(current, checkpoint, counts),
        )
        self._checkpoint = checkpoint

    # -- settle / finalize ----------------------------------------------------
    def _build_result_payload(
        self,
        current: Task,
        *,
        state: str,
        outcome: str,
        stop_reason: str,
        stop_detail: str,
        stop_detail_code: str | None,
        finished_at: str,
        records: list[dict[str, Any]],
        counts: dict[str, int],
    ) -> dict[str, Any]:
        checkpoint = self._checkpoint
        return build_manual_result(
            current,
            state=state,
            outcome=outcome,
            stop_reason=stop_reason,
            stop_detail=stop_detail,
            stop_detail_code=stop_detail_code,
            finished_at=finished_at,
            counts=counts,
            snapshot=self.snapshot,
            recovery={
                "takeover": recovery_takeover(current),
                "checkpoint": {
                    "page_index": int(checkpoint.get("page_index") or 0),
                    "pages_scanned": int(checkpoint.get("pages_scanned") or 0),
                    "next_url": checkpoint.get("next_url"),
                },
            },
            stop_evidence=self._stop_evidence,
        )

    def _finalize_once(
        self,
        current: Task,
        *,
        expected_state: str,
        state: str,
        outcome: str,
        stop_reason: str,
        stop_detail: str,
        stop_detail_code: str | None,
    ) -> bool:
        self.store.assert_lease(self.lease)
        records = self.store.list_manual_records(self.task.task_id)
        self._records = records
        counts = manual_counts(
            records,
            pages=int(self._checkpoint.get("pages_scanned") or 0),
            matched=int(self._checkpoint.get("matched") or 0),
            duplicates=int(self._checkpoint.get("duplicates") or 0),
        )
        finished_at = utc_now()
        result_payload = self._build_result_payload(
            current,
            state=state,
            outcome=outcome,
            stop_reason=stop_reason,
            stop_detail=stop_detail,
            stop_detail_code=stop_detail_code,
            finished_at=finished_at,
            records=records,
            counts=counts,
        )
        counters = self._counters(current, self._checkpoint, counts)

        def publish() -> None:
            write_manual_outputs(
                self.out_dir,
                self.snapshot,
                records,
                result_payload,
                write_text=write_text,
                write_json=write_json,
            )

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
        self._event(
            "task_finished",
            state=state,
            outcome=outcome,
            stop_reason=stop_reason,
            stop_detail=stop_detail,
            stop_detail_code=stop_detail_code,
            counts=counts,
        )
        return True

    def _settle_paused(self, current: Task) -> str:
        if current.state == "PAUSED":
            return "PAUSED"
        counts = self._current_counts()
        counters = self._counters(current, self._checkpoint, counts)
        self.store.reconcile_task(
            self.task.task_id,
            max(1, int((current.limits or {}).get("max_attempts") or 2)),
            lease=self.lease,
        )
        if not self.store.update_task(
            self.task.task_id,
            lease=self.lease,
            expected_state="PAUSING",
            state="PAUSED",
            counters=counters,
        ):
            return self._settle_paused(self._reload_task())
        self._write_progress(counts)
        self._event("task_paused", counts=counts)
        return "PAUSED"

    def _settle_cancelled(self, current: Task) -> str:
        if current.state == "CANCELLED":
            return "CANCELLED"
        if current.state != "CANCELLING":
            return current.state
        self.store.reconcile_task(
            self.task.task_id,
            max(1, int((current.limits or {}).get("max_attempts") or 2)),
            lease=self.lease,
            cancel=True,
        )
        if self._finalize_once(
            current,
            expected_state="CANCELLING",
            state="CANCELLED",
            outcome="CANCELLED",
            stop_reason="USER_CANCELLED",
            stop_detail="user cancelled",
            stop_detail_code="user_cancelled",
        ):
            return "CANCELLED"
        return self._settle_cancelled(self._reload_task())

    def _settle(
        self,
        kind: str,
        stop_reason: str,
        stop_detail: str,
        stop_detail_code: str | None,
    ) -> str:
        while True:
            current = self._reload_task()
            self.store.assert_lease(self.lease)
            if current.state == "PAUSING":
                return self._settle_paused(current)
            if current.state == "PAUSED":
                return "PAUSED"
            if current.state == "CANCELLING":
                return self._settle_cancelled(current)
            if current.state == "CANCELLED":
                return "CANCELLED"
            if current.state != "RUNNING":
                return current.state
            records = self.store.list_manual_records(self.task.task_id)
            self._records = records
            if not records:
                outcome = "FAILED"
            elif kind == "natural":
                outcome = "COMPLETED"
            else:
                outcome = "PARTIAL"
            if self._finalize_once(
                current,
                expected_state="RUNNING",
                state="FINISHED",
                outcome=outcome,
                stop_reason=stop_reason,
                stop_detail=stop_detail,
                stop_detail_code=stop_detail_code,
            ):
                return "FINISHED"

    def _stop_from_sample_error(self, exc: SampleError) -> str:
        evidence = {
            key: exc.details[key]
            for key in ("reason", "http_status", "stage", "engine")
            if key in exc.details and exc.details[key] is not None
        }
        self._stop_evidence = evidence
        if exc.code == "SAMPLE_BLOCKED":
            reason = str(exc.details.get("reason") or "")
            return self._settle(
                "error",
                "ACCESS_DENIED",
                exc.message,
                "login_required" if reason == "login" else "challenge_unresolved",
            )
        detail_code = {
            "SAMPLE_SCOPE_DENIED": "scope_denied",
            "SAMPLE_TOO_LARGE": "response_too_large",
            "SAMPLE_UNSUPPORTED_TYPE": "unsupported_content_type",
            "SAMPLE_FETCH_FAILED": "fetch_failed",
        }.get(exc.code, "fetch_failed")
        return self._settle("error", "OTHER", exc.message, detail_code)

    # -- main loop ------------------------------------------------------------
    def run(self) -> str:
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.store.assert_lease(self.lease)
        self._load_state()
        self._event(
            "task_started",
            task_type="manual",
            plan_id=self.task.plan_id,
            plan_version=self.task.plan_version,
        )
        if int(self._checkpoint.get("page_index") or 0) or int(
            self._checkpoint.get("pages_scanned") or 0
        ):
            self._event(
                "task_reconciled",
                checkpoint={
                    "page_index": int(self._checkpoint.get("page_index") or 0),
                    "pages_scanned": int(
                        self._checkpoint.get("pages_scanned") or 0
                    ),
                    "next_url": self._checkpoint.get("next_url"),
                },
            )
        try:
            return self._loop()
        except LeaseLostError:
            raise
        except Exception as exc:  # noqa: BLE001 - task boundary
            self._event(
                "task_error",
                reason="ENVIRONMENT_ERROR",
                detail=f"{type(exc).__name__}: {exc}",
            )
            return self._settle(
                "error",
                "ENVIRONMENT_ERROR",
                f"{type(exc).__name__}: {exc}",
                "environment_error",
            )

    def _loop(self) -> str:
        if not self._entry_url:
            return self._settle(
                "error",
                "PLAN_ERROR",
                "任务入口地址缺失",
                "missing_entry_url",
            )
        while True:
            current = self._reload_task()
            if current.state in {"RUNNING", "PAUSING"}:
                self.task = current
            if current.state in {"PAUSING", "PAUSED"}:
                return self._settle_paused(current)
            if current.state in {"CANCELLING", "CANCELLED"}:
                return self._settle_cancelled(current)
            if current.state != "RUNNING":
                return current.state
            pending = self._checkpoint.get("pending_stop")
            if isinstance(pending, dict):
                return self._settle(
                    str(pending.get("kind") or "natural"),
                    str(pending.get("stop_reason") or "NATURAL_END"),
                    str(pending.get("stop_detail") or ""),
                    pending.get("stop_detail_code"),
                )
            limits = current.limits if isinstance(current.limits, dict) else {}
            budget = self._budget_stop(
                records=len(self._records),
                pages=int(self._checkpoint.get("pages_scanned") or 0),
                requests=self._requests_count(),
                elapsed=self._elapsed_run_seconds(),
                limits=limits,
            )
            if budget is not None:
                stop_reason, detail, detail_code = budget
                return self._settle("budget", stop_reason, detail, detail_code)
            page_index = int(
                self._checkpoint.get("next_page_index")
                or int(self._checkpoint.get("page_index") or 0) + 1
            )
            page_number = self._checkpoint.get("page_number")
            requested_url = str(
                self._checkpoint.get("next_url") or self._entry_url or ""
            ).strip()
            if not requested_url:
                return self._settle(
                    "natural",
                    "NATURAL_END",
                    "没有可请求的下一页",
                    "no_next_link",
                )
            try:
                final_url, body, status = self._fetch_page(requested_url)
            except SampleError as exc:
                return self._stop_from_sample_error(exc)
            current = self._reload_task()
            if current.state in {"CANCELLING", "CANCELLED"}:
                return self._settle_cancelled(current)
            # A PAUSING task finishes this in-flight page and commits it at
            # the page boundary before settling to PAUSED below.
            normalized_final = _normalize_page_url(final_url)
            if page_index > 1 and normalized_final in self._seen_urls:
                return self._settle(
                    "natural",
                    "NATURAL_END",
                    "下一页跳转到已访问过的地址（循环）",
                    "url_loop",
                )
            try:
                evaluation = evaluate_page(self.plan, body, final_url)
            except Exception as exc:  # noqa: BLE001 - rule/evaluator boundary
                return self._settle(
                    "error",
                    "PLAN_ERROR",
                    f"{type(exc).__name__}: {exc}",
                    "evaluation_failed",
                )
            if page_index > 1 and evaluation.matched == 0:
                pending_stop = {
                    "kind": "natural",
                    "stop_reason": "NATURAL_END",
                    "stop_detail": "下一页没有匹配行",
                    "stop_detail_code": "empty_page",
                }
                checkpoint = self._checkpoint_next(
                    page_index=page_index,
                    next_url=None,
                    next_page_number=page_number,
                    pages_delta=1,
                    matched_delta=0,
                    duplicates_delta=0,
                    seen_add=[requested_url, final_url],
                    pending_stop=pending_stop,
                    last_page_url=final_url,
                    http_status=status,
                )
                try:
                    self._commit_page(
                        current,
                        page_index=page_index,
                        page_url=final_url,
                        requested_url=requested_url,
                        http_status=status,
                        new_records=[],
                        updates=[],
                        checkpoint=checkpoint,
                    )
                except TaskTransitionError:
                    return self._settle_after_rejected_commit()
                return self._settle(
                    pending_stop["kind"],
                    pending_stop["stop_reason"],
                    pending_stop["stop_detail"],
                    pending_stop["stop_detail_code"],
                )
            new_records, updates, page_added, page_duplicates = self._process_rows(
                evaluation,
                page_index=page_index,
                page_url=final_url,
                requested_url=requested_url,
                http_status=status,
            )
            next_url, next_page_number, stop = self._next_step(
                evaluation=evaluation,
                body=body,
                final_url=final_url,
                page_index=page_index,
                page_number=page_number,
                page_added=page_added,
            )
            if stop is None and next_url is not None:
                budget = self._budget_stop(
                    records=len(self._records),
                    pages=int(self._checkpoint.get("pages_scanned") or 0) + 1,
                    requests=self._requests_count(),
                    elapsed=self._elapsed_run_seconds(),
                    limits=limits,
                )
                if budget is not None:
                    stop_reason, detail, detail_code = budget
                    stop = {
                        "kind": "budget",
                        "stop_reason": stop_reason,
                        "stop_detail": detail,
                        "stop_detail_code": detail_code,
                    }
                    next_url = None
            checkpoint = self._checkpoint_next(
                page_index=page_index,
                next_url=next_url,
                next_page_number=next_page_number,
                pages_delta=1,
                matched_delta=int(evaluation.matched),
                duplicates_delta=page_duplicates,
                seen_add=[requested_url, final_url],
                pending_stop=stop,
                last_page_url=final_url,
                http_status=status,
            )
            try:
                self._commit_page(
                    current,
                    page_index=page_index,
                    page_url=final_url,
                    requested_url=requested_url,
                    http_status=status,
                    new_records=new_records,
                    updates=updates,
                    checkpoint=checkpoint,
                )
            except TaskTransitionError:
                return self._settle_after_rejected_commit()
            self._event(
                "manual_page_committed",
                page_index=page_index,
                page_url=final_url,
                matched=int(evaluation.matched),
                added=page_added,
                duplicates=page_duplicates,
                conflicts=int(checkpoint.get("conflicts") or 0),
                records=int(checkpoint.get("records") or 0),
                pages=int(checkpoint.get("pages_scanned") or 0),
                next_url=checkpoint.get("next_url"),
                pending_stop=checkpoint.get("pending_stop"),
            )
            if isinstance(stop, dict):
                return self._settle(
                    str(stop.get("kind") or "natural"),
                    str(stop.get("stop_reason") or "NATURAL_END"),
                    str(stop.get("stop_detail") or ""),
                    stop.get("stop_detail_code"),
                )

    def _settle_after_rejected_commit(self) -> str:
        current = self._reload_task()
        if current.state in {"CANCELLING", "CANCELLED"}:
            return self._settle_cancelled(current)
        if current.state in {"PAUSING", "PAUSED"}:
            return self._settle_paused(current)
        return self._settle(
            "error",
            "ENVIRONMENT_ERROR",
            "manual page commit was rejected",
            "commit_rejected",
        )


def publish_stopped_manual_task(
    store: TaskStore,
    task: Task,
    *,
    out_root: str | Path,
    reason: str,
    detail: str,
    lease: Lease | None = None,
) -> bool:
    """Write manual result files after an interrupted/failed/cancelled run."""
    cancelled = reason == "USER_CANCELLED"
    state = "CANCELLED" if cancelled else "FINISHED"
    records = store.list_manual_records(task.task_id)
    counters_in = task.counters if isinstance(task.counters, dict) else {}
    checkpoint = (
        counters_in.get("manual_checkpoint")
        if isinstance(counters_in.get("manual_checkpoint"), dict)
        else {}
    )
    counts = manual_counts(
        records,
        pages=int(checkpoint.get("pages_scanned") or 0),
        matched=int(checkpoint.get("matched") or 0),
        duplicates=int(checkpoint.get("duplicates") or 0),
    )
    outcome = "CANCELLED" if cancelled else ("PARTIAL" if records else "FAILED")
    finished_at = task.finished_at or utc_now()
    snapshot = manual_snapshot(task)
    result_payload = build_manual_result(
        task,
        state=state,
        outcome=outcome,
        stop_reason=reason,
        stop_detail=detail,
        stop_detail_code=(
            "user_cancelled" if cancelled else "stopped_before_finish"
        ),
        finished_at=finished_at,
        counts=counts,
        snapshot=snapshot,
        recovery={"takeover": recovery_takeover(task)},
    )
    task_dir = Path(out_root) / task.task_id

    def publish() -> None:
        write_manual_outputs(
            task_dir,
            snapshot,
            records,
            result_payload,
            write_text=write_text,
            write_json=write_json,
        )

    output = dict(task.output or {})
    output.pop("recovery_export_pending", None)
    counters = dict(counters_in)
    counters.update(counts)
    return store.update_task(
        task.task_id,
        lease=lease,
        expected_state=task.state,
        publish=publish,
        state=state,
        outcome=outcome,
        stop_reason=reason,
        counters=counters,
        output=output,
        finished_at=finished_at,
    )


__all__ = [
    "ManualFetchRule",
    "ManualRuleError",
    "ManualTaskRunner",
    "build_manual_task",
    "publish_stopped_manual_task",
    "validate_manual_task_rule",
]
