from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, ClassVar, Self
from unittest.mock import patch

import httpx2

from ecom_crawler.proxy.models import InstanceInfo, ListenerInfo, ProxyError
from ecom_crawler.proxy.service import ProxyMonitor, webshare_node_test_request


class FakeMihomo:
    calls: ClassVar[list[tuple[str, Any]]] = []
    totals: ClassVar[list[int]] = [1000, 500]

    def __init__(self, controller: str, secret: str, timeout: float = 2.0) -> None:
        self.controller = controller
        self.secret = secret
        self.timeout = timeout

    def close(self) -> None:
        return None

    def version(self) -> dict[str, Any]:
        self.calls.append(("version", None))
        return {"version": "v1.19.33", "meta": True}

    def configs(self) -> dict[str, Any]:
        self.calls.append(("configs", None))
        return {"mode": "rule", "allow-lan": False, "mixed-port": 17897, "tun": {"enable": False}}

    def proxies(self) -> dict[str, Any]:
        self.calls.append(("proxies", None))
        return {
            "proxies": {
                "G": {"type": "Selector", "now": "a", "all": ["a", "b"]},
                "a": {"type": "HTTP", "history": [{"delay": 10}]},
                "b": {"type": "HTTP", "history": [{"delay": 0}]},
            }
        }

    def providers(self) -> dict[str, Any]:
        self.calls.append(("providers", None))
        return {
            "providers": {
                "P": {
                    "proxies": [{"name": "p1", "history": [{"delay": 5}]}],
                    "updatedAt": "2026-12-07T00:00:00Z",
                    "subscriptionInfo": {"Upload": 1, "Download": 2, "Total": 3, "Expire": 0},
                }
            }
        }

    def connections(self) -> dict[str, Any]:
        self.calls.append(("connections", None))
        return {
            "downloadTotal": self.totals[0],
            "uploadTotal": self.totals[1],
            "connections": [
                {
                    "id": "c1",
                    "download": 30,
                    "upload": 2,
                    "chains": ["G", "a"],
                    "rule": "MATCH",
                    "metadata": {"host": "example.com", "inboundName": "crawler-us"},
                }
            ],
        }

    def select(self, group: str, target: str) -> None:
        self.calls.append(("select", (group, target)))

    def delay(self, name: str, *, url: str, timeout_ms: int) -> int:
        self.calls.append(("delay", (name, url, timeout_ms)))
        return 123

    def group_delay(self, name: str, *, url: str, timeout_ms: int) -> dict[str, Any]:
        self.calls.append(("group_delay", name))
        return {"a": 10}

    def refresh_provider(self, name: str) -> None:
        self.calls.append(("refresh_provider", name))

    def close_connection(self, connection_id: str) -> None:
        self.calls.append(("close_connection", connection_id))

    def close_all_connections(self) -> None:
        self.calls.append(("close_all_connections", None))

    def set_mode(self, mode: str) -> None:
        self.calls.append(("set_mode", mode))


class FakeWebshare:
    def __init__(self, api_key: str, *, outbound_proxy: str = "") -> None:
        self.api_key = api_key
        self.outbound_proxy = outbound_proxy
    def close(self) -> None:
        return None

    def snapshot(self) -> dict[str, Any]:
        return {
            "plan_id": "1",
            "source": "api",
            "fetched_at": "2026-12-07T00:00:00Z",
            "total": 1,
            "valid": 1,
            "groups": [],
            "plan": {"status": "active"},
            "subscription": {},
            "stats": {},
            "list_status": {},
            "status": "active",
            "proxies": [],
        }

    def usage(self, plan_id: str | None = None) -> dict[str, Any]:
        return {
            "plan_id": "1",
            "subscription": {"plan": 1},
            "plan": {"id": 1, "status": "active", "bandwidth_limit": 250.0},
            "stats": {"requests_total": 2, "bandwidth_total": 1024},
        }

    def subscription(self) -> dict[str, Any]:
        return {"plan": 1}

    def plan(self, plan_id: str) -> dict[str, Any]:
        return {"id": plan_id, "status": "active"}

    def stats(self, plan_id: str) -> dict[str, Any]:
        return {"requests_total": 1}

    def activity(
        self,
        plan_id: str | None = None,
        *,
        limit: int = 50,
        starting_after: str = "",
        minutes: int = 30,
        failed_only: bool = False,
        until: str = "",
    ) -> dict[str, Any]:
        return {
            "count": 1,
            "next": "https://proxy.webshare.io/api/v2/proxy/activity/",
            "results": [
                {
                    "timestamp": "2026-12-08T02:01:40Z",
                    "protocol": "http",
                    "domain": "gstatic.com",
                    "port": 443,
                    "bytes": 182,
                    "request_duration": 0.25,
                    "error_reason": "client_connect_forbidden_host",
                    "proxy_address": "82.23.207.246",
                    "client_address": "120.40.158.77",
                    "auth_username": "pool-user",
                }
            ],
        }


