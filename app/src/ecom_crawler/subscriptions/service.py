"""Fetch subscription usage and persist account snapshots."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

import httpx2

from .models import (
    PROVIDER_COMMANDCODE_GOAT,
    PROVIDER_OPENCODE_GO,
    PROVIDERS,
    SubscriptionError,
    parse_commandcode_models,
    parse_commandcode_usage,
    parse_opencode_models,
    parse_opencode_usage,
    public_model,
    utc_now,
)
from .probe import probe_model
from .settings import SubscriptionStore

OPENCODE_USAGE_URL = "https://opencode.ai/inference/go/v1/usage"
OPENCODE_MODELS_URL = "https://opencode.ai/inference/go/v1/models"
COMMANDCODE_CREDITS_URL = "https://api.commandcode.ai/alpha/billing/credits"
COMMANDCODE_SUBSCRIPTIONS_URL = "https://api.commandcode.ai/alpha/billing/subscriptions"
COMMANDCODE_MODELS_URL = "https://api.commandcode.ai/provider/v1/models"
USER_AGENT = "ai-ecom-crawler-subscriptions/0.1"


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    text = value.strip()
    if not text:
        return None
    try:
        seconds = float(text)
    except ValueError:
        try:
            moment = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return None
        if moment.tzinfo is None:
            moment = moment.replace(tzinfo=UTC)
        seconds = (moment - datetime.now(UTC)).total_seconds()
    return max(0.0, min(seconds, 600.0))


def _request_json(client: httpx2.Client, url: str, key: str, purpose: str) -> object:
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {key}",
        "User-Agent": USER_AGENT,
    }
    try:
        response = client.get(url, headers=headers)
    except httpx2.TimeoutException as exc:
        raise SubscriptionError("network_error", f"{purpose}请求超时") from exc
    except httpx2.HTTPError as exc:
        raise SubscriptionError("network_error", f"{purpose}请求失败") from exc
    except OSError as exc:
        raise SubscriptionError("network_error", f"{purpose}请求失败") from exc

    status = response.status_code
    if 200 <= status < 300:
        try:
            return response.json()
        except ValueError as exc:
            raise SubscriptionError(
                "invalid_response", f"{purpose}返回了无效 JSON", status_code=status
            ) from exc
    if status == 401:
        raise SubscriptionError("invalid_key", f"{purpose}拒绝了 API key", status_code=status)
    if status == 403:
        raise SubscriptionError("forbidden", f"{purpose}没有权限读取用量", status_code=status)
    if status == 429:
        raise SubscriptionError(
            "rate_limited",
            f"{purpose}触发了限流",
            status_code=status,
            retry_after=_retry_after(response.headers.get("retry-after")),
        )
    if status >= 500:
        raise SubscriptionError("server_error", f"{purpose}返回 HTTP {status}", status_code=status)
    raise SubscriptionError("http_error", f"{purpose}返回 HTTP {status}", status_code=status)


def fetch_subscription_snapshot(provider: str, key: str) -> dict[str, Any]:
    captured_at = utc_now()
    timeout = httpx2.Timeout(15.0, connect=5.0)
    with httpx2.Client(
        timeout=timeout,
        follow_redirects=False,
    ) as client:
        if provider == PROVIDER_OPENCODE_GO:
            payload = _request_json(client, OPENCODE_USAGE_URL, key, "OpenCode 用量")
            return parse_opencode_usage(payload, captured_at)
        if provider == PROVIDER_COMMANDCODE_GOAT:
            credits = _request_json(client, COMMANDCODE_CREDITS_URL, key, "CommandCode 用量")
            subscription: object | None = None
            try:
                subscription = _request_json(
                    client,
                    COMMANDCODE_SUBSCRIPTIONS_URL,
                    key,
                    "CommandCode 订阅",
                )
            except SubscriptionError:
                # Credits are the primary source. A missing subscription
                # lookup only removes the plan and period-end enrichment.
                subscription = None
            return parse_commandcode_usage(credits, subscription, captured_at)
    raise SubscriptionError("invalid_provider", "未知的订阅供应商")


def fetch_subscription_models(provider: str, key: str) -> list[dict[str, Any]]:
    timeout = httpx2.Timeout(15.0, connect=5.0)
    with httpx2.Client(
        timeout=timeout,
        follow_redirects=False,
    ) as client:
        if provider == PROVIDER_OPENCODE_GO:
            payload = _request_json(client, OPENCODE_MODELS_URL, key, "OpenCode 模型目录")
            return parse_opencode_models(payload)
        if provider == PROVIDER_COMMANDCODE_GOAT:
            payload = _request_json(client, COMMANDCODE_MODELS_URL, key, "CommandCode 模型目录")
            return parse_commandcode_models(payload)
    raise SubscriptionError("invalid_provider", "未知的订阅供应商")


class SubscriptionMonitor:
    """Own subscription accounts and refresh their upstream snapshots."""

    def __init__(
        self,
        data_dir: Path | str,
        *,
        read_only: bool = False,
        fetcher: Callable[[str, str], dict[str, Any]] | None = None,
        model_fetcher: Callable[[str, str], list[dict[str, Any]]] | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.read_only = read_only
        self.store = SubscriptionStore(self.data_dir / "subscriptions", read_only=read_only)
        self._fetcher = fetcher or fetch_subscription_snapshot
        self._model_fetcher = model_fetcher or fetch_subscription_models
        self._lock = threading.RLock()
        self._probe_busy: set[str] = set()

    def overview(self) -> dict[str, Any]:
        return {
            "providers": [dict(item) for item in PROVIDERS],
            "accounts": self.store.public_accounts(),
            "updated_at": utc_now(),
        }

    def create_account(self, provider: str, label: str, key: str) -> dict[str, Any]:
        self._require_writable()
        snapshot = self._fetcher(provider, key)
        with self._lock:
            account = self.store.add_account(provider, label, key)
            self.store.set_result(account["id"], snapshot=snapshot, error=None)
            self.store.append_history(account["id"], snapshot)
            return self.store.public_account(account["id"])

    def update_account(
        self,
        account_id: str,
        *,
        label: str | None = None,
        key: str | None = None,
    ) -> dict[str, Any]:
        self._require_writable()
        account = self.store.get_account(account_id)
        snapshot: dict[str, Any] | None = None
        if key is not None:
            snapshot = self._fetcher(str(account["provider"]), key)
        with self._lock:
            _, key_changed = self.store.update_account(account_id, label=label, key=key)
            if key_changed and snapshot is not None:
                self.store.clear_history(account_id)
                self.store.clear_health(account_id)
                self.store.set_result(account_id, snapshot=snapshot, error=None)
                self.store.append_history(account_id, snapshot)
            return self.store.public_account(account_id)

    def delete_account(self, account_id: str) -> None:
        self._require_writable()
        with self._lock:
            self.store.delete_account(account_id)

    def refresh(self, account_id: str | None = None) -> dict[str, Any]:
        self._require_writable()
        if account_id is not None:
            accounts = [self.store.get_account(account_id)]
        else:
            accounts = self.store.raw_accounts()
        refreshed: list[dict[str, Any]] = []
        for account in accounts:
            self._refresh_one(account)
            refreshed.append(self.store.public_account(account["id"]))
        return {"accounts": refreshed, "refreshed_at": utc_now()}

    def history(self, account_id: str, *, hours: int = 24) -> dict[str, Any]:
        samples = self.store.history(account_id, hours=hours)
        return {
            "account_id": account_id,
            "hours": max(1, int(hours)),
            "samples": samples,
        }

    def models(self, account_id: str) -> dict[str, Any]:
        account = self.store.get_account(account_id)
        entries = self._model_fetcher(str(account["provider"]), str(account["key"]))
        health = self.store.health(account_id)
        models: list[dict[str, Any]] = []
        for entry in entries:
            public = public_model(dict(entry))
            public["health"] = health.get(str(public.get("id") or ""), {})
            models.append(public)
        return {
            "account_id": account_id,
            "provider": account["provider"],
            "models": models,
            "fetched_at": utc_now(),
        }

    def check_model(
        self,
        account_id: str,
        model_id: str,
        variant: str = "",
    ) -> dict[str, Any]:
        """Probe one catalog model with the account's stored key.

        Only one probe runs per account at a time. The catalog is fetched here
        so a stale browser row cannot point the probe at a model that has
        disappeared from the provider's list.
        """
        self._require_writable()
        account = self.store.get_account(account_id)
        with self._lock:
            if account_id in self._probe_busy:
                raise SubscriptionError("probe_busy", "已有模型测试正在运行")
            self._probe_busy.add(account_id)
        try:
            catalog_started = time.monotonic()
            entries = self._model_fetcher(
                str(account["provider"]), str(account["key"])
            )
            catalog_ms = max(0, round((time.monotonic() - catalog_started) * 1000))
            model = next(
                (
                    entry
                    for entry in entries
                    if str(entry.get("id") or "") == model_id
                ),
                None,
            )
            if model is None:
                raise SubscriptionError("not_found", "模型不在当前供应商目录中", status_code=404)
            if not model.get("testable"):
                reason = str(model.get("test_reason") or "该模型暂不支持测试")
                raise SubscriptionError("model_unsupported", reason)
            variants = [
                str(item) for item in model.get("variants") or [] if isinstance(item, str)
            ]
            selected_variant = str(variant or "").strip()
            if selected_variant and selected_variant not in variants:
                raise SubscriptionError("invalid_variant", "所选思考档位不在该模型的可选范围内")
            result = probe_model(
                provider=str(account["provider"]),
                key=str(account["key"]),
                model=model,
                variant=selected_variant,
            )
            result["catalog_ms"] = catalog_ms
            self.store.set_health(account_id, model_id, selected_variant, result)
            return {
                "account_id": account_id,
                "provider": account["provider"],
                "model_id": model_id,
                "variant": selected_variant,
                "result": result,
            }
        finally:
            with self._lock:
                self._probe_busy.discard(account_id)

    def _refresh_one(self, account: dict[str, Any]) -> None:
        account_id = str(account["id"])
        try:
            snapshot = self._fetcher(str(account["provider"]), str(account["key"]))
        except SubscriptionError as exc:
            with self._lock:
                self.store.set_result(account_id, error=exc.to_dict())
            return
        except Exception as exc:  # noqa: BLE001 - one provider must not kill refresh all
            with self._lock:
                self.store.set_result(
                    account_id,
                    error=SubscriptionError(
                        "unexpected_error", f"刷新失败：{type(exc).__name__}"
                    ).to_dict(),
                )
            return
        with self._lock:
            self.store.set_result(account_id, snapshot=snapshot, error=None)
            self.store.append_history(account_id, snapshot)

    def _require_writable(self) -> None:
        if self.read_only:
            raise SubscriptionError("read_only", "只读模式不能修改订阅账号")
