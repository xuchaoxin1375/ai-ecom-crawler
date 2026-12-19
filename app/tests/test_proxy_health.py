from __future__ import annotations

import errno
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ecom_crawler.proxy.discovery import _manifest_homes
from ecom_crawler.proxy.health import (
    DEFAULT_PROXY_TIMEOUT_SECONDS,
    ProxyEndpointError,
    parse_proxy_endpoint,
    probe_proxy_tcp,
)
from ecom_crawler.proxy.models import InstanceInfo, ListenerInfo, ProxyError
from ecom_crawler.proxy.service import ProxyMonitor


class FakeController:
    def __init__(self, available: dict[str, bool], version: str = "v1.19.33") -> None:
        self.available = available
        self.version_text = version
        self.closed = False

    def version(self) -> dict[str, object]:
        if not self.available["up"]:
            raise ProxyError(
                "PROXY_CONTROLLER_UNREACHABLE", "控制口不可达", 503
            )
        return {"version": self.version_text, "meta": True}

    def close(self) -> None:
        self.closed = True


class FakeProcess:
    def __init__(self, pid: int = 4321, exit_code: int | None = None) -> None:
        self.pid = pid
        self.returncode = exit_code
        self.terminated = False
        self.wait_calls = 0

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        self.terminated = True
        self.returncode = 0

    def wait(self, timeout: float | None = None) -> int:
        self.wait_calls += 1
        return int(self.returncode or 0)

    def kill(self) -> None:
        self.returncode = 1


def listening_port() -> tuple[socket.socket, int]:
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    return server, int(server.getsockname()[1])


def make_instance(**overrides: object) -> InstanceInfo:
    values: dict[str, object] = {
        "id": "mh-test",
        "label": "mihomo/spider_lb_ch",
        "controller": "http://127.0.0.1:19097",
        "status": "offline",
        "mixed_port": 17897,
        "listeners": [
            ListenerInfo(
                name="crawler-us",
                port=17211,
                listen="127.0.0.1",
                country="US",
            )
        ],
    }
    values.update(overrides)
    return InstanceInfo(**values)  # type: ignore[arg-type]


class ProxyHealthParsingTests(unittest.TestCase):
    def test_parse_proxy_endpoint_defaults_and_validation(self) -> None:
        endpoint = parse_proxy_endpoint("http://127.0.0.1:17211")
        self.assertEqual((endpoint.host, endpoint.port), ("127.0.0.1", 17211))
        self.assertEqual(
            parse_proxy_endpoint("http://127.0.0.1").port, 80
        )
        self.assertEqual(
            parse_proxy_endpoint("socks5://localhost").port, 1080
        )
        with self.assertRaises(ProxyEndpointError):
            parse_proxy_endpoint("ftp://127.0.0.1:21")
        with self.assertRaises(ProxyEndpointError):
            parse_proxy_endpoint("http://user:pass@127.0.0.1:8080")
        with self.assertRaises(ProxyEndpointError):
            parse_proxy_endpoint("http://127.0.0.1:8080?x=1")
        with self.assertRaises(ProxyEndpointError):
            parse_proxy_endpoint("")

    def test_probe_tcp_reports_reachable_and_refused(self) -> None:
        server, port = listening_port()
        try:
            ok = probe_proxy_tcp(f"http://127.0.0.1:{port}", timeout=1.0)
            self.assertTrue(ok["ok"])
            self.assertEqual(ok["port"], port)
            self.assertGreaterEqual(ok["latency_ms"], 0)
        finally:
            server.close()
        # Keep the port reserved without listening so no other test can claim it.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as idle:
            idle.bind(("127.0.0.1", 0))
            refused = probe_proxy_tcp(
                f"http://127.0.0.1:{idle.getsockname()[1]}", timeout=0.1
            )
        self.assertFalse(refused["ok"])
        # Windows can time out before reporting a loopback refusal.
        self.assertIn(refused["error"], {"连接被拒绝", "连接超时"})
        invalid = probe_proxy_tcp("not-a-proxy", timeout=1.0)
        self.assertFalse(invalid["ok"])
        self.assertIn("代理 URL", invalid["error"])


class ProxyMonitorHealthTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def monitor(
        self,
        instances: list[InstanceInfo],
        available: dict[str, bool] | None = None,
    ) -> ProxyMonitor:
        state = available or {"up": False}
        return ProxyMonitor(
            self.root,
            discovery_fn=lambda _manual: list(instances),
            mihomo_factory=lambda *args, **kwargs: FakeController(state),
        )

    def test_health_matches_offline_listener_and_marks_startable(self) -> None:
        config = self.root / "ch.yaml"
        config.write_text("mixed-port: 17897\n", encoding="utf-8")
        home = self.root / "home"
        home.mkdir()
        binary = self.root / "mihomo-test.exe"
        binary.write_bytes(b"fake")
        instance = make_instance(config_path=str(config), home=str(home))
        monitor = self.monitor([instance])
        port = instance.listeners[0].port
        with (
            patch.dict(os.environ, {"MIHOMO_BIN": str(binary)}, clear=False),
            patch("socket.create_connection", side_effect=TimeoutError) as connect,
        ):
            health = monitor.proxy_health(f"http://127.0.0.1:{port}")
            connect.assert_called_once_with(
                ("127.0.0.1", port), timeout=DEFAULT_PROXY_TIMEOUT_SECONDS
            )
            with self.assertRaises(ProxyError) as caught:
                monitor.require_proxy_health(f"http://127.0.0.1:{port}")
        self.assertFalse(health["ok"])
        self.assertEqual(health["error"], "连接超时")
        matched = health["instance"]
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched["id"], "mh-test")
        self.assertEqual(matched["status"], "offline")
        self.assertTrue(matched["startable"])
        self.assertEqual(matched["start_blocked_reason"], "")
        error = caught.exception
        self.assertEqual(error.code, "PROXY_UNHEALTHY")
        self.assertEqual(error.status, 409)
        self.assertIn("mihomo/spider_lb_ch", error.message)
        self.assertIn("启动后重试", error.message)
        self.assertFalse(error.details["proxy"]["ok"])

    def test_health_marks_online_and_non_startable_reasons(self) -> None:
        instance = make_instance(pid=111)
        monitor = self.monitor([instance], available={"up": True})
        port = instance.mixed_port
        with patch("socket.create_connection", side_effect=TimeoutError):
            health = monitor.proxy_health(f"http://127.0.0.1:{port}")
        matched = health["instance"]
        assert matched is not None
        self.assertEqual(matched["status"], "online")
        self.assertFalse(matched["startable"])
        self.assertEqual(matched["start_blocked_reason"], "ALREADY_ONLINE")
        self.assertIn("控制口在线", monitor.unhealthy_message(health))

        offline = make_instance(
            config_path=str(self.root / "missing.yaml")
        )
        monitor = self.monitor([offline])
        with patch("socket.create_connection", side_effect=TimeoutError):
            health = monitor.proxy_health(f"http://127.0.0.1:{offline.mixed_port}")
        matched = health["instance"]
        assert matched is not None
        self.assertFalse(matched["startable"])
        self.assertEqual(matched["start_blocked_reason"], "CONFIG_MISSING")
        self.assertIn("缺少可读的配置文件", monitor.unhealthy_message(health))

    def test_health_does_not_match_non_loopback_or_unknown_port(self) -> None:
        instance = make_instance(mixed_port=17897)
        monitor = self.monitor([instance])
        # Matching the local port alone must not associate a remote endpoint.
        with patch("socket.create_connection", side_effect=TimeoutError) as connect:
            health = monitor.proxy_health("http://192.0.2.1:17897", timeout=0.1)
            connect.assert_called_once_with(("192.0.2.1", 17897), timeout=0.1)
            mismatch = monitor.proxy_health("http://127.0.0.1:17898")
        self.assertFalse(health["ok"])
        self.assertEqual(health["error"], "连接超时")
        self.assertIsNone(health["instance"])
        self.assertFalse(mismatch["ok"])
        self.assertIsNone(mismatch["instance"])
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.bind(("127.0.0.1", 0))
            server.listen(1)
            live = int(server.getsockname()[1])
            ok = monitor.proxy_health(f"http://127.0.0.1:{live}")
            self.assertTrue(ok["ok"])

    def test_webshare_state_restores_offline_startable_instance(self) -> None:
        port = 17211
        config = self.root / "engine" / "webshare.generated.yaml"
        config.parent.mkdir(parents=True)
        config.write_text(
            "mixed-port: 17397\n"
            "listeners:\n"
            "  - name: webshare-es\n"
            f"    port: {port}\n"
            "    proxy: WEBSHARE-ES\n",
            encoding="utf-8",
        )
        runtime_home = self.root / "runtime"
        runtime_home.mkdir()
        state_dir = self.root / "proxy" / "webshare"
        state_dir.mkdir(parents=True)
        (state_dir / "state.json").write_text(
            json.dumps(
                {
                    "instance_id": "mh-webshare",
                    "label": "mihomo/webshare",
                    "controller": "127.0.0.1:19397",
                    "live_config_path": str(config),
                    "runtime_config_path": str(
                        runtime_home / "webshare.generated.yaml"
                    ),
                }
            ),
            encoding="utf-8",
        )
        binary = self.root / "mihomo-test.exe"
        binary.write_bytes(b"fake")
        monitor = self.monitor([])
        with patch.dict(os.environ, {"MIHOMO_BIN": str(binary)}, clear=False):
            instances = monitor.list_instances(refresh=True)
            with patch(
                "socket.create_connection",
                side_effect=ConnectionRefusedError(errno.ECONNREFUSED, "refused"),
            ):
                health = monitor.proxy_health(f"http://127.0.0.1:{port}")
        self.assertEqual(health["error"], "连接被拒绝")
        self.assertEqual(len(instances), 1)
        restored = instances[0]
        self.assertEqual(restored["id"], "mh-webshare")
        self.assertEqual(restored["label"], "mihomo/webshare")
        self.assertEqual(restored["status"], "offline")
        self.assertTrue(restored["startable"])
        self.assertEqual(restored["config_path"], str(config))
        self.assertEqual(restored["home"], str(runtime_home))
        matched = health["instance"]
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched["id"], "mh-webshare")
        self.assertTrue(matched["startable"])

    def test_unhealthy_message_without_instance(self) -> None:
        monitor = self.monitor([])
        message = monitor.unhealthy_message(
            {
                "ok": False,
                "url": "http://127.0.0.1:17211",
                "error": "连接被拒绝",
                "instance": None,
            }
        )
        self.assertIn("代理入口不可达", message)
        self.assertIn("代理监控", message)


class ProxyMonitorStartTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.home = self.root / "home"
        self.home.mkdir()
        self.config = self.root / "ch.yaml"
        self.config.write_text("mixed-port: 17897\n", encoding="utf-8")
        self.binary = self.root / "mihomo-test.exe"
        self.binary.write_bytes(b"fake")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def harness(
        self,
        *,
        available: dict[str, bool] | None = None,
        process: FakeProcess | None = None,
        instance: InstanceInfo | None = None,
    ) -> tuple[ProxyMonitor, dict[str, bool], list[tuple[object, ...]]]:
        state = available or {"up": False}
        target = instance or make_instance(
            config_path=str(self.config), home=str(self.home)
        )
        monitor = ProxyMonitor(
            self.root / "data",
            discovery_fn=lambda _manual: [target],
            mihomo_factory=lambda *args, **kwargs: FakeController(state),
        )
        calls: list[tuple[object, ...]] = []

        def fake_spawn(
            binary: str, home: Path, config_path: Path, log_path: Path
        ) -> FakeProcess:
            calls.append((binary, home, config_path, log_path))
            state["up"] = True
            return process or FakeProcess()

        monitor._spawn_mihomo = fake_spawn  # type: ignore[method-assign]
        return monitor, state, calls

    def test_start_instance_spawns_waits_and_marks_online(self) -> None:
        monitor, _state, calls = self.harness()
        with patch.dict(os.environ, {"MIHOMO_BIN": str(self.binary)}, clear=False):
            result = monitor.start_instance("mh-test")
        self.assertTrue(result["started"])
        self.assertEqual(result["pid"], 4321)
        self.assertEqual(result["instance"]["status"], "online")
        self.assertEqual(result["instance"]["pid"], 4321)
        self.assertEqual(result["instance"]["version"], "v1.19.33")
        self.assertFalse(result["instance"]["startable"])
        self.assertEqual(result["instance"]["start_blocked_reason"], "ALREADY_ONLINE")
        self.assertEqual(len(calls), 1)
        binary, home, config, log_path = calls[0]
        self.assertEqual(binary, str(self.binary))
        self.assertEqual(home, self.home.resolve())
        self.assertEqual(config, self.config.resolve())
        self.assertEqual(Path(str(log_path)).name, "mihomo-mh-test.log")
        self.assertEqual(monitor.list_instances()[0]["status"], "online")

    def test_start_rejects_already_online(self) -> None:
        monitor, _state, calls = self.harness(available={"up": True})
        with (
            patch.dict(os.environ, {"MIHOMO_BIN": str(self.binary)}, clear=False),
            self.assertRaises(ProxyError) as caught,
        ):
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_ALREADY_RUNNING")
        self.assertEqual(calls, [])

    def test_start_reports_missing_config_home_and_binary(self) -> None:
        missing_config = make_instance(
            config_path=str(self.root / "absent.yaml"), home=str(self.home)
        )
        monitor, _state, _calls = self.harness(instance=missing_config)
        with self.assertRaises(ProxyError) as caught:
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_CONFIG_MISSING")

        missing_home = make_instance(
            config_path=str(self.config), home=str(self.root / "absent-home")
        )
        monitor, _state, _calls = self.harness(instance=missing_home)
        with self.assertRaises(ProxyError) as caught:
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_HOME_MISSING")

        no_binary = make_instance(
            config_path=str(self.config), home=str(self.home)
        )
        monitor, _state, calls = self.harness(instance=no_binary)
        env = {key: value for key, value in os.environ.items() if key != "MIHOMO_BIN"}
        with (
            patch.dict(os.environ, env, clear=True),
            patch("ecom_crawler.proxy.service.shutil.which", return_value=None),
            patch(
                "ecom_crawler.proxy.service._known_client_binary_candidates",
                return_value=[],
            ),
            self.assertRaises(ProxyError) as caught,
        ):
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_BINARY_NOT_FOUND")
        self.assertEqual(calls, [])

    def test_start_failure_when_process_exits_early(self) -> None:
        process = FakeProcess(exit_code=7)
        monitor, state, _calls = self.harness(process=process)
        # Keep the controller unavailable even though fake_spawn flipped state.
        state["up"] = False
        with (
            patch.dict(os.environ, {"MIHOMO_BIN": str(self.binary)}, clear=False),
            self.assertRaises(ProxyError) as caught,
        ):
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_START_FAILED")
        self.assertEqual(caught.exception.status, 502)
        self.assertEqual(caught.exception.details.get("exit_code"), 7)
        self.assertIn("日志见", caught.exception.message)

    def test_start_times_out_and_terminates_process(self) -> None:
        process = FakeProcess(exit_code=None)
        monitor, _state, _calls = self.harness(
            process=process, available={"up": False}
        )

        def spawn(
            binary: str, home: Path, config_path: Path, log_path: Path
        ) -> FakeProcess:
            # Do not bring the controller up so the wait loop times out.
            return process

        monitor._spawn_mihomo = spawn  # type: ignore[method-assign]
        with (
            patch.dict(os.environ, {"MIHOMO_BIN": str(self.binary)}, clear=False),
            patch(
                "ecom_crawler.proxy.service.START_READY_TIMEOUT_SECONDS", 0.03
            ),
            patch(
                "ecom_crawler.proxy.service.START_POLL_INTERVAL_SECONDS", 0.005
            ),
            self.assertRaises(ProxyError) as caught,
        ):
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_START_FAILED")
        self.assertTrue(process.terminated)
        self.assertIn("控制口未就绪", caught.exception.message)

    def test_start_spawn_error_is_wrapped(self) -> None:
        monitor, _state, _calls = self.harness()
        monitor._spawn_mihomo = (  # type: ignore[method-assign]
            lambda *args, **kwargs: (_ for _ in ()).throw(OSError("boom"))
        )
        with (
            patch.dict(os.environ, {"MIHOMO_BIN": str(self.binary)}, clear=False),
            self.assertRaises(ProxyError) as caught,
        ):
            monitor.start_instance("mh-test")
        self.assertEqual(caught.exception.code, "PROXY_START_FAILED")


class ManifestHomeTests(unittest.TestCase):
    def test_manifest_homes_maps_config_to_home_and_ignores_malformed(self) -> None:
        with tempfile.TemporaryDirectory() as raw:
            home = Path(raw)
            sticky = home / "mihomo-sticky" / "ch"
            sticky.mkdir(parents=True)
            config = home / "Desktop" / "mihomo-profiles" / "spider_lb_ch.generated.yaml"
            config.parent.mkdir(parents=True)
            config.write_text("mixed-port: 17897\n", encoding="utf-8")
            (sticky / "mihomo.pid").write_text(
                json.dumps({"home": str(sticky), "config": str(config)}),
                encoding="utf-8",
            )
            broken = home / "mihomo-sticky" / "broken"
            broken.mkdir()
            (broken / "mihomo.pid").write_text("{not json", encoding="utf-8")
            with patch.object(Path, "home", return_value=home):
                mapping = _manifest_homes()
            self.assertEqual(
                next(iter(mapping.values())).resolve(), sticky.resolve()
            )
            self.assertEqual(len(mapping), 1)


if __name__ == "__main__":
    unittest.main()
