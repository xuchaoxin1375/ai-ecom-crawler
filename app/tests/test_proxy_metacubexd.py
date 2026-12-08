from __future__ import annotations

import asyncio
import gzip
import hashlib
import io
import json
import tarfile
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock
from urllib.parse import parse_qs, urlsplit

from starlette.requests import Request

from ecom_crawler.proxy.metacubexd import (
    LICENSE_FILENAME,
    METADATA_FILENAME,
    VERSION,
    MetacubexdManager,
    panel_url,
    read_external_ui,
)
from ecom_crawler.proxy.models import InstanceInfo, ProxyError
from ecom_crawler.proxy.panel import (
    controller_http_url,
    controller_ws_url,
    panel_asset_path,
    panel_config_js,
    proxy_http,
    raw_suffix,
)
from ecom_crawler.proxy.service import ProxyMonitor
from ecom_crawler.proxy.webshare_config import build_generated_config


def make_tarball(files: dict[str, bytes]) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as archive:
        for name, content in files.items():
            info = tarfile.TarInfo(name)
            info.mtime = 0
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as archive:
        archive.write(raw.getvalue())
    return buffer.getvalue()


def panel_tarball() -> bytes:
    return make_tarball(
        {
            "index.html": b"<!doctype html><html><body>__NUXT__</body></html>",
            "_nuxt/app.js": b"console.log('panel')",
        }
    )


class FakeMihomo:
    def __init__(self, *_args: Any, **_kwargs: Any) -> None:
        pass

    def version(self) -> dict[str, Any]:
        return {"version": "v1.19.33", "meta": True}

    def close(self) -> None:
        pass


class PanelHandler(BaseHTTPRequestHandler):
    seen: ClassVar[list[tuple[str, str]]] = []

    def _json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        PanelHandler.seen.append(("GET", self.path))
        if self.headers.get("Authorization") != "Bearer top-secret":
            self._json(401, {"message": "unauthorized"})
            return
        if self.path == "/ui/":
            body = b"<!doctype html><html><body>__NUXT__</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path.split("?", 1)[0] == "/version":
            self._json(200, {"version": "v1.19.33", "meta": True})
            return
        self._json(404, {"message": "not found"})

    def do_PUT(self) -> None:
        PanelHandler.seen.append(("PUT", self.path))
        if self.headers.get("Authorization") != "Bearer top-secret":
            self._json(401, {"message": "unauthorized"})
            return
        self._json(204, {})

    def log_message(self, *_args: Any) -> None:
        pass


class MetacubexdManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def manager(self, payload: bytes | None = None) -> MetacubexdManager:
        return MetacubexdManager(
            self.root,
            downloader=lambda _url: payload if payload is not None else panel_tarball(),
        )

    def test_install_writes_assets_license_and_metadata(self) -> None:
        manager = self.manager()
        payload = panel_tarball()
        digest = hashlib.sha256(payload).hexdigest()
        with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
            result = manager.install()
        self.assertTrue(result["installed_now"])
        self.assertEqual(result["version"], VERSION)
        self.assertEqual(result["sha256"], digest)
        install_dir = self.root / "metacubexd" / VERSION
        self.assertTrue((install_dir / "index.html").is_file())
        self.assertTrue((install_dir / LICENSE_FILENAME).is_file())
        metadata = json.loads(
            (install_dir / METADATA_FILENAME).read_text(encoding="utf-8")
        )
        self.assertEqual(metadata["version"], VERSION)
        self.assertEqual(metadata["sha256"], digest)
        self.assertEqual(metadata["file_count"], 2)
        self.assertTrue(result["license_present"])

    def test_install_is_idempotent(self) -> None:
        calls: list[str] = []

        def downloader(url: str) -> bytes:
            calls.append(url)
            return panel_tarball()

        manager = MetacubexdManager(self.root, downloader=downloader)
        digest = hashlib.sha256(panel_tarball()).hexdigest()
        with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
            manager.install()
            second = manager.install()
        self.assertTrue(second["already_installed"])
        self.assertEqual(len(calls), 1)

    def test_checksum_mismatch_is_rejected(self) -> None:
        manager = self.manager(b"not the pinned tarball")
        with self.assertRaises(ProxyError) as caught:
            manager.install()
        self.assertEqual(caught.exception.code, "METACUBEXD_DOWNLOAD_FAILED")
        self.assertFalse((self.root / "metacubexd" / VERSION).exists())

    def test_path_traversal_is_rejected(self) -> None:
        payload = make_tarball(
            {
                "index.html": b"<html></html>",
                "../evil.txt": b"bad",
            }
        )
        # The tarball contains a deliberate traversal entry; patch the expected
        # hash so extraction, not the checksum, is the failing step.
        manager = self.manager(payload)
        with mock.patch(
            "ecom_crawler.proxy.metacubexd.SHA256",
            hashlib.sha256(payload).hexdigest(),
        ), self.assertRaises(ProxyError) as caught:
            manager.install()
        self.assertEqual(caught.exception.code, "METACUBEXD_INSTALL_FAILED")
        self.assertFalse((self.root / "evil.txt").exists())

    def test_force_reinstall_replaces_existing(self) -> None:
        manager = self.manager()
        digest = hashlib.sha256(panel_tarball()).hexdigest()
        with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
            manager.install()
            marker = self.root / "metacubexd" / VERSION / "stale.txt"
            marker.write_text("old", encoding="utf-8")
            result = manager.install(force=True)
        self.assertFalse(result["already_installed"])
        self.assertFalse(marker.exists())


