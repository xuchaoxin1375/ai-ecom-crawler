from __future__ import annotations

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from typing import ClassVar
from unittest import mock

import httpx2
from fastapi.testclient import TestClient

from ecom_crawler.subscriptions.models import (
    PROVIDER_COMMANDCODE_GOAT,
    PROVIDER_OPENCODE_GO,
    SubscriptionError,
    parse_commandcode_models,
    parse_commandcode_usage,
    parse_opencode_models,
    parse_opencode_usage,
    utc_now,
)
from ecom_crawler.subscriptions.opencode import OpenCodeBridge
from ecom_crawler.subscriptions.opencode_console import (
    apply_console_details,
    parse_console_details,
    summarize_usage_export,
)
from ecom_crawler.subscriptions.probe import probe_model
from ecom_crawler.subscriptions.service import SubscriptionMonitor
from ecom_crawler.subscriptions.settings import SubscriptionStore
from ecom_crawler.web.app import create_app

# 取运行时刻而非固定日期，避免历史保留期（24 小时）和健康结果保留期（7 天）过期。
CAPTURED_AT = utc_now()
CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def opencode_payload() -> dict:
    return {
        "usage": {
            "rolling": {
                "status": "ok",
                "percent": 32,
                "resetsAt": "2026-12-08T18:00:00Z",
            },
            "weekly": {
                "status": "ok",
                "percent": 41,
                "resetsAt": "2026-12-12T00:00:00Z",
            },
            "monthly": {
                "status": "ok",
                "percent": 12,
                "resetsAt": "2027-01-01T00:00:00Z",
            },
        }
    }


def opencode_console_payloads() -> tuple[dict, dict, dict, dict]:
    go_status = {
        "subscriberUserId": "acc_secret",
        "product": "go",
        "termEndsAt": "2026-12-15T09:19:27Z",
        "paymentMethodId": "pm_secret",
        "paymentMethodKind": "alipay",
        "cancelAtPeriodEnd": False,
        "access": {
            "startsAt": "2026-11-15T09:19:27Z",
            "endsAt": "2026-12-15T09:19:27Z",
            "meters": {
                "fiveHour": {
                    "limitMicroCents": "1200000000",
                    "usedMicroCents": "0",
                    "resetsAt": None,
                },
                "week": {
                    "limitMicroCents": "3000000000",
                    "usedMicroCents": "223109196",
                    "resetsAt": "2026-12-14T00:00:00Z",
                },
                "month": {
                    "limitMicroCents": "6000000000",
                    "usedMicroCents": "5661622942",
                    "resetsAt": "2026-12-15T09:19:27Z",
                },
            },
        },
    }
    billing_status = {
        "balanceMicroCents": "140243773",
        "availableMicroCents": "140243773",
    }
    workspace = {
        "plan": "go",
        "hasGoSubscription": True,
        "org": {"id": "wrk_secret", "name": "Default"},
    }
    subscription_models = {
        "models": [
            {"id": "deepseek-v4.1-flash", "name": "DeepSeek", "enabled": True},
            {"id": "claude-haiku-5-5", "name": "Haiku", "enabled": False},
        ]
    }
    return go_status, billing_status, workspace, subscription_models


def opencode_usage_csv() -> str:
    return (
        "day,user_type,user_id,user_name,provider,model,requests,input_tokens,"
        "output_tokens,cache_read_tokens,cache_write_5m_tokens,"
        "cache_write_1h_tokens,cost_micro_cents,cost_usd\r\n"
        "2026-11-15,service_account,svc_1,dev,opencode-go,deepseek-v4.1-flash,"
        "999,9999,999,0,0,0,9900000000,99.00\r\n"
        "2026-11-16,service_account,svc_1,dev,opencode-go,deepseek-v4.1-flash,"
        "100,1000,200,0,0,0,100000000,1.00\r\n"
        "2026-11-17,service_account,svc_1,dev,opencode-go,deepseek-v4.1-flash,"
        "200,2000,400,0,0,0,200000000,2.00\r\n"
        "2026-11-16,service_account,svc_1,dev,opencode,deepseek-v4.1-flash,"
        "50,500,100,0,0,0,50000000,0.50\r\n"
    )


def commandcode_payloads() -> tuple[dict, dict]:
    return (
        {
            "credits": {
                "monthlyCredits": 52.5,
                "monthlyCreditsGranted": 70,
                "purchasedCredits": 5,
                "premiumMonthlyCredits": 0,
                "opensourceMonthlyCredits": 10,
            },
            "windowLimits": {
                "fiveHour": {"cap": 14, "used": 7, "resetAt": 1765200000},
                "weekly": {
                    "cap": 35,
                    "used": 10,
                    "resetAt": "2026-12-15T00:00:00Z",
                },
            },
        },
        {
            "success": True,
            "data": {
                "planId": "individual-goat-v1",
                "status": "active",
                "currentPeriodEnd": "2027-01-01T00:00:00Z",
            },
        },
    )


def opencode_models_payload() -> dict:
    return {
        "object": "list",
        "data": [
            {
                "id": "deepseek-v4.1-flash",
                "name": "DeepSeek V4.1 Flash",
                "description": "Coding model",
                "limit": {"context": 1_000_000, "output": 384_000},
                "capabilities": {"reasoning": {"effort": ["low", "high", "max"]}},
                "go": {"monthly_usage": {"go": 100, "go-plus": 200}},
            }
        ],
    }


def commandcode_models_payload() -> dict:
    return {
        "object": "list",
        "data": [
            {
                "id": "claude-sonnet-5-5",
                "name": "Claude Sonnet 5.5",
                "context_length": 1_000_000,
                "supported_endpoints": ["/messages"],
            }
        ],
    }


def opencode_models_with_api_payload() -> dict:
    return {
        "object": "list",
        "data": [
            {
                "id": "chat-model",
                "name": "Chat Model",
                "type": "chat",
                "recommended_api": "chat-completions",
                "api": {
                    "chat-completions": {
                        "base_url": "https://opencode.ai/inference/go/openai/v1"
                    }
                },
                "limit": {"context": 100_000, "output": 8_000},
                "capabilities": {
                    "reasoning": {"effort": ["low", "high"]}
                },
            },
            {
                "id": "messages-model",
                "name": "Messages Model",
                "type": "chat",
                "recommended_api": "messages",
                "api": {
                    "messages": {
                        "base_url": "https://opencode.ai/inference/go/anthropic/v1"
                    }
                },
            },
            {
                "id": "embedding-model",
                "name": "Embedding Model",
                "type": "embedding",
                "api": {
                    "embeddings": {
                        "base_url": "https://opencode.ai/inference/go/openai/v1"
                    }
                },
            },
            {
                "id": "untrusted-model",
                "name": "Untrusted Model",
                "type": "chat",
                "recommended_api": "chat-completions",
                "api": {
                    "chat-completions": {"base_url": "https://evil.example.com/v1"}
                },
            },
        ],
    }


