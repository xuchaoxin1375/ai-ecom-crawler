from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ecom_crawler.runtime.request_log import (
    RequestFilter,
    RequestFilterError,
    parse_request_filters,
    read_request_page,
    request_log_etag,
    request_log_fingerprint,
)


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


def request_row(
    second: int,
    *,
    url: str | None = None,
    status: int = 200,
    attempt: int = 1,
    error: str | None = None,
    **extra: object,
) -> dict:
    payload = {
        "ts": f"2026-11-29T08:00:{second:02d}.123Z",
        "attempt": attempt,
        "engine": "static",
        "item_type": "product",
        "url": url or f"https://www.example-shop.test/produit/ref-{second}",
        "status": status,
        "duration_ms": 12.3,
        "bytes": 1024,
    }
    if error is not None:
        payload["error"] = error
    payload.update(extra)
    return payload


class RequestLogTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.path = self.root / "requests.ndjson"

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_first_page_is_newest_first(self) -> None:
        write_jsonl(self.path, [request_row(second) for second in range(5)])

        page = read_request_page(self.path, limit=2)

        self.assertTrue(page["available"])
        self.assertIsNone(page["reason"])
        self.assertEqual(page["total"], 5)
        self.assertEqual([item["seq"] for item in page["items"]], [4, 3])
        self.assertEqual(page["items"][0]["ts"], "2026-11-29T08:00:04.123Z")
        self.assertFalse(page["truncated"])
        self.assertEqual(
            page["quick_counts"],
            {"errors": 0, "retry": 0, "rate_limited": 0},
        )

    def test_deeper_pages_collect_the_target_range(self) -> None:
        write_jsonl(self.path, [request_row(second) for second in range(5)])

        middle = read_request_page(self.path, limit=2, offset=2)
        oldest = read_request_page(self.path, limit=2, offset=4)
        beyond = read_request_page(self.path, limit=2, offset=5)

        self.assertEqual([item["seq"] for item in middle["items"]], [2, 1])
        self.assertEqual([item["seq"] for item in oldest["items"]], [0])
        self.assertEqual(beyond["items"], [])
        self.assertEqual(beyond["total"], 5)

    def test_filters_and_search(self) -> None:
        write_jsonl(
            self.path,
            [
                request_row(0, url="https://shop.test/api/catalog", attempt=2),
                request_row(1, status=429, attempt=3, error="rate limited"),
                request_row(2, status=500, error="server exploded"),
                request_row(3, status=0, error="timeout after 30s"),
                request_row(4, status=404, url="https://shop.test/missing"),
                request_row(5, url="https://shop.test/api/products", attempt=1),
            ],
        )

        errors = read_request_page(self.path, level="errors")
        retries = read_request_page(self.path, level="retry")
        rate_limited = read_request_page(self.path, level="429")
        timeouts = read_request_page(self.path, query="TIMEOUT")
        api_urls = read_request_page(self.path, query="/API/")

        self.assertEqual(errors["total"], 4)
        self.assertEqual({item["status"] for item in errors["items"]}, {0, 404, 429, 500})
        self.assertEqual(retries["total"], 2)
        self.assertEqual([item["attempt"] for item in retries["items"]], [3, 2])
        self.assertEqual(rate_limited["total"], 1)
        self.assertEqual(rate_limited["items"][0]["status"], 429)
        self.assertEqual(timeouts["total"], 1)
        self.assertEqual(timeouts["items"][0]["error"], "timeout after 30s")
        self.assertEqual(api_urls["total"], 2)

    def test_legacy_empty_and_truncated_marker(self) -> None:
        legacy = read_request_page(self.path)
        self.assertFalse(legacy["available"])
        self.assertEqual(legacy["reason"], "legacy")
        self.assertEqual(legacy["total"], 0)
        self.assertEqual(legacy["items"], [])
        self.assertIsNone(legacy["quick_counts"])

        self.path.write_text("", encoding="utf-8")
        empty = read_request_page(self.path)
        self.assertFalse(empty["available"])
        self.assertEqual(empty["reason"], "empty")

        write_jsonl(
            self.path,
            [{"ts": "2026-11-29T08:00:00.000Z", "event": "truncated", "reason": "bytes"}],
        )
        marked = read_request_page(self.path)
        self.assertFalse(marked["available"])
        self.assertEqual(marked["reason"], "empty")
        self.assertTrue(marked["truncated"])
        self.assertEqual(marked["truncated_reason"], "bytes")

    def test_malformed_lines_are_skipped_and_reported(self) -> None:
        lines = [
            json.dumps(request_row(0)),
            "{not json",
            json.dumps(["not", "an", "object"]),
            json.dumps({"url": "https://shop.test/no-ts"}),
            json.dumps({"ts": "not-a-time", "url": "https://shop.test/bad-ts"}),
            json.dumps({"ts": "2026-11-29T08:00:01.000Z"}),
            "",
            json.dumps({"ts": "2026-11-29T08:00:02.000Z", "event": "truncated", "reason": "records"}),
        ]
        self.path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        page = read_request_page(self.path, limit=10)

        self.assertEqual(page["total"], 1)
        self.assertEqual(page["items"][0]["seq"], 0)
        self.assertEqual(page["skipped_lines"], 5)
        self.assertTrue(page["truncated"])
        self.assertEqual(page["truncated_reason"], "records")
        self.assertTrue(page["available"])

    def test_fields_are_normalized(self) -> None:
        write_jsonl(
            self.path,
            [
                {
                    "ts": "2026-11-29T16:00:00+08:00",
                    "attempt": 0,
                    "engine": "",
                    "url": "  https://shop.test/item  ",
                    "status": "429",
                    "duration_ms": 12.345,
                    "bytes": -5,
                    "error": "   ",
                    "retry_after": "2.5",
                }
            ],
        )

        item = read_request_page(self.path)["items"][0]

        self.assertEqual(item["ts"], "2026-11-29T08:00:00.000Z")
        self.assertEqual(item["attempt"], 1)
        self.assertEqual(item["engine"], "unknown")
        self.assertIsNone(item["item_type"])
        self.assertEqual(item["url"], "https://shop.test/item")
        self.assertEqual(item["status"], 429)
        self.assertEqual(item["duration_ms"], 12.3)
        self.assertEqual(item["bytes"], 0)
        self.assertIsNone(item["error"])
        self.assertEqual(item["retry_after"], 2.5)

    def test_parse_request_filters_valid(self) -> None:
        filters = parse_request_filters(
            json.dumps(
                [
                    {"field": "status", "operator": "is_error"},
                    {"field": "duration_ms", "operator": "gte", "value": 1000},
                    {"field": "error", "operator": "exists"},
                ]
            )
        )

        self.assertEqual([item.field for item in filters], ["status", "duration_ms", "error"])
        self.assertEqual(filters[0].value, None)
        self.assertEqual(filters[1].value, 1000.0)
        self.assertEqual(filters[2].operator, "exists")

    def test_parse_request_filters_rejects_invalid_input(self) -> None:
        invalid = [
            "{",
            "{}",
            '[{"field":"missing","operator":"eq","value":"x"}]',
            '[{"field":"status","operator":"contains","value":"x"}]',
            '[{"field":"status","operator":"gte"}]',
            '[{"field":"status","operator":"gte","value":"abc"}]',
            '[{"field":"url","operator":"contains"}]',
            '[{"field":"status","operator":"is_error","value":"x"}]',
            json.dumps(
                [{"field": "status", "operator": "is_error"}] * 13
            ),
        ]
        for raw in invalid:
            with self.subTest(raw=raw[:60]), self.assertRaises(RequestFilterError):
                parse_request_filters(raw)

    def test_structured_filters_and_match_modes(self) -> None:
        write_jsonl(
            self.path,
            [
                request_row(0, status=200, url="https://shop.test/item/0", duration_ms=100),
                request_row(
                    1,
                    status=429,
                    engine="browser",
                    url="https://shop.test/api/1",
                    duration_ms=500,
                    error="rate limited",
                ),
                request_row(
                    2,
                    status=500,
                    engine="stealth",
                    url="https://shop.test/api/2",
                    duration_ms=1200,
                    error="server exploded",
                ),
                request_row(
                    3,
                    status=0,
                    url="https://shop.test/item/3",
                    duration_ms=900,
                    error="timeout",
                ),
                request_row(
                    4,
                    status=404,
                    engine="browser",
                    url="https://shop.test/api/4",
                    duration_ms=50,
                ),
            ],
        )

        errors = read_request_page(
            self.path,
            filters=[RequestFilter("status", "is_error")],
            limit=10,
        )
        high = read_request_page(
            self.path,
            filters=[RequestFilter("status", "gte", 500)],
            limit=10,
        )
        api = read_request_page(
            self.path,
            filters=[RequestFilter("url", "contains", "/API/")],
            limit=10,
        )
        any_match = read_request_page(
            self.path,
            filters=[
                RequestFilter("status", "eq", 429),
                RequestFilter("engine", "eq", "stealth"),
            ],
            match="any",
            limit=10,
        )
        all_match = read_request_page(
            self.path,
            filters=[
                RequestFilter("status", "gte", 400),
                RequestFilter("engine", "eq", "browser"),
            ],
            match="all",
            limit=10,
        )
        with_error = read_request_page(
            self.path,
            filters=[RequestFilter("error", "exists")],
            limit=10,
        )
        without_error = read_request_page(
            self.path,
            filters=[RequestFilter("error", "not_exists")],
            limit=10,
        )
        starts = read_request_page(
            self.path,
            filters=[RequestFilter("url", "starts_with", "https://shop.test/api")],
            limit=10,
        )
        ends = read_request_page(
            self.path,
            filters=[RequestFilter("url", "ends_with", "/4")],
            limit=10,
        )

        self.assertEqual(errors["total"], 4)
        self.assertEqual(
            errors["quick_counts"],
            {"errors": 4, "retry": 0, "rate_limited": 1},
        )
        self.assertEqual(high["total"], 1)
        self.assertEqual(api["total"], 3)
        self.assertEqual(any_match["total"], 2)
        self.assertEqual(all_match["total"], 2)
        self.assertEqual(with_error["total"], 3)
        self.assertEqual(without_error["total"], 2)
        self.assertEqual(starts["total"], 3)
        self.assertEqual(ends["total"], 1)

        page = read_request_page(
            self.path,
            filters=[RequestFilter("status", "gte", 400)],
            limit=1,
            offset=1,
        )
        self.assertEqual(page["total"], 3)
        self.assertEqual([item["seq"] for item in page["items"]], [2])

    def test_invalid_parameters_raise(self) -> None:
        with self.assertRaises(ValueError):
            read_request_page(self.path, limit=0)
        with self.assertRaises(ValueError):
            read_request_page(self.path, limit=201)
        with self.assertRaises(ValueError):
            read_request_page(self.path, offset=-1)
        with self.assertRaises(ValueError):
            read_request_page(self.path, level="warnings")
        with self.assertRaises(ValueError):
            read_request_page(self.path, match="none")

    def test_fingerprint_tracks_file_query_and_state(self) -> None:
        write_jsonl(self.path, [request_row(0)])
        first = request_log_fingerprint(
            self.path,
            limit=50,
            offset=0,
            level="all",
            query=None,
            state="RUNNING",
            updated_at="2026-11-29T08:00:00Z",
        )
        self.assertTrue(request_log_etag(first).startswith('"'))

        same = request_log_fingerprint(
            self.path,
            limit=50,
            offset=0,
            level="all",
            query=None,
            state="RUNNING",
            updated_at="2026-11-29T08:00:00Z",
        )
        self.assertEqual(first, same)

        write_jsonl(self.path, [request_row(0), request_row(1)])
        appended = request_log_fingerprint(
            self.path,
            limit=50,
            offset=0,
            level="all",
            query=None,
            state="RUNNING",
            updated_at="2026-11-29T08:00:00Z",
        )
        self.assertNotEqual(first, appended)

        filtered = request_log_fingerprint(
            self.path,
            limit=50,
            offset=0,
            level="all",
            query=None,
            filters='[{"field":"status","operator":"is_error"}]',
            match="all",
            state="FINISHED",
            updated_at="2026-11-29T08:01:00Z",
        )
        self.assertNotEqual(appended, filtered)


if __name__ == "__main__":
    unittest.main()
