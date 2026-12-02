from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from ecom_crawler.runtime.models import Task
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n",
        encoding="utf-8",
    )


class TaskRequestsApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "tasks"
        self.store = TaskStore(self.db_path)
        self.store.create_task(
            Task(
                task_id="task-1",
                plan_id="fixture",
                plan_version="1",
                task_type="product",
                state="FINISHED",
                outcome="COMPLETED",
                started_at="2026-11-29T08:00:00Z",
                finished_at="2026-11-29T08:05:00Z",
                counters={"run_seconds": 300},
                limits={"max_products": 10, "max_requests": 20},
            )
        )
        task_dir = self.out_root / "task-1"
        task_dir.mkdir(parents=True)
        write_jsonl(
            task_dir / "requests.ndjson",
            [
                {
                    "ts": "2026-11-29T08:00:01.000Z",
                    "attempt": 1,
                    "engine": "static",
                    "item_type": "product",
                    "url": "https://shop.test/item/1",
                    "status": 200,
                    "duration_ms": 120.5,
                    "bytes": 1024,
                },
                {
                    "ts": "2026-11-29T08:00:02.000Z",
                    "attempt": 2,
                    "engine": "browser",
                    "url": "https://shop.test/item/1",
                    "status": 429,
                    "duration_ms": 80.0,
                    "bytes": 0,
                    "error": "rate limited",
                    "retry_after": 3,
                },
                {
                    "ts": "2026-11-29T08:00:03.000Z",
                    "attempt": 1,
                    "engine": "stealth",
                    "url": "https://shop.test/item/2",
                    "status": 500,
                    "duration_ms": 30.0,
                    "bytes": 0,
                    "error": "server exploded",
                },
                {
                    "ts": "2026-11-29T08:00:04.000Z",
                    "attempt": 1,
                    "engine": "static",
                    "url": "https://shop.test/item/3",
                    "status": 0,
                    "duration_ms": 500.0,
                    "bytes": 0,
                    "error": "timeout",
                },
            ],
        )
        write_jsonl(
            task_dir / "events.ndjson",
            [
                {
                    "ts": "2026-11-29T08:00:01Z",
                    "event": "item_finished",
                    "url": "https://shop.test/item/1",
                    "state": "DONE",
                },
                {
                    "ts": "2026-11-29T08:00:03Z",
                    "event": "item_finished",
                    "url": "https://shop.test/item/2",
                    "state": "FAILED",
                },
                {
                    "ts": "2026-11-29T08:00:04Z",
                    "event": "item_finished",
                    "url": "https://shop.test/item/3",
                    "state": "FAILED",
                },
            ],
        )
        self.client = TestClient(
            create_app(self.db_path, self.out_root, None),
            headers=CLIENT_HEADERS,
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_returns_newest_first_page_and_headers(self) -> None:
        response = self.client.get("/api/tasks/task-1/requests")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["task_id"], "task-1")
        self.assertEqual(payload["state"], "FINISHED")
        self.assertFalse(payload["live"])
        self.assertTrue(payload["available"])
        self.assertIsNone(payload["reason"])
        self.assertEqual(payload["total"], 4)
        self.assertEqual(
            payload["quick_counts"],
            {"errors": 3, "retry": 1, "rate_limited": 1},
        )
        self.assertEqual(payload["limit"], 50)
        self.assertEqual(payload["offset"], 0)
        self.assertEqual(
            [item["seq"] for item in payload["items"]],
            [3, 2, 1, 0],
        )
        self.assertEqual(payload["items"][0]["status"], 0)
        self.assertEqual(payload["items"][1]["error"], "server exploded")
        self.assertEqual(payload["items"][2]["retry_after"], 3)
        self.assertTrue(response.headers["ETag"].startswith('"'))
        self.assertEqual(response.headers["Cache-Control"], "private, max-age=15")

    def test_returns_oldest_first_page_in_ascending_order(self) -> None:
        response = self.client.get(
            "/api/tasks/task-1/requests",
            params={"order": "asc", "limit": 2},
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["order"], "asc")
        self.assertEqual([item["seq"] for item in payload["items"]], [0, 1])
        self.assertEqual(payload["total"], 4)

        second = self.client.get(
            "/api/tasks/task-1/requests",
            params={"order": "asc", "limit": 2, "offset": 2},
        ).json()
        self.assertEqual([item["seq"] for item in second["items"]], [2, 3])

        newest = self.client.get("/api/tasks/task-1/requests")
        self.assertNotEqual(response.headers["ETag"], newest.headers["ETag"])

        invalid = self.client.get(
            "/api/tasks/task-1/requests",
            params={"order": "sideways"},
        )
        self.assertEqual(invalid.status_code, 422)

    def test_event_history_enriches_old_item_finished_events(self) -> None:
        response = self.client.get("/api/tasks/task-1/events/history")

        self.assertEqual(response.status_code, 200)
        items = {item["url"]: item for item in response.json()["items"]}
        first = items["https://shop.test/item/1"]
        self.assertEqual(first["http_status"], 200)
        self.assertEqual(first["engine"], "static")
        self.assertEqual(first["duration_ms"], 120.5)
        second = items["https://shop.test/item/2"]
        self.assertEqual(second["http_status"], 500)
        self.assertEqual(second["engine"], "stealth")
        third = items["https://shop.test/item/3"]
        self.assertEqual(third["http_status"], 0)
        self.assertEqual(third["engine"], "static")

    def test_filters_pagination_and_search(self) -> None:
        errors = self.client.get(
            "/api/tasks/task-1/requests",
            params={"level": "errors"},
        ).json()
        self.assertEqual(errors["total"], 3)

        retries = self.client.get(
            "/api/tasks/task-1/requests",
            params={"level": "retry"},
        ).json()
        self.assertEqual(retries["total"], 1)
        self.assertEqual(retries["items"][0]["attempt"], 2)

        rate_limited = self.client.get(
            "/api/tasks/task-1/requests",
            params={"level": "429"},
        ).json()
        self.assertEqual(rate_limited["total"], 1)
        self.assertEqual(rate_limited["items"][0]["retry_after"], 3)

        searched = self.client.get(
            "/api/tasks/task-1/requests",
            params={"q": "ITEM/1"},
        ).json()
        self.assertEqual(searched["total"], 2)

        page = self.client.get(
            "/api/tasks/task-1/requests",
            params={"limit": 2, "offset": 2},
        ).json()
        self.assertEqual([item["seq"] for item in page["items"]], [1, 0])
        self.assertEqual(page["total"], 4)

    def test_legacy_and_not_started_runs(self) -> None:
        (self.out_root / "task-1" / "requests.ndjson").unlink()
        legacy = self.client.get("/api/tasks/task-1/requests").json()
        self.assertFalse(legacy["available"])
        self.assertEqual(legacy["reason"], "legacy")
        self.assertEqual(legacy["total"], 0)
        self.assertEqual(legacy["items"], [])

        self.store.create_task(
            Task(
                task_id="task-2",
                plan_id="fixture",
                plan_version="1",
                task_type="product",
                state="QUEUED",
            )
        )
        queued = self.client.get("/api/tasks/task-2/requests").json()
        self.assertFalse(queued["available"])
        self.assertEqual(queued["reason"], "not_started")

    def test_running_task_uses_no_store(self) -> None:
        self.store.create_task(
            Task(
                task_id="task-3",
                plan_id="fixture",
                plan_version="1",
                task_type="product",
                state="RUNNING",
                started_at="2026-11-29T08:00:00Z",
            )
        )
        task_dir = self.out_root / "task-3"
        task_dir.mkdir(parents=True)
        write_jsonl(task_dir / "requests.ndjson", [])

        response = self.client.get("/api/tasks/task-3/requests")

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["live"])
        self.assertFalse(payload["available"])
        self.assertEqual(payload["reason"], "empty")
        self.assertEqual(response.headers["Cache-Control"], "no-store")

    def test_conditional_request_and_validation(self) -> None:
        first = self.client.get("/api/tasks/task-1/requests")
        etag = first.headers["ETag"]
        cached = self.client.get(
            "/api/tasks/task-1/requests",
            headers={"If-None-Match": etag},
        )
        self.assertEqual(cached.status_code, 304)
        self.assertEqual(cached.content, b"")

        invalid = self.client.get(
            "/api/tasks/task-1/requests",
            params={"limit": 0},
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "VALIDATION_ERROR")

        unknown_level = self.client.get(
            "/api/tasks/task-1/requests",
            params={"level": "warnings"},
        )
        self.assertEqual(unknown_level.status_code, 422)

    def test_structured_filters_and_invalid_filter(self) -> None:
        errors = self.client.get(
            "/api/tasks/task-1/requests",
            params={
                "filter": json.dumps(
                    [{"field": "status", "operator": "is_error"}]
                )
            },
        )
        self.assertEqual(errors.status_code, 200)
        self.assertEqual(errors.json()["total"], 3)

        any_match = self.client.get(
            "/api/tasks/task-1/requests",
            params={
                "filter": json.dumps(
                    [
                        {"field": "status", "operator": "eq", "value": 500},
                        {"field": "engine", "operator": "eq", "value": "browser"},
                    ]
                ),
                "match": "any",
            },
        )
        self.assertEqual(any_match.status_code, 200)
        self.assertEqual(any_match.json()["total"], 2)

        text = self.client.get(
            "/api/tasks/task-1/requests",
            params={
                "filter": json.dumps(
                    [{"field": "url", "operator": "contains", "value": "ITEM/1"}]
                )
            },
        )
        self.assertEqual(text.status_code, 200)
        self.assertEqual(text.json()["total"], 2)

        has_error = self.client.get(
            "/api/tasks/task-1/requests",
            params={
                "filter": json.dumps(
                    [{"field": "error", "operator": "exists"}]
                )
            },
        )
        self.assertEqual(has_error.status_code, 200)
        self.assertEqual(has_error.json()["total"], 3)

        legacy_level = self.client.get(
            "/api/tasks/task-1/requests",
            params={"level": "errors"},
        )
        self.assertEqual(legacy_level.status_code, 200)
        self.assertEqual(legacy_level.json()["total"], 3)

        invalid = [
            "[",
            "{}",
            json.dumps([{"field": "missing", "operator": "eq", "value": "x"}]),
            json.dumps([{"field": "status", "operator": "contains", "value": "x"}]),
            json.dumps([{"field": "status", "operator": "gte"}]),
            json.dumps(
                [{"field": "status", "operator": "is_error"}] * 13
            ),
        ]
        for raw in invalid:
            with self.subTest(raw=raw[:60]):
                response = self.client.get(
                    "/api/tasks/task-1/requests",
                    params={"filter": raw},
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["error"]["code"], "INVALID_FILTER")

    def test_filter_changes_etag(self) -> None:
        default = self.client.get("/api/tasks/task-1/requests")
        filtered = self.client.get(
            "/api/tasks/task-1/requests",
            params={
                "filter": json.dumps(
                    [{"field": "status", "operator": "is_error"}]
                )
            },
        )
        self.assertNotEqual(default.headers["ETag"], filtered.headers["ETag"])

        cached = self.client.get(
            "/api/tasks/task-1/requests",
            params={
                "filter": json.dumps(
                    [{"field": "status", "operator": "is_error"}]
                )
            },
            headers={"If-None-Match": filtered.headers["ETag"]},
        )
        self.assertEqual(cached.status_code, 304)

    def test_unknown_task_is_404(self) -> None:
        response = self.client.get("/api/tasks/missing/requests")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