class ParseTests(unittest.TestCase):
    def test_parse_opencode_usage(self) -> None:
        snapshot = parse_opencode_usage(opencode_payload(), CAPTURED_AT)
        self.assertEqual(snapshot["provider"], PROVIDER_OPENCODE_GO)
        self.assertEqual(
            [item["key"] for item in snapshot["windows"]],
            ["five_hour", "weekly", "monthly"],
        )
        self.assertEqual(snapshot["windows"][0]["used_percent"], 32.0)
        self.assertEqual(snapshot["windows"][1]["resets_at"], "2026-12-12T00:00:00Z")
        self.assertIsNone(snapshot["credits"])

    def test_parse_opencode_usage_rejects_missing_window(self) -> None:
        payload = opencode_payload()
        del payload["usage"]["weekly"]
        with self.assertRaises(SubscriptionError) as raised:
            parse_opencode_usage(payload, CAPTURED_AT)
        self.assertEqual(raised.exception.kind, "invalid_response")

    def test_parse_opencode_console_details(self) -> None:
        go_status, billing, workspace, _ = opencode_console_payloads()
        details = parse_console_details(go_status, billing, workspace)
        self.assertEqual(details["plan"]["label"], "Go")
        self.assertEqual(details["plan"]["renews_at"], "2026-12-15T09:19:27Z")
        self.assertEqual(details["plan"]["payment_method"], "alipay")
        self.assertEqual(details["plan"]["workspace"], "Default")
        self.assertIsNone(details["plan"]["monthly_grant"])
        self.assertEqual(details["period_start"], "2026-11-15T09:19:27Z")
        self.assertEqual(details["period_end"], "2026-12-15T09:19:27Z")
        self.assertEqual(details["wallet"]["available"], 1.4)
        self.assertNotIn("meters", details)
        dumped = json.dumps(details)
        for secret in ("pm_secret", "acc_secret", "wrk_secret"):
            self.assertNotIn(secret, dumped)

    def test_apply_opencode_console_details(self) -> None:
        go_status, billing, workspace, _ = opencode_console_payloads()
        snapshot = parse_opencode_usage(opencode_payload(), CAPTURED_AT)
        details = parse_console_details(go_status, billing, workspace)
        apply_console_details(snapshot, details)
        windows = {item["key"]: item for item in snapshot["windows"]}
        self.assertIsNone(windows["weekly"].get("used"))
        self.assertIsNone(windows["weekly"].get("limit"))
        self.assertEqual(windows["weekly"]["used_percent"], 41.0)
        self.assertEqual(snapshot["plan"]["label"], "Go")
        self.assertEqual(snapshot["billing_period_end"], "2026-12-15T09:19:27Z")
        self.assertEqual(snapshot["wallet"]["balance"], 1.4)

    def test_summarize_opencode_usage_export(self) -> None:
        summary = summarize_usage_export(
            opencode_usage_csv(),
            period_start="2026-11-15T09:19:27Z",
            period_end="2026-12-15T09:19:27Z",
            plan_id="go",
            models={
                "deepseek-v4.1-flash": {
                    "name": "DeepSeek V4.1 Flash",
                    "monthly_usage": {"go": 100.0, "go-plus": 200.0},
                }
            },
            today=date(2026, 12, 9),
        )
        assert summary is not None
        self.assertEqual(summary["range_start"], "2026-11-16")
        self.assertEqual(summary["range_end"], "2026-12-09")
        self.assertEqual(summary["available_start"], "2026-11-15")
        self.assertEqual(summary["available_end"], "2026-11-17")
        self.assertEqual(summary["total_cost_usd"], 3.0)
        self.assertEqual(len(summary["models"]), 1)
        model = summary["models"][0]
        self.assertEqual(model["name"], "DeepSeek V4.1 Flash")
        self.assertEqual(model["requests"], 300)
        self.assertEqual(model["cost_usd"], 3.0)
        self.assertEqual(model["limit_usd"], 100.0)
        self.assertEqual(len(summary["daily"]), 3)
        first_day = summary["daily"][0]
        self.assertEqual(first_day["day"], "2026-11-15")
        self.assertEqual(first_day["requests"], 999)
        self.assertEqual(first_day["cost_usd"], 99.0)
        second_day = summary["daily"][1]
        self.assertEqual(second_day["day"], "2026-11-16")
        self.assertEqual(second_day["model_id"], "deepseek-v4.1-flash")
        self.assertEqual(second_day["name"], "DeepSeek V4.1 Flash")
        self.assertEqual(second_day["limit_usd"], 100.0)
        self.assertEqual(second_day["requests"], 100)

    def test_summarize_opencode_usage_export_merges_daily_rows(self) -> None:
        csv_text = (
            "day,provider,model,requests,input_tokens,output_tokens,"
            "cache_read_tokens,cost_usd\r\n"
            "2026-11-16,opencode-go,deepseek-v4.1-flash,10,100,20,0,1.5\r\n"
            "2026-11-16,opencode-go,deepseek-v4.1-flash,5,50,10,0,0.5\r\n"
            "2026-11-16,opencode,deepseek-v4.1-flash,99,990,99,0,9.9\r\n"
        )
        summary = summarize_usage_export(
            csv_text,
            period_start="2026-11-16T00:00:00Z",
            period_end="2026-11-30T00:00:00Z",
            plan_id="go",
            models={},
            today=date(2026, 12, 9),
        )
        assert summary is not None
        self.assertEqual(len(summary["daily"]), 1)
        daily = summary["daily"][0]
        self.assertEqual(daily["requests"], 15)
        self.assertEqual(daily["cost_usd"], 2.0)
        self.assertEqual(summary["models"][0]["requests"], 15)
        self.assertEqual(summary["total_cost_usd"], 2.0)

    def test_parse_commandcode_usage(self) -> None:
        credits, subscription = commandcode_payloads()
        snapshot = parse_commandcode_usage(credits, subscription, CAPTURED_AT)
        self.assertEqual(snapshot["provider"], PROVIDER_COMMANDCODE_GOAT)
        windows = {item["key"]: item for item in snapshot["windows"]}
        self.assertEqual(windows["five_hour"]["used_percent"], 50.0)
        self.assertEqual(windows["weekly"]["used_percent"], 28.6)
        self.assertEqual(windows["monthly"]["used_percent"], 25.0)
        self.assertEqual(windows["monthly"]["limit"], 70.0)
        self.assertEqual(windows["monthly"]["unit"], "credits")
        self.assertEqual(snapshot["credits"]["monthly_remaining"], 52.5)
        self.assertEqual(snapshot["credits"]["unit"], "credits")
        self.assertEqual(snapshot["plan"]["label"], "GOAT")
        self.assertEqual(snapshot["billing_period_end"], "2027-01-01T00:00:00Z")

    def test_commandcode_uses_plan_credits_when_grant_is_missing(self) -> None:
        credits, subscription = commandcode_payloads()
        del credits["credits"]["monthlyCreditsGranted"]
        snapshot = parse_commandcode_usage(credits, subscription, CAPTURED_AT)
        monthly = next(item for item in snapshot["windows"] if item["key"] == "monthly")
        self.assertEqual(monthly["limit"], 70.0)
        self.assertEqual(monthly["used_percent"], 25.0)
        self.assertEqual(monthly["unit"], "credits")

    def test_commandcode_keeps_credits_out_of_dollar_units(self) -> None:
        credits, subscription = commandcode_payloads()
        del credits["credits"]["monthlyCreditsGranted"]
        credits["credits"]["monthlyCredits"] = 69.99996556
        credits["windowLimits"]["fiveHour"]["used"] = 0.00003444
        credits["windowLimits"]["weekly"]["used"] = 0.00003444
        snapshot = parse_commandcode_usage(credits, subscription, CAPTURED_AT)
        monthly = next(item for item in snapshot["windows"] if item["key"] == "monthly")
        self.assertEqual(monthly["limit"], 70.0)
        self.assertEqual(monthly["used"], 0.0)
        self.assertLess(monthly["used_percent"] or 0, 0.01)
        self.assertEqual(snapshot["credits"]["monthly_granted"], 70.0)

    def test_commandcode_survives_missing_subscription(self) -> None:
        credits, _ = commandcode_payloads()
        del credits["credits"]["monthlyCreditsGranted"]
        snapshot = parse_commandcode_usage(credits, None, CAPTURED_AT)
        monthly = next(item for item in snapshot["windows"] if item["key"] == "monthly")
        self.assertIsNone(monthly["used_percent"])
        self.assertIsNone(monthly["limit"])
        self.assertEqual(monthly["status"], "unknown")
        self.assertIsNone(snapshot["plan"])
        self.assertEqual(snapshot["credits"]["monthly_remaining"], 52.5)

    def test_parse_opencode_models(self) -> None:
        models = parse_opencode_models(opencode_models_payload())
        self.assertEqual(len(models), 1)
        model = models[0]
        self.assertEqual(model["id"], "deepseek-v4.1-flash")
        self.assertEqual(model["name"], "DeepSeek V4.1 Flash")
        self.assertEqual(model["context"], 1_000_000.0)
        self.assertEqual(model["variants"], ["low", "high", "max"])
        self.assertEqual(model["monthly_usage"]["go"], 100.0)

    def test_parse_opencode_models_resolves_test_protocol(self) -> None:
        models = {
            item["id"]: item
            for item in parse_opencode_models(opencode_models_with_api_payload())
        }
        chat = models["chat-model"]
        self.assertTrue(chat["testable"])
        self.assertEqual(chat["test_protocol"], "chat-completions")
        self.assertEqual(chat["supported_endpoints"], ["chat-completions"])
        self.assertEqual(
            chat["_probe"]["base_url"],
            "https://opencode.ai/inference/go/openai/v1",
        )
        messages = models["messages-model"]
        self.assertTrue(messages["testable"])
        self.assertEqual(messages["test_protocol"], "messages")
        embedding = models["embedding-model"]
        self.assertFalse(embedding["testable"])
        self.assertIn("非聊天模型", embedding["test_reason"])
        untrusted = models["untrusted-model"]
        self.assertFalse(untrusted["testable"])
        self.assertIn("受信任", untrusted["test_reason"])

    def test_parse_commandcode_models(self) -> None:
        models = parse_commandcode_models(commandcode_models_payload())
        self.assertEqual(len(models), 1)
        model = models[0]
        self.assertEqual(model["id"], "claude-sonnet-5-5")
        self.assertEqual(model["context"], 1_000_000.0)
        self.assertEqual(model["supported_endpoints"], ["/messages"])
        self.assertTrue(model["testable"])
        self.assertEqual(model["test_protocol"], "messages")

    def test_commandcode_prefers_chat_completions_when_available(self) -> None:
        payload = commandcode_models_payload()
        payload["data"][0]["supported_endpoints"] = [
            "/messages",
            "/chat/completions",
        ]
        model = parse_commandcode_models(payload)[0]
        self.assertEqual(model["test_protocol"], "chat-completions")


