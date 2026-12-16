from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, ClassVar
from unittest.mock import patch

from ecom_crawler.proxy.models import InstanceInfo, ProxyError
from ecom_crawler.proxy.service import ProxyMonitor
from ecom_crawler.proxy.webshare import build_pool, proxy_credentials
from ecom_crawler.proxy.webshare_config import (
    DEFAULT_CONTROLLER,
    HEALTH_URL,
    MANUAL_MAX_FAILED_TIMES,
    PROVIDER_FILENAME,
    PROVIDER_NAME,
    RUNTIME_CONFIG_FILENAME,
    build_generated_config,
)


def raw_proxy(
    proxy_id: str,
    address: str,
    port: int,
    country: str,
) -> dict[str, Any]:
    return {
        "id": proxy_id,
        "proxy_address": address,
        "port": port,
        "username": f"user-{proxy_id}",
        "password": f"pass-{proxy_id}",
        "country_code": country,
        "city_name": "City",
        "asn_name": "AS-Test",
        "valid": True,
        "last_verification": "2026-12-07T00:00:00Z",
    }


def pool_for(raw: list[dict[str, Any]]) -> dict[str, Any]:
    return build_pool(
        raw,
        plan={"status": "active", "bandwidth_limit": 250.0},
        plan_id="1",
    )


class WebshareConfigBuilderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = [
            raw_proxy("us-1", "1.2.3.4", 8001, "US"),
            raw_proxy("us-2", "1.2.3.5", 8002, "US"),
            raw_proxy("de-1", "1.2.3.6", 8003, "DE"),
        ]
        self.pool = pool_for(self.raw)
        self.credentials = proxy_credentials(self.raw)

    def test_nodes_groups_and_listeners(self) -> None:
        generated = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("C:/data/proxy/webshare") / PROVIDER_FILENAME,
            mixed_port=17397,
            controller=DEFAULT_CONTROLLER,
            secret="controller-secret",
        )
        summary = generated.summary
        self.assertEqual(summary["provider_nodes"], 3)
        self.assertEqual(summary["by_country"], {"DE": 1, "US": 2})
        names = [node["name"] for node in generated.provider["proxies"]]
        self.assertEqual(names, ["ws-de-001", "ws-us-001", "ws-us-002"])
        group_names = [item["name"] for item in summary["groups"]]
        self.assertEqual(
            group_names,
            ["WEBSHARE-ALL", "WEBSHARE-US", "WEBSHARE-EU", "WEBSHARE-DE"],
        )
        self.assertEqual(
            summary["listeners"],
            [
                {
                    "name": "webshare-all",
                    "type": "mixed",
                    "port": 17400,
                    "listen": "127.0.0.1",
                    "udp": False,
                },
                {
                    "name": "webshare-us",
                    "type": "mixed",
                    "port": 17401,
                    "listen": "127.0.0.1",
                    "udp": False,
                },
                {
                    "name": "webshare-eu",
                    "type": "mixed",
                    "port": 17402,
                    "listen": "127.0.0.1",
                    "udp": False,
                },
                {
                    "name": "webshare-de",
                    "type": "mixed",
                    "port": 17404,
                    "listen": "127.0.0.1",
                    "udp": False,
                },
            ],
        )
        # Listener routing goes through IN-NAME rules, after tracker REJECTs.
        rules = generated.config["rules"]
        self.assertEqual(rules[0], "DOMAIN-SUFFIX,clarity.ms,REJECT")
        self.assertIn("IN-NAME,webshare-de,WEBSHARE-DE", rules)
        self.assertIn("IN-NAME,webshare-all,WEBSHARE-ALL", rules)
        self.assertEqual(rules[-1], "MATCH,WEBSHARE-ALL")
        self.assertEqual(summary["block_trackers"], True)
        self.assertGreater(summary["tracker_rules"], 0)
        self.assertIn("没有节点", "；".join(summary["warnings"]))

    def test_config_has_no_credentials_but_provider_does(self) -> None:
        generated = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("C:/data/proxy/webshare") / PROVIDER_FILENAME,
        )
        self.assertNotIn("user-us-1", generated.config_text)
        self.assertNotIn("pass-us-1", generated.config_text)
        self.assertIn("user-us-1", generated.provider_text)
        self.assertIn("pass-us-1", generated.provider_text)
        self.assertEqual(
            generated.config["proxy-providers"][PROVIDER_NAME]["type"],
            "file",
        )
        self.assertEqual(
            generated.config["proxy-providers"][PROVIDER_NAME]["path"],
            "C:/data/proxy/webshare/webshare-provider.yaml",
        )
        self.assertEqual(
            generated.config["proxy-groups"][0]["strategy"], "round-robin"
        )
        self.assertEqual(
            generated.config["proxy-groups"][2]["filter"],
            "ws-(gb|de|fr|it|es)-",
        )
        health = generated.config["proxy-providers"][PROVIDER_NAME]["health-check"]
        self.assertEqual(health["interval"], 0)
        self.assertFalse(health["enable"])
        self.assertTrue(health["lazy"])
        self.assertEqual(generated.config["proxy-groups"][0]["interval"], 0)
        self.assertEqual(
            generated.config["proxy-groups"][0]["max-failed-times"],
            MANUAL_MAX_FAILED_TIMES,
        )
        self.assertTrue(generated.config["proxy-groups"][0]["lazy"])
        self.assertEqual(generated.summary["health_check_interval"], 0)

    def test_block_trackers_can_be_disabled(self) -> None:
        generated = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("provider.yaml"),
            block_trackers=False,
        )
        rules = generated.config["rules"]
        self.assertFalse(any(rule.endswith(",REJECT") for rule in rules))
        self.assertIn("IN-NAME,webshare-all,WEBSHARE-ALL", rules)
        self.assertEqual(rules[-1], "MATCH,WEBSHARE-ALL")
        self.assertEqual(generated.summary["block_trackers"], False)
        self.assertEqual(generated.summary["tracker_rules"], 0)

    def test_health_check_interval_can_be_manual_or_shortened(self) -> None:
        manual = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("provider.yaml"),
            health_check_interval=0,
        )
        health = manual.config["proxy-providers"][PROVIDER_NAME]["health-check"]
        self.assertEqual(health["interval"], 0)
        self.assertFalse(health["enable"])
        self.assertTrue(health["lazy"])
        self.assertEqual(manual.config["proxy-groups"][0]["interval"], 0)
        self.assertEqual(
            manual.config["proxy-groups"][0]["max-failed-times"],
            MANUAL_MAX_FAILED_TIMES,
        )
        self.assertTrue(manual.config["proxy-groups"][0]["lazy"])

        frequent = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("provider.yaml"),
            health_check_interval=21600,
        )
        frequent_health = frequent.config["proxy-providers"][PROVIDER_NAME][
            "health-check"
        ]
        self.assertEqual(frequent_health["interval"], 21600)
        self.assertTrue(frequent_health["enable"])
        self.assertFalse(frequent_health["lazy"])
        self.assertEqual(frequent.config["proxy-groups"][0]["interval"], 21600)
        self.assertNotIn(
            "max-failed-times", frequent.config["proxy-groups"][0]
        )

    def test_health_target_and_threshold_are_configurable(self) -> None:
        custom = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("provider.yaml"),
            health_check_interval=0,
            health_url="https://www.msftconnecttest.com/connecttest.txt",
            expected_status=200,
            failure_threshold=42,
        )
        health = custom.config["proxy-providers"][PROVIDER_NAME]["health-check"]
        self.assertEqual(
            health["url"], "https://www.msftconnecttest.com/connecttest.txt"
        )
        self.assertEqual(health["expected-status"], 200)
        group = custom.config["proxy-groups"][0]
        self.assertEqual(
            group["url"], "https://www.msftconnecttest.com/connecttest.txt"
        )
        self.assertEqual(group["expected-status"], 200)
        self.assertEqual(group["max-failed-times"], 42)
        self.assertEqual(custom.summary["health_failure_threshold"], 42)

        default_threshold = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("provider.yaml"),
            health_check_interval=0,
            failure_threshold=0,
        )
        self.assertNotIn(
            "max-failed-times", default_threshold.config["proxy-groups"][0]
        )

        automatic = build_generated_config(
            self.pool,
            self.credentials,
            provider_path=Path("provider.yaml"),
            health_check_interval=21600,
            failure_threshold=-1,
        )
        self.assertNotIn(
            "max-failed-times", automatic.config["proxy-groups"][0]
        )

    def test_duplicate_and_missing_credentials_are_skipped(self) -> None:
        raw = self.raw + [
            raw_proxy("dup", "1.2.3.4", 8001, "US"),
            raw_proxy("missing", "6.6.6.6", 9000, "US"),
        ]
        credentials = proxy_credentials(raw)
        credentials.pop("missing", None)
        generated = build_generated_config(
            pool_for(raw),
            credentials,
            provider_path=Path("provider.yaml"),
        )
        reasons = {item["reason"] for item in generated.summary["skipped"]}
        self.assertIn("地址和端口重复", reasons)
        self.assertIn("缺少账号口令", reasons)
        self.assertEqual(generated.summary["provider_nodes"], 3)

    def test_empty_pool_is_rejected(self) -> None:
        with self.assertRaises(ProxyError) as raised:
            build_generated_config(
                pool_for([]),
                {},
                provider_path=Path("provider.yaml"),
            )
        self.assertEqual(raised.exception.code, "WEBSHARE_CONFIG_EMPTY")


