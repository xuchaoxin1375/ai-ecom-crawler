from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

from ecom_crawler.runtime.fetcher import UnsupportedAdvanceError, normalize_engine
from ecom_crawler.runtime.models import Task
from ecom_crawler.runtime.stealth import StealthConfig, StealthFetcher
from ecom_crawler.runtime.worker import _browser_headless_override, _make_browser, _make_stealth


class FakeSession:
    def __init__(self, response: Any) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []
        self.closed = False
        self.context = SimpleNamespace(request=FakeRequest())

    def fetch(self, url: str, **kwargs: Any) -> Any:
        self.calls.append({"url": url, **kwargs})
        return self.response

    def close(self) -> None:
        self.closed = True


class FakeRequest:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> Any:
        self.calls.append({"url": url, **kwargs})
        return SimpleNamespace(
            status=200,
            url=url,
            headers={"content-type": "application/gzip"},
            body=lambda: b"\x1f\x8bcompressed",
        )


class StealthConfigTests(unittest.TestCase):
    def test_default_engine_has_challenge_floor(self) -> None:
        config = StealthConfig.from_fetch({"timeout_ms": 45000, "browser": {}})
        self.assertEqual(config.timeout_ms, 240_000)
        self.assertEqual(config.challenge_wait_ms, 180_000)
        self.assertEqual(config.profile_name, "stealth-profile")
        self.assertTrue(config.solve_cloudflare)

    def test_profile_and_wait_options_are_namespaced(self) -> None:
        config = StealthConfig.from_fetch(
            {
                "timeout_ms": 300000,
                "browser": {
                    "profile_name": "parts",
                    "wait_selector": "main",
                    "wait_selector_state": "visible",
                    "wait_ms": 250,
                    "network_idle": True,
                    "disable_resources": True,
                },
            }
        )
        self.assertEqual(config.timeout_ms, 300_000)
        self.assertEqual(config.profile_name, "stealth-parts")
        self.assertEqual(config.wait_selector, "main")
        self.assertEqual(config.wait_selector_state, "visible")
        self.assertEqual(config.wait_ms, 250)
        self.assertTrue(config.network_idle)
        self.assertTrue(config.disable_resources)

    def test_engine_name_is_normalized(self) -> None:
        self.assertEqual(normalize_engine("stealth"), "stealth")


class BrowserAssistTests(unittest.TestCase):
    def _context(
        self, value: object, *, engine: str, rule_headless: bool = True
    ) -> Any:
        rule = SimpleNamespace(
            fetch={
                "default_engine": engine,
                "timeout_ms": 45000,
                "retry": {"max_attempts": 2, "backoff_ms": 1000},
                "browser": {"headless": rule_headless},
            },
        )
        task = Task(
            task_id="task-assist",
            plan_id="fixture",
            plan_version="1",
            task_type="product",
            input={} if value is None else {"browser_assist": value},
            limits={},
        )
        return SimpleNamespace(
            rule=rule,
            task=task,
            store=mock.Mock(),
            out_root=Path(tempfile.gettempdir()),
            proxy=None,
            lease=SimpleNamespace(token=1),
            limiter=None,
        )

    def test_override_only_applies_to_explicit_boolean(self) -> None:
        self.assertFalse(
            _browser_headless_override(
                self._context(True, engine="stealth"), engine="stealth"
            )
        )
        self.assertIsNone(
            _browser_headless_override(
                self._context(True, engine="browser"), engine="browser"
            )
        )
        self.assertTrue(
            _browser_headless_override(
                self._context(False, engine="stealth"), engine="stealth"
            )
        )
        self.assertIsNone(
            _browser_headless_override(
                self._context(None, engine="stealth"), engine="stealth"
            )
        )

    def test_stealth_engine_applies_headful_permission(self) -> None:
        headful = _make_stealth(self._context(True, engine="stealth"))
        headless = _make_stealth(self._context(False, engine="stealth"))
        follow_rule = _make_stealth(self._context(None, engine="stealth"))
        self.assertFalse(headful.config.headless)
        self.assertTrue(headless.config.headless)
        self.assertTrue(follow_rule.config.headless)

    def test_browser_engine_keeps_rule_mode_when_allowed(self) -> None:
        allowed = _make_browser(self._context(True, engine="browser"))
        forced = _make_browser(self._context(False, engine="browser"))
        self.assertTrue(allowed.config.launch.headless)
        self.assertTrue(forced.config.launch.headless)

    def test_browser_engine_can_explicitly_request_headful(self) -> None:
        headful = _make_browser(
            self._context(True, engine="browser", rule_headless=False)
        )
        forbidden = _make_browser(
            self._context(False, engine="browser", rule_headless=False)
        )
        self.assertFalse(headful.config.launch.headless)
        self.assertTrue(forbidden.config.launch.headless)


