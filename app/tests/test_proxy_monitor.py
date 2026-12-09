from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from ecom_crawler.proxy.models import ProxyError
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


class FakeMonitor:
    def __init__(self) -> None:
        self.calls: list[tuple[Any, ...]] = []

    def list_instances(self, *, refresh: bool = False) -> list[dict[str, Any]]:
        self.calls.append(("list_instances", refresh))
        return [{"id": "mh-1", "label": "ch", "status": "online", "secret_set": True}]

    def overview(self) -> dict[str, Any]:
        return {"instances": [], "totals": {"instances": 0}, "webshare": None, "errors": {}}

    def snapshot(self, instance_id: str) -> dict[str, Any]:
        if instance_id == "missing":
            raise ProxyError("PROXY_INSTANCE_NOT_FOUND", "不存在", 404)
        return {
            "instance": {
                "id": instance_id,
                "label": "ch",
                "status": "online",
                "mixed_port": 7897,
            },
            "groups": [
                {"name": "G", "alive_count": 1, "member_count": 2},
                {"name": "DEAD", "alive_count": 0, "member_count": 3},
            ],
            "listeners": [
                {
                    "name": "crawler-es",
                    "port": 17406,
                    "protocol": "mixed",
                    "listen": "127.0.0.1",
                    "country": "ES",
                    "bound_group": "G",
                },
                {
                    "name": "crawler-dead",
                    "port": 17407,
                    "protocol": "mixed",
                    "listen": "127.0.0.1",
                    "country": "DE",
                    "bound_group": "DEAD",
                },
            ],
            "traffic": {},
            "connections": [],
        }

    def group(self, instance_id: str, group_name: str) -> dict[str, Any]:
        return {"instance_id": instance_id, "group": {"name": group_name, "members": []}}

    def connections(self, instance_id: str, *, limit: int = 200) -> dict[str, Any]:
        return {"instance_id": instance_id, "items": [], "active_count": 0, "limit": limit}

    def action(self, instance_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("action", instance_id, payload))
        return {"ok": True, "action": payload["action"], "result": {}}

    def webshare_view(self, *, refresh: bool = False, nodes_only: bool = False) -> dict[str, Any]:
        self.calls.append(("webshare_view", refresh))
        return {"configured": False, "settings": {}, "pool": None, "error": None}

    def webshare_usage(self, *, refresh: bool = False) -> dict[str, Any]:
        self.calls.append(("webshare_usage", refresh))
        return {"mode": "none", "bandwidth": None, "error": None, "fetched_at": ""}

    def webshare_activity(
        self,
        *,
        minutes: int = 30,
        failed_only: bool = False,
        limit: int = 50,
        starting_after: str = "",
        until: str = "",
        outbound: str = "",
    ) -> dict[str, Any]:
        self.calls.append(
            (
                "webshare_activity",
                minutes,
                failed_only,
                limit,
                starting_after,
                until,
                outbound,
            )
        )
        return {
            "mode": "api",
            "items": [],
            "count": 0,
            "has_more": False,
            "next_starting_after": "",
            "minutes": minutes,
            "failed_only": failed_only,
            "fetched_at": "2026-12-08T00:00:00Z",
        }

    def check_webshare_health(self) -> dict[str, Any]:
        self.calls.append(("check_webshare_health",))
        return {
            "group": "WEBSHARE-ALL",
            "checked": 2,
            "alive": 1,
            "failed": 1,
            "duration_ms": 100,
            "checked_at": "2026-12-08T00:00:00Z",
        }

    def test_webshare_node(self, proxy_id: str) -> dict[str, Any]:
        self.calls.append(("test_webshare_node", proxy_id))
        return {"proxy_id": proxy_id, "ok": True, "latency_ms": 42, "exit_ip": ""}

    def test_webshare_nodes(self, proxy_ids: list[str]) -> dict[str, Any]:
        self.calls.append(("test_webshare_nodes", proxy_ids))
        return {
            "summary": {
                "requested": len(proxy_ids),
                "ok": len(proxy_ids),
                "failed": 0,
                "duration_ms": 100,
                "tested_at": "2026-12-08T00:00:00Z",
                "concurrency": 5,
            },
            "results": [
                {
                    "proxy_id": proxy_id,
                    "ok": True,
                    "latency_ms": 42,
                    "exit_ip": "",
                    "tested_at": "2026-12-08T00:00:00Z",
                    "error": None,
                }
                for proxy_id in proxy_ids
            ],
        }

    def webshare_config_view(self) -> dict[str, Any]:
        self.calls.append(("webshare_config_view",))
        return {"applied": False, "backups": [], "target": None}

    def preview_webshare_config(self) -> dict[str, Any]:
        self.calls.append(("preview_webshare_config",))
        return {"summary": {"provider_nodes": 2}, "validation": {"ok": True}}

    def apply_webshare_config(self, *, confirmation: bool = False) -> dict[str, Any]:
        self.calls.append(("apply_webshare_config", confirmation))
        return {"ok": True, "backup": "20261207T000000Z"}

    def rollback_webshare_config(self, *, confirmation: bool = False) -> dict[str, Any]:
        self.calls.append(("rollback_webshare_config", confirmation))
        return {"ok": True, "backup": "20261207T000000Z"}

    def refresh_webshare_provider(self) -> dict[str, Any]:
        self.calls.append(("refresh_webshare_provider",))
        return {"ok": True, "provider_nodes": 2}

    def metacubexd_status(self) -> dict[str, Any]:
        self.calls.append(("metacubexd_status",))
        return {
            "installed": True,
            "version": "1.278.1",
            "directory": "",
            "instances": [{"id": "mh-1", "available": True, "reason": ""}],
        }

    def install_metacubexd(self) -> dict[str, Any]:
        self.calls.append(("install_metacubexd",))
        return {"installed": True, "version": "1.278.1", "installed_now": True}

    def panel_view(self, instance_id: str) -> dict[str, Any]:
        self.calls.append(("panel_view", instance_id))
        if instance_id == "missing":
            raise ProxyError("PROXY_INSTANCE_NOT_FOUND", "不存在", 404)
        return {
            "instance": {"id": instance_id, "label": "ch"},
            "panel_url": "http://127.0.0.1:19097/ui/",
            "available": True,
            "reason": "",
            "external_ui": "C:/data/proxy/metacubexd/1.278.1",
        }

    def settings_view(self) -> dict[str, Any]:
        return {"webshare": {"api_key_masked": "****"}, "instances": []}

    def update_webshare_settings(self, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(("update_webshare_settings", payload))
        return {"webshare": {"api_key_masked": "****"}, "instances": []}

    def test_webshare(self) -> dict[str, Any]:
        return {"plan": {"status": "active"}}

    def manual_instances_view(self) -> list[dict[str, Any]]:
        return [{"label": "ch", "controller": "http://127.0.0.1:19097", "secret_set": True}]

    def update_manual_instances(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        self.calls.append(("update_manual_instances", items))
        return [{"label": item["label"], "controller": item["controller"], "secret_set": bool(item["secret"])} for item in items]


class ProxyRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db = self.root / "tasks.db"
        TaskStore(self.db)
        self.app = create_app(self.db, self.root / "out", self.root / "rules")
        self.monitor = FakeMonitor()
        self.app.state.proxy_monitor = self.monitor
        self.client = TestClient(self.app, headers=CLIENT_HEADERS)

    def tearDown(self) -> None:
        self.client.close()
        self.temporary.cleanup()

    def test_instance_routes(self) -> None:
        response = self.client.get("/api/proxies/instances", params={"refresh": "true"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["instances"][0]["id"], "mh-1")
        self.assertIn(("list_instances", True), self.monitor.calls)
        response = self.client.get("/api/proxies/overview")
        self.assertEqual(response.status_code, 200)
        response = self.client.get("/api/proxies/instances/mh-1")
        self.assertEqual(response.status_code, 200)
        response = self.client.get("/api/proxies/instances/mh-1/connections", params={"limit": 10})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["limit"], 10)
        response = self.client.get("/api/proxies/instances/mh-1/groups/G")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["group"]["name"], "G")

    def test_error_mapping(self) -> None:
        response = self.client.get("/api/proxies/instances/missing")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "PROXY_INSTANCE_NOT_FOUND")

    def test_entries_route_lists_usable_local_ports(self) -> None:
        response = self.client.get("/api/proxies/entries")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(
            [item["url"] for item in body["entries"]],
            ["http://127.0.0.1:7897", "http://127.0.0.1:17406"],
        )
        listener = body["entries"][1]
        self.assertEqual(listener["kind"], "listener")
        self.assertEqual(listener["country"], "ES")
        self.assertEqual(listener["alive"], 1)
        self.assertEqual(listener["total"], 2)

    def test_action(self) -> None:
        response = self.client.post(
            "/api/proxies/instances/mh-1/actions",
            json={"action": "select", "group": "G", "target": "a"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["action"], "select")
        action = next(call for call in self.monitor.calls if call[0] == "action")
        self.assertEqual(action[2]["group"], "G")

    def test_webshare_routes(self) -> None:
        response = self.client.get("/api/proxies/webshare")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["configured"])
        response = self.client.get("/api/proxies/webshare/usage?refresh=true")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["mode"], "none")
        self.assertIn(("webshare_usage", True), self.monitor.calls)
        response = self.client.get("/api/proxies/webshare/settings")
        self.assertEqual(response.status_code, 200)
        response = self.client.put(
            "/api/proxies/webshare/settings",
            json={"api_key": "secret-key", "refresh_interval": 120},
        )
        self.assertEqual(response.status_code, 200)
        update = next(call for call in self.monitor.calls if call[0] == "update_webshare_settings")
        self.assertEqual(update[1]["api_key"], "secret-key")
        response = self.client.post("/api/proxies/webshare/test")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["test"]["plan"]["status"], "active")

    def test_webshare_config_routes(self) -> None:
        response = self.client.get("/api/proxies/webshare/config")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["applied"])
        response = self.client.post("/api/proxies/webshare/groups/preview")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"]["provider_nodes"], 2)
        response = self.client.post(
            "/api/proxies/webshare/groups/apply",
            json={"confirmation": True},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        response = self.client.post(
            "/api/proxies/webshare/groups/rollback",
            json={"confirmation": True},
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post("/api/proxies/webshare/provider/refresh")
        self.assertEqual(response.status_code, 200)
        self.assertIn(("apply_webshare_config", True), self.monitor.calls)
        self.assertIn(("rollback_webshare_config", True), self.monitor.calls)
        self.assertIn(("refresh_webshare_provider",), self.monitor.calls)

    def test_manual_instances(self) -> None:
        response = self.client.get("/api/proxies/manual-instances")
        self.assertEqual(response.status_code, 200)
        response = self.client.put(
            "/api/proxies/manual-instances",
            json={"instances": [{"label": "ch", "controller": "http://127.0.0.1:19097", "secret": "s"}]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["instances"][0]["secret_set"])

    def test_openapi_contains_proxy_paths(self) -> None:
        schema = self.app.openapi()
        self.assertIn("/api/proxies/instances", schema["paths"])
        self.assertIn("/api/proxies/instances/{instance_id}/actions", schema["paths"])
        self.assertIn("/api/proxies/webshare/activity", schema["paths"])
        self.assertIn("/api/proxies/webshare/nodes/test", schema["paths"])
        self.assertIn("/api/proxies/metacubexd/status", schema["paths"])
        self.assertIn("/api/proxies/metacubexd/install", schema["paths"])
        self.assertIn("/api/proxies/instances/{instance_id}/panel", schema["paths"])
        self.assertIn("ProxyActionRequest", schema["components"]["schemas"])

    def test_webshare_activity_route(self) -> None:
        response = self.client.get(
            "/api/proxies/webshare/activity",
            params={
                "minutes": 10,
                "failed_only": True,
                "limit": 5,
                "starting_after": "x",
                "until": "2026-12-08T02:10:00Z",
                "outbound": "direct",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.monitor.calls[-1],
            ("webshare_activity", 10, True, 5, "x", "2026-12-08T02:10:00Z", "direct"),
        )

    def test_webshare_batch_node_test_route(self) -> None:
        response = self.client.post(
            "/api/proxies/webshare/nodes/test",
            json={"proxy_ids": ["1", "2"]},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["summary"]["requested"], 2)
        self.assertEqual(response.json()["results"][0]["proxy_id"], "1")
        self.assertIn(("test_webshare_nodes", ["1", "2"]), self.monitor.calls)

    def test_webshare_batch_node_test_rejects_empty_ids(self) -> None:
        response = self.client.post(
            "/api/proxies/webshare/nodes/test",
            json={"proxy_ids": []},
        )
        self.assertEqual(response.status_code, 422)

    def test_webshare_healthcheck_route(self) -> None:
        response = self.client.post("/api/proxies/webshare/healthcheck")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.monitor.calls[-1], ("check_webshare_health",))

    def test_metacubexd_routes(self) -> None:
        response = self.client.get("/api/proxies/metacubexd/status")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["installed"])
        self.assertIn(("metacubexd_status",), self.monitor.calls)
        response = self.client.post(
            "/api/proxies/metacubexd/install",
            json={"force": True},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["installed_now"])
        self.assertIn(("install_metacubexd",), self.monitor.calls)
        response = self.client.get("/api/proxies/instances/mh-1/panel")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["available"])
        self.assertNotIn("secret", response.text)
        response = self.client.get("/api/proxies/instances/missing/panel")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "PROXY_INSTANCE_NOT_FOUND")

    def test_read_only_blocks_writes(self) -> None:
        read_only_app = create_app(
            self.db,
            self.root / "out-ro",
            self.root / "rules",
            read_only=True,
        )
        read_only_app.state.proxy_monitor = self.monitor
        client = TestClient(read_only_app, headers=CLIENT_HEADERS)
        with client:
            response = client.get("/api/proxies/instances")
            self.assertEqual(response.status_code, 200)
            response = client.post(
                "/api/proxies/instances/mh-1/actions",
                json={"action": "close_all_connections", "confirmation": True},
            )
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "READ_ONLY")
            response = client.put(
                "/api/proxies/webshare/settings",
                json={"api_key": "x"},
            )
            self.assertEqual(response.status_code, 403)
            response = client.post(
                "/api/proxies/webshare/groups/apply",
                json={"confirmation": True},
            )
            self.assertEqual(response.status_code, 403)
            response = client.post(
                "/api/proxies/metacubexd/install",
                json={"force": False},
            )
            self.assertEqual(response.status_code, 403)
        client.close()


if __name__ == "__main__":
    unittest.main()