class FakeMihomo:
    calls: ClassVar[list[tuple[str, Any]]] = []

    def __init__(self, controller: str, secret: str, timeout: float = 2.0) -> None:
        self.controller = controller
        self.secret = secret
        self.timeout = timeout

    def close(self) -> None:
        return None

    def version(self) -> dict[str, Any]:
        return {"version": "v1.19.33"}

    def configs(self) -> dict[str, Any]:
        return {}

    def proxies(self) -> dict[str, Any]:
        return {"proxies": {}}

    def providers(self) -> dict[str, Any]:
        return {"providers": {}}

    def connections(self) -> dict[str, Any]:
        return {"connections": []}

    def reload_config(self, path: str) -> None:
        FakeMihomo.calls.append(("reload", path))

    def refresh_provider(self, name: str) -> None:
        FakeMihomo.calls.append(("refresh", name))

    def group_delay(
        self,
        name: str,
        *,
        url: str = "",
        timeout_ms: int = 5000,
    ) -> dict[str, Any]:
        FakeMihomo.calls.append(("group_delay", name, url))
        return {"ws-us-001": 120, "ws-de-001": 0}


class WebshareConfigServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.live = self.root / "live" / "webshare.generated.yaml"
        self.live.parent.mkdir(parents=True, exist_ok=True)
        self.live.write_text("mixed-port: 17397\n", encoding="utf-8")
        self.target = InstanceInfo(
            id="mh-webshare",
            label="mihomo/webshare",
            controller="http://127.0.0.1:19397",
            status="online",
            config_path=str(self.live),
            home=str(self.root / "runtime"),
            mixed_port=17397,
            pid=None,
            secret="controller-secret",
        )
        (self.root / "runtime").mkdir()
        self.monitor = ProxyMonitor(
            self.root,
            discovery_fn=lambda _manual: [self.target],
            mihomo_factory=lambda controller, secret, timeout=2.0, **_client_options: FakeMihomo(
                controller, secret, timeout
            ),
        )
        self.monitor._instances = {self.target.id: self.target}
        self.monitor._discovered_at = time.monotonic()
        self.raw = [
            raw_proxy("us-1", "1.2.3.4", 8001, "US"),
            raw_proxy("de-1", "1.2.3.6", 8003, "DE"),
        ]
        self.monitor._webshare_pool = pool_for(self.raw)
        self.monitor._webshare_credentials = proxy_credentials(self.raw)
        FakeMihomo.calls = []

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_target_does_not_fall_back_to_unrelated_instance(self) -> None:
        clash_config = self.root / "clash" / "clash-verge.yaml"
        clash_config.parent.mkdir(parents=True)
        clash_config.write_text("mixed-port: 7897\n", encoding="utf-8")
        unrelated = InstanceInfo(
            id="mh-clash",
            label="Clash Verge",
            controller="http://127.0.0.1:9097",
            status="online",
            config_path=str(clash_config),
            home=str(clash_config.parent),
            mixed_port=7897,
        )
        monitor = ProxyMonitor(
            self.root,
            discovery_fn=lambda _manual: [unrelated],
            mihomo_factory=lambda controller, secret, timeout=2.0, **_client_options: FakeMihomo(
                controller, secret, timeout
            ),
        )
        self.assertIsNone(monitor._webshare_target())

    def test_preview_does_not_write_live_files(self) -> None:
        with patch.object(
            self.monitor,
            "_validate_webshare_preview",
            return_value={"ok": True, "skipped": False, "output": "ok"},
        ), patch.object(
            self.monitor, "_webshare_port_conflicts", return_value=[]
        ):
            preview = self.monitor.preview_webshare_config()
        self.assertEqual(preview["summary"]["provider_nodes"], 2)
        self.assertEqual(preview["target"]["id"], self.target.id)
        self.assertFalse(self.monitor._webshare_config_path.exists())
        self.assertFalse(
            (Path(self.target.home) / PROVIDER_FILENAME).exists()
        )
        self.assertFalse(
            (Path(self.target.home) / RUNTIME_CONFIG_FILENAME).exists()
        )
        self.assertEqual(self.live.read_text(encoding="utf-8"), "mixed-port: 17397\n")

    def test_manual_health_check_uses_all_group(self) -> None:
        result = self.monitor.check_webshare_health()
        self.assertEqual(result["group"], "WEBSHARE-ALL")
        self.assertEqual(result["checked"], 2)
        self.assertEqual(result["alive"], 1)
        self.assertEqual(result["failed"], 1)
        self.assertIn(
            ("group_delay", "WEBSHARE-ALL", HEALTH_URL), FakeMihomo.calls
        )
        self.assertNotIn("google", HEALTH_URL)

    def test_apply_writes_config_backup_and_reloads(self) -> None:
        with patch.object(
            self.monitor, "_validate_webshare_apply",
            return_value={"ok": True, "skipped": False, "output": "ok"},
        ), patch.object(
            self.monitor, "_webshare_port_conflicts", return_value=[]
        ), patch.object(self.monitor, "_invalidate_webshare_target"):
            result = self.monitor.apply_webshare_config(confirmation=True)
        self.assertTrue(result["ok"])
        runtime = Path(self.target.home) / RUNTIME_CONFIG_FILENAME
        self.assertIn(("reload", str(runtime)), FakeMihomo.calls)
        live_text = self.live.read_text(encoding="utf-8")
        runtime_text = runtime.read_text(encoding="utf-8")
        self.assertIn("proxy-providers", live_text)
        self.assertIn("./webshare-provider.yaml", live_text)
        self.assertEqual(live_text, runtime_text)
        self.assertNotIn("pass-us-1", live_text)
        provider_text = (
            Path(self.target.home) / PROVIDER_FILENAME
        ).read_text(encoding="utf-8")
        self.assertIn("pass-us-1", provider_text)
        backups = self.monitor._list_webshare_backups()
        self.assertEqual(len(backups), 1)
        self.assertTrue(backups[0]["has_live_config"])
        self.assertTrue(backups[0]["rollback_eligible"])
        old = (
            self.monitor._webshare_backups_dir
            / backups[0]["name"]
            / "live-config.yaml"
        ).read_text(encoding="utf-8")
        self.assertEqual(old, "mixed-port: 17397\n")
        state = self.monitor._read_webshare_state()
        self.assertIsNotNone(state)
        assert state is not None
        self.assertEqual(state["provider_nodes"], 2)
        self.assertEqual(
            state["runtime_config_path"],
            str(Path(self.target.home) / RUNTIME_CONFIG_FILENAME),
        )
        audit = (self.root / "proxy" / "audit.ndjson").read_text(encoding="utf-8")
        self.assertNotIn("pass-us-1", audit)
        self.assertNotIn("controller-secret", audit)

    def test_apply_requires_confirmation(self) -> None:
        with self.assertRaises(ProxyError) as raised:
            self.monitor.apply_webshare_config()
        self.assertEqual(raised.exception.code, "PROXY_CONFIRMATION_REQUIRED")

    def test_reload_failure_restores_old_live_config(self) -> None:
        class FailingMihomo(FakeMihomo):
            def reload_config(self, path: str) -> None:
                raise ProxyError("PROXY_CONTROLLER_UNREACHABLE", "down", 503)

        with patch.object(
            self.monitor, "_validate_webshare_apply",
            return_value={"ok": True, "skipped": False, "output": "ok"},
        ), patch.object(
            self.monitor, "_webshare_port_conflicts", return_value=[]
        ), patch.object(self.monitor, "_invalidate_webshare_target"):
            self.monitor._mihomo_factory = (
                lambda controller, secret, timeout=2.0: FailingMihomo(
                    controller, secret, timeout
                )
            )
            with self.assertRaises(ProxyError) as raised:
                self.monitor.apply_webshare_config(confirmation=True)
        self.assertEqual(raised.exception.code, "PROXY_CONTROLLER_UNREACHABLE")
        self.assertEqual(self.live.read_text(encoding="utf-8"), "mixed-port: 17397\n")

    def test_rollback_restores_previous_live_config(self) -> None:
        with patch.object(
            self.monitor, "_validate_webshare_apply",
            return_value={"ok": True, "skipped": False, "output": "ok"},
        ), patch.object(
            self.monitor, "_webshare_port_conflicts", return_value=[]
        ), patch.object(self.monitor, "_invalidate_webshare_target"):
            self.monitor.apply_webshare_config(confirmation=True)
        self.assertNotEqual(
            self.live.read_text(encoding="utf-8"), "mixed-port: 17397\n"
        )
        with patch.object(
            self.monitor, "_invalidate_webshare_target"
        ):
            result = self.monitor.rollback_webshare_config(confirmation=True)
        self.assertTrue(result["ok"])
        self.assertEqual(self.live.read_text(encoding="utf-8"), "mixed-port: 17397\n")
        view = self.monitor.webshare_config_view()
        self.assertFalse(view["applied"])
        self.assertTrue(view["rolled_back"])

    def test_provider_refresh_updates_only_provider(self) -> None:
        with patch.object(
            self.monitor, "_validate_webshare_apply",
            return_value={"ok": True, "skipped": False, "output": "ok"},
        ), patch.object(
            self.monitor, "_webshare_port_conflicts", return_value=[]
        ), patch.object(self.monitor, "_invalidate_webshare_target"):
            self.monitor.apply_webshare_config(confirmation=True)
        new_raw = self.raw + [raw_proxy("us-2", "1.2.3.5", 8002, "US")]
        self.monitor._webshare_pool = pool_for(new_raw)
        self.monitor._webshare_credentials = proxy_credentials(new_raw)
        FakeMihomo.calls = []
        with patch.object(self.monitor, "_invalidate_webshare_target"):
            result = self.monitor.refresh_webshare_provider()
        self.assertEqual(result["provider_nodes"], 3)
        self.assertIn(("refresh", PROVIDER_NAME), FakeMihomo.calls)
        provider_text = (
            Path(self.target.home) / PROVIDER_FILENAME
        ).read_text(encoding="utf-8")
        self.assertIn("ws-us-002", provider_text)
        self.assertEqual(
            self.monitor._read_webshare_state()["provider_nodes"], 3
        )
        backups = self.monitor._list_webshare_backups()
        self.assertEqual(backups[0]["reason"], "provider-refresh")
        self.assertFalse(backups[0]["rollback_eligible"])

    def test_outbound_selection_backs_off_and_prefers_last_good(self) -> None:
        from ecom_crawler.proxy.models import WebshareSettings

        bad = "http://127.0.0.1:1"
        good = "http://127.0.0.1:2"
        probed: list[str] = []

        def probe(candidate: str) -> bool:
            probed.append(candidate)
            return candidate == good

        self.monitor._outbound_probe = probe
        settings = WebshareSettings(outbound_proxies=[bad, good])
        self.assertEqual(self.monitor._select_outbound(settings), good)
        self.assertIn(bad, self.monitor._outbound_cooldown_until)
        self.assertEqual(self.monitor._select_outbound(settings), good)
        # A just-verified last-good is reused without another probe, and
        # the cooling-down bad candidate is never re-probed.
        self.assertEqual(probed, [bad, good])
        # Once the verification ages past the skip window, last-good is
        # probed again (still ahead of the configured order).
        self.monitor._outbound_last_good_at = time.monotonic() - 31
        self.assertEqual(self.monitor._select_outbound(settings), good)
        self.assertEqual(probed, [bad, good, good])

    def test_outbound_selection_raises_when_all_candidates_fail(self) -> None:
        from ecom_crawler.proxy.models import WebshareSettings

        self.monitor._outbound_probe = lambda candidate: False
        settings = WebshareSettings(
            outbound_proxies=["http://127.0.0.1:1", "http://127.0.0.1:2"]
        )
        with self.assertRaises(ProxyError) as raised:
            self.monitor._select_outbound(settings)
        self.assertEqual(raised.exception.code, "WEBSHARE_API_ERROR")

    def test_outbound_selection_single_candidate_skips_probe(self) -> None:
        from ecom_crawler.proxy.models import WebshareSettings

        probed: list[str] = []
        self.monitor._outbound_probe = lambda candidate: probed.append(candidate) or False
        settings = WebshareSettings(outbound_proxies=["http://127.0.0.1:7897"])
        self.assertEqual(
            self.monitor._select_outbound(settings), "http://127.0.0.1:7897"
        )
        self.assertEqual(probed, [])

    def test_view_reports_target_and_backups(self) -> None:
        view = self.monitor.webshare_config_view()
        self.assertEqual(view["target"]["id"], self.target.id)
        self.assertEqual(view["backups"], [])
        self.assertFalse(view["generated"])


if __name__ == "__main__":
    unittest.main()
