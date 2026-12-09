"""Read-only pagination for the per-run request log.

``requests.ndjson`` is append-only request telemetry written by the runtime.
This module turns it into the page the request-log tab shows.  Pages are newest
first by default and can be read oldest first with ``order="asc"``.  It never
mutates the file or task state and keeps memory bounded by the requested page,
not by the file size.

The reader is deliberately independent from :mod:`analysis`: analysis buckets
the same file for charts, while this module preserves individual attempts and
their ordering for inspection.
"""

from __future__ import annotations

import hashlib
import json
import math
import threading
from bisect import bisect_right
from collections import deque
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

from .telemetry import request_proxy_label

MAX_LIMIT = 200
MAX_FILTERS = 12
MAX_FILTER_BYTES = 4000
LEVELS = frozenset({"all", "errors", "retry", "429"})
FILTER_MATCHES = frozenset({"all", "any"})
ORDERS = frozenset({"desc", "asc"})
TRUNCATION_REASONS = frozenset({"records", "bytes"})

DEFAULT_RATE_WINDOW_SECONDS = 60
_STATS_CACHE_LIMIT = 64
_STATS_LOCK = threading.Lock()
_STATS_CACHE: dict[str, dict[str, Any]] = {}

STRING_OPERATORS = frozenset(
    {
        "eq",
        "neq",
        "contains",
        "not_contains",
        "starts_with",
        "ends_with",
        "exists",
        "not_exists",
    }
)
NUMBER_OPERATORS = frozenset({"eq", "neq", "gt", "gte", "lt", "lte"})
STATUS_OPERATORS = NUMBER_OPERATORS | {"is_error"}
FILTER_OPERATORS: dict[str, frozenset[str]] = {
    "url": STRING_OPERATORS,
    "proxy": STRING_OPERATORS,
    "status": frozenset(STATUS_OPERATORS),
    "engine": frozenset({"eq", "neq"}),
    "item_type": frozenset({"eq", "neq", "exists", "not_exists"}),
    "attempt": NUMBER_OPERATORS,
    "duration_ms": NUMBER_OPERATORS,
    "bytes": NUMBER_OPERATORS,
    "error": STRING_OPERATORS,
}
NUMERIC_FIELDS = frozenset({"status", "attempt", "duration_ms", "bytes"})
NO_VALUE_OPERATORS = frozenset({"exists", "not_exists", "is_error"})


class RequestFilterError(ValueError):
    """Raised when a structured request-log filter is invalid."""


@dataclass(frozen=True)
class RequestFilter:
    field: str
    operator: str
    value: str | float | None = None



