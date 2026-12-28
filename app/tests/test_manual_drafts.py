from __future__ import annotations

import copy
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from ecom_crawler.manual.schema import empty_document as legacy_empty_document
from ecom_crawler.runtime.models import FetchResult, WorkbenchNode, WorkbenchTaskDef
from ecom_crawler.runtime.store import TaskStore
from ecom_crawler.web.app import create_app

CLIENT_HEADERS = {
    "Host": "127.0.0.1:8765",
    "Origin": "http://127.0.0.1:8765",
    "X-Requested-With": "XMLHttpRequest",
}

SAMPLE_HTML = b"""<!doctype html><html><head><title>Shop</title></head><body>
<ul class="products">
  <li class="card"><h2 class="title">Alpha</h2><a href="/p/alpha">Voir</a></li>
  <li class="card"><h2 class="title">Beta</h2><a href="/p/beta">Voir</a></li>
</ul></body></html>"""


def publishable_document(rule_id: str, title_label: str = "标题") -> dict:
    return {
        "schema_version": "manual-v1",
        "kind": "manual-experiment",
        "rule_id": rule_id,
        "fetch": {"engine": "static"},
        "record": {
            "mode": "rows",
            "selector": "ul.products > li.card",
            "key_fields": ["title"],
        },
        "fields": {
            "title": {
                "label": title_label,
                "type": "text",
                "required": True,
                "output": "title",
                "sources": [{"type": "css_text", "selector": "h2.title"}],
                "transforms": [{"op": "trim"}],
            },
            "source_url": {
                "label": "来源链接",
                "type": "url",
                "required": True,
                "output": "source_url",
                "sources": [{"type": "css_attr", "selector": "a", "attr": "href"}],
            },
        },
        "advance": {"type": "none"},
        "output": {"format": "csv"},
    }


class ManualDraftApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.db_path = self.root / "tasks.db"
        self.out_root = self.root / "out"
        self.rules_dir = self.root / "rules"
        self.store = TaskStore(self.db_path)
        self.store.create_workbench_task(
            WorkbenchNode(node_id="task-1", node_type="task", name="Sample Shop"),
            WorkbenchTaskDef(
                node_id="task-1",
                input_url="https://shop.example/catalog",
                domain="shop.example",
                site_key="shop.example",
                rule_id="task-task-1",
                rule_version="2026.12.01-3",
                rule_path="",
                country="FR",
                language="fr",
                market="FR",
                proxy=None,
            ),
        )
        self.guard = mock.patch(
            "ecom_crawler.manual.sampling.validate_public_http_url",
            side_effect=lambda value, **kwargs: value,
        )
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.fetch_patch = mock.patch("ecom_crawler.manual.service.fetch_sample_page")
        self.fetch_mock = self.fetch_patch.start()
        self.addCleanup(self.fetch_patch.stop)
        self.fetch_mock.side_effect = lambda url, **kwargs: FetchResult(
            status=200,
            url=url,
            body=SAMPLE_HTML,
            meta={"content_type": "text/html"},
        )
        self.client = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(self.client.close)

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def _enable(self) -> None:
        response = self.client.put(
            "/api/system/manual-settings", json={"manual_collector_enabled": True}
        )
        self.assertEqual(response.status_code, 200, response.text)

    def _create(self) -> dict:
        response = self.client.post("/api/tasks/task-1/manual-drafts", json={})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _update(self, draft_id: str, document: dict, revision: int) -> dict:
        response = self.client.put(
            f"/api/manual-drafts/{draft_id}",
            json={"document": document, "revision": revision},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def _sample(self, draft_id: str) -> str:
        response = self.client.post(
            f"/api/manual-drafts/{draft_id}/samples", json={}
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["sample"]["sample_id"]

    def _trial(self, draft_id: str, revision: int, sample_id: str) -> dict:
        response = self.client.post(
            f"/api/manual-drafts/{draft_id}/trials",
            json={
                "revision": revision,
                "sample_id": sample_id,
                "verify_advance": False,
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_disabled_by_default_returns_404(self) -> None:
        settings = self.client.get("/api/system/manual-settings")
        self.assertEqual(settings.status_code, 200)
        self.assertEqual(settings.json(), {"enabled": False})
        response = self.client.post("/api/tasks/task-1/manual-drafts", json={})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "MANUAL_DISABLED")

    def test_create_binds_task_rule_id_and_empty_v1_document(self) -> None:
        self._enable()
        draft = self._create()
        self.assertEqual(draft["revision"], 1)
        self.assertEqual(draft["base_version"], "2026.12.01-3")
        self.assertEqual(draft["rule_id"], "task-task-1")
        self.assertEqual(draft["document"]["rule_id"], "task-task-1")
        self.assertEqual(draft["document"]["schema_version"], "manual-v1")
        self.assertEqual(draft["document"]["fields"], {})
        self.assertEqual(draft["document"]["advance"], {"type": "none"})
        self.assertFalse(draft["legacy"])

        listing = self.client.get("/api/tasks/task-1/manual-drafts")
        self.assertEqual(listing.status_code, 200)
        items = listing.json()["items"]
        self.assertEqual([i["draft_id"] for i in items], [draft["draft_id"]])
        self.assertNotIn("document", items[0])
        self.assertFalse(items[0]["legacy"])
        self.assertEqual(items[0]["schema_version"], "manual-v1")

    def test_create_for_unknown_node_is_404(self) -> None:
        self._enable()
        response = self.client.post("/api/tasks/nope/manual-drafts", json={})
        self.assertEqual(response.status_code, 404)

    def test_update_revision_conflict_and_validation(self) -> None:
        self._enable()
        draft = self._create()
        document = publishable_document(draft["rule_id"])

        updated = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": document, "revision": 1},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["revision"], 2)

        stale = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": document, "revision": 1},
        )
        self.assertEqual(stale.status_code, 409)
        detail = stale.json()["error"]
        self.assertEqual(detail["code"], "REVISION_CONFLICT")
        self.assertEqual(detail["details"]["revision"], 2)

        invalid = copy.deepcopy(document)
        invalid["fields"]["source_url"]["output"] = "title"
        response = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": invalid, "revision": 2},
        )
        self.assertEqual(response.status_code, 422)
        issues = response.json()["error"]["details"]["issues"]
        self.assertIn("DUPLICATE_OUTPUT", {i["code"] for i in issues})

        legacy_doc = legacy_empty_document(preset="custom", rule_id="manual-abc")
        rejected_legacy = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": legacy_doc, "revision": 2},
        )
        self.assertEqual(rejected_legacy.status_code, 422)

    def test_update_cannot_change_server_rule_id(self) -> None:
        self._enable()
        draft = self._create()
        document = publishable_document(draft["rule_id"])
        document["rule_id"] = "task-other"
        response = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": document, "revision": 1},
        )
        self.assertEqual(response.status_code, 422)

    def test_publish_blocked_until_publishable_then_dedupes(self) -> None:
        self._enable()
        draft = self._create()
        blocked = self.client.post(
            f"/api/manual-drafts/{draft['draft_id']}/publish", json={"note": "first"}
        )
        self.assertEqual(blocked.status_code, 422)
        self.assertEqual(blocked.json()["error"]["code"], "PUBLISH_BLOCKED")

        document = publishable_document(draft["rule_id"])
        put = self.client.put(
            f"/api/manual-drafts/{draft['draft_id']}",
            json={"document": document, "revision": 1},
        )
        self.assertEqual(put.status_code, 200, put.text)
        sample_id = self._sample(draft["draft_id"])
        trial = self._trial(draft["draft_id"], 2, sample_id)
        self.assertTrue(trial["passed"], trial)

        published = self.client.post(
            f"/api/manual-drafts/{draft['draft_id']}/publish", json={"note": "v1"}
        )
        self.assertEqual(published.status_code, 200, published.text)
        body = published.json()
        self.assertFalse(body["deduped"])
        self.assertEqual(body["trial_id"], trial["trial_id"])
        self.assertRegex(body["rule_version"], r"^\d{4}\.\d{2}\.\d{2}-\d+$")
        rule_file = self.rules_dir / f"{draft['rule_id']}-{body['rule_version']}.yaml"
        self.assertTrue(rule_file.is_file(), rule_file)
        self.assertIn("manual-v1", rule_file.read_text(encoding="utf-8"))

        record = self.store.get_rule_version(draft["rule_id"], body["rule_version"])
        self.assertIsNotNone(record)
        assert record is not None
        self.assertEqual(record.status, "candidate")
        self.assertIsNone(record.source_build_id)
        self.assertIn("v1", record.notes or "")
        self.assertIn(draft["draft_id"], record.notes or "")

        again = self.client.post(
            f"/api/manual-drafts/{draft['draft_id']}/publish", json={"note": "dup"}
        )
        self.assertEqual(again.status_code, 200, again.text)
        self.assertTrue(again.json()["deduped"])
        self.assertEqual(again.json()["rule_version"], body["rule_version"])

    def test_publish_after_edit_creates_next_version(self) -> None:
        self._enable()
        draft = self._create()
        document = publishable_document(draft["rule_id"])
        self._update(draft["draft_id"], document, 1)
        sample_id = self._sample(draft["draft_id"])
        first_trial = self._trial(draft["draft_id"], 2, sample_id)
        first = self.client.post(
            f"/api/manual-drafts/{draft['draft_id']}/publish", json={}
        ).json()
        self.assertFalse(first["deduped"])
        self.assertEqual(first["trial_id"], first_trial["trial_id"])

        changed = publishable_document(draft["rule_id"], title_label="标题（修订）")
        revision = self.client.get(f"/api/manual-drafts/{draft['draft_id']}").json()["revision"]
        updated = self._update(draft["draft_id"], changed, revision)
        second_trial = self._trial(draft["draft_id"], updated["revision"], sample_id)
        self.assertTrue(second_trial["passed"], second_trial)
        second = self.client.post(
            f"/api/manual-drafts/{draft['draft_id']}/publish", json={}
        ).json()
        self.assertFalse(second["deduped"])
        self.assertNotEqual(second["rule_version"], first["rule_version"])

    def test_legacy_v0_draft_is_read_only(self) -> None:
        self._enable()
        legacy_document = legacy_empty_document(preset="custom", rule_id="manual-legacy123456")
        self.store.create_manual_draft(
            draft_id="md-legacy",
            node_id="task-1",
            rule_id="manual-legacy123456",
            base_version="2026.12.01-3",
            document=legacy_document,
        )
        fetched = self.client.get("/api/manual-drafts/md-legacy")
        self.assertEqual(fetched.status_code, 200)
        self.assertTrue(fetched.json()["legacy"])
        self.assertTrue(fetched.json()["read_only"])
        self.assertEqual(fetched.json()["schema_version"], "manual-v0")
        self.assertEqual(fetched.json()["samples"], [])

        listing = self.client.get("/api/tasks/task-1/manual-drafts")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.json()["items"][0]["legacy"], True)
        self.assertEqual(listing.json()["items"][0]["read_only"], True)

        updated = self.client.put(
            "/api/manual-drafts/md-legacy",
            json={"document": legacy_document, "revision": 1},
        )
        self.assertEqual(updated.status_code, 409)
        self.assertEqual(updated.json()["error"]["code"], "LEGACY_DRAFT_READ_ONLY")

        published = self.client.post("/api/manual-drafts/md-legacy/publish", json={})
        self.assertEqual(published.status_code, 409)
        self.assertEqual(published.json()["error"]["code"], "LEGACY_DRAFT_READ_ONLY")

        deleted = self.client.delete("/api/manual-drafts/md-legacy")
        self.assertEqual(deleted.status_code, 200)

    def test_delete_draft(self) -> None:
        self._enable()
        draft = self._create()
        deleted = self.client.delete(f"/api/manual-drafts/{draft['draft_id']}")
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(deleted.json(), {"deleted": True})
        gone = self.client.get(f"/api/manual-drafts/{draft['draft_id']}")
        self.assertEqual(gone.status_code, 404)
        again = self.client.delete(f"/api/manual-drafts/{draft['draft_id']}")
        self.assertEqual(again.status_code, 404)

    def test_read_only_client_cannot_write(self) -> None:
        self._enable()
        read_only = TestClient(
            create_app(self.db_path, self.out_root, self.rules_dir, read_only=True),
            headers=CLIENT_HEADERS,
        )
        self.addCleanup(read_only.close)
        self.assertEqual(read_only.get("/api/system/manual-settings").status_code, 200)
        response = read_only.post("/api/tasks/task-1/manual-drafts", json={})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "READ_ONLY")

    def test_version_name_pattern(self) -> None:
        self.assertIsNotNone(re.match(r"^\d{4}\.\d{2}\.\d{2}-\d+$", "2026.12.09-2"))


if __name__ == "__main__":
    unittest.main()