class HelpersTests(unittest.TestCase):
    def test_panel_url_normalizes_controller(self) -> None:
        self.assertEqual(
            panel_url("127.0.0.1:19397"),
            "http://127.0.0.1:19397/ui/",
        )
        self.assertEqual(
            panel_url("http://127.0.0.1:19397/"),
            "http://127.0.0.1:19397/ui/",
        )

    def test_read_external_ui(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            path = Path(raw) / "config.yaml"
            path.write_text(
                "external-ui: C:/data/metacubexd/1.278.1\n",
                encoding="utf-8",
            )
            self.assertEqual(
                read_external_ui(path), "C:/data/metacubexd/1.278.1"
            )
            self.assertEqual(read_external_ui(Path(raw) / "missing.yaml"), "")


class ServicePanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), PanelHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.controller = f"127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.proxy_dir = self.root / "proxy"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def monitor(self, instance: InstanceInfo) -> ProxyMonitor:
        return ProxyMonitor(
            self.root,
            discovery_fn=lambda _manual: [instance],
            mihomo_factory=FakeMihomo,
            metacubexd=MetacubexdManager(
                self.proxy_dir,
                downloader=lambda _url: panel_tarball(),
            ),
        )

    def test_panel_view_uses_app_hosted_panel_and_hides_secret(self) -> None:
        config = self.root / "config.yaml"
        config.write_text(
            "external-ui: C:/data/metacubexd/1.278.1\n", encoding="utf-8"
        )
        instance = InstanceInfo(
            id="mh-1",
            label="mihomo/ch",
            controller=self.controller,
            config_path=str(config),
            secret="top-secret",
        )
        monitor = self.monitor(instance)
        digest = hashlib.sha256(panel_tarball()).hexdigest()
        with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
            monitor.install_metacubexd()
        view = monitor.panel_view("mh-1")
        self.assertTrue(view["available"])
        self.assertEqual(
            view["panel_url"], "/api/proxies/instances/mh-1/panel/ui/"
        )
        self.assertEqual(
            view["external_ui"], "C:/data/metacubexd/1.278.1"
        )
        self.assertNotIn("top-secret", json.dumps(view, ensure_ascii=False))
        self.assertNotIn("top-secret", json.dumps(monitor.metacubexd_status()))
        self.assertTrue(monitor.metacubexd_status()["instances"][0]["available"])

    def test_status_reports_instances(self) -> None:
        instance = InstanceInfo(
            id="mh-1",
            label="mihomo/ch",
            controller=self.controller,
        )
        monitor = self.monitor(instance)
        status = monitor.metacubexd_status()
        self.assertFalse(status["installed"])
        self.assertEqual(status["instances"][0]["id"], "mh-1")
        self.assertEqual(
            status["instances"][0]["reason"], "METACUBEXD_NOT_INSTALLED"
        )

    def test_install_writes_audit_without_secret(self) -> None:
        instance = InstanceInfo(
            id="mh-1",
            label="mihomo/ch",
            controller=self.controller,
            secret="top-secret",
        )
        monitor = self.monitor(instance)
        digest = hashlib.sha256(panel_tarball()).hexdigest()
        with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
            result = monitor.install_metacubexd()
        self.assertTrue(result["installed"])
        audit = (self.proxy_dir / "audit.ndjson").read_text(encoding="utf-8")
        self.assertIn("metacubexd_install", audit)
        self.assertNotIn("top-secret", audit)


class PanelProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), PanelHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.controller = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def setUp(self) -> None:
        PanelHandler.seen.clear()

    def request(self, path: str, query: str = "") -> Request:
        raw_path = (
            f"/api/proxies/instances/mh-1/controller/{path}".encode("ascii")
        )
        scope = {
            "type": "http",
            "http_version": "1.1",
            "method": "GET",
            "path": raw_path.decode("ascii"),
            "raw_path": raw_path,
            "query_string": query.encode("ascii"),
            "headers": [
                (b"host", b"127.0.0.1:8765"),
                (b"accept", b"application/json"),
            ],
            "scheme": "http",
            "server": ("127.0.0.1", 8765),
            "client": ("127.0.0.1", 12345),
        }
        return Request(scope)

    def test_config_js_preselects_proxy_without_secret(self) -> None:
        script = panel_config_js("mh-1")
        self.assertIn("/api/proxies/instances/mh-1/controller/", script)
        self.assertIn("selectedEndpoint", script)
        self.assertIn("endpointList", script)
        self.assertIn("window.location.origin", script)
        self.assertNotIn("top-secret", script)

    def test_asset_path_rejects_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            (root / "index.html").write_text("<html></html>", encoding="utf-8")
            self.assertEqual(
                panel_asset_path(root, "index.html"),
                (root / "index.html").resolve(),
            )
            self.assertIsNone(panel_asset_path(root, "../evil.txt"))
            self.assertIsNone(panel_asset_path(root, "/etc/passwd"))
            self.assertIsNone(panel_asset_path(root, "missing.js"))

    def test_raw_suffix_keeps_encoded_slash(self) -> None:
        self.assertEqual(
            raw_suffix(
                b"/api/proxies/instances/mh-1/controller/proxies/A%2FB",
                "mh-1",
            ),
            "proxies/A%2FB",
        )

    def test_controller_urls_strip_incoming_token(self) -> None:
        http_url = controller_http_url(
            "http://127.0.0.1:9090", "version", "token=leak&x=1"
        )
        self.assertEqual(http_url, "http://127.0.0.1:9090/version?x=1")
        ws_url = controller_ws_url(
            "http://127.0.0.1:9090",
            "connections",
            "token=leak&x=1",
            "top-secret",
        )
        parsed = urlsplit(ws_url)
        self.assertEqual(parsed.scheme, "ws")
        self.assertEqual(parsed.path, "/connections")
        query = parse_qs(parsed.query)
        self.assertEqual(query["x"], ["1"])
        self.assertEqual(query["token"], ["top-secret"])
        self.assertNotIn("leak", ws_url)

    def test_http_proxy_injects_secret_and_strips_token(self) -> None:
        response = asyncio.run(
            proxy_http(
                self.request("version", "token=leak&x=1"),
                self.controller,
                "top-secret",
                "version",
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(
            json.loads(response.body), {"version": "v1.19.33", "meta": True}
        )
        self.assertEqual(PanelHandler.seen[-1], ("GET", "/version?x=1"))

    def test_http_proxy_without_secret_reaches_controller_unauthorized(self) -> None:
        response = asyncio.run(
            proxy_http(
                self.request("version"),
                self.controller,
                "",
                "version",
            )
        )
        self.assertEqual(response.status_code, 401)


class WebshareConfigExternalUiTests(unittest.TestCase):
    def test_install_links_ui_into_instance_home(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            home.mkdir()
            manager = MetacubexdManager(
                Path(raw) / "proxy",
                downloader=lambda _url: panel_tarball(),
            )
            digest = hashlib.sha256(panel_tarball()).hexdigest()
            with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
                manager.install()
                result = manager.link_for_home(home)
            link = home / "metacubexd-ui"
            self.assertTrue(result["created"])
            self.assertTrue((link / "index.html").is_file())
            again = manager.link_for_home(home)
            self.assertFalse(again["created"])

    def test_link_conflict_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw) / "home"
            home.mkdir()
            (home / "metacubexd-ui").mkdir()
            manager = MetacubexdManager(
                Path(raw) / "proxy",
                downloader=lambda _url: panel_tarball(),
            )
            digest = hashlib.sha256(panel_tarball()).hexdigest()
            with mock.patch("ecom_crawler.proxy.metacubexd.SHA256", digest):
                manager.install()
                with self.assertRaises(ProxyError) as caught:
                    manager.link_for_home(home)
            self.assertEqual(caught.exception.code, "METACUBEXD_LINK_CONFLICT")

    def test_external_ui_is_written_only_when_present(self) -> None:
        pool = {
            "proxies": [
                {
                    "id": "1",
                    "country": "US",
                    "proxy_address": "198.51.100.10",
                    "port": 8080,
                }
            ]
        }
        credentials = {
            "1": {
                "address": "198.51.100.10",
                "port": 8080,
                "username": "u",
                "password": "p",
            }
        }
        generated = build_generated_config(
            pool,
            credentials,
            provider_path=Path("webshare-provider.yaml"),
            provider_reference="./webshare-provider.yaml",
            external_ui="C:/data/proxy/metacubexd/1.278.1",
        )
        self.assertEqual(
            generated.config["external-ui"],
            "C:/data/proxy/metacubexd/1.278.1",
        )
        self.assertEqual(
            generated.summary["external_ui"],
            "C:/data/proxy/metacubexd/1.278.1",
        )
        without = build_generated_config(
            pool,
            credentials,
            provider_path=Path("webshare-provider.yaml"),
            provider_reference="./webshare-provider.yaml",
        )
        self.assertNotIn("external-ui", without.config)


if __name__ == "__main__":
    unittest.main()