class FakeNodeWebshare(FakeWebshare):
    """Webshare double that returns one node and its credentials."""

    def snapshot_with_credentials(
        self,
        plan_id: str | int | None = None,
        *,
        account: dict[str, Any] | None = None,
        nodes_only: bool = False,
    ) -> tuple[dict[str, Any], dict[str, dict[str, Any]]]:
        pool = {
            "plan_id": "1",
            "source": "api",
            "fetched_at": "2026-12-08T00:00:00Z",
            "total": 1,
            "valid": 1,
            "groups": [],
            "plan": {"status": "active"},
            "subscription": {},
            "stats": {},
            "list_status": {},
            "status": "active",
            "proxies": [
                {
                    "id": "1",
                    "address": "192.0.2.1",
                    "port": 80,
                    "country_code": "US",
                    "country": "美国",
                }
            ],
        }
        credentials = {
            "1": {
                "address": "192.0.2.1",
                "port": 80,
                "username": "fixture-user",
                "password": "fixture-password",
            }
        }
        return pool, credentials


class FakeNodeResponse:
    status_code = 200

    def json(self) -> dict[str, Any]:
        return {"ip": "198.51.100.7"}


class FakeNodeClient:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def get(
        self,
        url: str,
        headers: dict[str, str] | None = None,
    ) -> FakeNodeResponse:
        assert url == "https://api.ipify.org?format=json"
        assert headers == {"User-Agent": "ecom-crawler-proxy-monitor"}
        return FakeNodeResponse()


def make_instance() -> InstanceInfo:
    return InstanceInfo(
        id="mh-test",
        label="test",
        controller="http://127.0.0.1:19097",
        secret="controller-secret",
        listeners=[ListenerInfo(name="crawler-us", port=17211, country="US", bound_group="美国-LB")],
    )


class ProxyMonitorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        FakeMihomo.calls = []
        FakeMihomo.totals = [1000, 500]
        self.monitor = ProxyMonitor(
            self.root,
            discovery_fn=lambda _manual: [make_instance()],
            mihomo_factory=lambda controller, secret, timeout=2.0, **_client_options: FakeMihomo(
                controller, secret, timeout
            ),
            webshare_factory=lambda api_key, outbound_proxy="": FakeWebshare(api_key, outbound_proxy=outbound_proxy),
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_list_and_snapshot(self) -> None:
        instances = self.monitor.list_instances()
        self.assertEqual(len(instances), 1)
        self.assertEqual(instances[0]["status"], "online")
        self.assertTrue(instances[0]["secret_set"])
        self.assertNotIn("secret", instances[0])
        snapshot = self.monitor.snapshot("mh-test")
        self.assertEqual(snapshot["config"]["mode"], "rule")
        self.assertEqual(snapshot["groups"][0]["now"], "a")
        self.assertEqual(snapshot["groups"][0]["members"], [])
        self.assertEqual(snapshot["listeners"][0]["active_connections"], 1)
        detail = self.monitor.group("mh-test", "G")
        self.assertEqual(detail["group"]["members"][0]["name"], "a")
        self.assertEqual(snapshot["traffic"]["download_total"], 1000)
        self.assertEqual(snapshot["traffic"]["active_connections"], 1)
        self.assertNotIn("controller-secret", json.dumps(snapshot))

    def test_overview(self) -> None:
        overview = self.monitor.overview()
        self.assertEqual(overview["totals"]["instances"], 1)
        self.assertEqual(overview["totals"]["online"], 1)
        self.assertEqual(overview["totals"]["active_connections"], 1)
        self.assertIsNone(overview["webshare"])

    def test_discovery_shortens_only_the_connection_timeout(self) -> None:
        monitor = ProxyMonitor(self.root, discovery_fn=lambda _manual: [make_instance()])
        with patch.object(
            httpx2.Client, "request", return_value=httpx2.Response(200, json={})
        ) as request:
            self.assertEqual(monitor.list_instances()[0]["status"], "online")
            discovery_timeout = request.call_args.kwargs["timeout"]
            self.assertEqual(discovery_timeout.connect, 0.35)
            self.assertEqual(discovery_timeout.read, 1.5)

            request.reset_mock()
            monitor.snapshot("mh-test")
            self.assertTrue(request.call_args_list)
            for call in request.call_args_list:
                self.assertEqual(call.kwargs["timeout"].connect, 1.5)

    def test_overview_skips_offline_snapshot(self) -> None:
        online = make_instance()
        offline = make_instance()
        offline.id = "mh-offline"
        offline.label = "offline"
        offline.controller = "http://127.0.0.1:19999"

        class OfflineMihomo(FakeMihomo):
            snapshot_calls: ClassVar[list[str]] = []

            def version(self) -> dict[str, Any]:
                raise ProxyError("PROXY_INSTANCE_OFFLINE", "connection refused", 503)

            def configs(self) -> dict[str, Any]:
                OfflineMihomo.snapshot_calls.append("configs")
                return super().configs()

            def connections(self) -> dict[str, Any]:
                OfflineMihomo.snapshot_calls.append("connections")
                return super().connections()

        monitor = ProxyMonitor(
            self.root,
            discovery_fn=lambda _manual: [online, offline],
            mihomo_factory=lambda controller, secret, timeout=2.0, **_client_options: (
                OfflineMihomo(controller, secret, timeout)
                if controller == offline.controller
                else FakeMihomo(controller, secret, timeout)
            ),
            webshare_factory=lambda api_key, outbound_proxy="": FakeWebshare(
                api_key, outbound_proxy=outbound_proxy
            ),
        )
        FakeMihomo.calls = []
        OfflineMihomo.snapshot_calls = []
        overview = monitor.overview()
        self.assertEqual(len(overview["instances"]), 2)
        offline_row = next(
            item for item in overview["instances"] if item["id"] == "mh-offline"
        )
        self.assertEqual(offline_row["status"], "offline")
        self.assertEqual(offline_row["active_connections"], 0)
        self.assertIn("mh-offline", overview["errors"])
        # The offline instance must not reach the snapshot path.
        self.assertEqual(OfflineMihomo.snapshot_calls, [])

    def test_actions_and_audit(self) -> None:
        result = self.monitor.action(
            "mh-test",
            {"action": "select", "group": "G", "target": "a"},
        )
        self.assertTrue(result["ok"])
        result = self.monitor.action("mh-test", {"action": "delay", "target": "a"})
        self.assertEqual(result["result"]["delay"], 123)
        with self.assertRaises(ProxyError) as raised:
            self.monitor.action("mh-test", {"action": "close_all_connections"})
        self.assertEqual(raised.exception.code, "PROXY_CONFIRMATION_REQUIRED")
        self.monitor.action(
            "mh-test",
            {"action": "close_all_connections", "confirmation": True},
        )
        audit = (self.root / "proxy" / "audit.ndjson").read_text(encoding="utf-8")
        self.assertIn('"action": "select"', audit)
        self.assertNotIn("controller-secret", audit)

    def test_webshare_settings_and_view(self) -> None:
        view = self.monitor.webshare_view()
        self.assertFalse(view["configured"])
        self.monitor.update_webshare_settings({"api_key": "webshare-key", "refresh_interval": 60})
        view = self.monitor.webshare_view()
        self.assertTrue(view["configured"])
        self.assertEqual(view["pool"]["total"], 1)
        self.assertEqual(view["settings"]["api_key_masked"], "****-key")
        self.assertNotIn("webshare-key", json.dumps(view))
        test = self.monitor.test_webshare()
        self.assertEqual(test["plan"]["status"], "active")

    def test_webshare_cached_nodes_refresh_only_usage(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        first = self.monitor.webshare_view()
        self.assertEqual(first["pool"]["total"], 1)
        # Age the cache so the read refreshes usage, but keep the node list.
        self.monitor._webshare_at = time.monotonic() - 3600
        before = len(self.monitor._webshare_credentials)
        second = self.monitor.webshare_view()
        self.assertEqual(second["pool"]["total"], 1)
        self.assertEqual(second["pool"]["stats"]["requests_total"], 2)
        self.assertEqual(len(self.monitor._webshare_credentials), before)

    def test_health_interval_update_keeps_cached_pool(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        first = self.monitor.webshare_view()
        self.assertEqual(first["pool"]["total"], 1)
        cached = self.monitor._webshare_pool
        self.monitor.update_webshare_settings({"health_check_interval": 43200})
        self.assertIs(self.monitor._webshare_pool, cached)
        self.assertEqual(self.monitor.settings.webshare().health_check_interval, 43200)

    def test_webshare_activity_is_masked(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        client = FakeWebshare("webshare-key")
        self.monitor._webshare_factory = lambda *args, **kwargs: client
        with patch.object(client, "activity", wraps=client.activity) as activity:
            page = self.monitor.webshare_activity(
                minutes=30,
                failed_only=True,
                limit=10,
                starting_after="2026-12-08T02:01:40Z",
            )
        self.assertEqual(page["items"][0]["proxy_address"], "82.23.*.*")
        self.assertEqual(page["minutes"], 30)
        self.assertFalse(page["items"][0]["success"])
        self.assertTrue(page["failed_only"])
        self.assertNotIn("client_address", json.dumps(page))
        self.assertNotIn("120.40.158.77", json.dumps(page))
        activity.assert_called_once()

    def test_webshare_activity_outbound_override_tokens(self) -> None:
        self.monitor.update_webshare_settings(
            {
                "api_key": "webshare-key",
                "outbound_proxies": [
                    "http://127.0.0.1:7897",
                    "http://127.0.0.1:17400",
                ],
            }
        )
        created: list[str] = []

        def factory(api_key: str, *, outbound_proxy: str = "") -> FakeWebshare:
            created.append(outbound_proxy)
            return FakeWebshare(api_key, outbound_proxy=outbound_proxy)

        self.monitor._webshare_factory = factory
        self.monitor._outbound_probe = lambda candidate: True

        direct = self.monitor.webshare_activity(outbound="direct")
        self.assertEqual(created[-1], "")
        self.assertEqual(direct["outbound_masked"], "")

        by_index = self.monitor.webshare_activity(outbound="1")
        self.assertEqual(created[-1], "http://127.0.0.1:17400")
        self.assertEqual(by_index["outbound_masked"], "http://127.0.0.1:17400")

        auto = self.monitor.webshare_activity(outbound="auto")
        self.assertEqual(created[-1], "http://127.0.0.1:7897")
        self.assertEqual(auto["outbound_masked"], "http://127.0.0.1:7897")

        for bad_token in ("2", "http://127.0.0.1:9999", "-1"):
            with self.assertRaises(ProxyError) as raised:
                self.monitor.webshare_activity(outbound=bad_token)
            self.assertEqual(raised.exception.code, "WEBSHARE_OUTBOUND_INVALID")

    def test_webshare_activity_requires_api_key(self) -> None:
        with self.assertRaises(ProxyError) as raised:
            self.monitor.webshare_activity()
        self.assertEqual(raised.exception.code, "WEBSHARE_NOT_CONFIGURED")

    def test_webshare_bandwidth_uses_cached_plan_and_leaves_nodes_unloaded(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        client = FakeWebshare("webshare-key")
        self.monitor._webshare_factory = lambda *args, **kwargs: client
        with (
            patch.object(client, "usage", wraps=client.usage) as usage,
            patch.object(client, "stats", return_value={"bandwidth_total": 2048}) as stats,
            patch.object(client, "snapshot", wraps=client.snapshot) as snapshot,
        ):
            first = self.monitor.webshare_usage()
            self.assertEqual(first["bandwidth"]["used_bytes"], 1024)
            self.assertEqual(first["bandwidth"]["remaining_bytes"], 250 * 1024**3 - 1024)
            self.assertEqual(first["subscription"]["plan"], 1)
            self.assertEqual(first["requests"]["total"], 2)
            self.assertEqual(self.monitor.webshare_usage(), first)
            stats.assert_not_called()

            renewed = self.monitor.webshare_usage(refresh=True)
            self.assertEqual(renewed["bandwidth"]["used_bytes"], 2048)
            usage.assert_called_once_with()
            stats.assert_called_once_with("1")
            snapshot.assert_not_called()

            stats.side_effect = ProxyError("WEBSHARE_TIMEOUT", "timeout", 504)
            failed = self.monitor.webshare_usage(refresh=True)
            self.assertEqual(failed["bandwidth"], renewed["bandwidth"])
            self.assertEqual(failed["fetched_at"], renewed["fetched_at"])
            self.assertEqual(failed["error"]["code"], "WEBSHARE_TIMEOUT")

    def test_webshare_node_read_reuses_cached_list_even_when_usage_is_expired(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        first = self.monitor.webshare_view(refresh=True, nodes_only=True)
        restarted = ProxyMonitor(self.root)
        with patch.object(restarted, "_webshare_factory") as factory:
            self.assertEqual(restarted.webshare_view(nodes_only=True), first)
            restarted.update_webshare_settings({"api_key": "another-key"})
            self.assertIsNone(restarted.webshare_view(nodes_only=True)["pool"])
            factory.assert_not_called()

    def test_webshare_nodes_can_read_existing_provider_without_a_remote_request(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        provider = self.root / "provider.yaml"
        provider.write_text(
            "proxies:\n- name: ws-us-001\n  server: 192.0.2.1\n  port: 80\n  password: fixture-secret\n",
            encoding="utf-8",
        )
        self.monitor._write_webshare_state({"provider_path": str(provider)})
        with patch.object(self.monitor, "_webshare_factory") as factory:
            view = self.monitor.webshare_view(nodes_only=True)
            self.assertEqual(view["pool"]["source"], "provider")
            self.assertEqual(view["pool"]["proxies"][0]["country"], "US")
            self.assertTrue(view["can_test_nodes"])
            self.assertNotIn("fixture-secret", json.dumps(view))
            self.assertNotIn("192.0.2.1", json.dumps(view))
            factory.assert_not_called()

    def test_webshare_cached_nodes_fetch_credentials_after_restart(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        self.monitor._webshare_factory = lambda *args, **kwargs: FakeNodeWebshare(
            "webshare-key"
        )
        view = self.monitor.webshare_view(refresh=True, nodes_only=True)
        self.assertTrue(view["can_test_nodes"])
        self.assertEqual(view["pool"]["total"], 1)
        cached = json.loads(
            (self.root / "proxy" / "webshare-nodes.json").read_text(encoding="utf-8")
        )
        self.assertNotIn("fixture-password", json.dumps(cached))

        restarted = ProxyMonitor(self.root)
        restarted._webshare_factory = lambda *args, **kwargs: FakeNodeWebshare(
            "webshare-key"
        )
        with patch.object(
            restarted,
            "_probe_webshare_node",
            return_value={
                "proxy_id": "1",
                "ok": True,
                "latency_ms": 12,
                "exit_ip": "198.51.100.1",
                "tested_at": "2026-12-08T00:00:00Z",
                "error": None,
                "request": webshare_node_test_request(200),
            },
        ) as probe:
            result = restarted.test_webshare_node("1")

        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_ip"], "198.51.100.1")
        self.assertTrue(probe.called)
        self.assertEqual(
            restarted._webshare_credentials["1"]["password"],
            "fixture-password",
        )

    def test_webshare_node_test_reports_missing_node(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        self.monitor.webshare_view()
        self.monitor._webshare_credentials = {
            "1": {
                "address": "192.0.2.1",
                "port": 80,
                "username": "fixture-user",
                "password": "fixture-password",
            }
        }
        with self.assertRaises(ProxyError) as raised:
            self.monitor.test_webshare_node("missing")
        self.assertEqual(raised.exception.code, "WEBSHARE_PROXY_NOT_FOUND")

    def test_webshare_node_test_requires_cached_pool(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        with (
            patch.object(self.monitor, "_webshare_factory") as factory,
            self.assertRaises(ProxyError) as raised,
        ):
            self.monitor.test_webshare_node("1")
        self.assertEqual(raised.exception.code, "WEBSHARE_POOL_EMPTY")
        factory.assert_not_called()

    def test_webshare_batch_node_test_keeps_partial_failures(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        self.monitor.webshare_view()
        self.monitor._webshare_credentials = {
            "1": {
                "address": "192.0.2.1",
                "port": 80,
                "username": "fixture-user",
                "password": "fixture-password",
            },
            "2": {
                "address": "192.0.2.2",
                "port": 80,
                "username": "fixture-user",
                "password": "fixture-password",
            },
        }

        def probe(proxy_id: str, _raw: dict[str, Any]) -> dict[str, Any]:
            if proxy_id == "2":
                raise ProxyError("WEBSHARE_PROXY_TIMEOUT", "节点测试超时", 504)
            return {
                "proxy_id": proxy_id,
                "ok": True,
                "latency_ms": 12,
                "exit_ip": "198.51.100.1",
                "tested_at": "2026-12-08T00:00:00Z",
                "error": None,
            }

        with patch.object(self.monitor, "_probe_webshare_node", side_effect=probe):
            batch = self.monitor.test_webshare_nodes(["1", "2", "missing", "1"])

        self.assertEqual(batch["summary"]["requested"], 3)
        self.assertEqual(batch["summary"]["ok"], 1)
        self.assertEqual(batch["summary"]["failed"], 2)
        self.assertEqual(batch["summary"]["concurrency"], 5)
        self.assertEqual(
            [result["proxy_id"] for result in batch["results"]],
            ["1", "2", "missing"],
        )
        self.assertEqual(batch["results"][1]["error"]["code"], "WEBSHARE_PROXY_TIMEOUT")
        self.assertEqual(
            batch["results"][2]["error"]["code"], "WEBSHARE_PROXY_NOT_FOUND"
        )
        self.assertIsNone(batch["results"][1]["request"]["status_code"])
        self.assertEqual(
            batch["results"][2]["request"]["url"],
            "https://api.ipify.org?format=json",
        )
        audit = (self.root / "proxy" / "audit.ndjson").read_text(encoding="utf-8")
        self.assertEqual(audit.count('"action": "webshare_test"'), 3)
        self.assertNotIn("fixture-password", audit)
        self.assertNotIn("192.0.2.1", audit)

    def test_webshare_node_probe_reports_request_details(self) -> None:
        raw = {
            "address": "192.0.2.1",
            "port": 8080,
            "username": "fixture-user",
            "password": "fixture-password",
        }
        with patch(
            "ecom_crawler.proxy.service.httpx2.Client",
            FakeNodeClient,
        ):
            result = self.monitor._probe_webshare_node("1", raw)

        self.assertTrue(result["ok"])
        self.assertEqual(result["exit_ip"], "198.51.100.7")
        self.assertEqual(
            result["request"],
            {
                "method": "GET",
                "url": "https://api.ipify.org?format=json",
                "user_agent": "ecom-crawler-proxy-monitor",
                "timeout_ms": 10000,
                "connect_timeout_ms": 6000,
                "status_code": 200,
            },
        )

    def test_webshare_error_keeps_cached_pool(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        first = self.monitor.webshare_view()
        self.assertIsNotNone(first["pool"])
        self.monitor._webshare_factory = lambda api_key, outbound_proxy="": (_ for _ in ()).throw(
            ProxyError("WEBSHARE_TIMEOUT", "timeout", 504)
        )
        self.monitor._webshare_at = time.monotonic() - 3600
        view = self.monitor.webshare_view()
        self.assertIsNotNone(view["pool"])
        self.assertEqual(view["error"]["code"], "WEBSHARE_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
