"""Webshare account and proxy-pool client.

Only the service layer sees the API token and proxy passwords.  Public views
are built from :func:`webshare_proxy_model`, which masks addresses and drops
credentials.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any, Self
from urllib.parse import urlencode

import httpx2

from .models import (
    ProxyError,
    WebshareStatus,
    isoformat,
    mask_proxy_address,
    parse_datetime,
    utc_now,
    validate_outbound_proxy,
    webshare_group_summaries,
    webshare_proxy_model,
)

DEFAULT_BASE_URL = "https://proxy.webshare.io"
DEFAULT_TIMEOUT = 20.0
MAX_PAGES = 20
PAGE_SIZE = 100


class WebshareClient:
    def __init__(
        self,
        api_key: str,
        *,
        outbound_proxy: str = "",
        timeout: float = DEFAULT_TIMEOUT,
        base_url: str = DEFAULT_BASE_URL,
        page_size: int = PAGE_SIZE,
    ) -> None:
        self.api_key = str(api_key or "").strip()
        self._base_url = base_url.rstrip("/")
        self._page_size = max(1, int(page_size))
        self._headers = {"Accept": "application/json", "User-Agent": "ecom-crawler-proxy-monitor"}
        if self.api_key:
            self._headers["Authorization"] = f"Token {self.api_key}"
        validated_proxy = validate_outbound_proxy(outbound_proxy)
        proxy = validated_proxy or None
        self._client = httpx2.Client(
            proxy=proxy,
            timeout=httpx2.Timeout(timeout, connect=min(timeout, 5.0)),
            trust_env=False,
            headers=self._headers,
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    def _request(self, path: str, *, params: Mapping[str, Any] | None = None) -> Any:
        if not self.api_key:
            raise ProxyError("WEBSHARE_NOT_CONFIGURED", "尚未配置 Webshare API key", 400)
        query = f"?{urlencode(params)}" if params else ""
        try:
            response = self._client.get(f"{self._base_url}{path}{query}")
        except httpx2.TimeoutException as exc:
            raise ProxyError("WEBSHARE_TIMEOUT", "Webshare API 请求超时", 504) from exc
        except httpx2.HTTPError as exc:
            raise ProxyError(
                "WEBSHARE_API_ERROR",
                f"Webshare API 不可达：{type(exc).__name__}",
                503,
            ) from exc
        if response.status_code == 401:
            raise ProxyError("WEBSHARE_AUTH_ERROR", "Webshare API key 无效或已撤销", 401)
        if response.status_code == 402:
            raise ProxyError(
                "WEBSHARE_BANDWIDTH_LIMIT",
                "Webshare 返回 402：套餐或带宽状态不允许转发",
                402,
            )
        if response.status_code == 429:
            retry_after = response.headers.get("Retry-After") or ""
            message = "Webshare API 限流"
            if retry_after:
                message += f"，请在 {retry_after} 秒后重试"
            raise ProxyError("WEBSHARE_RATE_LIMITED", message, 429)
        if response.status_code >= 400:
            detail = response.text.strip()[:300]
            raise ProxyError(
                "WEBSHARE_API_ERROR",
                f"Webshare API 返回 HTTP {response.status_code}"
                + (f"：{detail}" if detail else ""),
                502,
            )
        try:
            return response.json()
        except ValueError as exc:
            raise ProxyError("WEBSHARE_API_ERROR", "Webshare API 返回了非 JSON 响应", 502) from exc

    def subscription(self) -> dict[str, Any]:
        data = self._request("/api/v2/subscription/")
        return data if isinstance(data, dict) else {}

    def plan(self, plan_id: str | int) -> dict[str, Any]:
        data = self._request(f"/api/v2/subscription/plan/{plan_id}/")
        return data if isinstance(data, dict) else {}

    def list_status(self, plan_id: str | int) -> dict[str, Any]:
        data = self._request("/api/v3/proxy/list/status", params={"plan_id": plan_id})
        return data if isinstance(data, dict) else {}

    def stats(self, plan_id: str | int) -> dict[str, Any]:
        data = self._request("/api/v2/stats/aggregate/", params={"plan_id": plan_id})
        return data if isinstance(data, dict) else {}

    def activity(
        self,
        plan_id: str | int | None = None,
        *,
        limit: int = 50,
        starting_after: str = "",
        minutes: int = 30,
        failed_only: bool = False,
        until: str = "",
    ) -> dict[str, Any]:
        """Read per-request activity, newest first.

        Webshare caps the default window at six days and activity history at
        90 days; callers pass an explicit lookback so the UI and the API agree
        on the range. ``starting_after`` is the last activity timestamp from
        the previous page, as documented by Webshare. ``until`` freezes the
        window end so every page of one snapshot shares the same
        ``timestamp__gte``/``timestamp__lte`` bounds; without it the window
        slides with each request and counts/pages drift while paging.
        """

        now = utc_now()
        window_end = min(parse_datetime(until) or now, now)
        lookback = max(1, min(int(minutes), 24 * 90 * 60))
        window_start = window_end - timedelta(minutes=lookback)
        params: dict[str, Any] = {
            "page_size": max(1, min(int(limit), 100)),
            "timestamp__gte": isoformat(window_start),
            "timestamp__lte": isoformat(window_end),
        }
        if plan_id:
            params["plan_id"] = plan_id
        if starting_after:
            params["starting_after"] = starting_after
        if failed_only:
            params["error_reason"] = "*"
        data = self._request("/api/v2/proxy/activity/", params=params)
        if not isinstance(data, dict):
            return {}
        return {
            **data,
            "window_start": isoformat(window_start) or "",
            "window_end": isoformat(window_end) or "",
        }

    def proxy_list(self, plan_id: str | int) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        expected: int | None = None
        for page in range(1, MAX_PAGES + 1):
            data = self._request(
                "/api/v2/proxy/list/",
                params={
                    "mode": "direct",
                    "page": page,
                    "page_size": self._page_size,
                    "plan_id": plan_id,
                },
            )
            results = data.get("results") if isinstance(data, Mapping) else None
            if not isinstance(results, list):
                break
            items.extend(item for item in results if isinstance(item, dict))
            try:
                expected = int(data.get("count") or 0)
            except (TypeError, ValueError):
                expected = None
            if len(results) < self._page_size:
                break
            if expected is not None and len(items) >= expected:
                break
            if len(results) == 0:
                break
        return items

    def usage(self, plan_id: str | int | None = None) -> dict[str, Any]:
        """Refresh only account usage; the proxy list is intentionally skipped.

        The node list is stable, so periodic polling should fetch plan and
        aggregate stats only. Full pool refreshes stay user-triggered.
        """

        subscription = self.subscription()
        resolved_plan = str(plan_id or subscription.get("plan") or "").strip()
        if not resolved_plan:
            raise ProxyError("WEBSHARE_API_ERROR", "Webshare 订阅没有 plan_id", 502)
        with ThreadPoolExecutor(max_workers=2) as pool:
            plan_future = pool.submit(self.plan, resolved_plan)
            stats_future = pool.submit(self.stats, resolved_plan)
            plan = plan_future.result()
            stats = stats_future.result()
        return {
            "plan_id": resolved_plan,
            "subscription": subscription,
            "plan": plan,
            "stats": stats,
        }

    def snapshot_with_credentials(
        self,
        plan_id: str | int | None = None,
        *,
        account: Mapping[str, Any] | None = None,
        nodes_only: bool = False,
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        if account is not None:
            resolved_plan = account["plan_id"]
            with ThreadPoolExecutor(max_workers=2) as pool:
                status_future = pool.submit(self.list_status, resolved_plan)
                raw_proxies = self.proxy_list(resolved_plan)
                list_status = status_future.result()
            return build_pool(
                raw_proxies,
                subscription=account["subscription"],
                plan=account["plan"],
                stats=account["stats"],
                list_status=list_status,
                plan_id=resolved_plan,
            ), proxy_credentials(raw_proxies)
        subscription = self.subscription()
        resolved_plan = str(plan_id or subscription.get("plan") or "").strip()
        if not resolved_plan:
            raise ProxyError("WEBSHARE_API_ERROR", "Webshare 订阅没有 plan_id", 502)
        if nodes_only:
            return self.snapshot_with_credentials(account={
                "plan_id": resolved_plan, "subscription": subscription, "plan": {}, "stats": {},
            })
        with ThreadPoolExecutor(max_workers=4) as pool:
            plan_future = pool.submit(self.plan, resolved_plan)
            stats_future = pool.submit(self.stats, resolved_plan)
            status_future = pool.submit(self.list_status, resolved_plan)
            proxies_future = pool.submit(self.proxy_list, resolved_plan)
            plan = plan_future.result()
            stats = stats_future.result()
            list_status = status_future.result()
            raw_proxies = proxies_future.result()
        pool_view = build_pool(
            raw_proxies,
            subscription=subscription,
            plan=plan,
            stats=stats,
            list_status=list_status,
            plan_id=resolved_plan,
            source="api",
        )
        return pool_view, proxy_credentials(raw_proxies)

    def snapshot(self, plan_id: str | int | None = None) -> dict[str, Any]:
        subscription = self.subscription()
        resolved_plan = str(plan_id or subscription.get("plan") or "").strip()
        if not resolved_plan:
            raise ProxyError("WEBSHARE_API_ERROR", "Webshare 订阅没有 plan_id", 502)
        # Plan, stats, list status and the first proxy page are independent.
        # Run them together so a slow account endpoint does not serialize the
        # whole pool refresh. proxy_list stays on this thread so pagination
        # order is preserved.
        with ThreadPoolExecutor(max_workers=4) as pool:
            plan_future = pool.submit(self.plan, resolved_plan)
            stats_future = pool.submit(self.stats, resolved_plan)
            status_future = pool.submit(self.list_status, resolved_plan)
            proxies_future = pool.submit(self.proxy_list, resolved_plan)
            plan = plan_future.result()
            stats = stats_future.result()
            list_status = status_future.result()
            raw_proxies = proxies_future.result()
        return build_pool(
            raw_proxies,
            subscription=subscription,
            plan=plan,
            stats=stats,
            list_status=list_status,
            plan_id=resolved_plan,
            source="api",
        )


def parse_download_list(text: str) -> list[dict[str, Any]]:
    """Parse the ``host:port:user:password`` download response.

    The fallback source has no country metadata; callers must keep these
    entries in the ``other`` group and mask credentials before display.
    """

    items: list[dict[str, Any]] = []
    for line in str(text or "").splitlines():
        parts = line.strip().split(":")
        if len(parts) != 4:
            continue
        address, port, username, password = parts
        try:
            port_number = int(port)
        except ValueError:
            continue
        if not address or not 1 <= port_number <= 65535:
            continue
        items.append(
            {
                "proxy_address": address,
                "port": port_number,
                "username": username,
                "password": password,
                "country_code": "",
                "city_name": "",
                "asn_name": "",
                "valid": True,
                "last_verification": None,
            }
        )
    return items


def _plan_summary(plan: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": plan.get("id"),
        "status": plan.get("status"),
        "bandwidth_limit_gb": plan.get("bandwidth_limit"),
        "proxy_count": plan.get("proxy_count"),
        "proxy_type": plan.get("proxy_type"),
    }


def subscription_summary(subscription: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "plan": subscription.get("plan"),
        "term": subscription.get("term"),
        "will_renew": bool(subscription.get("will_renew")),
        "start_date": subscription.get("start_date"),
        "end_date": subscription.get("end_date"),
    }


def _stats_summary(stats: Mapping[str, Any], plan: Mapping[str, Any]) -> dict[str, Any]:
    try:
        bandwidth_total = int(stats.get("bandwidth_total") or 0)
    except (TypeError, ValueError):
        bandwidth_total = 0
    try:
        requests_total = int(stats.get("requests_total") or 0)
    except (TypeError, ValueError):
        requests_total = 0
    try:
        requests_successful = int(stats.get("requests_successful") or 0)
    except (TypeError, ValueError):
        requests_successful = 0
    try:
        requests_failed = int(stats.get("requests_failed") or 0)
    except (TypeError, ValueError):
        requests_failed = 0
    try:
        limit_gb = float(plan.get("bandwidth_limit") or 0)
    except (TypeError, ValueError):
        limit_gb = 0.0
    limit_bytes = int(limit_gb * 1024**3) if limit_gb > 0 else 0
    used_ratio = (bandwidth_total / limit_bytes) if limit_bytes else None
    return {
        "bandwidth_total": bandwidth_total,
        "bandwidth_limit_bytes": limit_bytes,
        "used_ratio": used_ratio,
        "requests_total": requests_total,
        "requests_successful": requests_successful,
        "requests_failed": requests_failed,
        "last_request_sent_at": stats.get("last_request_sent_at"),
        "bandwidth_warning": bool(used_ratio is not None and used_ratio >= 0.9),
    }


def activity_summary(
    data: Mapping[str, Any],
    *,
    minutes: int,
    failed_only: bool,
    limit: int,
) -> dict[str, Any]:
    """Public, masked per-request activity page.

    Target host/domain is kept for debugging; client IPs, target IPs, auth
    usernames and full proxy addresses are deliberately not returned.
    """

    results = data.get("results") if isinstance(data, Mapping) else None
    raw_items = results if isinstance(results, list) else []
    items: list[dict[str, Any]] = []
    for row in raw_items:
        if not isinstance(row, Mapping):
            continue
        error_reason = str(row.get("error_reason") or "").strip()
        try:
            byte_count = int(row.get("bytes") or 0)
        except (TypeError, ValueError):
            byte_count = 0
        items.append(
            {
                "timestamp": row.get("timestamp") or "",
                "protocol": row.get("protocol") or "",
                "domain": row.get("domain") or "",
                "hostname": row.get("hostname") or "",
                "port": row.get("port"),
                "bytes": byte_count,
                "request_duration": row.get("request_duration"),
                "error_reason": error_reason,
                "success": not error_reason,
                "proxy_address": mask_proxy_address(row.get("proxy_address")),
            }
        )
    items = items[: max(0, min(int(limit), 100))]
    has_more = bool(data.get("next")) if isinstance(data, Mapping) else False
    return {
        "items": items,
        "count": int(data.get("count") or 0) if isinstance(data, Mapping) else 0,
        "has_more": has_more,
        "next_starting_after": items[-1]["timestamp"] if has_more and items else "",
        "minutes": max(1, min(int(minutes), 24 * 90 * 60)),
        "failed_only": bool(failed_only),
        "window_start": str(data.get("window_start") or "") if isinstance(data, Mapping) else "",
        "window_end": str(data.get("window_end") or "") if isinstance(data, Mapping) else "",
    }


def account_status(plan: Mapping[str, Any], _stats: Mapping[str, Any]) -> WebshareStatus:
    status = str(plan.get("status") or "").strip().lower()
    if status and status != "active":
        return "unknown"
    return "active"


def proxy_credentials(
    raw_proxies: Iterable[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Return per-node credentials keyed by proxy id.

    Kept outside the public pool so a pool dict can be serialized without
    leaking usernames or passwords; only the service uses this mapping when a
    user asks to test one node.
    """

    credentials: dict[str, dict[str, Any]] = {}
    for item in raw_proxies:
        if not isinstance(item, Mapping):
            continue
        proxy_id = str(item.get("id") or "").strip()
        if not proxy_id:
            continue
        credentials[proxy_id] = {
            "address": str(item.get("proxy_address") or item.get("address") or "").strip(),
            "port": item.get("port"),
            "username": str(item.get("username") or "").strip(),
            "password": str(item.get("password") or ""),
        }
    return credentials


