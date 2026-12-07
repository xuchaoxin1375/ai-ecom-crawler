from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from ecom_crawler.proxy.mihomo import (
    MihomoClient,
    build_groups,
    config_summary,
    connection_summaries,
    listener_connection_counts,
    provider_summaries,
)
from ecom_crawler.proxy.models import ProxyError


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def log_message(self, *_args: object) -> None:
        return

    def _read(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        if not length:
            return None
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except ValueError:
            return None

    def _respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _record(self, body: Any = None) -> None:
        self.server.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
                "body": body,
            }
        )

    def do_GET(self) -> None:
        self._record()
        if self.server.require_auth and self.headers.get("Authorization") != "Bearer secret":
            self._respond(401, {"message": "unauthorized"})
            return
        routes = {
            "/version": {"version": "v1.19.33", "meta": True},
            "/configs": {
                "mode": "rule",
                "allow-lan": False,
                "mixed-port": 17397,
                "tun": {"enable": False},
            },
            "/proxies": {
                "proxies": {
                    "G": {"type": "Selector", "now": "a", "all": ["a", "b"]},
                    "a": {"type": "HTTP", "history": [{"delay": 10}]},
                    "b": {"type": "HTTP", "history": [{"delay": 0}]},
                }
            },
            "/providers/proxies": {
                "providers": {
                    "P": {
                        "vehicleType": "HTTP",
                        "proxies": [
                            {"name": "p1", "type": "HTTP", "history": [{"delay": 5}]},
                        ],
                        "updatedAt": "2026-12-07T00:00:00Z",
                        "subscriptionInfo": {
                            "Upload": 1,
                            "Download": 2,
                            "Total": 3,
                            "Expire": 0,
                        },
                    }
                }
            },
            "/connections": {
                "downloadTotal": 1000,
                "uploadTotal": 500,
                "connections": [
                    {
                        "id": "c1",
                        "download": 10,
                        "upload": 1,
                        "chains": ["G", "a"],
                        "rule": "MATCH",
                        "rulePayload": "",
                        "start": "2026-12-07T00:00:00Z",
                        "metadata": {
                            "host": "example.com",
                            "network": "tcp",
                            "inboundName": "crawler-us",
                            "inboundPort": 17211,
                        },
                    },
                    {
                        "id": "c2",
                        "download": 30,
                        "upload": 2,
                        "chains": ["G", "b"],
                        "rule": "MATCH",
                        "metadata": {"host": "example.org", "inboundName": "crawler-us"},
                    },
                ],
            },
        }
        if self.path.startswith("/proxies/") and "/delay" in self.path:
            self._respond(200, {"delay": 123})
            return
        if self.path.startswith("/group/") and "/delay" in self.path:
            self._respond(200, {"a": 10, "b": 0})
            return
        payload = routes.get(self.path.split("?")[0])
        if payload is None:
            self._respond(404, {"message": "not found"})
            return
        self._respond(200, payload)

    def do_PUT(self) -> None:
        body = self._read()
        self._record(body)
        if self.path == "/missing":
            self._respond(404, {"message": "not found"})
            return
        self._respond(204, None)

    def do_PATCH(self) -> None:
        body = self._read()
        self._record(body)
        self._respond(204, None)

    def do_DELETE(self) -> None:
        self._record()
        self._respond(204, None)


class _Server(ThreadingHTTPServer):
    requests: list[dict[str, Any]]
    require_auth: bool = False


class MihomoClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = _Server(("127.0.0.1", 0), _Handler)
        self.server.requests = []
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.controller = f"http://127.0.0.1:{self.server.server_port}"
        self.client = MihomoClient(self.controller, "secret")

    def tearDown(self) -> None:
        self.client.close()
        self.server.shutdown()
        self.server.server_close()

    def test_reads_and_auth_header(self) -> None:
        self.assertEqual(self.client.version()["version"], "v1.19.33")
        self.assertEqual(self.client.proxies()["proxies"]["G"]["type"], "Selector")
        self.assertTrue(all(item["authorization"] == "Bearer secret" for item in self.server.requests))

    def test_groups_and_providers_merge_nodes(self) -> None:
        groups, nodes = build_groups(self.client.proxies(), self.client.providers())
        self.assertEqual(len(groups), 1)
        self.assertEqual(groups[0]["name"], "G")
        self.assertIn("p1", nodes)
        providers = provider_summaries(
            self.client.providers()["providers"],
            provider_intervals={"P": 3600},
        )
        self.assertEqual(providers[0]["node_count"], 1)
        self.assertEqual(providers[0]["subscription"]["download"], 2)
        self.assertEqual(providers[0]["freshness"], "stale")

    def test_connections(self) -> None:
        payload = connection_summaries(self.client.connections())
        self.assertEqual(payload["active_count"], 2)
        self.assertEqual(payload["items"][0]["id"], "c2")
        self.assertEqual(listener_connection_counts(payload["items"]), {"crawler-us": 2})

    def test_config_summary(self) -> None:
        summary = config_summary(self.client.configs())
        self.assertEqual(summary["mixed_port"], 17397)
        self.assertFalse(summary["allow_lan"])

    def test_actions(self) -> None:
        self.client.select("G", "a")
        self.client.refresh_provider("P")
        self.client.close_all_connections()
        self.client.set_mode("global")
        self.assertEqual(self.client.delay("a"), 123)
        self.assertEqual(self.client.group_delay("G"), {"a": 10, "b": 0})
        methods = [(item["method"], item["path"]) for item in self.server.requests]
        self.assertIn(("PUT", "/proxies/G"), methods)
        self.assertIn(("PUT", "/providers/proxies/P"), methods)
        self.assertIn(("DELETE", "/connections"), methods)
        self.assertIn(("PATCH", "/configs"), methods)
        bodies = [item["body"] for item in self.server.requests if item["body"] is not None]
        self.assertIn({"name": "a"}, bodies)
        self.assertIn({"mode": "global"}, bodies)

    def test_auth_error_and_target_not_found(self) -> None:
        self.server.require_auth = True
        self.client.close()
        self.client = MihomoClient(self.controller, "wrong")
        with self.assertRaises(ProxyError) as raised:
            self.client.version()
        self.assertEqual(raised.exception.code, "PROXY_CONTROLLER_INVALID")

    def test_unreachable(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaises(ProxyError) as raised:
            self.client.version()
        self.assertEqual(raised.exception.code, "PROXY_CONTROLLER_UNREACHABLE")


if __name__ == "__main__":
    unittest.main()
