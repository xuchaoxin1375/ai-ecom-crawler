"""Read-only pagination for the per-run request log.

``requests.ndjson`` is append-only request telemetry written by the runtime.
This module turns it into the newest-first page the request-log tab shows.  It
never mutates the file or task state and keeps memory bounded by the requested
page, not by the file size.

The reader is deliberately independent from :mod:`analysis`: analysis buckets
the same file for charts, while this module preserves individual attempts and
their ordering for inspection.
"""

from __future__ import annotations

import hashlib
import json
from collections import deque
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

MAX_LIMIT = 200
LEVELS = frozenset({"all", "errors", "retry", "429"})
TRUNCATION_REASONS = frozenset({"records", "bytes"})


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
        "item_type": str(item_type).strip() if item_type else None,
        "url": url,
        "status": max(0, _as_int(payload.get("status"), 0)),
        "duration_ms": round(max(0.0, _as_float(payload.get("duration_ms")) or 0.0), 1),
        "bytes": max(0, _as_int(payload.get("bytes"), 0)),
        "error": error[:300] if error else None,
        "retry_after": retry_after,
    }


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
            yield record


def _matches(record: dict[str, Any], level: str, needle: str) -> bool:
    status = record["status"]
    if level == "errors" and not (status == 0 or status >= 400):
        return False
    if level == "retry" and record["attempt"] <= 1:
        return False
    if level == "429" and status != 429:
        return False
    if needle:
        haystacks = (record["url"].lower(), (record["error"] or "").lower())
        if not any(needle in value for value in haystacks):
            return False
    return True


def read_request_page(
    path: str | Path,
    *,
    limit: int = 50,
    offset: int = 0,
    level: str = "all",
    query: str | None = None,
) -> dict[str, Any]:
    """Return one newest-first page of request records.

    Filtering happens before pagination, so ``total`` is the number of matching
    records.  The first page keeps only the last ``limit`` matches while
    counting; deeper pages read the file a second time and collect just the
    requested range.  Both paths keep memory bounded by the page depth.
    """

    if limit < 1 or limit > MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}")
    if offset < 0:
        raise ValueError("offset must be zero or greater")
    if level not in LEVELS:
        raise ValueError(f"unknown request level: {level}")

    path = Path(path)
    needle = (query or "").strip().lower()
    stats: dict[str, Any] = {
        "skipped_lines": 0,
        "truncated": False,
        "truncated_reason": None,
        "valid_records": 0,
    }
    exists = path.is_file()
    total = 0
    tail: deque[dict[str, Any]] | None = deque(maxlen=limit) if offset == 0 else None
    for record in _iter_records(path, stats):
        if not _matches(record, level, needle):
            continue
        total += 1
        if tail is not None:
            tail.append(record)

    if not exists:
        reason: str | None = "legacy"
    elif not stats["valid_records"]:
        reason = "empty"
    else:
        reason = None
    available = stats["valid_records"] > 0

    items: list[dict[str, Any]]
    if offset == 0:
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
            }
            for record in _iter_records(path, second_stats):
                if not _matches(record, level, needle):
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
        "total": total,
        "offset": offset,
        "limit": limit,
        "items": items,
    }


def request_log_fingerprint(
    path: str | Path,
    *,
    limit: int,
    offset: int,
    level: str,
    query: str | None,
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
        "state": state,
        "updated_at": updated_at,
    }
    return hashlib.sha1(
        json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
    ).hexdigest()


def request_log_etag(fingerprint: str) -> str:
    return f'"{fingerprint}"'
