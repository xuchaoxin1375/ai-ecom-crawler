from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ecom_crawler.proxy.discovery import (
    _normalize_controller,
    _parse_cmdline,
    _read_yaml,
    discover_instances,
)
from ecom_crawler.proxy.settings import ManualInstance

CONFIG = """
mixed-port: 17897
external-controller: 127.0.0.1:19097
secret: controller-secret
listeners:
  - name: crawler-us
    type: mixed
    port: 17211
  - name: crawler-eu
    type: mixed
    port: 17210
    proxy: EU-LB
rules:
  - IN-NAME,crawler-us,美国-LB
proxy-providers:
  online-sub1:
    type: http
    url: https://example.invalid/sub
    interval: 86400
"""


class DiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.config = Path(self.temporary.name) / "spider_lb_ch.generated.yaml"
        self.config.write_text(CONFIG, encoding="utf-8")

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_cmdline_parser(self) -> None:
        parsed = _parse_cmdline(
            [
                "mihomo.exe",
                "-d",
                "C:/home/ch",
                "-f",
                "C:/config/ch.yaml",
                "-ext-ctl",
                "127.0.0.1:19097",
                "-secret",
                "s",
            ]
        )
        self.assertEqual(parsed["home"], "C:/home/ch")
        self.assertEqual(parsed["config"], "C:/config/ch.yaml")
        self.assertEqual(parsed["controller"], "127.0.0.1:19097")
        self.assertEqual(parsed["secret"], "s")
        parsed = _parse_cmdline(["mihomo", "--config=C:/x.yaml", "--directory=C:/h"])
        self.assertEqual(parsed["config"], "C:/x.yaml")
        self.assertEqual(parsed["home"], "C:/h")

    def test_controller_normalization(self) -> None:
        self.assertEqual(_normalize_controller("0.0.0.0:9090"), "http://127.0.0.1:9090")
        self.assertIsNone(_normalize_controller("http://192.168.1.2:9090"))

    def test_manual_candidate_reads_config(self) -> None:
        with patch("ecom_crawler.proxy.discovery._process_candidates", return_value=[]), patch(
            "ecom_crawler.proxy.discovery._config_candidates", return_value=[]
        ):
            instances = discover_instances(
                [
                    ManualInstance(
                        label="ch",
                        controller="http://127.0.0.1:19097",
                        config_path=str(self.config),
                    )
                ]
            )
        self.assertEqual(len(instances), 1)
        instance = instances[0]
        self.assertEqual(instance.label, "ch")
        self.assertEqual(instance.secret, "controller-secret")
        self.assertEqual(instance.mixed_port, 17897)
        self.assertEqual(instance.provider_intervals, {"online-sub1": 86400})
        listeners = {item.name: item for item in instance.listeners}
        self.assertEqual(listeners["crawler-us"].country, "US")
        self.assertEqual(listeners["crawler-us"].bound_group, "美国-LB")
        self.assertEqual(listeners["crawler-eu"].bound_group, "EU-LB")
        self.assertEqual(listeners["crawler-eu"].mapping, "bound")

    def test_manual_candidate_without_config_keeps_secret(self) -> None:
        with patch("ecom_crawler.proxy.discovery._process_candidates", return_value=[]), patch(
            "ecom_crawler.proxy.discovery._config_candidates", return_value=[]
        ):
            instances = discover_instances(
                [
                    ManualInstance(
                        label="manual",
                        controller="http://127.0.0.1:9090",
                        secret="manual-secret",
                    )
                ]
            )
        self.assertEqual(instances[0].secret, "manual-secret")
        self.assertEqual(instances[0].listeners, [])

    def test_discovery_reads_shared_config_once_per_scan(self) -> None:
        manual = ManualInstance(
            label="manual",
            controller="http://127.0.0.1:19097",
            config_path=str(self.config),
        )
        process = SimpleNamespace(
            info={"pid": 123, "name": "mihomo"},
            cmdline=lambda: ["mihomo", "-f", str(self.config)],
        )
        with (
            patch("psutil.process_iter", return_value=[process]),
            patch(
                "ecom_crawler.proxy.discovery._known_config_paths", return_value=[self.config]
            ),
            patch("ecom_crawler.proxy.discovery._read_yaml", wraps=_read_yaml) as read_yaml,
        ):
            first = discover_instances([manual])
            self.assertEqual(len(first), 1)
            self.assertEqual(first[0].label, "manual")
            self.assertEqual(first[0].pid, 123)
            self.assertEqual(first[0].mixed_port, 17897)
            self.assertEqual(read_yaml.call_count, 1)

            self.config.write_text(CONFIG.replace("17897", "17898"), encoding="utf-8")
            second = discover_instances([manual])
            self.assertEqual(second[0].mixed_port, 17898)
            self.assertEqual(read_yaml.call_count, 2)

    def test_non_loopback_manual_entry_is_skipped(self) -> None:
        with patch("ecom_crawler.proxy.discovery._process_candidates", return_value=[]), patch(
            "ecom_crawler.proxy.discovery._config_candidates", return_value=[]
        ):
            instances = discover_instances(
                [ManualInstance(label="bad", controller="http://192.168.1.2:9090")]
            )
        self.assertEqual(instances, [])


if __name__ == "__main__":
    unittest.main()
