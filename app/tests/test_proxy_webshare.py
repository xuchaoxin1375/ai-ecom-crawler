from __future__ import annotations

import json
import threading
import unittest
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ecom_crawler.proxy.models import ProxyError
from ecom_crawler.proxy.webshare import (
    WebshareClient,
    activity_summary,
    build_pool,
    parse_download_list,
)


class _Handler(BaseHTTPRequestHandler):
    server: _Server

    def log_message(self, *_args: object) -> None:
        return

    def _respond(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        self.server.requests.append(
            {
                "path": self.path,
                "authorization": self.headers.get("Authorization"),
            }
        )
        parsed = urlsplit(self.path)
        query = parse_qs(parsed.query)
        if self.server.mode == "auth":
            self._respond(401, {"detail": "unauthorized"})
            return
        if self.server.mode == "bandwidth":
            self._respond(402, {"detail": "bandwidthlimit"})
            return
        if self.server.mode == "rate":
            self._respond(429, {"detail": "slow down"})
            return
        if parsed.path == "/api/v2/subscription/":
            self._respond(
                200,
                {
                    "plan": 15087365,
                    "will_renew": True,
                    "start_date": "2026-12-04T03:48:27Z",
                    "end_date": "2027-01-03T03:48:27Z",
                },
            )
            return
        if parsed.path == "/api/v2/subscription/plan/15087365/":
            self._respond(
                200,
                {
                    "id": 15087365,
                    "status": "active",
                    "bandwidth_limit": 250.0,
                    "proxy_count": 2,
                    "proxy_type": "shared",
                },
            )
            return
        if parsed.path == "/api/v2/stats/aggregate/":
            self._respond(
                200,
                {
                    "bandwidth_total": 1024**3,
                    "requests_total": 100,
                    "requests_successful": 98,
                    "requests_failed": 2,
                    "last_request_sent_at": "2026-12-07T07:40:21Z",
                },
            )
            return
        if parsed.path == "/api/v2/proxy/activity/":
            self._respond(
                200,
                {
                    "count": 2,
                    "next": "https://proxy.webshare.io/api/v2/proxy/activity/?starting_after=2026-12-08T02%3A01%3A40Z",
                    "previous": None,
                    "results": [
                        {
                            "timestamp": "2026-12-08T02:01:40.823470Z",
                            "protocol": "http",
                            "domain": "gstatic.com",
                            "hostname": "gstatic.com",
                            "port": 443,
                            "bytes": 182,
                            "request_duration": 0.25,
                            "error_reason": None,
                            "proxy_address": "82.23.207.246",
                            "client_address": "120.40.158.77",
                            "auth_username": "pool-user",
                        },
                        {
                            "timestamp": "2026-12-08T02:01:30.000000Z",
                            "protocol": "http",
                            "domain": "example.com",
                            "hostname": "example.com",
                            "port": 443,
                            "bytes": 64,
                            "request_duration": 0.5,
                            "error_reason": "client_connect_forbidden_host",
                            "proxy_address": "82.23.207.247",
                            "client_address": "120.40.158.77",
                            "auth_username": "pool-user",
                        },
                    ],
                },
            )
            return
        if parsed.path == "/api/v3/proxy/list/status":
            self._respond(200, {"state": "completed", "is_proxy_used": True})
            return
        if parsed.path == "/api/v2/proxy/list/":
            page = int((query.get("page") or ["1"])[0])
            if self.server.paginated and page == 1:
                self._respond(
                    200,
                    {
                        "count": 3,
                        "results": [
                            self._proxy("1", "1.2.3.4", "US", "A"),
                            self._proxy("2", "1.2.3.5", "DE", "B"),
                        ],
                    },
                )
                return
            if self.server.paginated and page == 2:
                self._respond(
                    200,
                    {
                        "count": 3,
                        "results": [self._proxy("3", "1.2.3.6", "CA", "C")],
                    },
                )
                return
            self._respond(
                200,
                {
                    "count": 2,
                    "results": [
                        self._proxy("1", "1.2.3.4", "US", "A"),
                        self._proxy("2", "1.2.3.5", "DE", "B"),
                    ],
                },
            )
            return
        self._respond(404, {"detail": "not found"})

    @staticmethod
    def _proxy(item_id: str, address: str, country: str, city: str) -> dict[str, Any]:
        return {
            "id": item_id,
            "proxy_address": address,
            "port": 8000 + int(item_id),
            "username": "pool-user",
            "password": "pool-secret",
            "country_code": country,
            "city_name": city,
            "asn_name": "AS-Test",
            "asn_number": 64500,
            "valid": True,
            "last_verification": "2026-12-07T07:41:14Z",
        }


class _Server(ThreadingHTTPServer):
    requests: list[dict[str, Any]]
    mode: str = "ok"
    paginated: bool = False


class WebshareClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.server = _Server(("127.0.0.1", 0), _Handler)
        self.server.requests = []
        self.server.mode = "ok"
        self.server.paginated = False
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.client = WebshareClient(
            "test-key",
            base_url=f"http://127.0.0.1:{self.server.server_port}",
            page_size=2,
        )

    def tearDown(self) -> None:
        self.client.close()
        self.server.shutdown()
        self.server.server_close()

    def test_snapshot_and_grouping(self) -> None:
        pool = self.client.snapshot()
        self.assertEqual(pool["plan_id"], "15087365")
        self.assertEqual(pool["total"], 2)
        self.assertEqual(pool["valid"], 2)
        self.assertEqual(pool["stats"]["requests_failed"], 2)
        groups = {item["key"]: item for item in pool["groups"]}
        self.assertEqual(groups["us"]["total"], 1)
        self.assertEqual(groups["eu"]["total"], 1)
        self.assertEqual(groups["de"]["total"], 1)
        self.assertNotIn("pool-secret", json.dumps(pool, ensure_ascii=False))
        self.assertNotIn("pool-user", json.dumps(pool, ensure_ascii=False))
        self.assertTrue(all(item["authorization"] == "Token test-key" for item in self.server.requests))

    def test_pagination(self) -> None:
        self.server.paginated = True
        items = self.client.proxy_list("15087365")
        self.assertEqual(len(items), 3)

    def test_auth_and_bandwidth_errors(self) -> None:
        self.server.mode = "auth"
        with self.assertRaises(ProxyError) as raised:
            self.client.subscription()
        self.assertEqual(raised.exception.code, "WEBSHARE_AUTH_ERROR")
        self.server.mode = "bandwidth"
        with self.assertRaises(ProxyError) as raised:
            self.client.stats("15087365")
        self.assertEqual(raised.exception.code, "WEBSHARE_BANDWIDTH_LIMIT")
        self.server.mode = "rate"
        with self.assertRaises(ProxyError) as raised:
            self.client.stats("15087365")
        self.assertEqual(raised.exception.code, "WEBSHARE_RATE_LIMITED")

    def test_activity_window_and_cursor(self) -> None:
        page = self.client.activity(
            "15087365",
            limit=2,
            starting_after="2026-12-08T02:01:40.823470Z",
            minutes=10,
            failed_only=True,
        )
        self.assertEqual(page["count"], 2)
        request = urlsplit(self.server.requests[-1]["path"])
        query = parse_qs(request.query)
        self.assertEqual(query["page_size"], ["2"])
        self.assertEqual(query["plan_id"], ["15087365"])
        self.assertEqual(query["starting_after"], ["2026-12-08T02:01:40.823470Z"])
        self.assertEqual(query["error_reason"], ["*"])
        start = datetime.fromisoformat(query["timestamp__gte"][0])
        end = datetime.fromisoformat(query["timestamp__lte"][0])
        self.assertAlmostEqual((end - start).total_seconds(), 600, delta=2)

    def test_activity_until_freezes_window(self) -> None:
        page = self.client.activity(
            "15087365",
            limit=2,
            starting_after="2026-12-08T02:01:40.823470Z",
            minutes=10,
            until="2026-12-08T02:10:00Z",
        )
        request = urlsplit(self.server.requests[-1]["path"])
        query = parse_qs(request.query)
        self.assertEqual(query["timestamp__lte"], ["2026-12-08T02:10:00Z"])
        self.assertEqual(query["timestamp__gte"], ["2026-12-08T02:00:00Z"])
        self.assertEqual(page["window_end"], "2026-12-08T02:10:00Z")
        self.assertEqual(page["window_start"], "2026-12-08T02:00:00Z")

    def test_activity_summary_masks_private_fields(self) -> None:
        summary = activity_summary(
            {
                "count": 2,
                "window_start": "2026-12-08T01:31:40Z",
                "window_end": "2026-12-08T02:01:40Z",
                "next": "https://proxy.webshare.io/api/v2/proxy/activity/",
                "results": [
                    {
                        "timestamp": "2026-12-08T02:01:40.823470Z",
                        "protocol": "http",
                        "domain": "gstatic.com",
                        "hostname": "gstatic.com",
                        "port": 443,
                        "bytes": 182,
                        "request_duration": 0.25,
                        "error_reason": None,
                        "proxy_address": "82.23.207.246",
                        "client_address": "120.40.158.77",
                        "auth_username": "pool-user",
                    },
                    {
                        "timestamp": "2026-12-08T02:01:30Z",
                        "protocol": "http",
                        "domain": "example.com",
                        "bytes": 64,
                        "request_duration": 0.5,
                        "error_reason": "client_connect_forbidden_host",
                        "proxy_address": "82.23.207.247",
                    },
                ],
            },
            minutes=30,
            failed_only=False,
            limit=50,
        )
        self.assertEqual(summary["items"][0]["proxy_address"], "82.23.*.*")
        self.assertEqual(summary["minutes"], 30)
        self.assertEqual(summary["items"][1]["error_reason"], "client_connect_forbidden_host")
        self.assertFalse(summary["items"][1]["success"])
        self.assertTrue(summary["has_more"])
        self.assertEqual(
            summary["next_starting_after"], "2026-12-08T02:01:30Z"
        )
        self.assertEqual(summary["window_start"], "2026-12-08T01:31:40Z")
        self.assertEqual(summary["window_end"], "2026-12-08T02:01:40Z")
        dumped = json.dumps(summary, ensure_ascii=False)
        self.assertNotIn("client_address", dumped)
        self.assertNotIn("auth_username", dumped)
        self.assertNotIn("82.23.207.246", dumped)

    def test_parse_download_list(self) -> None:
        items = parse_download_list("1.2.3.4:8000:user:pass\ninvalid\n5.6.7.8:9000:u:p\n")
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["proxy_address"], "1.2.3.4")
        self.assertEqual(items[0]["port"], 8000)
        self.assertEqual(items[0]["country_code"], "")

    def test_build_pool_keeps_public_fields(self) -> None:
        raw = [
            {
                "id": "1",
                "proxy_address": "1.2.3.4",
                "port": 8000,
                "username": "u",
                "password": "p",
                "country_code": "US",
                "city_name": "A",
                "asn_name": "AS",
                "valid": True,
            }
        ]
        pool = build_pool(raw, plan={"status": "active", "bandwidth_limit": 250.0})
        self.assertEqual(pool["total"], 1)
        self.assertNotIn("password", json.dumps(pool))
        self.assertNotIn("username", json.dumps(pool))
        self.assertNotIn("raw_address", json.dumps(pool))


if __name__ == "__main__":
    unittest.main()