class StoreTests(unittest.TestCase):
    def test_account_lifecycle_masks_keys_and_clears_history(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = SubscriptionStore(Path(temporary) / "subscriptions")
            account = store.add_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
            public = store.public_account(account["id"])
            self.assertEqual(public["key_hint"], "••••1234")
            self.assertNotIn("key", public)
            self.assertTrue(public["key_set"])

            snapshot = parse_opencode_usage(opencode_payload(), CAPTURED_AT)
            store.append_history(account["id"], snapshot)
            self.assertEqual(len(store.history(account["id"])), 1)

            updated, key_changed = store.update_account(
                account["id"], label="备用", key="oc_sk_new_5678"
            )
            self.assertTrue(key_changed)
            self.assertEqual(updated["label"], "备用")
            store.clear_history(account["id"])
            self.assertEqual(store.history(account["id"]), [])

            store.delete_account(account["id"])
            with self.assertRaises(SubscriptionError) as raised:
                store.public_account(account["id"])
            self.assertEqual(raised.exception.kind, "not_found")

    def test_health_results_are_kept_per_variant_and_cleared(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = SubscriptionStore(Path(temporary) / "subscriptions")
            account = store.add_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
            result = {
                "status": "ok",
                "code": None,
                "checked_at": CAPTURED_AT,
                "latency_ms": 120,
            }
            store.set_health(account["id"], "demo-model", "", result)
            store.set_health(account["id"], "demo-model", "high", result)
            health = store.health(account["id"])
            self.assertEqual(set(health["demo-model"]), {"default", "high"})
            self.assertEqual(health["demo-model"]["default"]["latency_ms"], 120)

            store.clear_health(account["id"])
            self.assertEqual(store.health(account["id"]), {})

    def test_read_only_store_rejects_writes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            store = SubscriptionStore(Path(temporary) / "subscriptions", read_only=True)
            with self.assertRaises(SubscriptionError) as raised:
                store.add_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
            self.assertEqual(raised.exception.kind, "read_only")


class MonitorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.fetched: list[tuple[str, str]] = []

    def fake_fetch(self, provider: str, key: str) -> dict:
        self.fetched.append((provider, key))
        if provider == PROVIDER_OPENCODE_GO:
            return parse_opencode_usage(opencode_payload(), CAPTURED_AT)
        credits, subscription = commandcode_payloads()
        return parse_commandcode_usage(credits, subscription, CAPTURED_AT)

    def test_create_refresh_replace_and_delete(self) -> None:
        monitor = SubscriptionMonitor(self.temporary.name, fetcher=self.fake_fetch)
        account = monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
        self.assertNotIn("key", account)
        self.assertEqual(len(monitor.history(account["id"])["samples"]), 1)

        monitor.refresh(account["id"])
        self.assertEqual(len(monitor.history(account["id"])["samples"]), 2)

        monitor.store.set_health(
            account["id"],
            "demo-model",
            "default",
            {
                "status": "ok",
                "code": None,
                "checked_at": CAPTURED_AT,
                "latency_ms": 100,
            },
        )
        monitor.update_account(account["id"], key="oc_sk_new_5678")
        samples = monitor.history(account["id"])["samples"]
        self.assertEqual(len(samples), 1)
        self.assertEqual(self.fetched[-1][1], "oc_sk_new_5678")
        self.assertEqual(monitor.store.health(account["id"]), {})

        monitor.delete_account(account["id"])
        self.assertEqual(monitor.overview()["accounts"], [])

    def test_failed_validation_does_not_store_account(self) -> None:
        def failing(provider: str, key: str) -> dict:
            raise SubscriptionError("invalid_key", "rejected", status_code=401)

        monitor = SubscriptionMonitor(self.temporary.name, fetcher=failing)
        with self.assertRaises(SubscriptionError):
            monitor.create_account(PROVIDER_COMMANDCODE_GOAT, "主账号", "bad_key_123")
        self.assertEqual(monitor.overview()["accounts"], [])

    def test_refresh_failure_keeps_last_snapshot(self) -> None:
        monitor = SubscriptionMonitor(self.temporary.name, fetcher=self.fake_fetch)
        account = monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")

        def failing(provider: str, key: str) -> dict:
            raise SubscriptionError("rate_limited", "too many", status_code=429)

        monitor._fetcher = failing
        result = monitor.refresh(account["id"])
        current = result["accounts"][0]
        self.assertIsNotNone(current["snapshot"])
        self.assertEqual(current["error"]["kind"], "rate_limited")

    def test_read_only_monitor_rejects_writes(self) -> None:
        monitor = SubscriptionMonitor(self.temporary.name, read_only=True, fetcher=self.fake_fetch)
        with self.assertRaises(SubscriptionError) as raised:
            monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
        self.assertEqual(raised.exception.kind, "read_only")

    def test_models_returns_catalog_without_changing_usage(self) -> None:
        def fake_models(provider: str, key: str) -> list[dict]:
            self.assertEqual(provider, PROVIDER_OPENCODE_GO)
            return [{"id": "demo-model", "name": "Demo Model"}]

        monitor = SubscriptionMonitor(
            self.temporary.name,
            fetcher=self.fake_fetch,
            model_fetcher=fake_models,
        )
        account = monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
        result = monitor.models(account["id"])
        self.assertEqual(result["provider"], PROVIDER_OPENCODE_GO)
        self.assertEqual(result["models"][0]["id"], "demo-model")
        self.assertEqual(
            monitor.overview()["accounts"][0]["snapshot"]["windows"][0]["used_percent"],
            32.0,
        )

    def test_check_model_keeps_health_and_hides_probe_target(self) -> None:
        def fake_models(provider: str, key: str) -> list[dict]:
            return [
                {
                    "id": "demo-model",
                    "name": "Demo Model",
                    "testable": True,
                    "variants": ["low", "high"],
                    "_probe": {
                        "protocol": "chat-completions",
                        "base_url": "https://opencode.ai/inference/go/openai/v1",
                    },
                }
            ]

        monitor = SubscriptionMonitor(
            self.temporary.name,
            fetcher=self.fake_fetch,
            model_fetcher=fake_models,
        )
        account = monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
        health = {
            "status": "ok",
            "code": None,
            "checked_at": CAPTURED_AT,
            "latency_ms": 210,
        }
        with mock.patch(
            "ecom_crawler.subscriptions.service.probe_model",
            return_value=health,
        ) as probe:
            payload = monitor.check_model(account["id"], "demo-model", "high")
        self.assertEqual(payload["result"]["latency_ms"], 210)
        self.assertEqual(probe.call_args.kwargs["variant"], "high")
        models = monitor.models(account["id"])["models"]
        self.assertEqual(models[0]["health"]["high"]["status"], "ok")
        self.assertNotIn("_probe", models[0])

    def test_check_model_rejects_model_disabled_by_subscription(self) -> None:
        def fake_models(provider: str, key: str) -> list[dict]:
            return [
                {
                    "id": "disabled-model",
                    "name": "Disabled Model",
                    "testable": True,
                    "subscription_enabled": False,
                    "_probe": {
                        "protocol": "chat-completions",
                        "base_url": "https://opencode.ai/inference/go/openai/v1",
                    },
                }
            ]

        monitor = SubscriptionMonitor(
            self.temporary.name,
            fetcher=self.fake_fetch,
            model_fetcher=fake_models,
        )
        account = monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
        with (
            mock.patch("ecom_crawler.subscriptions.service.probe_model") as probe,
            self.assertRaises(SubscriptionError) as raised,
        ):
            monitor.check_model(account["id"], "disabled-model")
        self.assertEqual(raised.exception.kind, "model_disabled")
        probe.assert_not_called()

    def test_check_model_rejects_unsupported_model(self) -> None:
        def fake_models(provider: str, key: str) -> list[dict]:
            return [
                {
                    "id": "embedding-model",
                    "name": "Embedding Model",
                    "testable": False,
                    "test_reason": "非聊天模型",
                }
            ]

        monitor = SubscriptionMonitor(
            self.temporary.name,
            fetcher=self.fake_fetch,
            model_fetcher=fake_models,
        )
        account = monitor.create_account(PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234")
        with self.assertRaises(SubscriptionError) as raised:
            monitor.check_model(account["id"], "embedding-model", "")
        self.assertEqual(raised.exception.kind, "model_unsupported")


class FakeOpenCodeBridge:
    """Small in-memory double for the local OpenCode credential API."""

    INTEGRATION: ClassVar[dict[str, str]] = {
        PROVIDER_OPENCODE_GO: "opencode-go",
        PROVIDER_COMMANDCODE_GOAT: "commandcode",
    }

    def __init__(self, credentials: list[dict] | None = None) -> None:
        self.credentials_list = [dict(item) for item in credentials or []]
        self.activated: list[str] = []
        self.deleted: list[str] = []
        self.available = True
        self.error = "OpenCode 服务未运行"

    def status(
        self, *, refresh: bool = False, include_keys: bool = False
    ) -> dict:
        if not self.available:
            return {
                "available": False,
                "error": self.error,
                "connections": [],
                "checked_at": CAPTURED_AT,
            }
        return {
            "available": True,
            "error": None,
            "connections": [
                (
                    dict(item)
                    if include_keys
                    else {key: value for key, value in item.items() if key != "key"}
                )
                for item in self.credentials_list
            ],
            "checked_at": CAPTURED_AT,
        }

    def credentials(self) -> list[dict]:
        if not self.available:
            raise SubscriptionError("opencode_unavailable", self.error)
        return [dict(item) for item in self.credentials_list]

    def connect_key(self, provider: str, key: str, label: str) -> dict:
        integration = self.INTEGRATION[provider]
        existing = next(
            (
                item
                for item in self.credentials_list
                if item["integration_id"] == integration and item["key"] == key
            ),
            None,
        )
        if existing is not None:
            return dict(existing)
        credential = {
            "provider": provider,
            "integration_id": integration,
            "credential_id": f"cred_{len(self.credentials_list) + 1}",
            "label": label,
            "active": False,
            "key": key,
            "key_hint": f"••••{key[-4:]}",
        }
        self.credentials_list.append(credential)
        return dict(credential)

    def activate(self, credential_id: str) -> None:
        if not any(
            item["credential_id"] == credential_id
            for item in self.credentials_list
        ):
            raise SubscriptionError("opencode_not_found", "credential missing", status_code=404)
        self.activated.append(credential_id)
        for item in self.credentials_list:
            item["active"] = item["credential_id"] == credential_id

    def delete_credential(self, credential_id: str) -> None:
        self.deleted.append(credential_id)
        self.credentials_list = [
            item
            for item in self.credentials_list
            if item["credential_id"] != credential_id
        ]


class OpenCodeLinkTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)

    def monitor(self, bridge: FakeOpenCodeBridge) -> SubscriptionMonitor:
        monitor = SubscriptionMonitor(
            self.temporary.name,
            fetcher=lambda provider, key: parse_opencode_usage(
                opencode_payload(), CAPTURED_AT
            ),
            opencode=bridge,
        )
        return monitor

    def test_status_masks_keys_and_reports_matching_account(self) -> None:
        bridge = FakeOpenCodeBridge(
            [
                {
                    "provider": PROVIDER_OPENCODE_GO,
                    "integration_id": "opencode-go",
                    "credential_id": "cred_1",
                    "label": "OpenCode Go",
                    "active": True,
                    "key": "oc_sk_test_1234",
                    "key_hint": "••••1234",
                }
            ]
        )
        monitor = self.monitor(bridge)
        account = monitor.store.add_account(
            PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234"
        )
        status = monitor.opencode_status()
        self.assertTrue(status["available"])
        connection = status["connections"][0]
        self.assertNotIn("key", connection)
        self.assertEqual(connection["matching_account_id"], account["id"])
        self.assertIsNone(connection["linked_account_id"])
        self.assertFalse(connection["key_matches"])

    def test_import_links_same_key_and_adds_new_credentials(self) -> None:
        bridge = FakeOpenCodeBridge(
            [
                {
                    "provider": PROVIDER_OPENCODE_GO,
                    "integration_id": "opencode-go",
                    "credential_id": "cred_1",
                    "label": "OpenCode Go",
                    "active": True,
                    "key": "oc_sk_test_1234",
                    "key_hint": "••••1234",
                },
                {
                    "provider": PROVIDER_COMMANDCODE_GOAT,
                    "integration_id": "commandcode",
                    "credential_id": "cred_2",
                    "label": "CommandCode",
                    "active": True,
                    "key": "user_test_1234",
                    "key_hint": "••••1234",
                },
            ]
        )
        monitor = self.monitor(bridge)
        existing = monitor.store.add_account(
            PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234"
        )
        result = monitor.import_opencode_accounts()
        self.assertEqual(len(result["linked"]), 1)
        self.assertEqual(result["linked"][0]["id"], existing["id"])
        self.assertEqual(len(result["imported"]), 1)
        linked = monitor.store.get_account(existing["id"])
        self.assertEqual(linked["opencode_credential_id"], "cred_1")
        imported = result["imported"][0]
        self.assertEqual(imported["provider"], PROVIDER_COMMANDCODE_GOAT)
        self.assertEqual(imported["opencode"]["credential_id"], "cred_2")
        self.assertEqual(len(monitor.overview()["accounts"]), 2)

    def test_apply_creates_activates_and_replaces_panel_credential(self) -> None:
        bridge = FakeOpenCodeBridge()
        monitor = self.monitor(bridge)
        account = monitor.store.add_account(
            PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234"
        )
        applied = monitor.apply_opencode(account["id"], activate=True)
        self.assertEqual(applied["opencode"]["credential_id"], "cred_1")
        self.assertEqual(applied["opencode"]["origin"], "panel")
        self.assertEqual(bridge.activated, ["cred_1"])
        self.assertTrue(bridge.credentials_list[0]["active"])

        updated = monitor.update_account(account["id"], key="oc_sk_new_5678")
        self.assertEqual(updated["opencode"]["credential_id"], "cred_1")
        reapplied = monitor.apply_opencode(account["id"], activate=True)
        self.assertEqual(reapplied["opencode"]["credential_id"], "cred_2")
        self.assertIn("cred_1", bridge.deleted)
        self.assertEqual(bridge.activated[-1], "cred_2")

    def test_activate_rejects_missing_or_stale_links(self) -> None:
        bridge = FakeOpenCodeBridge()
        monitor = self.monitor(bridge)
        account = monitor.store.add_account(
            PROVIDER_OPENCODE_GO, "主账号", "oc_sk_test_1234"
        )
        with self.assertRaises(SubscriptionError) as missing:
            monitor.activate_opencode(account["id"])
        self.assertEqual(missing.exception.kind, "opencode_not_linked")

        monitor.store.set_opencode_link(
            account["id"],
            credential_id="cred_missing",
            integration="opencode-go",
            origin="panel",
        )
        with self.assertRaises(SubscriptionError) as stale:
            monitor.activate_opencode(account["id"])
        self.assertEqual(stale.exception.kind, "opencode_not_found")


class OpenCodeBridgeTests(unittest.TestCase):
    def test_credentials_map_supported_integrations_and_mask_keys(self) -> None:
        bridge = OpenCodeBridge(command=["opencode"])
        payload = {
            "data": [
                {
                    "id": "cred_1",
                    "integrationID": "commandcode",
                    "label": "CommandCode",
                    "active": True,
                    "value": {"type": "key", "key": "user_test_1234"},
                },
                {
                    "id": "cred_2",
                    "integrationID": "kilo",
                    "label": "Kilo",
                    "active": True,
                    "value": {"type": "key", "key": "kilo_test_1234"},
                },
            ]
        }
        with mock.patch.object(bridge, "_request", return_value=payload) as request:
            credentials = bridge.credentials()
            public = bridge.public_credentials()
        request.assert_any_call("GET", "/api/credential")
        self.assertEqual(len(credentials), 1)
        self.assertEqual(credentials[0]["provider"], PROVIDER_COMMANDCODE_GOAT)
        self.assertEqual(credentials[0]["key_hint"], "••••1234")
        self.assertNotIn("key", public[0])

    def test_connect_key_finds_the_new_credential(self) -> None:
        bridge = OpenCodeBridge(command=["opencode"])
        before = [
            {
                "provider": PROVIDER_COMMANDCODE_GOAT,
                "integration_id": "commandcode",
                "credential_id": "cred_old",
                "label": "Old",
                "active": True,
                "key": "old_test_1234",
                "key_hint": "••••1234",
            }
        ]
        after = [
            *before,
            {
                "provider": PROVIDER_COMMANDCODE_GOAT,
                "integration_id": "commandcode",
                "credential_id": "cred_new",
                "label": "CC",
                "active": False,
                "key": "user_test_5678",
                "key_hint": "••••5678",
            },
        ]
        with (
            mock.patch.object(bridge, "credentials", side_effect=[before, after]),
            mock.patch.object(bridge, "_request") as request,
        ):
            credential = bridge.connect_key(
                PROVIDER_COMMANDCODE_GOAT, "user_test_5678", "CC"
            )
        self.assertEqual(credential["credential_id"], "cred_new")
        self.assertEqual(
            request.call_args.args[:2],
            ("POST", "/api/integration/commandcode/connect/key"),
        )
        self.assertEqual(request.call_args.args[2]["key"], "user_test_5678")

    def test_status_reports_unavailable_without_exposing_an_exception(self) -> None:
        bridge = OpenCodeBridge(command=["opencode"])
        with mock.patch.object(
            bridge,
            "credentials",
            side_effect=SubscriptionError("opencode_unavailable", "服务未运行"),
        ):
            status = bridge.status(include_keys=True)
        self.assertFalse(status["available"])
        self.assertEqual(status["error"], "服务未运行")
        self.assertEqual(status["connections"], [])


class ProbeTests(unittest.TestCase):
    class _Response:
        def __init__(
            self,
            payload: object,
            *,
            status_code: int = 200,
            headers: dict[str, str] | None = None,
        ) -> None:
            self.payload = payload
            self.status_code = status_code
            self.headers = headers or {}

        def json(self) -> object:
            return self.payload

    class _Client:
        def __init__(self, responses: list[object]) -> None:
            self.responses = list(responses)
            self.calls: list[dict[str, object]] = []

        def __enter__(self) -> ProbeTests._Client:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def post(
            self, url: str, *, headers: dict[str, str], json: dict[str, object]
        ) -> object:
            self.calls.append({"url": url, "headers": headers, "body": json})
            response = self.responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response

    def _model(self, protocol: str = "chat-completions") -> dict:
        base_url = (
            "https://opencode.ai/inference/go/anthropic/v1"
            if protocol == "messages"
            else "https://opencode.ai/inference/go/openai/v1"
        )
        return {
            "id": "demo-model",
            "variants": ["low", "high"],
            "_probe": {
                "protocol": protocol,
                "base_url": base_url,
            },
        }

    def _run(self, responses: list[object], **kwargs: object) -> tuple[dict, _Client]:
        client = self._Client(responses)
        with mock.patch(
            "ecom_crawler.subscriptions.probe.httpx2.Client",
            return_value=client,
        ):
            result = probe_model(
                provider=PROVIDER_OPENCODE_GO,
                key="oc_sk_secret_1234",
                model=self._model(str(kwargs.pop("protocol", "chat-completions"))),
                **kwargs,
            )
        return result, client

    def test_chat_probe_returns_output_usage_and_request_id(self) -> None:
        result, client = self._run(
            [
                self._Response(
                    {
                        "choices": [
                            {
                                "message": {"content": "OK"},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {
                            "prompt_tokens": 8,
                            "completion_tokens": 1,
                            "completion_tokens_details": {"reasoning_tokens": 3},
                        },
                    },
                    headers={"x-request-id": "req-1"},
                )
            ]
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["protocol"], "chat-completions")
        self.assertEqual(result["output_text"], "OK")
        self.assertEqual(result["usage"]["output_tokens"], 1)
        self.assertEqual(result["usage"]["reasoning_tokens"], 3)
        self.assertEqual(result["request_id"], "req-1")
        self.assertEqual(client.calls[0]["url"], "https://opencode.ai/inference/go/openai/v1/chat/completions")
        self.assertEqual(
            client.calls[0]["headers"]["Authorization"],
            "Bearer oc_sk_secret_1234",
        )
        self.assertTrue(client.calls[0]["headers"].get("x-opencode-session"))

    def test_probe_classifies_invalid_key_and_scrubs_message(self) -> None:
        result, _ = self._run(
            [
                self._Response(
                    {
                        "error": {
                            "type": "authentication_error",
                            "code": "invalid_api_key",
                            "message": "bad key oc_sk_secret_1234",
                        }
                    },
                    status_code=401,
                )
            ]
        )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["code"], "INVALID_KEY")
        self.assertEqual(result["provider_error"]["type"], "authentication_error")
        self.assertNotIn("oc_sk_secret_1234", str(result))

    def test_probe_classifies_rate_limit_and_retry_after(self) -> None:
        result, client = self._run(
            [
                self._Response(
                    {"error": {"code": "rate_limit", "message": "slow down"}},
                    status_code=429,
                    headers={"retry-after": "2.5"},
                )
            ]
        )
        self.assertEqual(result["code"], "RATE_LIMITED")
        self.assertEqual(result["retry_after"], 2.5)
        self.assertEqual(len(client.calls), 1)

    def test_chat_probe_retries_alternate_max_tokens_field(self) -> None:
        result, client = self._run(
            [
                self._Response(
                    {"error": {"message": "unsupported max_tokens"}},
                    status_code=400,
                ),
                self._Response(
                    {
                        "choices": [{"message": {"content": "OK"}}],
                        "usage": {"completion_tokens": 1},
                    }
                ),
            ]
        )
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(client.calls), 2)
        self.assertIn("max_tokens", client.calls[0]["body"])
        self.assertIn("max_completion_tokens", client.calls[1]["body"])
        self.assertEqual(len(result["attempts"]), 2)

    def test_probe_falls_back_to_default_variant(self) -> None:
        result, client = self._run(
            [
                self._Response(
                    {"error": {"message": "reasoning_effort unsupported"}},
                    status_code=400,
                ),
                self._Response(
                    {"error": {"message": "reasoning_effort unsupported"}},
                    status_code=400,
                ),
                self._Response(
                    {
                        "choices": [{"message": {"content": "OK"}}],
                        "usage": {"completion_tokens": 1},
                    }
                ),
            ],
            variant="low",
        )
        self.assertEqual(result["status"], "ok")
        self.assertFalse(result["variant_applied"])
        self.assertIn("默认档位", result["variant_note"])
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(client.calls[0]["body"]["reasoning_effort"], "low")
        self.assertNotIn("reasoning_effort", client.calls[2]["body"])

    def test_probe_reports_empty_output(self) -> None:
        result, _ = self._run(
            [
                self._Response(
                    {
                        "choices": [{"message": {"content": ""}}],
                        "usage": {"completion_tokens": 0},
                    }
                )
            ]
        )
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["code"], "NO_OUTPUT")

    def test_probe_reports_timeout(self) -> None:
        result, _ = self._run([httpx2.TimeoutException("slow")])
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["code"], "TIMEOUT")

    def test_messages_probe_maps_variant_to_thinking_budget(self) -> None:
        result, client = self._run(
            [
                self._Response(
                    {
                        "type": "message",
                        "content": [{"type": "text", "text": "OK"}],
                        "stop_reason": "end_turn",
                        "usage": {"input_tokens": 4, "output_tokens": 2},
                    }
                )
            ],
            protocol="messages",
            variant="high",
        )
        self.assertEqual(result["status"], "ok")
        self.assertIsNone(result["provider_error"])
        self.assertEqual(client.calls[0]["url"], "https://opencode.ai/inference/go/anthropic/v1/messages")
        self.assertEqual(client.calls[0]["body"]["thinking"]["type"], "adaptive")
        self.assertEqual(client.calls[0]["body"]["output_config"]["effort"], "high")
        self.assertEqual(client.calls[0]["body"]["max_tokens"], 256)
        self.assertEqual(client.calls[0]["headers"]["anthropic-version"], "2023-06-01")

    def test_messages_probe_falls_back_to_legacy_thinking_budget(self) -> None:
        result, client = self._run(
            [
                self._Response(
                    {
                        "error": {
                            "type": "invalid_request_error",
                            "message": "thinking.type.adaptive unsupported",
                        }
                    },
                    status_code=400,
                ),
                self._Response(
                    {
                        "type": "message",
                        "content": [{"type": "text", "text": "OK"}],
                        "usage": {"input_tokens": 4, "output_tokens": 2},
                    }
                ),
            ],
            protocol="messages",
            variant="high",
        )
        self.assertEqual(result["status"], "ok")
        self.assertTrue(result["variant_applied"])
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(client.calls[0]["body"]["thinking"]["type"], "adaptive")
        self.assertEqual(client.calls[1]["body"]["thinking"]["type"], "enabled")
        self.assertEqual(client.calls[1]["body"]["thinking"]["budget_tokens"], 8192)
        self.assertEqual(client.calls[1]["body"]["max_tokens"], 8704)


