from __future__ import annotations

import unittest
from datetime import UTC, datetime, timedelta

from ecom_crawler.proxy.models import (
    ProxyError,
    TrafficSample,
    compute_traffic,
    drift_summary,
    map_listeners,
    mask_download_url,
    mask_proxy_address,
    mask_secret,
    mask_url_credentials,
    node_health,
    normalize_country,
    provider_freshness,
    summarize_group,
    validate_loopback_controller,
    validate_outbound_proxy,
    webshare_group_keys,
    webshare_group_summaries,
    webshare_proxy_model,
)


class CountryGroupingTests(unittest.TestCase):
    def test_normalize_country_aliases(self) -> None:
        self.assertEqual(normalize_country("us"), "US")
        self.assertEqual(normalize_country("uk"), "GB")
        self.assertEqual(normalize_country("Gbr"), "")

    def test_group_keys_include_region_and_single_country(self) -> None:
        self.assertEqual(webshare_group_keys("US"), ("all", "us"))
        self.assertEqual(webshare_group_keys("DE"), ("all", "eu", "de"))
        self.assertEqual(webshare_group_keys("GB"), ("all", "eu", "gb"))
        self.assertEqual(webshare_group_keys("CA"), ("all", "other"))
        self.assertEqual(webshare_group_keys(""), ("all", "other"))

    def test_group_summaries(self) -> None:
        proxies = [
            {"id": "1", "proxy_address": "1.2.3.4", "port": 1, "country_code": "US", "city_name": "A", "asn_name": "X", "valid": True, "last_verification": "2026-12-07T00:00:00Z"},
            {"id": "2", "proxy_address": "1.2.3.5", "port": 2, "country_code": "DE", "city_name": "B", "asn_name": "Y", "valid": True, "last_verification": "2026-12-07T01:00:00Z"},
            {"id": "3", "proxy_address": "1.2.3.6", "port": 3, "country_code": "DE", "city_name": "B", "asn_name": "Y", "valid": False, "last_verification": "2026-12-07T02:00:00Z"},
            {"id": "4", "proxy_address": "1.2.3.7", "port": 4, "country_code": "CA", "city_name": "C", "asn_name": "Z", "valid": True, "last_verification": "2026-12-07T03:00:00Z"},
        ]
        items = [webshare_proxy_model(item) for item in proxies]
        summaries = {item["key"]: item for item in webshare_group_summaries(items)}
        self.assertEqual(summaries["all"]["total"], 4)
        self.assertEqual(summaries["us"]["total"], 1)
        self.assertEqual(summaries["eu"]["total"], 2)
        self.assertEqual(summaries["de"]["total"], 2)
        self.assertEqual(summaries["de"]["valid"], 1)
        self.assertEqual(summaries["other"]["total"], 1)
        self.assertEqual(summaries["gb"]["total"], 0)
        self.assertAlmostEqual(summaries["eu"]["share"], 0.5)


class NodeHealthTests(unittest.TestCase):
    def test_health_distinguishes_untested_from_failed(self) -> None:
        self.assertEqual(node_health({}), "untested")
        self.assertEqual(node_health({"alive": False}), "untested")
        self.assertEqual(node_health({"alive": True}), "alive")
        self.assertEqual(node_health({"history": [{"delay": 123}]}), "alive")
        self.assertEqual(node_health({"history": [{"delay": 0}]}), "failed")

    def test_summarize_group_counts_members(self) -> None:
        nodes = {
            "a": {"history": [{"delay": 10}]},
            "b": {"history": [{"delay": 0}]},
            "c": {},
        }
        group = {"type": "Selector", "now": "a", "all": ["a", "b", "c", "missing"]}
        summary = summarize_group("G", group, nodes)
        self.assertEqual(summary["alive_count"], 1)
        self.assertEqual(summary["failed_count"], 1)
        self.assertEqual(summary["untested_count"], 1)
        self.assertEqual(summary["member_count"], 4)
        self.assertEqual(summary["now"], "a")
        self.assertEqual(summary["members"][0]["name"], "a")


class ListenerTests(unittest.TestCase):
    def test_listener_mapping_uses_explicit_proxy_then_in_name(self) -> None:
        listeners = [
            {"name": "crawler-us", "port": 17211, "type": "mixed"},
            {"name": "crawler-eu", "port": 17210, "type": "mixed", "proxy": "EU-LB"},
            {"name": "crawler-all", "port": 17200, "type": "mixed"},
        ]
        rules = [
            "RULE-SET,private_domain,DIRECT",
            "IN-NAME,crawler-us,美国-LB",
            "IN-NAME,crawler-eu,EU-LB",
        ]
        mapped = {item["name"]: item for item in map_listeners(listeners, rules)}
        self.assertEqual(mapped["crawler-us"]["bound_group"], "美国-LB")
        self.assertEqual(mapped["crawler-us"]["mapping"], "rule")
        self.assertEqual(mapped["crawler-us"]["country"], "US")
        self.assertEqual(mapped["crawler-eu"]["bound_group"], "EU-LB")
        self.assertEqual(mapped["crawler-eu"]["mapping"], "bound")
        self.assertEqual(mapped["crawler-eu"]["country"], "EU")
        self.assertIsNone(mapped["crawler-all"]["bound_group"])
        self.assertEqual(mapped["crawler-all"]["mapping"], "rules")
        self.assertEqual(mapped["crawler-all"]["country"], "")