def _parse_ts(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _iso_ms(value: datetime) -> str:
    return value.astimezone(UTC).isoformat(timespec="milliseconds").replace(
        "+00:00", "Z"
    )


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_request_filters(raw: str | None) -> list[RequestFilter]:
    """Parse and validate the JSON filter array from the request-log API."""

    if raw is None or not raw.strip():
        return []
    if len(raw.encode("utf-8")) > MAX_FILTER_BYTES:
        raise RequestFilterError(f"filter must be at most {MAX_FILTER_BYTES} bytes")
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RequestFilterError("filter must be valid JSON") from exc
    if not isinstance(payload, list):
        raise RequestFilterError("filter must be a JSON array")
    if len(payload) > MAX_FILTERS:
        raise RequestFilterError(f"filter supports at most {MAX_FILTERS} conditions")

    filters: list[RequestFilter] = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise RequestFilterError(f"filter[{index}] must be an object")
        field = item.get("field")
        operator = item.get("operator")
        if not isinstance(field, str) or field not in FILTER_OPERATORS:
            raise RequestFilterError(f"filter[{index}] has an unknown field")
        if (
            not isinstance(operator, str)
            or operator not in FILTER_OPERATORS[field]
        ):
            raise RequestFilterError(
                f"filter[{index}] operator is not supported for {field}"
            )
        raw_value = item.get("value")
        if operator in NO_VALUE_OPERATORS:
            if raw_value not in (None, ""):
                raise RequestFilterError(
                    f"filter[{index}] operator {operator} does not take a value"
                )
            value: str | float | None = None
        elif field in NUMERIC_FIELDS:
            if isinstance(raw_value, bool) or raw_value in (None, ""):
                raise RequestFilterError(f"filter[{index}] requires a numeric value")
            try:
                number = float(raw_value)
            except (TypeError, ValueError) as exc:
                raise RequestFilterError(
                    f"filter[{index}] requires a numeric value"
                ) from exc
            if not math.isfinite(number):
                raise RequestFilterError(f"filter[{index}] requires a finite number")
            value = number
        else:
            if not isinstance(raw_value, str) or not raw_value.strip():
                raise RequestFilterError(f"filter[{index}] requires a text value")
            value = raw_value.strip()
        filters.append(RequestFilter(field=field, operator=operator, value=value))
    return filters



def _normalize_proxy(payload: dict[str, Any]) -> str | None:
    """Return the sanitized proxy label, or ``None`` when the record predates it.

    Records written before the field existed must stay unknown rather than
    being read as direct traffic.  Present values are re-sanitized on read so
    a hand-edited log cannot smuggle credentials into an API response.
    """

    if "proxy" not in payload:
        return None
    value = payload.get("proxy")
    if not isinstance(value, str):
        return None
    return request_proxy_label(value)


def _normalize(payload: dict[str, Any], seq: int) -> dict[str, Any] | None:
    ts = _parse_ts(payload.get("ts"))
    url = str(payload.get("url") or "").strip()
    if ts is None or not url:
        return None
    error = str(payload.get("error") or "").strip()
    retry_after = _as_float(payload.get("retry_after"))
    item_type = payload.get("item_type")
    return {
        "seq": seq,
        "ts": _iso_ms(ts),
        "attempt": max(1, _as_int(payload.get("attempt"), 1)),
        "engine": str(payload.get("engine") or "unknown").strip() or "unknown",
        "proxy": _normalize_proxy(payload),
        "item_type": str(item_type).strip() if item_type else None,
        "url": url,
        "status": max(0, _as_int(payload.get("status"), 0)),
        "duration_ms": round(max(0.0, _as_float(payload.get("duration_ms")) or 0.0), 1),
        "bytes": max(0, _as_int(payload.get("bytes"), 0)),
        "error": error[:300] if error else None,
        "retry_after": retry_after,
    }


def _request_records_by_url(path: Path) -> dict[str, list[dict[str, Any]]]:
    """Index request attempts by URL for read-time event enrichment.

    The returned records stay read-only; callers must not mutate them.
    """

    stats: dict[str, Any] = {
        "skipped_lines": 0,
        "truncated": False,
        "truncated_reason": None,
        "valid_records": 0,
        "quick_counts": {"errors": 0, "retry": 0, "rate_limited": 0},
    }
    by_url: dict[str, list[dict[str, Any]]] = {}
    for record in _iter_records(path, stats):
        by_url.setdefault(record["url"], []).append(record)
    for records in by_url.values():
        records.sort(key=lambda record: record["ts"])
    return by_url


@lru_cache(maxsize=8)
def _cached_request_records_by_url(
    path: str, mtime_ns: int, size: int
) -> dict[str, list[dict[str, Any]]]:
    return _request_records_by_url(Path(path))


def request_records_by_url(path: str | Path) -> dict[str, list[dict[str, Any]]]:
    """Return cached request attempts keyed by URL, or an empty index."""

    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        return {}
    return _cached_request_records_by_url(str(path), stat.st_mtime_ns, stat.st_size)


def enrich_event_items(
    path: str | Path, items: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Attach final request fields to old ``item_finished`` events.

    Events missing ``http_status`` (or only missing ``proxy``) are matched by
    URL and event time against ``requests.ndjson``.  Files are never rewritten,
    and records that predate the proxy field contribute no proxy value, so
    legacy events stay unknown instead of looking direct.
    """

    def _needs_enrichment(item: dict[str, Any]) -> bool:
        return item.get("event") == "item_finished" and (
            "http_status" not in item or "proxy" not in item
        )

    if not any(_needs_enrichment(item) for item in items):
        return list(items)
    records_by_url = request_records_by_url(path)
    if not records_by_url:
        return list(items)
    enriched: list[dict[str, Any]] = []
    for item in items:
        if not _needs_enrichment(item):
            enriched.append(item)
            continue
        url = str(item.get("url") or "")
        event_ts = str(item.get("ts") or "")
        records = records_by_url.get(url)
        if not records or not event_ts:
            enriched.append(item)
            continue
        timestamps = [record["ts"] for record in records]
        index = bisect_right(timestamps, event_ts) - 1
        if index < 0:
            enriched.append(item)
            continue
        record = records[index]
        enriched_item = dict(item)
        if "http_status" not in item:
            enriched_item.update(
                {
                    "http_status": record["status"],
                    "engine": record["engine"],
                    "duration_ms": record["duration_ms"],
                }
            )
        if "proxy" not in item and record["proxy"] is not None:
            enriched_item["proxy"] = record["proxy"]
        enriched.append(enriched_item)
    return enriched


def _iter_records(path: Path, stats: dict[str, Any]) -> Iterator[dict[str, Any]]:
    try:
        handle = path.open("r", encoding="utf-8", errors="replace")
    except OSError:
        return
    seq = 0
    with handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                stats["skipped_lines"] += 1
                continue
            if not isinstance(payload, dict):
                stats["skipped_lines"] += 1
                continue
            if payload.get("event") == "truncated":
                stats["truncated"] = True
                reason = payload.get("reason")
                stats["truncated_reason"] = (
                    reason if reason in TRUNCATION_REASONS else None
                )
                continue
            record = _normalize(payload, seq)
            if record is None:
                stats["skipped_lines"] += 1
                continue
            seq += 1
            stats["valid_records"] += 1
            status = record["status"]
            if status == 0 or status >= 400:
                stats["quick_counts"]["errors"] += 1
            if record["attempt"] > 1:
                stats["quick_counts"]["retry"] += 1
            if status == 429:
                stats["quick_counts"]["rate_limited"] += 1
            yield record


def _filter_matches(record: dict[str, Any], condition: RequestFilter) -> bool:
    field = condition.field
    operator = condition.operator
    raw = record.get(field)
    if operator == "is_error":
        return record["status"] == 0 or record["status"] >= 400
    if operator in {"exists", "not_exists"}:
        present = raw is not None and str(raw).strip() != ""
        return present if operator == "exists" else not present
    if field in NUMERIC_FIELDS:
        try:
            left = float(raw or 0)
            right = float(condition.value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return False
        if operator == "eq":
            return left == right
        if operator == "neq":
            return left != right
        if operator == "gt":
            return left > right
        if operator == "gte":
            return left >= right
        if operator == "lt":
            return left < right
        return left <= right

    left_text = "" if raw is None else str(raw).casefold()
    right_text = str(condition.value or "").casefold()
    if operator == "eq":
        return left_text == right_text
    if operator == "neq":
        return left_text != right_text
    if operator == "contains":
        return right_text in left_text
    if operator == "not_contains":
        return right_text not in left_text
    if operator == "starts_with":
        return left_text.startswith(right_text)
    return left_text.endswith(right_text)


def _matches(
    record: dict[str, Any],
    level: str,
    needle: str,
    filters: Sequence[RequestFilter],
    match: str,
) -> bool:
    status = record["status"]
    if level == "errors" and not (status == 0 or status >= 400):
        return False
    if level == "retry" and record["attempt"] <= 1:
        return False
    if level == "429" and status != 429:
        return False
    if needle:
        haystacks = (
            record["url"].lower(),
            (record["error"] or "").lower(),
            (record["proxy"] or "").lower(),
        )
        if not any(needle in value for value in haystacks):
            return False
    if filters:
        checks = [_filter_matches(record, condition) for condition in filters]
        if match == "any":
            if not any(checks):
                return False
        elif not all(checks):
            return False
    return True


def read_request_page(
    path: str | Path,
    *,
    limit: int = 50,
    offset: int = 0,
    level: str = "all",
    query: str | None = None,
    filters: Sequence[RequestFilter] = (),
    match: str = "all",
    order: str = "desc",
) -> dict[str, Any]:
    """Return one page of request records in the requested order.

    Filtering happens before pagination, so ``total`` is the number of matching
    records.  ``desc`` keeps the last ``limit`` matches for the first page and
    reads the file a second time for deeper pages.  ``asc`` collects the target
    range during the single counting pass.  Both paths keep memory bounded by
    the requested page, not by the file size.
    """

    if limit < 1 or limit > MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    if offset < 0:
        raise ValueError("offset must be zero or greater")
    if level not in LEVELS:
        raise ValueError(f"unknown request level: {level}")
    if match not in FILTER_MATCHES:
        raise ValueError(f"unknown filter match: {match}")
    if order not in ORDERS:
        raise ValueError(f"unknown request order: {order}")

    path = Path(path)
    needle = (query or "").strip().lower()
    stats: dict[str, Any] = {
        "skipped_lines": 0,
        "truncated": False,
        "truncated_reason": None,
        "valid_records": 0,
        "quick_counts": {"errors": 0, "retry": 0, "rate_limited": 0},
    }
    exists = path.is_file()
    total = 0
    tail: deque[dict[str, Any]] | None = (
        deque(maxlen=limit) if order == "desc" and offset == 0 else None
    )
    head: list[dict[str, Any]] = []
    head_end = offset + limit
    for record in _iter_records(path, stats):
        if not _matches(record, level, needle, filters, match):
            continue
        index = total
        total += 1
        if tail is not None:
            tail.append(record)
        elif order == "asc" and offset <= index < head_end:
            head.append(record)

    if not exists:
        reason: str | None = "legacy"
    elif not stats["valid_records"]:
        reason = "empty"
    else:
        reason = None
    available = stats["valid_records"] > 0

    items: list[dict[str, Any]]
    if order == "asc":
        items = head
    elif offset == 0:
        items = list(reversed(tail)) if tail is not None else []
    else:
        end = total - offset
        if end <= 0:
            items = []
        else:
            start = max(0, end - limit)
            collected: list[dict[str, Any]] = []
            match_index = -1
            second_stats: dict[str, Any] = {
                "skipped_lines": 0,
                "truncated": False,
                "truncated_reason": None,
                "valid_records": 0,
                "quick_counts": {"errors": 0, "retry": 0, "rate_limited": 0},
            }
            for record in _iter_records(path, second_stats):
                if not _matches(record, level, needle, filters, match):
                    continue
                match_index += 1
                if match_index >= end:
                    break
                if match_index >= start:
                    collected.append(record)
            collected.reverse()
            items = collected

    return {
        "available": available,
        "reason": reason,
        "truncated": bool(stats["truncated"]),
        "truncated_reason": stats["truncated_reason"],
        "skipped_lines": int(stats["skipped_lines"]),
        "quick_counts": stats["quick_counts"] if available else None,
        "total": total,
        "offset": offset,
        "limit": limit,
        "order": order,
        "items": items,
    }


def request_log_fingerprint(
    path: str | Path,
    *,
    limit: int,
    offset: int,
    level: str,
    query: str | None,
    filters: str | None = None,
    match: str = "all",
    order: str = "desc",
    state: str,
    updated_at: str | None,
) -> str:
    """Fingerprint file identity, query and task state for ETag/cache keys."""

    path = Path(path)
    try:
        stat = path.stat()
    except OSError:
        file_stats: tuple[int | None, int | None] = (None, None)
    else:
        file_stats = (stat.st_mtime_ns, stat.st_size)
    payload = {
        "path": str(path),
        "mtime_ns": file_stats[0],
        "size": file_stats[1],
        "limit": limit,
        "offset": offset,
        "level": level,
        "query": query or "",
        "filters": filters or "",
        "match": match,
        "order": order,
        "state": state,
        "updated_at": updated_at,
    }
    return hashlib.sha1(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def request_log_etag(fingerprint: str) -> str:
    return f'"{fingerprint}"'


def request_log_stats(
    path: str | Path,
    *,
    now: datetime | None = None,
    started_at: str | datetime | None = None,
    window_seconds: int = DEFAULT_RATE_WINDOW_SECONDS,
) -> dict[str, Any]:
    """Return a cheap total and recent request rate for one log.

    The cache reads only bytes appended since the previous call, so a list page
    can show request counts without reparsing every log.  ``recent_per_minute``
    is anchored to ``now``: a stalled or paused run drops to zero instead of
    reporting its previous speed.  The returned rate uses the configured window
    as the denominator, shortened to the run's elapsed time at startup.
    """

    path = Path(path)
    now = (now or datetime.now(UTC)).astimezone(UTC)
    window = max(1, int(window_seconds))
    missing = {
        "available": False,
        "total": 0,
        "recent_per_minute": None,
        "last_request_at": None,
        "window_seconds": window,
    }
    try:
        stat = path.stat()
    except OSError:
        with _STATS_LOCK:
            _STATS_CACHE.pop(str(path), None)
        return missing

    key = str(path)
    with _STATS_LOCK:
        state = _STATS_CACHE.get(key)
        if state is None or stat.st_size < state["offset"]:
            state = {"offset": 0, "total": 0, "timestamps": deque(), "last_ts": None}
            _STATS_CACHE[key] = state
        if stat.st_size > state["offset"]:
            try:
                with path.open("rb") as handle:
                    handle.seek(state["offset"])
                    data = handle.read(stat.st_size - state["offset"])
            except OSError:
                return missing
            ended = data.rfind(b"\n")
            if ended >= 0:
                chunk = data[: ended + 1]
                for raw_line in chunk.splitlines():
                    if not raw_line.strip():
                        continue
                    try:
                        payload = json.loads(raw_line.decode("utf-8", errors="replace"))
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(payload, dict) or payload.get("event") == "truncated":
                        continue
                    timestamp = _parse_ts(payload.get("ts"))
                    if timestamp is None:
                        continue
                    state["total"] += 1
                    state["timestamps"].append(timestamp)
                    state["last_ts"] = timestamp
                state["offset"] += len(chunk)

        cutoff = now - timedelta(seconds=window * 2)
        timestamps: deque[datetime] = state["timestamps"]
        while timestamps and timestamps[0] < cutoff:
            timestamps.popleft()
        recent_cutoff = now - timedelta(seconds=window)
        recent = sum(1 for timestamp in timestamps if timestamp >= recent_cutoff)
        total = int(state["total"])
        last_ts: datetime | None = state["last_ts"]
        while len(_STATS_CACHE) > _STATS_CACHE_LIMIT:
            _STATS_CACHE.pop(next(iter(_STATS_CACHE)))

    if total <= 0:
        return missing

    started = _parse_ts(started_at) if isinstance(started_at, str) else started_at
    elapsed = float(window)
    if isinstance(started, datetime):
        elapsed = min(elapsed, max(1.0, (now - started.astimezone(UTC)).total_seconds()))
    return {
        "available": True,
        "total": total,
        "recent_per_minute": round(recent / elapsed * 60, 2),
        "last_request_at": _iso_ms(last_ts) if last_ts is not None else None,
        "window_seconds": window,
    }
