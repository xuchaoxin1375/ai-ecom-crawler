"""Read-only OpenCode Console enrichment for subscription accounts.

The Go usage endpoint only returns percentages. The Console pages expose
plan, exact meter amounts, wallet balance and the workspace's model toggles
through read-only JSON endpoints. Everything here is best-effort: a missing
permission or a changed endpoint must not break the primary usage refresh.
"""

from __future__ import annotations

import csv
import io
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import httpx2

from .models import SubscriptionError, parse_timestamp

CONSOLE_API_BASE = "https://opencode.ai/console/api"
PLAN_LABELS = {
    "go": "Go",
    "go-plus": "Go Plus",
    "go-teams": "Go Teams",
}
PLAN_USAGE_KEYS = frozenset(PLAN_LABELS)


def _headers(key: str) -> dict[str, str]:
    return {
        "Accept": "application/json",
        "Authorization": f"Bearer {key}",
        "User-Agent": "ai-ecom-crawler-subscriptions/0.1",
    }


def _get_json(
    client: httpx2.Client,
    url: str,
    key: str,
    purpose: str,
) -> object:
    try:
        response = client.get(url, headers=_headers(key))
    except httpx2.TimeoutException as exc:
        raise SubscriptionError("network_error", f"{purpose}请求超时") from exc
    except httpx2.HTTPError as exc:
        raise SubscriptionError("network_error", f"{purpose}请求失败") from exc
    except OSError as exc:
        raise SubscriptionError("network_error", f"{purpose}请求失败") from exc

    status = response.status_code
    if not 200 <= status < 300:
        raise SubscriptionError(
            "http_error",
            f"{purpose}返回 HTTP {status}",
            status_code=status,
        )
    try:
        return response.json()
    except ValueError as exc:
        raise SubscriptionError(
            "invalid_response",
            f"{purpose}返回了无效 JSON",
            status_code=status,
        ) from exc


def _as_mapping(value: object) -> dict[str, Any] | None:
    return value if isinstance(value, dict) else None