class MaskingTests(unittest.TestCase):
    def test_masks(self) -> None:
        self.assertEqual(mask_secret("abcdefgh"), "****efgh")
        self.assertEqual(mask_secret("abc"), "****")
        self.assertEqual(mask_proxy_address("98.159.38.68"), "98.159.*.*")
        self.assertEqual(mask_proxy_address("2001:db8::1"), "2001:db8:***")
        self.assertEqual(mask_url_credentials("http://u:p@127.0.0.1:7897"), "http://***@127.0.0.1:7897")
        self.assertEqual(
            mask_download_url("https://proxy.webshare.io/api/v2/proxy/list/download/token/-/any/username/direct/-/?plan_id=1"),
            "https://proxy.webshare.io/api/v2/proxy/list/download/***",
        )


class ControllerValidationTests(unittest.TestCase):
    def test_accepts_loopback(self) -> None:
        self.assertEqual(validate_loopback_controller("127.0.0.1:9097"), "http://127.0.0.1:9097")
        self.assertEqual(validate_loopback_controller("http://localhost:9090"), "http://localhost:9090")
        self.assertEqual(validate_loopback_controller("http://127.8.0.1:1"), "http://127.8.0.1:1")

    def test_rejects_non_loopback_and_unix(self) -> None:
        for value in ("http://192.168.1.10:9090", "unix:/tmp/mihomo.sock", "http://u:p@127.0.0.1:9090", "http://127.0.0.1"):
            with self.assertRaises(ProxyError):
                validate_loopback_controller(value)

    def test_outbound_proxy_validation(self) -> None:
        self.assertEqual(validate_outbound_proxy(""), "")
        self.assertEqual(
            validate_outbound_proxy("http://127.0.0.1:7897"),
            "http://127.0.0.1:7897",
        )
        self.assertEqual(
            validate_outbound_proxy("socks5://127.0.0.1:7897"),
            "socks5://127.0.0.1:7897",
        )
        for value in ("ftp://127.0.0.1:7897", "http://u:p@127.0.0.1:7897", "http://127.0.0.1:7897?x=1"):
            with self.assertRaises(ProxyError):
                validate_outbound_proxy(value)


class TrafficTests(unittest.TestCase):
    def test_rates(self) -> None:
        start = datetime(2026, 12, 7, tzinfo=UTC)
        previous = TrafficSample(start, 1000, 500)
        current = TrafficSample(start + timedelta(seconds=5), 1500, 600)
        result = compute_traffic(previous, current)
        self.assertEqual(result["download_rate"], 100.0)
        self.assertEqual(result["upload_rate"], 20.0)

    def test_missing_or_reset_counter(self) -> None:
        start = datetime(2026, 12, 7, tzinfo=UTC)
        current = TrafficSample(start, 100, 10)
        self.assertIsNone(compute_traffic(None, current)["download_rate"])
        reset = TrafficSample(start + timedelta(seconds=5), 1, 1)
        self.assertIsNone(compute_traffic(TrafficSample(start, 100, 10), reset)["download_rate"])


class WebshareMiscTests(unittest.TestCase):
    def test_provider_freshness(self) -> None:
        now = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
        self.assertEqual(provider_freshness("2026-12-07T11:00:00Z", 3600, now), "fresh")
        self.assertEqual(provider_freshness("2026-12-07T09:00:00Z", 3600, now), "stale")
        self.assertEqual(provider_freshness("0001-01-01T00:00:00Z", 3600, now), "unknown")
        self.assertEqual(provider_freshness("1700000000", 3600, now), "stale")

    def test_drift_summary(self) -> None:
        instance = [{"server": "1.1.1.1", "port": 1}, {"server": "1.1.1.2", "port": 2}]
        pool = [
            {"raw_address": "1.1.1.1", "port": 1},
            {"raw_address": "1.1.1.3", "port": 3},
        ]
        result = drift_summary(instance, pool)
        self.assertEqual(result["instance_count"], 2)
        self.assertEqual(result["pool_count"], 2)
        self.assertEqual(result["missing_in_instance_count"], 1)
        self.assertEqual(result["missing_in_pool_count"], 1)
        self.assertEqual(result["missing_in_instance"][0]["address"], "1.1.*.*")


if __name__ == "__main__":
    unittest.main()
