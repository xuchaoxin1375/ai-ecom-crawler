from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ecom_crawler.proxy.models import ProxyError
from ecom_crawler.proxy.settings import ManualInstance, ProxySettingsStore


class ProxySettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.path = Path(self.temporary.name) / "proxy-sources.json"
        self.store = ProxySettingsStore(self.path)
        self.env = patch.dict(os.environ, {}, clear=False)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_save_and_mask_webshare(self) -> None:
        settings = self.store.update_webshare(
            api_key="abcdefghijkl",
            download_url="https://proxy.webshare.io/api/v2/proxy/list/download/token/-/any/username/direct/-/?plan_id=1",
            outbound_proxy="http://127.0.0.1:7897",
            refresh_interval=120,
            health_check_interval=43200,
        )
        self.assertTrue(settings.api_key)
        self.assertEqual(settings.refresh_interval, 120)
        self.assertEqual(settings.health_check_interval, 43200)
        masked = settings.masked()
        self.assertEqual(masked["api_key_masked"], "****ijkl")
        self.assertEqual(masked["health_check_interval"], 43200)
        self.assertIn("/download/***", masked["download_url_masked"])
        self.assertNotIn("token", json.dumps(masked))
        self.assertTrue(self.path.exists())
        mode = self.path.stat().st_mode & 0o777
        if os.name != "nt":
            self.assertEqual(mode, 0o600)

    def test_health_check_interval_defaults_and_clamps(self) -> None:
        self.assertEqual(self.store.webshare().health_check_interval, 0)
        settings = self.store.update_webshare(health_check_interval=0)
        self.assertEqual(settings.health_check_interval, 0)
        settings = self.store.update_webshare(health_check_interval=9999999)
        self.assertEqual(settings.health_check_interval, 7 * 86400)

    def test_health_check_target_defaults_and_updates(self) -> None:
        settings = self.store.webshare()
        self.assertEqual(
            settings.health_check_url, "https://cp.cloudflare.com/generate_204"
        )
        self.assertEqual(settings.health_expected_status, 204)
        self.assertEqual(settings.health_failure_threshold, -1)
        settings = self.store.update_webshare(
            health_check_url="https://www.msftconnecttest.com/connecttest.txt",
            health_expected_status=200,
            health_failure_threshold=42,
        )
        self.assertEqual(
            settings.health_check_url,
            "https://www.msftconnecttest.com/connecttest.txt",
        )
        self.assertEqual(settings.health_expected_status, 200)
        self.assertEqual(settings.health_failure_threshold, 42)
        masked = settings.masked()
        self.assertEqual(masked["health_failure_threshold"], 42)
        self.assertEqual(masked["health_expected_status"], 200)

    def test_health_check_target_validation(self) -> None:
        for bad_url in (
            "http://example.com/generate_204",
            "https://user:pass@example.com/generate_204",
            "https://example.com/generate_204?x=1",
        ):
            with self.assertRaises(ProxyError):
                self.store.update_webshare(health_check_url=bad_url)
        with self.assertRaises(ProxyError):
            self.store.update_webshare(health_expected_status=418)
        with self.assertRaises(ProxyError):
            self.store.update_webshare(health_failure_threshold=-2)
        settings = self.store.update_webshare(health_failure_threshold=0)
        self.assertEqual(settings.health_failure_threshold, 0)

    def test_outbound_chain_dedupes_and_syncs_primary(self) -> None:
        settings = self.store.update_webshare(
            outbound_proxies=[
                "http://127.0.0.1:7897",
                "http://127.0.0.1:17400",
                "http://127.0.0.1:7897",
            ]
        )
        self.assertEqual(
            settings.outbound_proxies,
            ["http://127.0.0.1:7897", "http://127.0.0.1:17400"],
        )
        self.assertEqual(settings.outbound_proxy, "http://127.0.0.1:7897")
        self.assertEqual(
            settings.masked()["outbound_proxies"],
            ["http://127.0.0.1:7897", "http://127.0.0.1:17400"],
        )
        with self.assertRaises(ProxyError):
            self.store.update_webshare(
                outbound_proxies=["http://user:pass@127.0.0.1:7897"]
            )

    def test_outbound_single_update_sets_chain_and_env_fills_empty(self) -> None:
        settings = self.store.update_webshare(outbound_proxy="http://127.0.0.1:7897")
        self.assertEqual(settings.outbound_proxies, ["http://127.0.0.1:7897"])
        other = ProxySettingsStore(self.path)
        with patch.dict(
            os.environ,
            {"ECOM_WEBSHARE_PROXY": "http://127.0.0.1:10808"},
            clear=False,
        ):
            fresh = ProxySettingsStore(Path(self.temporary.name) / "empty.json")
            self.assertEqual(
                fresh.webshare().outbound_proxies, ["http://127.0.0.1:10808"]
            )
        self.assertEqual(other.webshare().outbound_proxy, "http://127.0.0.1:7897")

    def test_outbound_proxy_validation(self) -> None:
        with self.assertRaises(ProxyError):
            self.store.update_webshare(outbound_proxy="http://user:pass@127.0.0.1:7897")
        with self.assertRaises(ProxyError):
            self.store.update_webshare(outbound_proxy="ftp://127.0.0.1:7897")
        settings = self.store.update_webshare(outbound_proxy="socks5://127.0.0.1:7897")
        self.assertEqual(settings.outbound_proxy, "socks5://127.0.0.1:7897")

    def test_clear_api_key(self) -> None:
        self.store.update_webshare(api_key="secret-key")
        cleared = self.store.update_webshare(api_key="")
        self.assertEqual(cleared.api_key, "")
        self.assertFalse(cleared.masked()["configured"])

    def test_environment_overrides_file(self) -> None:
        self.store.update_webshare(api_key="file-key")
        with patch.dict(
            os.environ,
            {"ECOM_WEBSHARE_API_KEY": "env-key", "ECOM_WEBSHARE_PROXY": "http://127.0.0.1:7897"},
            clear=False,
        ):
            settings = self.store.webshare()
            self.assertEqual(settings.api_key, "env-key")
            self.assertEqual(settings.source, "env")
            self.assertEqual(settings.outbound_proxy, "http://127.0.0.1:7897")

    def test_invalid_file_is_reported(self) -> None:
        self.path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(ProxyError):
            ProxySettingsStore(self.path).webshare()

    def test_manual_instances_are_loopback_only(self) -> None:
        with self.assertRaises(ProxyError):
            self.store.save_manual_instances(
                [ManualInstance(label="bad", controller="http://192.168.1.2:9090")]
            )
        saved = self.store.save_manual_instances(
            [ManualInstance(label="ch", controller="http://127.0.0.1:19097")]
        )
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0].label, "ch")
        self.assertEqual(saved[0].controller, "http://127.0.0.1:19097")

    def test_secret_is_not_in_masked_view(self) -> None:
        self.store.save_manual_instances(
            [ManualInstance(label="x", controller="http://127.0.0.1:9090", secret="supersecret")]
        )
        payload = self.store.masked()
        text = json.dumps(payload)
        self.assertNotIn("supersecret", text)
        self.assertTrue(payload["instances"][0]["secret_set"])

    def test_masked_round_trip_preserves_existing_secret(self) -> None:
        self.store.save_manual_instances(
            [ManualInstance(label="x", controller="http://127.0.0.1:9090", secret="supersecret")]
        )
        self.store.save_manual_instances(
            [ManualInstance(label="x", controller="http://127.0.0.1:9090", secret="")]
        )
        self.assertEqual(self.store.manual_instances()[0].secret, "supersecret")


if __name__ == "__main__":
    unittest.main()