def _text(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def _micro_cents(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return round(float(value) / 100_000_000, 2)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return None
        try:
            return round(float(text) / 100_000_000, 2)
        except ValueError:
            return None
    return None


def _parse_datetime(value: object) -> datetime | None:
    normalized = parse_timestamp(value)
    if not normalized:
        return None
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def parse_console_details(
    go_status: object | None,
    billing_status: object | None,
    workspace: object | None,
) -> dict[str, Any]:
    """Extract the small, non-identifying subset the page needs.

    Billing IDs, payment method IDs, user IDs and invoice references stay out
    of the snapshot. The Go status meters are intentionally not copied: they
    are a normalized internal allowance, not the model's list-price quota.
    """

    details: dict[str, Any] = {
        "plan": None,
        "wallet": None,
        "period_start": None,
        "period_end": None,
    }
    status = _as_mapping(go_status)
    if status:
        product = _text(status.get("product")) or "go"
        access = _as_mapping(status.get("access")) or {}
        details["period_start"] = parse_timestamp(access.get("startsAt"))
        details["period_end"] = parse_timestamp(
            access.get("endsAt")
        ) or parse_timestamp(status.get("termEndsAt"))
        cancel = bool(status.get("cancelAtPeriodEnd"))
        details["plan"] = {
            "id": product,
            "label": PLAN_LABELS.get(product, product),
            "status": "cancelling" if cancel else "active",
            "monthly_grant": None,
            "renews_at": parse_timestamp(status.get("termEndsAt"))
            or details["period_end"],
            "payment_method": _text(status.get("paymentMethodKind")),
            "cancel_at_period_end": cancel,
            "workspace": None,
        }

    org = _as_mapping(workspace)
    if org:
        org_data = _as_mapping(org.get("org")) or {}
        name = _text(org_data.get("name"))
        if details["plan"] is not None:
            details["plan"]["workspace"] = name
        elif name:
            plan_id = _text(org.get("plan"))
            if plan_id:
                details["plan"] = {
                    "id": plan_id,
                    "label": PLAN_LABELS.get(plan_id, plan_id),
                    "status": "active" if org.get("hasGoSubscription") else None,
                    "monthly_grant": None,
                    "renews_at": None,
                    "payment_method": None,
                    "cancel_at_period_end": None,
                    "workspace": name,
                }

    billing = _as_mapping(billing_status)
    if billing:
        balance = _micro_cents(billing.get("balanceMicroCents"))
        available = _micro_cents(billing.get("availableMicroCents"))
        if balance is not None or available is not None:
            details["wallet"] = {
                "balance": balance,
                "available": available if available is not None else balance,
                "currency": "USD",
            }
    return details


def fetch_console_details(client: httpx2.Client, key: str) -> dict[str, Any]:
    """Fetch plan, wallet and workspace details, ignoring individual failures."""

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {
            "go_status": pool.submit(
                _get_json,
                client,
                f"{CONSOLE_API_BASE}/go/status",
                key,
                "OpenCode 套餐",
            ),
            "billing_status": pool.submit(
                _get_json,
                client,
                f"{CONSOLE_API_BASE}/billing/status",
                key,
                "OpenCode 余额",
            ),
            "workspace": pool.submit(
                _get_json,
                client,
                f"{CONSOLE_API_BASE}/orgs/current",
                key,
                "OpenCode 工作区",
            ),
        }
        values: dict[str, object | None] = {}
        for field, future in futures.items():
            try:
                values[field] = future.result()
            except SubscriptionError:
                values[field] = None
    return parse_console_details(
        values["go_status"],
        values["billing_status"],
        values["workspace"],
    )


def fetch_console_subscription_models(
    client: httpx2.Client,
    key: str,
) -> dict[str, bool] | None:
    """Return model id -> enabled, or None when the endpoint is unavailable."""

    try:
        payload = _get_json(
            client,
            f"{CONSOLE_API_BASE}/go/subscription/models",
            key,
            "OpenCode 订阅模型",
        )
    except SubscriptionError:
        return None
    root = _as_mapping(payload) or {}
    items = root.get("models")
    if not isinstance(items, list):
        return None
    result: dict[str, bool] = {}
    for item in items:
        row = _as_mapping(item) or {}
        model_id = _text(row.get("id"))
        enabled = row.get("enabled")
        if model_id and isinstance(enabled, bool):
            result[model_id] = enabled
    return result or None


def fetch_usage_export(
    client: httpx2.Client,
    key: str,
    range_value: str = "90d",
) -> str | None:
    """Return the raw usage CSV, or None when the export is unavailable."""

    try:
        response = client.get(
            f"{CONSOLE_API_BASE}/v2/usage/export?range={range_value}",
            headers=_headers(key),
        )
    except (httpx2.TimeoutException, httpx2.HTTPError, OSError):
        return None
    if not 200 <= response.status_code < 300:
        return None
    content = getattr(response, "content", None)
    if isinstance(content, bytes):
        try:
            return content.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
    if isinstance(content, str):
        return content
    return None


def _int_value(value: object) -> int:
    try:
        return int(str(value or "0"))
    except (TypeError, ValueError):
        return 0


def _day_value(value: object) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def _model_limit(
    model_id: str,
    models: dict[str, dict[str, Any]],
    plan_key: str,
) -> float | None:
    meta = models.get(model_id) or {}
    monthly = _as_mapping(meta.get("monthly_usage")) or {}
    limit = monthly.get(plan_key)
    return round(float(limit), 2) if limit is not None else None


def summarize_usage_export(
    csv_text: str,
    *,
    period_start: str | None,
    period_end: str | None,
    plan_id: str | None,
    models: dict[str, dict[str, Any]],
    today: date | None = None,
) -> dict[str, Any] | None:
    """Aggregate the usage CSV for a Go period and keep daily rows.

    The CSV is daily. When the period starts mid-day, the first day is
    excluded from the period summary because its cost cannot be split from
    the previous period; this matches Console's custom activity range. The
    daily rows keep the whole export window so the page can aggregate a user
    selected date range without another request. ``today`` is injectable for
    tests.
    """

    if not csv_text.strip():
        return None
    try:
        rows = list(csv.DictReader(io.StringIO(csv_text)))
    except csv.Error:
        return None
    if not rows:
        return None

    today = today or datetime.now(UTC).date()
    start_dt = _parse_datetime(period_start)
    end_dt = _parse_datetime(period_end)
    if start_dt is not None:
        start_date = start_dt.date()
        if start_dt.time() != time(0, 0):
            start_date += timedelta(days=1)
    else:
        start_date = today - timedelta(days=29)
    end_date = min(end_dt.date(), today) if end_dt is not None else today
    if end_date < start_date:
        return None

    plan_key = plan_id if plan_id in PLAN_USAGE_KEYS else "go"
    start_text = start_date.isoformat()
    end_text = end_date.isoformat()

    daily: dict[tuple[str, str], dict[str, Any]] = {}
    available_start: str | None = None
    available_end: str | None = None
    for row in rows:
        if row.get("provider") != "opencode-go":
            continue
        day = _day_value(row.get("day"))
        model_id = str(row.get("model") or "").strip()
        if not day or not model_id:
            continue
        requests = _int_value(row.get("requests"))
        try:
            cost = float(row.get("cost_usd") or 0)
        except (TypeError, ValueError):
            continue
        if requests <= 0 and cost <= 0:
            continue
        entry = daily.setdefault(
            (day, model_id),
            {
                "requests": 0,
                "cost_usd": 0.0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_read_tokens": 0,
            },
        )
        entry["requests"] += requests
        entry["cost_usd"] += cost
        entry["input_tokens"] += _int_value(row.get("input_tokens"))
        entry["output_tokens"] += _int_value(row.get("output_tokens"))
        entry["cache_read_tokens"] += _int_value(row.get("cache_read_tokens"))
        if available_start is None or day < available_start:
            available_start = day
        if available_end is None or day > available_end:
            available_end = day

    if not daily:
        return None

    by_model: dict[str, dict[str, Any]] = {}
    for (day, model_id), entry in daily.items():
        if not (start_text <= day <= end_text):
            continue
        target = by_model.setdefault(
            model_id,
            {
                "requests": 0,
                "cost_usd": 0.0,
                "input_tokens": 0,
                "output_tokens": 0,
                "cache_read_tokens": 0,
            },
        )
        target["requests"] += entry["requests"]
        target["cost_usd"] += entry["cost_usd"]
        target["input_tokens"] += entry["input_tokens"]
        target["output_tokens"] += entry["output_tokens"]
        target["cache_read_tokens"] += entry["cache_read_tokens"]

    model_entries: list[dict[str, Any]] = []
    for model_id, entry in by_model.items():
        meta = models.get(model_id) or {}
        model_entries.append(
            {
                "id": model_id,
                "name": str(meta.get("name") or model_id),
                "limit_usd": _model_limit(model_id, models, plan_key),
                "requests": entry["requests"],
                "input_tokens": entry["input_tokens"],
                "output_tokens": entry["output_tokens"],
                "cache_read_tokens": entry["cache_read_tokens"],
                "cost_usd": round(entry["cost_usd"], 2),
            }
        )
    model_entries.sort(key=lambda item: (-item["cost_usd"], item["id"]))

    daily_entries: list[dict[str, Any]] = []
    for (day, model_id), entry in sorted(daily.items()):
        meta = models.get(model_id) or {}
        daily_entries.append(
            {
                "day": day,
                "model_id": model_id,
                "name": str(meta.get("name") or model_id),
                "limit_usd": _model_limit(model_id, models, plan_key),
                "requests": entry["requests"],
                "input_tokens": entry["input_tokens"],
                "output_tokens": entry["output_tokens"],
                "cache_read_tokens": entry["cache_read_tokens"],
                "cost_usd": round(entry["cost_usd"], 6),
            }
        )

    return {
        "plan_id": plan_key,
        "period_start": period_start,
        "period_end": period_end,
        "range_start": start_text,
        "range_end": end_text,
        "available_start": available_start,
        "available_end": available_end,
        "models": model_entries,
        "daily": daily_entries,
        "total_cost_usd": round(sum(item["cost_usd"] for item in model_entries), 2),
    }


def apply_console_details(
    snapshot: dict[str, Any],
    details: dict[str, Any],
) -> dict[str, Any]:
    """Merge best-effort Console plan/wallet details into a snapshot."""

    plan = details.get("plan")
    if plan:
        snapshot["plan"] = plan
        if plan.get("renews_at"):
            snapshot["billing_period_end"] = plan["renews_at"]
    wallet = details.get("wallet")
    if wallet:
        snapshot["wallet"] = wallet
    return snapshot
