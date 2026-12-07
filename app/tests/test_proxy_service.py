from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, ClassVar

from ecom_crawler.proxy.models import InstanceInfo, ListenerInfo, ProxyError
from ecom_crawler.proxy.service import ProxyMonitor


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
            mihomo_factory=lambda controller, secret, timeout=2.0: FakeMihomo(controller, secret, timeout),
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
            mihomo_factory=lambda controller, secret, timeout=2.0: (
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

    def test_webshare_node_test_requires_cached_credentials(self) -> None:
        self.monitor.update_webshare_settings({"api_key": "webshare-key"})
        self.monitor.webshare_view()
        with self.assertRaises(ProxyError) as raised:
            self.monitor.test_webshare_node("missing")
        self.assertEqual(raised.exception.code, "WEBSHARE_PROXY_NOT_FOUND")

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