def usage_summary(
    plan: Mapping[str, Any] | None,
    stats: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """Cheap account usage view without touching the proxy list."""

    plan_data = dict(plan or {})
    stats_data = dict(stats or {})
    return {
        "plan": _plan_summary(plan_data),
        "stats": _stats_summary(stats_data, plan_data),
        "status": account_status(plan_data, stats_data),
    }


def bandwidth_summary(plan: Mapping[str, Any], stats: Mapping[str, Any]) -> dict[str, Any]:
    try:
        used = int(stats["bandwidth_total"])
        if used < 0:
            used = None
    except (KeyError, TypeError, ValueError, OverflowError):
        used = None
    try:
        limit = int(float(plan["bandwidth_limit"]) * 1024**3)
        if limit <= 0:
            limit = None
    except (KeyError, TypeError, ValueError, OverflowError):
        limit = None
    return {
        "used_bytes": used,
        "limit_bytes": limit,
        "remaining_bytes": max(0, limit - used) if limit is not None and used is not None else None,
    }


def build_pool(
    raw_proxies: Iterable[Mapping[str, Any]],
    *,
    subscription: Mapping[str, Any] | None = None,
    plan: Mapping[str, Any] | None = None,
    stats: Mapping[str, Any] | None = None,
    list_status: Mapping[str, Any] | None = None,
    plan_id: str = "",
    source: str = "api",
    fetched_at: Any | None = None,
) -> dict[str, Any]:
    raw_items = [dict(item) for item in raw_proxies if isinstance(item, Mapping)]
    public_items = [webshare_proxy_model(item) for item in raw_items]
    groups = webshare_group_summaries(public_items)
    total = len(public_items)
    valid = sum(1 for item in public_items if item["valid"])
    plan_data = dict(plan or {})
    stats_data = dict(stats or {})
    return {
        "plan_id": plan_id,
        "source": source,
        "fetched_at": isoformat(parse_datetime(fetched_at) or utc_now()),
        "total": total,
        "valid": valid,
        "groups": groups,
        "plan": _plan_summary(plan_data),
        "subscription": subscription_summary(dict(subscription or {})),
        "stats": _stats_summary(stats_data, plan_data),
        "list_status": {
            "state": (list_status or {}).get("state"),
            "is_proxy_used": bool((list_status or {}).get("is_proxy_used")),
        },
        "status": account_status(plan_data, stats_data),
        "proxies": [
            {
                key: value
                for key, value in item.items()
                if key != "raw_address"
            }
            for item in public_items
        ],
    }