class ScraplingExecutableEnvTests(unittest.TestCase):
    def test_executable_path_is_exposed_to_scrapling_and_restored(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        seen: dict[str, Any] = {}

        class FakeStealthySession:
            def __init__(self, **kwargs: Any) -> None:
                seen.update(kwargs)
                seen["env"] = os.environ.get("SCRAPLING_EXECUTABLE_PATH")

            def start(self) -> None:
                seen["started"] = True

            def fetch(self, url: str, **kwargs: Any) -> Any:
                raise AssertionError("fetch is not expected in this test")

            def close(self) -> None:
                seen["closed"] = True

        fetcher = StealthFetcher(
            mock.Mock(),
            task_id="task-executable",
            out_root=root,
            config=StealthConfig(executable_path="C:/browser/msedge.exe"),
        )
        with mock.patch.dict(
            os.environ, {"SCRAPLING_EXECUTABLE_PATH": "C:/browser/chrome.exe"}
        ):
            with mock.patch(
                "scrapling.fetchers.StealthySession", FakeStealthySession
            ):
                fetcher._ensure_started()
            self.assertEqual(
                os.environ["SCRAPLING_EXECUTABLE_PATH"], "C:/browser/chrome.exe"
            )
        self.assertEqual(seen["env"], "C:/browser/msedge.exe")
        self.assertNotIn("executable_path", seen)
        self.assertTrue(seen["started"])
        fetcher.close()
        self.assertTrue(seen["closed"])


class StealthFetcherTests(unittest.TestCase):
    def _fetcher(
        self, response: Any, *, timeout_ms: int = 240_000
    ) -> tuple[StealthFetcher, FakeSession, Path]:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        session = FakeSession(response)
        fetcher = StealthFetcher(
            mock.Mock(),
            task_id="task-1",
            out_root=root,
            config=StealthConfig(timeout_ms=timeout_ms),
            session=session,
            started=True,
        )
        return fetcher, session, root

    def test_get_maps_response_and_uses_challenge_options(self) -> None:
        response = SimpleNamespace(
            status=200,
            url="https://example.test/p/1",
            body=b"<html><title>Product one</title><body>ok</body></html>",
            headers={"content-type": "text/html; charset=utf-8"},
        )
        fetcher, session, _ = self._fetcher(response)
        result = fetcher.get("https://example.test/p/1")
        self.assertEqual(result.status, 200)
        self.assertIn(b"Product one", result.body)
        self.assertFalse(result.meta["challenge_suspected"])
        self.assertEqual(result.meta["engine"], "stealth")
        self.assertIsInstance(result.meta["duration_ms"], float)
        self.assertGreaterEqual(result.meta["duration_ms"], 0.0)
        self.assertEqual(session.calls[0]["solve_cloudflare"], True)
        self.assertEqual(session.calls[0]["timeout"], 240_000)
        self.assertEqual(fetcher.requests, 1)
        self.assertIn("stealth", fetcher.describe()["engines_used"])

    def test_gzipped_sitemap_warms_origin_then_uses_context_request(self) -> None:
        response = SimpleNamespace(
            status=200,
            url="https://example.test/",
            body=b"<html></html>",
            headers={},
        )
        fetcher, session, _ = self._fetcher(response)
        result = fetcher.get("https://example.test/sitemap.xml.gz")
        self.assertEqual(result.status, 200)
        self.assertEqual(result.body, b"\x1f\x8bcompressed")
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(session.calls[0]["url"], "https://example.test/")
        self.assertEqual(
            session.context.request.calls[0]["url"],
            "https://example.test/sitemap.xml.gz",
        )

    def test_sitemap_index_uses_page_then_children_use_context(self) -> None:
        response = SimpleNamespace(
            status=200,
            url="https://example.test/sitemap.xml",
            body=b"<sitemapindex><sitemap><loc>child</loc></sitemap></sitemapindex>",
            headers={"content-type": "text/xml"},
        )
        fetcher, session, _ = self._fetcher(response)
        index = fetcher.get("https://example.test/sitemap.xml")
        self.assertEqual(index.status, 200)
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(session.context.request.calls, [])
        child = fetcher.get("https://example.test/products.xml.gz")
        self.assertEqual(child.body, b"\x1f\x8bcompressed")
        self.assertEqual(len(session.calls), 1)
        self.assertEqual(
            session.context.request.calls[0]["url"],
            "https://example.test/products.xml.gz",
        )

    def test_challenge_title_marks_the_result(self) -> None:
        response = SimpleNamespace(
            status=403,
            url="https://example.test/",
            body=b"<html><title>Just a moment...</title></html>",
            headers={},
        )
        fetcher, _, _ = self._fetcher(response)
        result = fetcher.get("https://example.test/")
        self.assertTrue(result.meta["challenge_suspected"])
        self.assertEqual(result.meta["challenge_title"], "Just a moment...")

    def test_localized_challenge_title_marks_the_result(self) -> None:
        response = SimpleNamespace(
            status=403,
            url="https://example.test/",
            body="<html><title>Nur einen Moment…</title></html>".encode(),
            headers={"cf-mitigated": "challenge"},
        )
        fetcher, _, _ = self._fetcher(response)
        result = fetcher.get("https://example.test/")
        self.assertTrue(result.meta["challenge_suspected"])
        self.assertEqual(result.meta["challenge_title"], "Nur einen Moment…")

    def test_cf_mitigated_header_marks_the_result(self) -> None:
        response = SimpleNamespace(
            status=403,
            url="https://example.test/",
            body=b"<html><title>Untranslated interstitial</title></html>",
            headers={"cf-mitigated": "challenge"},
        )
        fetcher, _, _ = self._fetcher(response)
        result = fetcher.get("https://example.test/")
        self.assertTrue(result.meta["challenge_suspected"])

    def test_challenge_wait_raises_request_ceiling(self) -> None:
        response = SimpleNamespace(status=200, url="", body=b"", headers={})
        fetcher, _, _ = self._fetcher(response)
        fetcher.config = StealthConfig(
            timeout_ms=240_000, challenge_wait_ms=300_000
        )
        self.assertEqual(fetcher._request_timeout_ms(), 360_000)
        self.assertEqual(fetcher._fetch_options()["timeout"], 360_000)

    def test_listing_actions_are_not_supported(self) -> None:
        response = SimpleNamespace(status=200, url="", body=b"", headers={})
        fetcher, _, _ = self._fetcher(response)
        with self.assertRaises(UnsupportedAdvanceError):
            fetcher.get_listing(
                "https://example.test/",
                advance={"type": "load_more"},
            )

    def test_close_releases_session(self) -> None:
        response = SimpleNamespace(status=200, url="", body=b"", headers={})
        fetcher, session, _ = self._fetcher(response)
        fetcher.close()
        self.assertTrue(session.closed)
        self.assertIsNone(fetcher._session)
        self.assertFalse(fetcher.describe()["browser_launched"])


if __name__ == "__main__":
    unittest.main()