class FetcherTests(unittest.TestCase):
    class _Response:
        status_code = 200
        headers: ClassVar[dict[str, str]] = {}

        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    class _Client:
        def __init__(self, payload: dict) -> None:
            self.payload = payload
            self.calls: list[tuple[str, dict[str, str]]] = []

        def __enter__(self) -> FetcherTests._Client:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def get(self, url: str, headers: dict[str, str]) -> FetcherTests._Response:
            self.calls.append((url, headers))
            return FetcherTests._Response(self.payload)

    def test_opencode_fetcher_sends_bearer_key(self) -> None:
        from ecom_crawler.subscriptions.service import fetch_subscription_snapshot

        client = self._Client(opencode_payload())
        with mock.patch("ecom_crawler.subscriptions.service.httpx2.Client", return_value=client):
            snapshot = fetch_subscription_snapshot(PROVIDER_OPENCODE_GO, "oc_sk_test_1234")
        self.assertEqual(snapshot["windows"][0]["used_percent"], 32.0)
        self.assertEqual(client.calls[0][1]["Authorization"], "Bearer oc_sk_test_1234")
        self.assertIn("/inference/go/v1/usage", client.calls[0][0])

    def test_opencode_fetcher_enriches_console_details(self) -> None:
        from ecom_crawler.subscriptions.service import fetch_subscription_snapshot

        go_status, billing, workspace, _ = opencode_console_payloads()

        class TextResponse(FetcherTests._Response):
            def __init__(self, text: str) -> None:
                super().__init__({})
                self.content = text.encode("utf-8")

        class Client(FetcherTests._Client):
            def get(self, url: str, headers: dict[str, str]) -> FetcherTests._Response:
                self.calls.append((url, headers))
                if url.endswith("/inference/go/v1/usage"):
                    return FetcherTests._Response(opencode_payload())
                if url.endswith("/console/api/go/status"):
                    return FetcherTests._Response(go_status)
                if url.endswith("/console/api/billing/status"):
                    return FetcherTests._Response(billing)
                if url.endswith("/console/api/orgs/current"):
                    return FetcherTests._Response(workspace)
                if "/console/api/v2/usage/export" in url:
                    return TextResponse(opencode_usage_csv())
                if url.endswith("/inference/go/v1/models"):
                    return FetcherTests._Response(opencode_models_payload())
                raise AssertionError(f"unexpected URL: {url}")

        client = Client({})
        with mock.patch(
            "ecom_crawler.subscriptions.service.httpx2.Client",
            return_value=client,
        ):
            snapshot = fetch_subscription_snapshot(PROVIDER_OPENCODE_GO, "oc_sk_test_1234")
        windows = {item["key"]: item for item in snapshot["windows"]}
        self.assertIsNone(windows["weekly"].get("used"))
        self.assertIsNone(windows["weekly"].get("limit"))
        self.assertEqual(windows["weekly"]["used_percent"], 41.0)
        self.assertEqual(snapshot["plan"]["label"], "Go")
        self.assertEqual(snapshot["plan"]["workspace"], "Default")
        self.assertEqual(snapshot["wallet"]["available"], 1.4)
        usage = snapshot["usage"]
        self.assertEqual(usage["range_start"], "2026-11-16")
        self.assertEqual(usage["total_cost_usd"], 3.0)
        self.assertEqual(usage["models"][0]["limit_usd"], 100.0)
        self.assertTrue(
            all(
                headers.get("Authorization") == "Bearer oc_sk_test_1234"
                for _, headers in client.calls
            )
        )

    def test_opencode_fetcher_survives_console_failure(self) -> None:
        from ecom_crawler.subscriptions.service import fetch_subscription_snapshot

        class ConsoleErrorResponse(FetcherTests._Response):
            status_code = 403

        class Client(FetcherTests._Client):
            def get(self, url: str, headers: dict[str, str]) -> FetcherTests._Response:
                self.calls.append((url, headers))
                if url.endswith("/inference/go/v1/usage"):
                    return FetcherTests._Response(opencode_payload())
                return ConsoleErrorResponse({})

        client = Client({})
        with mock.patch(
            "ecom_crawler.subscriptions.service.httpx2.Client",
            return_value=client,
        ):
            snapshot = fetch_subscription_snapshot(PROVIDER_OPENCODE_GO, "oc_sk_test_1234")
        self.assertEqual(snapshot["windows"][0]["used_percent"], 32.0)
        self.assertIsNone(snapshot["plan"])
        self.assertIsNone(snapshot.get("wallet"))
        self.assertIsNone(snapshot["windows"][0].get("used"))

    def test_opencode_models_merge_subscription_enabled_state(self) -> None:
        from ecom_crawler.subscriptions.service import fetch_subscription_models

        enabled_payload = opencode_models_payload()
        public_payload = {
            "object": "list",
            "data": [
                enabled_payload["data"][0],
                {
                    "id": "claude-haiku-5-5",
                    "name": "Claude Haiku 5.5",
                    "description": "Light model",
                    "limit": {"context": 200_000, "output": 8_000},
                    "go": {"monthly_usage": {"go": 15}},
                },
            ],
        }
        _, _, _, subscription = opencode_console_payloads()

        class Client(FetcherTests._Client):
            def get(self, url: str, headers: dict[str, str]) -> FetcherTests._Response:
                self.calls.append((url, headers))
                if url.endswith("/console/api/go/subscription/models"):
                    return FetcherTests._Response(subscription)
                if url.endswith("/inference/go/v1/models"):
                    if headers.get("Authorization"):
                        return FetcherTests._Response(enabled_payload)
                    return FetcherTests._Response(public_payload)
                raise AssertionError(f"unexpected URL: {url}")

        client = Client({})
        with mock.patch(
            "ecom_crawler.subscriptions.service.httpx2.Client",
            return_value=client,
        ):
            models = fetch_subscription_models(PROVIDER_OPENCODE_GO, "oc_sk_test_1234")
        by_id = {model["id"]: model for model in models}
        self.assertEqual(len(models), 2)
        self.assertTrue(by_id["deepseek-v4.1-flash"]["subscription_enabled"])
        self.assertFalse(by_id["claude-haiku-5-5"]["subscription_enabled"])
        self.assertEqual(by_id["claude-haiku-5-5"]["monthly_usage"]["go"], 15.0)
        public_call = next(
            call
            for call in client.calls
            if call[0].endswith("/inference/go/v1/models")
            and not call[1].get("Authorization")
        )
        self.assertTrue(public_call)

    def test_opencode_fetcher_maps_401(self) -> None:
        from ecom_crawler.subscriptions.service import fetch_subscription_snapshot

        class Response(self._Response):
            status_code = 401

        class Client(self._Client):
            def get(self, url: str, headers: dict[str, str]) -> Response:
                return Response({})

        with (
            mock.patch(
                "ecom_crawler.subscriptions.service.httpx2.Client",
                return_value=Client({}),
            ),
            self.assertRaises(SubscriptionError) as raised,
        ):
            fetch_subscription_snapshot(PROVIDER_OPENCODE_GO, "bad_key_123")
        self.assertEqual(raised.exception.kind, "invalid_key")


class WebTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.db_path = root / "tasks.db"
        self.app = create_app(self.db_path, root / "out", None)
        self.client = TestClient(self.app, headers=CLIENT_HEADERS)
        self.addCleanup(self.client.close)
        self.fetched: list[tuple[str, str]] = []

    def fake_fetch(self, provider: str, key: str) -> dict:
        self.fetched.append((provider, key))
        if provider == PROVIDER_OPENCODE_GO:
            return parse_opencode_usage(opencode_payload(), CAPTURED_AT)
        credits, subscription = commandcode_payloads()
        return parse_commandcode_usage(credits, subscription, CAPTURED_AT)

    def test_overview_starts_empty_and_lists_providers(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        response = self.client.get("/api/subscriptions")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["accounts"], [])
        self.assertEqual(
            [item["id"] for item in body["providers"]],
            [PROVIDER_OPENCODE_GO, PROVIDER_COMMANDCODE_GOAT],
        )

    def test_create_returns_masked_account_and_history(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        response = self.client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_OPENCODE_GO,
                "label": "主账号",
                "api_key": "oc_sk_test_1234",
            },
        )
        self.assertEqual(response.status_code, 200)
        account = response.json()["account"]
        self.assertEqual(account["key_hint"], "••••1234")
        self.assertNotIn("key", account)
        self.assertNotIn("api_key", account)
        history = self.client.get(f"/api/subscriptions/accounts/{account['id']}/history")
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()["samples"]), 1)

    def test_models_endpoint_returns_catalog(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        self.app.state.subscription_monitor._model_fetcher = lambda provider, key: [
            {"id": "demo-model", "name": "Demo Model"}
        ]
        account = self.client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_OPENCODE_GO,
                "label": "主账号",
                "api_key": "oc_sk_test_1234",
            },
        ).json()["account"]
        response = self.client.get(f"/api/subscriptions/accounts/{account['id']}/models")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["models"][0]["id"], "demo-model")

    def test_check_model_endpoint_returns_and_persists_health(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        self.app.state.subscription_monitor._model_fetcher = lambda provider, key: [
            {
                "id": "demo-model",
                "name": "Demo Model",
                "testable": True,
                "variants": ["low", "high"],
                "_probe": {
                    "protocol": "chat-completions",
                    "base_url": "https://opencode.ai/inference/go/openai/v1",
                },
            }
        ]
        account = self.client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_OPENCODE_GO,
                "label": "主账号",
                "api_key": "oc_sk_test_1234",
            },
        ).json()["account"]
        health = {
            "status": "ok",
            "code": None,
            "checked_at": CAPTURED_AT,
            "latency_ms": 88,
            "output_text": "OK",
        }
        with mock.patch(
            "ecom_crawler.subscriptions.service.probe_model",
            return_value=health,
        ):
            response = self.client.post(
                f"/api/subscriptions/accounts/{account['id']}/models/check",
                json={"model_id": "demo-model", "variant": "high"},
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["result"]["latency_ms"], 88)
        models = self.client.get(
            f"/api/subscriptions/accounts/{account['id']}/models"
        ).json()["models"]
        self.assertEqual(models[0]["health"]["high"]["status"], "ok")
        self.assertNotIn("_probe", models[0])

    def test_check_model_endpoint_rejects_disabled_subscription_model(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        self.app.state.subscription_monitor._model_fetcher = lambda provider, key: [
            {
                "id": "disabled-model",
                "name": "Disabled Model",
                "testable": True,
                "subscription_enabled": False,
                "_probe": {
                    "protocol": "chat-completions",
                    "base_url": "https://opencode.ai/inference/go/openai/v1",
                },
            }
        ]
        account = self.client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_OPENCODE_GO,
                "label": "主账号",
                "api_key": "oc_sk_test_1234",
            },
        ).json()["account"]
        response = self.client.post(
            f"/api/subscriptions/accounts/{account['id']}/models/check",
            json={"model_id": "disabled-model"},
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(response.json()["error"]["code"], "MODEL_DISABLED")

    def test_invalid_key_is_422_and_is_not_stored(self) -> None:
        def failing(provider: str, key: str) -> dict:
            raise SubscriptionError("invalid_key", "rejected", status_code=401)

        self.app.state.subscription_monitor._fetcher = failing
        response = self.client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_OPENCODE_GO,
                "label": "主账号",
                "api_key": "bad_key_123",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["error"]["code"], "INVALID_KEY")
        self.assertEqual(self.client.get("/api/subscriptions").json()["accounts"], [])

    def test_update_label_and_delete(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        created = self.client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_COMMANDCODE_GOAT,
                "label": "GOAT",
                "api_key": "user_test_1234",
            },
        ).json()["account"]
        updated = self.client.patch(
            f"/api/subscriptions/accounts/{created['id']}",
            json={"label": "备用"},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["account"]["label"], "备用")
        deleted = self.client.delete(f"/api/subscriptions/accounts/{created['id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json()["accounts"], [])

    def test_opencode_endpoints_import_apply_activate_and_unlink(self) -> None:
        self.app.state.subscription_monitor._fetcher = self.fake_fetch
        bridge = FakeOpenCodeBridge(
            [
                {
                    "provider": PROVIDER_COMMANDCODE_GOAT,
                    "integration_id": "commandcode",
                    "credential_id": "cred_1",
                    "label": "CommandCode",
                    "active": True,
                    "key": "user_test_1234",
                    "key_hint": "••••1234",
                }
            ]
        )
        self.app.state.subscription_monitor._opencode = bridge

        status = self.client.get("/api/subscriptions/opencode")
        self.assertEqual(status.status_code, 200)
        self.assertTrue(status.json()["available"])
        self.assertNotIn("key", status.json()["connections"][0])

        imported = self.client.post(
            "/api/subscriptions/opencode/import", json={}
        )
        self.assertEqual(imported.status_code, 200, imported.text)
        self.assertEqual(len(imported.json()["imported"]), 1)
        account = imported.json()["imported"][0]
        self.assertEqual(account["opencode"]["credential_id"], "cred_1")

        applied = self.client.post(
            f"/api/subscriptions/accounts/{account['id']}/opencode/apply",
            json={"activate": True},
        )
        self.assertEqual(applied.status_code, 200, applied.text)
        self.assertEqual(applied.json()["account"]["opencode"]["credential_id"], "cred_1")
        self.assertTrue(applied.json()["opencode"]["available"])

        activated = self.client.post(
            f"/api/subscriptions/accounts/{account['id']}/opencode/activate"
        )
        self.assertEqual(activated.status_code, 200, activated.text)
        self.assertIn("cred_1", bridge.activated)

        unlinked = self.client.delete(
            f"/api/subscriptions/accounts/{account['id']}/opencode"
        )
        self.assertEqual(unlinked.status_code, 200, unlinked.text)
        self.assertIsNone(unlinked.json()["account"]["opencode"]["credential_id"])

    def test_read_only_mode_rejects_writes(self) -> None:
        root = Path(self.temporary.name)
        readonly_app = create_app(self.db_path, root / "out", None, read_only=True)
        client = TestClient(readonly_app, headers=CLIENT_HEADERS)
        self.addCleanup(client.close)
        response = client.post(
            "/api/subscriptions/accounts",
            json={
                "provider": PROVIDER_OPENCODE_GO,
                "label": "主账号",
                "api_key": "oc_sk_test_1234",
            },
        )
        self.assertIn(response.status_code, {403, 422})
        self.assertEqual(client.get("/api/subscriptions").status_code, 200)


if __name__ == "__main__":
    unittest.main()
